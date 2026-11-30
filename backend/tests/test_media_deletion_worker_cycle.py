import unittest
import uuid
from datetime import datetime, timezone

from app.services.media_deletion_lifecycle import (
    AssetDeletionState,
    DeletionEvent,
    DeletionEventState,
    DeletionLifecycle,
)
from app.services.media_deletion_policy import PRIVATE_MEDIA_BUCKET
from app.services.media_deletion_worker_cycle import (
    ClaimedDeletion,
    run_deletion_batch,
)


class FakeStorage:
    def __init__(self, status=204):
        self.status = status
        self.calls = []

    def delete_object(self, bucket, object_path):
        self.calls.append((bucket, object_path))
        return self.status


class FakeRepository:
    def __init__(self, items, commit_result=True):
        self.items = list(items)
        self.commit_result = commit_result
        self.claim_args = None
        self.commits = []

    def claim_batch(self, **kwargs):
        self.claim_args = kwargs
        return self.items[:kwargs["batch_size"]]

    def commit_finalization(self, **kwargs):
        self.commits.append(kwargs)
        return self.commit_result


def make_claim(path=None, state=DeletionEventState.PROCESSING, attempt=1):
    owner = str(uuid.uuid4())
    event = DeletionEvent(
        event_id="event-1",
        asset_id="asset-1",
        owner_id=owner,
        state=state,
        attempt_count=attempt,
        lease_token="lease-test",
        lease_expires_at=datetime(2026, 11, 30, 12, 2, tzinfo=timezone.utc),
        lease_generation=3,
    )
    lifecycle = DeletionLifecycle(
        "asset-1", owner, AssetDeletionState.PENDING_STORAGE_DELETE,
    )
    object_path = path or f"{owner}/uploads/{uuid.uuid4()}.png"
    return ClaimedDeletion(event, lifecycle, object_path)


class MediaDeletionWorkerCycleTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 11, 30, 12, 0, tzinfo=timezone.utc)

    def test_successful_cycle_uses_bounded_claim_and_completes(self):
        item = make_claim()
        repo, storage = FakeRepository([item]), FakeStorage(204)
        result = run_deletion_batch(
            repo, storage, now=self.now, batch_size=4, lease_seconds=90,
            lease_token_factory=lambda: "generated-token",
        )
        self.assertEqual(result.claimed, 1)
        self.assertEqual(result.completed, 1)
        self.assertEqual(storage.calls, [(PRIVATE_MEDIA_BUCKET, item.object_path)])
        self.assertEqual(repo.claim_args["batch_size"], 4)
        self.assertEqual(repo.claim_args["lease_seconds"], 90)
        self.assertEqual(repo.commits[0]["event"].state, DeletionEventState.COMPLETED)

    def test_storage_404_completes_after_prior_delete_before_finalize_crash(self):
        item = make_claim()
        repo, storage = FakeRepository([item]), FakeStorage(404)
        result = run_deletion_batch(repo, storage, now=self.now)
        self.assertEqual(result.completed, 1)

    def test_invalid_path_dead_letters_without_storage_call(self):
        item = make_claim(path="../escape.png")
        repo, storage = FakeRepository([item]), FakeStorage(204)
        result = run_deletion_batch(repo, storage, now=self.now)
        self.assertEqual(result.dead_lettered, 1)
        self.assertEqual(storage.calls, [])
        self.assertEqual(repo.commits[0]["event"].state, DeletionEventState.DEAD_LETTER)

    def test_transient_storage_failure_schedules_retry(self):
        item = make_claim()
        repo, storage = FakeRepository([item]), FakeStorage(503)
        result = run_deletion_batch(
            repo, storage, now=self.now, retry_delay_factory=lambda attempt: 45,
        )
        self.assertEqual(result.retry_scheduled, 1)
        self.assertEqual(
            repo.commits[0]["event"].available_at,
            self.now.replace(second=45),
        )

    def test_zero_jitter_still_schedules_a_future_retry(self):
        item = make_claim()
        repo, storage = FakeRepository([item]), FakeStorage(503)
        result = run_deletion_batch(
            repo, storage, now=self.now, retry_delay_factory=lambda attempt: 0,
        )
        self.assertEqual(result.retry_scheduled, 1)
        self.assertEqual(
            repo.commits[0]["event"].available_at,
            self.now.replace(second=1),
        )

    def test_retry_exhaustion_moves_asset_to_dead_letter(self):
        item = make_claim(attempt=8)
        repo, storage = FakeRepository([item]), FakeStorage(503)
        result = run_deletion_batch(repo, storage, now=self.now)
        self.assertEqual(result.dead_lettered, 1)
        self.assertEqual(
            repo.commits[0]["event"].state,
            DeletionEventState.DEAD_LETTER,
        )
        self.assertEqual(
            repo.commits[0]["lifecycle"].state,
            AssetDeletionState.DEAD_LETTER,
        )

    def test_lost_lease_does_not_count_as_success(self):
        item = make_claim()
        repo, storage = FakeRepository([item], commit_result=False), FakeStorage(204)
        result = run_deletion_batch(repo, storage, now=self.now)
        self.assertEqual(result.stale_or_lost_lease, 1)
        self.assertEqual(result.completed, 0)

    def test_batch_bounds_are_enforced(self):
        with self.assertRaises(ValueError):
            run_deletion_batch(FakeRepository([]), FakeStorage(), now=self.now, batch_size=101)


if __name__ == "__main__":
    unittest.main()
