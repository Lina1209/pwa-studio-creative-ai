import io
import unittest
from uuid import UUID
from unittest.mock import MagicMock, patch

import httpx
from fastapi import HTTPException

from app.core.config import Settings
from app.services.kling_video_result_service import (
    _validate_result_url, download_kling_mp4, store_generated_kling_video,
)

OWNER = "11111111-1111-4111-8111-111111111111"
JOB = "22222222-2222-4222-8222-222222222222"
PROJECT = "55555555-5555-4555-8555-555555555555"


def mp4_bytes():
    return b"\x00\x00\x00\x18ftypisom\x00\x00\x02\x00isomiso2"


class KlingVideoResultTests(unittest.TestCase):
    def test_accepts_only_https_kling_cdn_hosts(self):
        self.assertEqual(
            _validate_result_url("https://p2-kling.klingai.com/result.mp4?token=abc"),
            "https://p2-kling.klingai.com/result.mp4?token=abc",
        )
        for url in (
            "http://p2-kling.klingai.com/result.mp4",
            "https://example.com/result.mp4",
            "https://klingai.com.evil.test/result.mp4",
            "https://user:pass@p2-kling.klingai.com/result.mp4",
            "https://p2-kling.klingai.com:444/result.mp4",
        ):
            with self.subTest(url=url), self.assertRaises(HTTPException):
                _validate_result_url(url)

    def test_downloads_bounded_mp4_without_redirects(self):
        payload = mp4_bytes()
        def handler(request):
            return httpx.Response(
                200, headers={"content-type": "video/mp4", "content-length": str(len(payload))},
                content=payload,
            )
        client = httpx.Client(transport=httpx.MockTransport(handler), follow_redirects=False)
        try:
            spool, size = download_kling_mp4(
                "https://p2-kling.klingai.com/result.mp4", client=client
            )
            try:
                self.assertEqual(size, len(payload))
                self.assertEqual(spool.read(), payload)
            finally:
                spool.close()
        finally:
            client.close()

    def test_rejects_redirect_and_non_mp4_body(self):
        for response in (
            httpx.Response(302, headers={"location": "https://example.com/steal"}),
            httpx.Response(200, headers={"content-type": "text/html"}, content=b"<html>"),
            httpx.Response(200, headers={"content-type": "video/mp4"}, content=b"not-an-mp4-file"),
        ):
            client = httpx.Client(transport=httpx.MockTransport(lambda request, r=response: r))
            try:
                with self.assertRaises(HTTPException):
                    download_kling_mp4("https://p2-kling.klingai.com/result.mp4", client=client)
            finally:
                client.close()

    @patch("app.services.kling_video_result_service.ensure_project_owned", return_value=UUID(PROJECT))
    @patch("app.services.kling_video_result_service.download_kling_mp4")
    @patch("app.services.media_service._public_asset", side_effect=lambda row: row)
    @patch("app.services.kling_video_result_service.httpx.Client")
    def test_stores_result_in_private_bucket_with_generated_provenance(
        self, client_factory, _public_asset, download, ensure_project,
    ):
        payload = mp4_bytes()
        download.return_value = (io.BytesIO(payload), len(payload))
        client = MagicMock()
        client.__enter__.return_value = client
        client.__exit__.return_value = None
        existing = MagicMock()
        existing.json.return_value = []
        existing.raise_for_status.return_value = None
        stored = MagicMock()
        stored.raise_for_status.return_value = None
        inserted = MagicMock()
        inserted.raise_for_status.return_value = None
        inserted.json.return_value = [{
            "id": "asset-1", "file_name": "kling-22222222.mp4",
            "file_type": "video/mp4", "metadata": {},
        }]
        client.get.return_value = existing
        client.post.side_effect = [stored, inserted]
        client_factory.return_value = client

        result = store_generated_kling_video(
            Settings(
                supabase_url="https://example.supabase.co",
                supabase_service_role_key="server-only",
            ),
            owner_id=OWNER, generation_job_id=JOB,
            video_url="https://p2-kling.klingai.com/result.mp4",
            rights_confirmed=True, project_id=PROJECT,
        )
        self.assertEqual(result["id"], "asset-1")
        storage_call = client.post.call_args_list[0]
        self.assertIn("/storage/v1/object/studio-media/", storage_call.args[0])
        self.assertEqual(storage_call.kwargs["headers"]["x-upsert"], "true")
        metadata = client.post.call_args_list[1].kwargs["json"]
        self.assertEqual(metadata["owner_id"], OWNER)
        self.assertEqual(metadata["project_id"], PROJECT)
        self.assertEqual(metadata["generation_job_id"], JOB)
        ensure_project.assert_called_once_with(unittest.mock.ANY, OWNER, PROJECT)
        self.assertEqual(metadata["file_type"], "video/mp4")
        self.assertEqual(metadata["metadata"]["moderation_status"], "pending")
        provenance = metadata["metadata"]["provenance"]
        self.assertEqual(provenance["studio"], "video")
        self.assertEqual(provenance["origin"], "generated")
        self.assertEqual(provenance["generation_job_id"], JOB)
        self.assertTrue(provenance["rights_confirmed"])

    def test_requires_rights_confirmation(self):
        with self.assertRaises(HTTPException):
            store_generated_kling_video(
                Settings(supabase_url="https://example.supabase.co",
                         supabase_service_role_key="server-only"),
                owner_id=OWNER, generation_job_id=JOB,
                video_url="https://p2-kling.klingai.com/result.mp4",
                rights_confirmed=False,
            )


if __name__ == "__main__":
    unittest.main()
