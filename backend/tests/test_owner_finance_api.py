import time
import unittest
from types import SimpleNamespace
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

    def test_moderation_reads_require_admin_role_and_audit_before_data(self):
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


    def test_finance_chat_is_disabled_by_default_and_audited(self):
        main.app.dependency_overrides[get_current_user] = lambda: self.owner()
        with patch.object(api, "get_settings", return_value=self.settings), \
             patch.object(api, "audit_owner_access") as audit, \
             patch.object(api, "collect_owner_finance_snapshot") as snapshot, \
             patch.object(api, "ask_ai") as ask:
            response = self.client.post(
                "/api/owner/finance/accountant/chat",
                json={"message": "Why did spending increase?"},
            )
        self.assertEqual(response.status_code, 503)
        audit.assert_called_once_with(self.settings, OWNER, "owner.finance.accountant.chat", "accountant_chat")
        snapshot.assert_not_called()
        ask.assert_not_called()

    def test_finance_chat_refuses_incomplete_snapshot_without_guessing(self):
        settings = Settings(app_env="test", owner_user_id=OWNER, owner_accountant_enabled=True)
        main.app.dependency_overrides[get_current_user] = lambda: self.owner()
        with patch.object(api, "get_settings", return_value=settings), \
             patch.object(auth, "get_settings", return_value=settings), \
             patch.object(api, "audit_owner_access"), \
             patch.object(api, "collect_owner_finance_snapshot",
                          return_value={"status": "not_ready", "missing_sources": ["credit_ledger"]}), \
             patch.object(api, "ask_ai") as ask:
            response = self.client.post(
                "/api/owner/finance/accountant/chat",
                json={"message": "How much revenue did we make?"},
            )
        self.assertEqual(response.status_code, 503)
        ask.assert_not_called()

    def test_finance_chat_uses_fresh_snapshot_and_only_opted_in_memory(self):
        settings = Settings(
            app_env="test", owner_user_id=OWNER, owner_accountant_enabled=True,
            assistant_memory_enabled=True, ai_provider="deepseek",
        )
        main.app.dependency_overrides[get_current_user] = lambda: self.owner()
        snapshot_data = {
            "status": "available", "read_only": True,
            "totals": {"actual_spend_today_usd": "2.000000"},
            "revenue": {"status": "not_connected"},
        }
        result = SimpleNamespace(text="Расходы сегодня составили 2 USD.", actual_model="deepseek-flash")
        with patch.object(api, "get_settings", return_value=settings), \
             patch.object(auth, "get_settings", return_value=settings), \
             patch.object(api, "audit_owner_access") as audit, \
             patch.object(api, "collect_owner_finance_snapshot", return_value=snapshot_data), \
             patch.object(api, "require_paid_operation") as paid, \
             patch.object(api, "ask_ai", return_value=result) as ask, \
             patch.object(api, "record_ai_usage") as usage, \
             patch("app.services.memory_service.list_enabled_memory_notes",
                   return_value=[{"category": "preference", "content": "Use concise reports"}]):
            response = self.client.post(
                "/api/owner/finance/accountant/chat",
                json={"message": "Summarize today's spend."},
            )
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["reply"], result.text)
        self.assertEqual(response.headers["cache-control"], "no-store")
        audit.assert_called_once_with(settings, OWNER, "owner.finance.accountant.chat", "accountant_chat")
        paid.assert_called_once()
        usage.assert_called_once()
        messages = ask.call_args.args[1]
        self.assertIn("finance_snapshot", messages[1]["content"])
        self.assertIn("Use concise reports", messages[1]["content"])


if __name__ == "__main__":
    unittest.main()
