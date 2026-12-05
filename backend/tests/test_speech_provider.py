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
    def __init__(self, payload=None):
        self.status_code = 200
        self.payload = payload or {
            "usage": {
                "total_input_tokens": 10,
                "total_tool_use_tokens": 0,
                "total_output_tokens": 250,
                "total_thought_tokens": 0,
                "output_tokens_by_modality": [{"modality": "audio", "tokens": 250}],
            },
            "steps": [{
                "type": "model_output",
                "content": [{
                    "type": "audio",
                    "mime_type": "audio/wav",
                    "data": base64.b64encode(_VALID_WAV).decode("ascii"),
                }],
            }],
        }

    def raise_for_status(self):
        return None

    def json(self):
        return self.payload


class _Client:
    last_request = None

    def __init__(self, *args, **kwargs):
        self.response = _Response()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def post(self, url, *, headers, json):
        type(self).last_request = (url, headers, json)
        return self.response


class SpeechProviderTests(unittest.TestCase):
    def test_extracts_audio_from_raw_interactions_steps(self):
        audio, mime = _audio_part(_Response().json())
        self.assertEqual(audio, _VALID_WAV)
        self.assertEqual(mime, "audio/wav")

    def test_extracts_sdk_style_output_audio_fallback(self):
        payload = {
            "output_audio": {
                "mime_type": "audio/wav",
                "data": base64.b64encode(_VALID_WAV).decode("ascii"),
            }
        }
        audio, mime = _audio_part(payload)
        self.assertEqual(audio, _VALID_WAV)
        self.assertEqual(mime, "audio/wav")

    def test_rejects_missing_audio(self):
        with self.assertRaises(SpeechProviderError):
            _audio_part({"steps": [{"type": "model_output", "content": [{"type": "text"}]}]})

    def test_rejects_non_wav_audio(self):
        payload = {
            "steps": [{
                "type": "model_output",
                "content": [{
                    "type": "audio", "mime_type": "audio/l16",
                    "data": base64.b64encode(_VALID_WAV).decode("ascii"),
                }],
            }]
        }
        with self.assertRaises(SpeechProviderError):
            _audio_part(payload)

    def test_rejects_invalid_wav_container(self):
        payload = {
            "steps": [{
                "type": "model_output",
                "content": [{
                    "type": "audio", "mime_type": "audio/wav",
                    "data": base64.b64encode(b"not a wav").decode("ascii"),
                }],
            }]
        }
        with self.assertRaises(SpeechProviderError):
            _audio_part(payload)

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
    def test_builds_documented_russian_interactions_tts_request(self):
        settings = Settings(gemini_api_key="test-only", gemini_tts_model="gemini-3.8-flash-tts")
        result = generate_gemini_speech(
            settings, "Привет, я Кати!", voice="Kore",
            style="warm, friendly Russian narration", language_code="ru-RU",
        )
        self.assertEqual(result.content, _VALID_WAV)
        self.assertEqual(result.mime_type, "audio/wav")
        self.assertEqual(result.model, "gemini-3.8-flash-tts")
        self.assertEqual(result.usage["output_tokens_by_modality"][0]["tokens"], 250)

        url, headers, body = _Client.last_request
        self.assertEqual(url, "https://generativelanguage.googleapis.com/v1beta/interactions")
        self.assertEqual(headers["x-goog-api-key"], "test-only")
        self.assertEqual(body["model"], "gemini-3.8-flash-tts")
        self.assertEqual(body["input"][0]["type"], "user_input")
        text_part = body["input"][0]["content"][0]
        self.assertEqual(text_part["text"], "Привет, я Кати!")
        self.assertEqual(text_part["annotations"], [{
            "type": "speech_metadata", "style": "warm, friendly Russian narration",
        }])
        self.assertEqual(body["response_format"], {"type": "audio"})
        self.assertEqual(body["generation_config"]["speech_config"], [{"voice": "Kore"}])
        self.assertNotIn("language_code", body)
        self.assertNotIn("speechMetadata", body)

    @patch("app.services.speech_provider.httpx.Client", _Client)
    def test_empty_style_omits_annotation_and_invalid_language_is_rejected(self):
        settings = Settings(gemini_api_key="test-only")
        generate_gemini_speech(settings, "Здравствуйте!", style="")
        _, _, body = _Client.last_request
        self.assertNotIn("annotations", body["input"][0]["content"][0])
        with self.assertRaises(ValueError):
            generate_gemini_speech(settings, "Здравствуйте!", language_code="not-a-language")


if __name__ == "__main__":
    unittest.main()
