"""NovaSolution SMM integration for ZENITH BOOST.

All Nova credentials stay server-side in MONEYCODES_KEY.
SMM catalogue prices are NGN minor units (kobo) per 1,000.
"""
import json
import os
import threading
import time
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen


NOVA_BASE = "https://www.novasolution.ng/api/v1"
NOVA_MARKUP_PERCENT = 100.0
NOVA_MULTIPLIER = 2.0
_CATALOG_TTL = 110
_catalog_lock = threading.Lock()
_catalog_cache = {"expires": 0.0, "data": None}


def nova_key():
    return os.environ.get("MONEYCODES_KEY", "").strip()


def nova_mode():
    return os.environ.get("MONEYCODES_MODE", "sandbox").strip().lower()



def nova_live_enabled():
    return nova_mode() == "live" and nova_key().startswith("sk_live_")


def nova_request(path, method="GET", body=None, idempotency_key=None):
    key = nova_key()
    if not key:
        return None, {"status": 503, "message": "MONEYCODES_KEY is missing from Render.", "retry_safe": True}
    headers = {"Authorization": "Bearer " + key, "Accept": "application/json"}
    data = None
    if body is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(body).encode("utf-8")
    if idempotency_key:
        headers["Idempotency-Key"] = str(idempotency_key)
    req = Request(NOVA_BASE + path, data=data, headers=headers, method=method)
    try:
        with urlopen(req, timeout=25) as response:
            raw = response.read().decode("utf-8")
            return (json.loads(raw) if raw else {}), None
    except HTTPError as exc:
        try:
            payload = json.loads(exc.read().decode("utf-8"))
        except Exception:
            payload = {}
        message = str(payload.get("message") or payload.get("error") or "NovaSolution returned an HTTP error.")
        return None, {"status": exc.code, "message": message, "retry_safe": exc.code < 500}
    except (URLError, TimeoutError):
        return None, {"status": 503, "message": "Could not connect to NovaSolution. Check the order status before retrying.", "retry_safe": False}
    except (ValueError, UnicodeDecodeError):
        return None, {"status": 502, "message": "NovaSolution returned an unreadable response.", "retry_safe": False}


def fetch_nova_smm_catalog(force=False):
    now = time.monotonic()
    with _catalog_lock:
        if not force and _catalog_cache["data"] is not None and now < _catalog_cache["expires"]:
            return _catalog_cache["data"], None
        normalized = []
        page = 1
        has_more = True
        categories = []
        while has_more and page <= 10:
            payload, error = nova_request(f"/catalog/smm?page={page}&per_page=80")
            if error:
                if normalized:
                    break
                return None, error
            rows = payload.get("services")
            if not isinstance(rows, list):
                return None, {"status": 502, "message": "NovaSolution SMM catalogue response was invalid.", "retry_safe": True}
            categories = payload.get("categories") or categories
            for item in rows:
                try:
                    sid = str(item["id"])
                    price_minor = int(item["price_minor"])
                    if price_minor <= 0 or item.get("billing_unit") != "per_thousand":
                        continue
                    provider_price_ngn = price_minor / 100.0
                    customer_price_ngn = round(provider_price_ngn * NOVA_MULTIPLIER, 2)
                    name = str(item.get("name") or "SMM service")[:180]
                    platform = str(item.get("platform") or (categories[0] if categories else "Social Media"))[:60]
                    normalized.append({
                        "id": "nova:" + sid,
                        "provider": "novasolution",
                        "provider_service_id": sid,
                        "name": name,
                        "platform": platform,
                        "category": str(item.get("category") or platform)[:100],
                        "price_per_1000": customer_price_ngn,
                        "base_price_per_1000": provider_price_ngn,
                        "currency": "NGN",
                        "min": int(item.get("min_qty") or 1),
                        "max": int(item.get("max_qty") or 100000000),
                        "refill": bool(item.get("refill", False)),
                    })
                except (KeyError, TypeError, ValueError):
                    continue
            has_more = bool(payload.get("has_more"))
            page += 1
        data = {"services": normalized, "page": page - 1, "has_more": has_more}
        _catalog_cache["data"] = data
        _catalog_cache["expires"] = now + _CATALOG_TTL
        return data, None


def submit_nova_smm_order(order):
    # Never send a customer order using a sandbox credential.
    if nova_mode() != "live" or not nova_key().startswith("sk_live_"):
        return False, {"status": 409, "message": "NovaSolution order submission is disabled until Render has MONEYCODES_MODE=live and a live sk_live_ key. Payment is verified; no provider order was sent.", "retry_safe": True}
    body = {
        "type": "smm",
        "item_id": int(order.provider_service_id),
        "quantity": int(order.quantity),
        "payload": {"link": order.link},
    }
    payload, error = nova_request("/orders", method="POST", body=body, idempotency_key=order.request_id)
    if error:
        return False, error
    remote = payload.get("order") or payload.get("data") or payload
    remote = remote.get("order") or remote
    order_number = remote.get("orderNumber") or remote.get("order_number") or remote.get("number") or remote.get("id")
    if order_number is None:
        return False, {"status": 502, "message": "NovaSolution did not return an order number. Check the NovaSolution dashboard before retrying.", "retry_safe": False}
    return True, {"id": str(order_number), "status": str(remote.get("status") or "Pending"), "charge": remote.get("charge") or remote.get("amount") or 0}


def get_nova_order_status(order_number):
    return nova_request("/orders/" + quote(str(order_number), safe=""))


def register_novasolution_routes(app, admin_required):
    from flask import jsonify
    @app.route("/api/admin/novasolution/test", methods=["GET"])
    def novasolution_sandbox_test():
        admin, auth_error = admin_required()
        if auth_error:
            return auth_error
        key = nova_key()
        if not key:
            return jsonify({"connected": False, "message": "MONEYCODES_KEY is missing from Render."}), 503
        if not key.startswith("sk_test_") or nova_mode() != "sandbox":
            return jsonify({"connected": False, "message": "Sandbox test requires an sk_test_ key and MONEYCODES_MODE=sandbox."}), 409
        catalog, error = fetch_nova_smm_catalog(force=True)
        if error:
            return jsonify({"connected": False, "stage": "catalog", "message": error["message"]}), error["status"]
        return jsonify({"connected": True, "mode": "sandbox", "catalog": catalog, "message": "NovaSolution SMM catalogue connected. No orders were created."})

    @app.route("/api/admin/novasolution/pricing", methods=["GET"])
    def novasolution_pricing():
        admin, auth_error = admin_required()
        if auth_error:
            return auth_error
        return jsonify({"markup_percent": NOVA_MARKUP_PERCENT, "multiplier": NOVA_MULTIPLIER, "currency": "NGN", "price_basis": "provider price_minor is kobo per 1,000", "note": "NovaSolution only. Lytax remains at 50% markup (1.5x)."})
