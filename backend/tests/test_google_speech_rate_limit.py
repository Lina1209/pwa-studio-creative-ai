import unittest
from unittest.mock import Mock, patch

import httpx
from fastapi import HTTPException

from app.core.config import Settings
from app.services.google_speech_rate_limit import consume_google_speech_rate_limit


class GoogleSpeechRateLimitTests(unittest.TestCase):
    def setUp(self):
        self.settings = Settings(
            supabase_url="https://example.supabase.co",
            supabase_service_role_key="test-service-role",
        )

    @patch("app.services.google_speech_rate_limit.httpx.post")
    def test_allowed_slot(self, post):
        post.return_value = Mock(status_code=200, content=b"true", json=lambda: True)
        consume_google_speech_rate_limit(self.settings, "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa")
        self.assertIn("consume_google_speech_rate_limit", post.call_args.args[0])

    @patch("app.services.google_speech_rate_limit.httpx.post")
    def test_rate_limit_rejects(self, post):
        post.return_value = Mock(status_code=200, content=b"false", json=lambda: False)
        with self.assertRaises(HTTPException) as caught:
            consume_google_speech_rate_limit(self.settings, "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa")
        self.assertEqual(caught.exception.status_code, 429)

    @patch("app.services.google_speech_rate_limit.httpx.post")
    def test_storage_failure_fails_closed(self, post):
        post.side_effect = httpx.ConnectError("offline")
        with self.assertRaises(HTTPException) as caught:
            consume_google_speech_rate_limit(self.settings, "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa")
        self.assertEqual(caught.exception.status_code, 503)


if __name__ == "__main__":
    unittest.main()
