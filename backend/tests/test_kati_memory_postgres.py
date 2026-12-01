"""Disposable-PostgreSQL integration tests for Kati memory RLS and atomic quotas.

The test suite is skipped unless KATI_TEST_DATABASE_URL is configured.
It must only run against an ephemeral database; never point it at production.
"""
import os
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from uuid import uuid4

DATABASE_URL = os.getenv("KATI_TEST_DATABASE_URL")
if DATABASE_URL:
    import psycopg
    from psycopg.errors import CheckViolation, InsufficientPrivilege


@unittest.skipUnless(DATABASE_URL, "requires disposable PostgreSQL via KATI_TEST_DATABASE_URL")
class KatiMemoryPostgresTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.psycopg = psycopg
        cls.admin = psycopg.connect(DATABASE_URL)
        cls.admin.autocommit = True
        cls.admin.execute("CREATE SCHEMA IF NOT EXISTS auth")
        cls.admin.execute("""
            CREATE TABLE IF NOT EXISTS auth.users (
                id uuid PRIMARY KEY
            )
        """)
        cls.admin.execute("""
            CREATE OR REPLACE FUNCTION auth.uid()
            RETURNS uuid
            LANGUAGE sql STABLE
            AS $fn$
              SELECT nullif(current_setting('request.jwt.claim.sub', true), '')::uuid
            $fn$
        """)
        cls.admin.execute("DO $$ BEGIN CREATE ROLE anon NOLOGIN; EXCEPTION WHEN duplicate_object THEN NULL; END $$")
        cls.admin.execute("DO $$ BEGIN CREATE ROLE authenticated NOLOGIN; EXCEPTION WHEN duplicate_object THEN NULL; END $$")
        cls.admin.execute("GRANT USAGE ON SCHEMA auth TO authenticated")
        migration = (
            Path(__file__).resolve().parents[2]
            / "supabase" / "migrations" / "0012_assistant_memories.sql"
        ).read_text(encoding="utf-8")
        cls.admin.execute(migration)

    @classmethod
    def tearDownClass(cls):
        cls.admin.close()

    def create_user(self):
        user_id = str(uuid4())
        self.admin.execute("INSERT INTO auth.users(id) VALUES (%s)", (user_id,))
        return user_id

    def user_connection(self, user_id):
        conn = self.psycopg.connect(DATABASE_URL)
        conn.execute("SET ROLE authenticated")
        conn.execute("SELECT set_config('request.jwt.claim.sub', %s, false)", (user_id,))
        return conn

    def insert_note(self, user_id, content="note", category="other"):
        with self.user_connection(user_id) as conn:
            return conn.execute(
                "INSERT INTO public.assistant_memories(user_id, content, category) VALUES (%s, %s, %s) RETURNING id",
                (user_id, content, category),
            ).fetchone()[0]

    def concurrent_insert(self, user_id, content, barrier):
        with self.user_connection(user_id) as conn:
            barrier.wait()
            try:
                conn.execute(
                    "INSERT INTO public.assistant_memories(user_id, content, category) VALUES (%s, %s, 'other')",
                    (user_id, content),
                )
                conn.commit()
                return True
            except CheckViolation:
                conn.rollback()
                return False

    def ledger(self, user_id):
        row = self.admin.execute(
            "SELECT note_count, total_chars FROM private.assistant_memory_quotas WHERE user_id=%s",
            (user_id,),
        ).fetchone()
        return row or (0, 0)

    def concurrent_update(self, user_id, note_id, content, barrier):
        with self.user_connection(user_id) as conn:
            barrier.wait()
            try:
                conn.execute(
                    "UPDATE public.assistant_memories SET content=%s WHERE id=%s",
                    (content, note_id),
                )
                conn.commit()
                return True
            except CheckViolation:
                conn.rollback()
                return False

    def concurrent_delete(self, user_id, note_id, barrier):
        with self.user_connection(user_id) as conn:
            barrier.wait()
            conn.execute("DELETE FROM public.assistant_memories WHERE id=%s", (note_id,))
            return True

    def test_concurrent_inserts_never_exceed_thirty_notes(self):
        user_id = self.create_user()
        barrier = threading.Barrier(40)
        with ThreadPoolExecutor(max_workers=40) as pool:
            results = list(pool.map(
                lambda _: self.concurrent_insert(user_id, "x", barrier),
                range(40),
            ))
        self.assertEqual(sum(results), 30)
        self.assertEqual(self.ledger(user_id), (30, 30))
        count = self.admin.execute(
            "SELECT count(*) FROM public.assistant_memories WHERE user_id=%s",
            (user_id,),
        ).fetchone()[0]
        self.assertEqual(count, 30)

    def test_concurrent_inserts_never_exceed_six_thousand_characters(self):
        user_id = self.create_user()
        for _ in range(20):
            self.insert_note(user_id, "x" * 250)
        barrier = threading.Barrier(20)
        with ThreadPoolExecutor(max_workers=20) as pool:
            results = list(pool.map(
                lambda _: self.concurrent_insert(user_id, "y" * 100, barrier),
                range(20),
            ))
        self.assertEqual(sum(results), 10)
        self.assertEqual(self.ledger(user_id), (30, 6000))

    def test_concurrent_updates_never_exceed_character_quota(self):
        user_id = self.create_user()
        note_ids = []
        for _ in range(22):
            note_ids.append(self.insert_note(user_id, "x" * 250))
        barrier = threading.Barrier(20)
        with ThreadPoolExecutor(max_workers=20) as pool:
            results = list(pool.map(
                lambda note_id: self.concurrent_update(user_id, note_id, "y" * 300, barrier),
                note_ids[:20],
            ))
        self.assertEqual(sum(results), 10)
        self.assertEqual(self.ledger(user_id), (22, 6000))

    def test_concurrent_delete_and_insert_keep_ledger_consistent(self):
        user_id = self.create_user()
        note_ids = [self.insert_note(user_id, "x") for _ in range(30)]
        barrier = threading.Barrier(20)

        def insert_worker(_):
            return self.concurrent_insert(user_id, "y", barrier)

        def delete_worker(note_id):
            return self.concurrent_delete(user_id, note_id, barrier)

        with ThreadPoolExecutor(max_workers=20) as pool:
            futures = [pool.submit(insert_worker, i) for i in range(10)]
            futures += [pool.submit(delete_worker, note_id) for note_id in note_ids[:10]]
            results = [future.result() for future in futures]

        actual_count, actual_chars = self.admin.execute(
            "SELECT count(*)::integer, coalesce(sum(char_length(content)),0)::integer "
            "FROM public.assistant_memories WHERE user_id=%s",
            (user_id,),
        ).fetchone()
        self.assertLessEqual(actual_count, 30)
        self.assertLessEqual(actual_chars, 6000)
        self.assertEqual(self.ledger(user_id), (actual_count, actual_chars))

    def test_two_users_can_write_concurrently_with_independent_quotas(self):
        users = [self.create_user(), self.create_user()]
        barrier = threading.Barrier(60)
        work = [(user_id, index) for user_id in users for index in range(30)]
        with ThreadPoolExecutor(max_workers=60) as pool:
            results = list(pool.map(
                lambda item: self.concurrent_insert(item[0], "z", barrier),
                work,
            ))
        self.assertEqual(sum(results), 60)
        for user_id in users:
            self.assertEqual(self.ledger(user_id), (30, 30))

    def test_migration_rerun_reconciles_ledger_and_is_idempotent(self):
        user_id = self.create_user()
        self.insert_note(user_id, "first")
        self.insert_note(user_id, "second note")
        self.admin.execute(
            "UPDATE private.assistant_memory_quotas SET note_count=1,total_chars=1 WHERE user_id=%s",
            (user_id,),
        )
        migration = (
            Path(__file__).resolve().parents[2]
            / "supabase" / "migrations" / "0012_assistant_memories.sql"
        ).read_text(encoding="utf-8")
        self.admin.execute(migration)
        self.assertEqual(self.ledger(user_id), (2, 15))
        self.admin.execute(migration)
        self.assertEqual(self.ledger(user_id), (2, 15))

    def test_update_delete_and_rollback_keep_ledger_consistent(self):
        user_id = self.create_user()
        self.insert_note(user_id, "small")
        note_id = self.admin.execute(
            "SELECT id FROM public.assistant_memories WHERE user_id=%s", (user_id,)
        ).fetchone()[0]
        with self.user_connection(user_id) as conn:
            conn.execute(
                "UPDATE public.assistant_memories SET content=%s WHERE id=%s",
                ("expanded", note_id),
            )
        self.assertEqual(self.ledger(user_id), (1, 8))
        try:
            with self.user_connection(user_id) as conn:
                with conn.transaction():
                    conn.execute(
                        "INSERT INTO public.assistant_memories(user_id,content,category) VALUES (%s,'rollback','other')",
                        (user_id,),
                    )
                    raise RuntimeError("force rollback")
        except RuntimeError:
            pass
        self.assertEqual(self.ledger(user_id), (1, 8))
        with self.user_connection(user_id) as conn:
            conn.execute("DELETE FROM public.assistant_memories WHERE id=%s", (note_id,))
        self.assertEqual(self.ledger(user_id), (0, 0))

    def test_rls_and_trigger_reject_cross_account_access(self):
        user_a, user_b = self.create_user(), self.create_user()
        self.insert_note(user_a, "private A note")
        note_id = self.admin.execute(
            "SELECT id FROM public.assistant_memories WHERE user_id=%s", (user_a,)
        ).fetchone()[0]
        with self.user_connection(user_b) as conn:
            visible = conn.execute(
                "SELECT count(*) FROM public.assistant_memories WHERE user_id=%s",
                (user_a,),
            ).fetchone()[0]
            self.assertEqual(visible, 0)
            with self.assertRaises(InsufficientPrivilege):
                conn.execute(
                    "INSERT INTO public.assistant_memories(user_id,content,category) VALUES (%s,'spoof','other')",
                    (user_a,),
                )
        # The failed INSERT aborts its transaction, so use a fresh authenticated
        # session for the independent DELETE check.
        with self.user_connection(user_b) as conn:
            deleted = conn.execute(
                "DELETE FROM public.assistant_memories WHERE id=%s", (note_id,)
            ).rowcount
            self.assertEqual(deleted, 0)
        with self.user_connection(user_a) as conn:
            with self.assertRaises(InsufficientPrivilege):
                conn.execute(
                    "UPDATE public.assistant_memories SET user_id=%s WHERE id=%s",
                    (user_b, note_id),
                )
        self.assertEqual(
            self.admin.execute(
                "SELECT count(*) FROM public.assistant_memories WHERE user_id=%s",
                (user_a,),
            ).fetchone()[0],
            1,
        )

    def test_ledger_is_private_and_trigger_function_is_not_rpc_callable(self):
        self.assertFalse(self.admin.execute(
            "SELECT has_schema_privilege('authenticated','private','USAGE')"
        ).fetchone()[0])
        self.assertFalse(self.admin.execute(
            "SELECT has_function_privilege('authenticated', 'private.enforce_assistant_memory_quota()', 'EXECUTE')"
        ).fetchone()[0])
        # The concurrent INSERT/UPDATE tests above exercise the trigger while
        # direct schema/function access remains revoked for browser roles.

    def test_auth_user_cascade_cleans_memory_and_ledger(self):
        user_id = self.create_user()
        self.insert_note(user_id, "cascade")
        self.admin.execute("DELETE FROM auth.users WHERE id=%s", (user_id,))
        self.assertEqual(
            self.admin.execute(
                "SELECT count(*) FROM public.assistant_memories WHERE user_id=%s",
                (user_id,),
            ).fetchone()[0],
            0,
        )
        self.assertEqual(self.ledger(user_id), (0, 0))


if __name__ == "__main__":
    unittest.main()
