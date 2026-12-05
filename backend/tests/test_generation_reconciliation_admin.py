import unittest
from unittest.mock import patch
from uuid import uuid4

from fastapi import HTTPException

from app.core.config import Settings
from app.services.generation_reconciliation_admin import list_generation_reconciliation


class GenerationReconciliationAdminTests(unittest.TestCase):
    def setUp(self):
        self.settings = Settings(
            supabase_url="https://example.supabase.co",
            supabase_service_role_key="test-only",
        )

    @patch("app.services.generation_reconciliation_admin._rest")
    def test_returns_unknown_and_cost_unknown_jobs_without_private_payloads(self, rest):
        unknown_id = str(uuid4())
        cost_id = str(uuid4())
        rest.return_value = [
            {
                "id": unknown_id,
                "owner_id": str(uuid4()),
                "kind": "image",
                "status": "processing",
                "provider": "Google",
                "model": "image-model",
                "prompt": "must never leak",
                "settings": {
                    "submission_state": "unknown",
                    "reconciliation_required": True,
                    "submission_started_at": "2026-12-05T10:00:00Z",
                    "object_path": "private/storage/path",
                    "provider_payload": {"secret": "never expose"},
                },
                "estimated_cost_usd": 0.067,
                "actual_cost_usd": None,
                "currency": "USD",
                "error_message": "provider raw response with possibly private data",
            },
            {
                "id": cost_id,
                "owner_id": str(uuid4()),
                "kind": "music",
                "status": "succeeded",
                "provider": "Google",
                "model": "lyria",
                "settings": {},
                "estimated_cost_usd": 0.08,
                "actual_cost_usd": None,
                "currency": "USD",
            },
            {
                "id": str(uuid4()),
                "kind": "speech",
                "status": "failed",
                "settings": {"reconciliation_required": False},
                "actual_cost_usd": 0.01,
            },
        ]

        rows = list_generation_reconciliation(self.settings, limit=500)

        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["category"], "unknown_submit")
        self.assertEqual(rows[1]["category"], "succeeded_cost_unknown")
        self.assertTrue(rows[1]["cost_unknown"])
        self.assertNotIn("prompt", rows[0])
        self.assertNotIn("settings", rows[0])
        self.assertNotIn("object_path", rows[0])
        self.assertNotIn("provider_payload", rows[0])
        self.assertNotIn("error_message", rows[0])
        self.assertEqual(rest.call_args.kwargs["params"]["limit"], "100")
        self.assertIn("reconciliation_required", rest.call_args.kwargs["params"]["or"])

    @patch("app.services.generation_reconciliation_admin._rest")
    def test_classifies_pre_submit_marker(self, rest):
        rest.return_value = [{
            "id": str(uuid4()),
            "kind": "video",
            "status": "processing",
            "settings": {
                "submission_state": "submitting",
                "reconciliation_required": True,
            },
        }]
        rows = list_generation_reconciliation(self.settings)
        self.assertEqual(rows[0]["category"], "submitting")

    @patch("app.services.generation_reconciliation_admin._rest")
    def test_unrecognized_submission_state_requires_review(self, rest):
        rest.return_value = [{
            "id": str(uuid4()),
            "kind": "speech",
            "status": "failed",
            "settings": {
                "submission_state": "rejected",
                "reconciliation_required": True,
            },
        }]
        rows = list_generation_reconciliation(self.settings)
        self.assertEqual(rows[0]["category"], "needs_review")

    @patch("app.services.generation_reconciliation_admin._rest")
    def test_invalid_rest_response_fails_closed(self, rest):
        rest.return_value = {"unexpected": "shape"}
        with self.assertRaises(HTTPException) as ctx:
            list_generation_reconciliation(self.settings)
        self.assertEqual(ctx.exception.status_code, 502)


if __name__ == "__main__":
    unittest.main()
