"""Clean-install and owner-reference integration checks on disposable PostgreSQL."""
import os
import uuid

import psycopg

OWNER_A = "00000000-0000-0000-0000-000000000001"
OWNER_B = "00000000-0000-0000-0000-000000000002"


def rejected_by_fk(conn, statement, params, label):
    try:
        with conn.transaction():
            conn.execute(statement, params)
    except psycopg.errors.ForeignKeyViolation:
        return
    raise AssertionError(f"database allowed cross-owner reference: {label}")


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

        job_a, job_b = str(uuid.uuid4()), str(uuid.uuid4())
        conn.execute(
            "insert into public.generation_jobs(id,owner_id,project_id,kind,prompt) "
            "values (%s,%s,%s,'image','valid A'),(%s,%s,%s,'image','valid B')",
            (job_a, OWNER_A, project_a, job_b, OWNER_B, project_b),
        )
        # A user's generation job cannot point at another user's project.
        rejected_by_fk(
            conn,
            "insert into public.generation_jobs(owner_id,project_id,kind,prompt) "
            "values (%s,%s,'image','cross project')",
            (OWNER_A, project_b),
            "generation_jobs.project_id",
        )
        # A media asset's project and generation job must both belong to its owner.
        rejected_by_fk(
            conn,
            "insert into public.media_assets(owner_id,project_id,kind,object_path,mime_type,file_size_bytes) "
            "values (%s,%s,'image',%s,'image/png',10)",
            (OWNER_A, project_b, f"{OWNER_A}/foreign-project.png"),
            "media_assets.project_id",
        )
        rejected_by_fk(
            conn,
            "insert into public.media_assets(owner_id,generation_job_id,kind,object_path,mime_type,file_size_bytes) "
            "values (%s,%s,'image',%s,'image/png',10)",
            (OWNER_A, job_b, f"{OWNER_A}/foreign-job.png"),
            "media_assets.generation_job_id",
        )
        # Valid same-owner references remain accepted.
        asset_a = str(uuid.uuid4())
        conn.execute(
            "insert into public.media_assets(id,owner_id,project_id,generation_job_id,kind,"
            "object_path,mime_type,file_size_bytes) "
            "values (%s,%s,%s,%s,'image',%s,'image/png',10)",
            (asset_a, OWNER_A, project_a, job_a, f"{OWNER_A}/valid.png"),
        )

        with conn.transaction():
            conn.execute("set local role authenticated")
            conn.execute("select set_config('request.jwt.claim.sub', %s, true)", (OWNER_A,))
            assert conn.execute(
                "select count(*) from public.generation_jobs where owner_id=%s", (OWNER_A,)
            ).fetchone()[0] == 1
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
                try:
                    with conn.transaction():
                        conn.execute(statement, params)
                except psycopg.errors.InsufficientPrivilege:
                    pass
                else:
                    raise AssertionError(f"RLS allowed {label}")

        # Deleting a referenced project/job detaches only the optional FK column;
        # owner_id is preserved and the media metadata row remains owned by A.
        conn.execute("delete from public.projects where id=%s", (project_a,))
        assert conn.execute(
            "select project_id from public.generation_jobs where id=%s", (job_a,)
        ).fetchone()[0] is None
        assert conn.execute(
            "select project_id, generation_job_id from public.media_assets where id=%s",
            (asset_a,),
        ).fetchone() == (None, job_a)
        conn.execute("delete from public.generation_jobs where id=%s", (job_a,))
        assert conn.execute(
            "select owner_id, generation_job_id from public.media_assets where id=%s",
            (asset_a,),
        ).fetchone() == (OWNER_A, None)

    print("PASS: canonical migration, owner RLS, private media path and same-owner references.")
    print("PASS: cross-owner project/job references are rejected by composite foreign keys.")


if __name__ == "__main__":
    run()

        # Deleting a referenced project/job detaches only the optional FK column;
        # owner_id is preserved and the media metadata row remains owned by A.
        conn.execute("delete from public.projects where id=%s", (project_a,))
        assert conn.execute(
            "select project_id from public.generation_jobs where id=%s", (job_a,)
        ).fetchone()[0] is None
        assert conn.execute(
            "select project_id, generation_job_id from public.media_assets where id=%s",
            (asset_a,),
        ).fetchone() == (None, job_a)
        conn.execute("delete from public.generation_jobs where id=%s", (job_a,))
        assert conn.execute(
            "select owner_id, generation_job_id from public.media_assets where id=%s",
            (asset_a,),
        ).fetchone() == (OWNER_A, None)
object_path,mime_type,file_size_bytes) "
                    "values (%s,'image',%s,'image/png',10)",
                    (OWNER_A, f"{OWNER_B}/forbidden.png"), "foreign-prefix media path",
                ),
            )
            for statement, params, label in attempts:
                try:
                    with conn.transaction():
                        conn.execute(statement, params)
                except psycopg.errors.InsufficientPrivilege:
                    pass
                else:
                    raise AssertionError(f"RLS allowed {label}")

    print("PASS: canonical migration, owner RLS, private media path and same-owner references.")
    print("PASS: cross-owner project/job references are rejected by composite foreign keys.")


if __name__ == "__main__":
    run()
