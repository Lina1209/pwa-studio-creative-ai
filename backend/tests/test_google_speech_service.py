import io
import unittest
from types import SimpleNamespace

from fastapi import HTTPException

from app.services.google_speech_service import transcribe_wav


def _wav_bytes(duration_seconds=1):
    import wave
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(16000)
        wav.writeframes(b"\\x00\\x00" * 16000 * duration_seconds)
    return buffer.getvalue()


class GoogleSpeechSafetyTests(unittest.TestCase):
    def _settings(self, **changes):
        values = {
            "google_speech_enabled": False,
            "google_speech_paid_requests_enabled": False,
            "google_speech_service_account_json": None,
        }
        values.update(changes)
        return SimpleNamespace(**values)

    def test_paid_provider_is_disabled_by_default(self):
        with self.assertRaises(HTTPException) as caught:
            transcribe_wav(self._settings(), _wav_bytes(), "ru-RU")
        self.assertEqual(caught.exception.status_code, 503)

    def test_both_server_switches_are_required(self):
        settings = self._settings(google_speech_enabled=True)
        with self.assertRaises(HTTPException) as caught:
            transcribe_wav(settings, _wav_bytes(), "ru-RU")
        self.assertEqual(caught.exception.status_code, 503)

    def test_language_is_allowlisted_before_provider_call(self):
        settings = self._settings(
            google_speech_enabled=True,
            google_speech_paid_requests_enabled=True,
        )
        with self.assertRaises(HTTPException) as caught:
            transcribe_wav(settings, _wav_bytes(), "en-US")
        self.assertEqual(caught.exception.status_code, 422)

    def test_non_wav_payload_is_rejected(self):
        settings = self._settings(
            google_speech_enabled=True,
            google_speech_paid_requests_enabled=True,
        )
        with self.assertRaises(HTTPException) as caught:
            transcribe_wav(settings, b"not a wav", "ru-RU")
        self.assertEqual(caught.exception.status_code, 422)

    def test_oversized_payload_is_rejected(self):
        settings = self._settings(
            google_speech_enabled=True,
            google_speech_paid_requests_enabled=True,
        )
        with self.assertRaises(HTTPException) as caught:
            transcribe_wav(settings, b"x" * (10 * 1024 * 1024 + 1), "ru-RU")
        self.assertEqual(caught.exception.status_code, 413)

    def test_audio_longer_than_sixty_seconds_is_rejected(self):
        settings = self._settings(
            google_speech_enabled=True,
            google_speech_paid_requests_enabled=True,
        )
        with self.assertRaises(HTTPException) as caught:
            transcribe_wav(settings, _wav_bytes(61), "kk-KZ")
        self.assertEqual(caught.exception.status_code, 422)


if __name__ == "__main__":
    unittest.main()
