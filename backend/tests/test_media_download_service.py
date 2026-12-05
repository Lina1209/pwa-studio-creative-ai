import unittest
from types import SimpleNamespace
from unittest.mock import patch

from fastapi import HTTPException

from app.services import media_download_service as downloads

OWNER = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
ASSET = "dddddddd-dddd-4ddd-8ddd-dddddddddddd"
PATH = f"{OWNER}/{ASSET}.png"


def response(payload, body=b"[]"):
    return SimpleNamespace(content=body, json=lambda: payload, raise_for_status=lambda: None)


class MediaDownloadTests(unittest.TestCase):
    def setUp(self):
        self.settings = SimpleNamespace(
            supabase_url="https://example.supabase.co",
            supabase_service_role_key="server-only-test-key",
        )

    @patch.object(downloads.httpx, "post")
    @patch.object(downloads.httpx, "get")
    def test_download_is_owner_scoped_and_returns_short_lived_signed_url(self, get, post):
        get.return_value = response([{
            "id": ASSET, "owner_id": OWNER, "storage_path": PATH,
            "metadata": {"bucket_id": "studio-media"},
            "archived_at": None,
        }])
        post.return_value = response({"signedURL": f"/object/sign/studio-media/{PATH}?token=secret"})
        result = downloads.create_media_download_url(self.settings, OWNER, ASSET)
        self.assertEqual(result["expires_in"], 300)
        self.assertIn("token=secret", result["signed_url"])
        params = get.call_args.kwargs["params"]
        self.assertEqual(params["id"], f"eq.{ASSET}")
        self.assertEqual(params["owner_id"], f"eq.{OWNER}")
        self.assertEqual(post.call_args.kwargs["json"], {"expiresIn": 300})

    @patch.object(downloads.httpx, "post")
    @patch.object(downloads.httpx, "get")
    def test_archived_asset_cannot_be_downloaded(self, get, post):
        get.return_value = response([{
            "id": ASSET, "owner_id": OWNER, "storage_path": PATH,
            "metadata": {"bucket_id": "studio-media"},
            "archived_at": "2026-12-04T12:00:00Z",
        }])
        with self.assertRaises(HTTPException) as error:
            downloads.create_media_download_url(self.settings, OWNER, ASSET)
        self.assertEqual(error.exception.status_code, 404)
        post.assert_not_called()

    @patch.object(downloads.httpx, "post")
    @patch.object(downloads.httpx, "get")
    def test_download_rejects_storage_path_outside_owner_folder(self, get, post):
        get.return_value = response([{
            "id": ASSET, "owner_id": OWNER,
            "storage_path": "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb/foreign.png",
            "metadata": {"bucket_id": "studio-media"},
            "archived_at": None,
        }])
        with self.assertRaises(HTTPException) as error:
            downloads.create_media_download_url(self.settings, OWNER, ASSET)
        self.assertEqual(error.exception.status_code, 403)
        post.assert_not_called()

    @patch.object(downloads.httpx, "post")
    @patch.object(downloads.httpx, "get")
    def test_download_rejects_foreign_signed_url_host(self, get, post):
        get.return_value = response([{
            "id": ASSET, "owner_id": OWNER, "storage_path": PATH,
            "metadata": {"bucket_id": "studio-media"},
            "archived_at": None,
        }])
        post.return_value = response({"signedURL": f"https://attacker.example/storage/v1/object/sign/studio-media/{PATH}?token=x"})
        with self.assertRaises(HTTPException) as error:
            downloads.create_media_download_url(self.settings, OWNER, ASSET)
        self.assertEqual(error.exception.status_code, 503)


if __name__ == "__main__":
    unittest.main()
