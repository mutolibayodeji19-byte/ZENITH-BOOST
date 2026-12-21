"""NovaSolution Virtual Numbers for ZENITH BOOST.

Completely separate from the Lytax SMM order tables and routes. Registered from
app.py with ``init(...)``. Models are created here (``db.create_all`` makes the
three new tables; existing tables are never altered or dropped).

Money flow (matches the product requirements):
  1. customer creates a LOCAL order (no provider purchase)
  2. customer pays by bank transfer and submits reference + sender name
  3. admin manually verifies the transfer and confirms/rejects
  4. customer taps GET NUMBER -> only then is the provider session created
"""
import json
import logging
import os
import re
import threading
import time
import uuid
from datetime import timedelta

from flask import jsonify, request
from sqlalchemy import and_, or_

import vn_logic as L

NOVA_NUMBERS_PATH = "/numbers/sessions"  # poll / cancel live under this prefix (per the supplied docs)
# NovaSolution API docs: "Numbers: POST /orders returns session.id. Poll /numbers/sessions/{id}/poll every 5 seconds;
# cancel to refund if no SMS arrives." POST /orders needs a unique Idempotency-Key header (a retry with the same key
# returns the first order instead of charging again). Body: {"type": "numbers", "service_id": N}.
# Override the route with NOVA_NUMBERS_CREATE_PATH only if NovaSolution says otherwise.
DEFAULT_CREATE_PATH = "/orders"


def create_path():
    p = (os.environ.get("NOVA_NUMBERS_CREATE_PATH") or DEFAULT_CREATE_PATH).strip()
    return p if re.fullmatch(r"/[A-Za-z0-9/_\-]{1,80}", p) else DEFAULT_CREATE_PATH
CATALOG_TTL = 120  # seconds
SUBMITTING_STUCK_AFTER = 120  # seconds before a stuck "Submitting" is treated as uncertain
POLL_MIN_INTERVAL = 3  # seconds between real provider polls per order
MAX_OPEN_UNPAID = 5

log = logging.getLogger("zenith.vn")

NumberOrder = None
NumberPaymentVerification = None
NumberActivationMessage = None

_catalog_cache = {}
_no_stock = {}  # service id -> monotonic expiry: the supplier recently said "no live number" for it
NO_STOCK_TTL = 600
_catalog_lock = threading.Lock()


