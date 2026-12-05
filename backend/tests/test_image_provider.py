import base64
import unittest
from unittest.mock import patch

from app.core.config import Settings
from app.services.image_provider import ImageProviderError, _extract_image, generate_gemini_image


class ImageProviderTests(unittest.TestCase):
    def test_extracts_image_from_generate_content_candidates(self):
        payload = {
            "usageMetadata": {
                "promptTokenCount": 20,
                "candidatesTokenCount": 1120,
                "thoughtsTokenCount": 0,
                "candidatesTokensDetails": [{"modality": "IMAGE", "tokenCount": 1120}],
            },
            "candidates": [{"content": {"parts": [
                {"inlineData": {"mimeType": "image/png", "data": base64.b64encode(b"PNGDATA").decode("ascii")}}
            ]}}],
        }
        data, mime = _extract_image(payload)
        self.assertEqual(data, b"PNGDATA")
        self.assertEqual(mime, "image/png")

    def test_rejects_missing_image(self):
        with self.assertRaises(ImageProviderError):
            _extract_image({"candidates": []})

    @patch("app.services.image_provider.httpx.Client")
    def test_uses_supported_generate_content_endpoint(self, client_class):
        response = client_class.return_value.__enter__.return_value.post.return_value
        response.json.return_value = {
            "usageMetadata": {
                "promptTokenCount": 20,
                "candidatesTokenCount": 1120,
                "thoughtsTokenCount": 0,
                "candidatesTokensDetails": [{"modality": "IMAGE", "tokenCount": 1120}],
            },
            "candidates": [{"content": {"parts": [
                {"inlineData": {"mimeType": "image/png", "data": base64.b64encode(b"PNGDATA").decode("ascii")}}
            ]}}],
        }
        settings = Settings(gemini_api_key="test-only")
        image = generate_gemini_image(settings, "A warm portrait of a fictional red-haired studio mascot.",
                                      aspect_ratio="1:1", image_size="1K")
        args, kwargs = client_class.return_value.__enter__.return_value.post.call_args
        self.assertEqual(args[0], "https://generativelanguage.googleapis.com/v1beta/models/gemini-3.1-flash-image:generateContent")
        self.assertEqual(kwargs["headers"]["x-goog-api-key"], "test-only")
        self.assertEqual(kwargs["json"]["generationConfig"]["imageConfig"]["imageSize"], "1K")
        self.assertEqual(image.content, b"PNGDATA")
        self.assertEqual(image.usage["candidatesTokensDetails"][0]["tokenCount"], 1120)

    @patch("app.services.image_provider.httpx.Client")
    def test_sends_reference_image_as_inline_data(self, client_class):
        response = client_class.return_value.__enter__.return_value.post.return_value
        response.json.return_value = {"candidates": [{"content": {"parts": [
            {"inlineData": {"mimeType": "image/png", "data": base64.b64encode(b"PNGDATA").decode("ascii")}}
        ]}}]}
        generate_gemini_image(Settings(gemini_api_key="test-only"), "Keep the same fictional character.",
                              aspect_ratio="1:1", image_size="1K",
                              reference_image=b"REFERENCE", reference_image_mime="image/png")
        kwargs = client_class.return_value.__enter__.return_value.post.call_args.kwargs
        reference_part = kwargs["json"]["contents"][0]["parts"][0]["inline_data"]
        self.assertEqual(reference_part["mime_type"], "image/png")
        self.assertEqual(base64.b64decode(reference_part["data"]), b"REFERENCE")

    def test_rejects_unsupported_reference_mime(self):
        with self.assertRaises(ValueError):
            generate_gemini_image(Settings(gemini_api_key="test-only"), "A sufficiently long image prompt.",
                                  aspect_ratio="1:1", image_size="1K",
                                  reference_image=b"image", reference_image_mime="image/gif")


if __name__ == "__main__":
    unittest.main()
