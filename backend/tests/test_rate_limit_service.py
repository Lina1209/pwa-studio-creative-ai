import unittest
from unittest.mock import MagicMock, patch

import httpx
from fastapi import HTTPException

from app.core.config import Settings
from app.services.rate_limit_service import consume_community_rate_limit

USER = "11111111-1111-4111-8111-111111111111"


class CommunityRateLimitTests(unittest.TestCase):
    def setUp(self):
        self.settings = Settings(
            supabase_url="https://example.supabase.co",
            supabase_service_role_key="test-server-key",
        )

    @patch("app.services.rate_limit_service.httpx.post")
    def test_calls_atomic_rpc_with_server_defined_action(self, post):
        response = MagicMock()
        response.json.return_value = True
        post.return_value = response

        consume_community_rate_limit(self.settings, USER, "report_submission")

        self.assertIn("/rest/v1/rpc/consume_community_rate_limit", post.call_args.args[0])
        self.assertEqual(post.call_args.kwargs["json"], {
            "p_user_id": USER, "p_action": "report_submission"
        })

    @patch("app.services.rate_limit_service.httpx.post")
    def test_rejects_when_atomic_rpc_denies_slot(self, post):
        response = MagicMock()
        response.json.return_value = False
        post.return_value = response

        with self.assertRaises(HTTPException) as caught:
            consume_community_rate_limit(self.settings, USER, "direct_message")
        self.assertEqual(caught.exception.status_code, 429)

    @patch("app.services.rate_limit_service.httpx.post")
    def test_fails_closed_when_rpc_is_unavailable(self, post):
        post.side_effect = httpx.ConnectError("offline")

        with self.assertRaises(HTTPException) as caught:
            consume_community_rate_limit(self.settings, USER, "report_submission")
        self.assertEqual(caught.exception.status_code, 503)

    def test_rejects_unknown_action_before_network_call(self):
        with patch("app.services.rate_limit_service.httpx.post") as post:
            with self.assertRaises(HTTPException) as caught:
                consume_community_rate_limit(self.settings, USER, "custom_limit")
        self.assertEqual(caught.exception.status_code, 500)
        post.assert_not_called()


if __name__ == "__main__":
    unittest.main()
