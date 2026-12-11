import unittest
import httpx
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
        result = credits.reserve_credits(self.settings, user_id="user-1", quote_id="92000000-0000-0000-0000-000000000001",
            idempotency_key="92000000-0000-0000-0000-000000000002", amount_credits=35, price_version="v1",
            operation_type="image", operation_snapshot={"model":"test-model"})
        self.assertEqual(result["status"], "reserved")
        payload = rpc.call_args.args[2]
        self.assertEqual(payload["p_user_id"], "user-1")
        self.assertEqual(payload["p_amount_credits"], 35)
        self.assertEqual(payload["p_operation_snapshot"]["model"], "test-model")

    @patch("app.services.credit_service._rpc")
    def test_expiry_calls_bounded_database_batch(self, rpc):
        rpc.return_value = {"processed_lots": 2, "expired_credits": 75}
        result = credits.expire_credit_lots(self.settings, batch_size=25)
        self.assertEqual(result["expired_credits"], 75)
        self.assertEqual(rpc.call_args.args[1], "expire_studio_credit_lots")
        self.assertEqual(rpc.call_args.args[2], {"p_batch_size": 25})

    def test_expiry_rejects_unbounded_batch(self):
        with self.assertRaises(HTTPException):
            credits.expire_credit_lots(self.settings, batch_size=501)

    @patch("app.services.credit_service._rpc")
    def test_refund_passes_actor_reason_and_idempotency(self, rpc):
        rpc.return_value = {"credits": 30}
        result = credits.refund_credit_reservation(
            self.settings, quote_id="quote-1", actor_user_id="owner-1",
            reason="Provider failure", idempotency_key="refund-key-001")
        self.assertEqual(result["credits"], 30)
        payload = rpc.call_args.args[2]
        self.assertEqual(payload["p_actor_user_id"], "owner-1")
        self.assertEqual(payload["p_idempotency_key"], "refund-key-001")

    def test_refund_requires_reason_and_idempotency_key(self):
        with self.assertRaises(HTTPException):
            credits.refund_credit_reservation(self.settings, quote_id="q",
                actor_user_id="owner", reason=" ", idempotency_key="refund-key-001")
        with self.assertRaises(HTTPException):
            credits.refund_credit_reservation(self.settings, quote_id="q",
                actor_user_id="owner", reason="valid reason", idempotency_key="x")


    @patch("app.services.credit_service.httpx.post")
    def test_rpc_maps_insufficient_credits_to_payment_required(self, post):
        response = httpx.Response(
            400, text='{"message":"insufficient_credits"}',
            request=httpx.Request("POST", "https://example.supabase.co/rest/v1/rpc/reserve_studio_credits")
        )
        post.return_value.raise_for_status.side_effect = httpx.HTTPStatusError(
            "insufficient", request=response.request, response=response
        )
        with self.assertRaises(HTTPException) as caught:
            credits._rpc(self.settings, "reserve_studio_credits", {})
        self.assertEqual(caught.exception.status_code, 402)

    @patch("app.services.credit_service.httpx.post")
    def test_rpc_maps_refund_conflicts_to_conflict(self, post):
        response = httpx.Response(
            409, text='{"message":"credit_refund_conflict"}',
            request=httpx.Request("POST", "https://example.supabase.co/rest/v1/rpc/refund_studio_credit_reservation")
        )
        post.return_value.raise_for_status.side_effect = httpx.HTTPStatusError(
            "conflict", request=response.request, response=response
        )
        with self.assertRaises(HTTPException) as caught:
            credits._rpc(self.settings, "refund_studio_credit_reservation", {})
        self.assertEqual(caught.exception.status_code, 409)

    @patch("app.services.credit_service.httpx.post")
    def test_rpc_fails_closed_on_network_timeout(self, post):
        post.side_effect = httpx.ConnectTimeout("simulated timeout")
        with self.assertRaises(HTTPException) as caught:
            credits._rpc(self.settings, "reserve_studio_credits", {})
        self.assertEqual(caught.exception.status_code, 503)

    @patch("app.services.credit_service.httpx.post")
    def test_rpc_fails_closed_on_empty_database_result(self, post):
        post.return_value.raise_for_status.return_value = None
        post.return_value.json.return_value = []
        with self.assertRaises(HTTPException) as caught:
            credits._rpc(self.settings, "reserve_studio_credits", {})
        self.assertEqual(caught.exception.status_code, 503)

    def test_reservation_rejects_invalid_uuid_keys(self):
        with self.assertRaises(HTTPException):
            credits.reserve_credits(self.settings, user_id="u", quote_id="not-a-uuid",
                idempotency_key="92000000-0000-0000-0000-000000000002", amount_credits=1,
                price_version="v1", operation_type="image")
        with self.assertRaises(HTTPException):
            credits.reserve_credits(self.settings, user_id="u", quote_id="92000000-0000-0000-0000-000000000001",
                idempotency_key="idem-1", amount_credits=1, price_version="v1", operation_type="image")

    def test_reservation_rejects_non_integer_amount(self):
        with self.assertRaises(HTTPException):
            credits.reserve_credits(self.settings, user_id="u", quote_id="q",
                idempotency_key="i", amount_credits=1.5, price_version="v1",
                operation_type="image")


if __name__ == "__main__":
    unittest.main()
