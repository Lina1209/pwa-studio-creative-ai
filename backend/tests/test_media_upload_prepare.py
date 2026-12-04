import unittest
from types import SimpleNamespace
from unittest.mock import patch

import httpx
from fastapi import HTTPException

from app.services import media_upload_service as upload


OWNER = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
PROJECT = "cccccccc-cccc-4ccc-8ccc-cccccccccccc"


class MediaUploadPrepareTests(unittest.TestCase):
    def setUp(self):
        self.settings = SimpleNamespace(
            supabase_url="https://example.supabase.co",
            supabase_service_role_key="server-only-test-key",
        )

    @patch.object(upload.httpx, "post")
    def test_generates_owner_scoped_non_overwrite_signed_upload_url(self, post):
        post.return_value = SimpleNamespace(
            json=lambda: {"url": "/object/upload/sign/studio-media/signed?token=opaque"},
            raise_for_status=lambda: None,
        )
        result = upload.prepare_media_upload(
            self.settings,
            OWNER,
            file_name="../../holiday photo.webp",
            mime_type="image/webp",
            file_size_bytes=4096,
        )
        self.assertEqual(result["file_name"], "holiday photo.webp")
        self.assertEqual(result["mime_type"], "image/webp")
        self.assertEqual(result["max_bytes"], 100 * 1024 * 1024)
        self.assertEqual(result["expires_in"], 7200)
        self.assertTrue(result["upload_url"].startswith("https://example.supabase.co/storage/v1/object/upload/sign/"))
        self.assertIn("?token=opaque", result["upload_url"])
        self.assertNotIn("server-only-test-key", result["upload_url"])
        request_url = post.call_args.args[0]
        self.assertIn(f"/{OWNER}/", request_url)
        self.assertTrue(request_url.endswith(".webp"))
        headers = post.call_args.kwargs["headers"]
        self.assertEqual(headers["apikey"], "server-only-test-key")
        self.assertNotIn("Authorization", headers)


    @patch.object(upload.httpx, "post")
    def test_accepts_storage_response_with_separate_upload_token(self, post):
        post.return_value = SimpleNamespace(
            json=lambda: {"url": "/object/upload/sign/studio-media/signed", "token": "separate-token"},
            raise_for_status=lambda: None,
        )
        result = upload.prepare_media_upload(
            self.settings, OWNER, file_name="voice.mp3",
            mime_type="audio/mpeg", file_size_bytes=2048,
        )
        self.assertIn("?token=separate-token", result["upload_url"])

    @patch.object(upload.httpx, "post")
    def test_rejects_unapproved_mime_before_storage_request(self, post):
        with self.assertRaises(HTTPException) as error:
            upload.prepare_media_upload(
                self.settings, OWNER, file_name="payload.svg",
                mime_type="image/svg+xml", file_size_bytes=200,
            )
        self.assertEqual(error.exception.status_code, 415)
        post.assert_not_called()

    @patch.object(upload.httpx, "post")
    def test_rejects_declared_size_over_bucket_limit(self, post):
        with self.assertRaises(HTTPException) as error:
            upload.prepare_media_upload(
                self.settings, OWNER, file_name="large.mp4",
                mime_type="video/mp4", file_size_bytes=100 * 1024 * 1024 + 1,
            )
        self.assertEqual(error.exception.status_code, 413)
        post.assert_not_called()

    @patch.object(upload, "_ensure_owned_project")
    @patch.object(upload.httpx, "post")
    def test_checks_project_ownership_before_issuing_signed_url(self, post, ensure_project):
        ensure_project.side_effect = HTTPException(status_code=404, detail="Project not found.")
        with self.assertRaises(HTTPException) as error:
            upload.prepare_media_upload(
                self.settings, OWNER, file_name="scene.png",
                mime_type="image/png", file_size_bytes=1024, project_id=PROJECT,
            )
        self.assertEqual(error.exception.status_code, 404)
        ensure_project.assert_called_once_with(self.settings, OWNER, PROJECT)
        post.assert_not_called()

    @patch.object(upload.httpx, "post")
    def test_storage_failure_returns_safe_error_without_provider_body(self, post):
        response = httpx.Response(403, request=httpx.Request("POST", "https://example.supabase.co"))
        post.side_effect = httpx.HTTPStatusError("forbidden", request=response.request, response=response)
        with self.assertRaises(HTTPException) as error:
            upload.prepare_media_upload(
                self.settings, OWNER, file_name="scene.png",
                mime_type="image/png", file_size_bytes=1024,
            )
        self.assertEqual(error.exception.status_code, 502)
        self.assertNotIn("forbidden", error.exception.detail)


if __name__ == "__main__":
    unittest.main()
