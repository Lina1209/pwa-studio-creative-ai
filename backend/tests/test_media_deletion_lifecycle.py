from datetime import datetime, timedelta, timezone
import unittest

from app.services.media_deletion_lifecycle import (
    AssetDeletionState,
    DeletionEvent,
    DeletionEventState,
    DeletionLifecycle,
    claim_deletion_event,
    finalize_deletion_event,
    request_deletion,
)


class MediaDeletionLifecycleTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 11, 30, 12, 0, tzinfo=timezone.utc)
        self.asset_id = "asset-1"
        self.owner_id = "owner-1"

    def test_request_creates_hidden_lifecycle_and_one_event(self):
        lifecycle, event, created = request_deletion(
            None, None, asset_id=self.asset_id, owner_id=self.owner_id,
            event_id="event-1", now=self.now,
        )
        self.assertTrue(created)
        self.assertEqual(lifecycle.state, AssetDeletionState.PENDING_STORAGE_DELETE)
        self.assertEqual(event.state, DeletionEventState.PENDING)

    def test_duplicate_request_is_idempotent(self):
        lifecycle, event, _ = request_deletion(
            None, None, asset_id=self.asset_id, owner_id=self.owner_id,
            event_id="event-1", now=self.now,
        )
        again_lifecycle, again_event, created = request_deletion(
            lifecycle, event, asset_id=self.asset_id, owner_id=self.owner_id,
            event_id="event-2", now=self.now + timedelta(seconds=1),
        )
        self.assertFalse(created)
        self.assertEqual(again_lifecycle, lifecycle)
        self.assertEqual(again_event, event)

    def test_owner_mismatch_is_rejected(self):
        lifecycle = DeletionLifecycle(self.asset_id, "different-owner")
        with self.assertRaises(ValueError):
            request_deletion(
                lifecycle, None, asset_id=self.asset_id, owner_id=self.owner_id,
                event_id="event-1", now=self.now,
            )

    def test_claim_and_expired_lease_fencing(self):
        _, event, _ = request_deletion(
            None, None, asset_id=self.asset_id, owner_id=self.owner_id,
            event_id="event-1", now=self.now,
        )
        first = claim_deletion_event(
            event, now=self.now, lease_token="lease-A", lease_seconds=30,
        )
        self.assertIsNotNone(first)
        self.assertIsNone(claim_deletion_event(
            first, now=self.now + timedelta(seconds=10),
            lease_token="lease-B", lease_seconds=30,
        ))
        second = claim_deletion_event(
            first, now=self.now + timedelta(seconds=31),
            lease_token="lease-B", lease_seconds=30,
        )
        self.assertEqual(second.lease_generation, first.lease_generation + 1)
        lifecycle = DeletionLifecycle(
            self.asset_id, self.owner_id, AssetDeletionState.PENDING_STORAGE_DELETE,
        )
        with self.assertRaises(ValueError):
            finalize_deletion_event(
                second, lifecycle, lease_token="lease-A",
                lease_generation=first.lease_generation, storage_status=204,
                now=self.now + timedelta(seconds=32),
            )

    def test_storage_404_completes_lifecycle(self):
        _, event, _ = request_deletion(
            None, None, asset_id=self.asset_id, owner_id=self.owner_id,
            event_id="event-1", now=self.now,
        )
        claimed = claim_deletion_event(
            event, now=self.now, lease_token="lease-A", lease_seconds=60,
        )
        lifecycle = DeletionLifecycle(
            self.asset_id, self.owner_id, AssetDeletionState.PENDING_STORAGE_DELETE,
        )
        done_event, done_lifecycle = finalize_deletion_event(
            claimed, lifecycle, lease_token="lease-A",
            lease_generation=claimed.lease_generation, storage_status=404,
            now=self.now + timedelta(seconds=1),
        )
        self.assertEqual(done_event.state, DeletionEventState.COMPLETED)
        self.assertEqual(done_lifecycle.state, AssetDeletionState.COMPLETED)

    def test_transient_failure_schedules_retry_and_keeps_asset_hidden(self):
        _, event, _ = request_deletion(
            None, None, asset_id=self.asset_id, owner_id=self.owner_id,
            event_id="event-1", now=self.now,
        )
        claimed = claim_deletion_event(
            event, now=self.now, lease_token="lease-A", lease_seconds=60,
        )
        lifecycle = DeletionLifecycle(
            self.asset_id, self.owner_id, AssetDeletionState.PENDING_STORAGE_DELETE,
        )
        retry_at = self.now + timedelta(minutes=1)
        retry_event, still_hidden = finalize_deletion_event(
            claimed, lifecycle, lease_token="lease-A",
            lease_generation=claimed.lease_generation, storage_status=503,
            now=self.now + timedelta(seconds=1), next_attempt_at=retry_at,
        )
        self.assertEqual(retry_event.state, DeletionEventState.RETRY)
        self.assertEqual(retry_event.available_at, retry_at)
        self.assertEqual(still_hidden.state, AssetDeletionState.PENDING_STORAGE_DELETE)

    def test_expired_lease_cannot_finalize(self):
        _, event, _ = request_deletion(
            None, None, asset_id=self.asset_id, owner_id=self.owner_id,
            event_id="event-1", now=self.now,
        )
        claimed = claim_deletion_event(
            event, now=self.now, lease_token="lease-A", lease_seconds=1,
        )
        lifecycle = DeletionLifecycle(
            self.asset_id, self.owner_id, AssetDeletionState.PENDING_STORAGE_DELETE,
        )
        with self.assertRaises(ValueError):
            finalize_deletion_event(
                claimed, lifecycle, lease_token="lease-A",
                lease_generation=claimed.lease_generation, storage_status=204,
                now=self.now + timedelta(seconds=2),
            )


if __name__ == "__main__":
    unittest.main()
