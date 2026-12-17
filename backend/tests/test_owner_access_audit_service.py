import unittest
from types import SimpleNamespace
from unittest.mock import patch

import httpx
from fastapi import HTTPException

from app.services.owner_access_audit_service import audit_owner_access


USER_ID = "123e4567-e89b-12d3-a456-426614174000"
SETTINGS = SimpleNamespace(
    supabase_url="https://example.supabase.co",
    supabase_service_role_key="server-only-test-key",
)


class OwnerAccessAuditTests(unittest.TestCase):
    @patch("app.services.owner_access_audit_service.httpx.post")
    def test_writes_append_only_audit_event_before_data_is_returned(self, post):
        post.return_value = httpx.Response(
            201, json=[{"id": 1}],
            request=httpx.Request("POST", "https://example.supabase.co/rest/v1/admin_audit_log"),
        )
        self.assertIsNone(audit_owner_access(SETTINGS, USER_ID, "owner.finance.read", "finance_summary"))
        self.assertEqual(post.call_args.kwargs["json"]["actor_user_id"], USER_ID)
        self.assertEqual(post.call_args.kwargs["json"]["action"], "owner.finance.read")
        self.assertEqual(post.call_args.kwargs["json"]["entity_id"], "finance_summary")

    def test_invalid_action_or_resource_is_rejected_before_network(self):
        with patch("app.services.owner_access_audit_service.httpx.post") as post:
            with self.assertRaises(HTTPException) as error:
                audit_owner_access(SETTINGS, USER_ID, "arbitrary", "finance_summary")
            self.assertEqual(error.exception.status_code, 400)
            post.assert_not_called()

    def test_missing_storage_configuration_fails_closed(self):
        with self.assertRaises(HTTPException) as error:
            audit_owner_access(SimpleNamespace(supabase_url=None, supabase_service_role_key=None),
                               USER_ID, "owner.finance.read", "finance_summary")
        self.assertEqual(error.exception.status_code, 503)

    @patch("app.services.owner_access_audit_service.httpx.post")
    def test_audit_write_failure_blocks_protected_read(self, post):
        post.side_effect = httpx.ConnectTimeout("isolated test timeout")
        with self.assertRaises(HTTPException) as error:
            audit_owner_access(SETTINGS, USER_ID, "owner.finance.read", "finance_summary")
        self.assertEqual(error.exception.status_code, 503)

    @patch("app.services.owner_access_audit_service.httpx.post")
    def test_empty_audit_response_fails_closed(self, post):
        post.return_value = httpx.Response(
            201, json=[],
            request=httpx.Request("POST", "https://example.supabase.co/rest/v1/admin_audit_log"),
        )
        with self.assertRaises(HTTPException) as error:
            audit_owner_access(SETTINGS, USER_ID, "owner.finance.read", "finance_summary")
        self.assertEqual(error.exception.status_code, 503)


if __name__ == "__main__":
    unittest.main()
