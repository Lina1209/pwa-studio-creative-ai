"""Provider adapter classification for ambiguous submission outcomes.

All HTTP behavior is mocked; these tests never contact or charge a live provider.
"""
import unittest
from unittest.mock import patch

import httpx

from app.core.config import Settings
from app.services.image_provider import (
    ImageProviderError,
    ImageSubmissionUncertainError,
    generate_gemini_image,
)
from app.services.speech_provider import (
    SpeechProviderError,
    SpeechSubmissionUncertainError,
    generate_gemini_speech,
)


class _Client:
    def __init__(self, response=None, error=None, **kwargs):
        self.response = response
        self.error = error

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def post(self, url, **kwargs):
        if self.error:
            raise self.error
        return self.response


def _response(status, payload=None, raw=None):
    request = httpx.Request("POST", "https://provider.invalid/submit")
    if raw is not None:
        return httpx.Response(status, content=raw, request=request)
    return httpx.Response(status, json=payload or {}, request=request)


class ProviderSubmissionClassificationTests(unittest.TestCase):
    def _image(self, response=None, error=None):
        with patch("app.services.image_provider.httpx.Client",
                   side_effect=lambda *a, **kw: _Client(response, error, **kw)):
            return generate_gemini_image(
                Settings(gemini_api_key="test-only"),
                "A sufficiently long fictional studio image prompt.",
                aspect_ratio="1:1", image_size="1K",
            )

    def _speech(self, response=None, error=None):
        with patch("app.services.speech_provider.httpx.Client",
                   side_effect=lambda *a, **kw: _Client(response, error, **kw)):
            return generate_gemini_speech(
                Settings(gemini_api_key="test-only"),
                "Привет, я Кати.",
            )

    def test_image_4xx_is_definitive_rejection(self):
        with self.assertRaises(ImageProviderError) as caught:
            self._image(response=_response(400, {"error": {"message": "bad request"}}))
        self.assertNotIsInstance(caught.exception, ImageSubmissionUncertainError)

    def test_image_5xx_is_uncertain(self):
        with self.assertRaises(ImageSubmissionUncertainError):
            self._image(response=_response(503, {"error": {"message": "unavailable"}}))

    def test_image_transport_timeout_is_uncertain(self):
        with self.assertRaises(ImageSubmissionUncertainError):
            self._image(error=httpx.ReadTimeout("response timed out"))

    def test_image_malformed_json_is_uncertain(self):
        with self.assertRaises(ImageSubmissionUncertainError):
            self._image(response=_response(200, raw=b"{not-json"))

    def test_image_success_without_usable_image_is_uncertain(self):
        with self.assertRaises(ImageSubmissionUncertainError):
            self._image(response=_response(200, {"candidates": []}))

    def test_speech_4xx_is_definitive_rejection(self):
        with self.assertRaises(SpeechProviderError) as caught:
            self._speech(response=_response(400, {"error": {"message": "bad request"}}))
        self.assertNotIsInstance(caught.exception, SpeechSubmissionUncertainError)

    def test_speech_5xx_is_uncertain(self):
        with self.assertRaises(SpeechSubmissionUncertainError):
            self._speech(response=_response(503, {"error": {"message": "unavailable"}}))

    def test_speech_transport_timeout_is_uncertain(self):
        with self.assertRaises(SpeechSubmissionUncertainError):
            self._speech(error=httpx.ReadTimeout("response timed out"))

    def test_speech_malformed_json_is_uncertain(self):
        with self.assertRaises(SpeechSubmissionUncertainError):
            self._speech(response=_response(200, raw=b"{not-json"))

    def test_speech_success_without_usable_audio_is_uncertain(self):
        with self.assertRaises(SpeechSubmissionUncertainError):
            self._speech(response=_response(200, {"steps": []}))


if __name__ == "__main__":
    unittest.main()
