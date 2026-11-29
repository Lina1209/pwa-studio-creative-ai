import unittest
from types import SimpleNamespace
from unittest.mock import patch

from fastapi import HTTPException

from app.core.config import Settings
from app.services.messaging_service import _consume_message_rate_limit


class DirectMessageRateLimitTests(unittest.TestCase):
    def setUp(self):
        self.settings = Settings(
            app_env="test",
            supabase_url="https://example.supabase.co",
            supabase_service_role_key="sb_secret_test_key",
        )
        self.sender_id = "00000000-0000-0000-0000-000000000001"

    @patch("app.services.messaging_service.httpx.post")
    def test_allowed_attempt_calls_atomic_rpc(self, post):
        response = SimpleNamespace(json=lambda: {"allowed": True, "remaining": 19})
        response.raise_for_status = lambda: None
        post.return_value = response

        _consume_message_rate_limit(self.settings, self.sender_id)

        self.assertIn("/rpc/consume_direct_message_rate_limit", post.call_args.args[0])
        self.assertEqual(post.call_args.kwargs["json"], {
            "p_sender_id": self.sender_id,
            "p_window_seconds": 60,
            "p_max_messages": 20,
        })
        headers = post.call_args.kwargs["headers"]
        self.assertEqual(headers["apikey"], "sb_secret_test_key")
        self.assertNotIn("Authorization", headers)

    @patch("app.services.messaging_service.httpx.post")
    def test_denied_attempt_returns_retry_after(self, post):
        response = SimpleNamespace(json=lambda: {
            "allowed": False, "reason": "rate_limited", "retry_after_seconds": 17
        })
        response.raise_for_status = lambda: None
        post.return_value = response

        with self.assertRaises(HTTPException) as raised:
            _consume_message_rate_limit(self.settings, self.sender_id)

        self.assertEqual(raised.exception.status_code, 429)
        self.assertEqual(raised.exception.headers["Retry-After"], "17")


    @patch("app.services.messaging_service.httpx.post")
    def test_rpc_server_error_fails_closed(self, post):
        import httpx
        request = httpx.Request("POST", "https://example.supabase.co/rest/v1/rpc/consume_direct_message_rate_limit")
        response = httpx.Response(500, request=request)
        post.return_value = SimpleNamespace(
            raise_for_status=lambda: (_ for _ in ()).throw(httpx.HTTPStatusError(
                "server error", request=request, response=response
            ))
        )

        with self.assertRaises(HTTPException) as raised:
            _consume_message_rate_limit(self.settings, self.sender_id)

        self.assertEqual(raised.exception.status_code, 503)

    @patch("app.services.messaging_service.httpx.post")
    def test_rpc_unavailable_fails_closed(self, post):
        import httpx
        post.side_effect = httpx.ConnectError("offline")

        with self.assertRaises(HTTPException) as raised:
            _consume_message_rate_limit(self.settings, self.sender_id)

        self.assertEqual(raised.exception.status_code, 503)


if __name__ == "__main__":
    unittest.main()
