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



def claim_quote(owner, kind, quote_id):
    with psycopg.connect(os.environ["DATABASE_URL"]) as conn:
        row = conn.execute(
            "select public.claim_generation_quote(%s, %s, %s, %s)",
            (owner, kind, quote_id, 900),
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

    # Admission holds must expire quickly even though the rolling quota window is 1 hour.
    with psycopg.connect(os.environ["DATABASE_URL"]) as conn:
        hold = conn.execute(
            "select expires_at - clock_timestamp() from public.generation_quota_reservations where id = %s",
            (other["reservation_id"],),
        ).fetchone()[0]
        assert 0 < hold.total_seconds() <= 300, f"reservation hold must be <= 5 minutes, got {hold}"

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

    # A quota reservation is bound to its own owner and modality.
    foreign_reservation = reserve(owner=OWNER_A, kind="music")
    foreign_job_id = str(uuid.uuid4())
    with psycopg.connect(os.environ["DATABASE_URL"]) as conn:
        conn.execute(
            "insert into public.generation_jobs(id, owner_id, kind) values (%s, %s, 'music')",
            (foreign_job_id, OWNER_B),
        )
        foreign_attach = conn.execute(
            "select public.attach_generation_quota_reservation(%s, %s)",
            (foreign_reservation["reservation_id"], foreign_job_id),
        ).fetchone()[0]
        assert foreign_attach is None, "quota reservation must not attach across owners"

    wrong_kind_reservation = reserve(owner=OWNER_A, kind="music")
    wrong_kind_job_id = str(uuid.uuid4())
    with psycopg.connect(os.environ["DATABASE_URL"]) as conn:
        conn.execute(
            "insert into public.generation_jobs(id, owner_id, kind) values (%s, %s, 'speech')",
            (wrong_kind_job_id, OWNER_A),
        )
        wrong_kind_attach = conn.execute(
            "select public.attach_generation_quota_reservation(%s, %s)",
            (wrong_kind_reservation["reservation_id"], wrong_kind_job_id),
        ).fetchone()[0]
        assert wrong_kind_attach is None, "quota reservation must not attach to a different modality"

    # A reservation cannot be attached a second time to another job.
    first_job_id = str(uuid.uuid4())
    second_job_id = str(uuid.uuid4())
    reusable_reservation = reserve(owner=OWNER_B, kind="video")
    with psycopg.connect(os.environ["DATABASE_URL"]) as conn:
        conn.execute(
            "insert into public.generation_jobs(id, owner_id, kind) values (%s, %s, 'video'), (%s, %s, 'video')",
            (first_job_id, OWNER_B, second_job_id, OWNER_B),
        )
        first_attach = conn.execute(
            "select public.attach_generation_quota_reservation(%s, %s)",
            (reusable_reservation["reservation_id"], first_job_id),
        ).fetchone()[0]
        second_attach = conn.execute(
            "select public.attach_generation_quota_reservation(%s, %s)",
            (reusable_reservation["reservation_id"], second_job_id),
        ).fetchone()[0]
        assert first_attach is True
        assert second_attach is None, "an already attached reservation must not be rebound"

    # Invalid NULL kind must be rejected, not turn into an opaque lock error.
    try:
        reserve(kind=None)
    except psycopg.Error:
        pass
    else:
        raise AssertionError("NULL generation kind must be rejected")


    # Concurrent submissions of the same quote must produce exactly one claim.
    quote_id = "a" * 64
    with ThreadPoolExecutor(max_workers=20) as pool:
        quote_results = list(pool.map(lambda _: claim_quote(OWNER_A, "speech", quote_id), range(20)))
    quote_allowed = [r for r in quote_results if r["allowed"]]
    assert len(quote_allowed) == 1, f"expected one quote claim, got {len(quote_allowed)}"

    # Once attached to a job, a quote stays consumed even if its pending TTL is forced expired.
    claim_id = quote_allowed[0]["claim_id"]
    quote_job_id = str(uuid.uuid4())
    with psycopg.connect(os.environ["DATABASE_URL"]) as conn:
        conn.execute(
            "insert into public.generation_jobs(id, owner_id, kind) values (%s, %s, 'speech')",
            (quote_job_id, OWNER_A),
        )
        attached = conn.execute(
            "select public.attach_generation_quote_claim(%s, %s)",
            (claim_id, quote_job_id),
        ).fetchone()[0]
        assert attached is True
        conn.execute(
            "update public.generation_quote_claims set expires_at = now() - interval '1 second' where id = %s",
            (claim_id,),
        )
    replay = claim_quote(OWNER_A, "speech", quote_id)
    assert replay["allowed"] is False, "attached quote must remain consumed"

    # A quote claim cannot be attached to another owner's job, even via a valid service RPC call.
    owner_scoped_claim = claim_quote(OWNER_A, "music", "c" * 64)
    assert owner_scoped_claim["allowed"], "owner-scoped claim should be allowed"
    foreign_job_id = str(uuid.uuid4())
    with psycopg.connect(os.environ["DATABASE_URL"]) as conn:
        conn.execute(
            "insert into public.generation_jobs(id, owner_id, kind) values (%s, %s, 'music')",
            (foreign_job_id, OWNER_B),
        )
        foreign_attach = conn.execute(
            "select public.attach_generation_quote_claim(%s, %s)",
            (owner_scoped_claim["claim_id"], foreign_job_id),
        ).fetchone()[0]
        assert foreign_attach is None, "claim must not attach across owners"

    # An expired pending claim must rotate its token; a delayed original request
    # must not be able to attach the newly reclaimed claim to its own job.
    stale_quote_id = "b" * 64
    stale_claim = claim_quote(OWNER_B, "speech", stale_quote_id)
    assert stale_claim["allowed"], "initial pending claim should be allowed"
    with psycopg.connect(os.environ["DATABASE_URL"]) as conn:
        conn.execute(
            "update public.generation_quote_claims set expires_at = now() - interval '1 second' where id = %s",
            (stale_claim["claim_id"],),
        )
    reclaimed = claim_quote(OWNER_B, "speech", stale_quote_id)
    assert reclaimed["allowed"], "expired pending claim should be reclaimable"
    assert reclaimed["claim_id"] != stale_claim["claim_id"], "reclaim must rotate the claim token"
    stale_job_id = str(uuid.uuid4())
    with psycopg.connect(os.environ["DATABASE_URL"]) as conn:
        conn.execute(
            "insert into public.generation_jobs(id, owner_id, kind) values (%s, %s, 'speech')",
            (stale_job_id, OWNER_B),
        )
        stale_attach = conn.execute(
            "select public.attach_generation_quote_claim(%s, %s)",
            (stale_claim["claim_id"], stale_job_id),
        ).fetchone()[0]
        assert stale_attach is None, "expired/stale claim token must not attach"

    # If claim attachment failed after a job was created, expiry must not reopen the quote.
    persisted_quote_id = "d" * 64
    pending_claim = claim_quote(OWNER_A, "image", persisted_quote_id)
    assert pending_claim["allowed"], "initial quote claim should be allowed"
    persisted_job_id = str(uuid.uuid4())
    with psycopg.connect(os.environ["DATABASE_URL"]) as conn:
        conn.execute(
            """insert into public.generation_jobs(id, owner_id, kind, settings)
               values (%s, %s, 'image', %s::jsonb)""",
            (persisted_job_id, OWNER_A, '{"quote_id":"' + persisted_quote_id + '"}'),
        )
        conn.execute(
            "update public.generation_quote_claims set expires_at = now() - interval '1 second' where id = %s",
            (pending_claim["claim_id"],),
        )
    after_job_persisted = claim_quote(OWNER_A, "image", persisted_quote_id)
    assert after_job_persisted["allowed"] is False, "persisted job must block quote replay after claim expiry"

    print("PASS: quota concurrency, quote claim concurrency, quote replay protection, owner isolation, release and job attachment")


if __name__ == "__main__":
    main()
