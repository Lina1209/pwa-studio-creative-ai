import unittest
from unittest.mock import patch

from fastapi import HTTPException

from app.core.config import Settings
from app.services.speech_service import estimate_speech, generate_and_store_speech


class SpeechQuoteTests(unittest.TestCase):
    def test_returns_low_high_estimate_and_expiry(self):
        quote = estimate_speech(
            Settings(gemini_tts_model="gemini-3.8-flash-tts", gemini_api_tier="paid"),
            "Привет! Я Кати. Добро пожаловать в нашу студию.",
            "Kore",
            "friendly, warm, clear Russian female narration",
            "ru-RU",
        )
        self.assertEqual(quote["model"], "gemini-3.8-flash-tts")
        self.assertLessEqual(quote["estimated_cost_min_usd"], quote["estimated_cost_max_usd"])
        self.assertEqual(quote["pricing_valid_until"], "2026-12-31")
        self.assertFalse(quote["can_generate"])

    def test_generation_supports_free_and_paid_tiers_but_not_unverified(self):
        base = {
            "gemini_api_key": "test-only",
            "supabase_url": "https://example.supabase.co",
            "supabase_service_role_key": "test-service-role",
        }
        unverified = estimate_speech(
            Settings(**base, gemini_api_tier="unverified"),
            "Привет, Кати!", "Kore", "friendly", "ru-RU",
        )
        self.assertFalse(unverified["can_generate"])
        self.assertFalse(unverified["provider_tier_configured"])
        self.assertIsNone(unverified["estimated_cost_min_usd"])

        free = estimate_speech(
            Settings(**base, gemini_api_tier="free"),
            "Привет, Кати!", "Kore", "friendly", "ru-RU",
        )
        self.assertTrue(free["can_generate"])
        self.assertTrue(free["provider_tier_configured"])
        self.assertEqual(free["pricing_tier"], "Standard free tier")
        self.assertEqual(free["estimated_cost_min_usd"], 0)
        self.assertEqual(free["estimated_cost_max_usd"], 0)

        paid = estimate_speech(
            Settings(**base, gemini_api_tier="paid"),
            "Привет, Кати!", "Kore", "friendly", "ru-RU",
        )
        self.assertTrue(paid["can_generate"])
        self.assertGreater(paid["estimated_cost_max_usd"], 0)
    @patch("app.services.speech_service._rest", side_effect=[[], [{"id": "1"}, {"id": "2"}, {"id": "3"}]])
    @patch("app.services.speech_service.create_generation_job")
    def test_hourly_limit_blocks_fourth_paid_request(self, create_job, rest):
        settings = Settings(
            gemini_api_key="test-only",
            supabase_url="https://example.supabase.co",
            supabase_service_role_key="test-service-role",
            gemini_api_tier="paid",
        )
        quote = estimate_speech(settings, "Привет, Кати!", "Kore", "friendly", "ru-RU")
        with self.assertRaises(HTTPException) as raised:
            generate_and_store_speech(
                settings, "00000000-0000-0000-0000-000000000001",
                text="Привет, Кати!", voice="Kore", style="friendly",
                language_code="ru-RU", quote_id=quote["quote_id"],
            )
        self.assertEqual(raised.exception.status_code, 429)
        create_job.assert_not_called()

    def test_quote_changes_when_text_changes(self):
        settings = Settings(gemini_tts_model="gemini-3.8-flash-tts")
        one = estimate_speech(settings, "Привет, я Кати.", "Kore", "friendly", "ru-RU")
        two = estimate_speech(settings, "Привет, я Кати! Добро пожаловать.", "Kore", "friendly", "ru-RU")
        self.assertNotEqual(one["quote_id"], two["quote_id"])

    def test_lite_model_has_lower_audio_estimate(self):
        text = "Это короткая тестовая реплика для проверки цены."
        standard = estimate_speech(Settings(gemini_tts_model="gemini-3.8-flash-tts", gemini_api_tier="paid"), text, "Kore", "friendly", "ru-RU")
        lite = estimate_speech(Settings(gemini_tts_model="gemini-3.8-flash-lite-tts", gemini_api_tier="paid"), text, "Kore", "friendly", "ru-RU")
        self.assertLessEqual(lite["estimated_cost_max_usd"], standard["estimated_cost_max_usd"])


if __name__ == "__main__":
    unittest.main()
