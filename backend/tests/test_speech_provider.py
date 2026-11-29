import base64
import unittest
from unittest.mock import patch

from app.core.config import Settings
from app.services.speech_provider import (
    SpeechProviderNotConfigured,
    SpeechProviderError,
    _audio_part,
    generate_gemini_speech,
)


class _Response:
    status_code = 200

    def raise_for_status(self):
        return None

    def json(self):
        return {
            "steps": [{
                "type": "model_output",
                "content": [{
                    "type": "audio",
                    "data": base64.b64encode(b"RIFF-test-audio").decode("ascii"),
                }],
            }]
        }


class _Client:
    last_request = None

    def __init__(self, *args, **kwargs):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def post(self, url, *, headers, json):
        type(self).last_request = (url, headers, json)
        return _Response()


class SpeechProviderTests(unittest.TestCase):
    def setUp(self):
        _Client.last_request = None

    def test_extracts_wav_audio_from_interactions_response(self):
        audio, mime = _audio_part(_Response().json())
        self.assertEqual(audio, b"RIFF-test-audio")
        self.assertEqual(mime, "audio/wav")

    def test_extracts_audio_from_documented_output_audio_field(self):
        payload = {
            "output_audio": {
                "data": base64.b64encode(b"RIFF-direct-audio").decode("ascii"),
                "mime_type": "audio/wav",
            }
        }
        audio, mime = _audio_part(payload)
        self.assertEqual(audio, b"RIFF-direct-audio")
        self.assertEqual(mime, "audio/wav")

    def test_rejects_missing_audio(self):
        with self.assertRaises(SpeechProviderError):
            _audio_part({"steps": [{"type": "model_output", "content": [{"type": "text", "text": "no audio"}]}]})

    def test_rejects_invalid_base64(self):
        with self.assertRaises(SpeechProviderError):
            _audio_part({"steps": [{"content": [{"type": "audio", "data": "not-base64!"}]}]})

    def test_requires_server_key(self):
        with self.assertRaises(SpeechProviderNotConfigured):
            generate_gemini_speech(Settings(), "Привет!")

    def test_rejects_empty_and_oversized_transcripts(self):
        settings = Settings(gemini_api_key="test-only")
        with self.assertRaises(ValueError):
            generate_gemini_speech(settings, "  ")
        with self.assertRaises(ValueError):
            generate_gemini_speech(settings, "я" * 6001)

    @patch("app.services.speech_provider.httpx.Client", _Client)
    def test_builds_interactions_api_request_and_returns_audio(self):
        settings = Settings(gemini_api_key="test-only", gemini_tts_model="gemini-3.8-flash-tts")
        result = generate_gemini_speech(
            settings, "Привет, я Кати!", voice="Kore",
            style="warm and conversational", language_code="ru-RU",
        )
        self.assertEqual(result.content, b"RIFF-test-audio")
        self.assertEqual(result.mime_type, "audio/wav")
        self.assertEqual(result.model, "gemini-3.8-flash-tts")

        url, headers, body = _Client.last_request
        self.assertEqual(url, "https://generativelanguage.googleapis.com/v1beta/interactions")
        self.assertEqual(headers["x-goog-api-key"], "test-only")
        self.assertEqual(body["model"], "gemini-3.8-flash-tts")
        self.assertEqual(body["response_format"], {"type": "audio", "mime_type": "audio/wav", "sample_rate": 24000})
        self.assertEqual(body["generation_config"]["speech_config"], [{"voice": "Kore"}])
        text_part = body["input"][0]["content"][0]
        self.assertEqual(text_part["text"], "Привет, я Кати!")
        self.assertEqual(text_part["annotations"][0]["type"], "speech_metadata")
        self.assertEqual(text_part["annotations"][0]["style"], "warm and conversational")

    def test_rejects_unsupported_model(self):
        settings = Settings(gemini_api_key="test-only", gemini_tts_model="not-a-tts-model")
        with self.assertRaises(SpeechProviderError):
            generate_gemini_speech(settings, "Привет!")


if __name__ == "__main__":
    unittest.main()
