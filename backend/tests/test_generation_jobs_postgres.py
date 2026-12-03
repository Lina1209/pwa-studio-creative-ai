"""Disposable PostgreSQL 17 integration tests for the generation-jobs proposal."""
import concurrent.futures
import os
import threading
import unittest
import uuid

if not os.environ.get("GENERATION_JOBS_TEST_DATABASE_URL"):
    raise unittest.SkipTest("requires disposable PostgreSQL 17 workflow")

import psycopg

DB_URL = os.environ["GENERATION_JOBS_TEST_DATABASE_URL"]
USER_A = "10000000-0000-4000-8000-000000000001"
USER_B = "20000000-0000-4000-8000-000000000002"
KEY = "concurrent-idempotency-key-0001"
HASH = "d" * 64


def admit(_):
    with psycopg.connect(DB_URL) as conn:
        row = conn.execute(
            """
            select job_id, event_id, created
            from public.create_generation_job_with_outbox(
              %s::uuid, null, 'image_generation', 'ci_provider', 'ci_model',
              %s, %s, %s::jsonb
            )
            """,
            (USER_A, KEY, HASH, '{"test":"parallel"}'),
        ).fetchone()
        return row


class GenerationJobsPostgresTests(unittest.TestCase):
    def test_concurrent_same_key_creates_one_job_and_one_event(self):
        # Separate connections race against the same unique owner/idempotency key.
        with concurrent.futures.ThreadPoolExecutor(max_workers=12) as pool:
            results = list(pool.map(admit, range(12)))

        job_ids = {row[0] for row in results}
        event_ids = {row[1] for row in results}
        created_count = sum(bool(row[2]) for row in results)
        self.assertEqual(len(job_ids), 1)
        self.assertEqual(len(event_ids), 1)
        self.assertEqual(created_count, 1)

        with psycopg.connect(DB_URL) as conn:
            job_id = next(iter(job_ids))
            self.assertEqual(
                conn.execute(
                    "select count(*) from public.generation_jobs where id=%s",
                    (job_id,),
                ).fetchone()[0],
                1,
            )
            self.assertEqual(
                conn.execute(
                    "select count(*) from public.outbox_events where aggregate_id=%s",
                    (job_id,),
                ).fetchone()[0],
                1,
            )

    def test_authenticated_rls_is_owner_scoped_and_outbox_is_private(self):
        # Create one row for each owner as the trusted database role.
        with psycopg.connect(DB_URL) as conn:
            conn.execute(
                """
                select * from public.create_generation_job_with_outbox(
                  %s::uuid, null, 'image_generation', 'rls_provider', 'rls_model',
                  %s, %s, '{}'::jsonb
                )
                """,
                (USER_A, "rls-owner-a-key-0001", "a" * 64),
            )
            conn.execute(
                """
                select * from public.create_generation_job_with_outbox(
                  %s::uuid, null, 'image_generation', 'rls_provider', 'rls_model',
                  %s, %s, '{}'::jsonb
                )
                """,
                (USER_B, "rls-owner-b-key-0001", "b" * 64),
            )

        with psycopg.connect(DB_URL) as conn:
            conn.execute("set role authenticated")
            conn.execute("select set_config('request.jwt.claim.sub', %s, false)", (USER_A,))
            own_count = conn.execute(
                """select count(*) from public.generation_jobs
                   where idempotency_key in ('rls-owner-a-key-0001', 'rls-owner-b-key-0001')"""
            ).fetchone()[0]
            self.assertEqual(own_count, 1)
            self.assertFalse(
                conn.execute(
                    """
                    select has_table_privilege('authenticated','public.outbox_events','select')
                    """
                ).fetchone()[0]
            )
            self.assertFalse(
                conn.execute(
                    """
                    select has_function_privilege(
                      'authenticated',
                      'public.create_generation_job_with_outbox(uuid,uuid,text,text,text,text,text,jsonb)',
                      'execute'
                    )
                    """
                ).fetchone()[0]
            )

    def test_concurrent_cleanup_enqueue_and_legacy_asset_insert_are_serialized(self):
        # Both paths use the same transaction-scoped advisory lock. Exactly
        # one operation may win: either the asset exists and enqueue refuses,
        # or the tombstone exists and the direct legacy insert is rejected.
        path = f"{USER_A}/generated/{uuid.uuid4()}.png"
        barrier = threading.Barrier(2)

        def enqueue_cleanup():
            try:
                with psycopg.connect(DB_URL) as conn:
                    barrier.wait(timeout=10)
                    conn.execute(
                        """
                        select public.enqueue_generation_media_cleanup(
                          %s::uuid, %s, 'media_record_failed'
                        )
                        """,
                        (USER_A, path),
                    )
                return True
            except psycopg.Error:
                return False

        def insert_legacy_asset():
            try:
                with psycopg.connect(DB_URL) as conn:
                    barrier.wait(timeout=10)
                    conn.execute(
                        """
                        insert into public.media_assets(
                          owner_id,file_name,file_type,storage_path,metadata
                        ) values (%s::uuid,'race-test.png','image/png',%s,'{}'::jsonb)
                        """,
                        (USER_A, path),
                    )
                return True
            except psycopg.Error:
                return False

        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            cleanup_future = pool.submit(enqueue_cleanup)
            insert_future = pool.submit(insert_legacy_asset)
            cleanup_won = cleanup_future.result(timeout=20)
            insert_won = insert_future.result(timeout=20)

        self.assertNotEqual(cleanup_won, insert_won)
        with psycopg.connect(DB_URL) as conn:
            cleanup_count, asset_count = conn.execute(
                """
                select
                  (select count(*) from public.generation_media_cleanup_jobs
                   where object_path=%s),
                  (select count(*) from public.media_assets
                   where storage_path=%s)
                """,
                (path, path),
            ).fetchone()
        self.assertEqual(cleanup_count + asset_count, 1)
        self.assertEqual(cleanup_count, int(cleanup_won))
        self.assertEqual(asset_count, int(insert_won))

    def test_database_server_is_postgresql_17(self):
        with psycopg.connect(DB_URL) as conn:
            version = conn.execute("show server_version_num").fetchone()[0]
            self.assertGreaterEqual(int(version), 170000)
            self.assertLess(int(version), 180000)


if __name__ == "__main__":
    unittest.main()
