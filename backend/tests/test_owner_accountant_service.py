import unittest
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import patch

from app.services.owner_accountant_service import collect_owner_finance_snapshot


SETTINGS = SimpleNamespace(
    supabase_url="https://example.supabase.co",
    supabase_service_role_key="server-only-test-key",
)


class OwnerAccountantServiceTests(unittest.TestCase):
    def test_missing_canonical_source_returns_not_ready_not_fake_zero(self):
        with patch("app.services.owner_accountant_service._read",
                   side_effect=[None, [], [{"paid_generation_enabled": False}], [], [], []]):
            result = collect_owner_finance_snapshot(SETTINGS)
        self.assertEqual(result["status"], "not_ready")
        self.assertEqual(result["completeness"], "unavailable")
        self.assertEqual(result["confidence"], 0.0)
        self.assertIn("provider_spend_reservations", result["missing_sources"])
        self.assertEqual(result["provider_balances"]["status"], "unverified")
        self.assertEqual(result["revenue"]["status"], "not_connected")

    def test_read_only_snapshot_aggregates_costs_holds_and_credit_liability(self):
        now = datetime(2026, 12, 14, 12, tzinfo=timezone.utc)
        spend = [
            {"provider": "deepseek", "amount_usd": "0.50", "actual_cost_usd": None,
             "status": "reserved", "created_at": (now - timedelta(minutes=25)).isoformat()},
            {"provider": "deepseek", "amount_usd": "0.20", "actual_cost_usd": None,
             "status": "uncertain", "created_at": (now - timedelta(minutes=30)).isoformat()},
            {"provider": "deepseek", "amount_usd": "1.50", "actual_cost_usd": "1.50",
             "status": "settled", "created_at": now.isoformat()},
            {"provider": "gemini", "amount_usd": "2.00", "actual_cost_usd": "2.00",
             "status": "settled", "created_at": (now - timedelta(days=2)).isoformat()},
        ]
        budgets = [{"provider": "deepseek", "daily_limit_usd": "2.00",
                    "monthly_limit_usd": "10.00", "enabled": False, "updated_at": now.isoformat()}]
        controls = [{"paid_generation_enabled": False, "provider_enabled": {"deepseek": False},
                     "updated_at": now.isoformat()}]
        ledger = [
            {"entry_type": "grant", "amount_credits": 100, "created_at": now.isoformat()},
            {"entry_type": "consume", "amount_credits": -20, "created_at": now.isoformat()},
        ]
        lots = [{"lot_type": "purchased", "remaining_credits": 80, "reserved_credits": 5,
                 "expires_at": None, "created_at": now.isoformat()}]
        usage = [{"provider": "deepseek", "total_tokens": 1000, "created_at": now.isoformat()}]
        with patch("app.services.owner_accountant_service._read",
                   side_effect=[spend, budgets, controls, ledger, lots, usage]):
            result = collect_owner_finance_snapshot(SETTINGS, now=now)
        self.assertEqual(result["status"], "available")
        self.assertTrue(result["read_only"])
        self.assertEqual(result["totals"]["actual_spend_today_usd"], "1.500000")
        self.assertEqual(result["totals"]["actual_spend_month_usd"], "3.500000")
        self.assertEqual(result["totals"]["open_provider_reservations_usd"], "0.700000")
        self.assertEqual(result["totals"]["stale_provider_reservations_over_15m"], 2)
        self.assertEqual(result["totals"]["credit_liability_credits"], 80)
        self.assertEqual(result["totals"]["reserved_credits"], 5)
        self.assertEqual(result["totals"]["available_credits"], 75)
        self.assertEqual(result["totals"]["ai_tokens_7d"], 1000)
        self.assertEqual(result["provider_balances"]["status"], "unverified")
        self.assertEqual(result["revenue"]["status"], "not_connected")
        self.assertEqual(result["subscriptions"]["status"], "not_connected")

    def test_bad_numeric_values_are_not_returned_as_nan_or_infinity(self):
        now = datetime(2026, 12, 14, 12, tzinfo=timezone.utc)
        spend = [{"provider": "deepseek", "amount_usd": "NaN", "actual_cost_usd": "Infinity",
                  "status": "settled", "created_at": now.isoformat()}]
        with patch("app.services.owner_accountant_service._read",
                   side_effect=[spend, [], [{"paid_generation_enabled": False}], [], [], []]):
            result = collect_owner_finance_snapshot(SETTINGS, now=now)
        self.assertEqual(result["status"], "available")
        self.assertEqual(result["totals"]["actual_spend_today_usd"], "0.000000")


if __name__ == "__main__":
    unittest.main()
