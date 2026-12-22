import unittest
from unittest.mock import patch
from fastapi import HTTPException
from app.core.config import Settings
from app.services import provider_budget_service as budgets

class ProviderBudgetServiceTests(unittest.TestCase):
    def setUp(self):
        self.settings=Settings(supabase_url="https://example.supabase.co",
            supabase_service_role_key="sb_secret_test")

    @patch("app.services.provider_budget_service._rpc")
    def test_reserve_uses_atomic_rpc(self,rpc):
        rpc.return_value=[{"status":"reserved","amount_usd":"0.067"}]
        row=budgets.reserve_provider_spend(self.settings,"gemini","quote-id","owner-id",0.067)
        self.assertEqual(row["status"],"reserved")
        self.assertEqual(rpc.call_args.args[1],"reserve_studio_provider_spend")

    @patch("app.services.provider_budget_service._rpc")
    def test_budget_update_passes_actor_and_limits(self,rpc):
        rpc.return_value=[{"provider":"gemini","daily_limit_usd":"4","monthly_limit_usd":"40"}]
        row=budgets.update_provider_budget(self.settings,"gemini","owner-id","4","40",True)
        self.assertEqual(row["provider"],"gemini")
        self.assertEqual(rpc.call_args.args[1],"update_studio_provider_budget")
        self.assertEqual(rpc.call_args.args[2]["p_actor_user_id"],"owner-id")

    @patch("app.services.provider_budget_service._rpc")
    def test_google_speech_budget_update_is_supported(self, rpc):
        rpc.return_value=[{"provider":"google_speech","daily_limit_usd":"1","monthly_limit_usd":"10"}]
        row=budgets.update_provider_budget(self.settings,"google_speech","owner-id","1","10",True)
        self.assertEqual(row["provider"],"google_speech")
        self.assertEqual(rpc.call_args.args[1],"update_studio_provider_budget")

    @patch("app.services.provider_budget_service.httpx.get")
    def test_google_speech_spend_journal_filter_is_supported(self, get):
        get.return_value.json.return_value=[{"status":"uncertain","provider":"google_speech"}]
        get.return_value.raise_for_status.return_value=None
        rows=budgets.list_provider_spend_reservations(self.settings,provider="google_speech")
        self.assertEqual(rows[0]["provider"],"google_speech")
        self.assertEqual(get.call_args.kwargs["params"]["provider"],"eq.google_speech")

    @patch("app.services.provider_budget_service.httpx.get")
    def test_spend_journal_filters_and_paginates(self, get):
        get.return_value.json.return_value=[{"status":"uncertain","provider":"gemini"}]
        get.return_value.raise_for_status.return_value=None
        rows=budgets.list_provider_spend_reservations(
            self.settings, provider="gemini", status="uncertain", limit=20, offset=40)
        self.assertEqual(rows[0]["status"],"uncertain")
        params=get.call_args.kwargs["params"]
        self.assertEqual(params["provider"],"eq.gemini")
        self.assertEqual(params["status"],"eq.uncertain")
        self.assertEqual(params["limit"],"20")
        self.assertEqual(params["offset"],"40")

    def test_spend_journal_rejects_invalid_filter_and_pagination(self):
        with self.assertRaises(HTTPException):
            budgets.list_provider_spend_reservations(self.settings, provider="unknown")
        with self.assertRaises(HTTPException):
            budgets.list_provider_spend_reservations(self.settings, limit=500)

    def test_rejects_monthly_limit_below_daily(self):
        with self.assertRaises(HTTPException):
            budgets.update_provider_budget(self.settings,"gemini","owner-id","10","5",True)

    def test_rejects_unknown_provider(self):
        with self.assertRaises(HTTPException):
            budgets.update_provider_budget(self.settings,"unknown","owner-id","1","2",True)

if __name__=="__main__":
    unittest.main()
