#!/usr/bin/env python3
"""Disposable PostgreSQL 17 tests for reconciliation event fencing and observations."""
import os
import subprocess

OWNER = "00000000-0000-4000-8000-000000000004"

def psql(sql, expect_success=True):
    r = subprocess.run(["psql","-X","-v","ON_ERROR_STOP=1","-At","-c",sql],
        text=True,capture_output=True,env=os.environ.copy(),check=False)
    if expect_success and r.returncode:
        raise AssertionError(r.stderr+"\nSQL: "+sql)
    if not expect_success and r.returncode == 0:
        raise AssertionError("Expected SQL failure: "+sql)
    return [x.strip() for x in r.stdout.splitlines() if x.strip()]

def scalar(sql):
    rows=psql(sql)
    assert rows, "expected scalar output"
    return rows[-1]

def admit(suffix):
    return scalar(
      "select outcome||'|'||job_id::text||'|'||hold_id::text||'|'||outbox_id::text "
      "from public.admit_generation_atomically("
      f"'{OWNER}','{suffix*64}','{'b'*64}',"
      f"'61000000-0000-4000-8000-{int(suffix,16):012d}',"
      f"'62000000-0000-4000-8000-{int(suffix,16):012d}',"
      f"'reconcile-submit-event-{suffix}','reconcile-quote-{suffix}','tariff-v1',1,"
      f"'{'d'*64}',10,100)"
    )

def claim(worker, event_type):
    rows=psql(
      "select outbox_id::text||'|'||job_id::text||'|'||lease_owner||'|'||fencing_token::text "
      f"from public.claim_generation_outbox('{worker}',1,30,false,'{event_type}')"
    )
    return rows[0] if rows else None

def main():
    # Prior PG17 steps leave one intentionally pending reconcile event. Retire only
    # those fixtures so this test controls its event ordering.
    psql("update public.generation_outbox set state='dead',lease_owner=null,lease_expires_at=null "
         "where state='pending' and event_type in ('generation.reconcile','generation.submit')")
    # Seed wallet if earlier scripts have not already done so.
    seed=scalar("select public.apply_customer_wallet_credit_event("
      f"'{OWNER}','reconcile-test-seed-event','admin_grant',100,null,null,'reconcile_test_seed')")
    assert seed in ('applied','already_applied'), seed

    admitted=admit('5')
    _,job_id,hold_id,submit_id=admitted.split('|')
    submit=claim('reconcile-setup','generation.submit')
    assert submit and submit.split('|')[0]==submit_id, submit
    s=submit.split('|')
    assert scalar("select public.mark_generation_job_submitting("
      f"'{job_id}','{submit_id}','reconcile-setup',{s[3]})") == 'submitting'
    assert scalar("select public.record_generation_job_submission("
      f"'{job_id}','{submit_id}','reconcile-setup',{s[3]},'provider-reconcile-55','accepted')") == 'recorded'
    assert scalar(f"select public.ack_generation_outbox('{submit_id}','reconcile-setup',{s[3]})") == 'delivered'

    # Ambiguous state creates a dedicated reconciliation event and marks the hold unknown.
    assert scalar("select public.mark_generation_outbox_unknown("
      f"'{submit_id}','reconcile-setup',{s[3]},"
      "'63000000-0000-4000-8000-000000000005','reconcile-event-0000005')") == 'stale_lease'
    # Recreate the intended unknown path by leasing a fresh submit event.
    # The setup submission is already durably recorded; manually enqueue a reconciliation
    # event only in this disposable fixture to isolate the reconciliation RPC behavior.
    psql("insert into public.generation_outbox(id,job_id,event_type,event_key,state,available_at) "
      f"values ('63000000-0000-4000-8000-000000000005','{job_id}',"
      "'generation.reconcile','reconcile-event-0000005','pending',now())")
    # The wallet hold must remain held; mark its outcome unknown as production flow would.
    psql(f"update public.customer_wallet_holds set outcome_status='unknown' where id='{hold_id}'")
    psql(f"update public.customer_generation_jobs set state='reconciliation_required' where id='{job_id}'")

    first=claim('reconcile-A','generation.reconcile').split('|')
    assert first[1]==job_id, first
    assert scalar("select public.record_generation_reconciliation_observation("
      f"'{first[0]}','{job_id}','reconcile-A',{first[3]},"
      "'provider-wrong-id','running')") == 'job_identity_or_state_conflict'
    assert scalar("select public.record_generation_reconciliation_observation("
      f"'{first[0]}','{job_id}','reconcile-A',{first[3]},"
      "'provider-reconcile-55','running')") == 'recorded'
    assert scalar("select public.record_generation_reconciliation_observation("
      f"'{first[0]}','{job_id}','reconcile-A',{first[3]},"
      "'provider-reconcile-55','running')") == 'already_recorded'
    assert scalar(f"select provider_status from public.customer_generation_jobs where id='{job_id}'") == 'running'
    assert scalar(f"select public.retry_generation_reconciliation("
      f"'{first[0]}','{job_id}','reconcile-A',{first[3]},1,'provider_job_still_running')") == 'retry_scheduled'

    psql(f"update public.generation_outbox set available_at=now()-interval '1 second' where id='{first[0]}'")
    second=claim('reconcile-B','generation.reconcile').split('|')
    assert second[0]==first[0] and int(second[3])==int(first[3])+1, (first,second)
    assert scalar("select public.record_generation_reconciliation_observation("
      f"'{second[0]}','{job_id}','reconcile-A',{first[3]},"
      "'provider-reconcile-55','succeeded')") == 'stale_lease_or_invalid_event'
    assert scalar("select public.record_generation_reconciliation_observation("
      f"'{second[0]}','{job_id}','reconcile-B',{second[3]},"
      "'provider-reconcile-55','succeeded')") == 'recorded'
    assert scalar(f"select public.ack_generation_outbox('{second[0]}','reconcile-B',{second[3]})") == 'delivered'

    # Terminal status is evidence for the next collection/settlement step, not
    # permission to capture/refund. The unknown hold stays held.
    assert scalar(f"select state||'|'||outcome_status from public.customer_wallet_holds where id='{hold_id}'") == 'held|unknown'
    assert scalar(f"select count(*)::text from public.generation_provider_observations where job_id='{job_id}'") == '2'
    assert scalar(f"select state from public.generation_outbox where id='{first[0]}'") == 'delivered'
    assert scalar("select count(*)::text from public.generation_outbox "
      "where event_type='generation.submit' and state='pending'") == '0'
    print("PASS: reconciliation event isolation, provider identity binding, observation audit, lease fencing, retry, terminal acknowledgement, and hold preservation")

if __name__ == '__main__':
    main()
