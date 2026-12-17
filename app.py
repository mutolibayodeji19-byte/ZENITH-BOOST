import csv
import io
import json
import hashlib
import os
import threading
import time
import uuid
from datetime import datetime, timezone
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse, quote
from urllib.request import Request, urlopen

from flask import Flask, Response, jsonify, request, send_from_directory, session
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import inspect, text
from werkzeug.security import check_password_hash, generate_password_hash

API_BASE = "https://www.lytax.name.ng/api/v1"
CACHE_SECONDS = 110
PRICE_MULTIPLIER = 1.5  # Existing Lytax pricing
FIXED_MARKUP_PERCENT = 50.0  # Existing Lytax markup
NOVA_API_BASE = "https://www.novasolution.ng/api/v1"
NOVA_PRICE_MULTIPLIER = 2.0  # NovaSolution 100% markup

app = Flask(__name__, static_folder=".", static_url_path="")
DATABASE_URL = os.environ.get("DATABASE_URL", "sqlite:///zenith_boost.db")
if DATABASE_URL.startswith("postgres://"):
    DATABASE_URL = DATABASE_URL.replace("postgres://", "postgresql+psycopg://", 1)
elif DATABASE_URL.startswith("postgresql://"):
    DATABASE_URL = DATABASE_URL.replace("postgresql://", "postgresql+psycopg://", 1)

app.config.update(
    SECRET_KEY=os.environ.get("SECRET_KEY"),
    SQLALCHEMY_DATABASE_URI=DATABASE_URL,
    SQLALCHEMY_TRACK_MODIFICATIONS=False,
    SQLALCHEMY_ENGINE_OPTIONS={"pool_pre_ping": True},
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="None",
    SESSION_COOKIE_SECURE=os.environ.get("COOKIE_SECURE", "true").lower() == "true",
)
if not app.config["SECRET_KEY"]:
    raise RuntimeError("SECRET_KEY environment variable is missing.")
if not os.environ.get("API_KEY"):
    app.logger.warning("API_KEY is not configured; API-backed features will remain unavailable.")

db = SQLAlchemy(app)


def utcnow():
    return datetime.now(timezone.utc)


class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(40), unique=True, nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)
    password = db.Column(db.String(255), nullable=False)
    is_admin = db.Column(db.Boolean, nullable=False, default=False)
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow)


class Order(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False, index=True)
    platform = db.Column(db.String(40), nullable=False)
    service = db.Column(db.String(180), nullable=False)
    link = db.Column(db.String(1000), nullable=False)
    quantity = db.Column(db.Integer, nullable=False)
    status = db.Column(db.String(60), nullable=False, default="Submitting")
    request_id = db.Column(db.String(36), unique=True, nullable=False)
    upstream_order_id = db.Column(db.String(100), unique=True)
    charge = db.Column(db.Float)
    customer_total = db.Column(db.Float)
    provider_service_id = db.Column(db.String(100))
    remains = db.Column(db.Integer)
    comments = db.Column(db.Text)
    started_at = db.Column(db.String(80))
    finished_at = db.Column(db.String(80))
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow)


