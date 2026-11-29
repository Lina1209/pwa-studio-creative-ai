import base64
import unittest

from app.core.config import Settings
from app.services.music_provider import MusicProviderError, _extract_music, generate_lyria_music


class MusicProviderTests(unittest.TestCase):
    def test_extracts_documented_output_audio_and_lyrics(self):
        payload = {
            "output_audio": {"data": base64.b64encode(b"ID3music").decode("ascii")},
            "output_text": "Generated lyrics",
        }
        audio, lyrics = _extract_music(payload)
        self.assertEqual(audio, b"ID3music")
        self.assertEqual(lyrics, "Generated lyrics")

    def test_extracts_audio_from_model_output_steps(self):
        payload = {"steps": [{"type": "model_output", "content": [
            {"type": "text", "text": "Verse one"},
            {"type": "audio", "data": base64.b64encode(b"ID3track").decode("ascii")},
        ]}]}
        audio, lyrics = _extract_music(payload)
        self.assertEqual(audio, b"ID3track")
        self.assertEqual(lyrics, "Verse one")

    def test_rejects_missing_audio(self):
        with self.assertRaises(MusicProviderError):
            _extract_music({"steps": []})

    def test_requires_server_key(self):
        with self.assertRaises(MusicProviderError):
            generate_lyria_music(Settings(), "A gentle piano melody.", "lyria-3.5")

    def test_rejects_unknown_model(self):
        with self.assertRaises(ValueError):
            generate_lyria_music(Settings(gemini_api_key="test"), "A gentle piano melody.", "unknown")


if __name__ == "__main__":
    unittest.main()
