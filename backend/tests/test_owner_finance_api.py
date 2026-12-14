import unittest
from types import SimpleNamespace
from unittest.mock import patch
import time

from fastapi.testclient import TestClient

from app import main
from app.core.config import Settings
from app.services.auth import StudioUser, get_current_user


OWNER = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
OTHER = "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"


class OwnerFinanceApiTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(main.app)
        self.addCleanup(self.client.close)
        self.addCleanup(main.app.dependency_overrides.clear)
        self.settings_patch = patch("app.services.auth.get_settings", return_value=Settings(
            app_env="test", supabase_url="https://isolated.test.invalid", owner_user_id=OWNER
        ))
        self.settings_patch.start()
        self.addCleanup(self.settings_patch.stop)

    def test_fresh_owner_mfa_gets_audited_read_only_snapshot(self):
        main.app.dependency_overrides[get_current_user] = lambda: StudioUser(
            user_id=OWNER, email="owner@example.invalid", role="admin",
            assurance_level="aal2", mfa_verified_at=int(time.time()),
        )
        with patch.object(main, "audit_owner_access") as audit, patch.object(
            main, "collect_owner_finance_snapshot",
            return_value={"status": "not_ready", "read_only": True, "missing_sources": ["credit_ledger"]},
        ) as snapshot:
            response = self.client.get("/api/admin/finance/summary")
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["status"], "not_ready")
        audit.assert_called_once_with(main.settings, OWNER, "owner.finance.read", "finance_summary")
        snapshot.assert_called_once()

    def test_stale_mfa_is_rejected_before_audit_or_finance_read(self):
        main.app.dependency_overrides[get_current_user] = lambda: StudioUser(
            user_id=OWNER, email="owner@example.invalid", role="admin",
            assurance_level="aal2", mfa_verified_at=int(time.time()) - 601,
        )
        with patch.object(main, "audit_owner_access") as audit, patch.object(
            main, "collect_owner_finance_snapshot"
        ) as snapshot:
            response = self.client.get("/api/admin/finance/summary")
        self.assertEqual(response.status_code, 403)
        audit.assert_not_called()
        snapshot.assert_not_called()


    def test_financial_mutations_stay_blocked_for_owner_by_default(self):
        main.app.dependency_overrides[get_current_user] = lambda: StudioUser(
            user_id=OWNER, email="owner@example.invalid", role="admin",
            assurance_level="aal2", mfa_verified_at=int(time.time()),
        )
        with patch.object(main, "refund_credit_reservation") as refund:
            response = self.client.post(
                "/api/admin/credits/refunds",
                json={
                    "quote_id": "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
                    "reason": "Owner finance execution gate test",
                    "idempotency_key": "finance-gate-test-001",
                },
            )
        self.assertEqual(response.status_code, 403)
        refund.assert_not_called()

    def test_admin_email_fallback_without_owner_uuid_is_not_enough(self):
        main.app.dependency_overrides[get_current_user] = lambda: StudioUser(
            user_id=OTHER, email="owner@example.invalid", role="admin",
            assurance_level="aal2", mfa_verified_at=int(time.time()),
        )
        with patch.object(main, "audit_owner_access") as audit, patch.object(
            main, "collect_owner_finance_snapshot"
        ) as snapshot:
            response = self.client.get("/api/admin/finance/summary")
        self.assertEqual(response.status_code, 403)
        audit.assert_not_called()
        snapshot.assert_not_called()


if __name__ == "__main__":
    unittest.main()
