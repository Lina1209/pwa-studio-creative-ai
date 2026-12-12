import unittest
from types import SimpleNamespace
from unittest.mock import patch

import httpx
from fastapi import HTTPException

from app.services.owner_access_audit_service import audit_owner_access


OWNER = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"


class FakeResponse:
    content = b'[{"id":1}]'

    def raise_for_status(self):
        return None

    def json(self):
        return [{"id": 1}]


class OwnerAccessAuditTests(unittest.TestCase):
    def setUp(self):
        self.settings = SimpleNamespace(
            supabase_url="https://example.supabase.co",
            supabase_service_role_key="server-test-key",
        )

    @patch("app.services.owner_access_audit_service.httpx.post")
    def test_writes_access_audit_before_caller_returns_data(self, post):
        post.return_value = FakeResponse()
        result = audit_owner_access(
            self.settings, OWNER, "owner.finance.read", "finance_summary"
        )
        self.assertIsNone(result)
        self.assertEqual(
            post.call_args.args[0],
            "https://example.supabase.co/rest/v1/admin_audit_log",
        )
        payload = post.call_args.kwargs["json"]
        self.assertEqual(payload["actor_user_id"], OWNER)
        self.assertEqual(payload["action"], "owner.finance.read")
        self.assertEqual(payload["entity_type"], "owner_workspace")
        self.assertEqual(payload["entity_id"], "finance_summary")
        self.assertNotIn("secret", str(payload).lower())

    @patch("app.services.owner_access_audit_service.httpx.post")
    def test_empty_audit_response_fails_closed(self, post):
        class EmptyResponse(FakeResponse):
            content = b"[]"

            def json(self):
                return []

        post.return_value = EmptyResponse()
        with self.assertRaises(HTTPException) as error:
            audit_owner_access(
                self.settings, OWNER, "owner.finance.read", "finance_summary"
            )
        self.assertEqual(error.exception.status_code, 503)

    @patch("app.services.owner_access_audit_service.httpx.post")
    def test_audit_storage_outage_fails_closed(self, post):
        post.side_effect = httpx.ConnectError("database unavailable")
        with self.assertRaises(HTTPException) as error:
            audit_owner_access(
                self.settings, OWNER, "owner.workspace.read", "workspace_summary"
            )
        self.assertEqual(error.exception.status_code, 503)

    def test_unlisted_action_or_resource_is_rejected(self):
        with self.assertRaises(HTTPException) as error:
            audit_owner_access(
                self.settings, OWNER, "owner.finance.unknown", "finance_summary"
            )
        self.assertEqual(error.exception.status_code, 400)

    @patch("app.services.owner_access_audit_service.httpx.post")
    def test_finance_execution_audit_is_allowlisted(self, post):
        post.return_value = FakeResponse()
        result = audit_owner_access(
            self.settings, OWNER, "owner.finance.execute", "credit_refund"
        )
        self.assertIsNone(result)

    def test_missing_service_credentials_fail_closed(self):
        self.settings.supabase_service_role_key = None
        with self.assertRaises(HTTPException) as error:
            audit_owner_access(
                self.settings, OWNER, "owner.finance.read", "finance_summary"
            )
        self.assertEqual(error.exception.status_code, 503)


if __name__ == "__main__":
    unittest.main()
