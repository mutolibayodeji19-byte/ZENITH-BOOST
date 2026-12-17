"""ZENITH BOOST NovaSolution integration: safe sandbox checks and pricing settings."""
import json
import os
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from flask import jsonify, request

NOVA_BASE = "https://www.novasolution.ng/api/v1"
DEFAULT_USD_NGN_RATE = 1500.0
NOVA_MULTIPLIER = 2.0


def nova_get(path):
    key = os.environ.get("MONEYCODES_KEY", "").strip()
    if not key:
        return None, ("MONEYCODES_KEY is missing from the backend environment.", 503)
    req = Request(
        NOVA_BASE + path,
        headers={"Authorization": "Bearer " + key, "Accept": "application/json"},
        method="GET",
    )
    try:
        with urlopen(req, timeout=25) as response:
            raw = response.read().decode("utf-8")
            return (json.loads(raw) if raw else {}), None
    except HTTPError as exc:
        try:
            payload = json.loads(exc.read().decode("utf-8"))
        except Exception:
            payload = {}
        return None, (str(payload.get("message") or "NovaSolution returned an HTTP error."), exc.code)
    except (URLError, TimeoutError):
        return None, ("Could not connect to NovaSolution. Try again shortly.", 503)
    except (ValueError, UnicodeDecodeError):
        return None, ("NovaSolution returned an unreadable response.", 502)


def get_usd_ngn_rate(Setting):
    row = Setting.query.filter_by(key="novasolution_usd_ngn_rate").first()
    if not row:
        return DEFAULT_USD_NGN_RATE
    try:
        value = float(row.value)
        return value if 100 <= value <= 100000 else DEFAULT_USD_NGN_RATE
    except (TypeError, ValueError):
        return DEFAULT_USD_NGN_RATE


def register_novasolution_routes(app, admin_required, db, Setting):
    @app.route("/api/admin/novasolution/test", methods=["GET"])
    def novasolution_sandbox_test():
        admin, auth_error = admin_required()
        if auth_error:
            return auth_error
        key = os.environ.get("MONEYCODES_KEY", "").strip()
        if not key:
            return jsonify({"connected": False, "message": "MONEYCODES_KEY is not configured in Render."}), 503
        if not key.startswith("sk_test_"):
            return jsonify({"connected": False, "message": "Safety check stopped the test: sandbox keys beginning with sk_test_ only are accepted."}), 409
        
    @app.route("/api/admin/novasolution/test", methods=["GET"])
    def novasolution_sandbox_test():
        admin, auth_error = admin_required()
        if auth_error:
            return auth_error

        key = os.environ.get("MONEYCODES_KEY", "").strip()
        mode = os.environ.get("MONEYCODES_MODE", "sandbox").strip().lower()

        if not key:
            return jsonify({
                "connected": False,
                "message": "MONEYCODES_KEY is missing from Render."
            }), 503

        if not key.startswith("sk_test_") or mode != "sandbox":
            return jsonify({
                "connected": False,
                "message": "Sandbox testing requires an sk_test_ key and MONEYCODES_MODE=sandbox."
            }), 409

        catalog, catalog_error = nova_get(
            "/catalog/smm?page=1&per_page=80"
        )

        if catalog_error:
            message, status = catalog_error
            return jsonify({
                "connected": False,
                "stage": "catalog",
                "message": message
            }), status

        return jsonify({
            "connected": True,
            "mode": "sandbox",
            "catalog": catalog,
            "message": "NovaSolution SMM catalogue test successful. No orders were created."
        })

    @app.route("/api/admin/novasolution/pricing", methods=["GET", "POST"])
    def novasolution_pricing():
        admin, auth_error = admin_required()
        if auth_error:
            return auth_error
        if request.method == "GET":
            return jsonify({"usd_ngn_rate": get_usd_ngn_rate(Setting), "multiplier": NOVA_MULTIPLIER, "markup_percent": 100, "currency": "NGN", "note": "NovaSolution pricing only. Lytax remains at 1.5x."})
        data = request.get_json(silent=True) or {}
        try:
            rate = float(data.get("usd_ngn_rate"))
        except (TypeError, ValueError):
            return jsonify({"message": "Enter a valid USD-to-NGN exchange rate."}), 400
        if not 100 <= rate <= 100000:
            return jsonify({"message": "Exchange rate must be between 100 and 100,000 NGN per USD."}), 400
        row = Setting.query.filter_by(key="novasolution_usd_ngn_rate").first()
        if row is None:
            row = Setting(key="novasolution_usd_ngn_rate", value=str(rate))
            db.session.add(row)
        else:
            row.value = str(rate)
        db.session.commit()
        return jsonify({"message": "NovaSolution exchange rate updated.", "usd_ngn_rate": rate, "multiplier": NOVA_MULTIPLIER, "markup_percent": 100})
