import random
import unittest
import uuid

from app.services.media_deletion_policy import (
    MAX_DELETE_ATTEMPTS,
    StorageDeleteOutcome,
    classify_storage_delete_status,
    exhausted_attempts,
    retry_delay_seconds,
    validate_media_object_path,
)


class MediaDeletionPolicyTests(unittest.TestCase):
    def setUp(self):
        self.owner = str(uuid.uuid4())
        self.object_path = f"{self.owner}/uploads/{uuid.uuid4()}.png"

    def test_accepts_only_canonical_server_generated_owner_path(self):
        self.assertEqual(validate_media_object_path(self.owner, self.object_path), self.object_path)

    def test_rejects_other_owner_and_traversal_paths(self):
        other_owner = str(uuid.uuid4())
        invalid_paths = [
            f"{other_owner}/uploads/{uuid.uuid4()}.png",
            f"{self.owner}/uploads/../{uuid.uuid4()}.png",
            f"/{self.owner}/uploads/{uuid.uuid4()}.png",
            f"{self.owner}//{uuid.uuid4()}.png",
            f"{self.owner}/uploads/%2e%2e%2fsecret.png",
            f"{self.owner}/uploads\\{uuid.uuid4()}.png",
            f"{self.owner}/uploads/{uuid.uuid4()}.png?download=1",
        ]
        for path in invalid_paths:
            with self.subTest(path=path), self.assertRaises(ValueError):
                validate_media_object_path(self.owner, path)

    def test_storage_404_is_idempotent_success(self):
        decision = classify_storage_delete_status(404)
        self.assertEqual(decision.outcome, StorageDeleteOutcome.COMPLETED)

    def test_transient_statuses_retry(self):
        for status in (408, 425, 429, 500, 502, 503, 599):
            with self.subTest(status=status):
                self.assertEqual(classify_storage_delete_status(status).outcome, StorageDeleteOutcome.RETRY)

    def test_permission_errors_require_operator_action(self):
        for status in (401, 403):
            with self.subTest(status=status):
                self.assertEqual(classify_storage_delete_status(status).outcome, StorageDeleteOutcome.OPERATOR_ACTION)

    def test_other_client_errors_are_dead_lettered(self):
        for status in (400, 405, 409, 422):
            with self.subTest(status=status):
                self.assertEqual(classify_storage_delete_status(status).outcome, StorageDeleteOutcome.DEAD_LETTER)

    def test_retry_delay_is_bounded_and_deterministic_with_injected_rng(self):
        for attempt in range(1, 12):
            delay = retry_delay_seconds(attempt, rng=random.Random(7))
            self.assertGreaterEqual(delay, 0)
            self.assertLessEqual(delay, 6 * 60 * 60)

    def test_attempt_exhaustion_is_explicit(self):
        self.assertFalse(exhausted_attempts(MAX_DELETE_ATTEMPTS - 1))
        self.assertTrue(exhausted_attempts(MAX_DELETE_ATTEMPTS))


if __name__ == "__main__":
    unittest.main()
