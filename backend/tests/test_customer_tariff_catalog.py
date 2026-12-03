from __future__ import annotations

import unittest
from decimal import Decimal

from app.services.provider_contract import UsageMeasurement, UsageUnit
from app.services.customer_tariff_catalog import (
    TariffError,
    TariffSnapshot,
    TariffUnitRate,
    TariffUnavailable,
    quote_customer_tariff,
)


class CustomerTariffCatalogTests(unittest.TestCase):
    def setUp(self):
        self.snapshot = TariffSnapshot(
            tariff_id="studio-standard",
            version=3,
            effective_from="2026-12-03",
            rates=(
                TariffUnitRate(UsageUnit.IMAGES, "0.025", 4),
                TariffUnitRate(UsageUnit.VIDEO_SECONDS, "0.004", 2),
                TariffUnitRate(UsageUnit.AUDIO_SECONDS, "0.0002", 1),
            ),
        )
        self.fingerprint = "a" * 64

    def test_provider_spend_and_customer_credits_are_independent(self):
        usage = UsageMeasurement(
            {UsageUnit.IMAGES: 2, UsageUnit.VIDEO_SECONDS: 3},
            source="measured_provider_usage",
        )
        quote = quote_customer_tariff(
            quote_id="quote-001", request_fingerprint=self.fingerprint,
            usage=usage, snapshot=self.snapshot,
        )
        self.assertEqual(quote.provider_cost_usd, Decimal("0.062"))
        self.assertEqual(quote.provider_cost_micro_usd, 62000)
        self.assertEqual(quote.customer_credits, 14)
        self.assertEqual(quote.tariff_version, 3)
        self.assertEqual(quote.currency, "USD")

    def test_missing_rate_fails_closed_instead_of_free(self):
        usage = UsageMeasurement({UsageUnit.JOBS: 30}, source="provider")
        with self.assertRaises(TariffUnavailable):
            quote_customer_tariff(
                quote_id="quote-002", request_fingerprint=self.fingerprint,
                usage=usage, snapshot=self.snapshot,
            )

    def test_zero_credit_rate_is_explicitly_allowed_for_free_trial(self):
        snapshot = TariffSnapshot(
            tariff_id="trial", version=1, effective_from="2026-12-03",
            rates=(TariffUnitRate(UsageUnit.IMAGES, "0.025", 0),),
        )
        quote = quote_customer_tariff(
            quote_id="quote-trial", request_fingerprint=self.fingerprint,
            usage=UsageMeasurement({UsageUnit.IMAGES: 1}, source="trial"),
            snapshot=snapshot,
        )
        self.assertEqual(quote.customer_credits, 0)
        self.assertEqual(quote.provider_cost_micro_usd, 25000)

    def test_estimated_usage_is_marked_on_quote(self):
        quote = quote_customer_tariff(
            quote_id="quote-est", request_fingerprint=self.fingerprint,
            usage=UsageMeasurement(
                {UsageUnit.AUDIO_SECONDS: 12}, source="preflight_estimate", is_estimated=True
            ),
            snapshot=self.snapshot,
        )
        self.assertTrue(quote.is_estimated)

    def test_duplicate_unit_and_invalid_customer_rate_are_rejected(self):
        with self.assertRaises(TariffError):
            TariffSnapshot(
                tariff_id="bad", version=1, effective_from="today",
                rates=(
                    TariffUnitRate(UsageUnit.IMAGES, "0.1", 1),
                    TariffUnitRate(UsageUnit.IMAGES, "0.2", 2),
                ),
            )
        with self.assertRaises(TariffError):
            TariffUnitRate(UsageUnit.IMAGES, "0.1", True)

    def test_invalid_fingerprint_rejected(self):
        with self.assertRaises(TariffError):
            quote_customer_tariff(
                quote_id="quote-bad", request_fingerprint="not-a-hash",
                usage=UsageMeasurement({UsageUnit.IMAGES: 1}, source="provider"),
                snapshot=self.snapshot,
            )


if __name__ == "__main__":
    unittest.main()
