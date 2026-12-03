import unittest
from unittest.mock import Mock, patch
import httpx
from app.core.config import Settings
from app.services.ai_admission_contract import AdmissionRequest, AdmissionStatus, AdmissionUnavailable, AdmissionRejected, require_admission
from decimal import Decimal
from app.services.ai_service import AIResult
from app.services.supabase_admission_adapter import SupabaseAdmissionReservationAdapter, _micro_usd

class SupabaseAdmissionAdapterTests(unittest.TestCase):
    def setUp(self):
        self.settings = Settings(supabase_url="https://example.supabase.co", supabase_service_role_key="not-a-real-key")
        self.adapter = SupabaseAdmissionReservationAdapter(self.settings)
        self.request = AdmissionRequest("11111111-1111-4111-8111-111111111111", "retry-1", "chat", 1, "a" * 64)

    def mock_rpc(self, client_cls, result):
        response = Mock()
        response.json.return_value = result
        client = Mock()
        client.__enter__ = Mock(return_value=client)
        client.__exit__ = Mock(return_value=False)
        client.post.return_value = response
        client_cls.return_value = client
        return client, response

    @patch("app.services.supabase_admission_adapter.httpx.Client")
    def test_new_reservation_sends_digest_only(self, client_cls):
        client, response = self.mock_rpc(client_cls, [{"outcome":"created","reservation_id":"reservation-1"}])
        decision = self.adapter.reserve(self.request)
        self.assertEqual(decision.status, AdmissionStatus.ADMITTED)
        body = client.post.call_args.kwargs["json"]
        self.assertEqual(body["p_request_fingerprint"], self.request.reservation_fingerprint)
        self.assertNotIn("prompt", body)
        response.raise_for_status.assert_called_once()

    @patch("app.services.supabase_admission_adapter.httpx.Client")
    def test_duplicate_fails_closed_to_prevent_second_provider_call(self, client_cls):
        self.mock_rpc(client_cls, [{"outcome":"duplicate","reservation_id":"reservation-1"}])
        with self.assertRaisesRegex(AdmissionUnavailable, "duplicate_request"):
            self.adapter.reserve(self.request)

    @patch("app.services.supabase_admission_adapter.httpx.Client")
    def test_payload_conflict_is_rejected(self, client_cls):
        self.mock_rpc(client_cls, [{"outcome":"conflict","reservation_id":"reservation-1"}])
        with self.assertRaisesRegex(AdmissionRejected, "payload_conflict"):
            require_admission(self.adapter, self.request)

    @patch("app.services.supabase_admission_adapter.httpx.Client")
    def test_network_error_fails_closed(self, client_cls):
        client = Mock()
        client.__enter__ = Mock(return_value=client)
        client.__exit__ = Mock(return_value=False)
        client.post.side_effect = httpx.ConnectError("offline")
        client_cls.return_value = client
        with self.assertRaises(AdmissionUnavailable):
            self.adapter.reserve(self.request)

    @patch.object(SupabaseAdmissionReservationAdapter, "_rpc")
    def test_settlement_persists_measured_cost_as_integer_micro_usd(self, rpc):
        rpc.return_value = "settled"
        result = AIResult("ok", 120, 20, 140, Decimal("0.0012345"),
                          "litellm_response_cost", "deepseek/test", 60)
        self.adapter.settle("reservation-1", "deepseek", result)
        payload = rpc.call_args.args[1]
        self.assertEqual(rpc.call_args.args[0], "settle_ai_admission")
        self.assertEqual(payload["p_provider_cost_micro_usd"], 1235)
        self.assertEqual(payload["p_cached_input_tokens"], 60)
        self.assertNotIn("text", payload)
        self.assertNotIn("prompt", payload)

    @patch.object(SupabaseAdmissionReservationAdapter, "_rpc")
    def test_settlement_replay_is_idempotent(self, rpc):
        rpc.return_value = "already_settled"
        result = AIResult("ok", 1, 1, 2, None, None, "model", None)
        self.adapter.settle("reservation-1", "deepseek", result)
        self.assertEqual(rpc.call_args.args[0], "settle_ai_admission")

    @patch.object(SupabaseAdmissionReservationAdapter, "_rpc")
    def test_unknown_outcome_is_not_refunded(self, rpc):
        rpc.return_value = "marked"
        self.adapter.mark_outcome("reservation-1", "unknown_outcome", "provider_or_response_error")
        self.assertEqual(rpc.call_args.args[0], "mark_ai_admission_outcome")
        self.assertEqual(rpc.call_args.args[1]["p_status"], "unknown_outcome")

    def test_micro_usd_conversion_is_integer_and_non_negative(self):
        self.assertEqual(_micro_usd(Decimal("0.000001")), 1)
        self.assertEqual(_micro_usd(Decimal("0.0000005")), 1)
        self.assertIsNone(_micro_usd(Decimal("-1")))

    @patch.object(SupabaseAdmissionReservationAdapter, "_rpc")
    def test_wallet_hold_is_reserved_by_rpc_and_insufficient_balance_rejects(self, rpc):
        rpc.return_value = "held"
        self.adapter.reserve_credit_hold("reservation-1", self.request.user_id, 8_000_000, "price-v1")
        self.assertEqual(rpc.call_args.args[0], "reserve_studio_credit_hold")
        self.assertEqual(rpc.call_args.args[1]["p_held_microcredits"], 8_000_000)
        rpc.return_value = "insufficient_funds"
        with self.assertRaisesRegex(AdmissionRejected, "insufficient_studio_credits"):
            self.adapter.reserve_credit_hold("reservation-2", self.request.user_id, 9, "price-v1")

    @patch.object(SupabaseAdmissionReservationAdapter, "_rpc")
    def test_combined_settlement_sends_actual_credit_charge_and_provider_cost(self, rpc):
        rpc.return_value = "settled"
        result = AIResult("answer", 120, 20, 140, Decimal("0.001234"),
                          "provider_usage", "deepseek-flash", 60)
        self.adapter.settle_with_credits("reservation-1", "deepseek", result, 5_700_000)
        function, payload = rpc.call_args.args
        self.assertEqual(function, "settle_ai_admission_with_credits")
        self.assertEqual(payload["p_actual_charge_microcredits"], 5_700_000)
        self.assertEqual(payload["p_provider_cost_micro_usd"], 1234)
        self.assertNotIn("prompt", payload)
        self.assertNotIn("text", payload)

    @patch.object(SupabaseAdmissionReservationAdapter, "_rpc")
    def test_wallet_unknown_outcome_uses_hold_preserving_rpc(self, rpc):
        rpc.return_value = "marked"
        self.adapter.mark_outcome_with_credits("reservation-1", "unknown_outcome", "provider_timeout")
        self.assertEqual(rpc.call_args.args[0], "mark_ai_admission_outcome_with_credits")
        self.assertEqual(rpc.call_args.args[1]["p_status"], "unknown_outcome")

    def test_wallet_hold_rejects_boolean_amount(self):
        with self.assertRaises(AdmissionUnavailable):
            self.adapter.reserve_credit_hold("r", self.request.user_id, True, "price-v1")

    def test_missing_credentials_fail_closed(self):
        with self.assertRaises(AdmissionUnavailable):
            SupabaseAdmissionReservationAdapter(Settings()).reserve(self.request)

if __name__ == "__main__":
    unittest.main()
