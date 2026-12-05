"""Disposable PostgreSQL integration test for the existing admin audit migration.

This verifies the migration's real table grants in an isolated PostgreSQL instance.
It does not connect to Supabase or modify any deployed database.
"""
from __future__ import annotations

import os
from pathlib import Path
from uuid import uuid4

import psycopg
from psycopg.errors import InsufficientPrivilege

DATABASE_URL = os.environ["DATABASE_URL"]
MIGRATION = Path(__file__).resolve().parents[2] / "supabase" / "migrations" / "0005_moderation_admin.sql"


def main() -> None:
    migration_sql = MIGRATION.read_text(encoding="utf-8")
    actor_id = uuid4()

    with psycopg.connect(DATABASE_URL, autocommit=True) as conn:
        with conn.cursor() as cur:
            cur.execute("CREATE SCHEMA IF NOT EXISTS auth")
            cur.execute("""
                CREATE TABLE IF NOT EXISTS auth.users (
                    id uuid PRIMARY KEY
                )
            """)
            for role_sql in (
                "DO $$ BEGIN CREATE ROLE anon NOLOGIN; EXCEPTION WHEN duplicate_object THEN NULL; END $$",
                "DO $$ BEGIN CREATE ROLE authenticated NOLOGIN; EXCEPTION WHEN duplicate_object THEN NULL; END $$",
                "DO $$ BEGIN CREATE ROLE service_role NOLOGIN BYPASSRLS; EXCEPTION WHEN duplicate_object THEN NULL; END $$",
            ):
                cur.execute(role_sql)
            cur.execute("GRANT USAGE ON SCHEMA auth TO service_role")
            cur.execute("GRANT SELECT ON auth.users TO service_role")
            # Supabase provides auth.uid(); define a minimal isolated equivalent
            # so the canonical migration's RLS policies can be parsed in CI.
            cur.execute("""
                CREATE OR REPLACE FUNCTION auth.uid()
                RETURNS uuid
                LANGUAGE sql
                STABLE
                AS $$
                  SELECT nullif(current_setting('request.jwt.claim.sub', true), '')::uuid
                $$
            """)
            cur.execute(migration_sql)
            cur.execute("INSERT INTO auth.users(id) VALUES (%s)", (actor_id,))

            cur.execute("""
                SELECT
                  has_table_privilege('service_role','public.admin_audit_log','SELECT'),
                  has_table_privilege('service_role','public.admin_audit_log','INSERT'),
                  has_table_privilege('service_role','public.admin_audit_log','UPDATE'),
                  has_table_privilege('service_role','public.admin_audit_log','DELETE'),
                  has_table_privilege('service_role','public.admin_audit_log','TRUNCATE'),
                  has_table_privilege('anon','public.admin_audit_log','SELECT'),
                  has_table_privilege('authenticated','public.admin_audit_log','INSERT')
            """)
            grants = cur.fetchone()
            expected = (True, True, False, False, False, False, False)
            if grants != expected:
                raise AssertionError(f"Unexpected admin_audit_log grants: {grants}; expected {expected}")

            cur.execute("SET ROLE service_role")
            cur.execute("""
                INSERT INTO public.admin_audit_log
                  (actor_user_id, action, entity_type, entity_id, metadata)
                VALUES (%s, 'generation.resolve.test', 'generation_job', %s,
                        '{"evidence_kind":"billing_export","resolution":"provider_outcome_still_unknown"}'::jsonb)
                RETURNING id
            """, (actor_id, str(uuid4())))
            audit_id = cur.fetchone()[0]

            for statement in (
                "UPDATE public.admin_audit_log SET action='tampered' WHERE id=%s",
                "DELETE FROM public.admin_audit_log WHERE id=%s",
                "TRUNCATE public.admin_audit_log",
            ):
                try:
                    if "%s" in statement:
                        cur.execute(statement, (audit_id,))
                    else:
                        cur.execute(statement)
                except InsufficientPrivilege:
                    conn.rollback()
                    # SET ROLE is transaction-local after rollback; re-enter it.
                    cur.execute("SET ROLE service_role")
                else:
                    raise AssertionError(f"Append-only audit protection failed: {statement}")

            cur.execute("SELECT count(*) FROM public.admin_audit_log WHERE id=%s", (audit_id,))
            if cur.fetchone()[0] != 1:
                raise AssertionError("Audit row was not preserved after denied mutation attempts")
            cur.execute("RESET ROLE")

    print("PASS: service_role can append/read audit rows, but cannot update/delete/truncate; anon/authenticated have no access.")


if __name__ == "__main__":
    main()
