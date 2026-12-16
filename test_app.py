import os
import uuid
import unittest
from unittest.mock import patch

os.environ.setdefault("SECRET_KEY", "test-secret-key")
os.environ.setdefault("API_KEY", "test-api-key")
os.environ.setdefault("BANK_NAME", "OPay")
os.environ.setdefault("BANK_ACCOUNT_NAME", "Test Guardian")
os.environ.setdefault("BANK_ACCOUNT_NUMBER", "0000000000")
import app as panel


class PanelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        panel.app.config.update(TESTING=True, SESSION_COOKIE_SECURE=False)

    def setUp(self):
        with panel.app.app_context():
            panel.db.session.remove()
            panel.db.drop_all()
            panel.db.create_all()
        self.client = panel.app.test_client()
        self.client.post("/api/register", json={"username": "zenithuser", "email": "user@example.com", "password": "strong-password-123"})
        self.catalog = [{"id": "svc-1", "name": "Likes", "platform": "TikTok", "category": "Likes", "price_per_1000": 250, "base_price_per_1000": 200, "min": 10, "max": 100000, "refill": False}]

    def test_selling_price_applies_markup(self):
        with panel.app.app_context():
            panel.db.session.add(panel.Setting(key="markup_percent", value="25"))
            panel.db.session.commit()
            self.assertAlmostEqual(panel.selling_price(200), 250)

    def test_order_waits_for_payment_and_does_not_call_provider(self):
        rid = str(uuid.uuid4())
        with patch.object(panel, "refresh_catalog", return_value=(self.catalog, None)), patch.object(panel, "api_call") as call:
            response = self.client.post("/api/orders", json={"service": "svc-1", "link": "https://tiktok.com/@demo", "quantity": 1000, "request_id": rid})
        self.assertEqual(response.status_code, 201)
        data = response.get_json()
        self.assertEqual(data["status"], "Awaiting Payment")
        self.assertEqual(data["customer_total"], 250)
        self.assertEqual(data["payment_instructions"]["bank_name"], "OPay")
        self.assertEqual(call.call_count, 0)
        with panel.app.app_context():
            order = panel.db.session.get(panel.Order, data["order_id"])
            payment = panel.PaymentVerification.query.filter_by(order_id=order.id).first()
            self.assertEqual(payment.status, "Pending")
            self.assertTrue(payment.payment_code.startswith("ZB-"))

    def test_payment_submission_and_admin_confirmation_submit_provider_once(self):
        with patch.object(panel, "refresh_catalog", return_value=(self.catalog, None)), patch.object(panel, "send_telegram_alert"):
            created = self.client.post("/api/orders", json={"service": "svc-1", "link": "https://tiktok.com/@demo", "quantity": 1000, "request_id": str(uuid.uuid4())}).get_json()
            submitted = self.client.post(f"/api/orders/{created['order_id']}/payment", json={"sender_name": "Test Guardian", "payment_reference": "OPAY-REF-12345"})
        self.assertEqual(submitted.status_code, 200)
        with panel.app.app_context():
            admin = panel.User.query.filter_by(email="user@example.com").first()
            admin.is_admin = True
            panel.db.session.commit()
        with patch.object(panel, "api_call", return_value=({"order": {"id": 987, "quantity": 1000, "charge": 200, "status": "Pending"}}, None)) as call:
            with panel.app.app_context():
                payment = panel.PaymentVerification.query.filter_by(order_id=created["order_id"]).first()
                payment_id = payment.id
            confirmed = self.client.post(f"/api/admin/payments/{payment_id}/confirm", json={})
        self.assertEqual(confirmed.status_code, 200)
        self.assertEqual(call.call_count, 1)
        with panel.app.app_context():
            order = panel.db.session.get(panel.Order, created["order_id"])
            payment = panel.PaymentVerification.query.filter_by(order_id=order.id).first()
            self.assertEqual(payment.status, "Verified")
            self.assertEqual(order.upstream_order_id, "987")

    def test_provider_error_mapping(self):
        self.assertEqual(panel.provider_error_message(400, {"error": "Quantity below minimum"}), "Quantity below minimum")
        self.assertIn("fund the balance", panel.provider_error_message(402))
        self.assertIn("wait", panel.provider_error_message(429))
        self.assertIn("temporarily unavailable", panel.provider_error_message(503))


if __name__ == "__main__":
    unittest.main()
