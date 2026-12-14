import base64
import unittest
from unittest.mock import MagicMock, patch

from fastapi import HTTPException

from app.core.config import Settings
from app.services.video_reference_service import (
    MAX_REFERENCE_IMAGE_BYTES,
    _private_path,
    _validate_image,
    load_private_video_references,
)

OWNER = "11111111-1111-4111-8111-111111111111"
ASSET = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"


def png_bytes(width=640, height=640):
    data = bytearray(b"\x89PNG\r\n\x1a\n")
    data.extend(b"\x00\x00\x00\x0dIHDR")
    data.extend(width.to_bytes(4, "big"))
    data.extend(height.to_bytes(4, "big"))
    return bytes(data)


class PrivateVideoReferenceTests(unittest.TestCase):
    def setUp(self):
        self.settings = Settings(
            supabase_url="https://example.supabase.co",
            supabase_service_role_key="server-only-test-key",
        )

    def test_storage_path_is_confined_to_owner_folder(self):
        import uuid
        self.assertEqual(
            _private_path(f"{OWNER}/uploads/a.png", uuid.UUID(OWNER)),
            f"{OWNER}/uploads/a.png",
        )
        for path in (
            f"{OWNER}/../other/a.png",
            f"{OWNER}/uploads//a.png",
            f"other-user/uploads/a.png",
            f"/{OWNER}/uploads/a.png",
        ):
            with self.subTest(path=path), self.assertRaises(HTTPException):
                _private_path(path, uuid.UUID(OWNER))

    def test_png_signature_and_dimensions_are_validated(self):
        self.assertEqual(_validate_image(png_bytes(640, 480), "image/png"), (640, 480))
        with self.assertRaises(HTTPException):
            _validate_image(png_bytes(200, 200), "image/png")
        with self.assertRaises(HTTPException):
            _validate_image(b"not png", "image/png")

    @patch("app.services.video_reference_service.httpx.Client")
    def test_loads_private_image_as_base64_without_returning_storage_url(self, client_factory):
        metadata_response = MagicMock()
        metadata_response.json.return_value = [{
            "id": ASSET,
            "owner_id": OWNER,
            "storage_path": f"{OWNER}/uploads/reference.png",
            "file_type": "image/png",
        }]
        metadata_response.raise_for_status.return_value = None
        metadata_client = MagicMock()
        metadata_client.__enter__.return_value = metadata_client
        metadata_client.__exit__.return_value = None
        metadata_client.get.return_value = metadata_response

        image_data = png_bytes()
        upstream = MagicMock()
        upstream.status_code = 200
        upstream.headers = {"content-length": str(len(image_data))}
        upstream.raise_for_status.return_value = None
        upstream.iter_bytes.return_value = iter([image_data])
        storage_client = MagicMock()
        storage_client.build_request.return_value = "request"
        storage_client.send.return_value = upstream
        client_factory.side_effect = [metadata_client, storage_client]

        result = load_private_video_references(self.settings, OWNER, [ASSET])

        self.assertEqual(result[0]["asset_id"], ASSET)
        self.assertEqual(result[0]["mime_type"], "image/png")
        self.assertEqual(base64.b64decode(result[0]["base64"]), image_data)
        self.assertEqual((result[0]["width"], result[0]["height"]), (640, 640))
        self.assertNotIn("storage_path", result[0])
        self.assertNotIn("url", result[0])
        self.assertIn("/storage/v1/object/authenticated/studio-media/", storage_client.build_request.call_args.args[1])
        self.assertNotIn("sign", storage_client.build_request.call_args.args[1])
        upstream.close.assert_called_once()
        storage_client.close.assert_called_once()

    @patch("app.services.video_reference_service.httpx.Client")
    def test_foreign_or_missing_asset_fails_before_storage_access(self, client_factory):
        response = MagicMock()
        response.json.return_value = []
        response.raise_for_status.return_value = None
        client = MagicMock()
        client.__enter__.return_value = client
        client.__exit__.return_value = None
        client.get.return_value = response
        client_factory.return_value = client

        with self.assertRaises(HTTPException) as caught:
            load_private_video_references(self.settings, OWNER, [ASSET])
        self.assertEqual(caught.exception.status_code, 404)
        self.assertEqual(client_factory.call_count, 1)

    @patch("app.services.video_reference_service.httpx.Client")
    def test_rejects_webp_and_gif_before_storage_access(self, client_factory):
        response = MagicMock()
        response.json.return_value = [{
            "id": ASSET, "owner_id": OWNER,
            "storage_path": f"{OWNER}/uploads/reference.webp", "file_type": "image/webp",
        }]
        response.raise_for_status.return_value = None
        client = MagicMock()
        client.__enter__.return_value = client
        client.__exit__.return_value = None
        client.get.return_value = response
        client_factory.return_value = client

        with self.assertRaises(HTTPException) as caught:
            load_private_video_references(self.settings, OWNER, [ASSET])
        self.assertEqual(caught.exception.status_code, 415)
        self.assertEqual(client_factory.call_count, 1)

    @patch("app.services.video_reference_service.MAX_REFERENCE_IMAGE_BYTES", 8)
    @patch("app.services.video_reference_service.httpx.Client")
    def test_rejects_oversized_stream(self, client_factory):
        metadata_response = MagicMock()
        metadata_response.json.return_value = [{
            "id": ASSET, "owner_id": OWNER,
            "storage_path": f"{OWNER}/uploads/reference.png", "file_type": "image/png",
        }]
        metadata_response.raise_for_status.return_value = None
        metadata_client = MagicMock()
        metadata_client.__enter__.return_value = metadata_client
        metadata_client.__exit__.return_value = None
        metadata_client.get.return_value = metadata_response

        upstream = MagicMock()
        upstream.headers = {}
        upstream.raise_for_status.return_value = None
        upstream.iter_bytes.return_value = iter([b"123456789"])
        storage_client = MagicMock()
        storage_client.build_request.return_value = "request"
        storage_client.send.return_value = upstream
        client_factory.side_effect = [metadata_client, storage_client]

        with self.assertRaises(HTTPException) as caught:
            load_private_video_references(self.settings, OWNER, [ASSET])
        self.assertEqual(caught.exception.status_code, 413)
        upstream.close.assert_called_once()
        storage_client.close.assert_called_once()

    def test_limits_reference_count_and_duplicates(self):
        for ids in ([ASSET] * 2, [ASSET] * 11):
            with self.subTest(ids=len(ids)), self.assertRaises(HTTPException):
                load_private_video_references(self.settings, OWNER, ids)


if __name__ == "__main__":
    unittest.main()
