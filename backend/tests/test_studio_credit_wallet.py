import unittest
from decimal import Decimal

from app.services.studio_credit_wallet import (
    CreditPriceSnapshot, CreditUsage, WalletBalance, WalletError,
    WalletConflict, WalletInsufficientFunds, quote_credit_charge,
    reserve_credits, settle_credits, release_failed_credits, retain_unknown_outcome,
)


class StudioCreditPricingTests(unittest.TestCase):
    def setUp(self):
        self.snapshot = CreditPriceSnapshot("deepseek", "deepseek-flash", "studio-v1",
                                            "2", "8", "0.5")

    def test_calculates_cached_and_uncached_usage_with_ceiling(self):
        charge = quote_credit_charge(CreditUsage(1_000_000, 500_000, 200_000), self.snapshot)
        # 800k * 2 + 200k * .5 + 500k * 8 = 5.7 credits
        self.assertEqual(charge.charge_microcredits, 5_700_000)
        self.assertEqual(charge.pricing_version, "studio-v1")

    def test_rounds_fractional_microcredit_up(self):
        snapshot = CreditPriceSnapshot("p", "m", "v1", "0.0000001", "0")
        self.assertEqual(quote_credit_charge(CreditUsage(1, 0), snapshot).charge_microcredits, 1)

    def test_missing_cached_price_fails_closed(self):
        snapshot = CreditPriceSnapshot("p", "m", "v1", "1", "1")
        with self.assertRaises(WalletError):
            quote_credit_charge(CreditUsage(100, 1, 10), snapshot)

    def test_invalid_usage_and_rates_rejected(self):
        with self.assertRaises(WalletError):
            CreditUsage(1, 2, 3)
        with self.assertRaises(WalletError):
            CreditPriceSnapshot("p", "m", "v1", "-1", "2")
        with self.assertRaises(WalletError):
            CreditPriceSnapshot("p", "m", "v1", 0.1, "2")
        with self.assertRaises(WalletError):
            CreditUsage(True, 1)


class StudioCreditLifecycleTests(unittest.TestCase):
    def setUp(self):
        self.balance = WalletBalance(available_microcredits=10_000_000)

    def test_reserve_then_settle_releases_unused_remainder(self):
        held_balance, hold = reserve_credits(self.balance, "job-1", 8_000_000, "v1")
        self.assertEqual(held_balance, WalletBalance(2_000_000, 8_000_000, 0))
        settled_balance, settled_hold = settle_credits(held_balance, hold, 5_700_000)
        self.assertEqual(settled_balance, WalletBalance(4_300_000, 0, 5_700_000))
        self.assertEqual(settled_hold.status, "settled")
        self.assertEqual(settled_hold.charged_microcredits, 5_700_000)
        self.assertEqual(settle_credits(settled_balance, settled_hold, 5_700_000),
                         (settled_balance, settled_hold))

    def test_insufficient_credits_reject_before_provider(self):
        with self.assertRaises(WalletInsufficientFunds):
            reserve_credits(self.balance, "job-1", 11_000_000, "v1")

    def test_never_charge_more_than_hold(self):
        held_balance, hold = reserve_credits(self.balance, "job-1", 2_000_000, "v1")
        with self.assertRaises(WalletConflict):
            settle_credits(held_balance, hold, 2_000_001)

    def test_confirmed_no_charge_failure_releases_all(self):
        held_balance, hold = reserve_credits(self.balance, "job-1", 3_000_000, "v1")
        restored, released = release_failed_credits(held_balance, hold,
                                                    confirmed_no_provider_charge=True)
        self.assertEqual(restored, self.balance)
        self.assertEqual(released.status, "released")

    def test_ambiguous_outcome_keeps_credits_held(self):
        held_balance, hold = reserve_credits(self.balance, "job-1", 3_000_000, "v1")
        unknown = retain_unknown_outcome(hold)
        self.assertEqual(unknown.status, "unknown_outcome")
        with self.assertRaises(WalletConflict):
            release_failed_credits(held_balance, unknown,
                                   confirmed_no_provider_charge=True)

    def test_cannot_release_without_explicit_no_charge_confirmation(self):
        held_balance, hold = reserve_credits(self.balance, "job-1", 3_000_000, "v1")
        with self.assertRaises(WalletConflict):
            release_failed_credits(held_balance, hold,
                                   confirmed_no_provider_charge=False)


if __name__ == "__main__":
    unittest.main()