def init(app, db, User, deps):
    """Create models and register routes. ``deps`` is a dict of helpers from app.py."""
    global NumberOrder, NumberPaymentVerification, NumberActivationMessage

    utcnow = deps["utcnow"]
    auth_required = deps["auth_required"]
    admin_required = deps["admin_required"]
    nova_call = deps["nova_api_call"]
    nova_live = deps["nova_mode_live"]
    payment_instructions = deps["payment_instructions"]
    notify = deps["notify"]
    rate_limit = deps["rate_limit"]

    # ------------------------------------------------------------------ models
    class _NumberOrder(db.Model):
        __tablename__ = "number_order"
        id = db.Column(db.Integer, primary_key=True)
        user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False, index=True)
        request_id = db.Column(db.String(36), unique=True, nullable=False)
        provider_service_id = db.Column(db.String(64), nullable=False)
        service_name = db.Column(db.String(160), nullable=False)
        country = db.Column(db.String(60))
        catalog_scope = db.Column(db.String(60), nullable=False, default="global")
        catalog_country = db.Column(db.String(60))
        provider_price_kobo = db.Column(db.BigInteger, nullable=False)
        customer_price_kobo = db.Column(db.BigInteger, nullable=False)
        payment_status = db.Column(db.String(20), nullable=False, default=L.PAY_PENDING, index=True)
        order_status = db.Column(db.String(30), nullable=False, default=L.ST_AWAITING_PAYMENT, index=True)
        provider_session_id = db.Column(db.String(100), unique=True)
        provider_order_number = db.Column(db.String(100), index=True)
        phone_number = db.Column(db.String(40))
        activation_status = db.Column(db.String(60))
        expires_at = db.Column(db.DateTime(timezone=True))
        submission_started_at = db.Column(db.DateTime(timezone=True))
        activated_at = db.Column(db.DateTime(timezone=True))
        last_polled_at = db.Column(db.DateTime(timezone=True))
        last_error = db.Column(db.Text)
        provider_response = db.Column(db.Text)  # raw create-session JSON for reconciliation (admin only)
        refund_status = db.Column(db.String(30), nullable=False, default="None")
        refunded_kobo = db.Column(db.BigInteger)
        refund_note = db.Column(db.Text)
        admin_note = db.Column(db.Text)
        created_at = db.Column(db.DateTime(timezone=True), default=utcnow)
        updated_at = db.Column(db.DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    class _NumberPayment(db.Model):
        __tablename__ = "number_payment_verification"
        id = db.Column(db.Integer, primary_key=True)
        number_order_id = db.Column(db.Integer, db.ForeignKey("number_order.id"), unique=True, nullable=False)
        payment_code = db.Column(db.String(32), unique=True, nullable=False)
        amount_kobo = db.Column(db.BigInteger, nullable=False)
        payment_reference = db.Column(db.String(150), index=True)
        sender_name = db.Column(db.String(120))
        payment_note = db.Column(db.String(500))
        status = db.Column(db.String(20), nullable=False, default=L.PAY_PENDING, index=True)
        submitted_at = db.Column(db.DateTime(timezone=True))
        verified_at = db.Column(db.DateTime(timezone=True))
        verified_by = db.Column(db.Integer)
        admin_note = db.Column(db.Text)
        created_at = db.Column(db.DateTime(timezone=True), default=utcnow)

    class _NumberMessage(db.Model):
        __tablename__ = "number_activation_message"
        __table_args__ = (db.UniqueConstraint("number_order_id", "fingerprint", name="uq_number_message_fp"),)
        id = db.Column(db.Integer, primary_key=True)
        number_order_id = db.Column(db.Integer, db.ForeignKey("number_order.id"), nullable=False, index=True)
        provider_message_id = db.Column(db.String(100))
        fingerprint = db.Column(db.String(40), nullable=False)
        message_text = db.Column(db.Text, nullable=False, default="")
        otp = db.Column(db.String(32))
        received_at = db.Column(db.DateTime(timezone=True))
        created_at = db.Column(db.DateTime(timezone=True), default=utcnow)

    class _VNSetting(db.Model):
        __tablename__ = "vn_setting"
        key = db.Column(db.String(120), primary_key=True)
        value = db.Column(db.Text, nullable=False, default="")

    NumberOrder, NumberPaymentVerification, NumberActivationMessage = _NumberOrder, _NumberPayment, _NumberMessage
    NO, NP, NM = NumberOrder, NumberPaymentVerification, NumberActivationMessage

    # ----------------------------------------------------------------- helpers
    def iso(dt):
        return dt.isoformat() if dt else None

    def err(message, status, **extra):
        return jsonify({"message": message, **extra}), status

    NUMBERS_OFF_MESSAGE = "Numbers are not currently available. Please check back soon."

    def get_setting(key, default=None):
        row = db.session.get(_VNSetting, key)
        return row.value if row else default

    def set_setting(key, value):
        row = db.session.get(_VNSetting, key)
        if row:
            row.value = value
        else:
            db.session.add(_VNSetting(key=key, value=value))
        db.session.commit()

    def numbers_enabled():
        """Admin master switch for the customer Numbers tab (default: on)."""
        try:
            return get_setting("numbers_enabled", "1") != "0"
        except Exception:
            db.session.rollback()
            return True

    def parse_json():
        data = request.get_json(silent=True)
        return data if isinstance(data, dict) else {}

    def messages_for(order_id, limit=50):
        return NM.query.filter_by(number_order_id=order_id).order_by(NM.received_at.desc().nullslast(), NM.id.desc()).limit(limit).all()

    def sweep_stuck(order):
        """A worker killed mid-purchase leaves 'Submitting'. Never retry: mark uncertain."""
        if order.order_status == L.ST_SUBMITTING and order.submission_started_at:
            if (utcnow() - order.submission_started_at).total_seconds() > SUBMITTING_STUCK_AFTER:
                n = NO.query.filter(NO.id == order.id, NO.order_status == L.ST_SUBMITTING).update(
                    {"order_status": L.ST_UNCERTAIN, "last_error": "Provider submission did not finish; outcome unknown."}, synchronize_session=False)
                db.session.commit()
                if n:
                    db.session.refresh(order)

    def next_step(o, p):
        s = o.order_status
        if s == L.ST_AWAITING_PAYMENT:
            return "Transfer the exact amount, then submit your payment reference."
        if s == L.ST_PAYMENT_SUBMITTED:
            return "We are verifying your transfer. This is done manually, so please allow a little time."
        if s == L.ST_PAYMENT_REJECTED:
            return "Your payment could not be verified." + ((" Reason: " + p.admin_note) if p and p.admin_note else "")
        if s == L.ST_READY:
            return L.VERIFIED_MESSAGE
        if s == L.ST_SUBMITTING:
            return "Getting your number..."
        if s == L.ST_UNCERTAIN:
            return "We are confirming your number with our supplier. Do not pay again - we will update this order."
        if s == L.ST_ACTIVE:
            if not o.phone_number:
                return "Your number is being assigned. This page updates by itself."
            return "Use the number below. Your code will appear here."
        if s == L.ST_COMPLETED:
            return "Completed."
        if s == L.ST_CANCELLED:
            return "This activation was cancelled."
        if s == L.ST_EXPIRED:
            return "This activation expired."
        return "This order could not be completed. Please contact support."

    def customer_json(o, p=None, with_messages=True):
        p = p or NP.query.filter_by(number_order_id=o.id).first()
        has_otp_msg = False
        msgs = []
        if with_messages:
            for m in messages_for(o.id):
                msgs.append({"text": m.message_text, "otp": m.otp, "received_at": iso(m.received_at or m.created_at)})
            has_otp_msg = bool(msgs)
        out = {
            "id": o.id,
            "service_name": o.service_name,
            "country": o.country,
            "price_ngn": L.kobo_to_naira(o.customer_price_kobo),
            "price_kobo": o.customer_price_kobo,
            "payment_status": o.payment_status,
            "order_status": o.order_status,
            "activation_status": o.activation_status,
            "phone_number": o.phone_number if o.order_status in (L.ST_ACTIVE, L.ST_COMPLETED, L.ST_EXPIRED, L.ST_CANCELLED) else None,
            "expires_at": iso(o.expires_at),
            "server_time": iso(utcnow()),
            "created_at": iso(o.created_at),
            "can_get_number": o.payment_status == L.PAY_VERIFIED and o.order_status == L.ST_READY,
            "can_cancel": (o.order_status == L.ST_ACTIVE and not has_otp_msg) or o.order_status == L.ST_AWAITING_PAYMENT,
            "can_submit_payment": o.order_status in (L.ST_AWAITING_PAYMENT, L.ST_PAYMENT_SUBMITTED) and o.payment_status in (L.PAY_PENDING, L.PAY_SUBMITTED),
            "next_step": next_step(o, p),
            "refund_status": o.refund_status if o.refund_status != "None" else None,
            "messages": msgs,
            "payment": ({
                "status": p.status, "payment_code": p.payment_code, "amount_ngn": L.kobo_to_naira(p.amount_kobo),
                "amount_kobo": p.amount_kobo, "payment_reference": p.payment_reference, "sender_name": p.sender_name,
                "submitted_at": iso(p.submitted_at), "rejection_reason": p.admin_note if p.status == L.PAY_REJECTED else None,
            } if p else None),
        }
        if o.payment_status in (L.PAY_PENDING, L.PAY_SUBMITTED):
            out["payment_instructions"] = payment_instructions()
        if o.payment_status == L.PAY_VERIFIED and o.order_status == L.ST_READY:
            out["verified_message"] = L.VERIFIED_MESSAGE
        return out

    def admin_json(o, p=None, detail=False):
        p = p or NP.query.filter_by(number_order_id=o.id).first()
        user = db.session.get(User, o.user_id)
        out = {
            "id": o.id, "customer": user.email if user else "", "username": user.username if user else "",
            "service_name": o.service_name, "country": o.country, "provider_service_id": o.provider_service_id,
            "provider_price_ngn": L.kobo_to_naira(o.provider_price_kobo), "customer_price_ngn": L.kobo_to_naira(o.customer_price_kobo),
            "payment_status": o.payment_status, "order_status": o.order_status, "activation_status": o.activation_status,
            "phone_number": o.phone_number, "provider_session_id": o.provider_session_id, "provider_order_number": o.provider_order_number,
            "expires_at": iso(o.expires_at), "created_at": iso(o.created_at), "updated_at": iso(o.updated_at),
            "last_error": o.last_error, "refund_status": o.refund_status, "refunded_ngn": L.kobo_to_naira(o.refunded_kobo) if o.refunded_kobo else None,
            "refund_note": o.refund_note, "admin_note": o.admin_note,
            "payment": ({"id": p.id, "status": p.status, "payment_code": p.payment_code, "amount_ngn": L.kobo_to_naira(p.amount_kobo),
                         "payment_reference": p.payment_reference, "sender_name": p.sender_name, "payment_note": p.payment_note,
                         "submitted_at": iso(p.submitted_at), "verified_at": iso(p.verified_at), "admin_note": p.admin_note} if p else None),
        }
        if detail:
            out["messages"] = [{"text": m.message_text, "otp": m.otp, "received_at": iso(m.received_at or m.created_at)} for m in messages_for(o.id, 200)]
            out["provider_response"] = o.provider_response
        return out

    # ------------------------------------------------------------- catalogue
    def recently_out_of_stock(service_id):
        with _catalog_lock:
            exp = _no_stock.get(str(service_id))
            if exp and exp > time.monotonic():
                return True
            _no_stock.pop(str(service_id), None)
            return False

    def mark_out_of_stock(service_id):
        with _catalog_lock:
            _no_stock[str(service_id)] = time.monotonic() + NO_STOCK_TTL

    def fetch_catalog(scope="global", country="", max_age=CATALOG_TTL):
        if not nova_live():
            return None, {"status": 503, "message": "Virtual numbers are temporarily unavailable."}
        scope = (scope or "global").strip().lower()
        country = (country or "").strip().lower()
        if scope not in ("global", "usa"):
            return None, {"status": 400, "message": "Invalid catalogue."}
        if country and (len(country) > 60 or not all(ch.isalnum() or ch in "-_ " for ch in country)):
            return None, {"status": 400, "message": "Invalid country."}
        key = f"{scope}|{country}"
        now = time.monotonic()
        with _catalog_lock:
            hit = _catalog_cache.get(key)
            if hit and now - hit[0] <= max_age:
                return hit[1], None
        path = "/catalog/numbers?scope=" + scope + (("&country=" + country.replace(" ", "%20")) if country else "")
        payload, error = nova_call(path, timeout=15)
        if error:
            with _catalog_lock:  # serve stale rather than fail hard on a transient error
                hit = _catalog_cache.get(key)
            if hit and error.get("status", 500) >= 500:
                return hit[1], None
            return None, error
        if not isinstance(payload, dict) or not isinstance(payload.get("services"), list):
            return None, {"status": 502, "message": "Invalid catalogue response."}
        rows = [r for r in (L.normalise_catalog_service(i) for i in payload["services"]) if r]
        result = {
            "scope": scope, "country_filter": country or None, "rows": rows,
            "countries": L.normalise_country_list(payload.get("countries")),
            "services_total": int(payload.get("services_total") or len(rows)),
            "select_country": bool(payload.get("select_country", False)),
            "hint": str(payload.get("hint") or ""),
        }
        with _catalog_lock:
            _catalog_cache[key] = (now, result)
        return result, None

    @app.route("/api/virtual-numbers/catalog")
    def vn_catalog():
        user, e = auth_required()
        if e:
            return e
        if not numbers_enabled():
            off = jsonify({"enabled": False, "message": NUMBERS_OFF_MESSAGE, "scope": request.args.get("scope", "global"), "country_filter": None,
                           "countries": [], "services": [], "services_total": 0, "select_country": False, "hint": ""})
            off.headers["Cache-Control"] = "no-store"
            return off
        force = request.args.get("refresh", "").lower() in ("1", "true", "yes")
        data, error = fetch_catalog(request.args.get("scope", "global"), request.args.get("country", ""), max_age=0 if force else CATALOG_TTL)
        if error:
            return err(error["message"] if error.get("status") in (400,) else "Virtual numbers are temporarily unavailable. Please try again shortly.", error.get("status") if error.get("status") in (400, 503) else 502)
        resp = jsonify({
            "enabled": True, "scope": data["scope"], "country_filter": data["country_filter"], "countries": data["countries"],
            "services": [L.public_service({**r, "available": r["available"] and not recently_out_of_stock(r["service_id"])}) for r in data["rows"]], "services_total": data["services_total"],
            "select_country": data["select_country"], "hint": data["hint"],
        })
        resp.headers["Cache-Control"] = "private, max-age=30"
        return resp

    def _seen_key(scope, country):
        return "seen_ids|" + scope + "|" + (country or "")

    @app.route("/api/admin/virtual-numbers/switch", methods=["GET", "POST"])
    def vn_admin_switch():
        admin, e = admin_required()
        if e:
            return e
        if request.method == "POST":
            body = parse_json()
            if not isinstance(body.get("enabled"), bool):
                return err("Send enabled as true or false.", 400)
            set_setting("numbers_enabled", "1" if body["enabled"] else "0")
            log.info("numbers tab switched %s by admin %s", "ON" if body["enabled"] else "OFF", admin.id)
        on = numbers_enabled()
        return jsonify({"enabled": on, "message": "Numbers are available to customers." if on else "Numbers are switched off. Customers see: " + NUMBERS_OFF_MESSAGE})

    @app.route("/api/admin/virtual-numbers/catalog")
    def vn_admin_catalog():
        admin, e = admin_required()
        if e:
            return e
        scope = request.args.get("scope", "usa")
        country = request.args.get("country", "")
        data, error = fetch_catalog(scope, country, max_age=0 if request.args.get("refresh") else CATALOG_TTL)
        if error:
            return err(error["message"], error.get("status", 502))
        key = _seen_key(data["scope"], data["country_filter"] or "")
        raw = get_setting(key)
        current = [str(r["service_id"]) for r in data["rows"]]
        if raw is None:  # first look at this list: nothing counts as new yet
            known = set(current)
            if current:
                set_setting(key, json.dumps(current))
        else:
            try:
                known = set(json.loads(raw))
            except Exception:
                known = set(current)
        services = [{**L.public_service(r), "provider_service_id": r["service_id"], "provider_price_ngn": L.kobo_to_naira(r["provider_price_kobo"]),
                     "is_new": str(r["service_id"]) not in known} for r in data["rows"]]
        services.sort(key=lambda s: (not s["is_new"], s["name"].lower()))
        return jsonify({"scope": data["scope"], "country_filter": data["country_filter"], "services_total": data["services_total"], "countries": data["countries"],
                        "select_country": data["select_country"], "new_count": sum(1 for s in services if s["is_new"]), "services": services})

    @app.route("/api/admin/virtual-numbers/catalog/seen", methods=["POST"])
    def vn_admin_catalog_seen():
        admin, e = admin_required()
        if e:
            return e
        data, error = fetch_catalog(request.args.get("scope", "usa"), request.args.get("country", ""), max_age=CATALOG_TTL)
        if error:
            return err(error["message"], error.get("status", 502))
        set_setting(_seen_key(data["scope"], data["country_filter"] or ""), json.dumps([str(r["service_id"]) for r in data["rows"]]))
        return jsonify({"message": "Marked as seen."})

    @app.route("/api/admin/virtual-numbers/refresh", methods=["POST"])
    def vn_admin_refresh():
        admin, e = admin_required()
        if e:
            return e
        data, error = fetch_catalog(request.args.get("scope", "global"), request.args.get("country", ""), max_age=0)
        if error:
            return err(error["message"], error.get("status", 502))
        return jsonify({"message": "Virtual numbers catalogue refreshed.", "services_total": data["services_total"], "services_loaded": len(data["rows"])})

    # ------------------------------------------------------ customer: orders
    @app.route("/api/virtual-numbers/orders", methods=["POST"])
    @rate_limit("vn_order_create", 20, 300)
    def vn_create_order():
        user, e = auth_required()
        if e:
            return e
        if not payment_instructions():
            return err("Bank transfer payments are not configured yet. Please try again later.", 503)
        data = parse_json()
        try:
            request_id = str(uuid.UUID(str(data.get("request_id") or uuid.uuid4())))
        except ValueError:
            return err("Invalid request identifier.", 400)
        existing = NO.query.filter_by(request_id=request_id).first()
        if existing:
            if existing.user_id != user.id:
                return err("This request identifier is already in use.", 409)
            return jsonify({"order": customer_json(existing), "duplicate": True}), 200
        ref = data.get("service_ref", data.get("service_id"))
        if ref is None or isinstance(ref, (dict, list, bool)) or not str(ref).strip() or len(str(ref)) > 64:
            return err("Choose a number service.", 400)
        ref = str(ref).strip()
        open_unpaid = NO.query.filter(NO.user_id == user.id, NO.order_status == L.ST_AWAITING_PAYMENT).count()
        if open_unpaid >= MAX_OPEN_UNPAID:
            return err("You have several unpaid number orders. Please pay or cancel one before ordering another.", 429)
        scope = str(data.get("scope") or "global").lower()
        country = str(data.get("country") or "").lower()
        catalog, error = fetch_catalog(scope, country, max_age=30)  # price must be fresh, never browser-supplied
        if error:
            return err("Virtual numbers are temporarily unavailable. Please try again shortly.", 503)
        row = next((r for r in catalog["rows"] if str(r["service_id"]) == ref), None)
        if not row:
            return err("That number service is no longer listed. Please refresh and choose again.", 400)
        if not numbers_enabled():
            return err(NUMBERS_OFF_MESSAGE, 503)
        if not row["available"] or recently_out_of_stock(row["service_id"]):
            return err("That number is out of stock right now. Please try another one or check back in a few minutes.", 409)
        order = NO(user_id=user.id, request_id=request_id, provider_service_id=ref, service_name=row["name"], country=row["country"],
                   catalog_scope=catalog["scope"], catalog_country=catalog["country_filter"],
                   provider_price_kobo=row["provider_price_kobo"], customer_price_kobo=row["customer_price_kobo"],
                   payment_status=L.PAY_PENDING, order_status=L.ST_AWAITING_PAYMENT)
        db.session.add(order)
        db.session.flush()
        pay = NP(number_order_id=order.id, payment_code="ZV-" + uuid.uuid4().hex[:10].upper(), amount_kobo=order.customer_price_kobo, status=L.PAY_PENDING)
        db.session.add(pay)
        try:
            db.session.commit()
        except Exception:
            db.session.rollback()
            existing = NO.query.filter_by(request_id=request_id).first()
            if existing and existing.user_id == user.id:
                return jsonify({"order": customer_json(existing), "duplicate": True}), 200
            raise
        return jsonify({"message": "Order created. Complete the transfer and submit your payment reference.", "order": customer_json(order, pay)}), 201

    @app.route("/api/virtual-numbers/orders", methods=["GET"])
    def vn_list_orders():
        user, e = auth_required()
        if e:
            return e
        rows = NO.query.filter_by(user_id=user.id).order_by(NO.created_at.desc()).limit(100).all()
        pays = {p.number_order_id: p for p in NP.query.filter(NP.number_order_id.in_([r.id for r in rows])).all()} if rows else {}
        for r in rows:
            sweep_stuck(r)
        return jsonify({"orders": [customer_json(r, pays.get(r.id), with_messages=False) for r in rows]})

    def own_order(order_id, user):
        return NO.query.filter_by(id=order_id, user_id=user.id).first()

    @app.route("/api/virtual-numbers/orders/<int:order_id>", methods=["GET"])
    def vn_get_order(order_id):
        user, e = auth_required()
        if e:
            return e
        order = own_order(order_id, user)
        if not order:
            return err("Order not found.", 404)
        sweep_stuck(order)
        return jsonify({"order": customer_json(order)})

    @app.route("/api/virtual-numbers/orders/<int:order_id>/payment", methods=["POST"])
    @rate_limit("vn_payment_submit", 10, 300)
    def vn_submit_payment(order_id):
        user, e = auth_required()
        if e:
            return e
        order = own_order(order_id, user)
        if not order:
            return err("Order not found.", 404)
        pay = NP.query.filter_by(number_order_id=order.id).first()
        if not pay:
            return err("Payment record not found.", 404)
        if pay.status == L.PAY_VERIFIED:
            return err("Payment has already been verified.", 409)
        if pay.status == L.PAY_REJECTED or order.order_status not in (L.ST_AWAITING_PAYMENT, L.ST_PAYMENT_SUBMITTED):
            return err("This order can no longer accept payment details. Contact support.", 409)
        data = parse_json()
        reference = str(data.get("payment_reference") or "").strip()
        sender = str(data.get("sender_name") or "").strip()
        note = str(data.get("payment_note") or "").strip()
        if not 3 <= len(reference) <= 150 or not 2 <= len(sender) <= 120 or len(note) > 500:
            return err("Enter a valid transfer reference and sender name.", 400)
        clash = NP.query.filter(db.func.lower(NP.payment_reference) == reference.lower(), NP.number_order_id != order.id, NP.status.in_([L.PAY_SUBMITTED, L.PAY_VERIFIED])).first()
        if clash:
            return err("That payment reference has already been used on another order. Contact support if this is a mistake.", 409)
        pay.payment_reference, pay.sender_name, pay.payment_note = reference, sender, note
        pay.status, pay.submitted_at = L.PAY_SUBMITTED, utcnow()
        order.payment_status, order.order_status = L.PAY_SUBMITTED, L.ST_PAYMENT_SUBMITTED
        db.session.commit()
        notify(f"ZENITH BOOST VIRTUAL NUMBER payment submitted\nNumber order: #{order.id}\nCustomer: {user.email}\nService: {order.service_name}\nAmount: NGN {L.kobo_to_naira(pay.amount_kobo):.2f}\nCode: {pay.payment_code}\nSender: {sender}\nReference: {reference}")
        return jsonify({"message": "Payment details submitted. We will verify your transfer shortly.", "order": customer_json(order, pay)})

    # ---------------------------------------------------------- activation
    def _revert_to_ready(order_id, reason):
        NO.query.filter(NO.id == order_id, NO.order_status == L.ST_SUBMITTING).update(
            {"order_status": L.ST_READY, "last_error": (reason or "")[:1000]}, synchronize_session=False)
        db.session.commit()

    def _mark_uncertain(order_id, reason, raw=None):
        vals = {"order_status": L.ST_UNCERTAIN, "last_error": (reason or "")[:1000]}
        if raw is not None:
            vals["provider_response"] = raw[:20000]
        NO.query.filter(NO.id == order_id, NO.order_status.in_([L.ST_SUBMITTING, L.ST_READY])).update(vals, synchronize_session=False)
        db.session.commit()

    def _store_messages(order, msgs):
        added = 0
        for m in msgs:
            if NM.query.filter_by(number_order_id=order.id, fingerprint=m["fingerprint"]).first():
                continue
            db.session.add(NM(number_order_id=order.id, provider_message_id=m["provider_message_id"], fingerprint=m["fingerprint"],
                              message_text=m["message_text"], otp=m["otp"], received_at=m["received_at"] or utcnow()))
            added += 1
        return added

    def _apply_status(order, parsed):
        local = L.map_provider_status(parsed.get("status_text"))
        if parsed.get("status_text"):
            order.activation_status = str(parsed["status_text"])[:60]
        if parsed.get("expires_at"):
            order.expires_at = parsed["expires_at"]
        if local in (L.ST_CANCELLED, L.ST_EXPIRED, L.ST_FAILED, L.ST_COMPLETED) and order.order_status == L.ST_ACTIVE:
            order.order_status = local
            if local in (L.ST_CANCELLED, L.ST_EXPIRED, L.ST_FAILED) and order.refund_status == "None":
                has_msg = NM.query.filter_by(number_order_id=order.id).count() > 0
                if not has_msg:
                    order.refund_status = "Review Required"

    @app.route("/api/virtual-numbers/orders/<int:order_id>/activate", methods=["POST"])
    @rate_limit("vn_activate", 10, 300)
    def vn_activate(order_id):
        user, e = auth_required()
        if e:
            return e
        order = own_order(order_id, user)
        if not order:
            return err("Order not found.", 404)
        sweep_stuck(order)
        if order.order_status in (L.ST_ACTIVE, L.ST_COMPLETED):
            return jsonify({"message": "Your number is already active.", "order": customer_json(order), "duplicate": True})
        if order.order_status in (L.ST_SUBMITTING, L.ST_UNCERTAIN):
            return err("We are already getting your number. Please do not pay or tap again - this page will update.", 409, order=customer_json(order))
        if order.payment_status != L.PAY_VERIFIED:
            return err("Your payment has not been verified yet.", 409, order=customer_json(order))
        if os.environ.get("VN_ACTIVATION_ENABLED", "true").strip().lower() in ("false", "0", "no", "off"):
            return err("Getting numbers is paused for a short while. Your payment is safe and your order is kept - please check back soon.", 503, order=customer_json(order))
        if not numbers_enabled():
            return err("Numbers are not currently available. Your payment is safe and your order is kept - please check back soon.", 503, order=customer_json(order))
        # Atomic claim: exactly one request can move Ready -> Submitting.
        claimed = NO.query.filter(NO.id == order.id, NO.user_id == user.id, NO.payment_status == L.PAY_VERIFIED,
                                  NO.order_status == L.ST_READY, NO.provider_session_id.is_(None)).update(
            {"order_status": L.ST_SUBMITTING, "submission_started_at": utcnow(), "last_error": None}, synchronize_session=False)
        db.session.commit()
        if not claimed:
            db.session.refresh(order)
            return err("This order cannot be activated right now.", 409, order=customer_json(order))
        db.session.refresh(order)

        # Revalidate availability (GET, safe to fail without having bought anything).
        catalog, cerr = fetch_catalog(order.catalog_scope, order.catalog_country or "", max_age=15)
        if cerr:
            _revert_to_ready(order.id, "Catalogue check failed: " + str(cerr.get("message")))
            db.session.refresh(order)
            return err("We could not check availability just now. Your payment is safe - please try again in a moment.", 503, order=customer_json(order))
        row = next((r for r in catalog["rows"] if str(r["service_id"]) == order.provider_service_id), None)
        primary_ok = bool(row and row["available"])
        if row and row["provider_price_kobo"] != order.provider_price_kobo:
            app.logger.warning("VN order %s provider price changed %s -> %s (customer price kept)", order.id, order.provider_price_kobo, row["provider_price_kobo"])

        # Candidate services: the ordered one first, then (only if the supplier says there is no live number on that
        # server) the same app + country on other servers, at the same or a lower supplier price so the margin holds.
        # Other servers may cost more; allow them while the supplier cost stays under VN_ALT_MAX_COST_PERCENT (default 80)
        # of the price the customer already paid, so every sale keeps a margin. Cheapest first, up to 5 other servers.
        try:
            max_pct = float(os.environ.get("VN_ALT_MAX_COST_PERCENT", "80"))
        except ValueError:
            max_pct = 80.0
        max_cost = max(order.provider_price_kobo, int(order.customer_price_kobo * max_pct / 100))
        alternates = sorted(
            (r for r in catalog["rows"] if str(r["service_id"]) != order.provider_service_id and r["available"]
             and r["name"].strip().lower() == order.service_name.strip().lower()
             and (r["country"] or "").strip().lower() == (order.country or "").strip().lower()
             and r["provider_price_kobo"] <= max_cost),
            key=lambda r: (recently_out_of_stock(r["service_id"]), r["provider_price_kobo"]))[:5]
        if not primary_ok and not alternates:
            _revert_to_ready(order.id, "Service unavailable at activation time")
            db.session.refresh(order)
            return err("This number is out of stock right now. Your payment is safe - please try again later.", 409, order=customer_json(order))
        attempts = ([order.provider_service_id] if primary_ok else []) + [str(r["service_id"]) for r in alternates]
        used_service_id = attempts[0]
        perr = None
        payload = None
        no_stock = False
        try:
            for idx, sid in enumerate(attempts):
                body = {"type": "numbers", "service_id": int(sid) if sid.isdigit() else sid}
                key = "zb-vn-" + order.request_id + "-" + sid  # unique per service, stable per retry
                log.info("VN create order=%s service=%s attempt=%s POST %s", order.id, sid, idx + 1, create_path())
                started = time.monotonic()
                payload, perr = nova_call(create_path(), "POST", body, timeout=25, idempotency_key=key)
                log.info("VN create order=%s -> %s in %.1fs", order.id, (perr or {}).get("status", "ok"), time.monotonic() - started)
                used_service_id = sid
                no_stock = bool(perr) and L.is_no_stock_error(perr)
                if no_stock:
                    mark_out_of_stock(sid)
                if no_stock and idx < len(attempts) - 1:
                    continue  # nothing was bought (definite rejection): try the next server
                break
        except Exception:  # noqa - anything unexpected after a POST may have purchased
            app.logger.exception("VN activate crashed after provider call (order %s)", order.id)
            _mark_uncertain(order.id, "Unexpected error during provider call.")
            db.session.refresh(order)
            return err(L.customer_error_for_status(0), 202, order=customer_json(order))
        if perr:
            kind = L.classify_create_failure(perr.get("status"))
            if kind == "definite":
                _revert_to_ready(order.id, f"Provider rejected ({perr.get('status')}): {perr.get('message')} [tried {len(attempts)} server(s)]")
                db.session.refresh(order)
                msg = ("This number is out of stock with our supplier right now. Your payment is safe - please try again in a few minutes."
                       if no_stock else L.customer_error_for_status(perr.get("status")))
                return err(msg, 502, order=customer_json(order))
            _mark_uncertain(order.id, f"Provider result unknown ({perr.get('status')}): {perr.get('message')}")
            notify(f"ZENITH BOOST VIRTUAL NUMBER - SUBMISSION UNCERTAIN\nNumber order #{order.id}. Reconcile in admin before any retry.")
            db.session.refresh(order)
            return err(L.customer_error_for_status(0), 202, order=customer_json(order))

        try:
            raw = json.dumps(payload)[:20000]
        except (TypeError, ValueError):
            raw = None
        parsed = L.parse_session_payload(payload)
        if not parsed["raw_ok"]:
            _mark_uncertain(order.id, "Provider response had no session id or order number. Check the provider dashboard.", raw)
            notify(f"ZENITH BOOST VIRTUAL NUMBER - UNRECOGNISED PROVIDER RESPONSE\nNumber order #{order.id}. Admin review needed.")
            db.session.refresh(order)
            return err(L.customer_error_for_status(0), 202, order=customer_json(order))
        try:
            order.provider_session_id = parsed["provider_session_id"] or order.provider_session_id
            order.provider_order_number = parsed["provider_order_number"]
            order.provider_service_id = str(used_service_id)
            order.phone_number = parsed["phone_number"]
            order.country = str(parsed["country"])[:60] if parsed.get("country") else order.country
            order.activation_status = (parsed["status_text"] or ("active" if parsed["phone_number"] else "pending"))[:60]
            order.expires_at = parsed["expires_at"]  # None when the provider gives none: never invented
            order.activated_at = utcnow()
            order.provider_response = raw
            order.order_status = L.ST_ACTIVE
            order.last_error = None
            _store_messages(order, parsed["messages"])
            _apply_status(order, parsed)
            db.session.commit()
        except Exception:
            db.session.rollback()
            app.logger.exception("VN: provider session created but DB save failed (order %s)", order.id)
            _mark_uncertain(order.id, "Provider session was created but saving failed. Provider session id: %s" % parsed.get("provider_session_id"), raw)
            notify(f"ZENITH BOOST VIRTUAL NUMBER - DB SAVE FAILED after provider purchase\nNumber order #{order.id}. Reconcile immediately.")
            db.session.refresh(order)
            return err(L.customer_error_for_status(0), 202, order=customer_json(order))
        return jsonify({"message": "Your number is ready.", "order": customer_json(order)})

    @app.route("/api/virtual-numbers/orders/<int:order_id>/poll", methods=["POST"])
    @rate_limit("vn_poll", 60, 60)
    def vn_poll(order_id):
        user, e = auth_required()
        if e:
            return e
        order = own_order(order_id, user)
        if not order:
            return err("Order not found.", 404)
        sweep_stuck(order)
        if order.order_status != L.ST_ACTIVE or not (order.provider_session_id or order.provider_order_number):
            return jsonify({"order": customer_json(order), "polled": False})
        now = utcnow()
        if order.last_polled_at and (now - order.last_polled_at).total_seconds() < POLL_MIN_INTERVAL:
            return jsonify({"order": customer_json(order), "polled": False, "throttled": True})
        order.last_polled_at = now
        db.session.commit()
        if order.provider_session_id:  # documented poll endpoint
            payload, perr = nova_call(NOVA_NUMBERS_PATH + "/" + str(order.provider_session_id).replace("/", "") + "/poll", "POST", {}, timeout=15)
        else:  # no session id was returned: read the order itself (documented GET /orders/{number})
            payload, perr = nova_call("/orders/" + str(order.provider_order_number).replace("/", ""), timeout=15)
        if perr:
            log.warning("VN poll order=%s failed status=%s", order.id, perr.get("status"))
            return jsonify({"order": customer_json(order), "polled": False, "message": "Could not refresh messages just now. Your messages are saved - try again in a moment."})
        parsed = L.parse_session_payload(payload)
        if parsed["phone_number"] and not order.phone_number:
            order.phone_number = parsed["phone_number"]
        if parsed["provider_session_id"] and not order.provider_session_id and not NO.query.filter(NO.provider_session_id == parsed["provider_session_id"], NO.id != order.id).first():
            order.provider_session_id = parsed["provider_session_id"]
        _store_messages(order, parsed["messages"])
        _apply_status(order, parsed)
        db.session.flush()
        # Code received: tell the supplier we are finished (documented: POST /numbers/sessions/{id}/done) and close the order.
        if order.order_status == L.ST_ACTIVE and any(m["otp"] for m in parsed["messages"]):
            if order.provider_session_id:
                _, derr = nova_call(NOVA_NUMBERS_PATH + "/" + str(order.provider_session_id).replace("/", "") + "/done", "POST", {}, timeout=15)
                if derr:
                    log.warning("VN done order=%s failed status=%s", order.id, derr.get("status"))
            order.order_status = L.ST_COMPLETED
            order.activation_status = "code received"
        if order.order_status == L.ST_ACTIVE and order.expires_at and utcnow() > order.expires_at:
            has_msg = NM.query.filter_by(number_order_id=order.id).count() > 0
            order.order_status = L.ST_COMPLETED if has_msg else L.ST_EXPIRED
            if not has_msg and order.refund_status == "None":
                order.refund_status = "Review Required"
        db.session.commit()
        return jsonify({"order": customer_json(order), "polled": True})

    @app.route("/api/virtual-numbers/orders/<int:order_id>/cancel", methods=["POST"])
    @rate_limit("vn_cancel", 10, 300)
    def vn_cancel(order_id):
        user, e = auth_required()
        if e:
            return e
        order = own_order(order_id, user)
        if not order:
            return err("Order not found.", 404)
        if order.order_status == L.ST_AWAITING_PAYMENT:
            n = NO.query.filter(NO.id == order.id, NO.order_status == L.ST_AWAITING_PAYMENT).update({"order_status": L.ST_CANCELLED}, synchronize_session=False)
            db.session.commit()
            db.session.refresh(order)
            return jsonify({"message": "Order cancelled.", "order": customer_json(order)})
        if order.order_status != L.ST_ACTIVE or not order.provider_session_id:
            return err("This activation cannot be cancelled.", 409, order=customer_json(order))
        if NM.query.filter_by(number_order_id=order.id).count():
            return err("This number has already received a message, so it can no longer be cancelled.", 409, order=customer_json(order))
        payload, perr = nova_call(NOVA_NUMBERS_PATH + "/" + str(order.provider_session_id).replace("/", "") + "/cancel", "POST", {}, timeout=15)
        if perr:
            return err("We could not cancel this activation right now. It may not be cancellable.", 502, order=customer_json(order))
        parsed = L.parse_session_payload(payload)
        order.order_status = L.ST_CANCELLED
        order.activation_status = (parsed.get("status_text") or "cancelled")[:60]
        # A cancel does NOT imply an automatic refund: an admin reviews it.
        order.refund_status = "Review Required"
        db.session.commit()
        notify(f"ZENITH BOOST VIRTUAL NUMBER cancelled\nNumber order #{order.id} by {user.email}. Refund review required.")
        return jsonify({"message": "Activation cancelled. Our team will review any refund due.", "order": customer_json(order)})

    # -------------------------------------------------------------- admin
    STATE_FILTERS = {
        "pending_payment": lambda: NO.order_status == L.ST_AWAITING_PAYMENT,
        "submitted": lambda: NO.order_status == L.ST_PAYMENT_SUBMITTED,
        "awaiting_get_number": lambda: NO.order_status == L.ST_READY,
        "active": lambda: NO.order_status == L.ST_ACTIVE,
        "completed": lambda: NO.order_status == L.ST_COMPLETED,
        "failed": lambda: NO.order_status == L.ST_FAILED,
        "uncertain": lambda: NO.order_status.in_([L.ST_UNCERTAIN, L.ST_SUBMITTING]),
        "cancelled": lambda: NO.order_status == L.ST_CANCELLED,
        "expired": lambda: NO.order_status == L.ST_EXPIRED,
        "rejected": lambda: NO.order_status == L.ST_PAYMENT_REJECTED,
        "refund_review": lambda: NO.refund_status == "Review Required",
    }

    @app.route("/api/admin/virtual-numbers/status")
    def vn_admin_status():
        admin, e = admin_required()
        if e:
            return e
        import os
        counts = {k: NO.query.filter(f()).count() for k, f in STATE_FILTERS.items()}
        return jsonify({
            "configured": bool(os.environ.get("MONEYCODES_KEY", "").strip()),
            "mode": os.environ.get("MONEYCODES_MODE", "sandbox").strip().lower(), "live_ready": nova_live(),
            "markup_percent": 100, "multiplier": 2, "module": "Virtual Numbers", "counts": counts, "total": NO.query.count(),
            "message": "Virtual-number supplier connection is ready." if nova_live() else "Set MONEYCODES_MODE=live and configure the live key in Render.",
        })

    @app.route("/api/admin/virtual-numbers/orders")
    def vn_admin_orders():
        admin, e = admin_required()
        if e:
            return e
        q = NO.query
        state = request.args.get("state", "all")
        if state in STATE_FILTERS:
            q = q.filter(STATE_FILTERS[state]())
        term = request.args.get("q", "").strip()
        if term:
            like = f"%{term}%"
            q = q.join(User, User.id == NO.user_id).filter(or_(NO.service_name.ilike(like), User.email.ilike(like), NO.phone_number.ilike(like), NO.provider_order_number.ilike(like)))
        rows = q.order_by(NO.created_at.desc()).limit(300).all()
        pays = {p.number_order_id: p for p in NP.query.filter(NP.number_order_id.in_([r.id for r in rows])).all()} if rows else {}
        users = {u.id: u for u in User.query.filter(User.id.in_({r.user_id for r in rows})).all()} if rows else {}
        out = []
        for r in rows:
            sweep_stuck(r)
            j = admin_json(r, pays.get(r.id))
            u = users.get(r.user_id)
            j["customer"], j["username"] = (u.email, u.username) if u else ("", "")
            out.append(j)
        return jsonify({"orders": out})

    @app.route("/api/admin/virtual-numbers/orders/<int:order_id>")
    def vn_admin_order(order_id):
        admin, e = admin_required()
        if e:
            return e
        o = db.session.get(NO, order_id)
        if not o:
            return err("Order not found.", 404)
        return jsonify({"order": admin_json(o, detail=True)})

    @app.route("/api/admin/virtual-numbers/payments")
    def vn_admin_payments():
        admin, e = admin_required()
        if e:
            return e
        q = NP.query
        status = request.args.get("status", "")
        if status in (L.PAY_PENDING, L.PAY_SUBMITTED, L.PAY_VERIFIED, L.PAY_REJECTED):
            q = q.filter(NP.status == status)
        rows = q.order_by(NP.submitted_at.desc().nullslast(), NP.created_at.desc()).limit(300).all()
        orders = {o.id: o for o in NO.query.filter(NO.id.in_([p.number_order_id for p in rows])).all()} if rows else {}
        users = {u.id: u for u in User.query.filter(User.id.in_({o.user_id for o in orders.values()})).all()} if orders else {}
        out = []
        for p in rows:
            o = orders.get(p.number_order_id)
            if not o:
                continue
            u = users.get(o.user_id)
            out.append({"id": p.id, "order_id": o.id, "customer": u.email if u else "", "username": u.username if u else "",
                        "service_name": o.service_name, "country": o.country, "amount_ngn": L.kobo_to_naira(p.amount_kobo),
                        "payment_code": p.payment_code, "payment_reference": p.payment_reference, "sender_name": p.sender_name,
                        "payment_note": p.payment_note, "status": p.status, "order_status": o.order_status, "admin_note": p.admin_note,
                        "created_at": iso(p.created_at), "submitted_at": iso(p.submitted_at), "verified_at": iso(p.verified_at)})
        return jsonify({"payments": out})

    @app.route("/api/admin/virtual-numbers/payments/<int:payment_id>/confirm", methods=["POST"])
    @rate_limit("vn_admin_confirm", 60, 60)
    def vn_admin_confirm(payment_id):
        admin, e = admin_required()
        if e:
            return e
        pay = db.session.get(NP, payment_id)
        if not pay:
            return err("Payment not found.", 404)
        order = db.session.get(NO, pay.number_order_id)
        if pay.amount_kobo != order.customer_price_kobo:
            return err("Payment amount does not match the order snapshot. Not confirmed.", 409)
        note = str(parse_json().get("admin_note") or "")[:1000]
        # NOTE: confirming never contacts the provider and never buys a number.
        n = NP.query.filter(NP.id == pay.id, NP.status == L.PAY_SUBMITTED).update(
            {"status": L.PAY_VERIFIED, "verified_at": utcnow(), "verified_by": admin.id, "admin_note": note}, synchronize_session=False)
        if not n:
            db.session.rollback()
            db.session.refresh(pay)
            if pay.status == L.PAY_VERIFIED:
                return jsonify({"message": "Payment was already verified.", "status": pay.status})
            return err("Only submitted payments can be confirmed.", 409)
        NO.query.filter(NO.id == order.id, NO.order_status == L.ST_PAYMENT_SUBMITTED).update(
            {"payment_status": L.PAY_VERIFIED, "order_status": L.ST_READY}, synchronize_session=False)
        db.session.commit()
        return jsonify({"message": "Payment verified. The customer can now tap Get Number.", "status": L.PAY_VERIFIED})

    @app.route("/api/admin/virtual-numbers/payments/<int:payment_id>/reject", methods=["POST"])
    @rate_limit("vn_admin_reject", 60, 60)
    def vn_admin_reject(payment_id):
        admin, e = admin_required()
        if e:
            return e
        pay = db.session.get(NP, payment_id)
        if not pay:
            return err("Payment not found.", 404)
        reason = str(parse_json().get("admin_note") or parse_json().get("reason") or "").strip()[:1000]
        if len(reason) < 3:
            return err("Enter a reason for rejecting this payment.", 400)
        n = NP.query.filter(NP.id == pay.id, NP.status.in_([L.PAY_SUBMITTED, L.PAY_PENDING])).update({"status": L.PAY_REJECTED, "admin_note": reason}, synchronize_session=False)
        if not n:
            db.session.rollback()
            return err("A verified or already-rejected payment cannot be rejected.", 409)
        NO.query.filter(NO.id == pay.number_order_id, NO.payment_status != L.PAY_VERIFIED).update(
            {"payment_status": L.PAY_REJECTED, "order_status": L.ST_PAYMENT_REJECTED}, synchronize_session=False)
        db.session.commit()
        return jsonify({"message": "Payment rejected. The customer will see the reason.", "status": L.PAY_REJECTED})

    @app.route("/api/admin/virtual-numbers/orders/<int:order_id>/note", methods=["POST"])
    def vn_admin_note(order_id):
        admin, e = admin_required()
        if e:
            return e
        o = db.session.get(NO, order_id)
        if not o:
            return err("Order not found.", 404)
        note = str(parse_json().get("note") or "").strip()[:2000]
        stamp = utcnow().strftime("%Y-%m-%d %H:%M")
        o.admin_note = ((o.admin_note + "\n") if o.admin_note else "") + f"[{stamp} {admin.username}] {note}"
        db.session.commit()
        return jsonify({"message": "Note added.", "admin_note": o.admin_note})

    @app.route("/api/admin/virtual-numbers/orders/<int:order_id>/refund", methods=["POST"])
    def vn_admin_refund(order_id):
        """Records a refund that the admin has ALREADY paid out manually. Moves no money."""
        admin, e = admin_required()
        if e:
            return e
        o = db.session.get(NO, order_id)
        if not o:
            return err("Order not found.", 404)
        data = parse_json()
        if o.payment_status != L.PAY_VERIFIED:
            return err("Only verified payments can be refunded.", 409)
        try:
            amount = int(round(float(data.get("amount_ngn", L.kobo_to_naira(o.customer_price_kobo))) * 100))
        except (TypeError, ValueError):
            return err("Enter a valid refund amount.", 400)
        if not 0 < amount <= o.customer_price_kobo:
            return err("Refund amount must be between 0 and the order price.", 400)
        o.refund_status, o.refunded_kobo = "Refunded", amount
        o.refund_note = str(data.get("note") or "").strip()[:1000] or None
        db.session.commit()
        return jsonify({"message": "Manual refund recorded.", "order": admin_json(o)})

    @app.route("/api/admin/virtual-numbers/orders/<int:order_id>/resolve", methods=["POST"])
    def vn_admin_resolve(order_id):
        """Admin decision on a Submission Uncertain / Failed order after checking the provider."""
        admin, e = admin_required()
        if e:
            return e
        o = db.session.get(NO, order_id)
        if not o:
            return err("Order not found.", 404)
        data = parse_json()
        action = data.get("action")
        if action == "not_purchased":
            if o.order_status not in (L.ST_UNCERTAIN, L.ST_FAILED) or o.provider_session_id:
                return err("Only an uncertain order with no linked provider session can be reopened.", 409)
            o.order_status, o.last_error = L.ST_READY, "Admin confirmed nothing was purchased; customer may tap Get Number again."
        elif action == "mark_failed":
            if o.order_status in (L.ST_ACTIVE, L.ST_COMPLETED):
                return err("Active or completed orders cannot be marked failed.", 409)
            o.order_status = L.ST_FAILED
            if o.refund_status == "None":
                o.refund_status = "Review Required"
        elif action == "link_provider":
            number = str(data.get("provider_order_number") or "").strip()[:100]
            if not number:
                return err("Enter the provider order number.", 400)
            payload, perr = nova_call("/orders/" + number.replace("/", ""), timeout=15)
            if perr:
                return err("Provider lookup failed: " + str(perr.get("message")), 502)
            sess = str(data.get("provider_session_id") or "").strip()[:100] or None
            phone = str(data.get("phone_number") or "").strip()[:40] or None
            if sess and NO.query.filter(NO.provider_session_id == sess, NO.id != o.id).first():
                return err("That provider session is already linked to another order.", 409)
            o.provider_order_number = number
            o.provider_session_id = sess or o.provider_session_id
            o.phone_number = phone or o.phone_number
            remote = payload.get("order") if isinstance(payload, dict) and isinstance(payload.get("order"), dict) else {}
            o.activation_status = str(remote.get("status") or "")[:60] or o.activation_status
            if o.provider_session_id and o.phone_number and o.order_status in (L.ST_UNCERTAIN, L.ST_FAILED):
                o.order_status, o.activated_at = L.ST_ACTIVE, utcnow()
        else:
            return err("Unknown action.", 400)
        stamp = utcnow().strftime("%Y-%m-%d %H:%M")
        o.admin_note = ((o.admin_note + "\n") if o.admin_note else "") + f"[{stamp} {admin.username}] resolve:{action} {str(data.get('note') or '')[:300]}"
        db.session.commit()
        return jsonify({"message": "Order updated.", "order": admin_json(o, detail=True)})

    @app.route("/api/admin/virtual-numbers/reconcile", methods=["POST"])
    @rate_limit("vn_reconcile", 30, 60)
    def vn_admin_reconcile():
        admin, e = admin_required()
        if e:
            return e
        data = parse_json()
        order_number = str(data.get("provider_order_number") or "").strip()
        if not order_number and data.get("order_id"):
            o = db.session.get(NO, int(data["order_id"])) if str(data["order_id"]).isdigit() else None
            order_number = (o.provider_order_number or "") if o else ""
        if order_number:
            payload, perr = nova_call("/orders/" + order_number.replace("/", ""), timeout=15)
            if perr:
                return err("Provider lookup failed: " + str(perr.get("message")), 502)
            return jsonify({"mode": "single", "provider_order": payload.get("order", payload) if isinstance(payload, dict) else payload})
        payload, perr = nova_call("/orders", timeout=20)
        if perr:
            return err("Provider order list failed: " + str(perr.get("message")), 502)
        rows = payload.get("orders") if isinstance(payload, dict) else payload
        rows = rows if isinstance(rows, list) else []
        known = {r[0] for r in db.session.query(NO.provider_order_number).filter(NO.provider_order_number.isnot(None)).all()}
        out = []
        for r in rows[:200]:
            if isinstance(r, dict):
                num = str(r.get("number") or r.get("order_number") or "")
                out.append({"number": num, "status": r.get("status"), "total_ngn": (float(r["total_minor"]) / 100.0) if isinstance(r.get("total_minor"), (int, float)) else None,
                            "type": r.get("type"), "created_at": r.get("created_at"), "linked": num in known})
        return jsonify({"mode": "list", "provider_orders": out, "note": "Orders marked linked=false are not attached to any local order."})

    return {"NumberOrder": NO, "NumberPaymentVerification": NP, "NumberActivationMessage": NM}
