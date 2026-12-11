import asyncio
import unittest
from unittest.mock import MagicMock, patch

import httpx
from fastapi import HTTPException

from app.core.config import Settings
from app.services.media_download_service import MAX_DOWNLOAD_BYTES, _storage_path_for_owner, download_media
from app.services.media_service import VISIBLE_ASSET_OR_FILTER

OWNER = "11111111-1111-4111-8111-111111111111"
ASSET = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"


class MediaDownloadTests(unittest.TestCase):
    def setUp(self):
        self.settings = Settings(
            supabase_url="https://example.supabase.co",
            supabase_service_role_key="eyJtest-server-key",
        )
        self.row = {
            "id": ASSET,
            "owner_id": OWNER,
            "storage_path": f"{OWNER}/uploads/private.png",
            "file_name": 'my "private".png',
            "file_type": "image/png",
        }

    def test_storage_path_must_be_inside_verified_owner_folder(self):
        self.assertEqual(
            _storage_path_for_owner(self.row["storage_path"], __import__("uuid").UUID(OWNER)),
            self.row["storage_path"],
        )
        for path in ("other-user/uploads/a.png", f"{OWNER}/../other/a.png", f"/{OWNER}/uploads/a.png"):
            with self.subTest(path=path), self.assertRaises(HTTPException):
                _storage_path_for_owner(path, __import__("uuid").UUID(OWNER))

    @patch("app.services.media_download_service.httpx.Client")
    def test_download_is_owner_scoped_and_streams_private_object_without_signed_url(self, client_factory):
        metadata_response = MagicMock()
        metadata_response.json.return_value = [self.row]
        metadata_response.raise_for_status.return_value = None
        metadata_client = MagicMock()
        metadata_client.__enter__.return_value = metadata_client
        metadata_client.__exit__.return_value = None
        metadata_client.get.return_value = metadata_response

        upstream = MagicMock()
        upstream.status_code = 200
        upstream.headers = {}
        upstream.raise_for_status.return_value = None
        upstream.iter_bytes.return_value = iter([b"png-data"])
        stream_client = MagicMock()
        stream_client.build_request.return_value = "request"
        stream_client.send.return_value = upstream
        client_factory.side_effect = [metadata_client, stream_client]

        response = download_media(self.settings, OWNER, ASSET)

        params = metadata_client.get.call_args.kwargs["params"]
        self.assertEqual(params["owner_id"], f"eq.{OWNER}")
        self.assertEqual(params["id"], f"eq.{ASSET}")
        self.assertEqual(params["or"], VISIBLE_ASSET_OR_FILTER)
        self.assertIn("/storage/v1/object/authenticated/studio-media/", stream_client.build_request.call_args.args[1])
        self.assertNotIn("sign", stream_client.build_request.call_args.args[1])
        self.assertEqual(response.headers["cache-control"], "private, no-store, max-age=0")
        self.assertEqual(response.headers["x-content-type-options"], "nosniff")
        self.assertEqual(response.media_type, "image/png")
        self.assertNotIn("signed", response.headers.get("location", ""))
        async def collect_body():
            return b"".join([chunk async for chunk in response.body_iterator])
        self.assertEqual(asyncio.run(collect_body()), b"png-data")
        upstream.close.assert_called_once()
        stream_client.close.assert_called_once()

    @patch("app.services.media_download_service.httpx.Client")
    def test_missing_or_foreign_asset_is_not_found(self, client_factory):
        response = MagicMock()
        response.json.return_value = []
        response.raise_for_status.return_value = None
        client = MagicMock()
        client.__enter__.return_value = client
        client.__exit__.return_value = None
        client.get.return_value = response
        client_factory.return_value = client

        with self.assertRaises(HTTPException) as caught:
            download_media(self.settings, OWNER, ASSET)
        self.assertEqual(caught.exception.status_code, 404)
        self.assertEqual(client_factory.call_count, 1)

    @patch("app.services.media_download_service.httpx.Client")
    def test_missing_server_credentials_fails_closed(self, client_factory):
        settings = Settings(supabase_url="https://example.supabase.co")
        with self.assertRaises(HTTPException) as caught:
            download_media(settings, OWNER, ASSET)
        self.assertEqual(caught.exception.status_code, 503)
        client_factory.assert_not_called()

    @patch("app.services.media_download_service.httpx.Client")
    def test_rejects_declared_download_larger_than_limit_before_streaming(self, client_factory):
        metadata_response = MagicMock()
        metadata_response.json.return_value = [self.row]
        metadata_response.raise_for_status.return_value = None
        metadata_client = MagicMock()
        metadata_client.__enter__.return_value = metadata_client
        metadata_client.__exit__.return_value = None
        metadata_client.get.return_value = metadata_response

        upstream = MagicMock()
        upstream.headers = {"content-length": str(MAX_DOWNLOAD_BYTES + 1)}
        upstream.raise_for_status.return_value = None
        stream_client = MagicMock()
        stream_client.build_request.return_value = "request"
        stream_client.send.return_value = upstream
        client_factory.side_effect = [metadata_client, stream_client]

        with self.assertRaises(HTTPException) as caught:
            download_media(self.settings, OWNER, ASSET)
        self.assertEqual(caught.exception.status_code, 413)
        upstream.close.assert_called_once()
        stream_client.close.assert_called_once()
        self.assertFalse(upstream.iter_bytes.called)

    @patch("app.services.media_download_service.MAX_DOWNLOAD_BYTES", 3)
    @patch("app.services.media_download_service.httpx.Client")
    def test_stops_unknown_length_stream_when_byte_limit_is_exceeded(self, client_factory):
        metadata_response = MagicMock()
        metadata_response.json.return_value = [self.row]
        metadata_response.raise_for_status.return_value = None
        metadata_client = MagicMock()
        metadata_client.__enter__.return_value = metadata_client
        metadata_client.__exit__.return_value = None
        metadata_client.get.return_value = metadata_response

        upstream = MagicMock()
        upstream.headers = {}
        upstream.raise_for_status.return_value = None
        upstream.iter_bytes.return_value = iter([b"abc", b"d"])
        stream_client = MagicMock()
        stream_client.build_request.return_value = "request"
        stream_client.send.return_value = upstream
        client_factory.side_effect = [metadata_client, stream_client]

        response = download_media(self.settings, OWNER, ASSET)
        async def collect_body():
            chunks = []
            async for chunk in response.body_iterator:
                chunks.append(chunk)
            return b"".join(chunks)

        with self.assertRaises(HTTPException) as caught:
            asyncio.run(collect_body())
        self.assertEqual(caught.exception.status_code, 413)
        upstream.close.assert_called_once()
        stream_client.close.assert_called_once()


    def test_rejects_noncanonical_storage_path_segments(self):
        from uuid import UUID

        invalid_paths = (
            f"{OWNER}/uploads/./private.png",
            f"{OWNER}/uploads//private.png",
            f"{OWNER}/uploads/private.png/",
            f"{OWNER}/uploads/../private/private.png",
        )
        for path in invalid_paths:
            with self.subTest(path=path), self.assertRaises(HTTPException):
                _storage_path_for_owner(path, UUID(OWNER))


if __name__ == "__main__":
    unittest.main()
