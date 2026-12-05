"""Clean-install integration checks for migration 0013 on disposable PostgreSQL."""
import os
import uuid

import psycopg

OWNER_A = "00000000-0000-0000-0000-000000000001"
OWNER_B = "00000000-0000-0000-0000-000000000002"


def run():
    with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as conn:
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
        for table in ("generation_jobs", "media_assets"):
            enabled = conn.execute(
                "select relrowsecurity from pg_class where oid=%s::regclass", (f"public.{table}",)
            ).fetchone()[0]
            assert enabled, f"RLS is not enabled on {table}"

        # Current migration only verifies FK existence, not matching owner IDs.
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
        conn.execute(
            "insert into public.media_assets(id,owner_id,project_id,generation_job_id,kind,"
            "object_path,mime_type,file_size_bytes) "
            "values (%s,%s,%s,%s,'image',%s,'image/png',10)",
            (str(uuid.uuid4()), OWNER_A, project_b, cross_job, f"{OWNER_A}/fixture.png"),
        )

        with conn.transaction():
            conn.execute("set local role authenticated")
            conn.execute("select set_config('request.jwt.claim.sub', %s, true)", (OWNER_A,))
            assert conn.execute(
                "select count(*) from public.generation_jobs where owner_id=%s", (OWNER_A,)
            ).fetchone()[0] == 2
            assert conn.execute(
                "select count(*) from public.generation_jobs where owner_id=%s", (OWNER_B,)
            ).fetchone()[0] == 0
            attempts = (
                (
                    "insert into public.generation_jobs(owner_id,kind,prompt) values (%s,'image','forbidden')",
                    (OWNER_B,), "foreign-owner generation job",
                ),
                (
                    "insert into public.media_assets(owner_id,kind,object_path,mime_type,file_size_bytes) "
                    "values (%s,'image',%s,'image/png',10)",
                    (OWNER_A, f"{OWNER_B}/forbidden.png"), "foreign-prefix media path",
                ),
            )
            for statement, params, label in attempts:
                # Each expected RLS error must be isolated: PostgreSQL marks the
                # current transaction failed after an error until rollback.
                try:
                    with conn.transaction():
                        conn.execute(statement, params)
                except psycopg.errors.InsufficientPrivilege:
                    pass
                else:
                    raise AssertionError(f"RLS allowed {label}")

    print("PASS: migration 0013 clean install, columns, RLS isolation and media path guard.")
    print("KNOWN GAP: cross-owner project/job references pass FK checks; follow-up constraint required.")


if __name__ == "__main__":
    run()
