import unittest
from uuid import UUID

from fastapi import HTTPException

from app.services.media_preview_service import (
    MAX_PREVIEW_BYTES,
    _parse_range,
    _safe_path,
)

OWNER = UUID("11111111-1111-4111-8111-111111111111")


class PrivateMediaPreviewValidationTests(unittest.TestCase):
    def test_accepts_closed_open_ended_and_suffix_ranges(self):
        self.assertEqual(_parse_range("bytes=0-99"), "bytes=0-99")
        self.assertEqual(_parse_range("bytes=100-"), "bytes=100-")
        self.assertEqual(_parse_range("bytes=-20"), "bytes=-20")
        self.assertIsNone(_parse_range(None))

    def test_rejects_invalid_and_oversized_ranges(self):
        huge_number = "9" * 5000
        for value in ("items=0-1", "bytes=-0", "bytes=20-10", f"bytes=-{MAX_PREVIEW_BYTES + 1}", f"bytes=0-{MAX_PREVIEW_BYTES}", "bytes=-", f"bytes={huge_number}-", f"bytes=-{huge_number}"):
            with self.subTest(value=value), self.assertRaises(HTTPException) as caught:
                _parse_range(value)
            self.assertEqual(caught.exception.status_code, 416)

    def test_storage_path_is_confined_to_authenticated_owner(self):
        self.assertEqual(
            _safe_path(f"{OWNER}/uploads/private.mp4", OWNER),
            f"{OWNER}/uploads/private.mp4",
        )
        for value in (
            "22222222-2222-4222-8222-222222222222/uploads/private.mp4",
            f"{OWNER}/../other/private.mp4",
            f"/{OWNER}/uploads/private.mp4",
            f"{OWNER}\\\\uploads\\\\private.mp4",
        ):
            with self.subTest(value=value), self.assertRaises(HTTPException) as caught:
                _safe_path(value, OWNER)
            self.assertEqual(caught.exception.status_code, 404)




