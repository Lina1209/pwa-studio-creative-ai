import sys
import types
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

# The route tests do not call the LLM; stub its optional runtime package so CI
# can keep using the backend's lightweight auth-test dependency set.
if "litellm" not in sys.modules:
    litellm_stub = types.ModuleType("litellm")
    litellm_stub.completion = lambda **kwargs: None
    sys.modules["litellm"] = litellm_stub

from app import main
from app.services.auth import StudioUser


USER = StudioUser(
    user_id="123e4567-e89b-12d3-a456-426614174000",
    email="creator@example.com",
    role="creator",
)


class MockSpeechTranscriptionTests(unittest.TestCase):
    def setUp(self):
        self.original = {
            "app_env": main.settings.app_env,
            "stt_mock_enabled": main.settings.stt_mock_enabled,
            "stt_max_audio_bytes": main.settings.stt_max_audio_bytes,
            "stt_max_audio_seconds": main.settings.stt_max_audio_seconds,
        }
        main.settings.app_env = "test"
        main.settings.stt_mock_enabled = True
        main.settings.stt_max_audio_bytes = 8
        main.settings.stt_max_audio_seconds = 30
        main.app.dependency_overrides[main.get_current_user] = lambda: USER
        self.suspension = patch.object(main, "ensure_user_not_suspended")
        self.suspension.start()
        self.addCleanup(self.suspension.stop)
        self.client = TestClient(main.app)
        self.addCleanup(self.client.close)

    def tearDown(self):
        main.app.dependency_overrides.clear()
        for key, value in self.original.items():
            setattr(main.settings, key, value)

    def test_mock_endpoint_accepts_small_audio_without_returning_audio_or_transcript(self):
        response = self.client.post(
            "/api/speech/transcriptions",
            content=b"fake-audio",
            headers={"Content-Type": "audio/webm"},
        )
        # The configured limit is intentionally eight bytes.
        self.assertEqual(response.status_code, 413)

        main.settings.stt_max_audio_bytes = 32
        response = self.client.post(
            "/api/speech/transcriptions",
            content=b"fake-audio",
            headers={"Content-Type": "audio/webm"},
        )
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["mode"], "mock")
        self.assertEqual(payload["bytes_received"], 10)
        self.assertIsNone(payload["transcript"])
        self.assertNotIn("audio", payload)
        self.assertIn("request_id", payload)

    def test_unsupported_content_type_is_rejected(self):
        response = self.client.post(
            "/api/speech/transcriptions",
            content=b"audio",
            headers={"Content-Type": "application/octet-stream"},
        )
        self.assertEqual(response.status_code, 415)

    def test_declared_oversized_content_length_is_rejected(self):
        response = self.client.post(
            "/api/speech/transcriptions",
            content=b"123456789",
            headers={"Content-Type": "audio/webm", "Content-Length": "999"},
        )
        self.assertEqual(response.status_code, 413)

    def test_mock_mode_is_disabled_outside_test_environment(self):
        main.settings.app_env = "production"
        response = self.client.post(
            "/api/speech/transcriptions",
            content=b"audio",
            headers={"Content-Type": "audio/webm"},
        )
        self.assertEqual(response.status_code, 503)

    def test_mock_flag_must_be_enabled(self):
        main.settings.stt_mock_enabled = False
        response = self.client.post(
            "/api/speech/transcriptions",
            content=b"audio",
            headers={"Content-Type": "audio/webm"},
        )
        self.assertEqual(response.status_code, 503)

    def test_duration_hint_above_limit_is_rejected(self):
        response = self.client.post(
            "/api/speech/transcriptions",
            content=b"audio",
            headers={"Content-Type": "audio/webm", "X-Audio-Duration-Ms": "30001"},
        )
        self.assertEqual(response.status_code, 400)


if __name__ == "__main__":
    unittest.main()
