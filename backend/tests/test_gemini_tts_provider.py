import base64
import io
import unittest
import wave
from unittest.mock import MagicMock, patch

import httpx
from fastapi import HTTPException

from app.core.config import Settings
from app.services import gemini_tts_provider as provider


def _wav_bytes():
    output = io.BytesIO()
    with wave.open(output, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(24000)
        wav.writeframes(b"\\x00\\x00" * 2400)
    return output.getvalue()


def _response(payload, status=200):
    return httpx.Response(status, json=payload, request=httpx.Request("POST", "https://example.test"))


class GeminiTTSProviderTests(unittest.TestCase):
    def setUp(self):
        self.settings = Settings(
            gemini_tts_service_account_json='{"type":"service_account"}',
            gemini_tts_project_id="test-project",
            gemini_tts_location="global",
        )

    @patch("app.services.gemini_tts_provider._credentials", return_value=("access-token", "test-project", "global"))
    def test_generate_speech_uses_vertex_generate_content_and_bearer_auth(self, credentials):
        audio = _wav_bytes()
        payload = {
            "candidates": [{"content": {"parts": [{"inlineData": {
                "mimeType": "audio/wav", "data": base64.b64encode(audio).decode("ascii")
            }}]}}],
            "usageMetadata": {
                "promptTokensDetails": [{"modality": "TEXT", "tokenCount": 12}],
                "candidatesTokensDetails": [{"modality": "AUDIO", "tokenCount": 25}],
            },
        }
        with patch("app.services.gemini_tts_provider.httpx.Client") as client_cls:
            client = MagicMock()
            client.post.return_value = _response(payload)
            client_cls.return_value.__enter__.return_value = client
            result = provider.generate_speech(self.settings, text="Привет!", voice="Kore", style="доброжелательно")
        args, kwargs = client.post.call_args
        self.assertEqual(args[0], "https://aiplatform.googleapis.com/v1/projects/test-project/locations/global/publishers/google/models/gemini-3.8-flash-lite-tts:generateContent")
        self.assertEqual(kwargs["headers"]["Authorization"], "Bearer access-token")
        self.assertNotIn("x-goog-api-key", kwargs["headers"])
        self.assertEqual(kwargs["json"]["generationConfig"]["responseModalities"], ["AUDIO"])
        self.assertEqual(kwargs["json"]["contents"][0]["parts"][0]["speechMetadata"]["style"], "доброжелательно")
        self.assertEqual(result["audio_bytes"], audio)
        self.assertEqual(result["usage"], {"input_text_tokens": 12, "output_audio_tokens": 25})
        credentials.assert_called_once()

    def test_eu_region_uses_eu_endpoint(self):
        self.assertIn("aiplatform.eu.rep.googleapis.com", provider._endpoint("p", "eu"))

    def test_invalid_text_fails_before_credentials_or_provider_call(self):
        with patch("app.services.gemini_tts_provider._credentials") as credentials:
            with self.assertRaises(HTTPException):
                provider.generate_speech(self.settings, text="   ")
            credentials.assert_not_called()

    def test_missing_vertex_configuration_fails_closed(self):
        with self.assertRaises(HTTPException) as exc:
            provider._credentials(Settings())
        self.assertEqual(exc.exception.status_code, 503)

    def test_missing_modality_usage_is_not_inferred_from_aggregate(self):
        self.assertIsNone(provider._usage({"usageMetadata": {"promptTokenCount": 3, "candidatesTokenCount": 7}}))

    @patch("app.services.gemini_tts_provider._credentials", return_value=("token", "p", "global"))
    def test_timeout_is_reported_as_ambiguous_without_retry(self, _credentials):
        with patch("app.services.gemini_tts_provider.httpx.Client") as client_cls:
            client = MagicMock()
            client.post.side_effect = httpx.TimeoutException("timed out")
            client_cls.return_value.__enter__.return_value = client
            with self.assertRaises(HTTPException) as exc:
                provider.generate_speech(self.settings, text="Привет")
        self.assertEqual(exc.exception.status_code, 504)
        self.assertEqual(client.post.call_count, 1)

    def test_non_wav_payload_is_rejected(self):
        payload = {"candidates": [{"content": {"parts": [{"inlineData": {
            "mimeType": "audio/wav", "data": base64.b64encode(b"not wav").decode("ascii")
        }}]}}]}
        with self.assertRaises(HTTPException):
            provider._validate_wav(provider._extract_audio(payload))


if __name__ == "__main__":
    unittest.main()
