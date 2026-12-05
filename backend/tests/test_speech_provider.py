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


_VALID_WAV = b"RIFF" + b"0" * 4 + b"WAVE" + b"0" * 36


class _Response:
    status_code = 200

    def raise_for_status(self):
        return None

    def json(self):
        return {
            "candidates": [{
                "content": {
                    "parts": [{
                        "inlineData": {
                            "mimeType": "audio/wav",
                            "data": base64.b64encode(_VALID_WAV).decode("ascii"),
                        }
                    }]
                }
            }]
        }


class _Client:
    def __init__(self, *args, **kwargs):
        self.request = None

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def post(self, url, *, headers, json):
        self.request = (url, headers, json)
        return _Response()


class SpeechProviderTests(unittest.TestCase):
    def test_extracts_wav_audio(self):
        audio, mime = _audio_part(_Response().json())
        self.assertEqual(audio, _VALID_WAV)
        self.assertEqual(mime, "audio/wav")

    def test_rejects_missing_audio(self):
        with self.assertRaises(SpeechProviderError):
            _audio_part({"candidates": [{"content": {"parts": [{"text": "no audio"}]}}]})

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
    def test_builds_russian_tts_request_and_returns_audio(self):
        settings = Settings(gemini_api_key="test-only", gemini_tts_model="gemini-3.8-flash-tts")
        result = generate_gemini_speech(settings, "Привет, я Кати!")
        self.assertEqual(result.content, b"RIFF-test-audio")
        self.assertEqual(result.mime_type, "audio/wav")
        self.assertEqual(result.model, "gemini-3.8-flash-tts")


if __name__ == "__main__":
    unittest.main()
