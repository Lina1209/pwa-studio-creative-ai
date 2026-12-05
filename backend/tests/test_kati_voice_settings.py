import unittest
from types import SimpleNamespace
from unittest.mock import patch

from fastapi import HTTPException

from app.services import kati_voice_settings


class KatiVoiceSettingsTests(unittest.TestCase):
    def test_voice_catalog_contains_thirty_documented_prebuilt_voices(self):
        self.assertEqual(len(kati_voice_settings.SUPPORTED_KATI_VOICES), 30)
        self.assertIn("Vindemiatrix", kati_voice_settings.SUPPORTED_KATI_VOICES)

    @patch("app.services.kati_voice_settings.httpx.request")
    def test_reads_are_filtered_to_the_requested_owner(self, request):
        response = unittest.mock.Mock()
        response.content = b'[{"voice_id":"Kore","language_code":"ru-RU","style":"warm","updated_at":null}]'
        response.json.return_value = [{"voice_id":"Kore","language_code":"ru-RU","style":"warm","updated_at":None}]
        response.raise_for_status.return_value = None
        request.return_value = response
        settings = SimpleNamespace(supabase_url="https://example.supabase.co", supabase_service_role_key="server-secret")
        result = kati_voice_settings.get_kati_voice_settings(
            settings, "00000000-0000-4000-8000-000000000001"
        )
        self.assertEqual(result["voice_id"], "Kore")
        self.assertEqual(
            request.call_args.kwargs["params"]["owner_id"],
            "eq.00000000-0000-4000-8000-000000000001",
        )

    def test_rejects_unsupported_voice(self):
        with self.assertRaises(HTTPException) as error:
            kati_voice_settings.save_kati_voice_settings(
                SimpleNamespace(), "00000000-0000-4000-8000-000000000001",
                "not-a-real-voice", "ru-RU", "warm",
            )
        self.assertEqual(error.exception.status_code, 422)

    def test_rejects_invalid_language(self):
        with self.assertRaises(HTTPException) as error:
            kati_voice_settings.save_kati_voice_settings(
                SimpleNamespace(), "00000000-0000-4000-8000-000000000001",
                "Kore", "inject-prompt", "warm",
            )
        self.assertEqual(error.exception.status_code, 422)

    @patch("app.services.kati_voice_settings._request")
    def test_saves_owner_voice_profile(self, request):
        request.return_value = [{
            "voice_id": "Vindemiatrix", "language_code": "ru-RU",
            "style": "warm, gentle", "updated_at": "2026-12-05T00:00:00Z",
        }]
        result = kati_voice_settings.save_kati_voice_settings(
            SimpleNamespace(), "00000000-0000-4000-8000-000000000001",
            "Vindemiatrix", "ru-RU", " warm, gentle ",
        )
        self.assertEqual(result["voice_id"], "Vindemiatrix")
        payload = request.call_args.args[3]
        self.assertEqual(payload["style"], "warm, gentle")


if __name__ == "__main__":
    unittest.main()
