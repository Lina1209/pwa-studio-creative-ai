"""Disposable PostgreSQL integration tests for transaction/outbox invariants.

Run only against an ephemeral CI database via MEDIA_DELETE_TEST_DATABASE_URL.
This is not a production migration or proof of Supabase role/RLS behavior.
"""
from __future__ import annotations

import os
import unittest
import uuid
from pathlib import Path

try:
    import psycopg
except ImportError:  # pragma: no cover - dependency is installed by dedicated CI job
    psycopg = None


DATABASE_URL = os.getenv("MEDIA_DELETE_TEST_DATABASE_URL")


@unittest.skipUnless(psycopg is not None and DATABASE_URL, "requires disposable PostgreSQL test database")
class MediaDeletionPostgresTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        fixture = Path(__file__).parent / "fixtures" / "media_deletion_outbox_schema.sql"
        with psycopg.connect(DATABASE_URL, autocommit=True) as conn:
            conn.execute(fixture.read_text(encoding="utf-8"))

    def setUp(self):
        with psycopg.connect(DATABASE_URL) as conn:
            conn.execute("TRUNCATE media_delete_test.outbox, media_delete_test.lifecycle, media_delete_test.assets CASCADE")

    def _asset(self, conn, owner_id=None):
        owner_id = owner_id or uuid.uuid4()
        asset_id = uuid.uuid4()
        conn.execute(
            "INSERT INTO media_delete_test.assets(id, owner_id, object_path) VALUES (%s, %s, %s)",
            (asset_id, owner_id, f"{owner_id}/uploads/{uuid.uuid4()}.png"),
        )
        return asset_id, owner_id

    def test_lifecycle_and_outbox_commit_atomically(self):
        asset_id = uuid.uuid4()
        owner_id = uuid.uuid4()
        with psycopg.connect(DATABASE_URL) as conn:
            self._asset(conn, owner_id)
            with self.assertRaises(RuntimeError):
                with conn.transaction():
                    conn.execute(
                        "INSERT INTO media_delete_test.lifecycle(asset_id, owner_id, state) "
                        "SELECT id, owner_id, 'pending_storage_delete' FROM media_delete_test.assets WHERE owner_id=%s",
                        (owner_id,),
                    )
                    conn.execute(
                        "INSERT INTO media_delete_test.outbox(id, asset_id, owner_id, state) "
                        "SELECT %s, id, owner_id, 'pending' FROM media_delete_test.assets WHERE owner_id=%s",
                        (uuid.uuid4(), owner_id),
                    )
                    raise RuntimeError("simulate failure before commit")
            lifecycle_count = conn.execute("SELECT count(*) FROM media_delete_test.lifecycle").fetchone()[0]
            outbox_count = conn.execute("SELECT count(*) FROM media_delete_test.outbox").fetchone()[0]
            self.assertEqual((lifecycle_count, outbox_count), (0, 0))

    def test_lifecycle_and_outbox_can_commit_together(self):
        with psycopg.connect(DATABASE_URL) as conn:
            asset_id, owner_id = self._asset(conn)
            with conn.transaction():
                conn.execute(
                    "INSERT INTO media_delete_test.lifecycle(asset_id, owner_id, state) "
                    "VALUES (%s, %s, 'pending_storage_delete')",
                    (asset_id, owner_id),
                )
                conn.execute(
                    "INSERT INTO media_delete_test.outbox(id, asset_id, owner_id, state) "
                    "VALUES (%s, %s, %s, 'pending')",
                    (uuid.uuid4(), asset_id, owner_id),
                )
            self.assertEqual(conn.execute("SELECT count(*) FROM media_delete_test.outbox").fetchone()[0], 1)

    def test_unique_asset_event_prevents_duplicate_enqueue(self):
        with psycopg.connect(DATABASE_URL) as conn:
            asset_id, owner_id = self._asset(conn)
            conn.execute(
                "INSERT INTO media_delete_test.lifecycle(asset_id, owner_id, state) "
                "VALUES (%s, %s, 'pending_storage_delete')",
                (asset_id, owner_id),
            )
            event_id = uuid.uuid4()
            conn.execute(
                "INSERT INTO media_delete_test.outbox(id, asset_id, owner_id, state) "
                "VALUES (%s, %s, %s, 'pending')",
                (event_id, asset_id, owner_id),
            )
            with self.assertRaises(psycopg.errors.UniqueViolation):
                with conn.transaction():
                    conn.execute(
                        "INSERT INTO media_delete_test.outbox(id, asset_id, owner_id, state) "
                        "VALUES (%s, %s, %s, 'pending')",
                        (uuid.uuid4(), asset_id, owner_id),
                    )

    def test_composite_foreign_key_rejects_wrong_owner(self):
        with psycopg.connect(DATABASE_URL) as conn:
            asset_id, owner_id = self._asset(conn)
            conn.execute(
                "INSERT INTO media_delete_test.lifecycle(asset_id, owner_id, state) "
                "VALUES (%s, %s, 'pending_storage_delete')",
                (asset_id, owner_id),
            )
            with self.assertRaises(psycopg.errors.ForeignKeyViolation):
                with conn.transaction():
                    conn.execute(
                        "INSERT INTO media_delete_test.outbox(id, asset_id, owner_id, state) "
                        "VALUES (%s, %s, %s, 'pending')",
                        (uuid.uuid4(), asset_id, uuid.uuid4()),
                    )

    def test_skip_locked_prevents_two_workers_claiming_same_event(self):
        with psycopg.connect(DATABASE_URL) as setup:
            asset_id, owner_id = self._asset(setup)
            setup.execute(
                "INSERT INTO media_delete_test.lifecycle(asset_id, owner_id, state) "
                "VALUES (%s, %s, 'pending_storage_delete')",
                (asset_id, owner_id),
            )
            setup.execute(
                "INSERT INTO media_delete_test.outbox(id, asset_id, owner_id, state) "
                "VALUES (%s, %s, %s, 'pending')",
                (uuid.uuid4(), asset_id, owner_id),
            )

        first = psycopg.connect(DATABASE_URL)
        second = psycopg.connect(DATABASE_URL)
        try:
            first.execute("BEGIN")
            claimed_first = first.execute(
                "SELECT id FROM media_delete_test.outbox WHERE state='pending' "
                "ORDER BY available_at FOR UPDATE SKIP LOCKED LIMIT 1"
            ).fetchone()
            self.assertIsNotNone(claimed_first)

            second.execute("BEGIN")
            claimed_second = second.execute(
                "SELECT id FROM media_delete_test.outbox WHERE state='pending' "
                "ORDER BY available_at FOR UPDATE SKIP LOCKED LIMIT 1"
            ).fetchone()
            self.assertIsNone(claimed_second)
            second.commit()
            first.commit()
        finally:
            first.close()
            second.close()


    def test_expired_lease_is_reclaimed_with_new_fencing_generation(self):
        with psycopg.connect(DATABASE_URL) as conn:
            asset_id, owner_id = self._asset(conn)
            conn.execute(
                "INSERT INTO media_delete_test.lifecycle(asset_id, owner_id, state) "
                "VALUES (%s, %s, 'pending_storage_delete')",
                (asset_id, owner_id),
            )
            event_id = uuid.uuid4()
            conn.execute(
                "INSERT INTO media_delete_test.outbox("
                "id, asset_id, owner_id, state, attempt_count, lease_token, "
                "lease_expires_at, lease_generation"
                ") VALUES (%s, %s, %s, 'processing', 1, 'old-lease', now() - interval '1 second', 4)",
                (event_id, asset_id, owner_id),
            )
            reclaimed = conn.execute(
                "UPDATE media_delete_test.outbox "
                "SET lease_token='new-lease', lease_expires_at=now() + interval '30 seconds', "
                "lease_generation=lease_generation + 1, attempt_count=attempt_count + 1 "
                "WHERE id=%s AND state='processing' AND lease_expires_at <= now() "
                "RETURNING lease_token, lease_generation, attempt_count",
                (event_id,),
            ).fetchone()
            self.assertEqual(reclaimed, ("new-lease", 5, 2))
            stale_update = conn.execute(
                "UPDATE media_delete_test.outbox SET state='completed' "
                "WHERE id=%s AND lease_token='old-lease' AND lease_generation=4",
                (event_id,),
            )
            self.assertEqual(stale_update.rowcount, 0)


if __name__ == "__main__":
    unittest.main()
