"""ZENITH BOOST - NovaSolution sandbox connection check.

This first-stage integration is intentionally read-only: it only calls
GET /services and GET /balance. It cannot create orders or spend wallet funds.
"""
import json
import os
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from flask import jsonify

NOVA_BASE = "https://www.novasolution.ng/api/v1"


def nova_get(path):
    key = os.environ.get("MONEYCODES_KEY", "").strip()
    if not key:
        return None, ("MONEYCODES_KEY is missing from the backend environment.", 503)
    request = Request(
        NOVA_BASE + path,
        headers={"Authorization": "Bearer " + key, "Accept": "application/json"},
        method="GET",
    )
    try:
        with urlopen(request, timeout=25) as response:
            raw = response.read().decode("utf-8")
            return (json.loads(raw) if raw else {}), None
    except HTTPError as exc:
        try:
            payload = json.loads(exc.read().decode("utf-8"))
        except Exception:
            payload = {}
        message = str(payload.get("message") or "NovaSolution returned an HTTP error.")
        return None, (message, exc.code)
    except (URLError, TimeoutError):
        return None, ("Could not connect to NovaSolution. Try again shortly.", 503)
    except (ValueError, UnicodeDecodeError):
        return None, ("NovaSolution returned an unreadable response.", 502)


def register_novasolution_routes(app, admin_required):
    @app.route("/api/admin/novasolution/test", methods=["GET"])
    def novasolution_sandbox_test():
        admin, auth_error = admin_required()
        if auth_error:
            return auth_error

        key = os.environ.get("MONEYCODES_KEY", "").strip()
        if not key:
            return jsonify({"connected": False, "message": "MONEYCODES_KEY is not configured in Render."}), 503
        if not key.startswith("sk_test_"):
            return jsonify({
                "connected": False,
                "message": "Safety check stopped the test: this endpoint accepts sandbox keys beginning with sk_test_ only.",
            }), 409

        services, services_error = nova_get("/services")
        if services_error:
            message, status = services_error
            return jsonify({"connected": False, "stage": "services", "message": message}), status

        balance, balance_error = nova_get("/balance")
        if balance_error:
            message, status = balance_error
            return jsonify({
                "connected": True,
                "services_check": "passed",
                "balance_check": "failed",
                "services": services,
                "message": "The sandbox key authenticated for /services, but the balance check failed: " + message,
            }), status

        return jsonify({
            "connected": True,
            "mode": "sandbox",
            "services_check": "passed",
            "balance_check": "passed",
            "services": services,
            "balance": balance,
            "message": "NovaSolution sandbox connection successful. No orders were created.",
        })
