"""PostgreSQL repository tests against the disposable CI fixture only."""
from __future__ import annotations

import os
import unittest
import uuid
from datetime import datetime, timedelta, timezone

try:
    import psycopg
except ImportError:  # pragma: no cover
    psycopg = None

from app.services.media_deletion_lifecycle import (
    AssetDeletionState,
    DeletionEventState,
    finalize_deletion_event,
)
from app.services.media_deletion_postgres_repository import PostgresMediaDeletionRepository


DATABASE_URL = os.getenv("MEDIA_DELETE_TEST_DATABASE_URL")


@unittest.skipUnless(psycopg is not None and DATABASE_URL, "requires disposable PostgreSQL test database")
class MediaDeletionPostgresRepositoryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        fixture = __import__("pathlib").Path(__file__).parent / "fixtures" / "media_deletion_outbox_schema.sql"
        with psycopg.connect(DATABASE_URL, autocommit=True) as conn:
            conn.execute(fixture.read_text(encoding="utf-8"))

    def setUp(self):
        with psycopg.connect(DATABASE_URL) as conn:
            conn.execute("TRUNCATE media_delete_test.outbox, media_delete_test.lifecycle, media_delete_test.assets CASCADE")
        self.now = datetime.now(timezone.utc)
        self.repo = PostgresMediaDeletionRepository(lambda: psycopg.connect(DATABASE_URL))

    def seed(self, *, state="pending", expires=None):
        owner, asset, event = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
        with psycopg.connect(DATABASE_URL) as conn:
            conn.execute(
                "INSERT INTO media_delete_test.assets(id, owner_id, object_path) VALUES (%s,%s,%s)",
                (asset, owner, f"{owner}/uploads/{uuid.uuid4()}.png"),
            )
            conn.execute(
                "INSERT INTO media_delete_test.lifecycle(asset_id,owner_id,state) VALUES (%s,%s,'pending_storage_delete')",
                (asset, owner),
            )
            conn.execute(
                "INSERT INTO media_delete_test.outbox(id,asset_id,owner_id,state,available_at,lease_token,lease_expires_at,lease_generation) "
                "VALUES (%s,%s,%s,%s,%s,%s,%s,4)",
                (event, asset, owner, state, self.now - timedelta(seconds=1),
                 "expired-token" if state == "processing" else None, expires),
            )
        return str(owner), str(asset), str(event)

    def test_claims_one_event_with_new_token_and_generation(self):
        owner, asset, event_id = self.seed()
        claimed = self.repo.claim_batch(
            now=self.now, batch_size=5, lease_seconds=60,
            lease_token_factory=lambda: "fresh-lease",
        )
        self.assertEqual(len(claimed), 1)
        item = claimed[0]
        self.assertEqual(item.event.event_id, event_id)
        self.assertEqual(item.event.owner_id, owner)
        self.assertEqual(item.event.asset_id, asset)
        self.assertEqual(item.event.state, DeletionEventState.PROCESSING)
        self.assertEqual(item.event.attempt_count, 1)
        self.assertEqual(item.event.lease_token, "fresh-lease")
        self.assertEqual(item.event.lease_generation, 5)

    def test_two_repository_connections_do_not_claim_same_row(self):
        self.seed()
        first = self.repo.claim_batch(
            now=self.now, batch_size=1, lease_seconds=60,
            lease_token_factory=lambda: "worker-one",
        )
        second = self.repo.claim_batch(
            now=self.now, batch_size=1, lease_seconds=60,
            lease_token_factory=lambda: "worker-two",
        )
        self.assertEqual(len(first), 1)
        self.assertEqual(len(second), 0)

    def test_expired_lease_is_reclaimed_and_old_worker_cannot_finalize(self):
        self.seed(state="processing", expires=self.now - timedelta(seconds=5))
        claimed = self.repo.claim_batch(
            now=self.now, batch_size=1, lease_seconds=60,
            lease_token_factory=lambda: "new-lease",
        )[0]
        self.assertEqual(claimed.event.lease_generation, 5)
        self.assertEqual(claimed.event.attempt_count, 1)
        stale = self.repo.commit_finalization(
            claimed=type(claimed)(
                event=type(claimed.event)(
                    **{**claimed.event.__dict__, "lease_token":"expired-token", "lease_generation":4}
                ),
                lifecycle=claimed.lifecycle,
                object_path=claimed.object_path,
            ),
            event=type(claimed.event)(
                **{**claimed.event.__dict__, "state":DeletionEventState.COMPLETED}
            ),
            lifecycle=type(claimed.lifecycle)(
                **{**claimed.lifecycle.__dict__, "state":AssetDeletionState.COMPLETED}
            ),
            now=self.now,
        )
        self.assertFalse(stale)

    def test_current_lease_finalizes_event_and_lifecycle_atomically(self):
        self.seed()
        claimed = self.repo.claim_batch(
            now=self.now, batch_size=1, lease_seconds=60,
            lease_token_factory=lambda: "valid-lease",
        )[0]
        event, lifecycle = finalize_deletion_event(
            claimed.event, claimed.lifecycle,
            lease_token="valid-lease",
            lease_generation=claimed.event.lease_generation,
            storage_status=204,
            now=self.now,
        )
        self.assertTrue(self.repo.commit_finalization(
            claimed=claimed, event=event, lifecycle=lifecycle, now=self.now,
        ))
        with psycopg.connect(DATABASE_URL) as conn:
            row = conn.execute(
                "SELECT o.state,l.state FROM media_delete_test.outbox o "
                "JOIN media_delete_test.lifecycle l ON l.asset_id=o.asset_id WHERE o.id=%s",
                (uuid.UUID(claimed.event.event_id),),
            ).fetchone()
        self.assertEqual(row, ("completed", "completed"))

    def test_lifecycle_failure_rolls_back_event_finalize(self):
        self.seed()
        claimed = self.repo.claim_batch(
            now=self.now, batch_size=1, lease_seconds=60,
            lease_token_factory=lambda: "valid-lease",
        )[0]
        event, lifecycle = finalize_deletion_event(
            claimed.event, claimed.lifecycle,
            lease_token="valid-lease",
            lease_generation=claimed.event.lease_generation,
            storage_status=204,
            now=self.now,
        )
        with psycopg.connect(DATABASE_URL) as conn:
            conn.execute(
                "UPDATE media_delete_test.lifecycle SET state='completed' WHERE asset_id=%s",
                (uuid.UUID(claimed.event.asset_id),),
            )
        with self.assertRaises(RuntimeError):
            self.repo.commit_finalization(
                claimed=claimed, event=event, lifecycle=lifecycle, now=self.now,
            )
        with psycopg.connect(DATABASE_URL) as conn:
            state = conn.execute(
                "SELECT state FROM media_delete_test.outbox WHERE id=%s",
                (uuid.UUID(claimed.event.event_id),),
            ).fetchone()[0]
        self.assertEqual(state, "processing")


if __name__ == "__main__":
    unittest.main()
