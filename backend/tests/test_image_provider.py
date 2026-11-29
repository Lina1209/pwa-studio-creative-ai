import base64
import unittest
from unittest.mock import patch

from app.core.config import Settings
from app.services.image_provider import ImageProviderError, _extract_image, generate_gemini_image


class ImageProviderTests(unittest.TestCase):
    def test_extracts_image_from_interaction_steps(self):
        payload = {"steps": [{"type": "model_output", "content": [
            {"type": "image", "mime_type": "image/png", "data": base64.b64encode(b"PNGDATA").decode("ascii")}
        ]}]}
        data, mime = _extract_image(payload)
        self.assertEqual(data, b"PNGDATA")
        self.assertEqual(mime, "image/png")

    def test_rejects_missing_image(self):
        with self.assertRaises(ImageProviderError):
            _extract_image({"steps": []})

    @patch("app.services.image_provider.httpx.Client")
    def test_uses_gemini_interactions_image_request(self, client_class):
        response = client_class.return_value.__enter__.return_value.post.return_value
        response.json.return_value = {"steps": [{"type": "model_output", "content": [
            {"type": "image", "mime_type": "image/png", "data": base64.b64encode(b"PNGDATA").decode("ascii")}
        ]}]}
        settings = Settings(gemini_api_key="test-only")
        image = generate_gemini_image(settings, "A warm portrait of a fictional red-haired studio mascot.", aspect_ratio="1:1", image_size="1K")
        args, kwargs = client_class.return_value.__enter__.return_value.post.call_args
        self.assertEqual(args[0], "https://generativelanguage.googleapis.com/v1beta/interactions")
        self.assertEqual(kwargs["headers"]["x-goog-api-key"], "test-only")
        self.assertEqual(kwargs["json"]["model"], "gemini-3.1-flash-image")
        self.assertEqual(kwargs["json"]["response_format"]["image_size"], "1K")
        self.assertEqual(image.content, b"PNGDATA")


if __name__ == "__main__":
    unittest.main()
