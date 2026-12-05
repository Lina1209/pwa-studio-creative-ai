"""Disposable-PostgreSQL integration test for atomic generation quotas."""
from concurrent.futures import ThreadPoolExecutor
import os
import uuid

try:
    import psycopg
except ModuleNotFoundError:  # Unit-test discovery does not install integration-only dependencies.
    psycopg = None


OWNER_A = "00000000-0000-0000-0000-000000000001"
OWNER_B = "00000000-0000-0000-0000-000000000002"


def reserve(owner=OWNER_A, kind="image", limit=5, window=3600):
    with psycopg.connect(os.environ["DATABASE_URL"]) as conn:
        row = conn.execute(
            "select public.reserve_generation_quota(%s, %s, %s, %s)",
            (owner, kind, limit, window),
        ).fetchone()
        return row[0]


def main():
    if psycopg is None:
        raise RuntimeError("Install psycopg[binary] to run this disposable-PostgreSQL integration test")

    # Many simultaneous calls for one owner must never exceed the limit.
    with ThreadPoolExecutor(max_workers=20) as pool:
        results = list(pool.map(lambda _: reserve(), range(20)))
    allowed = [r for r in results if r["allowed"]]
    denied = [r for r in results if not r["allowed"]]
    assert len(allowed) == 5, f"expected 5 reservations, got {len(allowed)}"
    assert len(denied) == 15, f"expected 15 denials, got {len(denied)}"

    # A different owner has an independent quota.
    other = reserve(owner=OWNER_B)
    assert other["allowed"], "owner B must have an independent quota"

    # Releasing a reservation makes capacity available again.
    reservation_id = allowed[0]["reservation_id"]
    with psycopg.connect(os.environ["DATABASE_URL"]) as conn:
        released = conn.execute(
            "select public.release_generation_quota(%s)", (reservation_id,)
        ).fetchone()[0]
        assert released is True
    next_slot = reserve()
    assert next_slot["allowed"], "released reservation should free one slot"

    # Once attached, a reservation is represented by the generation job count.
    job_id = str(uuid.uuid4())
    with psycopg.connect(os.environ["DATABASE_URL"]) as conn:
        conn.execute(
            "insert into public.generation_jobs(id, owner_id, kind) values (%s, %s, 'image')",
            (job_id, OWNER_A),
        )
        conn.execute(
            "select public.attach_generation_quota_reservation(%s, %s)",
            (next_slot["reservation_id"], job_id),
        )
        conn.execute(
            "select public.release_generation_quota(%s)",
            (next_slot["reservation_id"],),
        )
    with psycopg.connect(os.environ["DATABASE_URL"]) as conn:
        count = conn.execute(
            "select count(*) from public.generation_jobs where owner_id=%s and kind='image'",
            (OWNER_A,),
        ).fetchone()[0]
        assert count == 1, f"attached job should count toward quota, got {count}"

    # Invalid NULL kind must be rejected, not turn into an opaque lock error.
    try:
        reserve(kind=None)
    except psycopg.Error:
        pass
    else:
        raise AssertionError("NULL generation kind must be rejected")

    print("PASS: concurrent cap, owner isolation, release, job attachment, NULL validation")


if __name__ == "__main__":
    main()
