import unittest
from types import SimpleNamespace
from unittest.mock import patch

from fastapi import HTTPException

from app.services import character_speech_context


class CharacterSpeechContextTests(unittest.TestCase):
    def setUp(self):
        self.settings = SimpleNamespace()

    def test_no_character_preserves_explicit_speech_settings(self):
        result = character_speech_context.resolve_character_speech_settings(
            self.settings, "owner-a", None,
            fallback_voice="Kore", fallback_style="warm narration",
            fallback_language_code="ru-RU",
        )
        self.assertEqual(result["voice"], "Kore")
        self.assertEqual(result["style"], "warm narration")
        self.assertEqual(result["language_code"], "ru-RU")
        self.assertIsNone(result["character_id"])

    @patch("app.services.character_speech_context.resolve_character_context")
    def test_character_voice_profile_overrides_voice_and_adds_manner_notes(self, resolve):
        resolve.return_value = {
            "character_id": "00000000-0000-4000-8000-000000000001",
            "voice_profile": {
                "voice": "Aoede", "language_code": "ru-RU",
                "notes": "calm, gentle, slightly playful Russian voice",
            },
        }
        result = character_speech_context.resolve_character_speech_settings(
            self.settings, "owner-a", "00000000-0000-4000-8000-000000000001",
            fallback_voice="Kore", fallback_style="friendly narration",
            fallback_language_code="en-US",
        )
        self.assertEqual(result["voice"], "Aoede")
        self.assertEqual(result["language_code"], "ru-RU")
        self.assertIn("friendly narration", result["style"])
        self.assertIn("slightly playful", result["style"])
        resolve.assert_called_once_with(
            self.settings, "owner-a", "00000000-0000-4000-8000-000000000001",
            include_reference_image=False,
        )

    @patch("app.services.character_speech_context.resolve_character_context")
    def test_unsupported_voice_fails_closed(self, resolve):
        resolve.return_value = {
            "character_id": "00000000-0000-4000-8000-000000000001",
            "voice_profile": {"voice": "unapproved-voice"},
        }
        with self.assertRaises(HTTPException) as error:
            character_speech_context.resolve_character_speech_settings(
                self.settings, "owner-a", "00000000-0000-4000-8000-000000000001",
                fallback_voice="Kore", fallback_style="warm",
                fallback_language_code="ru-RU",
            )
        self.assertEqual(error.exception.status_code, 422)

    @patch("app.services.character_speech_context.resolve_character_context")
    def test_invalid_profile_language_fails_closed(self, resolve):
        resolve.return_value = {
            "character_id": "00000000-0000-4000-8000-000000000001",
            "voice_profile": {"language_code": "inject-prompt"},
        }
        with self.assertRaises(HTTPException) as error:
            character_speech_context.resolve_character_speech_settings(
                self.settings, "owner-a", "00000000-0000-4000-8000-000000000001",
                fallback_voice="Kore", fallback_style="warm",
                fallback_language_code="ru-RU",
            )
        self.assertEqual(error.exception.status_code, 422)


if __name__ == "__main__":
    unittest.main()
