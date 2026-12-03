#!/usr/bin/env python3
"""Synthetic PostgreSQL 17 tests for durable outbox worker lease semantics."""
import os
import subprocess
from concurrent.futures import ThreadPoolExecutor

OWNER = "00000000-0000-4000-8000-000000000004"

def psql(sql, *, expect_success=True):
    result = subprocess.run(
        ["psql", "-X", "-v", "ON_ERROR_STOP=1", "-At", "-c", sql],
        text=True, capture_output=True, env=os.environ.copy(), check=False,
    )
    if expect_success and result.returncode:
        raise AssertionError(result.stderr + "\nSQL: " + sql)
    if not expect_success and result.returncode == 0:
        raise AssertionError("Expected SQL failure: " + sql)
    return [line.strip() for line in result.stdout.splitlines() if line.strip()]

def scalar(sql):
    rows = psql(sql)
    assert rows, "expected scalar output"
    return rows[-1]

def admit(suffix, credits=10):
    return scalar(
        "select outcome||'|'||job_id::text||'|'||hold_id::text||'|'||outbox_id::text "
        "from public.admit_generation_atomically("
        f"'{OWNER}','{suffix*64}','{'a'*64}',"
        f"'51000000-0000-4000-8000-{int(suffix,16):012d}',"
        f"'52000000-0000-4000-8000-{int(suffix,16):012d}',"
        f"'worker-test-event-{suffix}','worker-quote-{suffix}','tariff-v1',1,"
        f"'{'c'*64}',{credits},500)"
    )

def claim(worker, allow_expired=False, event_type=None):
    rows = psql(
        "select outbox_id::text||'|'||job_id::text||'|'||event_type||'|'||"
        "event_key||'|'||lease_owner||'|'||fencing_token::text||'|'||attempt::text "
        f"from public.claim_generation_outbox('{worker}',1,30,{str(allow_expired).lower()},{'null' if event_type is None else chr(39)+event_type+chr(39)})"
    )
    return rows[0] if rows else None

