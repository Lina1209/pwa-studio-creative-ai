"""Disposable PostgreSQL 17 integration tests for the generation-jobs proposal."""
import concurrent.futures
import os
import unittest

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

    def test_database_server_is_postgresql_17(self):
        with psycopg.connect(DB_URL) as conn:
            version = conn.execute("show server_version_num").fetchone()[0]
            self.assertGreaterEqual(int(version), 170000)
            self.assertLess(int(version), 180000)


if __name__ == "__main__":
    unittest.main()
