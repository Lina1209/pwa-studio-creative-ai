import unittest
from unittest.mock import patch

from fastapi import HTTPException

from app.core.config import Settings
from app.services.media_library_service import get_media_asset_url, list_media_assets

OWNER = "00000000-0000-0000-0000-000000000001"
OTHER = "00000000-0000-0000-0000-000000000002"
ASSET = "00000000-0000-0000-0000-000000000010"


class MediaLibraryServiceTests(unittest.TestCase):
    def setUp(self):
        self.settings = Settings(supabase_url="https://example.supabase.co",
                                 supabase_service_role_key="test-service-key")

    @patch("app.services.media_library_service._signed_url", return_value="https://signed.example/file")
    @patch("app.services.media_library_service._rest", return_value=[
        {"id": ASSET, "file_name": "clip.mp4", "file_type": "video/mp4",
         "storage_path": f"{OWNER}/videos/clip.mp4",
         "metadata": {"file_size_bytes": 120, "duration_seconds": 3}, "created_at": "now"},
        {"id": "foreign", "file_name": "x.mp4", "file_type": "video/mp4",
         "storage_path": f"{OTHER}/videos/x.mp4", "metadata": {}},
        {"id": "unsafe", "file_name": "x.svg", "file_type": "image/svg+xml",
         "storage_path": f"{OWNER}/images/x.svg", "metadata": {}},
    ])
    def test_lists_only_owner_owned_supported_assets(self, rest, signed):
        result = list_media_assets(self.settings, OWNER)
        self.assertEqual([item["id"] for item in result], [ASSET])
        self.assertEqual(result[0]["media_type"], "video")
        self.assertEqual(rest.call_args.kwargs["params"]["owner_id"], f"eq.{OWNER}")
        signed.assert_called_once()

    @patch("app.services.media_library_service._signed_url", return_value="https://signed.example/file")
    @patch("app.services.media_library_service._rest", return_value=[
        {"id": ASSET, "file_name": "voice.wav", "file_type": "audio/wav",
         "storage_path": f"{OWNER}/speech/voice.wav", "metadata": {}, "created_at": "now"},
    ])
    def test_audio_filter(self, rest, signed):
        result = list_media_assets(self.settings, OWNER, "audio")
        self.assertEqual(result[0]["media_type"], "audio")
        self.assertEqual(rest.call_args.kwargs["params"]["file_type"], "like.audio/*")

    @patch("app.services.media_library_service._signed_url", return_value="https://signed.example/file")
    @patch("app.services.media_library_service._rest", return_value=[
        {"id": ASSET, "file_name": "clip.mp4", "file_type": "video/mp4",
         "storage_path": f"{OWNER}/videos/clip.mp4", "metadata": {}, "created_at": "now"},
    ])
    def test_refresh_url_is_owner_scoped(self, rest, signed):
        result = get_media_asset_url(self.settings, OWNER, ASSET)
        self.assertEqual(result["playback_url"], "https://signed.example/file")
        self.assertEqual(result["expires_in_seconds"], 1800)
        self.assertEqual(rest.call_args.kwargs["params"]["owner_id"], f"eq.{OWNER}")

    @patch("app.services.media_library_service._rest", return_value=[])
    def test_foreign_asset_looks_not_found(self, rest):
        with self.assertRaises(HTTPException) as raised:
            get_media_asset_url(self.settings, OWNER, ASSET)
        self.assertEqual(raised.exception.status_code, 404)

    @patch("app.services.media_library_service._rest", return_value=[])
    def test_rejects_unknown_media_filter(self, rest):
        with self.assertRaises(HTTPException) as raised:
            list_media_assets(self.settings, OWNER, "documents")
        self.assertEqual(raised.exception.status_code, 422)
        rest.assert_not_called()


    @patch("app.services.media_library_service._headers", return_value={"Authorization": "Bearer test"})
    def test_signed_url_rejects_path_traversal(self, headers):
        from app.services.media_library_service import _signed_url
        with self.assertRaises(HTTPException) as raised:
            _signed_url(self.settings, OWNER, {
                "storage_path": f"{OWNER}/images/../private.png",
                "file_type": "image/png",
            })
        self.assertEqual(raised.exception.status_code, 404)

    @patch("app.services.media_library_service._headers", return_value={"Authorization": "Bearer test"})
    def test_signed_url_rejects_foreign_namespace(self, headers):
        from app.services.media_library_service import _signed_url
        with self.assertRaises(HTTPException) as raised:
            _signed_url(self.settings, OWNER, {
                "storage_path": f"{OTHER}/images/private.png",
                "file_type": "image/png",
            })
        self.assertEqual(raised.exception.status_code, 404)

    @patch("app.services.media_library_service._headers", return_value={"Authorization": "Bearer test"})
    def test_signed_url_rejects_unapproved_mime(self, headers):
        from app.services.media_library_service import _signed_url
        with self.assertRaises(HTTPException) as raised:
            _signed_url(self.settings, OWNER, {
                "storage_path": f"{OWNER}/images/vector.svg",
                "file_type": "image/svg+xml",
            })
        self.assertEqual(raised.exception.status_code, 404)


if __name__ == "__main__":
    unittest.main()
