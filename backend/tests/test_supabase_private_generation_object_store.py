import hashlib
import unittest
from unittest.mock import Mock

import httpx

from app.core.config import Settings
from app.services.generation_output_persistence import PrivateStorageReceipt
from app.services.supabase_private_generation_object_store import (
    SupabaseGenerationStorageError, SupabasePrivateGenerationObjectStore,
)


class PrivateGenerationObjectStoreTests(unittest.TestCase):
    def setUp(self):
        self.content = b"\x89PNG\r\n\x1a\nsynthetic-test-image"
        self.digest = hashlib.sha256(self.content).hexdigest()
        self.key = f"generated/owner-1/job-1/{self.digest}.png"
        self.settings = Settings(
            supabase_url="https://example.supabase.co",
            supabase_service_role_key="sb_secret_test_only",
        )

    def test_uploads_to_private_bucket_with_server_only_auth_and_no_public_url(self):
        response = httpx.Response(200)
        request = Mock(return_value=response)
        store = SupabasePrivateGenerationObjectStore(self.settings, request=request)
        receipt = store.put_private(
            storage_key=self.key, content=self.content, mime_type="image/png",
            idempotency_key="generation-output:job-1:" + self.digest,
        )
        self.assertEqual(receipt, PrivateStorageReceipt(
            self.key, self.digest, len(self.content), "image/png",
        ))
        args, kwargs = request.call_args
        self.assertEqual(args[0], "POST")
        self.assertEqual(args[1], "https://example.supabase.co/storage/v1/object/studio-media/" + self.key)
        self.assertEqual(kwargs["content"], self.content)
        self.assertEqual(kwargs["headers"]["apikey"], "sb_secret_test_only")
        self.assertNotIn("Authorization", kwargs["headers"])
        self.assertEqual(kwargs["headers"]["x-upsert"], "true")
        self.assertNotIn("public", args[1])

    def test_legacy_service_role_jwt_uses_bearer_header(self):
        jwt = "eyJ" + "a" * 20 + "." + "b" * 20 + "." + "c" * 20
        request = Mock(return_value=httpx.Response(201))
        store = SupabasePrivateGenerationObjectStore(
            Settings(supabase_url="https://example.supabase.co", supabase_service_role_key=jwt),
            request=request,
        )
        store.put_private(storage_key=self.key, content=self.content,
                          mime_type="image/png", idempotency_key="retry")
        self.assertEqual(request.call_args.kwargs["headers"]["Authorization"], f"Bearer {jwt}")

    def test_rejects_noncanonical_path_and_digest_before_network(self):
        request = Mock()
        store = SupabasePrivateGenerationObjectStore(self.settings, request=request)
        with self.assertRaises(SupabaseGenerationStorageError):
            store.put_private(storage_key="public/file.png", content=self.content,
                              mime_type="image/png", idempotency_key="x")
        with self.assertRaises(SupabaseGenerationStorageError):
            store.put_private(storage_key=self.key, content=b"different",
                              mime_type="image/png", idempotency_key="x")
        request.assert_not_called()

    def test_rejects_format_not_allowed_by_existing_bucket(self):
        request = Mock()
        store = SupabasePrivateGenerationObjectStore(self.settings, request=request)
        flac = b"fLaC" + b"synthetic"
        digest = hashlib.sha256(flac).hexdigest()
        with self.assertRaises(SupabaseGenerationStorageError):
            store.put_private(
                storage_key=f"generated/owner-1/job-1/{digest}.flac",
                content=flac, mime_type="audio/flac", idempotency_key="x",
            )
        request.assert_not_called()

    def test_rejects_missing_credentials_and_http_failure_without_body_leak(self):
        store = SupabasePrivateGenerationObjectStore(Settings(), request=Mock())
        with self.assertRaises(SupabaseGenerationStorageError):
            store.put_private(storage_key=self.key, content=self.content,
                              mime_type="image/png", idempotency_key="x")
        request = Mock(return_value=httpx.Response(403, text="secret diagnostic"))
        store = SupabasePrivateGenerationObjectStore(self.settings, request=request)
        with self.assertRaisesRegex(SupabaseGenerationStorageError, "HTTP 403") as error:
            store.put_private(storage_key=self.key, content=self.content,
                              mime_type="image/png", idempotency_key="x")
        self.assertNotIn("secret diagnostic", str(error.exception))


if __name__ == "__main__":
    unittest.main()
