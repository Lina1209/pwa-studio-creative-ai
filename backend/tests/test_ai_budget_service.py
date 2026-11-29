import unittest
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

from fastapi import HTTPException

from app.core.config import Settings
from app.services import ai_budget_service as budget
from app.services.ai_service import AIConfigurationError


class AIBudgetAdmissionTests(unittest.TestCase):
    def setUp(self):
        self.settings = Settings(
            app_env="test",
            supabase_url="https://example.supabase.co",
            supabase_service_role_key="sb_secret_test_key",
            ai_budget_enforcement_enabled=True,
            ai_budget_reserve_usd=0.05,
            ai_budget_user_daily_usd=0.50,
            ai_budget_global_daily_usd=5.00,
            ai_budget_max_inflight_per_user=2,
        )

    @patch("app.services.ai_budget_service.httpx.post")
    def test_reservation_uses_rpc_and_returns_decimal(self, post):
        response = SimpleNamespace(
            json=lambda: {"allowed": True, "reason": "reserved", "reserved_usd": 0.05}
        )
        response.raise_for_status = lambda: None
        post.return_value = response

        reserved = budget.reserve_ai_budget(
            self.settings, request_id=uuid4(),
            user_id="00000000-0000-0000-0000-000000000001",
            endpoint="chat",
        )
        self.assertEqual(reserved, Decimal("0.05"))
        self.assertIn("/rpc/reserve_ai_budget", post.call_args.args[0])
        headers = post.call_args.kwargs["headers"]
        self.assertEqual(headers["apikey"], "sb_secret_test_key")
        self.assertNotIn("Authorization", headers)

    @patch("app.services.ai_budget_service.httpx.post")
    def test_denied_reservation_returns_rate_limit(self, post):
        response = SimpleNamespace(json=lambda: {"allowed": False, "reason": "too_many_inflight"})
        response.raise_for_status = lambda: None
        post.return_value = response
        with self.assertRaises(HTTPException) as raised:
            budget.reserve_ai_budget(
                self.settings, request_id=uuid4(),
                user_id="00000000-0000-0000-0000-000000000001",
                endpoint="chat",
            )
        self.assertEqual(raised.exception.status_code, 429)

    @patch("app.services.ai_budget_service.settle_ai_budget")
    @patch("app.services.ai_budget_service.ask_ai")
    @patch("app.services.ai_budget_service.reserve_ai_budget", return_value=Decimal("0.05"))
    def test_successful_execution_settles_provider_cost(self, reserve, ask, settle):
        result = SimpleNamespace(cost_usd=Decimal("0.001"))
        ask.return_value = result
        request_id = uuid4()
        actual = budget.execute_ai_with_budget(
            self.settings, request_id=request_id,
            user_id="00000000-0000-0000-0000-000000000001",
            endpoint="chat", messages=[],
        )
        self.assertIs(actual, result)
        reserve.assert_called_once()
        settle.assert_called_once_with(
            self.settings, request_id=request_id,
            actual_cost_usd=Decimal("0.001"), reserved_cost_usd=Decimal("0.05"),
        )

    @patch("app.services.ai_budget_service.release_ai_budget")
    @patch("app.services.ai_budget_service.ask_ai", side_effect=RuntimeError("provider outcome unknown"))
    @patch("app.services.ai_budget_service.reserve_ai_budget", return_value=Decimal("0.05"))
    def test_uncertain_provider_failure_retains_reservation(self, reserve, ask, release):
        request_id = uuid4()
        with self.assertRaises(RuntimeError):
            budget.execute_ai_with_budget(
                self.settings, request_id=request_id,
                user_id="00000000-0000-0000-0000-000000000001",
                endpoint="chat", messages=[],
            )
        release.assert_not_called()

    @patch("app.services.ai_budget_service.release_ai_budget")
    @patch("app.services.ai_budget_service.ask_ai", side_effect=AIConfigurationError("missing key"))
    @patch("app.services.ai_budget_service.reserve_ai_budget", return_value=Decimal("0.05"))
    def test_preflight_configuration_failure_releases_reservation(self, reserve, ask, release):
        request_id = uuid4()
        with self.assertRaises(AIConfigurationError):
            budget.execute_ai_with_budget(
                self.settings, request_id=request_id,
                user_id="00000000-0000-0000-0000-000000000001",
                endpoint="chat", messages=[],
            )
        release.assert_called_once_with(self.settings, request_id=request_id)

    def test_disabled_enforcement_fails_closed(self):
        self.settings.ai_budget_enforcement_enabled = False
        with self.assertRaises(HTTPException) as raised:
            budget.execute_ai_with_budget(
                self.settings, request_id=uuid4(),
                user_id="00000000-0000-0000-0000-000000000001",
                endpoint="chat", messages=[],
            )
        self.assertEqual(raised.exception.status_code, 503)


if __name__ == "__main__":
    unittest.main()
