import base64
import unittest
from unittest.mock import patch

from app.core.config import Settings
from app.services.music_provider import (MusicProviderError, MusicSubmissionUncertainError,
                                         _extract_music, generate_lyria_music)


class MusicProviderTests(unittest.TestCase):
    def test_extracts_documented_output_audio_and_lyrics(self):
        payload = {
            "output_audio": {"data": base64.b64encode(b"ID3music").decode("ascii")},
            "output_text": "Generated lyrics",
        }
        audio, mime, lyrics = _extract_music(payload)
        self.assertEqual(audio, b"ID3music")
        self.assertEqual(mime, "audio/mpeg")
        self.assertEqual(lyrics, "Generated lyrics")

    def test_extracts_audio_from_model_output_steps(self):
        payload = {"steps": [{"type": "model_output", "content": [
            {"type": "text", "text": "Verse one"},
            {"type": "audio", "mime_type": "audio/mpeg", "data": base64.b64encode(b"ID3track").decode("ascii")},
        ]}]}
        audio, mime, lyrics = _extract_music(payload)
        self.assertEqual(audio, b"ID3track")
        self.assertEqual(mime, "audio/mpeg")
        self.assertEqual(lyrics, "Verse one")

    def test_rejects_missing_audio(self):
        with self.assertRaises(MusicProviderError):
            _extract_music({"steps": []})

    def test_requires_server_key(self):
        with self.assertRaises(MusicProviderError):
            generate_lyria_music(Settings(), "A gentle piano melody.", "lyria-3.5")

    @patch("app.services.music_provider.httpx.Client")
    def test_posts_to_documented_interactions_endpoint(self, client_class):
        response = client_class.return_value.__enter__.return_value.post.return_value
        response.json.return_value = {
            "output_audio": {"data": base64.b64encode(b"ID3music").decode("ascii")},
            "output_text": "Generated lyrics",
        }
        settings = Settings(gemini_api_key="test-only")
        result = generate_lyria_music(settings, "A warm cinematic piano theme for a hopeful ending.", "lyria-3.5")
        args, kwargs = client_class.return_value.__enter__.return_value.post.call_args
        self.assertEqual(args[0], "https://generativelanguage.googleapis.com/v1beta/interactions")
        self.assertEqual(kwargs["headers"]["Api-Revision"], "2026-05-20")
        self.assertEqual(kwargs["json"]["model"], "lyria-3.5")
        self.assertIs(kwargs["json"]["store"], False)
        self.assertEqual(result.content, b"ID3music")
        self.assertEqual(result.lyrics, "Generated lyrics")

    def test_rejects_unknown_model(self):
        with self.assertRaises(ValueError):
            generate_lyria_music(Settings(gemini_api_key="test"), "A gentle piano melody.", "unknown")


    @patch("app.services.music_provider.httpx.Client")
    def test_timeout_is_uncertain_and_request_is_stateless(self, client_class):
        import httpx
        client = client_class.return_value.__enter__.return_value
        client.post.side_effect = httpx.ReadTimeout("response timed out")
        with self.assertRaises(MusicSubmissionUncertainError):
            generate_lyria_music(Settings(gemini_api_key="test-only"),
                                 "A warm cinematic piano theme for a hopeful ending.", "lyria-3.5")
        self.assertIs(client.post.call_args.kwargs["json"]["store"], False)

    @patch("app.services.music_provider.httpx.Client")
    def test_provider_5xx_is_uncertain(self, client_class):
        import httpx
        response = client_class.return_value.__enter__.return_value.post.return_value
        response.status_code = 503
        request = httpx.Request("POST", "https://generativelanguage.googleapis.com/v1beta/interactions")
        response.request = request
        response.raise_for_status.side_effect = httpx.HTTPStatusError("server error", request=request, response=response)
        with self.assertRaises(MusicSubmissionUncertainError):
            generate_lyria_music(Settings(gemini_api_key="test-only"),
                                 "A warm cinematic piano theme for a hopeful ending.", "lyria-3.5")


    @patch("app.services.music_provider.httpx.Client")
    def test_malformed_audio_after_successful_response_is_uncertain(self, client_class):
        response = client_class.return_value.__enter__.return_value.post.return_value
        response.json.return_value = {
            "steps": [{"type": "model_output", "content": [
                {"type": "audio", "mime_type": "audio/mpeg",
                 "data": base64.b64encode(b"not-an-mp3").decode("ascii")}
            ]}]
        }
        with self.assertRaises(MusicSubmissionUncertainError):
            generate_lyria_music(Settings(gemini_api_key="test-only"),
                                 "A warm cinematic piano theme for a hopeful ending.", "lyria-3.5")


if __name__ == "__main__":
    unittest.main()
