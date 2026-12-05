"""Disposable PostgreSQL contract tests for fenced per-job worker leases."""
from concurrent.futures import ThreadPoolExecutor
import os
import uuid

try:
    import psycopg
except ModuleNotFoundError:  # Imported by generic unit-test discovery; installed in the PG17 contract job.
    psycopg = None

OWNER_A = "00000000-0000-0000-0000-000000000001"
OWNER_B = "00000000-0000-0000-0000-000000000002"


def acquire(job_id, owner_id, worker_id):
    with psycopg.connect(os.environ["DATABASE_URL"]) as conn:
        return conn.execute(
            "select public.acquire_generation_worker_lease(%s, %s, %s, 120)",
            (job_id, owner_id, worker_id),
        ).fetchone()[0]


def main():
    if psycopg is None:
        raise RuntimeError("psycopg is required for the disposable PostgreSQL contract test")
    job_id = str(uuid.uuid4())
    with psycopg.connect(os.environ["DATABASE_URL"]) as conn:
        conn.execute(
            "insert into public.generation_jobs(id, owner_id, kind) values (%s, %s, 'music')",
            (job_id, OWNER_A),
        )

    # Concurrent workers: exactly one receives a token for the same live job.
    with ThreadPoolExecutor(max_workers=24) as pool:
        tokens = list(pool.map(lambda n: acquire(job_id, OWNER_A, f"worker-{n}"), range(24)))
    winners = [token for token in tokens if token is not None]
    assert len(winners) == 1, f"expected one lease winner, got {len(winners)}"
    first_token = winners[0]

    # Another owner cannot lease a job they do not own.
    assert acquire(job_id, OWNER_B, "foreign-worker") is None

    # Expired lease can be reclaimed; token rotation fences the old worker.
    with psycopg.connect(os.environ["DATABASE_URL"]) as conn:
        conn.execute(
            "update public.generation_worker_leases "
            "set expires_at = clock_timestamp() - interval '1 second' where job_id = %s",
            (job_id,),
        )
    second_token = acquire(job_id, OWNER_A, "replacement-worker")
    assert second_token is not None and second_token != first_token

    with psycopg.connect(os.environ["DATABASE_URL"]) as conn:
        stale_release = conn.execute(
            "select public.release_generation_worker_lease(%s, %s, %s)",
            (job_id, OWNER_A, first_token),
        ).fetchone()[0]
        assert stale_release is False, "stale worker must not release a replacement lease"

        # Wrong owner/token cannot release; current token can.
        foreign_release = conn.execute(
            "select public.release_generation_worker_lease(%s, %s, %s)",
            (job_id, OWNER_B, second_token),
        ).fetchone()[0]
        assert foreign_release is False
        released = conn.execute(
            "select public.release_generation_worker_lease(%s, %s, %s)",
            (job_id, OWNER_A, second_token),
        ).fetchone()[0]
        assert released is True

    # A released job can be acquired again.
    third_token = acquire(job_id, OWNER_A, "final-worker")
    assert third_token is not None

    # PostgreSQL JSONB contract for the reconciler's PostgREST-style filter semantics.
    # This validates JSON path selection/order/limit and owner-scoped mutations,
    # but deliberately does not claim to test PostgREST HTTP query parsing.
    with psycopg.connect(os.environ["DATABASE_URL"]) as conn:
        conn.execute("alter table public.generation_jobs add column settings jsonb not null default '{}'::jsonb")
        conn.execute("alter table public.generation_jobs add column updated_at timestamptz not null default clock_timestamp()")
        conn.execute("create table if not exists public.media_assets (id uuid primary key, owner_id uuid not null)")
        cleanup_ids = [str(uuid.uuid4()) for _ in range(3)]
        for index, cleanup_id in enumerate(cleanup_ids):
            conn.execute(
                """insert into public.generation_jobs(id, owner_id, kind, settings, updated_at)
                   values (%s, %s, 'music', %s::jsonb, clock_timestamp() + (%s * interval '1 second'))""",
                (cleanup_id, OWNER_A, '{"provider":"lyria","storage_cleanup":{"required":true}}', index),
            )
        conn.execute(
            """insert into public.generation_jobs(id, owner_id, kind, settings)
               values (%s, %s, 'speech', '{"storage_cleanup":{"required":false}}')""",
            (str(uuid.uuid4()), OWNER_A),
        )
        selected = conn.execute(
            """select id from public.generation_jobs
                where settings->'storage_cleanup'->>'required' = 'true'
                order by updated_at asc limit 2"""
        ).fetchall()
        assert len(selected) == 2
        assert str(selected[0][0]) == cleanup_ids[0]
        assert str(selected[1][0]) == cleanup_ids[1]

        asset_id = str(uuid.uuid4())
        conn.execute("insert into public.media_assets(id, owner_id) values (%s, %s)", (asset_id, OWNER_A))
        deleted = conn.execute(
            "delete from public.media_assets where id = %s and owner_id = %s returning id",
            (asset_id, OWNER_A),
        ).fetchone()
        assert deleted is not None
        foreign_asset = str(uuid.uuid4())
        conn.execute("insert into public.media_assets(id, owner_id) values (%s, %s)", (foreign_asset, OWNER_B))
        foreign_delete = conn.execute(
            "delete from public.media_assets where id = %s and owner_id = %s returning id",
            (foreign_asset, OWNER_A),
        ).fetchone()
        assert foreign_delete is None

        target_id = cleanup_ids[0]
        conn.execute(
            """update public.generation_jobs
                  set settings = jsonb_set(settings, '{storage_cleanup,required}', 'false'::jsonb)
                where id = %s and owner_id = %s""",
            (target_id, OWNER_A),
        )
        preserved = conn.execute(
            "select settings->>'provider', settings->'storage_cleanup'->>'required' "
            "from public.generation_jobs where id = %s and owner_id = %s",
            (target_id, OWNER_A),
        ).fetchone()
        assert preserved == ("lyria", "false"), f"unrelated JSON settings were not preserved: {preserved}"

    print("PASS: JSONB marker selection/order/limit, owner-scoped metadata delete, JSON settings preservation, concurrent lease acquisition, expiry/reclaim, token fencing and safe release")


if __name__ == "__main__":
    main()
