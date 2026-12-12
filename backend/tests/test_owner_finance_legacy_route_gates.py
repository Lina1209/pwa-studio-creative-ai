import unittest
from unittest.mock import patch

from fastapi import HTTPException
from fastapi.testclient import TestClient

from app import main
from app.services.auth import (
    StudioUser,
    require_admin,
    require_owner_finance,
    require_owner_workspace,
)


OWNER = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
GENERIC_ADMIN = "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"


class LegacyFinanceRouteGateTests(unittest.TestCase):
    def setUp(self):
        self.owner = StudioUser(
            OWNER, "owner@example.com", "admin", "aal2", 2_000_000_000
        )
        main.app.dependency_overrides[require_owner_finance] = lambda: self.owner
        self.audit = patch.object(main, "audit_owner_access")
        self.audit_mock = self.audit.start()
        self.addCleanup(self.audit.stop)
        self.client = TestClient(main.app)
        self.addCleanup(self.client.close)
        self.addCleanup(main.app.dependency_overrides.clear)

    def test_legacy_finance_reads_require_mfa_and_are_audited_no_store(self):
        cases = [
            ("/api/admin/financial-controls", "finance_summary", "get_controls", {"safe": True}),
            ("/api/admin/provider-budgets", "finance_report", "list_provider_budgets", []),
            ("/api/admin/provider-spend", "finance_report", "list_provider_spend_reservations", []),
            ("/api/admin/financial-reconciliation", "finance_report", "list_financial_reconciliation_candidates", []),
        ]
        for url, resource, service_name, payload in cases:
            with self.subTest(url=url), patch.object(main, service_name, return_value=payload):
                response = self.client.get(url)
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.headers["cache-control"], "private, no-store")
                self.assertEqual(response.headers["pragma"], "no-cache")
                self.audit_mock.assert_any_call(
                    main.settings, OWNER, "owner.finance.read", resource
                )

    def test_generic_admin_role_cannot_read_legacy_finance_routes(self):
        generic_admin = StudioUser(GENERIC_ADMIN, "admin@example.com", "admin", "aal2", 2_000_000_000)
        main.app.dependency_overrides[require_admin] = lambda: generic_admin
        main.app.dependency_overrides[require_owner_workspace] = lambda: (
            (_ for _ in ()).throw(HTTPException(status_code=403, detail="Owner only"))
        )
        with patch.object(main, "get_controls") as get_controls:
            response = self.client.get("/api/admin/financial-controls")
        self.assertEqual(response.status_code, 403)
        get_controls.assert_not_called()
        self.audit_mock.assert_not_called()

    def test_finance_write_routes_remain_disabled_even_after_fresh_mfa(self):
        requests = [
            ("post", "/api/admin/credits/expire", {"batch_size": 10}),
            ("post", "/api/admin/credits/refunds", {
                "quote_id": "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
                "reason": "test",
                "idempotency_key": "test-idem",
            }),
            ("patch", "/api/admin/financial-controls", {"enabled": False}),
            ("patch", "/api/admin/provider-budgets/deepseek", {
                "daily_limit_usd": 1,
                "monthly_limit_usd": 10,
                "enabled": False,
            }),
        ]
        service_names = [
            "expire_credit_lots",
            "refund_credit_reservation",
            "update_controls",
            "update_provider_budget",
        ]
        patches = [patch.object(main, name) for name in service_names]
        mocks = [p.start() for p in patches]
        for p in patches:
            self.addCleanup(p.stop)
        for method, url, body in requests:
            with self.subTest(url=url):
                response = getattr(self.client, method)(url, json=body)
                self.assertEqual(response.status_code, 403)
        for mock in mocks:
            mock.assert_not_called()


if __name__ == "__main__":
    unittest.main()
