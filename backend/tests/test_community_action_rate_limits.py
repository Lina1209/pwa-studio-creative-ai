import unittest
from types import SimpleNamespace
from unittest.mock import patch

import httpx
from fastapi import HTTPException

from app.core.config import Settings
from app.services.community_rate_limit import (
    ACTION_LIMITS,
    consume_community_rate_limit,
)


class CommunityActionRateLimitTests(unittest.TestCase):
    def setUp(self):
        self.settings = Settings(
            app_env="test",
            supabase_url="https://example.supabase.co",
            supabase_service_role_key="sb_secret_test_key",
        )
        self.user_id = "00000000-0000-0000-0000-000000000001"

    def test_action_limits_are_bounded(self):
        self.assertEqual(ACTION_LIMITS["profile_search"], (60, 12))
        self.assertEqual(ACTION_LIMITS["profile_view"], (60, 30))
        self.assertEqual(ACTION_LIMITS["report_create"], (86400, 5))
        self.assertEqual(ACTION_LIMITS["block_action"], (60, 10))

    @patch("app.services.community_rate_limit.httpx.post")
    def test_allowed_action_calls_atomic_rpc(self, post):
        response = SimpleNamespace(json=lambda: {"allowed": True, "remaining": 11})
        response.raise_for_status = lambda: None
        post.return_value = response

        consume_community_rate_limit(self.settings, self.user_id, "profile_search")

        self.assertIn("/rpc/consume_community_rate_limit", post.call_args.args[0])
        self.assertEqual(post.call_args.kwargs["json"], {
            "p_user_id": self.user_id,
            "p_action_key": "profile_search",
            "p_window_seconds": 60,
            "p_max_events": 12,
        })
        headers = post.call_args.kwargs["headers"]
        self.assertEqual(headers["apikey"], "sb_secret_test_key")
        self.assertNotIn("Authorization", headers)

    @patch("app.services.community_rate_limit.httpx.post")
    def test_denied_action_returns_retry_after(self, post):
        response = SimpleNamespace(json=lambda: {
            "allowed": False, "reason": "rate_limited", "retry_after_seconds": 75
        })
        response.raise_for_status = lambda: None
        post.return_value = response

        with self.assertRaises(HTTPException) as raised:
            consume_community_rate_limit(self.settings, self.user_id, "report_create")

        self.assertEqual(raised.exception.status_code, 429)
        self.assertEqual(raised.exception.headers["Retry-After"], "75")

    @patch("app.services.community_rate_limit.httpx.post")
    def test_rpc_network_failure_fails_closed(self, post):
        post.side_effect = httpx.ConnectError("offline")

        with self.assertRaises(HTTPException) as raised:
            consume_community_rate_limit(self.settings, self.user_id, "profile_view")

        self.assertEqual(raised.exception.status_code, 503)

    @patch("app.services.community_rate_limit.httpx.post")
    def test_rpc_http_error_fails_closed(self, post):
        request = httpx.Request("POST", "https://example.supabase.co/rest/v1/rpc/consume_community_rate_limit")
        response = httpx.Response(500, request=request)
        post.return_value = SimpleNamespace(
            raise_for_status=lambda: (_ for _ in ()).throw(
                httpx.HTTPStatusError("server error", request=request, response=response)
            )
        )

        with self.assertRaises(HTTPException) as raised:
            consume_community_rate_limit(self.settings, self.user_id, "block_action")

        self.assertEqual(raised.exception.status_code, 503)


if __name__ == "__main__":
    unittest.main()
