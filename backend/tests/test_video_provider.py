import base64
import unittest
from unittest.mock import patch

from app.core.config import Settings
from app.services.video_provider import VideoProviderError, extract_gemini_video, start_gemini_video


class VideoProviderTests(unittest.TestCase):
    def test_extracts_inline_mp4(self):
        payload = {"steps": [{"type": "model_output", "content": [
            {"type": "video", "mime_type": "video/mp4", "data": base64.b64encode(b"MP4DATA").decode("ascii")}
        ]}]}
        video = extract_gemini_video(payload)
        self.assertEqual(video.content, b"MP4DATA")
        self.assertEqual(video.mime_type, "video/mp4")

    def test_rejects_missing_video(self):
        with self.assertRaises(VideoProviderError):
            extract_gemini_video({"steps": []})

    @patch("app.services.video_provider.httpx.Client")
    def test_starts_image_to_video_with_reference_frame(self, client_class):
        response = client_class.return_value.__enter__.return_value.post.return_value
        response.json.return_value = {"id": "interaction-ref", "status": "in_progress"}
        start_gemini_video(Settings(gemini_api_key="test-only"), "Animate this fictional character.",
                           aspect_ratio="9:16", duration_seconds=5,
                           reference_image=b"PNGDATA", reference_image_mime="image/png")
        kwargs = client_class.return_value.__enter__.return_value.post.call_args.kwargs
        body = kwargs["json"]
        self.assertEqual(body["generation_config"]["video_config"]["task"], "image_to_video")
        self.assertEqual(body["input"][1]["type"], "image")
        self.assertEqual(base64.b64decode(body["input"][1]["data"]), b"PNGDATA")

    @patch("app.services.video_provider.httpx.Client")
    def test_rejects_invalid_reference_image_mime(self, client_class):
        with self.assertRaises(ValueError):
            start_gemini_video(Settings(gemini_api_key="test-only"), "Animate this fictional character.",
                               aspect_ratio="9:16", duration_seconds=5,
                               reference_image=b"bad", reference_image_mime="image/gif")
        client_class.assert_not_called()

    @patch("app.services.video_provider.httpx.Client")
    def test_starts_background_omni_interaction(self, client_class):
        response = client_class.return_value.__enter__.return_value.post.return_value
        response.json.return_value = {"id": "interaction-123", "status": "in_progress"}
        settings = Settings(gemini_api_key="test-only")
        operation = start_gemini_video(settings, "A cinematic sunrise over a quiet sea.", aspect_ratio="16:9", duration_seconds=5)
        args, kwargs = client_class.return_value.__enter__.return_value.post.call_args
        self.assertEqual(args[0], "https://generativelanguage.googleapis.com/v1beta/interactions")
        self.assertEqual(kwargs["json"]["model"], "gemini-omni-1.1-flash")
        self.assertTrue(kwargs["json"]["background"])
        self.assertEqual(kwargs["json"]["response_format"]["duration"], "5s")
        self.assertEqual(operation.interaction_id, "interaction-123")


if __name__ == "__main__":
    unittest.main()
