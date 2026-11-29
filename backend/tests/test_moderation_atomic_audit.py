import unittest
from types import SimpleNamespace
from unittest.mock import patch

from fastapi import HTTPException

from app.core.config import Settings
from app.services import moderation_service


class AtomicModerationAuditTests(unittest.TestCase):
    def setUp(self):
        self.settings = Settings(
            app_env="test",
            supabase_url="https://example.supabase.co",
            supabase_service_role_key="sb_secret_test_key",
        )

    @patch("app.services.moderation_service._request")
    @patch("app.services.moderation_service._rpc")
    def test_report_review_uses_single_transactional_rpc(self, rpc, request):
        rpc.return_value = {"id": "report-1", "status": "resolved"}
        payload = SimpleNamespace(status="resolved", moderator_note="Reviewed")
        result = moderation_service.review_user_report(
            self.settings, "report-1", "moderator-1", payload
        )
        self.assertEqual(result["status"], "resolved")
        rpc.assert_called_once_with(self.settings, "moderation_review_report", {
            "p_report_id": "report-1",
            "p_moderator_id": "moderator-1",
            "p_status": "resolved",
            "p_moderator_note": "Reviewed",
        })
        request.assert_not_called()

    @patch("app.services.moderation_service._rpc")
    def test_create_suspension_uses_transactional_rpc(self, rpc):
        rpc.return_value = {"id": "suspension-1", "user_id": "user-1"}
        payload = SimpleNamespace(
            user_id="user-1", reason="Repeated abuse", scope="community",
            expires_at=None,
        )
        result = moderation_service.create_suspension(
            self.settings, "moderator-1", payload
        )
        self.assertEqual(result["id"], "suspension-1")
        self.assertEqual(rpc.call_args.args[1], "moderation_create_suspension")

    @patch("app.services.moderation_service._rpc")
    def test_revoke_suspension_uses_transactional_rpc(self, rpc):
        rpc.return_value = {"id": "suspension-1"}
        result = moderation_service.revoke_suspension(
            self.settings, "moderator-1", "suspension-1"
        )
        self.assertEqual(result, {"success": True, "id": "suspension-1"})
        self.assertEqual(rpc.call_args.args[1], "moderation_revoke_suspension")

    @patch("app.services.moderation_service._rpc", return_value=None)
    def test_missing_report_is_404_without_audit_side_effect(self, rpc):
        payload = SimpleNamespace(status="resolved", moderator_note=None)
        with self.assertRaises(HTTPException) as raised:
            moderation_service.review_user_report(
                self.settings, "missing-report", "moderator-1", payload
            )
        self.assertEqual(raised.exception.status_code, 404)
        rpc.assert_called_once()


if __name__ == "__main__":
    unittest.main()