class Service(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    service_key = db.Column(db.String(100), unique=True, nullable=False)
    platform = db.Column(db.String(60), nullable=False)
    name = db.Column(db.String(180), nullable=False)
    category = db.Column(db.String(100), nullable=False)
    min_quantity = db.Column(db.Integer, default=1, nullable=False)
    max_quantity = db.Column(db.Integer, default=100000000, nullable=False)
    price_per_1000 = db.Column(db.Float, default=0, nullable=False)
    fulfillment_type = db.Column(db.String(30), default="api", nullable=False)
    provider_service_id = db.Column(db.String(100))
    refill = db.Column(db.Boolean, default=False, nullable=False)
    currency = db.Column(db.String(8), default="NGN", nullable=False)
    active = db.Column(db.Boolean, default=True, nullable=False)


class Setting(db.Model):
    key = db.Column(db.String(80), primary_key=True)
    value = db.Column(db.String(255), nullable=False)


class PaymentVerification(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    order_id = db.Column(db.Integer, db.ForeignKey("order.id"), unique=True, nullable=False)
    status = db.Column(db.String(30), default="Pending", nullable=False)
    payment_code = db.Column(db.String(32), unique=True, nullable=False)
    amount = db.Column(db.Float, nullable=False, default=0)
    payment_reference = db.Column(db.String(150))
    sender_name = db.Column(db.String(120))
    payment_note = db.Column(db.String(500))
    admin_note = db.Column(db.Text)
    submitted_at = db.Column(db.DateTime(timezone=True))
    verified_at = db.Column(db.DateTime(timezone=True))
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow)


class Fulfillment(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    order_id = db.Column(db.Integer, db.ForeignKey("order.id"), nullable=False, unique=True)
    mode = db.Column(db.String(30), nullable=False, default="api")
    status = db.Column(db.String(30), default="Queued")
    provider = db.Column(db.String(100))
    campaign_notes = db.Column(db.Text)
    evidence_url = db.Column(db.String(500))
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow)
    updated_at = db.Column(db.DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class Announcement(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(160), nullable=False)
    body = db.Column(db.Text, nullable=False)
    active = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow)
    updated_at = db.Column(db.DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class TelegramSupportLink(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    admin_message_id = db.Column(db.Integer, unique=True, nullable=False, index=True)
    customer_chat_id = db.Column(db.String(80), nullable=False, index=True)
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow)


class FulfillmentLog(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    order_id = db.Column(db.Integer, nullable=False)
    action = db.Column(db.String(100), nullable=False)
    details = db.Column(db.Text)
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow)


with app.app_context():
    db.create_all()
    migrations = {
        "user": {"is_admin": "BOOLEAN NOT NULL DEFAULT FALSE"},
        "order": {
            "request_id": "VARCHAR(36)", "upstream_order_id": "VARCHAR(100)",
            "charge": "FLOAT", "customer_total": "FLOAT", "provider_service_id": "VARCHAR(100)", "remains": "INTEGER", "comments": "TEXT", "started_at": "VARCHAR(80)",
            "finished_at": "VARCHAR(80)",
        },
        "service": {"refill": "BOOLEAN NOT NULL DEFAULT FALSE", "currency": "VARCHAR(8) NOT NULL DEFAULT 'NGN'"},
        "payment_verification": {
            "payment_code": "VARCHAR(32)", "amount": "FLOAT NOT NULL DEFAULT 0",
            "sender_name": "VARCHAR(120)", "payment_note": "VARCHAR(500)", "submitted_at": "TIMESTAMP"
        },
    }
    inspector = inspect(db.engine)
    for table, columns in migrations.items():
        existing = {c["name"] for c in inspector.get_columns(table)}
        for name, definition in columns.items():
            if name not in existing:
                db.session.execute(text(f'ALTER TABLE "{table}" ADD COLUMN "{name}" {definition}'))
    db.session.commit()
    if db.engine.dialect.name == "postgresql":
        db.session.execute(text('ALTER TABLE "order" ALTER COLUMN service TYPE VARCHAR(255)'))
        db.session.execute(text('ALTER TABLE "order" ALTER COLUMN platform TYPE VARCHAR(60)'))
        db.session.execute(text('ALTER TABLE "order" ALTER COLUMN link TYPE VARCHAR(1000)'))
        db.session.execute(text('ALTER TABLE "order" ALTER COLUMN status TYPE VARCHAR(60)'))
        db.session.execute(text('ALTER TABLE service ALTER COLUMN name TYPE VARCHAR(180)'))
        db.session.execute(text('ALTER TABLE service ALTER COLUMN platform TYPE VARCHAR(60)'))
        db.session.execute(text('ALTER TABLE service ALTER COLUMN category TYPE VARCHAR(100)'))
    db.session.commit()
    db.session.execute(text('CREATE UNIQUE INDEX IF NOT EXISTS uq_order_request_id ON "order" (request_id)'))
    db.session.execute(text('CREATE UNIQUE INDEX IF NOT EXISTS uq_order_upstream_id ON "order" (upstream_order_id)'))
    db.session.execute(text('CREATE UNIQUE INDEX IF NOT EXISTS uq_payment_code ON payment_verification (payment_code)'))
    db.session.commit()
    admin_email = os.environ.get("ADMIN_EMAIL", "").strip().lower()
    if admin_email:
        owner = User.query.filter_by(email=admin_email).first()
        if owner and not owner.is_admin:
            owner.is_admin = True
            db.session.commit()


_catalog_lock = threading.Lock()
_catalog_cache = {"expires": 0, "items": None}


def provider_error_message(code, payload=None):
    payload = payload or {}
    if code == 400:
        return str(payload.get("error") or "The service refused this order.")
    return {
        401: "The service connection could not authenticate. Contact the panel owner.",
        402: "The panel's service balance is insufficient. Please contact the panel owner to fund the balance.",
        403: "The service connection is unavailable. Contact the panel owner.",
        409: "The service account is temporarily unavailable. Contact the panel owner.",
        429: "Too many requests. Please wait a moment and try again.",
        503: "Services are temporarily unavailable. Please try again shortly.",
    }.get(code, "The request could not be completed. Please try again later.")


def api_call(path, method="GET", body=None):
    key = os.environ.get("API_KEY", "").strip()
    if not key:
        return None, {"status": 503, "message": "The service connection is not configured yet.", "retry_safe": True}
    headers = {"Authorization": f"Bearer {key}", "Accept": "application/json"}
    data = None
    if body is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(body).encode("utf-8")
    req = Request(API_BASE + path, data=data, headers=headers, method=method)
    try:
        with urlopen(req, timeout=25) as result:
            payload = json.loads(result.read().decode("utf-8"))
            return payload, None
    except HTTPError as exc:
        try:
            payload = json.loads(exc.read().decode("utf-8"))
        except Exception:
            payload = {}
        code = exc.code
        message = provider_error_message(code, payload)
        return None, {"status": code, "message": message, "retry_safe": True}
    except (URLError, TimeoutError):
        return None, {"status": 503, "message": "Could not connect to the service. The submission may still be processing; check your orders before retrying.", "retry_safe": False}
    except (ValueError, UnicodeDecodeError):
        return None, {"status": 502, "message": "The service returned an invalid response."}


# Fixed 50% markup: customer selling price is 1.5x provider price.
# The old database Setting value is intentionally ignored.
def markup_percent():
    return FIXED_MARKUP_PERCENT


def selling_price(provider_price):
    return round(float(provider_price) * PRICE_MULTIPLIER, 4)


def nova_mode_live():
    return os.environ.get("MONEYCODES_MODE", "sandbox").strip().lower() == "live" and os.environ.get("MONEYCODES_KEY", "").strip().startswith(("sk_live_", "cp_live_"))


def nova_api_call(path, method="GET", body=None, idempotency_key=None):
    key = os.environ.get("MONEYCODES_KEY", "").strip()
    if not key:
        return None, {"status": 503, "message": "NovaSolution API key is not configured."}
    headers = {"Authorization": f"Bearer {key}", "Accept": "application/json"}
    data = None
    if body is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(body).encode("utf-8")
    if idempotency_key:
        headers["Idempotency-Key"] = str(idempotency_key)
    req = Request(NOVA_API_BASE + path, data=data, headers=headers, method=method)
    try:
        with urlopen(req, timeout=30) as response:
            raw = response.read().decode("utf-8")
            return (json.loads(raw) if raw else {}), None
    except HTTPError as exc:
        try:
            payload = json.loads(exc.read().decode("utf-8"))
        except Exception:
            payload = {}
        message = str(payload.get("message") or payload.get("error") or f"NovaSolution returned HTTP {exc.code}.")
        return None, {"status": exc.code, "message": message, "retry_safe": exc.code in (400, 401, 403, 404, 409, 422, 429)}
    except (URLError, TimeoutError) as exc:
        return None, {"status": 503, "message": "Could not reach NovaSolution. Check provider order status before retrying.", "retry_safe": False}
    except (ValueError, UnicodeDecodeError):
        return None, {"status": 502, "message": "NovaSolution returned an invalid response.", "retry_safe": False}


def fetch_nova_catalog():
    if not nova_mode_live():
        return [], None
    all_rows = []
    page = 1
    for _ in range(10):
        payload, error = nova_api_call(f"/catalog/smm?page={page}&per_page=80")
        if error:
            return (all_rows, error) if all_rows else (None, error)
        services = payload.get("services")
        if not isinstance(services, list):
            return (all_rows, {"status": 502, "message": "NovaSolution catalogue response did not contain a services list."}) if all_rows else (None, {"status": 502, "message": "NovaSolution catalogue response did not contain a services list."})
        categories = payload.get("categories") if isinstance(payload.get("categories"), list) else []
        default_category = str(categories[0]) if len(categories) == 1 else "Social Media"
        for item in services:
            try:
                raw_id = str(item["id"])
                minor = float(item["price_minor"])
                if minor < 0:
                    continue
                billing = str(item.get("billing_unit") or "per_thousand").lower()
                if billing not in ("per_thousand", "per_1000", "1000"):
                    continue
                provider_ngn = minor / 100.0  # Nova prices are NGN kobo per 1,000.
                name = str(item.get("name") or "NovaSolution service")[:180]
                category = str(item.get("category") or item.get("platform") or default_category)[:100]
                platform = str(item.get("platform") or category or "Social Media")[:60]
                all_rows.append({
                    "id": "nova:" + raw_id,
                    "provider_id": raw_id,
                    "provider": "novasolution",
                    "name": name,
                    "platform": platform,
                    "category": category,
                    "base_price_per_1000": provider_ngn,
                    "price_per_1000": round(provider_ngn * NOVA_PRICE_MULTIPLIER, 4),
                    "currency": "NGN",
                    "min": int(item.get("min_qty") or 1),
                    "max": int(item.get("max_qty") or 100000000),
                    "refill": bool(item.get("refill", False)),
                })
            except (KeyError, TypeError, ValueError):
                continue
        has_more = bool(payload.get("has_more"))
        if not has_more:
            break
        page += 1
    return all_rows, None


def refresh_catalog(force=False):
    now = time.monotonic()
    with _catalog_lock:
        if not force and _catalog_cache["items"] is not None and now < _catalog_cache["expires"]:
            return _catalog_cache["items"], None

        combined = []
        errors = []
        lytax_payload, lytax_error = api_call("/services")
        if not lytax_error:
            remote = lytax_payload.get("services")
            if isinstance(remote, list):
                for item in remote:
                    try:
                        sid = str(item["id"])
                        price = float(item["price_per_1000"])
                        row = Service.query.filter_by(service_key=sid).first()
                        if row is None:
                            row = Service(service_key=sid, platform=str(item.get("platform") or "Other"), name=str(item.get("name") or "Service"), category=str(item.get("category") or "Other"), min_quantity=int(item.get("min") or 1), max_quantity=int(item.get("max") or 100000000), price_per_1000=price, provider_service_id=sid, refill=bool(item.get("refill")), currency=str(item.get("currency") or "NGN"), active=True)
                            db.session.add(row)
                        else:
                            row.platform = str(item.get("platform") or "Other")
                            row.name = str(item.get("name") or "Service")
                            row.category = str(item.get("category") or "Other")
                            row.min_quantity = int(item.get("min") or 1)
                            row.max_quantity = int(item.get("max") or 100000000)
                            row.price_per_1000 = price
                            row.provider_service_id = sid
                            row.refill = bool(item.get("refill"))
                            row.currency = str(item.get("currency") or "NGN")
                            row.active = True
                        combined.append({"id": sid, "name": row.name, "platform": row.platform, "category": row.category, "price_per_1000": selling_price(price), "base_price_per_1000": price, "currency": row.currency, "min": row.min_quantity, "max": row.max_quantity, "refill": row.refill, "provider": "lytax"})
                    except (KeyError, TypeError, ValueError):
                        continue
            else:
                errors.append({"status": 502, "message": "Lytax catalogue response was invalid."})
        else:
            errors.append(lytax_error)

        # NovaSolution Virtual Numbers is a separate catalogue and is never mixed into Lytax SMM services.

        if combined:
            db.session.commit()
            _catalog_cache["items"] = combined
            _catalog_cache["expires"] = now + CACHE_SECONDS
            return combined, None
        if _catalog_cache["items"] is not None:
            return _catalog_cache["items"], None
        return None, (errors[0] if errors else {"status": 503, "message": "No provider catalogues are currently available."})


def current_user():
    uid = session.get("user_id")
    return db.session.get(User, uid) if uid else None


def auth_required():
    user = current_user()
    if user is None:
        return None, (jsonify({"message": "Please log in first."}), 401)
    return user, None


def admin_required():
    user, error = auth_required()
    if error:
        return None, error
    if not user.is_admin:
        return None, (jsonify({"message": "Administrator access required."}), 403)
    return user, None


def order_json(order):
    payment = PaymentVerification.query.filter_by(order_id=order.id).first()
    return {"id": order.id, "upstream_id": order.upstream_order_id, "provider": ("NovaSolution" if str(order.provider_service_id or "").startswith("nova:") else "Lytax"), "platform": order.platform, "service": order.service, "link": order.link, "quantity": order.quantity, "charge": order.charge, "customer_total": order.customer_total, "status": order.status, "remains": order.remains, "started_at": order.started_at, "finished_at": order.finished_at, "payment": ({"status": payment.status, "payment_code": payment.payment_code, "amount": payment.amount, "payment_reference": payment.payment_reference, "sender_name": payment.sender_name, "submitted_at": payment.submitted_at.isoformat() if payment.submitted_at else None} if payment else None), "created_at": order.created_at.isoformat() if order.created_at else None}


def payment_instructions():
    name = os.environ.get("BANK_ACCOUNT_NAME", "").strip()
    number = os.environ.get("BANK_ACCOUNT_NUMBER", "").strip()
    bank = os.environ.get("BANK_NAME", "").strip()
    if not (name and number and bank):
        return None
    return {"bank_name": bank, "account_name": name, "account_number": number, "method": "Bank transfer"}


def send_telegram_alert(message):
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    if not token or not chat_id:
        return
    try:
        from urllib.parse import urlencode
        data = urlencode({"chat_id": chat_id, "text": message}).encode("utf-8")
        req = Request(f"https://api.telegram.org/bot{token}/sendMessage", data=data, method="POST")
        with urlopen(req, timeout=8) as response:
            response.read()
    except Exception:
        app.logger.exception("Telegram payment notification failed")


def submit_paid_order(order):
    if order.upstream_order_id:
        return True, None
    if order.status == "Submission uncertain":
        return False, {"message": "Provider submission is uncertain. Check the provider panel before retrying to avoid a duplicate."}
    is_nova = str(order.provider_service_id or "").startswith("nova:")
    if is_nova:
        if not nova_mode_live():
            return False, {"message": "NovaSolution live ordering is disabled. Check MONEYCODES_MODE=live and the sk_live_ key."}
        nova_service_id = str(order.provider_service_id).split(":", 1)[1]
        body = {"type": "smm", "item_id": nova_service_id, "quantity": order.quantity, "payload": {"link": order.link}}
        order.status = "Submitting to NovaSolution"
        db.session.commit()
        payload, api_error = nova_api_call("/orders", "POST", body, idempotency_key=order.request_id)
        if api_error:
            order.status = "Submission uncertain" if not api_error.get("retry_safe") else "Submission failed"
            db.session.commit()
            return False, api_error
        remote = payload.get("order") or payload.get("data") or payload
        remote_id = remote.get("orderNumber") or remote.get("order_number") or remote.get("number") or remote.get("id")
        if remote_id is None:
            order.status = "Submission uncertain"
            db.session.commit()
            return False, {"message": "NovaSolution response did not include an order number. Check the provider dashboard before retrying."}
        order.upstream_order_id = "nova:" + str(remote_id)
        order.charge = float(remote.get("charge", remote.get("price", 0)) or 0)
        order.status = str(remote.get("status") or "Pending")
        db.session.commit()
        return True, None

    body = {"service": order.provider_service_id, "link": order.link, "quantity": order.quantity, "request_id": order.request_id}
    if order.comments:
        body["comments"] = order.comments
    order.status = "Submitting to provider"
    db.session.commit()
    payload, api_error = api_call("/orders", "POST", body)
    if api_error:
        if api_error.get("status") == 400:
            order.status = "Provider rejected"
        else:
            order.status = "Submission uncertain" if not api_error.get("retry_safe") else "Submission failed"
        db.session.commit()
        return False, api_error
    remote = payload.get("order") or {}
    if remote.get("id") is None:
        order.status = "Submission uncertain"
        db.session.commit()
        return False, {"message": "Provider response did not include an order ID. Check the provider panel before retrying."}
    order.upstream_order_id = str(remote["id"])
    order.charge = float(remote.get("charge", 0) or 0)
    order.quantity = int(remote.get("quantity", order.quantity) or order.quantity)
    order.status = str(remote.get("status") or "Pending")
    db.session.commit()
    return True, None


def telegram_api(method, payload):
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    if not token:
        raise RuntimeError("TELEGRAM_BOT_TOKEN is not configured")
    data = json.dumps(payload).encode("utf-8")
    req = Request(f"https://api.telegram.org/bot{token}/{method}", data=data, headers={"Content-Type": "application/json"}, method="POST")
    with urlopen(req, timeout=12) as response:
        result = json.loads(response.read().decode("utf-8"))
    if not result.get("ok"):
        raise RuntimeError(result.get("description", "Telegram API request failed"))
    return result.get("result")


def telegram_webhook_secret():
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    return hashlib.sha256((token + "|zenith-boost-support").encode()).hexdigest()[:40] if token else ""


@app.route("/api/telegram/webhook", methods=["POST"])
def telegram_webhook():
    expected = telegram_webhook_secret()
    supplied = request.headers.get("X-Telegram-Bot-Api-Secret-Token", "")
    if not expected or supplied != expected:
        return jsonify({"ok": False}), 403
    update = request.get_json(silent=True) or {}
    message = update.get("message") or update.get("edited_message") or {}
    chat = message.get("chat") or {}
    chat_id = str(chat.get("id", ""))
    text_value = (message.get("text") or message.get("caption") or "").strip()
    if not chat_id or not text_value:
        return jsonify({"ok": True})

    admin_chat_id = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    message_id = message.get("message_id")
    if chat_id == admin_chat_id:
        replied = message.get("reply_to_message") or {}
        linked = TelegramSupportLink.query.filter_by(admin_message_id=replied.get("message_id")).first() if replied.get("message_id") else None
        if linked:
            try:
                telegram_api("sendMessage", {"chat_id": linked.customer_chat_id, "text": text_value[:4000]})
            except Exception:
                app.logger.exception("Could not deliver Telegram support reply")
        return jsonify({"ok": True})

    # Forward a customer's message to the configured administrator chat.
    try:
        sent = telegram_api("sendMessage", {
            "chat_id": admin_chat_id,
            "text": "ZENITH BOOST CUSTOMER SUPPORT\n"
                    f"Customer Telegram ID: {chat_id}\n"
                    f"Name: {(chat.get('first_name') or '')} {(chat.get('last_name') or '')}\n\n"
                    f"{text_value[:3500]}\n\n"
                    "Reply directly to THIS message to respond to the customer."
        })
        db.session.add(TelegramSupportLink(admin_message_id=int(sent["message_id"]), customer_chat_id=chat_id))
        db.session.commit()
    except Exception:
        db.session.rollback()
        app.logger.exception("Could not forward Telegram customer support message")
    return jsonify({"ok": True})


def register_telegram_webhook():
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    if not token or not os.environ.get("TELEGRAM_CHAT_ID", "").strip():
        return
    base = os.environ.get("PUBLIC_API_URL", "https://zenith-boost-api.onrender.com").strip().rstrip("/")
    try:
        telegram_api("setWebhook", {
            "url": base + "/api/telegram/webhook",
            "secret_token": telegram_webhook_secret(),
            "allowed_updates": ["message", "edited_message"],
            "drop_pending_updates": False
        })
        app.logger.info("ZENITH BOOST Telegram support webhook registered")
    except Exception:
        app.logger.exception("Telegram support webhook registration failed")


@app.after_request
def security_headers(response):
    origin = request.headers.get("Origin")
    allowed = {x.strip() for x in os.environ.get("CORS_ORIGINS", "https://zenith-boost.onrender.com,https://zenith-boost-api.onrender.com,http://localhost:5000,http://127.0.0.1:5000").split(",") if x.strip()}
    if origin in allowed:
        response.headers["Access-Control-Allow-Origin"] = origin
        response.headers["Access-Control-Allow-Credentials"] = "true"
        response.headers["Access-Control-Allow-Methods"] = "GET, POST, OPTIONS"
        response.headers["Access-Control-Allow-Headers"] = "Content-Type"
        response.headers["Access-Control-Max-Age"] = "600"
        response.headers["Vary"] = "Origin"
    if response.status_code == 429:
        response.headers["Retry-After"] = "60"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "SAMEORIGIN"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    return response


@app.route("/")
def home():
    return send_from_directory(".", "index.html")


@app.route("/admin")
def admin_page():
    return send_from_directory(".", "admin.html")


@app.route("/health")
def health():
    try:
        db.session.execute(text("SELECT 1"))
        return jsonify({"status": "online", "project": "ZENITH BOOST", "database": "connected"})
    except Exception:
        return jsonify({"status": "error", "project": "ZENITH BOOST", "database": "disconnected"}), 503


@app.route("/api/announcements")
def public_announcements():
    rows = Announcement.query.filter_by(active=True).order_by(Announcement.created_at.desc()).limit(20).all()
    return jsonify({"announcements": [{"id": a.id, "title": a.title, "body": a.body, "created_at": a.created_at.isoformat() if a.created_at else None} for a in rows]})


@app.route("/api/register", methods=["POST"])
def register():
    data = request.get_json(silent=True) or {}
    username = str(data.get("username", "")).strip()
    email = str(data.get("email", "")).strip().lower()
    password = str(data.get("password", ""))
    if not 3 <= len(username) <= 40:
        return jsonify({"message": "Username must be 3–40 characters."}), 400
    if len(email) > 120 or "@" not in email:
        return jsonify({"message": "Enter a valid email."}), 400
    if len(password) < 10:
        return jsonify({"message": "Password must contain at least 10 characters."}), 400
    if User.query.filter_by(username=username).first() or User.query.filter_by(email=email).first():
        return jsonify({"message": "Username or email already registered."}), 409
    user = User(username=username, email=email, password=generate_password_hash(password))
    owner_email = os.environ.get("ADMIN_EMAIL", "").strip().lower()
    user.is_admin = bool(owner_email and email == owner_email)
    db.session.add(user)
    db.session.commit()
    session.clear()
    session["user_id"] = user.id
    return jsonify({"message": "Account created successfully.", "username": user.username}), 201


@app.route("/api/login", methods=["POST"])
def login():
    data = request.get_json(silent=True) or {}
    user = User.query.filter_by(email=str(data.get("email", "")).strip().lower()).first()
    if not user or not check_password_hash(user.password, str(data.get("password", ""))):
        return jsonify({"message": "Invalid email or password."}), 401
    session.clear()
    session["user_id"] = user.id
    return jsonify({"message": "Login successful.", "username": user.username})


@app.route("/api/logout", methods=["POST"])
def logout():
    session.clear()
    return jsonify({"message": "Logged out successfully."})


@app.route("/api/me")
def me():
    user, error = auth_required()
    if error:
        return error
    return jsonify({"id": user.id, "username": user.username, "email": user.email, "is_admin": user.is_admin, "created_at": user.created_at.isoformat()})


@app.route("/api/services")
def services():
    items, error = refresh_catalog()
    if error:
        return jsonify({"message": error["message"], "services": []}), error["status"]
    return jsonify({"services": items, "updated_at": utcnow().isoformat(), "multiplier": PRICE_MULTIPLIER})


@app.route("/api/wallet")
@app.route("/api/balance")
def wallet():
    user, error = auth_required()
    if error:
        return error
    payload, api_error = api_call("/balance")
    if api_error:
        return jsonify({"message": api_error["message"]}), api_error["status"]
    return jsonify({"currency": payload.get("currency", "NGN"), "balance": payload.get("balance", 0), "funding_model": "owner_funded"})


@app.route("/api/payment-info")
def payment_info():
    details = payment_instructions()
    if not details:
        return jsonify({"enabled": False, "message": "Bank transfer details are being configured. Please try again later."})
    return jsonify({"enabled": True, **details})


@app.route("/api/orders", methods=["POST"])
def create_order():
    user, error = auth_required()
    if error:
        return error
    if not payment_instructions():
        return jsonify({"message": "Bank transfer payments are not configured yet. Please try again later."}), 503
    data = request.get_json(silent=True) or {}
    try:
        quantity = int(data.get("quantity"))
    except (TypeError, ValueError):
        return jsonify({"message": "Quantity must be a whole number of at least 1."}), 400
    if quantity < 1 or str(data.get("quantity")).strip() != str(quantity):
        return jsonify({"message": "Quantity must be a whole number of at least 1."}), 400
    service_id = str(data.get("service", data.get("service_id", ""))).strip()
    link = str(data.get("link", "")).strip()
    if not service_id or not link or len(link) > 1000:
        return jsonify({"message": "Choose a service and enter a valid link."}), 400
    parsed = urlparse(link)
    if parsed.scheme not in ("https", "http") or not parsed.hostname or parsed.username or parsed.password:
        return jsonify({"message": "Enter a valid public URL."}), 400
    request_id = str(data.get("request_id") or uuid.uuid4())
    try:
        request_id = str(uuid.UUID(request_id))
    except ValueError:
        return jsonify({"message": "Invalid request identifier."}), 400
    existing = Order.query.filter_by(request_id=request_id).first()
    if existing:
        if existing.user_id != user.id:
            return jsonify({"message": "This request identifier is already in use."}), 409
        return jsonify({"message": "This order already exists.", "order_id": existing.id, "status": existing.status, "customer_total": existing.customer_total, "payment": order_json(existing)["payment"], "payment_instructions": payment_instructions(), "duplicate": True}), 200
    catalog, catalog_error = refresh_catalog()
    if catalog_error:
        return jsonify({"message": catalog_error["message"]}), catalog_error["status"]
    selected = next((item for item in catalog if str(item["id"]) == service_id), None)
    if not selected:
        return jsonify({"message": "That service is no longer available. Refresh the catalogue."}), 400
    if quantity < int(selected.get("min") or 1) or quantity > int(selected.get("max") or 100000000):
        return jsonify({"message": f"Quantity must be between {selected.get('min')} and {selected.get('max')}."}), 400
    comments = str(data.get("comments") or "").strip()
    # The catalogue price is already multiplied by 1.5. Do not multiply again.
    total = round(float(selected["price_per_1000"]) * quantity / 1000, 2)
    if total <= 0:
        return jsonify({"message": "This service has an invalid price. Please contact support."}), 400
    order = Order(user_id=user.id, platform=selected["platform"], service=selected["name"], link=link, quantity=quantity, comments=comments, status="Awaiting Payment", request_id=request_id, customer_total=total, provider_service_id=str(selected["id"]))
    db.session.add(order)
    db.session.flush()
    payment_code = "ZB-" + uuid.uuid4().hex[:10].upper()
    payment = PaymentVerification(order_id=order.id, status="Pending", payment_code=payment_code, amount=total)
    db.session.add(payment)
    db.session.commit()
    return jsonify({"message": "Order created. Complete the transfer and submit your payment reference.", "order_id": order.id, "status": order.status, "customer_total": total, "payment": order_json(order)["payment"], "payment_instructions": payment_instructions()}), 201


@app.route("/api/orders/<int:order_id>/payment", methods=["POST"])
def submit_payment(order_id):
    user, error = auth_required()
    if error:
        return error
    order = Order.query.filter_by(id=order_id, user_id=user.id).first()
    if not order:
        return jsonify({"message": "Order not found."}), 404
    payment = PaymentVerification.query.filter_by(order_id=order.id).first()
    if not payment:
        return jsonify({"message": "Payment record not found."}), 404
    if payment.status == "Verified":
        return jsonify({"message": "Payment has already been verified.", "status": payment.status}), 409
    if payment.status == "Rejected":
        return jsonify({"message": "This payment was rejected. Contact support before paying again."}), 409
    data = request.get_json(silent=True) or {}
    reference = str(data.get("payment_reference") or "").strip()
    sender = str(data.get("sender_name") or "").strip()
    note = str(data.get("payment_note") or "").strip()
    if not 3 <= len(reference) <= 150 or not 2 <= len(sender) <= 120 or len(note) > 500:
        return jsonify({"message": "Enter a valid transfer reference and sender name."}), 400
    payment.payment_reference = reference
    payment.sender_name = sender
    payment.payment_note = note
    payment.status = "Submitted"
    payment.submitted_at = utcnow()
    order.status = "Awaiting Payment Verification"
    db.session.commit()
    customer = db.session.get(User, order.user_id)
    send_telegram_alert(f"ZENITH BOOST payment submitted\nOrder: #{order.id}\nCustomer: {customer.email if customer else order.user_id}\nAmount: NGN {payment.amount:.2f}\nPayment code: {payment.payment_code}\nSender: {sender}\nReference: {reference}")
    return jsonify({"message": "Payment details submitted. Your order will be processed after the transfer is verified.", "status": payment.status})


@app.route("/api/orders", methods=["GET"])
def my_orders():
    user, error = auth_required()
    if error:
        return error
    rows = Order.query.filter_by(user_id=user.id).order_by(Order.created_at.desc()).limit(200).all()
    return jsonify({"orders": [order_json(o) for o in rows]})


@app.route("/api/orders/<int:order_id>", methods=["GET"])
def order_detail(order_id):
    user, error = auth_required()
    if error:
        return error
    order = Order.query.filter_by(id=order_id, user_id=user.id).first()
    if not order:
        return jsonify({"message": "Order not found."}), 404
    if order.upstream_order_id:
        is_nova = str(order.provider_service_id or "").startswith("nova:")
        if is_nova:
            nova_order_id = order.upstream_order_id.split(":", 1)[1] if order.upstream_order_id.startswith("nova:") else order.upstream_order_id
            payload, api_error = nova_api_call("/orders/" + quote(nova_order_id, safe=""))
        else:
            payload, api_error = api_call("/orders/" + quote(order.upstream_order_id, safe=""))
        if api_error:
            return jsonify({"message": api_error["message"], "order": order_json(order)}), api_error["status"]
        remote = payload.get("order") or payload.get("data") or payload
        order.status = str(remote.get("status") or order.status)
        order.remains = remote.get("remains", order.remains)
        order.charge = float(remote.get("charge", order.charge or 0) or 0)
        order.quantity = int(remote.get("quantity", order.quantity) or order.quantity)
        order.started_at = remote.get("started_at", order.started_at)
        order.finished_at = remote.get("finished_at", order.finished_at)
        db.session.commit()
    return jsonify({"order": order_json(order)})


@app.route("/api/admin/payments")
def admin_payments():
    admin, error = admin_required()
    if error:
        return error
    rows = PaymentVerification.query.order_by(PaymentVerification.created_at.desc()).limit(500).all()
    result = []
    for payment in rows:
        order = db.session.get(Order, payment.order_id)
        customer = db.session.get(User, order.user_id) if order else None
        if order:
            result.append({"id": payment.id, "order_id": order.id, "customer": customer.email if customer else "", "username": customer.username if customer else "", "service": order.service, "quantity": order.quantity, "amount": payment.amount, "payment_code": payment.payment_code, "payment_reference": payment.payment_reference, "sender_name": payment.sender_name, "payment_note": payment.payment_note, "status": payment.status, "order_status": order.status, "created_at": payment.created_at.isoformat() if payment.created_at else None, "submitted_at": payment.submitted_at.isoformat() if payment.submitted_at else None})
    return jsonify({"payments": result})


@app.route("/api/admin/payments/<int:payment_id>/confirm", methods=["POST"])
def admin_confirm_payment(payment_id):
    admin, error = admin_required()
    if error:
        return error
    payment = db.session.get(PaymentVerification, payment_id)
    if not payment:
        return jsonify({"message": "Payment not found."}), 404
    order = db.session.get(Order, payment.order_id)
    if payment.status == "Verified":
        if order.upstream_order_id:
            return jsonify({"message": "Payment is already verified and the provider order exists.", "order_id": order.id, "status": order.status})
        return jsonify({"message": "Payment is already verified. Use the retry action only after checking the provider panel.", "order_id": order.id, "status": order.status}), 409
    if payment.status != "Submitted":
        return jsonify({"message": "Only submitted payments can be confirmed."}), 409
    data = request.get_json(silent=True) or {}
    payment.status = "Verified"
    payment.admin_note = str(data.get("admin_note") or "")[:1000]
    payment.verified_at = utcnow()
    order.status = "Payment Verified - Submitting"
    db.session.commit()
    ok, api_error = submit_paid_order(order)
    if not ok:
        return jsonify({"message": "Payment verified, but provider submission needs attention: " + api_error["message"], "payment_status": payment.status, "order_status": order.status, "order_id": order.id}), 502
    return jsonify({"message": "Payment verified and order submitted to the provider.", "payment_status": payment.status, "order_status": order.status, "order_id": order.id})


@app.route("/api/admin/payments/<int:payment_id>/reject", methods=["POST"])
def admin_reject_payment(payment_id):
    admin, error = admin_required()
    if error:
        return error
    payment = db.session.get(PaymentVerification, payment_id)
    if not payment:
        return jsonify({"message": "Payment not found."}), 404
    if payment.status == "Verified":
        return jsonify({"message": "A verified payment cannot be rejected."}), 409
    data = request.get_json(silent=True) or {}
    payment.status = "Rejected"
    payment.admin_note = str(data.get("admin_note") or "Payment could not be verified.")[:1000]
    order = db.session.get(Order, payment.order_id)
    if order:
        order.status = "Payment Rejected"
    db.session.commit()
    return jsonify({"message": "Payment rejected. The customer will see the updated status."})


@app.route("/api/admin/orders/<int:order_id>/retry-provider", methods=["POST"])
def admin_retry_provider(order_id):
    admin, error = admin_required()
    if error:
        return error
    order = db.session.get(Order, order_id)
    payment = PaymentVerification.query.filter_by(order_id=order_id).first()
    if not order or not payment:
        return jsonify({"message": "Order or payment not found."}), 404
    if payment.status != "Verified":
        return jsonify({"message": "Payment must be verified before provider submission."}), 409
    if order.upstream_order_id:
        return jsonify({"message": "Provider order already exists.", "provider_order_id": order.upstream_order_id}), 409
    if order.status == "Submission uncertain":
        return jsonify({"message": "Check the relevant provider dashboard first. The previous request may have succeeded; do not retry until confirmed absent."}), 409
    ok, api_error = submit_paid_order(order)
    if not ok:
        return jsonify({"message": api_error["message"], "status": order.status}), 502
    return jsonify({"message": "Provider order submitted.", "provider_order_id": order.upstream_order_id, "status": order.status})


@app.route("/api/admin/overview")
def admin_overview():
    admin, error = admin_required()
    if error:
        return error
    return jsonify({
        "customers": User.query.count(),
        "orders": Order.query.count(),
        "pending_payments": PaymentVerification.query.filter_by(status="Submitted").count(),
        "markup_percent": FIXED_MARKUP_PERCENT,
        "multiplier": PRICE_MULTIPLIER
    })


@app.route("/api/admin/markup", methods=["GET", "POST"])
def admin_markup():
    admin, error = admin_required()
    if error:
        return error
    if request.method == "GET":
        return jsonify({
            "markup_percent": FIXED_MARKUP_PERCENT,
            "multiplier": PRICE_MULTIPLIER,
            "locked": True
        })

    data = request.get_json(silent=True) or {}
    try:
        value = float(data.get("markup_percent"))
    except (TypeError, ValueError):
        return jsonify({"message": "ZENITH BOOST uses a fixed 50% markup (1.5x)."}), 400

    if value != FIXED_MARKUP_PERCENT:
        return jsonify({
            "message": "Markup is fixed at 50%. The selling price is 1.5x the Lytax price.",
            "markup_percent": FIXED_MARKUP_PERCENT,
            "multiplier": PRICE_MULTIPLIER
        }), 400

    _catalog_cache["expires"] = 0
    return jsonify({
        "message": "Fixed 1.5x pricing is active.",
        "markup_percent": FIXED_MARKUP_PERCENT,
        "multiplier": PRICE_MULTIPLIER
    })


@app.route("/api/admin/customers")
def admin_customers():
    admin, error = admin_required()
    if error:
        return error
    q = request.args.get("q", "").strip()
    query = User.query
    if q:
        term = f"%{q}%"
        query = query.filter(db.or_(User.username.ilike(term), User.email.ilike(term)))
    users = query.order_by(User.created_at.desc()).limit(500).all()
    return jsonify({"customers": [{"id": u.id, "username": u.username, "email": u.email, "is_admin": u.is_admin, "created_at": u.created_at.isoformat()} for u in users]})


@app.route("/api/admin/orders")
def admin_orders():
    admin, error = admin_required()
    if error:
        return error
    q = request.args.get("q", "").strip()
    query = Order.query
    if q:
        term = f"%{q}%"
        query = query.join(User).filter(db.or_(Order.service.ilike(term), Order.status.ilike(term), Order.upstream_order_id.ilike(term), User.email.ilike(term)))
    rows = query.order_by(Order.created_at.desc()).limit(1000).all()
    return jsonify({"orders": [{**order_json(o), "customer": db.session.get(User, o.user_id).email} for o in rows]})


@app.route("/api/admin/orders.csv")
def admin_orders_csv():
    admin, error = admin_required()
    if error:
        return error
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["Local order", "Provider order", "Customer", "Platform", "Service", "Link", "Quantity", "Customer total NGN", "Provider charge NGN", "Status", "Created"])
    for o in Order.query.order_by(Order.created_at.desc()).all():
        user = db.session.get(User, o.user_id)
        writer.writerow([o.id, o.upstream_order_id, user.email if user else "", o.platform, o.service, o.link, o.quantity, o.customer_total, o.charge, o.status, o.created_at.isoformat() if o.created_at else ""])
    return Response(output.getvalue(), mimetype="text/csv", headers={"Content-Disposition": "attachment; filename=zenith-boost-orders.csv"})


@app.route("/api/admin/services/refresh", methods=["POST"])
def admin_refresh_services():
    admin, error = admin_required()
    if error:
        return error
    items, api_error = refresh_catalog(force=True)
    if api_error:
        return jsonify({"message": api_error["message"]}), api_error["status"]
    return jsonify({
        "message": "Lytax social-boosting catalogue refreshed. NovaSolution Virtual Numbers is managed separately.",
        "count": len(items), "lytax_multiplier": PRICE_MULTIPLIER
    })


@app.route("/api/admin/novasolution/status")
def admin_novasolution_status():
    admin, error = admin_required()
    if error:
        return error
    key = os.environ.get("MONEYCODES_KEY", "").strip()
    mode = os.environ.get("MONEYCODES_MODE", "sandbox").strip().lower()
    return jsonify({
        "configured": bool(key), "mode": mode, "live_ready": nova_mode_live(),
        "markup_percent": 100, "multiplier": NOVA_PRICE_MULTIPLIER,
        "message": "NovaSolution Virtual Numbers catalogue connection is ready." if nova_mode_live() else "Set MONEYCODES_MODE=live and configure your NovaSolution live key in Render."
    })


@app.route("/api/admin/announcements", methods=["GET", "POST"])
def admin_announcements():
    admin, error = admin_required()
    if error:
        return error
    if request.method == "GET":
        rows = Announcement.query.order_by(Announcement.created_at.desc()).limit(100).all()
        return jsonify({"announcements": [{"id": a.id, "title": a.title, "body": a.body, "active": a.active, "created_at": a.created_at.isoformat() if a.created_at else None} for a in rows]})
    data = request.get_json(silent=True) or {}
    title = str(data.get("title") or "").strip()
    body = str(data.get("body") or "").strip()
    if not title or len(title) > 160 or not body or len(body) > 5000:
        return jsonify({"message": "Enter a title (1–160 characters) and announcement (1–5000 characters)."}), 400
    item = Announcement(title=title, body=body, active=True)
    db.session.add(item)
    db.session.commit()
    send_telegram_alert(f"ZENITH BOOST ANNOUNCEMENT PUBLISHED\n{title}\n\n{body[:2500]}")
    return jsonify({"message": "Announcement published.", "id": item.id}), 201


@app.route("/api/admin/announcements/<int:announcement_id>", methods=["DELETE", "POST"])
def manage_announcement(announcement_id):
    admin, error = admin_required()
    if error:
        return error
    item = db.session.get(Announcement, announcement_id)
    if not item:
        return jsonify({"message": "Announcement not found."}), 404
    if request.method == "DELETE":
        item.active = False
    else:
        item.active = not item.active
    db.session.commit()
    return jsonify({"message": "Announcement hidden." if not item.active else "Announcement published.", "active": item.active})


@app.route("/api/admin/telegram/setup-webhook", methods=["POST"])
def setup_telegram_webhook():
    admin, error = admin_required()
    if error:
        return error
    if not os.environ.get("TELEGRAM_BOT_TOKEN") or not os.environ.get("TELEGRAM_CHAT_ID"):
        return jsonify({"message": "Add TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID in Render first."}), 503
    try:
        register_telegram_webhook()
        return jsonify({"message": "Telegram customer support webhook registration requested."})
    except Exception as exc:
        app.logger.exception("Admin requested Telegram webhook setup")
        return jsonify({"message": "Telegram webhook setup failed: " + str(exc)}), 502


# ---------------- NovaSolution Virtual Numbers (separate from Lytax SMM) ----------------
NOVA_NUMBERS_MARKUP = 2.0
_nova_numbers_cache = {}
_nova_numbers_lock = threading.Lock()


def fetch_nova_numbers_catalog(scope="global", country=None, force=False):
    """Fetch one of NovaSolution's documented number catalogue variants."""
    if not nova_mode_live():
        return None, {"status": 503, "message": "NovaSolution Virtual Numbers is not configured for live mode. Check MONEYCODES_MODE=live and the live key in Render."}
    scope = (scope or "global").strip().lower()
    country = (country or "").strip().lower()
    if not scope or len(scope) > 60 or not all(ch.isalnum() or ch in "-_" for ch in scope):
        return None, {"status": 400, "message": "Invalid catalogue scope."}
    if country and (len(country) > 60 or not all(ch.isalnum() or ch in "- " for ch in country)):
        return None, {"status": 400, "message": "Invalid country value."}
    cache_key = f"{scope}|{country}"
    now = time.monotonic()
    with _nova_numbers_lock:
        cached = _nova_numbers_cache.get(cache_key)
        if not force and cached and now < cached[0]:
            return cached[1], None
    path = "/catalog/numbers?scope=" + quote(scope, safe="")
    if country:
        path += "&country=" + quote(country, safe="")
    payload, error = nova_api_call(path)
    if error:
        return None, error
    if not isinstance(payload, dict):
        return None, {"status": 502, "message": "NovaSolution returned an invalid numbers catalogue."}
    raw_services = payload.get("services") if isinstance(payload.get("services"), list) else []
    services = []
    for item in raw_services:
        if not isinstance(item, dict):
            continue
        try:
            provider_minor = float(item.get("price_minor", 0))
            if provider_minor < 0:
                continue
            provider_price = provider_minor / 100.0  # Nova price_minor is NGN kobo.
            services.append({
                "id": item.get("id"),
                "name": str(item.get("name") or "Virtual number service")[:160],
                "country": str(item.get("country") or "")[:8],
                "stock": item.get("stock"),
                "price_minor": provider_minor,
                "provider_price_ngn": round(provider_price, 2),
                "customer_price_ngn": round(provider_price * NOVA_NUMBERS_MARKUP, 2),
                "server": str(item.get("server") or "")[:100],
                "server_id": item.get("server_id"),
                "health": str(item.get("health") or "unknown")[:40],
                "rank_price_minor": item.get("rank_price_minor"),
            })
        except (TypeError, ValueError):
            continue
    result = {
        "scope": scope,
        "country_filter": country or None,
        "servers": payload.get("servers") if isinstance(payload.get("servers"), list) else [],
        "countries": payload.get("countries") if isinstance(payload.get("countries"), list) else [],
        "services": services,
        "services_total": int(payload.get("services_total") or len(services)),
        "select_country": bool(payload.get("select_country", False)),
        "hint": str(payload.get("hint") or ""),
        "markup_percent": 100,
        "updated_at": utcnow().isoformat(),
    }
    with _nova_numbers_lock:
        _nova_numbers_cache[cache_key] = (now + 120, result)
    return result, None


def _virtual_numbers_catalog_response(admin_only=False):
    if admin_only:
        _, auth_error = admin_required()
    else:
        _, auth_error = auth_required()
    if auth_error:
        return auth_error
    scope = request.args.get("scope", "global")
    country = request.args.get("country", "")
    force = request.args.get("refresh", "").lower() in ("1", "true", "yes")
    payload, error = fetch_nova_numbers_catalog(scope, country, force=force)
    if error:
        return jsonify({"message": error["message"], "provider_status": error.get("status")}), error.get("status", 502)
    return jsonify(payload)


@app.route("/api/virtual-numbers/catalog")
def virtual_numbers_catalog():
    return _virtual_numbers_catalog_response(False)


@app.route("/api/admin/virtual-numbers/catalog")
def admin_virtual_numbers_catalog():
    return _virtual_numbers_catalog_response(True)


@app.route("/api/admin/virtual-numbers/status")
def admin_virtual_numbers_status():
    admin, error = admin_required()
    if error:
        return error
    key = os.environ.get("MONEYCODES_KEY", "").strip()
    mode = os.environ.get("MONEYCODES_MODE", "sandbox").strip().lower()
    return jsonify({
        "configured": bool(key), "mode": mode, "live_ready": nova_mode_live(),
        "markup_percent": 100, "multiplier": NOVA_NUMBERS_MARKUP,
        "module": "NovaSolution Virtual Numbers",
        "message": "Virtual-number catalogue connection is ready." if nova_mode_live() else "Set MONEYCODES_MODE=live and configure your NovaSolution live key in Render."
    })


@app.route("/api/admin/virtual-numbers/refresh", methods=["POST"])
def admin_refresh_virtual_numbers():
    admin, error = admin_required()
    if error:
        return error
    scope = request.args.get("scope", "global")
    country = request.args.get("country", "")
    payload, api_error = fetch_nova_numbers_catalog(scope, country, force=True)
    if api_error:
        return jsonify({"message": api_error["message"]}), api_error.get("status", 502)
    return jsonify({"message": "NovaSolution Virtual Numbers catalogue refreshed.", "services_total": payload["services_total"], "services_loaded": len(payload["services"])})


register_telegram_webhook()


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)))
