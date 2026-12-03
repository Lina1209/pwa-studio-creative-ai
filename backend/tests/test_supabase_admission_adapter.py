import unittest
from unittest.mock import Mock, patch
import httpx
from app.core.config import Settings
from app.services.ai_admission_contract import AdmissionRequest, AdmissionStatus, AdmissionUnavailable, AdmissionRejected, require_admission
from app.services.supabase_admission_adapter import SupabaseAdmissionReservationAdapter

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

    def test_missing_credentials_fail_closed(self):
        with self.assertRaises(AdmissionUnavailable):
            SupabaseAdmissionReservationAdapter(Settings()).reserve(self.request)

if __name__ == "__main__":
    unittest.main()
