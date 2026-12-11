import unittest
from unittest.mock import MagicMock, patch

import httpx
from fastapi import HTTPException

from app.core.config import Settings
from app.services.messaging_service import (
    ensure_target_not_owner,
    list_messages,
    send_message,
)

OWNER = "11111111-1111-4111-8111-111111111111"
OTHER = "22222222-2222-4222-8222-222222222222"
THREAD = "33333333-3333-4333-8333-333333333333"
MESSAGE = "44444444-4444-4444-8444-444444444444"


class CommunityAccessRegressionTests(unittest.TestCase):
    def _settings(self, **overrides):
        values = {
            "supabase_url": "https://example.supabase.co",
            "supabase_service_role_key": "test-server-key",
        }
        values.update(overrides)
        return Settings(**values)

    def test_owner_uuid_is_protected_without_auth_admin_lookup(self):
        settings = self._settings(owner_user_id=OWNER)
        with patch("app.services.messaging_service.httpx.get") as get:
            with self.assertRaises(HTTPException) as caught:
                ensure_target_not_owner(settings, OWNER)
        self.assertEqual(caught.exception.status_code, 403)
        get.assert_not_called()

    @patch("app.services.messaging_service.httpx.get")
    def test_owner_email_is_protected_by_server_side_auth_lookup(self, get):
        settings = self._settings(owner_email="owner@example.com")
        response = MagicMock()
        response.status_code = 200
        response.json.return_value = {"user": {"email": "OWNER@example.com"}}
        get.return_value = response

        with self.assertRaises(HTTPException) as caught:
            ensure_target_not_owner(settings, OTHER)

        self.assertEqual(caught.exception.status_code, 403)
        self.assertIn("/auth/v1/admin/users/" + OTHER, get.call_args.args[0])

    @patch("app.services.messaging_service.httpx.get")
    def test_owner_protection_fails_closed_when_auth_lookup_fails(self, get):
        settings = self._settings(owner_email="owner@example.com")
        get.side_effect = httpx.ConnectError("offline")

        with self.assertRaises(HTTPException) as caught:
            ensure_target_not_owner(settings, OTHER)

        self.assertEqual(caught.exception.status_code, 503)

    @patch("app.services.messaging_service._request")
    def test_message_history_requires_authenticated_thread_participation(self, request):
        request.return_value = []
        with self.assertRaises(HTTPException) as caught:
            list_messages(self._settings(), OTHER, THREAD)
        self.assertEqual(caught.exception.status_code, 404)
        params = request.call_args.kwargs["params"]
        self.assertEqual(params["id"], "eq." + THREAD)
        self.assertIn(OTHER, params["or"])

    @patch("app.services.messaging_service._request")
    def test_message_send_is_blocked_when_either_user_blocked_the_other(self, request):
        request.return_value = [{"id": "block"}]
        with self.assertRaises(HTTPException) as caught:
            send_message(self._settings(), OWNER, OTHER, "hello")
        self.assertEqual(caught.exception.status_code, 403)
        self.assertEqual(request.call_count, 1)
        self.assertEqual(request.call_args.args[2], "user_blocks")

    @patch("app.services.messaging_service.consume_community_rate_limit")
    @patch("app.services.messaging_service._request")
    def test_message_send_uses_atomic_per_minute_limit(self, request, limiter):
        request.return_value = []
        limiter.side_effect = HTTPException(status_code=429, detail="rate limited")
        with self.assertRaises(HTTPException) as caught:
            send_message(self._settings(), OWNER, OTHER, "hello")
        self.assertEqual(caught.exception.status_code, 429)
        limiter.assert_called_once_with(self._settings(), OWNER, "direct_message")
        self.assertEqual(request.call_count, 1)


if __name__ == "__main__":
    unittest.main()
