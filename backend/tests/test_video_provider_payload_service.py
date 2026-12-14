import base64
import unittest
from unittest.mock import patch

from fastapi import HTTPException

from app.core.config import Settings
from app.services.video_provider_payload_service import build_kling_video_payload

OWNER = "11111111-1111-4111-8111-111111111111"
ASSET = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"


class VideoProviderPayloadServiceTests(unittest.TestCase):
    def setUp(self):
        self.settings = Settings(kling_api_key="server-only", kling_video_enabled=False)
        self.prepared = {
            "status": "prepared",
            "owner_id": OWNER,
            "brief": {
                "prompt": "A phoenix rises over a mountain.",
                "storyboard": "Wide establishing shot; close-up on the phoenix.",
                "duration_seconds": 8,
                "resolution": "1080p",
                "aspect_ratio": "16:9",
            },
            "character": {
                "name": "Ариана — Феникс",
                "description": "Adult phoenix heroine.",
                "appearance_notes": "Long fiery red hair, emerald eyes, golden freckles.",
            },
            "reference_assets": [{"asset_id": ASSET}],
        }

    @patch("app.services.video_provider_payload_service.load_private_video_references")
    def test_builds_payload_with_private_reference_and_character_continuity(self, load_refs):
        encoded = base64.b64encode(b"png-reference").decode("ascii")
        load_refs.return_value = [{
            "asset_id": ASSET, "mime_type": "image/png", "base64": encoded,
            "width": 640, "height": 640,
        }]
        payload = build_kling_video_payload(
            self.settings, self.prepared, idempotency_key="video-job-123"
        )
        prompt = payload["contents"][0]["text"]
        self.assertIn("A phoenix rises", prompt)
        self.assertIn("Storyboard and scene order", prompt)
        self.assertIn("Ариана — Феникс", prompt)
        self.assertIn("emerald eyes", prompt)
        self.assertIn("@image_1", prompt)
        self.assertEqual(payload["contents"][1]["url"], encoded)
        self.assertEqual(payload["settings"]["duration"], 8)
        load_refs.assert_called_once_with(self.settings, OWNER, [ASSET])

    @patch("app.services.video_provider_payload_service.load_private_video_references")
    def test_rejects_unprepared_record_without_loading_private_media(self, load_refs):
        with self.assertRaises(HTTPException):
            build_kling_video_payload(
                self.settings, {"status": "queued", **self.prepared},
                idempotency_key="video-job-123",
            )
        load_refs.assert_not_called()

    @patch("app.services.video_provider_payload_service.load_private_video_references")
    def test_rejects_malformed_asset_snapshot(self, load_refs):
        malformed = {**self.prepared, "reference_assets": [{"storage_path": "private/path"}]}
        with self.assertRaises(HTTPException):
            build_kling_video_payload(
                self.settings, malformed, idempotency_key="video-job-123"
            )
        load_refs.assert_not_called()


if __name__ == "__main__":
    unittest.main()
