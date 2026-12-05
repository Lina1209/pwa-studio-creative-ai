import unittest
from types import SimpleNamespace
from unittest.mock import patch

import httpx
from fastapi import HTTPException

from app.services import media_download_service as download

OWNER = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
ASSET = "dddddddd-dddd-4ddd-8ddd-dddddddddddd"


class MediaDownloadTests(unittest.TestCase):
    def setUp(self):
        self.settings = SimpleNamespace(
            supabase_url="https://example.supabase.co",
            supabase_service_role_key="server-only-test-key",
        )

    @patch.object(download.httpx, "post")
    @patch.object(download.httpx, "get")
    def test_returns_short_lived_signed_url_for_owner_asset(self, get, post):
        row = {
            "id": ASSET,
            "owner_id": OWNER,
            "storage_path": f"{OWNER}/{ASSET}.png",
            "metadata": {"bucket_id": "studio-media"},
        }
        get.return_value = SimpleNamespace(json=lambda: [row], raise_for_status=lambda: None)
        post.return_value = SimpleNamespace(
            json=lambda: {"signedURL": f"/object/sign/studio-media/{OWNER}/{ASSET}.png?token=secret"},
            raise_for_status=lambda: None,
        )
        result = download.create_media_download_url(self.settings, OWNER, ASSET)
        self.assertTrue(result["signed_url"].startswith("https://example.supabase.co/storage/v1/object/sign/"))
        self.assertIn("token=secret", result["signed_url"])
        self.assertEqual(result["expires_in"], 300)
        self.assertEqual(post.call_args.kwargs["json"], {"expiresIn": 300})

    @patch.object(download.httpx, "post")
    @patch.object(download.httpx, "get")
    def test_does_not_sign_asset_owned_by_another_account(self, get, post):
        get.return_value = SimpleNamespace(json=lambda: [], raise_for_status=lambda: None)
        with self.assertRaises(HTTPException) as error:
            download.create_media_download_url(self.settings, OWNER, ASSET)
        self.assertEqual(error.exception.status_code, 404)
        post.assert_not_called()

    @patch.object(download.httpx, "post")
    @patch.object(download.httpx, "get")
    def test_rejects_storage_path_outside_owner_folder(self, get, post):
        row = {
            "id": ASSET,
            "owner_id": OWNER,
            "storage_path": f"bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb/{ASSET}.png",
            "metadata": {"bucket_id": "studio-media"},
        }
        get.return_value = SimpleNamespace(json=lambda: [row], raise_for_status=lambda: None)
        with self.assertRaises(HTTPException) as error:
            download.create_media_download_url(self.settings, OWNER, ASSET)
        self.assertEqual(error.exception.status_code, 403)
        post.assert_not_called()

    @patch.object(download.httpx, "post")
    @patch.object(download.httpx, "get")
    def test_rejects_legacy_asset_without_verified_bucket_metadata(self, get, post):
        row = {"id": ASSET, "owner_id": OWNER, "storage_path": f"{OWNER}/{ASSET}.png", "metadata": {}}
        get.return_value = SimpleNamespace(json=lambda: [row], raise_for_status=lambda: None)
        with self.assertRaises(HTTPException) as error:
            download.create_media_download_url(self.settings, OWNER, ASSET)
        self.assertEqual(error.exception.status_code, 409)
        post.assert_not_called()


if __name__ == "__main__":
    unittest.main()
