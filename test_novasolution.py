import unittest
from unittest.mock import patch

import novasolution_integration as nova


class NovaPricingTests(unittest.TestCase):
    @patch.object(nova, "nova_request")
    def test_kobo_catalog_price_and_100_percent_markup(self, mock_request):
        mock_request.return_value = ({
            "categories": ["Instagram"],
            "services": [{
                "id": 90,
                "name": "Instagram followers",
                "min_qty": 100,
                "max_qty": 100000,
                "price_minor": 25000,
                "billing_unit": "per_thousand",
            }],
            "page": 1,
            "has_more": False,
        }, None)
        nova._catalog_cache["data"] = None
        result, error = nova.fetch_nova_smm_catalog(force=True)
        self.assertIsNone(error)
        service = result["services"][0]
        self.assertEqual(service["id"], "nova:90")
        self.assertEqual(service["base_price_per_1000"], 250.0)
        self.assertEqual(service["price_per_1000"], 500.0)
        self.assertEqual(service["min"], 100)
        self.assertEqual(service["max"], 100000)

    @patch.dict("os.environ", {"MONEYCODES_KEY": "sk_test_demo", "MONEYCODES_MODE": "sandbox"})
    def test_sandbox_key_is_never_allowed_to_submit_live_order(self):
        class Order:
            provider_service_id = "90"
            quantity = 100
            link = "https://instagram.com/example"
            request_id = "00000000-0000-4000-8000-000000000001"
        ok, error = nova.submit_nova_smm_order(Order())
        self.assertFalse(ok)
        self.assertEqual(error["status"], 409)
        self.assertIn("no provider order was sent", error["message"].lower())


if __name__ == "__main__":
    unittest.main()
