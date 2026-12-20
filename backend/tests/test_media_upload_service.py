import io
import unittest
from uuid import UUID
from unittest.mock import MagicMock, patch

import httpx
from fastapi import HTTPException

from app.core.config import Settings
from app.services.media_upload_service import (
    MAX_UPLOAD_BYTES,
    _clean_filename,
    _validate_signature,
    upload_media,
)

OWNER = "11111111-1111-4111-8111-111111111111"


class OversizedFile:
    def seek(self, offset, whence=0):
        return None

    def tell(self):
        return MAX_UPLOAD_BYTES + 1

    def read(self, size=-1):
        return b""


class MediaUploadTests(unittest.TestCase):
    def setUp(self):
        self.settings = Settings(
            supabase_url="https://example.supabase.co",
            supabase_service_role_key="eyJtest-server-key",
        )
        self.png = b"\x89PNG\r\n\x1a\n" + b"test-payload"

        self.reserve_patch = patch(
            "app.services.media_upload_service._reserve_upload",
            return_value={"created": True, "state": "uploading", "object_path": f"{OWNER}/uploads/test.png"},
        )
        self.state_patch = patch("app.services.media_upload_service._set_upload_state", return_value=True)
        self.reserve_mock = self.reserve_patch.start()
        self.state_mock = self.state_patch.start()

    def tearDown(self):
        self.reserve_patch.stop()
        self.state_patch.stop()

    def test_in_progress_idempotency_key_never_starts_second_storage_upload(self):
        self.reserve_mock.return_value = {
            "created": False, "state": "uploading", "object_path": f"{OWNER}/uploads/original.png"
        }
        with patch("app.services.media_upload_service.httpx.Client") as client_factory:
            with self.assertRaises(HTTPException) as caught:
                upload_media(
                    self.settings, OWNER, io.BytesIO(self.png), "holiday.png", "image/png",
                    idempotency_key="upload-key-0001",
                )
        self.assertEqual(caught.exception.status_code, 409)
        client_factory.assert_not_called()

    def test_completed_idempotency_key_returns_original_asset_without_storage_post(self):
        expected = {"id": "asset-existing", "file_name": "holiday.png"}
        self.reserve_mock.return_value = {
            "created": False, "state": "completed", "media_asset_id": "asset-existing"
        }
        with patch("app.services.media_upload_service._get_asset", return_value=expected) as get_asset:
            result = upload_media(
                self.settings, OWNER, io.BytesIO(self.png), "holiday.png", "image/png",
                idempotency_key="upload-key-0002",
            )
        self.assertEqual(result, expected)
        get_asset.assert_called_once_with(self.settings, UUID(OWNER), "asset-existing")

    def test_invalid_idempotency_key_is_rejected_before_reservation(self):
        with self.assertRaises(HTTPException) as caught:
            upload_media(
                self.settings, OWNER, io.BytesIO(self.png), "holiday.png", "image/png",
                idempotency_key="short",
            )
        self.assertEqual(caught.exception.status_code, 400)
        self.reserve_mock.assert_not_called()

    def test_filename_is_display_safe_and_not_used_as_storage_path(self):
        self.assertEqual(_clean_filename("../../private\\\\photo.png"), "photo.png")
        self.assertEqual(_clean_filename(""), "upload")

    def test_signature_check_rejects_mime_spoofing(self):
        with self.assertRaises(HTTPException) as caught:
            _validate_signature(io.BytesIO(b"not a png"), "image/png")
        self.assertEqual(caught.exception.status_code, 415)

    def test_supported_audio_container_signatures_are_accepted(self):
        samples = {
            "audio/mpeg": b"ID3" + b"\x00" * 12,
            "audio/wav": b"RIFF" + b"\x00" * 4 + b"WAVE" + b"\x00" * 12,
            "audio/ogg": b"OggS" + b"\x00" * 12,
            "audio/mp4": b"\x00\x00\x00\x18ftypM4A " + b"\x00" * 8,
            "audio/webm": b"\x1a\x45\xdf\xa3" + b"\x00" * 12,
        }
        for content_type, payload in samples.items():
            with self.subTest(content_type=content_type):
                _validate_signature(io.BytesIO(payload), content_type)

    def test_audio_upload_rejects_a_mismatched_container_signature(self):
        with self.assertRaises(HTTPException) as caught:
            _validate_signature(io.BytesIO(self.png), "audio/mpeg")
        self.assertEqual(caught.exception.status_code, 415)

    def test_oversized_file_is_rejected_before_storage(self):
        with self.assertRaises(HTTPException) as caught:
            upload_media(self.settings, OWNER, OversizedFile(), "large.png", "image/png")
        self.assertEqual(caught.exception.status_code, 413)

    def test_empty_file_is_rejected_before_storage(self):
        with self.assertRaises(HTTPException) as caught:
            upload_media(self.settings, OWNER, io.BytesIO(b""), "empty.png", "image/png")
        self.assertEqual(caught.exception.status_code, 400)

    def test_non_byte_upload_stream_is_rejected(self):
        class InvalidStream:
            def seek(self, offset, whence=0):
                return 0

            def read(self, size=-1):
                return "not-bytes"

        with self.assertRaises(HTTPException) as caught:
            upload_media(self.settings, OWNER, InvalidStream(), "invalid.png", "image/png")
        self.assertEqual(caught.exception.status_code, 400)

    @patch("app.services.media_upload_service._project_is_owned", return_value=False)
    def test_upload_rejects_project_not_owned_before_storage(self, project_check):
        with self.assertRaises(HTTPException) as caught:
            upload_media(
                self.settings, OWNER, io.BytesIO(self.png), "holiday.png", "image/png",
                "22222222-2222-4222-8222-222222222222",
            )
        self.assertEqual(caught.exception.status_code, 404)
        project_check.assert_called_once()

    @patch("app.services.media_upload_service.httpx.Client")
    def test_upload_streams_to_private_bucket_and_saves_legacy_metadata(self, client_factory):
        client = MagicMock()
        client.__enter__.return_value = client
        client.__exit__.return_value = None
        storage_response = MagicMock()
        storage_response.raise_for_status.return_value = None
        metadata_response = MagicMock()
        metadata_response.raise_for_status.return_value = None
        metadata_response.json.return_value = [{
            "id": "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
            "project_id": None,
            "file_name": "holiday.png",
            "file_type": "image/png",
            "created_at": "2026-11-30T00:00:00+00:00",
            "metadata": {"size_bytes": len(self.png), "category": "image", "moderation_status": "pending"},
        }]
        streamed_upload = []
        def post_side_effect(url, **kwargs):
            if "/storage/v1/object/" in url:
                streamed_upload.append(b"".join(kwargs["content"]))
                return storage_response
            return metadata_response

        client.post.side_effect = post_side_effect
        client_factory.return_value = client

        result = upload_media(
            self.settings, OWNER, io.BytesIO(self.png), "../../holiday.png", "image/png"
        )

        self.assertEqual(result["file_name"], "holiday.png")
        self.assertEqual(result["metadata"]["moderation_status"], "pending")
        self.assertNotIn("storage_path", result)
        metadata_call = client.post.call_args_list[1]
        uploaded_metadata = metadata_call.kwargs["json"]["metadata"]
        self.assertEqual(uploaded_metadata["provenance"]["creator_user_id"], OWNER)
        self.assertEqual(uploaded_metadata["provenance"]["created_by_user_id"], OWNER)
        self.assertEqual(uploaded_metadata["provenance"]["studio"], "media_library")
        self.assertEqual(uploaded_metadata["provenance"]["origin"], "uploaded")
        self.assertIs(uploaded_metadata["provenance"]["rights_confirmed"], False)
        self.assertEqual(client.post.call_count, 2)
        storage_call = client.post.call_args_list[0]
        self.assertIn("/storage/v1/object/studio-media/", storage_call.args[0])
        self.assertEqual(storage_call.kwargs["headers"]["Content-Length"], str(len(self.png)))
        self.assertEqual(storage_call.kwargs["headers"]["Content-Type"], "image/png")
        self.assertEqual(streamed_upload, [self.png])
        metadata_payload = client.post.call_args_list[1].kwargs["json"]
        self.assertEqual(metadata_payload["owner_id"], OWNER)
        self.assertEqual(metadata_payload["storage_path"].split("/")[0], OWNER)
        self.assertEqual(metadata_payload["file_name"], "holiday.png")
        provenance = metadata_payload["metadata"]["provenance"]
        self.assertEqual(provenance["creator_user_id"], OWNER)
        self.assertEqual(provenance["created_by_user_id"], OWNER)
        self.assertEqual(provenance["studio"], "media_library")
        self.assertEqual(provenance["origin"], "uploaded")
        self.assertFalse(provenance["rights_confirmed"])

    @patch("app.services.media_upload_service.httpx.Client")
    def test_upload_uses_secret_key_without_bearer_for_storage_and_metadata(self, client_factory):
        settings = Settings(
            supabase_url="https://example.supabase.co",
            supabase_service_role_key="sb_secret_upload_test",
        )
        client = MagicMock()
        client.__enter__.return_value = client
        client.__exit__.return_value = None
        storage_response = MagicMock()
        storage_response.raise_for_status.return_value = None
        metadata_response = MagicMock()
        metadata_response.raise_for_status.return_value = None
        metadata_response.json.return_value = [{
            "id": "cccccccc-cccc-4ccc-8ccc-cccccccccccc",
            "project_id": None,
            "file_name": "secret-key.png",
            "file_type": "image/png",
            "created_at": "2026-12-07T00:00:00+00:00",
            "metadata": {"size_bytes": len(self.png), "category": "image"},
        }]
        client.post.side_effect = [storage_response, metadata_response]
        client_factory.return_value = client

        result = upload_media(
            settings, OWNER, io.BytesIO(self.png), "secret-key.png", "image/png"
        )

        self.assertEqual(result["file_name"], "secret-key.png")
        self.assertEqual(client.post.call_count, 2)
        for call in client.post.call_args_list:
            headers = call.kwargs["headers"]
            self.assertEqual(headers["apikey"], "sb_secret_upload_test")
            self.assertNotIn("Authorization", headers)

    @patch("app.services.media_upload_service.httpx.Client")
    def test_upload_uses_the_exact_snapshot_that_was_signature_checked(self, client_factory):
        source = io.BytesIO(self.png)
        client = MagicMock()
        client.__enter__.return_value = client
        client.__exit__.return_value = None
        storage_response = MagicMock()
        storage_response.raise_for_status.return_value = None
        metadata_response = MagicMock()
        metadata_response.raise_for_status.return_value = None
        metadata_response.json.return_value = [{
            "id": "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb",
            "project_id": None,
            "file_name": "mutable.png",
            "file_type": "image/png",
            "created_at": "2026-11-30T00:00:00+00:00",
            "metadata": {"size_bytes": len(self.png), "category": "image", "moderation_status": "pending"},
        }]

        def post_side_effect(url, **kwargs):
            if "/storage/v1/object/" in url:
                # Simulate the original upload stream changing after validation,
                # but before the HTTP client consumes the request body.
                source.seek(0)
                source.write(b"X" * len(self.png))
                source.truncate()
                self.assertEqual(b"".join(kwargs["content"]), self.png)
                return storage_response
            return metadata_response

        client.post.side_effect = post_side_effect
        client_factory.return_value = client

        result = upload_media(
            self.settings, OWNER, source, "mutable.png", "image/png"
        )

        self.assertEqual(result["metadata"]["size_bytes"], len(self.png))
        self.assertEqual(client.post.call_count, 2)

    @patch("app.services.media_upload_service.httpx.Client")
    def test_failed_metadata_insert_is_queued_for_durable_recovery(self, client_factory):
        client = MagicMock()
        client.__enter__.return_value = client
        client.__exit__.return_value = None
        ok = MagicMock()
        ok.raise_for_status.return_value = None
        failed = MagicMock()
        failed.raise_for_status.side_effect = RuntimeError("db failed")
        client.post.side_effect = [ok, failed]
        client.delete.return_value.raise_for_status.return_value = None
        client_factory.return_value = client

        with self.assertRaises(HTTPException):
            upload_media(self.settings, OWNER, io.BytesIO(self.png), "holiday.png", "image/png")
        client.delete.assert_not_called()

    @patch("app.services.media_upload_service.httpx.Client")
    def test_storage_timeout_is_queued_for_durable_recovery(self, client_factory):
        client = MagicMock()
        client.__enter__.return_value = client
        client.__exit__.return_value = None
        client.post.side_effect = httpx.ReadTimeout("simulated ambiguous timeout")
        client.delete.return_value.raise_for_status.return_value = None
        client_factory.return_value = client

        with self.assertRaises(HTTPException) as caught:
            upload_media(self.settings, OWNER, io.BytesIO(self.png), "holiday.png", "image/png")

        self.assertEqual(caught.exception.status_code, 502)
        client.delete.assert_not_called()


    @patch("app.services.media_upload_service.httpx.Client")
    def test_storage_failure_never_attempts_metadata_insert(self, client_factory):
        client = MagicMock()
        client.__enter__.return_value = client
        client.__exit__.return_value = None
        failed = MagicMock()
        failed.raise_for_status.side_effect = httpx.HTTPStatusError(
            "storage unavailable", request=MagicMock(), response=MagicMock(status_code=503)
        )
        client.post.return_value = failed
        client.delete.return_value.raise_for_status.return_value = None
        client_factory.return_value = client

        with self.assertRaises(HTTPException) as caught:
            upload_media(self.settings, OWNER, io.BytesIO(self.png), "holiday.png", "image/png")

        self.assertEqual(caught.exception.status_code, 502)
        self.assertEqual(client.post.call_count, 1)
        self.assertIn("/storage/v1/object/studio-media/", client.post.call_args.args[0])
        client.delete.assert_not_called()

    @patch("app.services.media_upload_service.httpx.Client")
    def test_ambiguous_timeout_is_recorded_for_recovery_without_delete(self, client_factory):
        client = MagicMock()
        client.__enter__.return_value = client
        client.__exit__.return_value = None
        client.post.side_effect = httpx.ReadTimeout("ambiguous storage timeout")
        client_factory.return_value = client

        with self.assertRaises(HTTPException) as caught:
            upload_media(self.settings, OWNER, io.BytesIO(self.png), "holiday.png", "image/png")

        self.assertEqual(caught.exception.status_code, 502)
        client.delete.assert_not_called()
        self.state_mock.assert_called_once()

    @patch("app.services.media_upload_service.httpx.Client")
    def test_empty_metadata_response_is_queued_for_recovery(self, client_factory):
        client = MagicMock()
        client.__enter__.return_value = client
        client.__exit__.return_value = None
        stored = MagicMock()
        stored.raise_for_status.return_value = None
        metadata = MagicMock()
        metadata.raise_for_status.return_value = None
        metadata.json.return_value = []
        client.post.side_effect = [stored, metadata]
        client.delete.return_value.raise_for_status.return_value = None
        client_factory.return_value = client

        with self.assertRaises(HTTPException) as caught:
            upload_media(self.settings, OWNER, io.BytesIO(self.png), "holiday.png", "image/png")

        self.assertEqual(caught.exception.status_code, 503)
        self.assertEqual(client.post.call_count, 2)
        client.delete.assert_not_called()


if __name__ == "__main__":
    unittest.main()
