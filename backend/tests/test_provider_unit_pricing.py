from __future__ import annotations

import unittest
from decimal import Decimal

from app.services.provider_contract import UsageMeasurement, UsageUnit
from app.services.provider_unit_pricing import (
    UnitPriceSnapshot,
    UnitPricingError,
    UnitPricingUnavailable,
    estimate_unit_cost,
)


class ProviderUnitPricingTests(unittest.TestCase):
    def test_prices_multiple_modality_units_with_integer_micro_usd(self):
        usage = UsageMeasurement(
            {UsageUnit.IMAGES: 2, UsageUnit.VIDEO_SECONDS: 3},
            source="provider_report",
        )
        prices = UnitPriceSnapshot(
            provider="example",
            model="image-video-v1",
            version="rates-2026-12",
            effective_from="2026-12-01",
            rates_usd_per_unit=(
                (UsageUnit.IMAGES, "0.025"),
                (UsageUnit.VIDEO_SECONDS, "0.004"),
            ),
        )
        estimate = estimate_unit_cost(usage, prices)
        self.assertEqual(estimate.total_cost_usd, Decimal("0.062"))
        self.assertEqual(estimate.total_micro_usd, 62000)
        self.assertEqual(estimate.pricing_version, "rates-2026-12")

    def test_missing_unit_rate_fails_closed(self):
        usage = UsageMeasurement({UsageUnit.AUDIO_SECONDS: 10}, source="provider")
        prices = UnitPriceSnapshot(
            provider="example", model="speech-v1", version="v1",
            effective_from="2026-12-01",
            rates_usd_per_unit=((UsageUnit.CHARACTERS, "0.00001"),),
        )
        with self.assertRaises(UnitPricingUnavailable):
            estimate_unit_cost(usage, prices)

    def test_duplicate_rate_is_rejected(self):
        with self.assertRaises(UnitPricingError):
            UnitPriceSnapshot(
                provider="example", model="image-v1", version="v1",
                effective_from="2026-12-01",
                rates_usd_per_unit=(
                    (UsageUnit.IMAGES, "0.02"),
                    (UsageUnit.IMAGES, "0.03"),
                ),
            )

    def test_negative_rate_is_rejected(self):
        with self.assertRaises(UnitPricingError):
            UnitPriceSnapshot(
                provider="example", model="image-v1", version="v1",
                effective_from="2026-12-01",
                rates_usd_per_unit=((UsageUnit.IMAGES, "-0.01"),),
            )

    def test_unknown_usage_is_not_assumed_to_be_free(self):
        usage = UsageMeasurement(
            {UsageUnit.IMAGES: 1, UsageUnit.JOBS: 1},
            source="provider",
        )
        prices = UnitPriceSnapshot(
            provider="example", model="image-v1", version="v1",
            effective_from="2026-12-01",
            rates_usd_per_unit=((UsageUnit.IMAGES, "0.02"),),
        )
        with self.assertRaises(UnitPricingUnavailable):
            estimate_unit_cost(usage, prices)


if __name__ == "__main__":
    unittest.main()
