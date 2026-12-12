import unittest
from unittest.mock import patch

from fastapi import HTTPException
from fastapi.testclient import TestClient

from app import main
from app.services.auth import StudioUser, require_owner_workspace


OWNER = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"


class OwnerWorkspaceHealthTests(unittest.TestCase):
    def setUp(self):
        self.owner = StudioUser(OWNER, "owner@example.com", "admin")
        main.app.dependency_overrides[require_owner_workspace] = lambda: self.owner
        self.audit = patch.object(main, "audit_owner_access")
        self.audit_mock = self.audit.start()
        self.addCleanup(self.audit.stop)
        self.client = TestClient(main.app)
        self.addCleanup(self.client.close)
        self.addCleanup(main.app.dependency_overrides.clear)

    def test_health_snapshot_is_audited_private_and_explicit_about_unprobed_services(self):
        response = self.client.get("/api/owner/workspace/health")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["cache-control"], "private, no-store")
        self.assertEqual(response.headers["pragma"], "no-cache")
        body = response.json()
        self.assertEqual(body["source"], "backend_runtime_configuration")
        self.assertEqual(body["freshness"], "fresh")
        self.assertEqual(body["completeness"], "partial")
        self.assertEqual(body["platform"]["api_process"], "responding")
        self.assertEqual(body["ai"]["provider_reachability"], "not_probed")
        self.assertEqual(body["dependencies"]["database_connectivity"], "not_probed")
        self.assertEqual(body["dependencies"]["queue_health"], "not_available")
        self.assertNotIn("deepseek_api_key", str(body))
        self.assertNotIn("service_role_key", str(body))
        self.audit_mock.assert_called_once_with(
            main.settings, OWNER, "owner.workspace.read", "workspace_health"
        )

    def test_audit_failure_prevents_health_snapshot_disclosure(self):
        self.audit_mock.side_effect = HTTPException(status_code=503, detail="audit unavailable")
        response = self.client.get("/api/owner/workspace/health")
        self.assertEqual(response.status_code, 503)

    def test_non_owner_is_denied_before_audit(self):
        main.app.dependency_overrides[require_owner_workspace] = lambda: (
            (_ for _ in ()).throw(HTTPException(status_code=403, detail="Owner only"))
        )
        response = self.client.get("/api/owner/workspace/health")
        self.assertEqual(response.status_code, 403)
        self.audit_mock.assert_not_called()


if __name__ == "__main__":
    unittest.main()
