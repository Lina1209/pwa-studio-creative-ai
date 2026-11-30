import unittest
import uuid

from app.services.media_deletion_policy import (
    PRIVATE_MEDIA_BUCKET,
    StorageDeleteOutcome,
)
from app.services.media_deletion_storage_adapter import delete_private_media_object


class FakeStorageClient:
    def __init__(self, response=204, error=None):
        self.response = response
        self.error = error
        self.calls = []

    def delete_object(self, bucket, object_path):
        self.calls.append((bucket, object_path))
        if self.error:
            raise self.error
        return self.response


class MediaDeletionStorageAdapterTests(unittest.TestCase):
    def setUp(self):
        self.owner = str(uuid.uuid4())
        self.path = f"{self.owner}/uploads/{uuid.uuid4()}.png"

    def test_uses_fixed_bucket_and_canonical_database_path(self):
        client = FakeStorageClient(204)
        result = delete_private_media_object(
            client, owner_id=self.owner, object_path=self.path,
        )
        self.assertEqual(client.calls, [(PRIVATE_MEDIA_BUCKET, self.path)])
        self.assertEqual(result.decision.outcome, StorageDeleteOutcome.COMPLETED)
        self.assertEqual(result.status_code, 204)

    def test_404_is_success_for_crash_after_delete_before_finalize(self):
        client = FakeStorageClient(404)
        result = delete_private_media_object(
            client, owner_id=self.owner, object_path=self.path,
        )
        self.assertEqual(result.decision.outcome, StorageDeleteOutcome.COMPLETED)

    def test_invalid_or_cross_owner_path_is_rejected_before_storage_call(self):
        client = FakeStorageClient(204)
        with self.assertRaises(ValueError):
            delete_private_media_object(
                client,
                owner_id=self.owner,
                object_path=f"{uuid.uuid4()}/uploads/{uuid.uuid4()}.png",
            )
        self.assertEqual(client.calls, [])

    def test_transport_failure_returns_safe_retry_decision(self):
        client = FakeStorageClient(error=TimeoutError("sensitive response detail"))
        result = delete_private_media_object(
            client, owner_id=self.owner, object_path=self.path,
        )
        self.assertEqual(result.decision.outcome, StorageDeleteOutcome.RETRY)
        self.assertEqual(result.decision.reason, "storage_transport_failure")
        self.assertIsNone(result.status_code)
        self.assertNotIn("sensitive", result.decision.reason)

    def test_permission_response_requires_operator_action(self):
        client = FakeStorageClient(403)
        result = delete_private_media_object(
            client, owner_id=self.owner, object_path=self.path,
        )
        self.assertEqual(result.decision.outcome, StorageDeleteOutcome.OPERATOR_ACTION)

    def test_non_integer_adapter_response_fails_closed(self):
        client = FakeStorageClient("204")
        result = delete_private_media_object(
            client, owner_id=self.owner, object_path=self.path,
        )
        self.assertEqual(result.decision.outcome, StorageDeleteOutcome.OPERATOR_ACTION)
        self.assertIsNone(result.status_code)


if __name__ == "__main__":
    unittest.main()
