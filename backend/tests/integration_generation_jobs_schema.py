"""Clean-install integration checks for migration 0013 on disposable PostgreSQL."""
import os
import uuid

import psycopg


OWNER_A = "00000000-0000-0000-0000-000000000001"
OWNER_B = "00000000-0000-0000-0000-000000000002"


def run():
    dsn = os.environ["DATABASE_URL"]
    with psycopg.connect(dsn, autocommit=True) as conn:
        # The workflow supplies Supabase-like auth.uid() backed by request.jwt.claim.sub.
        conn.execute("insert into auth.users(id) values (%s), (%s)", (OWNER_A, OWNER_B))
        project_a, project_b = str(uuid.uuid4()), str(uuid.uuid4())
        conn.execute(
            "insert into public.projects(id, owner_id, title) values (%s,%s,'A'),(%s,%s,'B')",
            (project_a, OWNER_A, project_b, OWNER_B),
        )
        columns = {
            row[0] for row in conn.execute(
                "select column_name from information_schema.columns "
                "where table_schema='public' and table_name='generation_jobs'"
            )
        }
        expected = {
            "id", "owner_id", "project_id", "scene_id", "kind", "provider", "model",
            "status", "prompt", "settings", "estimated_cost_usd", "actual_cost_usd",
            "currency", "confirmation_required", "confirmed_at", "provider_job_id",
            "error_code", "error_message", "created_at", "updated_at", "completed_at",
        }
        assert expected <= columns, f"missing generation_jobs columns: {expected - columns}"
        asset_columns = {
            row[0] for row in conn.execute(
                "select column_name from information_schema.columns "
                "where table_schema='public' and table_name='media_assets'"
            )
        }
        assert {"owner_id", "project_id", "generation_job_id", "bucket_id", "object_path"} <= asset_columns
        assert conn.execute(
            "select relrowsecurity from pg_class where oid='public.generation_jobs'::regclass"
        ).fetchone()[0]
        assert conn.execute(
            "select relrowsecurity from pg_class where oid='public.media_assets'::regclass"
        ).fetchone()[0]

        # Service-side inserts: cross-owner FK references currently succeed. This is
        # intentionally asserted as a documented security gap until a reviewed
        # owner-consistency constraint is added; the test prevents silent assumptions.
        job_a = str(uuid.uuid4())
        conn.execute(
            "insert into public.generation_jobs(id,owner_id,project_id,kind,prompt) "
            "values (%s,%s,%s,'image','fixture prompt')",
            (job_a, OWNER_A, project_a),
        )
        cross_job = str(uuid.uuid4())
        conn.execute(
            "insert into public.generation_jobs(id,owner_id,project_id,kind,prompt) "
            "values (%s,%s,%s,'image','cross-owner fixture')",
            (cross_job, OWNER_A, project_b),
        )
        cross_asset = str(uuid.uuid4())
        conn.execute(
            "insert into public.media_assets(id,owner_id,project_id,generation_job_id,kind,"
            "object_path,mime_type,file_size_bytes) "
            "values (%s,%s,%s,%s,'image',%s,'image/png',10)",
            (cross_asset, OWNER_A, project_b, cross_job, f"{OWNER_A}/fixture.png"),
        )

        # RLS: authenticated owner sees only their own rows and cannot insert
        # another owner's job or an asset whose path is outside their own prefix.
        with conn.transaction():
            conn.execute("set local role authenticated")
            conn.execute("select set_config('request.jwt.claim.sub', %s, true)", (OWNER_A,))
            own_count = conn.execute(
                "select count(*) from public.generation_jobs where owner_id=%s", (OWNER_A,)
            ).fetchone()[0]
            assert own_count == 2
            other_count = conn.execute(
                "select count(*) from public.generation_jobs where owner_id=%s", (OWNER_B,)
            ).fetchone()[0]
            assert other_count == 0
            try:
                conn.execute(
                    "insert into public.generation_jobs(owner_id,kind,prompt) "
                    "values (%s,'image','forbidden')", (OWNER_B,)
                )
            except psycopg.errors.InsufficientPrivilege:
                pass
            else:
                raise AssertionError("RLS allowed inserting another owner's generation job")
            try:
                conn.execute(
                    "insert into public.media_assets(owner_id,kind,object_path,mime_type,file_size_bytes) "
                    "values (%s,'image',%s,'image/png',10)",
                    (OWNER_A, f"{OWNER_B}/forbidden.png"),
                )
            except psycopg.errors.CheckViolation:
                pass
            else:
                raise AssertionError("media_assets policy allowed a foreign owner path")

    print("PASS: migration 0013 clean install, columns, RLS isolation, storage path guard.")
    print("KNOWN GAP CONFIRMED: DB currently accepts cross-owner project/job references; follow-up constraint is required.")


if __name__ == "__main__":
    run()
