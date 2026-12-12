import unittest
from types import SimpleNamespace
from unittest.mock import patch

from fastapi import HTTPException
from fastapi.testclient import TestClient

from app import main
from app.services.auth import StudioUser, require_admin, require_owner_finance, require_owner_finance_execution


OWNER = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"


class OwnerFinanceStatusApiTests(unittest.TestCase):
    def setUp(self):
        self.owner = StudioUser(
            user_id=OWNER,
            email="owner@example.com",
            role="admin",
            assurance_level="aal2",
            mfa_verified_at=2_000_000_000,
        )
        main.app.dependency_overrides[require_owner_finance] = lambda: self.owner
        self.audit = patch.object(main, "audit_owner_access")
        self.audit_mock = self.audit.start()
        self.addCleanup(self.audit.stop)
        self.client = TestClient(main.app)
        self.addCleanup(self.client.close)
        self.addCleanup(main.app.dependency_overrides.clear)

    def test_finance_status_requires_gate_audits_and_never_exposes_financial_data(self):
        response = self.client.get("/api/owner/finance/status")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["cache-control"], "private, no-store")
        self.assertEqual(response.headers["pragma"], "no-cache")
        body = response.json()
        self.assertEqual(body["status"], "locked")
        self.assertFalse(body["data_available"])
        self.assertEqual(body["reason"], "approved_finance_schema_rollout_required")
        self.assertEqual(body["accountant"]["status"], "not_enabled")
        self.assertNotIn("balance", body)
        self.assertNotIn("revenue", body)
        self.audit_mock.assert_called_once_with(
            main.settings, OWNER, "owner.finance.read", "finance_summary"
        )

    def test_audit_failure_blocks_finance_status(self):
        self.audit_mock.side_effect = HTTPException(
            status_code=503, detail="Owner access audit is unavailable."
        )
        response = self.client.get("/api/owner/finance/status")
        self.assertEqual(response.status_code, 503)

    def test_legacy_finance_read_audits_before_loading_financial_data(self):
        with patch.object(main, "get_controls", return_value={}) as read_controls:
            with patch.object(main, "audit_owner_access") as audit:
                def verify_audit_precedes_read(*args):
                    self.assertEqual(read_controls.call_count, 0)
                audit.side_effect = verify_audit_precedes_read
                response = self.client.get("/api/admin/financial-controls")
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.headers["cache-control"], "private, no-store")
                self.assertEqual(response.headers["pragma"], "no-cache")
                audit.assert_called_once_with(
                    main.settings, OWNER, "owner.finance.read", "finance_controls"
                )
                read_controls.assert_called_once_with(main.settings)

    @patch("app.services.auth.get_settings", return_value=SimpleNamespace(owner_finance_execution_enabled=False))
    def test_financial_mutation_endpoint_is_closed_by_default(self, get_settings):
        response = self.client.post("/api/admin/credits/expire", json={})
        self.assertEqual(response.status_code, 403)
        self.assertIn("disabled", response.json()["detail"].lower())
        self.audit_mock.assert_not_called()

    def test_missing_mfa_gate_blocks_finance_status(self):
        main.app.dependency_overrides[require_owner_finance] = lambda: (
            (_ for _ in ()).throw(HTTPException(status_code=403, detail="Fresh MFA required"))
        )
        response = self.client.get("/api/owner/finance/status")
        self.assertEqual(response.status_code, 403)
        self.audit_mock.assert_not_called()


    def test_all_financial_admin_routes_use_the_correct_owner_finance_gate(self):
        read_routes = {
            ("/api/admin/financial-controls", "GET"),
            ("/api/admin/provider-budgets", "GET"),
            ("/api/admin/provider-spend", "GET"),
            ("/api/admin/financial-reconciliation", "GET"),
        }
        write_routes = {
            ("/api/admin/credits/expire", "POST"),
            ("/api/admin/credits/refunds", "POST"),
            ("/api/admin/financial-controls", "PATCH"),
            ("/api/admin/provider-budgets/{provider}", "PATCH"),
        }
        protected_routes = read_routes | write_routes
        routes = {
            (route.path, method): route
            for route in main.app.routes
            for method in (getattr(route, "methods", set()) or set())
            if (route.path, method) in protected_routes
        }
        self.assertEqual(set(routes), protected_routes)
        for key, route in routes.items():
            dependency_calls = {dependency.call for dependency in route.dependant.dependencies}
            expected_dependency = (
                require_owner_finance_execution if key in write_routes
                else require_owner_finance
            )
            with self.subTest(route=key):
                self.assertIn(expected_dependency, dependency_calls)
                self.assertNotIn(require_admin, dependency_calls)


if __name__ == "__main__":
    unittest.main()
