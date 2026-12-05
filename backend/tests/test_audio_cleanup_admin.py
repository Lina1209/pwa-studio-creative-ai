import unittest
from unittest.mock import patch
from uuid import uuid4

from fastapi import HTTPException

from app.core.config import Settings
from app.services.audio_cleanup_admin import (
    list_exhausted_audio_cleanup,
    requeue_exhausted_audio_cleanup,
)


class AudioCleanupAdminTests(unittest.TestCase):
    def setUp(self):
        self.settings = Settings(
            supabase_url="https://example.supabase.co",
            supabase_service_role_key="test-only",
        )

    @patch("app.services.audio_cleanup_admin._rest")
    def test_list_returns_only_safe_exhausted_fields(self, rest):
        rest.return_value = [{
            "id": str(uuid4()),
            "owner_id": str(uuid4()),
            "kind": "speech",
            "prompt": "must not leak",
            "settings": {"storage_cleanup": {
                "required": True, "exhausted": True, "attempt_count": 8,
                "object_path": "private/path", "last_error": ["object:TimeoutException"],
                "metadata_cleanup_pending": False, "object_cleanup_pending": True,
            }},
        }]
        rows = list_exhausted_audio_cleanup(self.settings)
        self.assertEqual(len(rows), 1)
        self.assertNotIn("prompt", rows[0])
        self.assertNotIn("object_path", rows[0])
        self.assertEqual(rows[0]["attempt_count"], 8)
        self.assertTrue(rows[0]["object_cleanup_pending"])
        self.assertEqual(rest.call_args.kwargs["params"]["limit"], "100")

    @patch("app.services.audio_cleanup_admin._rest")
    def test_requeue_calls_atomic_audited_rpc(self, rest):
        rest.return_value = {"status": "queued", "job_id": str(uuid4()), "kind": "music"}
        result = requeue_exhausted_audio_cleanup(self.settings, UUID_JOB := uuid4(), str(uuid4()))
        self.assertEqual(result["status"], "queued")
        self.assertEqual(rest.call_args.args[1], "POST")
        self.assertEqual(rest.call_args.args[2], "rpc/admin_requeue_audio_cleanup")
        self.assertEqual(rest.call_args.kwargs["json_body"]["p_job_id"], str(UUID_JOB))

    @patch("app.services.audio_cleanup_admin._rest")
    def test_active_lease_returns_conflict(self, rest):
        rest.return_value = {"status": "lease_active"}
        with self.assertRaises(HTTPException) as ctx:
            requeue_exhausted_audio_cleanup(self.settings, uuid4(), str(uuid4()))
        self.assertEqual(ctx.exception.status_code, 409)

    @patch("app.services.audio_cleanup_admin._rest")
    def test_missing_task_returns_404(self, rest):
        rest.return_value = {"status": "not_found"}
        with self.assertRaises(HTTPException) as ctx:
            requeue_exhausted_audio_cleanup(self.settings, uuid4(), str(uuid4()))
        self.assertEqual(ctx.exception.status_code, 404)

    def test_invalid_actor_is_rejected_before_rpc(self):
        with patch("app.services.audio_cleanup_admin._rest") as rest:
            with self.assertRaises(HTTPException) as ctx:
                requeue_exhausted_audio_cleanup(self.settings, uuid4(), "not-a-uuid")
        self.assertEqual(ctx.exception.status_code, 403)
        rest.assert_not_called()


if __name__ == "__main__":
    unittest.main()
