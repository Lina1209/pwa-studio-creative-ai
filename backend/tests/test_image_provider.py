import base64
import unittest
from unittest.mock import patch

from app.core.config import Settings
from app.services.image_provider import (
    ImageProviderError,
    _extract_image,
    generate_gemini_image,
)


PNG = b"\x89PNG\r\n\x1a\n" + b"test-png-payload"


class GeminiImageProviderTests(unittest.TestCase):
    def _response(self, image=PNG, mime="image/png"):
        return {
            "candidates": [{
                "content": {
                    "parts": [{
                        "inlineData": {
                            "mimeType": mime,
                            "data": base64.b64encode(image).decode("ascii"),
                        }
                    }]
                }
            }]
        }

    def test_extracts_valid_png_and_checks_signature(self):
        data, mime = _extract_image(self._response())
        self.assertEqual(data, PNG)
        self.assertEqual(mime, "image/png")

    def test_rejects_mime_signature_mismatch(self):
        with self.assertRaises(ImageProviderError):
            _extract_image(self._response(image=b"not-a-png", mime="image/png"))

    def test_rejects_missing_image(self):
        with self.assertRaises(ImageProviderError):
            _extract_image({"candidates": []})

    def test_rejects_invalid_base64(self):
        payload = self._response()
        payload["candidates"][0]["content"]["parts"][0]["inlineData"]["data"] = "not base64!"
        with self.assertRaises(ImageProviderError):
            _extract_image(payload)

    @patch("app.services.image_provider.httpx.Client")
    def test_uses_generate_content_with_image_only_response(self, client_class):
        response = client_class.return_value.__enter__.return_value.post.return_value
        response.json.return_value = self._response()
        settings = Settings(gemini_api_key="test-only")
        image = generate_gemini_image(
            settings,
            "A warm cinematic portrait of a fictional red-haired studio mascot.",
            aspect_ratio="1:1",
            image_size="1K",
        )
        args, kwargs = client_class.return_value.__enter__.return_value.post.call_args
        self.assertEqual(
            args[0],
            "https://generativelanguage.googleapis.com/v1beta/models/gemini-3.1-flash-image:generateContent",
        )
        self.assertEqual(kwargs["headers"]["x-goog-api-key"], "test-only")
        self.assertEqual(kwargs["json"]["generationConfig"]["responseModalities"], ["IMAGE"])
        self.assertEqual(kwargs["json"]["generationConfig"]["imageConfig"]["imageSize"], "1K")
        self.assertEqual(image.content, PNG)

    @patch("app.services.image_provider.httpx.Client")
    def test_sends_validated_reference_image_as_inline_data(self, client_class):
        response = client_class.return_value.__enter__.return_value.post.return_value
        response.json.return_value = self._response()
        generate_gemini_image(
            Settings(gemini_api_key="test-only"),
            "Keep the same fictional character and change only the background.",
            aspect_ratio="1:1",
            image_size="1K",
            reference_image=PNG,
            reference_image_mime="image/png",
        )
        kwargs = client_class.return_value.__enter__.return_value.post.call_args.kwargs
        parts = kwargs["json"]["contents"][0]["parts"]
        self.assertEqual(parts[1]["inline_data"]["mime_type"], "image/png")
        self.assertEqual(base64.b64decode(parts[1]["inline_data"]["data"]), PNG)

    def test_rejects_reference_image_with_false_mime(self):
        with self.assertRaises(ValueError):
            generate_gemini_image(
                Settings(gemini_api_key="test-only"),
                "A sufficiently long image prompt for a reference.",
                aspect_ratio="1:1",
                image_size="1K",
                reference_image=b"not-png",
                reference_image_mime="image/png",
            )

    def test_rejects_invalid_aspect_ratio_before_network(self):
        with self.assertRaises(ValueError):
            generate_gemini_image(
                Settings(gemini_api_key="test-only"),
                "A sufficiently long image prompt for a reference.",
                aspect_ratio="2:7",
                image_size="1K",
            )

    def test_requires_server_key(self):
        with self.assertRaises(ImageProviderError):
            generate_gemini_image(
                Settings(),
                "A sufficiently long image prompt for a reference.",
                aspect_ratio="1:1",
                image_size="1K",
            )


if __name__ == "__main__":
    unittest.main()
