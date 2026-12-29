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
    return httpx.Response(
        status,
        json=payload,
        request=httpx.Request("POST", "https://example.test"),
    )


class GeminiTTSProviderTests(unittest.TestCase):
    def test_generate_speech_uses_generate_content_and_server_key(self):
        audio = _wav_bytes()
        payload = {
            "candidates": [{
                "content": {"parts": [{
                    "inlineData": {
                        "mimeType": "audio/wav",
                        "data": base64.b64encode(audio).decode("ascii"),
                    }
                }]}
            }],
            "usageMetadata": {
                "promptTokensDetails": [{"modality": "TEXT", "tokenCount": 12}],
                "candidatesTokensDetails": [{"modality": "AUDIO", "tokenCount": 25}],
            },
        }
        settings = Settings(gemini_api_key="server-secret")
        response = _response(payload)
        with patch("app.services.gemini_tts_provider.httpx.Client") as client_cls:
            client = MagicMock()
            client.post.return_value = response
            client_cls.return_value.__enter__.return_value = client
            result = provider.generate_speech(
                settings, text="Привет!", voice="Kore", style="доброжелательно"
            )
        args, kwargs = client.post.call_args
        self.assertTrue(args[0].endswith("/gemini-3.8-flash-lite-tts:generateContent"))
        self.assertEqual(kwargs["headers"]["x-goog-api-key"], "server-secret")
        self.assertEqual(kwargs["json"]["generationConfig"]["responseModalities"], ["AUDIO"])
        self.assertEqual(
            kwargs["json"]["contents"][0]["parts"][0]["speechMetadata"]["style"],
            "доброжелательно",
        )
        self.assertEqual(result["audio_bytes"], audio)
        self.assertEqual(
            result["usage"],
            {"input_text_tokens": 12, "output_audio_tokens": 25},
        )

    def test_invalid_text_fails_before_provider_call(self):
        with patch("app.services.gemini_tts_provider.httpx.Client") as client:
            with self.assertRaises(HTTPException):
                provider.generate_speech(Settings(gemini_api_key="x"), text="   ")
            client.assert_not_called()

    def test_missing_key_fails_closed(self):
        with self.assertRaises(HTTPException) as exc:
            provider.generate_speech(Settings(), text="Привет")
        self.assertEqual(exc.exception.status_code, 503)

    def test_missing_modality_usage_is_not_inferred_from_aggregate(self):
        self.assertIsNone(
            provider._usage({
                "usageMetadata": {
                    "promptTokenCount": 3,
                    "candidatesTokenCount": 7,
                }
            })
        )

    def test_timeout_is_reported_as_ambiguous_without_retry(self):
        with patch("app.services.gemini_tts_provider.httpx.Client") as client_cls:
            client = MagicMock()
            client.post.side_effect = httpx.TimeoutException("timed out")
            client_cls.return_value.__enter__.return_value = client
            with self.assertRaises(HTTPException) as exc:
                provider.generate_speech(Settings(gemini_api_key="x"), text="Привет")
        self.assertEqual(exc.exception.status_code, 504)
        self.assertEqual(client.post.call_count, 1)

    def test_non_wav_payload_is_rejected(self):
        payload = {
            "candidates": [{
                "content": {"parts": [{
                    "inlineData": {
                        "mimeType": "audio/wav",
                        "data": base64.b64encode(b"not wav").decode("ascii"),
                    }
                }]}
            }]
        }
        with self.assertRaises(HTTPException):
            provider._validate_wav(provider._extract_audio(payload))


if __name__ == "__main__":
    unittest.main()
