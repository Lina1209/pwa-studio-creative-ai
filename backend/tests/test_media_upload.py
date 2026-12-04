import hashlib
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from fastapi import HTTPException

from app.services import media_upload_service as uploads

OWNER = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
ASSET = "dddddddd-dddd-4ddd-8ddd-dddddddddddd"
PNG = b"\x89PNG\r\n\x1a\n" + b"test-payload"


def response(payload=None, body=b"[]"):
    return SimpleNamespace(
        content=body,
        json=lambda: payload,
        raise_for_status=lambda: None,
    )


class MediaUploadTests(unittest.TestCase):
    def setUp(self):
        self.settings = SimpleNamespace(
            supabase_url="https://example.supabase.co",
            supabase_service_role_key="server-only-test-key",
        )

    @patch.object(uploads.httpx, "post")
    def test_prepare_uses_server_generated_owner_scoped_path_and_signed_token(self, post):
        post.return_value = response({"url": "/object/upload/sign/studio-media/path", "token": "signed-token"}, b'{"url":"ok"}')
        result = uploads.prepare_media_upload(
            self.settings, OWNER, file_name="../portrait.png",
            mime_type="image/png", file_size_bytes=1024,
        )
        self.assertEqual(result["file_name"], "portrait.png")
        self.assertEqual(result["mime_type"], "image/png")
        self.assertEqual(result["expires_in"], 7200)
        self.assertIn("/storage/v1/object/upload/sign/studio-media/", result["upload_url"])
        self.assertIn("token=signed-token", result["upload_url"])
        requested_url = post.call_args.args[0]
        self.assertIn("/storage/v1/object/upload/sign/studio-media/", requested_url)
        self.assertTrue(requested_url.split("/studio-media/", 1)[1].startswith(OWNER + "/"))
        self.assertNotIn("Authorization", post.call_args.kwargs["headers"])

    def test_prepare_rejects_unsupported_mime_and_invalid_size_before_storage_call(self):
        with patch.object(uploads.httpx, "post") as post:
            with self.assertRaises(HTTPException) as mime_error:
                uploads.prepare_media_upload(
                    self.settings, OWNER, file_name="file.exe",
                    mime_type="application/octet-stream", file_size_bytes=10,
                )
            self.assertEqual(mime_error.exception.status_code, 415)
            with self.assertRaises(HTTPException) as size_error:
                uploads.prepare_media_upload(
                    self.settings, OWNER, file_name="file.png",
                    mime_type="image/png", file_size_bytes=100 * 1024 * 1024 + 1,
                )
            self.assertEqual(size_error.exception.status_code, 413)
            post.assert_not_called()

    @patch.object(uploads.httpx, "post")
    @patch.object(uploads.httpx, "get")
    def test_complete_verifies_bytes_hash_and_registers_owner_scoped_asset(self, get, post):
        get.side_effect = [
            response(None, PNG),
            response([], b"[]"),
        ]
        post.return_value = response([{
            "id": ASSET, "project_id": None, "file_name": "portrait.png",
            "file_type": "image/png", "created_at": "2026-12-04T12:00:00Z",
        }], b'[{"id":"asset"}]')
        result = uploads.complete_media_upload(
            self.settings, OWNER, asset_id=ASSET, file_name="portrait.png",
            mime_type="image/png", file_size_bytes=len(PNG),
        )
        self.assertEqual(result["id"], ASSET)
        self.assertEqual(result["file_type"], "image/png")
        self.assertEqual(result["metadata"]["sha256"], hashlib.sha256(PNG).hexdigest())
        self.assertEqual(result["metadata"]["file_size_bytes"], len(PNG))
        lookup_params = get.call_args_list[1].kwargs["params"]
        self.assertEqual(lookup_params["owner_id"], f"eq.{OWNER}")
        self.assertEqual(lookup_params["storage_path"], f"eq.{OWNER}/{ASSET}.png")
        payload = post.call_args.kwargs["json"]
        self.assertEqual(payload["owner_id"], OWNER)
        self.assertEqual(payload["storage_path"], f"{OWNER}/{ASSET}.png")
        self.assertEqual(payload["metadata"]["sha256"], hashlib.sha256(PNG).hexdigest())

    @patch.object(uploads.httpx, "post")
    @patch.object(uploads.httpx, "get")
    def test_complete_rejects_size_or_signature_mismatch_without_registering(self, get, post):
        get.return_value = response(None, PNG)
        with self.assertRaises(HTTPException) as error:
            uploads.complete_media_upload(
                self.settings, OWNER, asset_id=ASSET, file_name="portrait.png",
                mime_type="image/jpeg", file_size_bytes=len(PNG),
            )
        self.assertEqual(error.exception.status_code, 415)
        post.assert_not_called()

    @patch.object(uploads.httpx, "post")
    @patch.object(uploads.httpx, "get")
    def test_complete_retry_returns_existing_matching_asset_without_duplicate_insert(self, get, post):
        digest = hashlib.sha256(PNG).hexdigest()
        get.side_effect = [
            response(None, PNG),
            response([{
                "id": ASSET, "owner_id": OWNER, "project_id": None,
                "file_name": "portrait.png", "file_type": "image/png",
                "metadata": {"sha256": digest, "bucket_id": "studio-media"},
                "created_at": "2026-12-04T12:00:00Z",
                "storage_path": f"{OWNER}/{ASSET}.png",
            }], b'[{"id":"asset"}]'),
        ]
        result = uploads.complete_media_upload(
            self.settings, OWNER, asset_id=ASSET, file_name="portrait.png",
            mime_type="image/png", file_size_bytes=len(PNG),
        )
        self.assertEqual(result["id"], ASSET)
        self.assertNotIn("bucket_id", result["metadata"])
        post.assert_not_called()


if __name__ == "__main__":
    unittest.main()
