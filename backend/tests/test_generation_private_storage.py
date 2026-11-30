import unittest
from unittest.mock import MagicMock, patch

from app.core.config import Settings
from app.services.generation_private_storage import (
    SupabasePrivateStorageWriter,
    _validated_path,
)

OWNER = "11111111-1111-4111-8111-111111111111"
OBJECT = "22222222-2222-4222-8222-222222222222"
PATH = f"{OWNER}/generated/{OBJECT}.png"


class GenerationPrivateStorageTests(unittest.TestCase):
    def setUp(self):
        self.settings = Settings(
            supabase_url="https://example.supabase.co",
            supabase_service_role_key="server-only-test-key",
        )
        self.storage = SupabasePrivateStorageWriter(self.settings)

    def test_only_fixed_bucket_and_server_generated_owner_path_are_accepted(self):
        self.assertEqual(_validated_path("studio-media", PATH, "image/png"), PATH)
        for bucket, path in [
            ("public", PATH),
            ("studio-media", "../other/file.png"),
            ("studio-media", f"{OWNER}/uploads/{OBJECT}.png"),
            ("studio-media", f"{OWNER}/generated/{OBJECT}.jpg"),
        ]:
            with self.subTest(bucket=bucket, path=path):
                with self.assertRaises(ValueError):
                    _validated_path(bucket, path, "image/png")

    @patch("app.services.generation_private_storage.httpx.Client")
    def test_upload_uses_private_fixed_bucket_no_upsert_and_no_redirects(self, factory):
        client = MagicMock()
        client.__enter__.return_value = client
        client.__exit__.return_value = None
        client.post.return_value.raise_for_status.return_value = None
        factory.return_value = client

        self.storage.upload(
            bucket="studio-media",
            object_path=PATH,
            content_type="image/png",
            size_bytes=4,
            chunks=[b"data"],
        )

        factory.assert_called_once()
        self.assertFalse(factory.call_args.kwargs["follow_redirects"])
        call = client.post.call_args
        self.assertIn("/storage/v1/object/studio-media/", call.args[0])
        self.assertEqual(call.kwargs["headers"]["x-upsert"], "false")
        self.assertEqual(call.kwargs["headers"]["Content-Length"], "4")
        self.assertNotIn("public", call.args[0])

    @patch("app.services.generation_private_storage.httpx.Client")
    def test_stream_rejects_more_bytes_than_declared(self):
        with patch("app.services.generation_private_storage.httpx.Client") as factory:
            client = MagicMock()
            client.__enter__.return_value = client
            client.__exit__.return_value = None
            factory.return_value = client
            with self.assertRaises(ValueError):
                self.storage.upload(
                    bucket="studio-media", object_path=PATH, content_type="image/png",
                    size_bytes=4, chunks=[b"12345"],
                )
            factory.assert_called_once()
            streamed = client.post.call_args.kwargs["content"]
            with self.assertRaises(ValueError):
                list(streamed)

    def test_stream_rejects_fewer_bytes_than_declared(self):
        with patch("app.services.generation_private_storage.httpx.Client") as factory:
            client = MagicMock()
            client.__enter__.return_value = client
            client.__exit__.return_value = None
            factory.return_value = client
            with self.assertRaises(ValueError):
                self.storage.upload(
                    bucket="studio-media", object_path=PATH, content_type="image/png",
                    size_bytes=5, chunks=[b"1234"],
                )
            streamed = client.post.call_args.kwargs["content"]
            with self.assertRaises(ValueError):
                list(streamed)

    def test_stream_rejects_non_byte_chunks(self):
        with patch("app.services.generation_private_storage.httpx.Client") as factory:
            client = MagicMock()
            client.__enter__.return_value = client
            client.__exit__.return_value = None
            factory.return_value = client
            with self.assertRaises(ValueError):
                self.storage.upload(
                    bucket="studio-media", object_path=PATH, content_type="image/png",
                    size_bytes=4, chunks=["data"],
                )
            streamed = client.post.call_args.kwargs["content"]
            with self.assertRaises(ValueError):
                list(streamed)

    def test_delete_is_limited_to_one_validated_object(self, factory):
        client = MagicMock()
        client.__enter__.return_value = client
        client.__exit__.return_value = None
        client.delete.return_value.status_code = 204
        factory.return_value = client

        self.storage.delete(bucket="studio-media", object_path=PATH)
        self.assertEqual(client.delete.call_count, 1)
        self.assertIn("/storage/v1/object/studio-media/", client.delete.call_args.args[0])

    def test_invalid_path_is_rejected_before_network(self):
        with patch("app.services.generation_private_storage.httpx.Client") as factory:
            with self.assertRaises(ValueError):
                self.storage.delete(bucket="studio-media", object_path="../escape")
            factory.assert_not_called()


if __name__ == "__main__":
    unittest.main()
