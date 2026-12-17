import time
import unittest
from unittest.mock import patch

from fastapi import HTTPException
from fastapi.testclient import TestClient

from app import main, assistant_memory_api as api
from app.core.config import Settings
from app.services.auth import StudioUser, get_current_user
from app.services import auth

OWNER = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
OTHER = "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"


class OwnerFinanceApiTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(main.app)
        self.addCleanup(self.client.close)
        self.addCleanup(main.app.dependency_overrides.clear)
        self.settings = Settings(
            app_env="test", supabase_url="https://isolated.test.invalid",
            owner_user_id=OWNER, owner_finance_execution_enabled=False,
        )
        self.auth_settings_patch = patch.object(auth, "get_settings", return_value=self.settings)
        self.auth_settings_patch.start()
        self.addCleanup(self.auth_settings_patch.stop)

    def owner(self, *, assurance="aal2", age=0, user_id=OWNER, role="admin"):
        return StudioUser(
            user_id=user_id, email="owner@example.invalid", role=role,
            assurance_level=assurance, mfa_verified_at=int(time.time()) - age,
        )

    def test_fresh_owner_mfa_gets_audited_read_only_snapshot(self):
        main.app.dependency_overrides[get_current_user] = lambda: self.owner()
        with patch.object(api, "get_settings", return_value=self.settings), \
             patch.object(api, "audit_owner_access") as audit, \
             patch.object(api, "collect_owner_finance_snapshot",
                          return_value={"status": "not_ready", "read_only": True,
                                        "missing_sources": ["credit_ledger"]}) as snapshot:
            response = self.client.get("/api/admin/finance/summary")
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["status"], "not_ready")
        audit.assert_called_once_with(self.settings, OWNER, "owner.finance.read", "finance_summary")
        snapshot.assert_called_once_with(self.settings)

    def test_stale_or_low_assurance_mfa_blocks_finance_before_audit(self):
        for assurance, age in (("aal1", 0), ("aal2", 601)):
            main.app.dependency_overrides[get_current_user] = lambda assurance=assurance, age=age: self.owner(
                assurance=assurance, age=age
            )
            with patch.object(api, "get_settings", return_value=self.settings), \
                 patch.object(api, "audit_owner_access") as audit, \
                 patch.object(api, "collect_owner_finance_snapshot") as snapshot:
                response = self.client.get("/api/admin/finance/summary")
            self.assertEqual(response.status_code, 403)
            audit.assert_not_called()
            snapshot.assert_not_called()

    def test_admin_email_fallback_without_matching_owner_uuid_is_not_enough(self):
        main.app.dependency_overrides[get_current_user] = lambda: self.owner(user_id=OTHER)
        with patch.object(api, "get_settings", return_value=self.settings), \
             patch.object(api, "audit_owner_access") as audit, \
             patch.object(api, "collect_owner_finance_snapshot") as snapshot:
            response = self.client.get("/api/admin/finance/summary")
        self.assertEqual(response.status_code, 403)
        audit.assert_not_called()
        snapshot.assert_not_called()

    def test_moderation_reads_require_owner_mfa_and_audit_before_data(self):
        main.app.dependency_overrides[get_current_user] = lambda: self.owner()
        with patch.object(main, "audit_owner_access") as audit, \
             patch.object(main, "list_user_reports", return_value=[]) as reports, \
             patch.object(main, "list_suspensions", return_value=[]) as suspensions:
            reports_response = self.client.get("/api/admin/reports")
            suspensions_response = self.client.get("/api/admin/suspensions")
        self.assertEqual(reports_response.status_code, 200, reports_response.text)
        self.assertEqual(suspensions_response.status_code, 200, suspensions_response.text)
        self.assertEqual(audit.call_count, 2)
        reports.assert_called_once()
        suspensions.assert_called_once()

    def test_financial_mutations_remain_disabled_by_default(self):
        main.app.dependency_overrides[get_current_user] = lambda: self.owner()
        with patch.object(main, "refund_credit_reservation") as refund:
            response = self.client.post(
                "/api/admin/credits/refunds",
                json={
                    "quote_id": OWNER,
                    "reason": "Owner finance execution gate test",
                    "idempotency_key": "finance-gate-test-001",
                },
            )
        self.assertEqual(response.status_code, 403)
        refund.assert_not_called()

    def test_audit_failure_blocks_moderation_data_read(self):
        main.app.dependency_overrides[get_current_user] = lambda: self.owner()
        with patch.object(main, "audit_owner_access", side_effect=HTTPException(
            status_code=503, detail="audit unavailable"
        )), patch.object(main, "list_user_reports") as reports:
            response = self.client.get("/api/admin/reports")
        self.assertEqual(response.status_code, 503)
        reports.assert_not_called()


if __name__ == "__main__":
    unittest.main()
