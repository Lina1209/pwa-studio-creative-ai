import unittest
from unittest.mock import patch

from app.core.config import Settings
from app.services.ai_provider_control_service import build_provider_catalog


class AIProviderCatalogTests(unittest.TestCase):
    @patch("app.services.ai_provider_control_service.get_controls")
    def test_catalog_never_returns_credentials_and_fails_closed(self, controls):
        controls.return_value = {
            "paid_generation_enabled": True,
            "provider_enabled": {"deepseek": True, "gemini": True, "anthropic": True},
        }
        settings = Settings(
            ai_provider="gemini",
            ai_model="gemini-2.5-flash",
            gemini_api_key="must-never-leak",
            gemini_text_priced_model="gemini-2.5-pro",
            gemini_text_input_rate_usd_per_million="0.3",
            gemini_text_output_rate_usd_per_million="2.5",
            gemini_text_price_version="owner-verified",
        )
        result = build_provider_catalog(settings)
        self.assertFalse(result["secrets_exposed"])
        self.assertFalse(result["automatic_fallback_enabled"])
        self.assertFalse(result["providers"][1]["pricing_ready"])
        self.assertFalse(result["providers"][1]["ready_for_request"])
        self.assertNotIn("must-never-leak", repr(result))

    @patch("app.services.ai_provider_control_service.get_controls")
    def test_ollama_url_is_not_misreported_as_reachable(self, controls):
        controls.return_value = {"paid_generation_enabled": False, "provider_enabled": {}}
        settings = Settings(ai_provider="ollama", ai_model="llama3.2", ollama_api_base="http://localhost:11434")
        result = build_provider_catalog(settings)
        ollama = next(row for row in result["providers"] if row["provider"] == "ollama")
        self.assertTrue(ollama["pricing_ready"])
        self.assertTrue(ollama["enabled_by_owner"])
        self.assertTrue(ollama["readiness_unverified"])
        self.assertFalse(ollama["ready_for_request"])
        self.assertEqual(result["routing_mode"], "manual")


if __name__ == "__main__":
    unittest.main()
