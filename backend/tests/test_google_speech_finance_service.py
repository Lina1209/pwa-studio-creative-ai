import unittest
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import patch

from fastapi import HTTPException

from app.services.google_speech_finance_service import reserve_google_speech_request


OWNER = "11111111-1111-4111-8111-111111111111"
MEMBER = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"


class GoogleSpeechFinancialAdmissionTests(unittest.TestCase):
    def settings(self, **overrides):
        values = {
            "owner_user_id": OWNER,
            "google_speech_price_usd_per_minute": "0.024",
            "google_speech_price_version": "google-stt-v1-standard-no-logging-2026-12",
        }
        values.update(overrides)
        return SimpleNamespace(**values)

    @patch("app.services.google_speech_finance_service.reserve_provider_spend")
    def test_owner_reserves_provider_cost_without_internal_credit_path(self, reserve):
        result = reserve_google_speech_request(
            self.settings(), user_id=OWNER, duration_seconds=1.01, channels=2
        )
        self.assertTrue(result["owner_credit_exempt"])
        self.assertEqual(result["estimated_cost_usd"], Decimal("0.000800"))
        self.assertEqual(result["reserved_usd"], Decimal("0.001000"))
        reserve.assert_called_once()
        self.assertEqual(reserve.call_args.args[1], "google_speech")
        self.assertEqual(reserve.call_args.args[3], OWNER)

    @patch("app.services.google_speech_finance_service.reserve_provider_spend")
    def test_non_owner_keeps_provider_reservation_and_no_owner_exemption(self, reserve):
        result = reserve_google_speech_request(
            self.settings(), user_id=MEMBER, duration_seconds=1, channels=1
        )
        self.assertFalse(result["owner_credit_exempt"])
        reserve.assert_called_once()

    @patch("app.services.google_speech_finance_service.reserve_provider_spend")
    def test_missing_verified_price_fails_closed(self, reserve):
        with self.assertRaises(HTTPException) as caught:
            reserve_google_speech_request(
                self.settings(google_speech_price_usd_per_minute=None),
                user_id=OWNER, duration_seconds=1, channels=1,
            )
        self.assertEqual(caught.exception.status_code, 503)
        reserve.assert_not_called()

    @patch("app.services.google_speech_finance_service.reserve_provider_spend")
    def test_provider_budget_failure_prevents_admission(self, reserve):
        reserve.side_effect = HTTPException(status_code=429, detail="budget exceeded")
        with self.assertRaises(HTTPException) as caught:
            reserve_google_speech_request(
                self.settings(), user_id=OWNER, duration_seconds=1, channels=1
            )
        self.assertEqual(caught.exception.status_code, 429)
        reserve.assert_called_once()


if __name__ == "__main__":
    unittest.main()
