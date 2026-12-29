import unittest
from unittest.mock import Mock, patch

import httpx
from fastapi import HTTPException

from app.core.config import Settings
from app.services.moderation_service import _request


class ModerationStorageRetryTests(unittest.TestCase):
    def setUp(self):
        self.settings = Settings(
            app_env="test",
            supabase_url="https://project.supabase.co",
            supabase_service_role_key="eyJ.test.signature",
        )

    @patch("app.services.moderation_service.time.sleep")
    @patch("app.services.moderation_service.httpx.request")
    def test_get_retries_transient_transport_failure(self, request, sleep):
        response = Mock()
        response.content = b"[]"
        response.json.return_value = []
        response.raise_for_status.return_value = None
        request.side_effect = [httpx.ConnectError("temporary network failure"), response]

        result = _request(self.settings, "GET", "user_suspensions", params={"limit": "1"})

        self.assertEqual(result, [])
        self.assertEqual(request.call_count, 2)
        sleep.assert_called_once_with(0.25)

    @patch("app.services.moderation_service.time.sleep")
    @patch("app.services.moderation_service.httpx.request")
    def test_get_fails_closed_after_transient_failures(self, request, sleep):
        request.side_effect = httpx.ConnectTimeout("temporary network failure")

        with self.assertRaises(HTTPException) as raised:
            _request(self.settings, "GET", "user_suspensions")

        self.assertEqual(raised.exception.status_code, 503)
        self.assertEqual(raised.exception.detail, "Moderation storage is temporarily unavailable.")
        self.assertEqual(request.call_count, 3)
        self.assertEqual(sleep.call_count, 2)

    @patch("app.services.moderation_service.time.sleep")
    @patch("app.services.moderation_service.httpx.request")
    def test_moderation_writes_are_never_replayed(self, request, sleep):
        request.side_effect = httpx.ConnectError("temporary network failure")

        with self.assertRaises(HTTPException) as raised:
            _request(self.settings, "POST", "user_reports", payload={"category": "other"})

        self.assertEqual(raised.exception.status_code, 503)
        request.assert_called_once()
        sleep.assert_not_called()


if __name__ == "__main__":
    unittest.main()
