"""End-to-end route tests with a MOCKED provider (no real purchases are ever made).

Requires the production dependencies:  pip install -r requirements.txt pytest
Run:  python -m pytest -q tests
"""
import os, sys, uuid
os.environ.update({"SECRET_KEY": "test", "DATABASE_URL": "sqlite://", "COOKIE_SECURE": "false", "DISABLE_STARTUP_TASKS": "1",
                   "BANK_NAME": "OPay", "BANK_ACCOUNT_NAME": "Zenith", "BANK_ACCOUNT_NUMBER": "0123456789",
                   "MONEYCODES_KEY": "sk_live_test", "MONEYCODES_MODE": "live", "API_KEY": "lytax_test", "ADMIN_EMAIL": "admin@example.com"})
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import pytest
import app as zb
import virtual_numbers as vn

JSON = {"Content-Type": "application/json"}
CATALOG = {"services": [{"id": 12, "name": "WhatsApp", "country": "NG", "price_minor": 25000, "stock": 9}, {"id": 13, "name": "Telegram", "country": "US", "price_minor": 10000, "stock": 0}],
           "countries": ["canada"], "services_total": 2}
calls = []
state = {"create": None, "poll": None}


def fake_nova(path, method="GET", body=None, timeout=30):
    calls.append((method, path, body))
    if path.startswith("/catalog/numbers"):
        return CATALOG, None
    if path == "/numbers/sessions" and method == "POST":
        return state["create"]
    if path.endswith("/poll"):
        return state["poll"]
    if path.endswith("/cancel"):
        return {"session": {"status": "cancelled"}}, None
    if path.startswith("/orders"):
        return {"order": {"number": "MC1", "status": "processing", "total_minor": 80000}}, None
    return None, {"status": 404, "message": "nf"}


@pytest.fixture(autouse=True)
def setup(monkeypatch):
    monkeypatch.setattr(zb, "nova_api_call", fake_nova)
    vn._catalog_cache.clear(); calls.clear(); zb._rate_hits.clear()
    state["create"] = ({"session": {"id": "s1", "order_number": "MC1", "phone_number": "+15550001", "status": "waiting", "expires_at": "2099-01-01T00:00:00Z"}}, None)
    state["poll"] = ({"session": {"status": "waiting", "messages": [{"id": 1, "text": "code 123456", "otp": "123456"}]}}, None)
    with zb.app.app_context():
        zb.db.drop_all(); zb.db.create_all()
    yield


def client(email, admin=False):
    c = zb.app.test_client()
    r = c.post("/api/register", json={"username": email.split("@")[0], "email": email, "password": "password123456"})
    assert r.status_code == 201, r.get_json()
    return c


def new_order(c, ref=12):
    r = c.post("/api/virtual-numbers/orders", json={"service_ref": ref, "scope": "global", "request_id": str(uuid.uuid4())})
    return r


def pay_and_verify(c, admin, oid):
    assert c.post(f"/api/virtual-numbers/orders/{oid}/payment", json={"payment_reference": "OPAY123", "sender_name": "Ada"}).status_code == 200
    pid = admin.get("/api/admin/virtual-numbers/payments").get_json()["payments"][0]["id"]
    assert admin.post(f"/api/admin/virtual-numbers/payments/{pid}/confirm", json={}).status_code == 200
    return pid


def test_price_snapshot_and_no_purchase_at_order_creation():
    c = client("u1@example.com")
    r = new_order(c)
    assert r.status_code == 201
    o = r.get_json()["order"]
    assert o["price_kobo"] == 50000 and o["price_ngn"] == 500.0
    assert not any(m == "POST" and p == "/numbers/sessions" for m, p, _ in calls)


def test_browser_price_ignored_and_out_of_stock_blocked():
    c = client("u2@example.com")
    r = c.post("/api/virtual-numbers/orders", json={"service_ref": 12, "price_kobo": 1, "request_id": str(uuid.uuid4())})
    assert r.get_json()["order"]["price_kobo"] == 50000
    assert new_order(c, 13).status_code == 409
    assert new_order(c, 999).status_code == 400


def test_get_number_blocked_before_payment_verified():
    c = client("u3@example.com")
    oid = new_order(c).get_json()["order"]["id"]
    assert c.post(f"/api/virtual-numbers/orders/{oid}/activate", json={}).status_code == 409
    assert not any(p == "/numbers/sessions" and m == "POST" for m, p, _ in calls)


def test_full_flow_duplicate_activation_and_poll():
    admin = client("admin@example.com")
    c = client("u4@example.com")
    oid = new_order(c).get_json()["order"]["id"]
    pay_and_verify(c, admin, oid)
    assert not any(p == "/numbers/sessions" and m == "POST" for m, p, _ in calls)  # verification never buys
    o = c.get(f"/api/virtual-numbers/orders/{oid}").get_json()["order"]
    assert o["can_get_number"] and o["verified_message"] == "Your payment has been verified. Tap Get Number whenever you're ready."
    r1 = c.post(f"/api/virtual-numbers/orders/{oid}/activate", json={})
    r2 = c.post(f"/api/virtual-numbers/orders/{oid}/activate", json={})
    assert r1.status_code == 200 and r1.get_json()["order"]["phone_number"] == "+15550001"
    assert r2.get_json().get("duplicate") is True
    assert sum(1 for m, p, b in calls if m == "POST" and p == "/numbers/sessions") == 1
    assert [b for m, p, b in calls if p == "/numbers/sessions"][0] == {"type": "numbers", "service_id": 12}
    zb.db.session.remove()
    p = c.post(f"/api/virtual-numbers/orders/{oid}/poll", json={}).get_json()
    assert p["order"]["messages"][0]["otp"] == "123456"
    c.post(f"/api/virtual-numbers/orders/{oid}/poll", json={})  # throttled / deduped
    with zb.app.app_context():
        assert vn.NumberActivationMessage.query.count() == 1