def main():
    # The preceding atomic-admission PG17 script shares this disposable database
    # and intentionally leaves its own submit events pending. Retire only those
    # fixture leftovers so this worker test exercises the events it creates below.
    psql(
        "update public.generation_outbox set state='dead',lease_owner=null,"
        "lease_expires_at=null,updated_at=now() where state='pending'"
    )

    assert scalar(
        "select public.apply_customer_wallet_credit_event("
        f"'{OWNER}','worker-seed-event-0001','admin_grant',100,null,null,'worker_test_seed')"
    ) == "applied"

    # Two concurrent workers must not receive the same pending event.
    a = admit("1")
    b = admit("2")
    assert a.startswith("admitted|") and b.startswith("admitted|")
    with ThreadPoolExecutor(max_workers=2) as pool:
        claims = list(pool.map(claim, ["worker-A", "worker-B"]))
    assert all(claims) and claims[0].split("|")[0] != claims[1].split("|")[0], claims

    # Persist SUBMITTING before provider submit, then verify the new lease can persist
    # the provider identity before acknowledging the outbox event.
    first = claims[0].split("|")
    outbox_id, first_job_id, old_worker, old_token = first[0], first[1], first[4], int(first[5])
    assert scalar(
        "select public.mark_generation_job_submitting("
        f"'{first_job_id}','{outbox_id}','{old_worker}',{old_token})"
    ) == "submitting"
    psql(f"update public.generation_outbox set lease_expires_at=now()-interval '1 second' where id='{outbox_id}'")
    reclaimed = claim("worker-C", allow_expired=True)
    assert reclaimed, "expired lease was not reclaimed"
    current = reclaimed.split("|")
    assert current[0] == outbox_id and int(current[5]) == old_token + 1, (first, current)
    stale = scalar(
        f"select public.ack_generation_outbox('{outbox_id}','{old_worker}',{old_token})"
    )
    assert stale == "stale_lease", stale
    assert scalar(
        "select public.mark_generation_job_submitting("
        f"'{first_job_id}','{outbox_id}','{old_worker}',{old_token})"
    ) == "stale_lease_or_invalid_state"
    assert scalar(
        "select public.record_generation_job_submission("
        f"'{first_job_id}','{outbox_id}','{old_worker}',{old_token},"
        "'provider-job-stale','accepted')"
    ) == "stale_lease_or_conflict"
    assert scalar(
        "select public.record_generation_job_submission("
        f"'{first_job_id}','{outbox_id}','worker-C',{old_token+1},"
        "'provider-job-worker-test','accepted')"
    ) == "recorded"
    ack = scalar(
        f"select public.ack_generation_outbox('{outbox_id}','worker-C',{old_token+1})"
    )
    assert ack == "delivered", ack
    assert scalar(
        f"select state||'|'||provider_job_id||'|'||provider_status from public.customer_generation_jobs where id='{first_job_id}'"
    ) == "submitted|provider-job-worker-test|accepted"
    assert scalar(
        f"select public.ack_generation_outbox('{outbox_id}','worker-C',{old_token+1})"
    ) == "already_delivered"

    # A definite retry is delayed; subsequent attempt can be terminally dead-lettered.
    # Keep the admitted bundle as the source of truth; independently verify
    # the claimed event points to that exact job and hold.
    admissions = {tuple(item.split("|")[1:4]) for item in (a, b)}
    claimed_bundles = {(row.split("|")[0], row.split("|")[1]) for row in claims}
    assert claimed_bundles == {(bundle[2], bundle[0]) for bundle in admissions}, (admissions, claims)
    # The concurrent claim order is nondeterministic; select the bundle that was not acknowledged above.
    second_admission = next(item.split("|") for item in (a, b) if item.split("|")[3] != outbox_id)
    assert len(second_admission) == 4 and second_admission[0] == "admitted", second_admission
    _, second_job_id, second_hold_id, second_id = second_admission
    second = next(row.split("|") for row in claims if row.split("|")[0] == second_id)
    assert second[1] == second_job_id, (second_admission, second)
    linked_holds = scalar(
        f"select count(*)::text from public.customer_wallet_holds where id='{second_hold_id}' and generation_job_id='{second_job_id}' and state='held' and outcome_status='pending'"
    )
    if linked_holds != "1":
        job_debug = scalar(
            f"select owner_id::text||'|'||state from public.customer_generation_jobs where id='{second_job_id}'"
        )
        outbox_debug = scalar(
            f"select job_id::text||'|'||state||'|'||lease_owner from public.generation_outbox where id='{second_id}'"
        )
        hold_debug = psql(
            "select id::text||'|'||coalesce(generation_job_id::text,'NULL')||'|'||state||'|'||outcome_status from public.customer_wallet_holds"
        )
        raise AssertionError(
            f"expected one pending hold for job {second_job_id}; found {linked_holds}; "
            f"job={job_debug}; outbox={outbox_debug}; holds={hold_debug}"
        )
    retry_first = scalar(
        f"select public.retry_generation_outbox('{second_id}','{second[4]}',{second[5]},'pre_submit_transient',1,2)"
    )
    if retry_first != "retry_scheduled":
        outbox_debug = scalar(
            f"select state||'|'||coalesce(lease_owner,'NULL')||'|'||fencing_token::text||'|'||attempt::text from public.generation_outbox where id='{second_id}'"
        )
        job_state = scalar(
            f"select state from public.customer_generation_jobs where id='{second_job_id}'"
        )
        raise AssertionError(
            f"first retry expected retry_scheduled, got {retry_first}; "
            f"claim={second}; outbox={outbox_debug}; job={job_state}"
        )
    psql(f"update public.generation_outbox set available_at=now()-interval '1 second' where id='{second_id}'")
    retry_claim = claim("worker-D").split("|")
    assert retry_claim[0] == second_id and int(retry_claim[6]) == 2, retry_claim
    assert scalar(
        f"select public.retry_generation_outbox('{second_id}','worker-D',{retry_claim[5]},'pre_submit_transient',1,2)"
    ) == "dead"
    second_hold_id = scalar(
        f"select id::text from public.customer_wallet_holds where generation_job_id='{second_job_id}'"
    )
    assert scalar(
        f"select state from public.customer_generation_jobs where id='{second_job_id}'"
    ) == "failed"
    assert scalar(
        f"select state from public.customer_wallet_holds where id='{second_hold_id}'"
    ) == "released"

    # Ensure both initial submit events reached terminal states before the next admission.
    initial_states = scalar(
        f"select string_agg(id::text||'='||state,',' order by id) from public.generation_outbox where id in ('{outbox_id}','{second_id}')"
    )
    assert scalar(
        f"select count(*)::text from public.generation_outbox where id in ('{outbox_id}','{second_id}') and state in ('pending','leased')"
    ) == "0", f"initial submit events were not terminal: {initial_states}"

    # Ambiguous provider outcome preserves held credits and creates reconciliation only.
    c = admit("3")
    _, job_id, hold_id, unknown_id = c.split("|")
    pending_submit_events = scalar(
        "select coalesce(string_agg(id::text||'='||state,',' order by created_at,id),'none') "
        "from public.generation_outbox where event_type='generation.submit' and state='pending'"
    )
    assert pending_submit_events == f"{unknown_id}=pending", (
        f"unexpected pending submit events before reconciliation test: {pending_submit_events}"
    )
    unknown_claim = claim("worker-E", event_type="generation.submit").split("|")
    assert unknown_claim[0] == unknown_id, unknown_claim
    transition = scalar(
        "select public.mark_generation_outbox_unknown("
        f"'{unknown_id}','worker-E',{unknown_claim[5]},"
        "'53000000-0000-4000-8000-000000000003','worker-reconcile-event-0003')"
    )
    assert transition == "reconciliation_queued", transition
    assert scalar(f"select state from public.customer_generation_jobs where id='{job_id}'") == "reconciliation_required"
    assert scalar(f"select state||'|'||outcome_status from public.customer_wallet_holds where id='{hold_id}'") == "held|unknown"
    assert scalar(
        f"select state from public.generation_outbox where id='{unknown_id}'"
    ) == "dead"
    assert scalar(
        f"select event_type||'|'||state from public.generation_outbox where job_id='{job_id}' and event_type='generation.reconcile'"
    ) == "generation.reconcile|pending"

    # A provider that is disabled/unavailable fails before submit: the job is
    # terminally failed and the untouched customer hold is released atomically.
    d = admit("4")
    _, failed_job_id, failed_hold_id, failed_outbox_id = d.split("|")
    failed_claim = claim("worker-F", event_type="generation.submit").split("|")
    assert failed_claim[0] == failed_outbox_id, failed_claim
    assert scalar(
        "select public.fail_generation_before_submit("
        f"'{failed_job_id}','{failed_outbox_id}','worker-F',{failed_claim[5]})"
    ) == "failed_no_charge"
    assert scalar(
        f"select state from public.customer_generation_jobs where id='{failed_job_id}'"
    ) == "failed"
    assert scalar(
        f"select state from public.customer_wallet_holds where id='{failed_hold_id}'"
    ) == "released"
    assert scalar(
        f"select state from public.generation_outbox where id='{failed_outbox_id}'"
    ) == "dead"

    assert scalar(
        f"select available_credits::text||'|'||held_credits::text from public.customer_wallet_accounts where owner_id='{OWNER}'"
    ) == "80|20"
    # The submit worker must not consume reconciliation events.
    assert claim("worker-submit-filter", event_type="generation.submit") is None
    assert scalar(
        f"select state from public.generation_outbox where job_id='{job_id}' and event_type='generation.reconcile'"
    ) == "pending"

    print("PASS: concurrent claim exclusivity, expired-lease fencing, stale ack rejection, ack replay, bounded retry/dead-letter, unknown-outcome hold preservation and reconciliation enqueue")

if __name__ == "__main__":
    main()
