"""Durable provider pre-submit marker tests; no network or paid provider calls."""
import unittest
from unittest.mock import Mock

from fastapi import HTTPException

from app.services.provider_submission import mark_provider_submission_started


class ProviderSubmissionIntentTests(unittest.TestCase):
    def setUp(self):
        self.settings = object()
        self.job = {"id": "job-123", "settings": {"quote_id": "quote-456"}}

    def test_persists_submitting_marker_before_provider_call(self):
        rest = Mock(return_value=[{"id": "job-123"}])
        mark_provider_submission_started(
            self.settings, "owner-1", self.job, rest,
            provider="google", model="gemini-test",
        )
        args, kwargs = rest.call_args
        self.assertEqual(args[:3], (self.settings, "PATCH", "generation_jobs"))
        self.assertEqual(kwargs["params"]["status"], "eq.processing")
        self.assertEqual(kwargs["json_body"]["status"], "processing")
        settings = kwargs["json_body"]["settings"]
        self.assertEqual(settings["quote_id"], "quote-456")
        self.assertEqual(settings["submission_state"], "submitting")
        self.assertTrue(settings["reconciliation_required"])
        self.assertTrue(settings["submission_started_at"])
        self.assertEqual(kwargs["headers"], {"Prefer": "return=representation"})

    def test_fails_closed_when_marker_write_returns_no_row(self):
        rest = Mock(return_value=[])
        with self.assertRaises(HTTPException) as caught:
            mark_provider_submission_started(
                self.settings, "owner-1", self.job, rest,
                provider="google", model="gemini-test",
            )
        self.assertEqual(caught.exception.status_code, 503)
        rest.assert_called_once()

    def test_fails_closed_when_marker_write_raises(self):
        rest = Mock(side_effect=RuntimeError("database unavailable"))
        with self.assertRaises(HTTPException) as caught:
            mark_provider_submission_started(
                self.settings, "owner-1", self.job, rest,
                provider="google", model="gemini-test",
            )
        self.assertEqual(caught.exception.status_code, 503)

    def test_requires_a_persisted_job_id(self):
        rest = Mock()
        with self.assertRaises(HTTPException):
            mark_provider_submission_started(
                self.settings, "owner-1", {}, rest,
                provider="google", model="gemini-test",
            )
        rest.assert_not_called()


if __name__ == "__main__":
    unittest.main()
