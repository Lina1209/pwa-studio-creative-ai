import unittest
from unittest.mock import patch
from fastapi import HTTPException
from app.core.config import Settings
from app.services import token_budget_service as budget

class TokenBudgetTests(unittest.TestCase):
    def setUp(self):
        self.settings=Settings(ai_provider="deepseek",ai_model="deepseek-flash",
            supabase_url="https://example.supabase.co",supabase_service_role_key="sb_secret_test")
        self.messages=[{"role":"user","content":"hello"}]

    @patch("app.services.token_budget_service.reserve_provider_spend")
    @patch("app.services.token_budget_service.token_counter",return_value=1000)
    def test_reserves_peak_cache_miss_and_max_output(self,counter,reserve):
        quote=budget.reserve_text_request(self.settings,"owner-id",self.messages)
        self.assertEqual(quote["reserved_usd"].as_tuple().exponent,-6)
        reserve.assert_called_once()
        args=reserve.call_args.args
        self.assertEqual(args[1],"deepseek")
        self.assertEqual(args[3],"owner-id")
        # 1,000 input tokens at $0.30/M + 2,048 output at $1.20/M, rounded up.
        self.assertEqual(args[4],0.003447)

    @patch("app.services.token_budget_service.reserve_provider_spend")
    @patch("app.services.token_budget_service.token_counter",return_value=12)
    def test_unknown_model_fails_closed(self,counter,reserve):
        self.settings.ai_model="deepseek-unknown"
        with self.assertRaises(HTTPException) as caught:
            budget.reserve_text_request(self.settings,"owner-id",self.messages)
        self.assertEqual(caught.exception.status_code,503)
        reserve.assert_not_called()

    @patch("app.services.token_budget_service.reserve_provider_spend")
    def test_unpriced_provider_fails_closed(self,reserve):
        self.settings.ai_provider="anthropic"
        with self.assertRaises(HTTPException):
            budget.reserve_text_request(self.settings,"owner-id",self.messages)
        reserve.assert_not_called()

    @patch("app.services.token_budget_service.finish_provider_spend")
    def test_settles_from_actual_tokens(self,finish):
        reservation={"quote_id":"quote","input_rate":budget.Decimal("0.30"),"output_rate":budget.Decimal("1.20")}
        class Result:
            input_tokens=1000
            output_tokens=100
        budget.settle_text_request(self.settings,reservation,result=Result())
        finish.assert_called_once()
        self.assertEqual(finish.call_args.kwargs["actual_cost_usd"],0.00042)

    @patch("app.services.token_budget_service.finish_provider_spend")
    def test_settlement_never_uses_cost_below_conservative_token_rate(self,finish):
        reservation={"quote_id":"quote","input_rate":budget.Decimal("0.30"),"output_rate":budget.Decimal("1.20")}
        class Result:
            input_tokens=1000
            output_tokens=100
            cost_usd=budget.Decimal("0.0001")
        budget.settle_text_request(self.settings,reservation,result=Result())
        self.assertEqual(finish.call_args.kwargs["actual_cost_usd"],0.00042)

    @patch("app.services.token_budget_service.finish_provider_spend")
    def test_settlement_respects_higher_reported_cost(self,finish):
        reservation={"quote_id":"quote","input_rate":budget.Decimal("0.30"),"output_rate":budget.Decimal("1.20")}
        class Result:
            input_tokens=1000
            output_tokens=100
            cost_usd=budget.Decimal("0.0009")
        budget.settle_text_request(self.settings,reservation,result=Result())
        self.assertEqual(finish.call_args.kwargs["actual_cost_usd"],0.0009)

    @patch("app.services.token_budget_service.finish_provider_spend")
    def test_unknown_outcome_keeps_reservation_uncertain(self,finish):
        budget.settle_text_request(self.settings,{"quote_id":"quote"},failed=True)
        self.assertEqual(finish.call_args.args[2],"uncertain")

if __name__=="__main__":
    unittest.main()
