import unittest
from types import SimpleNamespace
from unittest.mock import patch

from fastapi import HTTPException

from app.core.config import Settings
from app.services.moderation_service import create_user_report

REPORTER = "11111111-1111-4111-8111-111111111111"


class ReportRateLimitIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.settings = Settings(
            supabase_url="https://example.supabase.co",
            supabase_service_role_key="test-server-key",
        )
        self.payload = SimpleNamespace(
            reported_user_id=None,
            category="spam",
            description="This is a sufficiently detailed report.",
            content_reference=None,
        )

    @patch("app.services.moderation_service._request")
    @patch("app.services.moderation_service.consume_community_rate_limit")
    def test_report_consumes_daily_slot_before_insert(self, limiter, request):
        request.return_value = [{"id": "report-id", "status": "pending", "created_at": "now"}]

        result = create_user_report(self.settings, REPORTER, self.payload)

        limiter.assert_called_once_with(self.settings, REPORTER, "report_submission")
        request.assert_called_once()
        self.assertEqual(result["id"], "report-id")

    @patch("app.services.moderation_service._request")
    @patch("app.services.moderation_service.consume_community_rate_limit")
    def test_limited_report_is_not_inserted(self, limiter, request):
        limiter.side_effect = HTTPException(status_code=429, detail="rate limited")

        with self.assertRaises(HTTPException) as caught:
            create_user_report(self.settings, REPORTER, self.payload)

        self.assertEqual(caught.exception.status_code, 429)
        request.assert_not_called()


if __name__ == "__main__":
    unittest.main()
