import unittest
from unittest.mock import patch
from fastapi import HTTPException
from app.core.config import Settings
from app.services import credit_service as credits


class CreditServiceTests(unittest.TestCase):
    def setUp(self):
        self.settings = Settings(supabase_url="https://example.supabase.co",
                                 supabase_service_role_key="sb_secret_test")

    @patch("app.services.credit_service.httpx.get")
    def test_balance_splits_available_and_reserved_by_lot_type(self, get):
        get.return_value.json.return_value = [
            {"lot_type":"bonus","remaining_credits":100,"reserved_credits":20,
             "expires_at":"2030-01-01T00:00:00Z","created_at":"2029-01-01T00:00:00Z"},
            {"lot_type":"purchased","remaining_credits":300,"reserved_credits":0,
             "expires_at":None,"created_at":"2029-01-02T00:00:00Z"},
        ]
        get.return_value.raise_for_status.return_value = None
        result = credits.get_credit_balance(self.settings, "user-1")
        self.assertEqual(result["available_credits"], 380)
        self.assertEqual(result["reserved_credits"], 20)
        self.assertEqual(result["by_type"]["bonus"]["available"], 80)

    @patch("app.services.credit_service.httpx.get")
    def test_ledger_is_scoped_to_authenticated_user_and_paged(self, get):
        get.return_value.json.return_value = [{"entry_type":"grant","amount_credits":150}]
        get.return_value.raise_for_status.return_value = None
        rows = credits.list_credit_ledger(self.settings, "user-1", limit=25, offset=50)
        self.assertEqual(rows[0]["amount_credits"], 150)
        params = get.call_args.kwargs["params"]
        self.assertEqual(params["user_id"], "eq.user-1")
        self.assertEqual(params["limit"], "25")
        self.assertEqual(params["offset"], "50")

    def test_ledger_rejects_unbounded_pagination(self):
        with self.assertRaises(HTTPException):
            credits.list_credit_ledger(self.settings, "user-1", limit=1000)

    @patch("app.services.credit_service._rpc")
    def test_reservation_uses_server_side_quote_and_user(self, rpc):
        rpc.return_value = {"status":"reserved"}
        result = credits.reserve_credits(self.settings, user_id="user-1", quote_id="quote-1",
            idempotency_key="idem-1", amount_credits=35, price_version="v1",
            operation_type="image", operation_snapshot={"model":"test-model"})
        self.assertEqual(result["status"], "reserved")
        payload = rpc.call_args.args[2]
        self.assertEqual(payload["p_user_id"], "user-1")
        self.assertEqual(payload["p_amount_credits"], 35)
        self.assertEqual(payload["p_operation_snapshot"]["model"], "test-model")

    def test_reservation_rejects_non_integer_amount(self):
        with self.assertRaises(HTTPException):
            credits.reserve_credits(self.settings, user_id="u", quote_id="q",
                idempotency_key="i", amount_credits=1.5, price_version="v1",
                operation_type="image")


if __name__ == "__main__":
    unittest.main()
