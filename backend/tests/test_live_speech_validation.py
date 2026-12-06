"""Negative-path tests for the isolated live STT route.

These tests never contact Deepgram: the provider function is mocked and every
request is rejected before it can be called.
"""
import sys
import types
import unittest
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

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


class LiveSpeechValidationTests(unittest.TestCase):
    def setUp(self):
        self.original = {
            "app_env": main.settings.app_env,
            "stt_live_enabled": main.settings.stt_live_enabled,
            "stt_provider": main.settings.stt_provider,
            "deepgram_api_key": main.settings.deepgram_api_key,
            "stt_max_audio_bytes": main.settings.stt_max_audio_bytes,
            "stt_max_audio_seconds": main.settings.stt_max_audio_seconds,
            "supabase_service_role_key": main.settings.supabase_service_role_key,
        }
        main.settings.app_env = "test"
        main.settings.stt_live_enabled = True
        main.settings.stt_provider = "deepgram"
        main.settings.deepgram_api_key = "test-only-placeholder"
        main.settings.stt_max_audio_bytes = 64
        main.settings.stt_max_audio_seconds = 30
        main.settings.supabase_service_role_key = None
        main.app.dependency_overrides[main.get_current_user] = lambda: USER
        self.media_probe = patch(
            "app.api.speech.validate_audio_duration",
            new_callable=AsyncMock,
            return_value=2.0,
        )
        self.media_probe_mock = self.media_probe.start()
        self.addCleanup(self.media_probe.stop)
        self.reserve = patch(
            "app.api.speech.reserve_stt_request",
            new_callable=AsyncMock,
            return_value="test-lock-token",
        )
        self.reserve_mock = self.reserve.start()
        self.addCleanup(self.reserve.stop)
        self.release = patch(
            "app.api.speech.release_stt_request", new_callable=AsyncMock
        )
        self.release_mock = self.release.start()
        self.addCleanup(self.release.stop)
        self.provider = patch(
            "app.api.speech.transcribe_with_deepgram",
            new_callable=AsyncMock,
            return_value="should never be called",
        )
        self.provider_mock = self.provider.start()
        self.addCleanup(self.provider.stop)
        self.client = TestClient(main.app)
        self.addCleanup(self.client.close)

    def tearDown(self):
        main.app.dependency_overrides.clear()
        for key, value in self.original.items():
            setattr(main.settings, key, value)

    def post(self, audio=b"audio", content_type="audio/webm", duration="2000", extra=None):
        headers = {"Content-Type": content_type, "X-External-STT-Consent": "true"}
        if duration is not None:
            headers["X-Audio-Duration-Ms"] = duration
        if extra:
            headers.update(extra)
        return self.client.post(
            "/api/speech/transcriptions/live",
            content=audio,
            headers=headers,
        )

    def assert_rejected_before_provider(self, response, expected_status):
        self.assertEqual(response.status_code, expected_status)
        self.provider_mock.assert_not_awaited()

    def test_rejects_unsupported_audio_mime(self):
        self.assert_rejected_before_provider(
            self.post(content_type="application/octet-stream"), 415
        )

    def test_untrusted_client_duration_hint_is_ignored(self):
        response = self.post(duration="not-a-real-duration")
        self.assertEqual(response.status_code, 200)
        self.media_probe_mock.assert_awaited_once()
        self.provider_mock.assert_awaited_once()
        request_id = response.json()["request_id"]
        self.reserve_mock.assert_awaited_once_with(main.settings, USER.user_id, request_id)
        self.release_mock.assert_awaited_once_with(main.settings, USER.user_id, "test-lock-token")

    def test_rejects_empty_audio_body(self):
        self.assert_rejected_before_provider(self.post(audio=b""), 400)

    def test_rejects_declared_oversized_body(self):
        self.assert_rejected_before_provider(
            self.post(extra={"Content-Length": "999"}), 413
        )

    def test_rejects_streamed_oversized_body(self):
        self.assert_rejected_before_provider(self.post(audio=b"x" * 65), 413)


if __name__ == "__main__":
    unittest.main()
