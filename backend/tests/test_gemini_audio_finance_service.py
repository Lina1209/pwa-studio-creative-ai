import unittest
from decimal import Decimal
from unittest.mock import patch

from fastapi import HTTPException

from app.core.config import Settings
from app.services import gemini_audio_finance_service as finance


class GeminiAudioFinanceServiceTests(unittest.TestCase):
    def setUp(self):
        self.settings = Settings(
            supabase_url="https://example.supabase.co",
            supabase_service_role_key="sb_secret_test",
        )

    @patch("app.services.gemini_audio_finance_service.reserve_provider_spend")
    def test_reserve_uses_uuid_and_shared_gemini_budget(self, reserve):
        reserve.return_value = {"status": "reserved"}
        result = finance.reserve_gemini_audio_spend(
            self.settings,
            user_id="00000000-0000-0000-0000-000000000001",
            estimated_cost_usd=Decimal("0.08"),
            operation="lyria",
            model="lyria-model",
        )
        self.assertEqual(result["provider"], "gemini")
        self.assertEqual(result["reserved_usd"], "0.100000")
        self.assertEqual(len(result["quote_id"]), 36)
        self.assertEqual(reserve.call_args.args[1], "gemini")
        self.assertEqual(reserve.call_args.args[2], result["quote_id"])
        self.assertEqual(reserve.call_args.args[4], 0.1)

    @patch("app.services.gemini_audio_finance_service.reserve_provider_spend")
    def test_invalid_estimate_fails_before_provider_reservation(self, reserve):
        with self.assertRaises(HTTPException):
            finance.reserve_gemini_audio_spend(
                self.settings,
                user_id="00000000-0000-0000-0000-000000000001",
                estimated_cost_usd=0,
                operation="tts",
                model="tts-model",
            )
        reserve.assert_not_called()

    @patch("app.services.gemini_audio_finance_service.finish_provider_spend")
    def test_success_without_usage_settles_at_reserved_ceiling(self, finish):
        reservation = {"quote_id": "00000000-0000-0000-0000-000000000002",
                       "reserved_usd": "0.125000"}
        finance.settle_gemini_audio_spend(
            self.settings, reservation, actual_cost_usd=None, note="tts usage missing"
        )
        self.assertEqual(finish.call_args.args[1], reservation["quote_id"])
        self.assertEqual(finish.call_args.args[2], "settled")
        self.assertEqual(finish.call_args.kwargs["actual_cost_usd"], 0.125)

    @patch("app.services.gemini_audio_finance_service.finish_provider_spend")
    def test_uncertain_submission_keeps_reservation(self, finish):
        reservation = {"quote_id": "00000000-0000-0000-0000-000000000003"}
        finance.mark_gemini_audio_spend_uncertain(
            self.settings, reservation, note="response lost"
        )
        self.assertEqual(finish.call_args.args[2], "uncertain")

    @patch("app.services.gemini_audio_finance_service.finish_provider_spend")
    def test_release_is_explicit_and_separate(self, finish):
        reservation = {"quote_id": "00000000-0000-0000-0000-000000000004"}
        finance.release_gemini_audio_spend(
            self.settings, reservation, note="preflight rejected before submit"
        )
        self.assertEqual(finish.call_args.args[2], "released")


if __name__ == "__main__":
    unittest.main()
