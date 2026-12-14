import unittest

from fastapi import HTTPException

from app.services.kling_video_quote_service import quote_kling_video_cost


class KlingVideoQuoteTests(unittest.TestCase):
    def test_quotes_from_explicit_owner_verified_unit_rate(self):
        quote = quote_kling_video_cost(
            duration_seconds=12, resolution="1080p",
            unit_usd_rate="0.01", price_version="owner-verified-2026-12-14",
        )
        self.assertEqual(quote["billing_units"], "18.0")
        self.assertEqual(quote["estimated_cost_usd"], "0.180000")
        self.assertEqual(quote["estimated_cost_credits"], 18)
        self.assertEqual(quote["cost_basis"], "estimated")
        self.assertFalse(quote["provider_submission_enabled"])
        self.assertFalse(quote["reservation_created"])

    def test_fails_closed_when_account_conversion_is_missing(self):
        with self.assertRaises(HTTPException) as caught:
            quote_kling_video_cost(
                duration_seconds=10, resolution="1080p",
                unit_usd_rate=None, price_version="owner-verified",
            )
        self.assertEqual(caught.exception.status_code, 503)

    def test_fails_closed_without_verified_price_version(self):
        with self.assertRaises(HTTPException):
            quote_kling_video_cost(
                duration_seconds=10, resolution="720p",
                unit_usd_rate="0.01", price_version=None,
            )


    def test_hdr_adds_documented_resolution_specific_units(self):
        quote_1080 = quote_kling_video_cost(
            duration_seconds=10, resolution="1080p", dynamic_range="hdr",
            unit_usd_rate="0.01", price_version="verified-v2",
        )
        self.assertEqual(quote_1080["base_billing_units"], "15.0")
        self.assertEqual(quote_1080["hdr_billing_units"], "3.0")
        self.assertEqual(quote_1080["billing_units"], "18.0")
        quote_4k = quote_kling_video_cost(
            duration_seconds=10, resolution="4k", dynamic_range="hdr",
            unit_usd_rate="0.01", price_version="verified-v2",
        )
        self.assertEqual(quote_4k["billing_units"], "40.0")

    def test_hdr_is_rejected_at_720p(self):
        with self.assertRaises(HTTPException):
            quote_kling_video_cost(
                duration_seconds=10, resolution="720p", dynamic_range="hdr",
                unit_usd_rate="0.01", price_version="v1",
            )

    def test_rejects_invalid_duration_resolution_and_rate(self):
        cases = [
            {"duration_seconds": 31, "resolution": "1080p", "unit_usd_rate": "0.01", "price_version": "v1"},
            {"duration_seconds": 10, "resolution": "1440p", "unit_usd_rate": "0.01", "price_version": "v1"},
            {"duration_seconds": 10, "resolution": "720p", "unit_usd_rate": "-1", "price_version": "v1"},
            {"duration_seconds": 10, "resolution": "720p", "unit_usd_rate": "NaN", "price_version": "v1"},
        ]
        for values in cases:
            with self.subTest(values=values), self.assertRaises(HTTPException):
                quote_kling_video_cost(**values)


if __name__ == "__main__":
    unittest.main()
