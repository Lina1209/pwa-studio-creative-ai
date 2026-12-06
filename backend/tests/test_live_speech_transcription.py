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
from app.services.speech_service import SpeechProviderError, SpeechProviderRateLimitError
from app.services.speech_quota import (
    SpeechQuotaDuplicate,
    SpeechQuotaExceeded,
    SpeechQuotaUnavailable,
)


USER = StudioUser(
    user_id="123e4567-e89b-12d3-a456-426614174000",
    email="creator@example.com",
    role="creator",
)


class LiveSpeechTranscriptionTests(unittest.TestCase):
    def setUp(self):
        self.original = {
            "app_env": main.settings.app_env,
            "stt_live_enabled": main.settings.stt_live_enabled,
            "stt_provider": main.settings.stt_provider,
            "deepgram_api_key": main.settings.deepgram_api_key,
            "stt_max_audio_bytes": main.settings.stt_max_audio_bytes,
            "stt_max_audio_seconds": main.settings.stt_max_audio_seconds,
            "supabase_service_role_key": main.settings.supabase_service_role_key,
            "redis_url": main.settings.redis_url,
        }
        main.settings.app_env = "test"
        main.settings.stt_live_enabled = True
        main.settings.stt_provider = "deepgram"
        main.settings.deepgram_api_key = "test-only-key"
        main.settings.stt_max_audio_bytes = 64
        main.settings.stt_max_audio_seconds = 30
        main.settings.supabase_service_role_key = None
        main.settings.redis_url = "rediss://test-only"
        self.reserve = patch("app.api.speech.reserve_stt_request", new_callable=AsyncMock, return_value="test-lock-token")
        self.reserve_mock = self.reserve.start()
        self.addCleanup(self.reserve.stop)
        self.release = patch("app.api.speech.release_stt_request", new_callable=AsyncMock)
        self.release_mock = self.release.start()
        self.addCleanup(self.release.stop)
        main.app.dependency_overrides[main.get_current_user] = lambda: USER
        self.media_probe = patch(
            "app.api.speech.validate_audio_duration",
            new_callable=AsyncMock,
            return_value=2.0,
        )
        self.media_probe_mock = self.media_probe.start()
        self.addCleanup(self.media_probe.stop)
        self.provider = patch(
            "app.api.speech.transcribe_with_deepgram",
            new_callable=AsyncMock,
            return_value="Привет, Кати!",
        )
        self.provider_mock = self.provider.start()
        self.addCleanup(self.provider.stop)
        self.client = TestClient(main.app)
        self.addCleanup(self.client.close)

    def tearDown(self):
        main.app.dependency_overrides.clear()
        for key, value in self.original.items():
            setattr(main.settings, key, value)

    def test_live_endpoint_requires_explicit_external_provider_consent(self):
        response = self.client.post(
            "/api/speech/transcriptions/live",
            content=b"short-audio",
            headers={
                "Content-Type": "audio/webm;codecs=opus",
                "X-Audio-Duration-Ms": "2000",
            },
        )
        self.assertEqual(response.status_code, 400)
        self.provider_mock.assert_not_awaited()

    def test_live_endpoint_returns_transcript_only_after_explicit_consent(self):
        response = self.client.post(
            "/api/speech/transcriptions/live",
            content=b"short-audio",
            headers={
                "Content-Type": "audio/webm;codecs=opus",
                "X-Audio-Duration-Ms": "2000",
                "X-External-STT-Consent": "true",
            },
        )
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["mode"], "live")
        self.assertEqual(payload["provider"], "deepgram")
        self.assertEqual(payload["transcript"], "Привет, Кати!")
        self.assertEqual(payload["bytes_received"], 11)
        self.assertEqual(payload["duration_seconds"], 2.0)
        self.media_probe_mock.assert_awaited_once()
        self.assertNotIn("audio", payload)
        self.provider_mock.assert_awaited_once()
        self.reserve_mock.assert_awaited_once_with(main.settings, USER.user_id, payload["request_id"])
        self.release_mock.assert_awaited_once_with(main.settings, USER.user_id, "test-lock-token")

    def test_shared_quota_unavailable_fails_closed_before_provider(self):
        self.reserve_mock.side_effect = SpeechQuotaUnavailable("private Redis detail")
        response = self.client.post("/api/speech/transcriptions/live", content=b"short-audio",
            headers={"Content-Type": "audio/webm", "X-External-STT-Consent": "true"})
        self.assertEqual(response.status_code, 503)
        self.assertNotIn("private Redis detail", response.text)
        self.provider_mock.assert_not_awaited()

    def test_shared_quota_limit_rejects_before_provider(self):
        self.reserve_mock.side_effect = SpeechQuotaExceeded("private quota detail")
        response = self.client.post("/api/speech/transcriptions/live", content=b"short-audio",
            headers={"Content-Type": "audio/webm", "X-External-STT-Consent": "true"})
        self.assertEqual(response.status_code, 429)
        self.assertNotIn("private quota detail", response.text)
        self.provider_mock.assert_not_awaited()

    def test_duplicate_idempotency_key_is_rejected(self):
        self.reserve_mock.side_effect = SpeechQuotaDuplicate("private duplicate detail")
        response = self.client.post("/api/speech/transcriptions/live", content=b"short-audio",
            headers={"Content-Type": "audio/webm", "X-External-STT-Consent": "true",
                     "Idempotency-Key": "123e4567-e89b-12d3-a456-426614174099"})
        self.assertEqual(response.status_code, 409)
        self.assertNotIn("private duplicate detail", response.text)
        self.provider_mock.assert_not_awaited()

    def test_invalid_idempotency_key_is_rejected(self):
        response = self.client.post("/api/speech/transcriptions/live", content=b"short-audio",
            headers={"Content-Type": "audio/webm", "X-External-STT-Consent": "true",
                     "Idempotency-Key": "not-a-uuid"})
        self.assertEqual(response.status_code, 400)
        self.reserve_mock.assert_not_awaited()
        self.provider_mock.assert_not_awaited()

    def test_live_endpoint_is_disabled_outside_test_environment(self):
        main.settings.app_env = "production"
        response = self.client.post(
            "/api/speech/transcriptions/live",
            content=b"short-audio",
            headers={
                "Content-Type": "audio/webm",
                "X-Audio-Duration-Ms": "2000",
                "X-External-STT-Consent": "true",
            },
        )
        self.assertEqual(response.status_code, 503)
        self.provider_mock.assert_not_awaited()

    def test_live_endpoint_is_disabled_without_provider_key(self):
        main.settings.deepgram_api_key = None
        response = self.client.post(
            "/api/speech/transcriptions/live",
            content=b"short-audio",
            headers={
                "Content-Type": "audio/webm",
                "X-Audio-Duration-Ms": "2000",
                "X-External-STT-Consent": "true",
            },
        )
        self.assertEqual(response.status_code, 503)
        self.provider_mock.assert_not_awaited()

    def test_provider_rate_limit_is_returned_as_429_without_upstream_details(self):
        self.provider_mock.side_effect = SpeechProviderRateLimitError("private upstream detail")
        response = self.client.post(
            "/api/speech/transcriptions/live",
            content=b"short-audio",
            headers={
                "Content-Type": "audio/webm",
                "X-Audio-Duration-Ms": "2000",
                "X-External-STT-Consent": "true",
            },
        )
        self.assertEqual(response.status_code, 429)
        self.assertNotIn("private upstream detail", response.text)
        self.provider_mock.assert_awaited_once()

    def test_provider_failure_is_returned_as_502_without_upstream_details(self):
        self.provider_mock.side_effect = SpeechProviderError("private upstream detail")
        response = self.client.post(
            "/api/speech/transcriptions/live",
            content=b"short-audio",
            headers={
                "Content-Type": "audio/webm",
                "X-Audio-Duration-Ms": "2000",
                "X-External-STT-Consent": "true",
            },
        )
        self.assertEqual(response.status_code, 502)
        self.assertNotIn("private upstream detail", response.text)
        self.provider_mock.assert_awaited_once()

    def test_live_endpoint_rejects_audio_over_configured_size_limit(self):
        response = self.client.post(
            "/api/speech/transcriptions/live",
            content=b"x" * 65,
            headers={
                "Content-Type": "audio/webm",
                "X-Audio-Duration-Ms": "2000",
                "X-External-STT-Consent": "true",
            },
        )
        self.assertEqual(response.status_code, 413)
        self.provider_mock.assert_not_awaited()


if __name__ == "__main__":
    unittest.main()
