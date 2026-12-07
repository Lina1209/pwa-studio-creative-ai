import unittest
from unittest.mock import MagicMock, patch
from uuid import uuid4

from app.core.config import Settings
from app.services.supabase_rest import service_role_headers
from app.services.usage_service import reserve_guest_chat_request


class SupabaseRestHeaderTests(unittest.TestCase):
    def test_legacy_service_role_jwt_uses_bearer_and_apikey(self):
        key = "eyJhbGciOiJIUzI1NiJ9.payload.signature"
        headers = service_role_headers(key)
        self.assertEqual(headers["apikey"], key)
        self.assertEqual(headers["Authorization"], "Bearer " + key)
        self.assertEqual(headers["Prefer"], "return=representation")

    def test_opaque_secret_key_is_never_sent_as_bearer(self):
        key = "sb_secret_example_only"
        headers = service_role_headers(key, prefer=None)
        self.assertEqual(headers["apikey"], key)
        self.assertNotIn("Authorization", headers)
        self.assertNotIn("Prefer", headers)

    def test_blank_key_fails_closed(self):
        with self.assertRaises(ValueError):
            service_role_headers("   ")

    @patch("app.services.usage_service.httpx.Client")
    def test_guest_quota_rpc_uses_secret_key_without_bearer(self, client_factory):
        client = MagicMock()
        client.__enter__.return_value = client
        client.__exit__.return_value = None
        response = MagicMock()
        response.json.return_value = True
        response.raise_for_status.return_value = None
        client.post.return_value = response
        client_factory.return_value = client
        settings = Settings(
            supabase_url="https://example.supabase.co",
            supabase_service_role_key="sb_secret_example_only",
        )

        result = reserve_guest_chat_request(settings, user_id="user-123")

        self.assertTrue(result)
        call = client.post.call_args
        self.assertEqual(
            call.args[0],
            "https://example.supabase.co/rest/v1/rpc/reserve_guest_chat_request",
        )
        self.assertEqual(call.kwargs["headers"]["apikey"], "sb_secret_example_only")
        self.assertNotIn("Authorization", call.kwargs["headers"])
        self.assertNotIn("Prefer", call.kwargs["headers"])
        self.assertEqual(
            call.kwargs["json"],
            {"p_user_id": "user-123", "p_max_requests": 10, "p_window_seconds": 3600},
        )

    @patch("app.services.usage_service.httpx.Client")
    def test_guest_quota_rpc_keeps_bearer_for_legacy_jwt(self, client_factory):
        client = MagicMock()
        client.__enter__.return_value = client
        client.__exit__.return_value = None
        response = MagicMock()
        response.json.return_value = False
        response.raise_for_status.return_value = None
        client.post.return_value = response
        client_factory.return_value = client
        key = "eyJhbGciOiJIUzI1NiJ9.payload.signature"
        settings = Settings(
            supabase_url="https://example.supabase.co",
            supabase_service_role_key=key,
        )

        result = reserve_guest_chat_request(settings, user_id="user-456")

        self.assertFalse(result)
        headers = client.post.call_args.kwargs["headers"]
        self.assertEqual(headers["apikey"], key)
        self.assertEqual(headers["Authorization"], "Bearer " + key)


if __name__ == "__main__":
    unittest.main()
