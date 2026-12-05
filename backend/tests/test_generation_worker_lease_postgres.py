"""Disposable PostgreSQL contract tests for fenced per-job worker leases."""
from concurrent.futures import ThreadPoolExecutor
import os
import uuid

import psycopg

OWNER_A = "00000000-0000-0000-0000-000000000001"
OWNER_B = "00000000-0000-0000-0000-000000000002"


def acquire(job_id, owner_id, worker_id):
    with psycopg.connect(os.environ["DATABASE_URL"]) as conn:
        return conn.execute(
            "select public.acquire_generation_worker_lease(%s, %s, %s, 120)",
            (job_id, owner_id, worker_id),
        ).fetchone()[0]


def main():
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

    print("PASS: concurrent acquisition, owner isolation, expiry/reclaim, token fencing and safe release")


if __name__ == "__main__":
    main()
