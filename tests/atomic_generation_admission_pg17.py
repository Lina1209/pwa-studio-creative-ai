#!/usr/bin/env python3
"""Synthetic PostgreSQL 17 tests for atomic job + hold + outbox admission."""
import os
import subprocess

OWNER = "00000000-0000-4000-8000-000000000003"

def psql(sql, *, expect_success=True):
    result = subprocess.run(
        ["psql", "-X", "-v", "ON_ERROR_STOP=1", "-At", "-c", sql],
        text=True, capture_output=True, env=os.environ.copy(), check=False,
    )
    if expect_success and result.returncode:
        raise AssertionError(result.stderr + "\nSQL: " + sql)
    if not expect_success and result.returncode == 0:
        raise AssertionError("Expected SQL statement to fail but it succeeded: " + sql)
    return [line.strip() for line in result.stdout.splitlines() if line.strip()]

def scalar(sql):
    rows = psql(sql)
    assert rows, "expected scalar output"
    return rows[-1]

def call(*, idem, fingerprint, job, outbox, event, quote="quote-a", credits=30):
    return scalar(
        "select outcome||'|'||coalesce(job_id::text,'')||'|'||"
        "coalesce(hold_id::text,'')||'|'||coalesce(outbox_id::text,'') "
        "from public.admit_generation_atomically("
        f"'{OWNER}','{idem}','{fingerprint}','{job}','{outbox}','{event}',"
        f"'{quote}','tariff-v1',1,'{'c'*64}',{credits},1200)"
    )

def main():
    assert scalar(
        "select public.apply_customer_wallet_credit_event("
        f"'{OWNER}','atomic-seed-event-0001','admin_grant',100,null,null,'test_seed')"
    ) == "applied"

    idem = "a" * 64
    fingerprint = "b" * 64
    job = "10000000-0000-4000-8000-000000000001"
    outbox = "20000000-0000-4000-8000-000000000001"
    event = "atomic-admission-event-0001"

    first = call(idem=idem, fingerprint=fingerprint, job=job, outbox=outbox, event=event)
    parts = first.split("|")
    assert parts[0] == "admitted" and all(parts[1:]), first
    job_id, hold_id, outbox_id = parts[1:]

    # Exact replay returns the original immutable bundle without another hold.
    replay = call(idem=idem, fingerprint=fingerprint, job=job, outbox=outbox, event=event)
    assert replay == "duplicate|" + job_id + "|" + hold_id + "|" + outbox_id, replay

    # Same idempotency key with changed request/quote/job identity is rejected.
    changed = call(
        idem=idem, fingerprint="d" * 64,
        job="10000000-0000-4000-8000-000000000002",
        outbox="20000000-0000-4000-8000-000000000002",
        event="atomic-admission-event-0002",
    )
    assert changed.startswith("conflict|"), changed

    # Insufficient balance creates no job, hold, ledger event, or outbox row.
    insufficient = call(
        idem="e" * 64, fingerprint="f" * 64,
        job="10000000-0000-4000-8000-000000000003",
        outbox="20000000-0000-4000-8000-000000000003",
        event="atomic-admission-event-0003", credits=1000,
    )
    assert insufficient == "insufficient_balance|||", insufficient

    # Force a late outbox uniqueness violation. Earlier account/job/hold/ledger
    # writes must all roll back with the function statement.
    decoy_job = "30000000-0000-4000-8000-000000000001"
    psql(
        "insert into public.customer_generation_jobs("
        "id,owner_id,idempotency_key,request_fingerprint,quote_id,"
        "price_snapshot_id,price_snapshot_version,price_snapshot_digest,"
        "provider_budget_micro_usd,state) values("
        f"'{decoy_job}','{OWNER}','{'1'*64}','{'2'*64}','decoy-quote',"
        f"'tariff-v1',1,'{'c'*64}',0,'queued')"
    )
    psql(
        "insert into public.generation_outbox(id,job_id,event_type,event_key) values("
        f"'40000000-0000-4000-8000-000000000001','{decoy_job}',"
        "'generation.submit','late-collision-event-0001')"
    )
    before = scalar(
        "select available_credits::text||'|'||held_credits::text||'|'||spent_credits::text "
        f"from public.customer_wallet_accounts where owner_id='{OWNER}'"
    )
    psql(
        "select * from public.admit_generation_atomically("
        f"'{OWNER}','{'9'*64}','{'8'*64}',"
        "'10000000-0000-4000-8000-000000000004',"
        "'20000000-0000-4000-8000-000000000004','late-collision-event-0001',"
        "'rollback-quote','tariff-v1',1,'" + "c"*64 + "',10,500)",
        expect_success=False,
    )
    after = scalar(
        "select available_credits::text||'|'||held_credits::text||'|'||spent_credits::text "
        f"from public.customer_wallet_accounts where owner_id='{OWNER}'"
    )
    assert before == after, (before, after)
    assert scalar(
        "select count(*)::text from public.customer_generation_jobs "
        f"where owner_id='{OWNER}' and idempotency_key='{'9'*64}'"
    ) == "0"
    assert scalar(
        "select count(*)::text from public.customer_wallet_holds "
        f"where owner_id='{OWNER}' and idempotency_key='{'9'*64}'"
    ) == "0"

    # The successful bundle contains exactly one job, hold, outbox and hold ledger event.
    assert scalar(
        f"select count(*)::text from public.customer_generation_jobs where id='{job_id}'"
    ) == "1"
    assert scalar(
        f"select count(*)::text from public.customer_wallet_holds where id='{hold_id}'"
    ) == "1"
    assert scalar(
        f"select count(*)::text from public.generation_outbox where id='{outbox_id}' and state='pending'"
    ) == "1"
    assert scalar(
        f"select count(*)::text from public.customer_wallet_ledger where hold_id='{hold_id}' and event_type='generation_hold'"
    ) == "1"

    final = scalar(
        "select available_credits::text||'|'||held_credits::text||'|'||spent_credits::text "
        f"from public.customer_wallet_accounts where owner_id='{OWNER}'"
    )
    assert final == "70|30|0", final
    print("PASS: atomic bundle, exact replay, changed-input conflict, insufficient balance, late-failure rollback")

if __name__ == "__main__":
    main()