class PrivateMediaPreviewIntegrationTests(unittest.TestCase):
    def _settings(self):
        from app.core.config import Settings
        return Settings(
            supabase_url="https://project.example.supabase.co",
            supabase_service_role_key="eyJhbGciOiJIUzI1NiJ9.payload.signature",
        )

    def _mock_clients(self, rows, storage_status=200, storage_headers=None):
        from unittest.mock import MagicMock
        metadata_response = MagicMock()
        metadata_response.json.return_value = rows
        metadata_response.raise_for_status.return_value = None
        metadata_client = MagicMock()
        metadata_client.__enter__.return_value = metadata_client
        metadata_client.get.return_value = metadata_response

        upstream = MagicMock()
        upstream.status_code = storage_status
        upstream.headers = storage_headers or {"content-length": "4"}
        upstream.iter_bytes.return_value = iter([b"data"])
        storage_client = MagicMock()
        storage_client.build_request.side_effect = lambda method, url, headers: {
            "method": method, "url": url, "headers": headers
        }
        storage_client.send.return_value = upstream
        return metadata_client, storage_client, metadata_response, upstream

    def test_preview_uses_owner_filtered_metadata_and_private_storage_proxy(self):
        from unittest.mock import patch
        from app.services.media_preview_service import preview_media

        asset_id = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
        path = f"{OWNER}/uploads/clip one.mp4"
        clients = self._mock_clients(
            [{"id": asset_id, "storage_path": path, "file_type": "video/mp4"}],
            storage_headers={"content-length": "4", "content-range": "bytes 0-3/4"},
            storage_status=206,
        )
        with patch("app.services.media_preview_service.httpx.Client", side_effect=clients[:2]):
            response = preview_media(self._settings(), str(OWNER), asset_id, "bytes=0-3")

        query = clients[0].get.call_args.kwargs["params"]
        self.assertEqual(query["owner_id"], f"eq.{OWNER}")
        self.assertEqual(query["id"], f"eq.{asset_id}")
        self.assertEqual(clients[0].get.call_args.kwargs["headers"]["apikey"],
                         self._settings().supabase_service_role_key)
        request = clients[1].build_request.call_args
        self.assertIn("/storage/v1/object/authenticated/studio-media/", request.args[1])
        self.assertIn("clip%20one.mp4", request.args[1])
        self.assertEqual(request.kwargs["headers"]["Range"], "bytes=0-3")
        self.assertEqual(response.status_code, 206)
        self.assertEqual(response.media_type, "video/mp4")
        self.assertEqual(response.headers["cache-control"], "private, no-store, max-age=0")
        self.assertEqual(response.headers["x-content-type-options"], "nosniff")

    def test_range_request_rejects_storage_response_that_ignores_range(self):
        from unittest.mock import patch
        from app.services.media_preview_service import preview_media

        clients = self._mock_clients([
            {"id": "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
             "storage_path": f"{OWNER}/uploads/clip.mp4", "file_type": "video/mp4"}
        ], storage_status=200, storage_headers={"content-length": "4"})
        with patch("app.services.media_preview_service.httpx.Client", side_effect=clients[:2]):
            with self.assertRaises(HTTPException) as caught:
                preview_media(self._settings(), str(OWNER),
                              "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa", "bytes=0-3")
        self.assertEqual(caught.exception.status_code, 502)
        clients[3].close.assert_called_once()
        clients[1].close.assert_called_once()

    def test_suffix_and_open_ended_ranges_are_forwarded_without_rewriting(self):
        from unittest.mock import patch
        from app.services.media_preview_service import preview_media

        for requested in ("bytes=-20", "bytes=100-"):
            with self.subTest(requested=requested):
                clients = self._mock_clients([
                    {"id": "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
                     "storage_path": f"{OWNER}/uploads/clip.mp4", "file_type": "video/mp4"}
                ], storage_status=206,
                   storage_headers={"content-length": "20", "content-range": "bytes 80-99/100"})
                with patch("app.services.media_preview_service.httpx.Client", side_effect=clients[:2]):
                    preview_media(self._settings(), str(OWNER),
                                  "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa", requested)
                forwarded = clients[1].build_request.call_args.kwargs["headers"]["Range"]
                self.assertEqual(forwarded, requested)

    def test_foreign_owner_storage_path_is_rejected_before_storage_fetch(self):
        from unittest.mock import patch
        from app.services.media_preview_service import preview_media

        foreign_path = "22222222-2222-4222-8222-222222222222/uploads/secret.mp4"
        clients = self._mock_clients([
            {"id": "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
             "storage_path": foreign_path, "file_type": "video/mp4"}
        ])
        with patch("app.services.media_preview_service.httpx.Client", side_effect=clients[:2]):
            with self.assertRaises(HTTPException) as caught:
                preview_media(self._settings(), str(OWNER),
                              "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa")
        self.assertEqual(caught.exception.status_code, 404)
        clients[1].send.assert_not_called()

    def test_unsupported_mime_is_rejected_before_storage_fetch(self):
        from unittest.mock import patch
        from app.services.media_preview_service import preview_media

        clients = self._mock_clients([
            {"id": "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
             "storage_path": f"{OWNER}/uploads/file.svg", "file_type": "image/svg+xml"}
        ])
        with patch("app.services.media_preview_service.httpx.Client", side_effect=clients[:2]):
            with self.assertRaises(HTTPException) as caught:
                preview_media(self._settings(), str(OWNER),
                              "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa")
        self.assertEqual(caught.exception.status_code, 415)
        clients[1].send.assert_not_called()

    def test_oversized_storage_response_is_rejected(self):
        from unittest.mock import patch
        from app.services.media_preview_service import preview_media

        clients = self._mock_clients([
            {"id": "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
             "storage_path": f"{OWNER}/uploads/large.mp4", "file_type": "video/mp4"}
        ], storage_headers={"content-length": str(MAX_PREVIEW_BYTES + 1)})
        with patch("app.services.media_preview_service.httpx.Client", side_effect=clients[:2]):
            with self.assertRaises(HTTPException) as caught:
                preview_media(self._settings(), str(OWNER),
                              "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa")
        self.assertEqual(caught.exception.status_code, 413)
        clients[1].close.assert_called_once()
        clients[3].close.assert_called_once()


    def test_missing_or_foreign_asset_metadata_returns_not_found_before_storage_fetch(self):
        from unittest.mock import patch
        from app.services.media_preview_service import preview_media

        clients = self._mock_clients([])
        with patch("app.services.media_preview_service.httpx.Client", side_effect=clients[:2]):
            with self.assertRaises(HTTPException) as caught:
                preview_media(self._settings(), str(OWNER),
                              "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa")
        self.assertEqual(caught.exception.status_code, 404)
        clients[1].send.assert_not_called()

    def test_invalid_range_is_rejected_before_storage_client_is_created(self):
        from unittest.mock import patch
        from app.services.media_preview_service import preview_media

        clients = self._mock_clients([
            {"id": "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
             "storage_path": f"{OWNER}/uploads/clip.mp4", "file_type": "video/mp4"}
        ])
        with patch("app.services.media_preview_service.httpx.Client", side_effect=clients[:1]) as client_factory:
            with self.assertRaises(HTTPException) as caught:
                preview_media(self._settings(), str(OWNER),
                              "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa", "bytes=bad")
        self.assertEqual(caught.exception.status_code, 416)
        self.assertEqual(client_factory.call_count, 1)


if __name__ == "__main__":
    unittest.main()
