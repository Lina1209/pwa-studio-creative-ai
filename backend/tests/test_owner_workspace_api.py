import unittest
from unittest.mock import patch

from fastapi import HTTPException
from fastapi.testclient import TestClient

from app import main
from app.services.auth import StudioUser, require_owner_workspace


OWNER = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"


class OwnerWorkspaceApiTests(unittest.TestCase):
    def setUp(self):
        self.owner = StudioUser(
            user_id=OWNER,
            email="owner@example.com",
            role="admin",
            assurance_level="aal1",
        )
        main.app.dependency_overrides[require_owner_workspace] = lambda: self.owner
        self.audit = patch.object(main, "audit_owner_access")
        self.audit_mock = self.audit.start()
        self.addCleanup(self.audit.stop)
        self.client = TestClient(main.app)
        self.addCleanup(self.client.close)
        self.addCleanup(main.app.dependency_overrides.clear)

    def test_owner_summary_is_audited_and_not_cached(self):
        response = self.client.get("/api/owner/workspace/summary")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["cache-control"], "private, no-store")
        self.assertEqual(response.headers["pragma"], "no-cache")
        body = response.json()
        self.assertEqual(body["owner"]["id"], OWNER)
        self.assertEqual(body["workspaces"]["personal_account"]["status"], "available")
        self.assertEqual(body["workspaces"]["finance_office"]["status"], "locked")
        self.assertEqual(body["workspaces"]["ai_accountant"]["status"], "not_enabled")
        self.audit_mock.assert_called_once_with(
            main.settings, OWNER, "owner.workspace.read", "workspace_summary"
        )

    def test_legacy_admin_identity_route_is_owner_only_and_audited(self):
        route = next(
            route for route in main.app.routes
            if getattr(route, "path", None) == "/api/admin/me"
        )
        dependencies = {item.call for item in route.dependant.dependencies}
        from app.services.auth import require_admin
        self.assertIn(require_owner_workspace, dependencies)
        self.assertNotIn(require_admin, dependencies)
        response = self.client.get("/api/admin/me")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["cache-control"], "private, no-store")
        self.audit_mock.assert_called_once_with(
            main.settings, OWNER, "owner.workspace.read", "workspace_summary"
        )

    def test_audit_failure_blocks_owner_summary(self):
        self.audit_mock.side_effect = HTTPException(
            status_code=503, detail="Owner access audit is unavailable."
        )
        response = self.client.get("/api/owner/workspace/summary")
        self.assertEqual(response.status_code, 503)

    def test_owner_dependency_denial_blocks_direct_route_access(self):
        main.app.dependency_overrides[require_owner_workspace] = lambda: (
            (_ for _ in ()).throw(HTTPException(status_code=403, detail="Owner only"))
        )
        response = self.client.get("/api/owner/workspace/summary")
        self.assertEqual(response.status_code, 403)
        self.audit_mock.assert_not_called()


if __name__ == "__main__":
    unittest.main()