def test_timeout_marks_uncertain_and_blocks_retry():
    admin = client("admin@example.com"); c = client("u5@example.com")
    oid = new_order(c).get_json()["order"]["id"]; pay_and_verify(c, admin, oid)
    state["create"] = (None, {"status": 503, "message": "timeout", "retry_safe": False})
    r = c.post(f"/api/virtual-numbers/orders/{oid}/activate", json={})
    assert r.get_json()["order"]["order_status"] == "Submission Uncertain"
    n = sum(1 for m, p, b in calls if m == "POST" and p == "/numbers/sessions")
    c.post(f"/api/virtual-numbers/orders/{oid}/activate", json={})
    assert sum(1 for m, p, b in calls if m == "POST" and p == "/numbers/sessions") == n  # no second purchase


def test_definite_provider_rejection_keeps_payment_and_allows_retry():
    admin = client("admin@example.com"); c = client("u6@example.com")
    oid = new_order(c).get_json()["order"]["id"]; pay_and_verify(c, admin, oid)
    state["create"] = (None, {"status": 402, "message": "insufficient balance"})
    r = c.post(f"/api/virtual-numbers/orders/{oid}/activate", json={})
    assert r.status_code == 502 and "balance" not in r.get_json()["message"].lower()
    assert r.get_json()["order"]["can_get_number"] is True


def test_unrecognised_provider_response_never_shows_fake_number():
    admin = client("admin@example.com"); c = client("u7@example.com")
    oid = new_order(c).get_json()["order"]["id"]; pay_and_verify(c, admin, oid)
    state["create"] = ({"ok": True}, None)
    o = c.post(f"/api/virtual-numbers/orders/{oid}/activate", json={}).get_json()["order"]
    assert o["order_status"] == "Submission Uncertain" and o["phone_number"] is None


def test_ownership_and_admin_authorization():
    a = client("u8@example.com"); b = client("u9@example.com")
    oid = new_order(a).get_json()["order"]["id"]
    assert b.get(f"/api/virtual-numbers/orders/{oid}").status_code == 404
    assert b.post(f"/api/virtual-numbers/orders/{oid}/activate", json={}).status_code == 404
    assert a.get("/api/admin/virtual-numbers/payments").status_code == 403
    assert zb.app.test_client().get("/api/virtual-numbers/catalog").status_code == 401


def test_reject_requires_reason_and_cancel_does_not_auto_refund():
    admin = client("admin@example.com"); c = client("u10@example.com")
    oid = new_order(c).get_json()["order"]["id"]
    c.post(f"/api/virtual-numbers/orders/{oid}/payment", json={"payment_reference": "REF999", "sender_name": "Bola"})
    pid = admin.get("/api/admin/virtual-numbers/payments").get_json()["payments"][0]["id"]
    assert admin.post(f"/api/admin/virtual-numbers/payments/{pid}/reject", json={}).status_code == 400
    assert admin.post(f"/api/admin/virtual-numbers/payments/{pid}/reject", json={"admin_note": "No credit found"}).status_code == 200
    assert c.get(f"/api/virtual-numbers/orders/{oid}").get_json()["order"]["payment"]["rejection_reason"] == "No credit found"


def test_cancel_active_marks_refund_review_not_refunded():
    admin = client("admin@example.com"); c = client("u11@example.com")
    oid = new_order(c).get_json()["order"]["id"]; pay_and_verify(c, admin, oid)
    c.post(f"/api/virtual-numbers/orders/{oid}/activate", json={})
    state["poll"] = ({"session": {"status": "waiting"}}, None)
    o = c.post(f"/api/virtual-numbers/orders/{oid}/cancel", json={}).get_json()["order"]
    assert o["order_status"] == "Cancelled" and o["refund_status"] == "Review Required"


def test_customer_catalog_hides_provider_fields_and_csrf_blocks_non_json():
    c = client("u12@example.com")
    body = c.get("/api/virtual-numbers/catalog?scope=global").get_json()
    assert all(set(s) == {"ref", "name", "country", "price_ngn", "price_kobo", "stock", "available"} for s in body["services"])
    assert c.post("/api/logout", data="x", content_type="text/plain").status_code == 415
    assert c.post("/api/logout", json={}, headers={"Origin": "https://evil.example"}).status_code == 403


def test_nova_smm_is_gone():
    assert not hasattr(zb, "fetch_nova_catalog")
    paths = {r.rule for r in zb.app.url_map.iter_rules()}
    assert "/api/admin/novasolution/status" not in paths
