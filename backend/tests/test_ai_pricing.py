import unittest
from decimal import Decimal

from app.services.ai_pricing import (
    CostEstimate,
    PricingError,
    PricingUnavailable,
    ProviderReportedCost,
    TokenPriceSnapshot,
    TokenUsage,
    estimate_token_cost,
    resolve_cost,
    token_usage_from_counts,
)


class TokenUsageTests(unittest.TestCase):
    def test_rejects_invalid_or_inconsistent_counts(self):
        for usage in (
            {"input_tokens": -1, "output_tokens": 1},
            {"input_tokens": 1, "output_tokens": True},
            {"input_tokens": 2, "output_tokens": 1, "cached_input_tokens": 3},
            {"input_tokens": None, "output_tokens": 1, "cached_input_tokens": 1},
            {"input_tokens": 10, "output_tokens": 1, "cached_input_tokens": None},
        ):
            with self.subTest(usage=usage), self.assertRaises(PricingError):
                TokenUsage(**usage)

    def test_missing_usage_is_not_treated_as_zero(self):
        prices = TokenPriceSnapshot("example", "model-x", "2026-12-01", "2026-12-01T00:00:00Z", "1", "2")
        with self.assertRaises(PricingUnavailable):
            estimate_token_cost(TokenUsage(None, 10), prices)


class PricingSnapshotTests(unittest.TestCase):
    def setUp(self):
        self.prices = TokenPriceSnapshot(
            provider="example",
            model="model-x",
            version="rate-card-2026-12-01",
            effective_from="2026-12-01T00:00:00Z",
            input_usd_per_million="2.00",
            output_usd_per_million="8.00",
            cached_input_usd_per_million="0.50",
        )

    def test_estimates_uncached_cached_and_output_tokens_separately(self):
        result = estimate_token_cost(TokenUsage(1_000_000, 500_000, 200_000), self.prices)
        self.assertEqual(result.input_cost_usd, Decimal("1.6"))
        self.assertEqual(result.cached_input_cost_usd, Decimal("0.1"))
        self.assertEqual(result.output_cost_usd, Decimal("4"))
        self.assertEqual(result.total_cost_usd, Decimal("5.7"))
        self.assertEqual(result.total_micro_usd, 5_700_000)
        self.assertEqual(result.pricing_version, "rate-card-2026-12-01")

    def test_missing_cached_rate_fails_closed(self):
        no_cached_rate = TokenPriceSnapshot("example", "model-x", "v1", "2026-12-01", "1", "2")
        with self.assertRaises(PricingUnavailable):
            estimate_token_cost(TokenUsage(100, 10, 50), no_cached_rate)

    def test_rejects_negative_nan_and_infinite_rates(self):
        for rate in ("-1", "NaN", "Infinity"):
            with self.subTest(rate=rate), self.assertRaises(PricingError):
                TokenPriceSnapshot("example", "model-x", "v1", "2026-12-01", rate, "2")

    def test_snapshot_is_immutable(self):
        with self.assertRaises(AttributeError):
            self.prices.version = "changed"


class CostResolutionTests(unittest.TestCase):
    def test_provider_reported_cost_takes_precedence(self):
        reported = ProviderReportedCost("0.012345", "provider_usage")
        estimate = estimate_token_cost(
            TokenUsage(1000, 1000),
            TokenPriceSnapshot("example", "model-x", "v1", "2026-12-01", "1", "1"),
        )
        amount, source = resolve_cost(reported, estimate)
        self.assertEqual(amount, Decimal("0.012345"))
        self.assertEqual(source, "provider_reported")

    def test_pricing_snapshot_is_fallback(self):
        estimate = estimate_token_cost(
            TokenUsage(1_000_000, 0),
            TokenPriceSnapshot("example", "model-x", "v1", "2026-12-01", "0.75", "1"),
        )
        self.assertEqual(resolve_cost(None, estimate), (Decimal("0.75"), "pricing_snapshot"))

    def test_no_cost_source_fails_closed(self):
        with self.assertRaises(PricingUnavailable):
            resolve_cost(None, None)


class ProviderUsageAdapterTests(unittest.TestCase):
    def test_builds_usage_from_explicit_provider_counts(self):
        usage = token_usage_from_counts(120, 20, 45)
        self.assertEqual(usage, TokenUsage(120, 20, 45))

    def test_unknown_cache_count_does_not_become_zero(self):
        with self.assertRaises(PricingUnavailable):
            token_usage_from_counts(120, 20, None)

    def test_missing_input_or_output_count_fails_closed(self):
        for counts in ((None, 20, 0), (120, None, 0)):
            with self.subTest(counts=counts), self.assertRaises(PricingUnavailable):
                token_usage_from_counts(*counts)


if __name__ == "__main__":
    unittest.main()
