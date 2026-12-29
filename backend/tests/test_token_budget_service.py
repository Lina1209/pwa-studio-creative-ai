import unittest
from unittest.mock import patch

from fastapi import HTTPException
from app.core.config import Settings
from app.services import token_budget_service as budget


class TokenBudgetTests(unittest.TestCase):
    def setUp(self):
        self.settings = Settings(
            ai_provider="deepseek", ai_model="deepseek-flash",
            supabase_url="https://example.supabase.co",
            supabase_service_role_key="sb_secret_test",
        )
        self.messages = [{"role": "user", "content": "hello"}]
        self.credit_reserve_patch = patch("app.services.token_budget_service.reserve_credits").start()
        self.credit_release_patch = patch("app.services.token_budget_service.finish_credit_reservation").start()
        self.credit_settle_patch = patch("app.services.token_budget_service.settle_credit_reservation_actual").start()
        self.addCleanup(self.credit_reserve_patch.stop)
        self.addCleanup(self.credit_release_patch.stop)
        self.addCleanup(self.credit_settle_patch.stop)

    @patch("app.services.token_budget_service.reserve_provider_spend")
    @patch("app.services.token_budget_service.token_counter", return_value=1000)
    def test_reserves_peak_cache_miss_and_max_output(self, counter, reserve):
        quote = budget.reserve_text_request(self.settings, "owner-id", self.messages)
        self.assertEqual(quote["reserved_usd"].as_tuple().exponent, -6)
        reserve.assert_called_once()
        args = reserve.call_args.args
        self.assertEqual(args[1], "deepseek")
        self.assertEqual(args[3], "owner-id")
        # 1,000 input tokens at $0.30/M + 2,048 output at $1.20/M, plus 25%.
        self.assertEqual(args[4], 0.003447)
        self.credit_reserve_patch.assert_called_once()
        self.assertEqual(self.credit_reserve_patch.call_args.kwargs["amount_credits"], 1)
        self.assertEqual(self.credit_reserve_patch.call_args.kwargs["operation_type"], "text_generation")

    @patch("app.services.token_budget_service.reserve_provider_spend")
    @patch("app.services.token_budget_service.token_counter", return_value=1000)
    def test_configured_owner_skips_internal_credit_hold_but_keeps_provider_reserve(self, counter, reserve):
        owner_id = "00000000-0000-0000-0000-000000000001"
        self.settings.owner_user_id = owner_id
        quote = budget.reserve_text_request(self.settings, owner_id, self.messages)
        self.assertTrue(quote["owner_credit_exempt"])
        self.assertEqual(quote["reserved_credits"], 0)
        self.credit_reserve_patch.assert_not_called()
        reserve.assert_called_once()
        self.assertEqual(reserve.call_args.args[3], owner_id)
        self.assertGreater(reserve.call_args.args[4], 0)

    @patch("app.services.token_budget_service.reserve_provider_spend")
    @patch("app.services.token_budget_service.token_counter", return_value=1000)
    def test_non_owner_still_uses_internal_credit_reservation(self, counter, reserve):
        self.settings.owner_user_id = "00000000-0000-0000-0000-000000000001"
        quote = budget.reserve_text_request(
            self.settings, "00000000-0000-0000-0000-000000000002", self.messages)
        self.assertFalse(quote["owner_credit_exempt"])
        self.assertGreater(quote["reserved_credits"], 0)
        self.credit_reserve_patch.assert_called_once()
        reserve.assert_called_once()

    @patch("app.services.token_budget_service.reserve_provider_spend", side_effect=HTTPException(status_code=503))
    @patch("app.services.token_budget_service.token_counter", return_value=100)
    def test_owner_provider_reserve_failure_still_stops_request_without_credit_hold(self, counter, provider_reserve):
        owner_id = "00000000-0000-0000-0000-000000000001"
        self.settings.owner_user_id = owner_id
        with self.assertRaises(HTTPException):
            budget.reserve_text_request(self.settings, owner_id, self.messages)
        provider_reserve.assert_called_once()
        self.credit_reserve_patch.assert_not_called()
        self.credit_release_patch.assert_not_called()

    @patch("app.services.token_budget_service.reserve_provider_spend")
    @patch("app.services.token_budget_service.token_counter", return_value=12)
    def test_unknown_model_fails_closed(self, counter, reserve):
        self.settings.ai_model = "deepseek-unknown"
        with self.assertRaises(HTTPException) as caught:
            budget.reserve_text_request(self.settings, "owner-id", self.messages)
        self.assertEqual(caught.exception.status_code, 503)
        reserve.assert_not_called()
        self.credit_reserve_patch.assert_not_called()

    @patch("app.services.token_budget_service.reserve_provider_spend")
    def test_unpriced_provider_fails_closed(self, reserve):
        self.settings.ai_provider = "anthropic"
        with self.assertRaises(HTTPException):
            budget.reserve_text_request(self.settings, "owner-id", self.messages)
        reserve.assert_not_called()
        self.credit_reserve_patch.assert_not_called()

    @patch("app.services.token_budget_service.finish_provider_spend")
    def test_settles_from_actual_tokens(self, finish):
        reservation = {
            "quote_id": "quote", "input_rate": budget.Decimal("0.30"),
            "output_rate": budget.Decimal("1.20"), "reserved_credits": 1,
        }
        class Result:
            input_tokens = 1000
            output_tokens = 100
        budget.settle_text_request(self.settings, reservation, result=Result())
        finish.assert_called_once()
        self.assertEqual(finish.call_args.kwargs["actual_cost_usd"], 0.00042)
        self.credit_settle_patch.assert_called_once()
        self.assertEqual(self.credit_settle_patch.call_args.kwargs["actual_credits"], 1)

    @patch("app.services.token_budget_service.finish_provider_spend")
    def test_settlement_never_uses_cost_below_conservative_token_rate(self, finish):
        reservation = {
            "quote_id": "quote", "input_rate": budget.Decimal("0.30"),
            "output_rate": budget.Decimal("1.20"), "reserved_credits": 1,
        }
        class Result:
            input_tokens = 1000
            output_tokens = 100
            cost_usd = budget.Decimal("0.0001")
        budget.settle_text_request(self.settings, reservation, result=Result())
        self.assertEqual(finish.call_args.kwargs["actual_cost_usd"], 0.00042)
        self.credit_settle_patch.assert_called_once()

    @patch("app.services.token_budget_service.finish_provider_spend")
    def test_settlement_respects_higher_reported_cost(self, finish):
        reservation = {
            "quote_id": "quote", "input_rate": budget.Decimal("0.30"),
            "output_rate": budget.Decimal("1.20"), "reserved_credits": 1,
        }
        class Result:
            input_tokens = 1000
            output_tokens = 100
            cost_usd = budget.Decimal("0.0009")
        budget.settle_text_request(self.settings, reservation, result=Result())
        self.assertEqual(finish.call_args.kwargs["actual_cost_usd"], 0.0009)
        self.assertEqual(self.credit_settle_patch.call_args.kwargs["actual_credits"], 1)

    @patch("app.services.token_budget_service.finish_provider_spend")
    def test_owner_settlement_tracks_provider_cost_without_customer_credit_charge(self, finish):
        reservation = {
            "quote_id": "quote", "provider": "deepseek",
            "input_rate": budget.Decimal("0.30"),
            "output_rate": budget.Decimal("1.20"),
            "reserved_credits": 0, "owner_credit_exempt": True,
        }
        class Result:
            input_tokens = 1000
            output_tokens = 100
        budget.settle_text_request(self.settings, reservation, result=Result())
        finish.assert_called_once()
        self.assertEqual(finish.call_args.kwargs["actual_cost_usd"], 0.00042)
        self.credit_settle_patch.assert_not_called()

    @patch("app.services.token_budget_service.finish_provider_spend")
    def test_unknown_outcome_keeps_reservation_uncertain(self, finish):
        budget.settle_text_request(self.settings, {"quote_id": "quote"}, failed=True)
        self.assertEqual(finish.call_args.args[2], "uncertain")
        self.credit_settle_patch.assert_not_called()

    @patch("app.services.token_budget_service.reserve_provider_spend", side_effect=HTTPException(status_code=503))
    @patch("app.services.token_budget_service.token_counter", return_value=100)
    def test_provider_budget_failure_releases_customer_credit_hold(self, counter, provider_reserve):
        with self.assertRaises(HTTPException):
            budget.reserve_text_request(self.settings, "owner-id", self.messages)
        self.credit_reserve_patch.assert_called_once()
        self.credit_release_patch.assert_called_once()
        self.assertEqual(self.credit_release_patch.call_args.kwargs["status"], "released")

    @patch("app.services.token_budget_service.finish_provider_spend")
    def test_actual_cost_above_reserved_credit_ceiling_keeps_customer_hold(self, finish):
        reservation = {
            "quote_id": "quote", "input_rate": budget.Decimal("0.30"),
            "output_rate": budget.Decimal("1.20"), "reserved_credits": 1,
        }
        class Result:
            input_tokens = 1000
            output_tokens = 100
            cost_usd = budget.Decimal("0.02")
        budget.settle_text_request(self.settings, reservation, result=Result())
        finish.assert_called_once()
        self.credit_settle_patch.assert_not_called()


    @patch("app.services.token_budget_service.reserve_provider_spend")
    @patch("app.services.token_budget_service.token_counter", return_value=1000)
    def test_gemini_requires_exact_model_and_complete_verified_price_schedule(self, counter, reserve):
        self.settings.ai_provider = "gemini"
        self.settings.ai_model = "gemini-2.5-flash"
        self.settings.gemini_text_priced_model = "gemini-2.5-flash"
        self.settings.gemini_text_input_rate_usd_per_million = "0.30"
        self.settings.gemini_text_output_rate_usd_per_million = "2.50"
        self.settings.gemini_text_price_version = "owner-verified-2026-12"
        quote = budget.reserve_text_request(self.settings, "owner-id", self.messages)
        self.assertEqual(reserve.call_args.args[1], "gemini")
        self.assertEqual(quote["price_version"], "owner-verified-2026-12")
        self.assertEqual(self.credit_reserve_patch.call_args.kwargs["operation_snapshot"]["provider"], "gemini")

    @patch("app.services.token_budget_service.reserve_provider_spend")
    @patch("app.services.token_budget_service.token_counter", return_value=1000)
    def test_claude_alias_reserves_under_anthropic_budget(self, counter, reserve):
        self.settings.ai_provider = "claude"
        self.settings.ai_model = "claude-sonnet-4"
        self.settings.anthropic_text_priced_model = "claude-sonnet-4"
        self.settings.anthropic_text_input_rate_usd_per_million = "3"
        self.settings.anthropic_text_output_rate_usd_per_million = "15"
        self.settings.anthropic_text_price_version = "owner-verified-2026-12"
        quote = budget.reserve_text_request(self.settings, "owner-id", self.messages)
        self.assertEqual(reserve.call_args.args[1], "anthropic")
        self.assertEqual(quote["provider"], "anthropic")

    @patch("app.services.token_budget_service.reserve_provider_spend")
    def test_gemini_missing_or_mismatched_price_fails_closed(self, reserve):
        self.settings.ai_provider = "gemini"
        self.settings.ai_model = "gemini-2.5-flash"
        self.settings.gemini_text_priced_model = "gemini-2.5-pro"
        self.settings.gemini_text_input_rate_usd_per_million = "0.30"
        self.settings.gemini_text_output_rate_usd_per_million = "2.50"
        self.settings.gemini_text_price_version = "owner-verified"
        with self.assertRaises(HTTPException) as caught:
            budget.reserve_text_request(self.settings, "owner-id", self.messages)
        self.assertEqual(caught.exception.status_code, 503)
        reserve.assert_not_called()
        self.credit_reserve_patch.assert_not_called()

    @patch("app.services.token_budget_service.reserve_provider_spend")
    def test_invalid_or_zero_configured_rate_fails_closed(self, reserve):
        self.settings.ai_provider = "anthropic"
        self.settings.ai_model = "claude-sonnet-4"
        self.settings.anthropic_text_priced_model = "claude-sonnet-4"
        self.settings.anthropic_text_input_rate_usd_per_million = "0"
        self.settings.anthropic_text_output_rate_usd_per_million = "15"
        self.settings.anthropic_text_price_version = "owner-verified"
        with self.assertRaises(HTTPException):
            budget.reserve_text_request(self.settings, "owner-id", self.messages)
        reserve.assert_not_called()
        self.credit_reserve_patch.assert_not_called()


if __name__ == "__main__":
    unittest.main()
