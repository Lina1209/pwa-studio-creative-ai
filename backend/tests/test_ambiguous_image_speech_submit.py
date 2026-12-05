"""No-resubmit regression tests for ambiguous image and speech submissions."""
import unittest
from unittest.mock import patch

from app.core.config import Settings
from app.services.image_provider import ImageSubmissionUncertainError
from app.services.image_service import estimate_image, generate_and_store_image
from app.services.speech_provider import SpeechSubmissionUncertainError
from app.services.speech_service import estimate_speech, generate_and_store_speech


class AmbiguousImageSpeechSubmissionTests(unittest.TestCase):
    def _settings(self):
        return Settings(
            gemini_api_key="test-only",
            supabase_url="https://example.supabase.co",
            supabase_service_role_key="test-role",
            gemini_api_tier="paid",
        )

    @patch("app.services.image_service.generate_gemini_image",
           side_effect=ImageSubmissionUncertainError("response lost"))
    @patch("app.services.image_service.create_job_with_quota",
           return_value={"id": "image-job", "settings": {"quote_id": "image-quote"}})
    @patch("app.services.image_service._rest", return_value=True)
    def test_image_unknown_submit_keeps_processing_and_does_not_fail(self, rest, quota, provider):
        settings = self._settings()
        prompt = "A cinematic portrait of a fictional studio mascot."
        quote = estimate_image(settings, prompt, "1:1", "1K")
        result = generate_and_store_image(
            settings, "owner-1", prompt=prompt, aspect_ratio="1:1",
            image_size="1K", quote_id=quote["quote_id"],
        )
        self.assertEqual(result["status"], "processing")
        self.assertTrue(result["reconciliation_required"])
        self.assertIsNone(result["actual_cost_usd"])
        provider.assert_called_once()
        patches = [call.kwargs.get("json_body", {}) for call in rest.call_args_list
                   if call.args[1] == "PATCH"]
        self.assertTrue(any(p.get("settings", {}).get("submission_state") == "unknown" for p in patches))
        self.assertNotIn("failed", [p.get("status") for p in patches])

    @patch("app.services.speech_service.generate_gemini_speech",
           side_effect=SpeechSubmissionUncertainError("response lost"))
    @patch("app.services.speech_service.create_job_with_quota",
           return_value={"id": "speech-job", "settings": {"quote_id": "speech-quote"}})
    @patch("app.services.speech_service._rest", return_value=True)
    def test_speech_unknown_submit_keeps_processing_and_skips_cleanup(self, rest, quota, provider):
        settings = self._settings()
        text = "Привет, я Кати. Добро пожаловать в нашу студию."
        quote = estimate_speech(settings, text, "Kore", "friendly", "ru-RU")
        with patch("app.services.speech_service.cleanup_audio_artifacts") as cleanup:
            result = generate_and_store_speech(
                settings, "owner-1", text=text, voice="Kore", style="friendly",
                language_code="ru-RU", quote_id=quote["quote_id"],
            )
        self.assertEqual(result["status"], "processing")
        self.assertTrue(result["reconciliation_required"])
        self.assertIsNone(result["actual_cost_usd"])
        provider.assert_called_once()
        cleanup.assert_not_called()
        patches = [call.kwargs.get("json_body", {}) for call in rest.call_args_list
                   if call.args[1] == "PATCH"]
        self.assertTrue(any(p.get("settings", {}).get("submission_state") == "unknown" for p in patches))
        self.assertNotIn("failed", [p.get("status") for p in patches])


if __name__ == "__main__":
    unittest.main()
