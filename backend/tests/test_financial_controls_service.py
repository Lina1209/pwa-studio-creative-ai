import unittest
from unittest.mock import patch
from fastapi import HTTPException
from app.core.config import Settings
from app.services import financial_controls_service as controls

class FinancialControlTests(unittest.TestCase):
    def setUp(self):
        self.settings = Settings(supabase_url="https://example.supabase.co",
            supabase_service_role_key="sb_secret_test")

    @patch("app.services.financial_controls_service._request")
    def test_global_switch_blocks_paid_provider(self, request):
        request.return_value = [{"paid_generation_enabled": False,
            "provider_enabled": {"deepseek": True}}]
        with self.assertRaises(HTTPException) as caught:
            controls.require_paid_operation(self.settings, "deepseek")
        self.assertEqual(caught.exception.status_code, 503)

    @patch("app.services.financial_controls_service._request")
    def test_provider_switch_blocks_only_selected_provider(self, request):
        request.return_value = [{"paid_generation_enabled": True,
            "provider_enabled": {"deepseek": True, "gemini": False}}]
        with self.assertRaises(HTTPException):
            controls.require_paid_operation(self.settings, "gemini")

    @patch("app.services.financial_controls_service._request")
    def test_local_ollama_does_not_require_external_provider_switch(self, request):
        controls.require_paid_operation(self.settings, "ollama")
        request.assert_not_called()

    @patch("app.services.financial_controls_service._request")
    def test_update_uses_owner_id_and_rpc(self, request):
        request.return_value = [{"paid_generation_enabled": False}]
        result = controls.update_controls(self.settings, "owner-uuid",
            {"paid_generation_enabled": False})
        self.assertEqual(result["paid_generation_enabled"], False)
        self.assertEqual(request.call_args.args[:3],
            (self.settings, "POST", "rpc/set_studio_financial_controls"))
        self.assertEqual(request.call_args.kwargs["payload"]["p_actor_user_id"], "owner-uuid")

    def test_rejects_unknown_or_non_boolean_switches(self):
        with self.assertRaises(HTTPException):
            controls.update_controls(self.settings, "owner", {"paid_generation_enabled": "false"})
        with self.assertRaises(HTTPException):
            controls.update_controls(self.settings, "owner", {"provider_enabled": {"gemini": 1}})
        with self.assertRaises(HTTPException):
            controls.update_controls(self.settings, "owner", {"admin": True})

    @patch("app.services.financial_controls_service._request")
    def test_google_speech_provider_switch_is_closed_by_default(self, request):
        request.return_value = [{"paid_generation_enabled": True,
            "provider_enabled": {"google_speech": False}}]
        with self.assertRaises(HTTPException) as caught:
            controls.require_paid_operation(self.settings, "google_speech")
        self.assertEqual(caught.exception.status_code, 503)

    @patch("app.services.financial_controls_service._request")
    def test_google_speech_switch_can_be_written_as_an_owner_control(self, request):
        request.return_value = [{"provider_enabled": {"google_speech": False}}]
        controls.update_controls(self.settings, "owner-uuid",
            {"provider_enabled": {"google_speech": False}})
        self.assertEqual(request.call_args.kwargs["payload"]["p_provider_enabled"],
            {"google_speech": False})

    @patch("app.services.financial_controls_service._request")
    def test_kling_provider_switch_is_closed_by_default(self, request):
        request.return_value = [{"paid_generation_enabled": True,
            "provider_enabled": {"kling": False}}]
        with self.assertRaises(HTTPException) as caught:
            controls.require_paid_operation(self.settings, "kling")
        self.assertEqual(caught.exception.status_code, 503)

    @patch("app.services.financial_controls_service._request")
    def test_kling_switch_can_be_written_as_an_owner_control(self, request):
        request.return_value = [{"provider_enabled": {"kling": False}}]
        controls.update_controls(self.settings, "owner-uuid", {"provider_enabled": {"kling": False}})
        self.assertEqual(request.call_args.kwargs["payload"]["p_provider_enabled"], {"kling": False})

if __name__ == "__main__":
    unittest.main()
