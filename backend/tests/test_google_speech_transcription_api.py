import io
import unittest
from unittest.mock import patch
import wave

from fastapi.testclient import TestClient

from app import main
from app.services.auth import StudioUser, get_current_user


def _wav_bytes():
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(16000)
        wav.writeframes(b"\\x00\\x00" * 1600)
    return buffer.getvalue()


class GoogleSpeechTranscriptionApiTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(main.app)
        self.rate_limit_patch = patch.object(main, "consume_google_speech_rate_limit")
        self.rate_limit_patch.start()
        self.enabled_patch = patch.object(main, "ensure_google_speech_enabled")
        self.enabled_patch.start()
        self.addCleanup(self.enabled_patch.stop)
        self.reserve_patch = patch.object(main, "reserve_google_speech_request", return_value={
            "quote_id": "55555555-5555-4555-8555-555555555555",
            "estimated_cost_usd": "0.000040", "reserved_usd": "0.000050",
            "owner_credit_exempt": False, "billed_channel_seconds": 2,
        })
        self.reserve_patch.start()
        self.addCleanup(self.reserve_patch.stop)
        self.settle_patch = patch.object(main, "settle_google_speech_request")
        self.settle_patch.start()
        self.addCleanup(self.settle_patch.stop)
        self.addCleanup(self.rate_limit_patch.stop)
        self.addCleanup(self.client.close)
        self.addCleanup(main.app.dependency_overrides.clear)
        main.app.dependency_overrides[get_current_user] = lambda: StudioUser(
            user_id="aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
            email="member@example.invalid",
            role="member",
        )

    def test_transcription_requires_explicit_provider_consent(self):
        with patch.object(main, "ensure_user_not_suspended"), \
             patch.object(main, "require_paid_operation") as finance, \
             patch.object(main, "transcribe_wav") as transcribe:
            response = self.client.post(
                "/api/audio/transcribe",
                data={"language_code": "ru-RU", "confirm_provider_charge": "false"},
                files={"file": ("sample.wav", _wav_bytes(), "audio/wav")},
            )
        self.assertEqual(response.status_code, 400)
        finance.assert_not_called()
        transcribe.assert_not_called()

    def test_transcription_checks_owner_financial_switch_before_provider(self):
        with patch.object(main, "ensure_user_not_suspended"), \
             patch.object(main, "require_paid_operation", side_effect=main.HTTPException(
                 status_code=503, detail="paid provider disabled"
             )) as finance, \
             patch.object(main, "transcribe_wav") as transcribe:
            response = self.client.post(
                "/api/audio/transcribe",
                data={"language_code": "ru-RU", "confirm_provider_charge": "true"},
                files={"file": ("sample.wav", _wav_bytes(), "audio/wav")},
            )
        self.assertEqual(response.status_code, 503)
        finance.assert_called_once_with(main.settings, "google_speech")
        transcribe.assert_not_called()

    def test_success_path_requires_consent_and_finance_gate(self):
        expected = {"transcript": "Привет", "language": "ru-RU", "provider": "google-cloud-speech"}
        with patch.object(main, "ensure_user_not_suspended"), \
             patch.object(main, "require_paid_operation") as finance, \
             patch.object(main, "transcribe_wav", return_value=expected) as transcribe:
            response = self.client.post(
                "/api/audio/transcribe",
                data={"language_code": "ru-RU", "confirm_provider_charge": "true"},
                files={"file": ("sample.wav", _wav_bytes(), "audio/wav")},
            )
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json(), expected)
        finance.assert_called_once_with(main.settings, "google_speech")
        main.reserve_google_speech_request.assert_called_once()
        main.settle_google_speech_request.assert_called_once_with(
            main.settings, main.reserve_google_speech_request.return_value, succeeded=True
        )
        transcribe.assert_called_once()


    def test_provider_budget_reservation_failure_prevents_google_call(self):
        with patch.object(main, "ensure_user_not_suspended"), \\
             patch.object(main, "require_paid_operation"), \\
             patch.object(main, "reserve_google_speech_request", side_effect=main.HTTPException(
                 status_code=429, detail="provider budget exceeded"
             )) as reserve, \\
             patch.object(main, "transcribe_wav") as transcribe:
            response = self.client.post(
                "/api/audio/transcribe",
                data={"language_code": "ru-RU", "confirm_provider_charge": "true"},
                files={"file": ("sample.wav", _wav_bytes(), "audio/wav")},
            )
        self.assertEqual(response.status_code, 429)
        reserve.assert_called_once()
        transcribe.assert_not_called()

    def test_non_wav_upload_is_rejected_before_financial_gate(self):
        with patch.object(main, "ensure_user_not_suspended"), \
             patch.object(main, "require_paid_operation") as finance, \
             patch.object(main, "transcribe_wav") as transcribe:
            response = self.client.post(
                "/api/audio/transcribe",
                data={"language_code": "ru-RU", "confirm_provider_charge": "true"},
                files={"file": ("sample.mp3", b"fake mp3", "audio/mpeg")},
            )
        self.assertEqual(response.status_code, 415)
        finance.assert_not_called()
        transcribe.assert_not_called()


if __name__ == "__main__":
    unittest.main()
