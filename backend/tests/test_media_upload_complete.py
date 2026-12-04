import unittest
from types import SimpleNamespace
from unittest.mock import patch

import httpx
from fastapi import HTTPException

from app.services import media_upload_service as upload


OWNER = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
ASSET = "dddddddd-dddd-4ddd-8ddd-dddddddddddd"
PNG = b"\x89PNG\r\n\x1a\n" + b"test-image-payload"


class MediaUploadCompleteTests(unittest.TestCase):
    def setUp(self):
        self.settings = SimpleNamespace(
            supabase_url="https://example.supabase.co",
            supabase_service_role_key="server-only-test-key",
        )

    @patch.object(upload.httpx, "post")
    @patch.object(upload.httpx, "get")
    def test_verifies_real_bytes_hashes_and_registers_asset(self, get, post):
        storage = SimpleNamespace(content=PNG, raise_for_status=lambda: None)
        existing = SimpleNamespace(content=b"[]", json=lambda: [], raise_for_status=lambda: None)
        get.side_effect = [storage, existing]
        inserted_row = {
            "id": ASSET,
            "project_id": None,
            "file_name": "cover.png",
            "file_type": "image/png",
            "metadata": {},
            "created_at": "2026-12-04T12:00:00Z",
        }
        post.return_value = SimpleNamespace(
            content=b"[{}]", json=lambda: [inserted_row], raise_for_status=lambda: None
        )

        result = upload.complete_media_upload(
            self.settings, OWNER, asset_id=ASSET, file_name="../../cover.png",
            mime_type="image/png", file_size_bytes=len(PNG),
        )
        self.assertEqual(result["id"], ASSET)
        self.assertEqual(result["file_type"], "image/png")
        self.assertEqual(result["metadata"]["sha256"], upload.hashlib.sha256(PNG).hexdigest())
        self.assertEqual(result["metadata"]["file_size_bytes"], len(PNG))
        self.assertEqual(post.call_args.kwargs["json"]["storage_path"], f"{OWNER}/{ASSET}.png")
        self.assertEqual(post.call_args.kwargs["json"]["owner_id"], OWNER)
        self.assertNotIn("storage_path", result)

    @patch.object(upload.httpx, "post")
    @patch.object(upload.httpx, "get")
    def test_rejects_content_that_does_not_match_declared_mime(self, get, post):
        get.return_value = SimpleNamespace(content=b"not a png", raise_for_status=lambda: None)
        with self.assertRaises(HTTPException) as error:
            upload.complete_media_upload(
                self.settings, OWNER, asset_id=ASSET, file_name="cover.png",
                mime_type="image/png", file_size_bytes=9,
            )
        self.assertEqual(error.exception.status_code, 415)
        post.assert_not_called()

    @patch.object(upload.httpx, "post")
    @patch.object(upload.httpx, "get")
    def test_rejects_size_mismatch_and_does_not_register(self, get, post):
        get.return_value = SimpleNamespace(content=PNG, raise_for_status=lambda: None)
        with self.assertRaises(HTTPException) as error:
            upload.complete_media_upload(
                self.settings, OWNER, asset_id=ASSET, file_name="cover.png",
                mime_type="image/png", file_size_bytes=len(PNG) + 1,
            )
        self.assertEqual(error.exception.status_code, 422)
        post.assert_not_called()


    @patch.object(upload.httpx, "post")
    @patch.object(upload.httpx, "get")
    def test_recovers_concurrent_retry_after_unique_conflict(self, get, post):
        digest = upload.hashlib.sha256(PNG).hexdigest()
        existing_row = {
            "id": ASSET, "project_id": None, "file_name": "cover.png",
            "file_type": "image/png", "metadata": {"sha256": digest, "bucket_id": "studio-media"},
            "created_at": "2026-12-04T12:00:00Z",
        }
        storage = SimpleNamespace(content=PNG, raise_for_status=lambda: None)
        empty = SimpleNamespace(content=b"[]", json=lambda: [], raise_for_status=lambda: None)
        existing = SimpleNamespace(content=b"[{}]", json=lambda: [existing_row], raise_for_status=lambda: None)
        get.side_effect = [storage, empty, existing]
        conflict = httpx.Response(
            409, request=httpx.Request("POST", "https://example.supabase.co/rest/v1/media_assets")
        )
        post.return_value = conflict

        result = upload.complete_media_upload(
            self.settings, OWNER, asset_id=ASSET, file_name="cover.png",
            mime_type="image/png", file_size_bytes=len(PNG),
        )
        self.assertEqual(result["id"], ASSET)
        self.assertNotIn("bucket_id", result["metadata"])

    @patch.object(upload.httpx, "post")
    @patch.object(upload.httpx, "get")
    def test_registration_failure_keeps_uploaded_object_for_safe_retry(self, get, post):
        storage = SimpleNamespace(content=PNG, raise_for_status=lambda: None)
        empty = SimpleNamespace(content=b"[]", json=lambda: [], raise_for_status=lambda: None)
        get.side_effect = [storage, empty]
        failure = httpx.Response(
            500, request=httpx.Request("POST", "https://example.supabase.co/rest/v1/media_assets")
        )
        post.return_value = failure
        with self.assertRaises(HTTPException) as error:
            upload.complete_media_upload(
                self.settings, OWNER, asset_id=ASSET, file_name="cover.png",
                mime_type="image/png", file_size_bytes=len(PNG),
            )
        self.assertEqual(error.exception.status_code, 502)
        self.assertEqual(get.call_count, 2)
        self.assertEqual(post.call_count, 1)
        # The service has no Storage DELETE call: a later retry can register this object.
        self.assertEqual(get.call_args_list[0].args[0],
                         "https://example.supabase.co/storage/v1/object/studio-media/"
                         + OWNER + "/" + ASSET + ".png")

    @patch.object(upload.httpx, "post")
    @patch.object(upload.httpx, "get")
    def test_safe_retry_rejects_same_upload_id_with_different_bytes(self, get, post):
        existing_row = {
            "id": ASSET, "project_id": None, "file_name": "cover.png",
            "file_type": "image/png",
            "metadata": {"sha256": "0" * 64},
            "created_at": "2026-12-04T12:00:00Z",
        }
        storage = SimpleNamespace(content=PNG, raise_for_status=lambda: None)
        existing = SimpleNamespace(content=b"[{}]", json=lambda: [existing_row], raise_for_status=lambda: None)
        get.side_effect = [storage, existing]
        with self.assertRaises(HTTPException) as error:
            upload.complete_media_upload(
                self.settings, OWNER, asset_id=ASSET, file_name="cover.png",
                mime_type="image/png", file_size_bytes=len(PNG),
            )
        self.assertEqual(error.exception.status_code, 409)
        post.assert_not_called()

    @patch.object(upload.httpx, "post")
    @patch.object(upload.httpx, "get")
    def test_returns_existing_record_for_safe_retry(self, get, post):
        storage = SimpleNamespace(content=PNG, raise_for_status=lambda: None)
        existing_row = {
            "id": ASSET, "project_id": None, "file_name": "cover.png",
            "file_type": "image/png",
            "metadata": {"sha256": upload.hashlib.sha256(PNG).hexdigest()},
            "created_at": "2026-12-04T12:00:00Z",
        }
        existing = SimpleNamespace(content=b"[{}]", json=lambda: [existing_row], raise_for_status=lambda: None)
        get.side_effect = [storage, existing]
        result = upload.complete_media_upload(
            self.settings, OWNER, asset_id=ASSET, file_name="cover.png",
            mime_type="image/png", file_size_bytes=len(PNG),
        )
        self.assertEqual(result["id"], ASSET)
        post.assert_not_called()


if __name__ == "__main__":
    unittest.main()
