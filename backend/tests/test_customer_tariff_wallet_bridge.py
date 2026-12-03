from datetime import datetime, timedelta, timezone
import unittest

from app.services.customer_tariff_catalog import TariffSnapshot, TariffUnitRate
from app.services.customer_tariff_wallet_bridge import (
    MICROCREDITS_PER_CREDIT, bind_tariff_quote_to_customer_credits,
    reserve_bound_tariff_quote, capture_bound_tariff_hold, release_bound_tariff_hold,
    TariffWalletBridgeError,
)
from app.services.generation_admission_contract import CustomerCreditBalance
from app.services.provider_contract import UsageMeasurement, UsageUnit

class TariffWalletBridgeTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 12, 3, 12, tzinfo=timezone.utc)
        self.snapshot = TariffSnapshot("studio-demo", 7, "2026-12-03", (
            TariffUnitRate(UsageUnit.IMAGES, "0.03", 5),
            TariffUnitRate(UsageUnit.VIDEO_SECONDS, "0.01", 2),
        ))
        self.usage = UsageMeasurement(
            {UsageUnit.IMAGES: 2, UsageUnit.VIDEO_SECONDS: 4}, "measured_provider_usage")
        self.bound = bind_tariff_quote_to_customer_credits(
            owner_id="owner-1", quote_id="quote-1", request_fingerprint="a" * 64,
            usage=self.usage, snapshot=self.snapshot,
            expires_at=self.now + timedelta(minutes=5))

    def test_provider_cost_separate_from_customer_credit_hold(self):
        self.assertEqual(self.bound.provider_cost_micro_usd, 100000)
        self.assertEqual(self.bound.customer_quote.credits_to_hold, 18 * MICROCREDITS_PER_CREDIT)
        self.assertEqual(self.bound.customer_quote.price_snapshot.version, 7)

    def test_idempotent_reservation_does_not_hold_twice(self):
        balance = CustomerCreditBalance(30_000_000, 0, 0)
        hold, after, created = reserve_bound_tariff_quote(
            owner_id="owner-1", idempotency_key="action-1", request_fingerprint="a" * 64,
            bound_quote=self.bound, balance=balance, now=self.now)
        replay, unchanged, created_again = reserve_bound_tariff_quote(
            owner_id="owner-1", idempotency_key="action-1", request_fingerprint="a" * 64,
            bound_quote=self.bound, balance=after, now=self.now, existing=hold)
        self.assertTrue(created)
        self.assertFalse(created_again)
        self.assertEqual(replay, hold)
        self.assertEqual(unchanged, after)
        self.assertEqual(after, CustomerCreditBalance(12_000_000, 18_000_000, 0))

    def test_changed_tariff_version_rejected_on_replay(self):
        newer = TariffSnapshot("studio-demo", 8, "2026-12-04", self.snapshot.rates)
        changed = bind_tariff_quote_to_customer_credits(
            owner_id="owner-1", quote_id="quote-1", request_fingerprint="a" * 64,
            usage=self.usage, snapshot=newer, expires_at=self.now + timedelta(minutes=5))
        hold, after, _ = reserve_bound_tariff_quote(
            owner_id="owner-1", idempotency_key="action-1", request_fingerprint="a" * 64,
            bound_quote=self.bound, balance=CustomerCreditBalance(30_000_000, 0, 0),
            now=self.now)
        with self.assertRaises(ValueError):
            reserve_bound_tariff_quote(
                owner_id="owner-1", idempotency_key="action-1", request_fingerprint="a" * 64,
                bound_quote=changed, balance=after, now=self.now, existing=hold)

    def test_capture_returns_unused_hold(self):
        hold, after, _ = reserve_bound_tariff_quote(
            owner_id="owner-1", idempotency_key="action-2", request_fingerprint="a" * 64,
            bound_quote=self.bound, balance=CustomerCreditBalance(30_000_000, 0, 0),
            now=self.now)
        captured, settled = capture_bound_tariff_hold(hold, after, 15_000_000)
        self.assertEqual(captured.captured_credits, 15_000_000)
        self.assertEqual(settled, CustomerCreditBalance(15_000_000, 0, 15_000_000))

    def test_confirmed_failure_releases_hold(self):
        hold, after, _ = reserve_bound_tariff_quote(
            owner_id="owner-1", idempotency_key="action-3", request_fingerprint="a" * 64,
            bound_quote=self.bound, balance=CustomerCreditBalance(30_000_000, 0, 0),
            now=self.now)
        released, restored = release_bound_tariff_hold(hold, after)
        self.assertEqual(released.state.value, "released")
        self.assertEqual(restored, CustomerCreditBalance(30_000_000, 0, 0))

    def test_naive_expiry_rejected(self):
        with self.assertRaises(TariffWalletBridgeError):
            bind_tariff_quote_to_customer_credits(
                owner_id="owner-1", quote_id="q", request_fingerprint="a" * 64,
                usage=self.usage, snapshot=self.snapshot, expires_at=datetime(2026, 12, 3))

if __name__ == "__main__":
    unittest.main()
