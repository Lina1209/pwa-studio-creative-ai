import unittest

from app.core.config import Settings
from app.services.ai_service import _provider_credentials
from app.services.financial_controls_service import require_paid_operation
from fastapi import HTTPException


class AIProviderRoutingTests(unittest.TestCase):
    def test_gemini_uses_gemini_litellm_prefix_and_server_key(self):
        settings = Settings(ai_provider="gemini", ai_model="gemini-2.5-flash", gemini_api_key="server-secret")
        model, key = _provider_credentials(settings)
        self.assertEqual(model, "gemini/gemini-2.5-flash")
        self.assertEqual(key, "server-secret")

    def test_gemini_does_not_double_prefix_model(self):
        settings = Settings(ai_provider="gemini", ai_model="gemini/gemini-2.5-flash", gemini_api_key="server-secret")
        model, key = _provider_credentials(settings)
        self.assertEqual(model, "gemini/gemini-2.5-flash")
        self.assertEqual(key, "server-secret")

    def test_claude_alias_uses_anthropic_route(self):
        settings = Settings(ai_provider="claude", ai_model="claude-sonnet-4", anthropic_api_key="server-secret")
        model, key = _provider_credentials(settings)
        self.assertEqual(model, "anthropic/claude-sonnet-4")
        self.assertEqual(key, "server-secret")


    def test_cloudflare_uses_cloudflare_model_and_server_token(self):
        settings = Settings(
            ai_provider="deepseek",
            cloudflare_ai_model="@cf/zai-org/glm-4.7-flash",
            cloudflare_api_token="cloudflare-server-secret",
        )
        model, key = _provider_credentials(settings, "cloudflare")
        self.assertEqual(model, "cloudflare/@cf/zai-org/glm-4.7-flash")
        self.assertEqual(key, "cloudflare-server-secret")


    def test_cloudflare_fails_closed_until_free_plan_is_explicitly_confirmed(self):
        settings = Settings(
            cloudflare_workers_ai_enabled=True,
            cloudflare_workers_ai_free_tier_confirmed=False,
            cloudflare_account_id="account-id",
            cloudflare_api_token="server-token",
        )
        with self.assertRaises(HTTPException) as error:
            require_paid_operation(settings, "cloudflare")
        self.assertEqual(error.exception.status_code, 503)

    def test_cloudflare_requires_all_server_configuration(self):
        settings = Settings(
            cloudflare_workers_ai_enabled=True,
            cloudflare_workers_ai_free_tier_confirmed=True,
            cloudflare_account_id="account-id",
            cloudflare_api_token=None,
        )
        with self.assertRaises(HTTPException) as error:
            require_paid_operation(settings, "cloudflare")
        self.assertEqual(error.exception.status_code, 503)


if __name__ == "__main__":
    unittest.main()
