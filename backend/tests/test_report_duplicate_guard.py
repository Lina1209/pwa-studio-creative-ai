import unittest
from types import SimpleNamespace
from unittest.mock import patch

import httpx
from fastapi import HTTPException

from app.core.config import Settings
from app.services.report_duplicate_guard import guard_duplicate_report


class ReportDuplicateGuardTests(unittest.TestCase):
    def setUp(self):
        self.settings = Settings(
            app_env="test",
            supabase_url="https://example.supabase.co",
            supabase_service_role_key="sb_secret_test_key",
        )
        self.reporter = "00000000-0000-0000-0000-000000000001"
        self.payload = SimpleNamespace(
            reported_user_id="00000000-0000-0000-0000-000000000002",
            category="harassment",
            content_reference="post:123",
        )

    @patch("app.services.report_duplicate_guard.httpx.post")
    def test_allowed_report_calls_atomic_rpc(self, post):
        response = SimpleNamespace(json=lambda: {"allowed": True})
        response.raise_for_status = lambda: None
        post.return_value = response

        guard_duplicate_report(self.settings, self.reporter, self.payload)

        self.assertIn("/rpc/consume_report_duplicate_guard", post.call_args.args[0])
        self.assertEqual(post.call_args.kwargs["json"]["p_reporter_user_id"], self.reporter)
        self.assertEqual(post.call_args.kwargs["json"]["p_cooldown_seconds"], 86400)

    @patch("app.services.report_duplicate_guard.httpx.post")
    def test_duplicate_returns_conflict_and_retry_after(self, post):
        response = SimpleNamespace(json=lambda: {"allowed": False, "retry_after_seconds": 1200})
        response.raise_for_status = lambda: None
        post.return_value = response

        with self.assertRaises(HTTPException) as raised:
            guard_duplicate_report(self.settings, self.reporter, self.payload)

        self.assertEqual(raised.exception.status_code, 409)
        self.assertEqual(raised.exception.headers["Retry-After"], "1200")

    @patch("app.services.report_duplicate_guard.httpx.post")
    def test_rpc_failure_fails_closed(self, post):
        post.side_effect = httpx.ConnectError("offline")
        with self.assertRaises(HTTPException) as raised:
            guard_duplicate_report(self.settings, self.reporter, self.payload)
        self.assertEqual(raised.exception.status_code, 503)


if __name__ == "__main__":
    unittest.main()
