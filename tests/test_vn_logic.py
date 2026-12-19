"""Pure-logic tests (no Flask / database needed). Run: python -m pytest tests/test_vn_logic.py"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import vn_logic as L


def test_markup_is_exactly_double_in_kobo():
    assert L.customer_price_kobo(25000) == 50000          # N250 -> N500
    assert L.kobo_to_naira(L.customer_price_kobo(25000)) == 500.0
    assert L.customer_price_kobo(1) == 2


def test_negative_price_rejected():
    try:
        L.customer_price_kobo(-1)
        assert False
    except ValueError:
        pass


def test_catalog_row_normalisation_and_availability():
    row = L.normalise_catalog_service({"id": 12, "name": "WhatsApp", "country": "NG", "price_minor": 25000, "stock": 5, "health": "ok"})
    assert row["customer_price_kobo"] == 50000 and row["available"] is True and row["service_id"] == 12
    assert L.normalise_catalog_service({"id": 1, "price_minor": 100, "stock": 0})["available"] is False
    assert L.normalise_catalog_service({"id": 1, "price_minor": 100, "health": "down"})["available"] is False
    assert L.normalise_catalog_service({"id": 1, "price_minor": 100})["stock"] is None
    for bad in (None, {}, {"id": 1}, {"id": 1, "price_minor": 0}, {"id": 1, "price_minor": "x"}, {"id": 1, "price_minor": -5}, {"price_minor": 5}):
        assert L.normalise_catalog_service(bad) is None


def test_customer_view_hides_provider_data():
    pub = L.public_service(L.normalise_catalog_service({"id": 7, "name": "Telegram", "country": "US", "price_minor": 10000, "server": "s1", "server_id": 3, "health": "ok"}))
    assert set(pub) == {"ref", "name", "country", "price_ngn", "price_kobo", "stock", "available"}
    assert pub["price_ngn"] == 200.0


def test_failure_classification_never_calls_timeouts_definite():
    for s in (400, 401, 402, 403, 404, 409, 422, 429):
        assert L.classify_create_failure(s) == "definite"
    for s in (500, 502, 503, 504, 408, 0, None, "x"):
        assert L.classify_create_failure(s) == "uncertain"


def test_customer_errors_do_not_leak_provider_names():
    for s in (0, 400, 401, 402, 404, 429, 500):
        msg = L.customer_error_for_status(s).lower()
        assert "novasolution" not in msg and "provider" not in msg and "api" not in msg


def test_parse_session_needs_a_traceable_id_and_never_invents():
    ok = L.parse_session_payload({"session": {"id": "s_1", "phone_number": "+15551234567", "status": "waiting", "expires_at": "2026-12-18T10:00:00Z"}})
    assert ok["raw_ok"] and ok["provider_session_id"] == "s_1" and ok["phone_number"] == "+15551234567"
    assert ok["expires_at"].year == 2026 and ok["expires_at"].tzinfo is not None
    # an order-style response: the bare id is NOT treated as a session id; number is the order number; no phone yet
    pend = L.parse_session_payload({"order": {"id": 99, "number": "MC260913ABCDEF", "status": "processing", "total_minor": 80000}})
    assert pend["raw_ok"] and pend["provider_order_number"] == "MC260913ABCDEF" and pend["provider_session_id"] is None and pend["phone_number"] is None
    assert not L.parse_session_payload({"ok": True})["raw_ok"]
    assert L.parse_session_payload({"id": "x"})["provider_session_id"] is None
    no_expiry = L.parse_session_payload({"session": {"id": "s_3"}, "phone": "+2348000000000"})
    assert no_expiry["expires_at"] is None and no_expiry["raw_ok"]
    assert not L.parse_session_payload("garbage")["raw_ok"] and not L.parse_session_payload(None)["raw_ok"]


def test_messages_only_use_provider_supplied_otp_and_dedupe_fingerprint():
    p = {"messages": [{"id": 1, "text": "Your code is 123456", "otp": "123456"}, {"id": 2, "text": "Code 999999"}, "plain text 4444"]}
    msgs = L.parse_messages(p)
    assert [m["otp"] for m in msgs] == ["123456", None, None]
    assert L.parse_messages(p)[0]["fingerprint"] == msgs[0]["fingerprint"]
    assert len({m["fingerprint"] for m in msgs}) == 3


def test_datetime_parsing():
    assert L.parse_datetime(1766000000).year == 2025
    assert L.parse_datetime(1766000000000).year == 2025
    assert L.parse_datetime("nonsense") is None and L.parse_datetime(None) is None and L.parse_datetime(True) is None


def test_status_mapping():
    assert L.map_provider_status("cancelled") == L.ST_CANCELLED
    assert L.map_provider_status("EXPIRED") == L.ST_EXPIRED
    assert L.map_provider_status("completed") == L.ST_COMPLETED
    assert L.map_provider_status("waiting_sms") == L.ST_ACTIVE
    assert L.map_provider_status("weird") is None and L.map_provider_status(None) is None


def test_verified_message_is_exact():
    assert L.VERIFIED_MESSAGE == "Your payment has been verified. Tap Get Number whenever you're ready."
