#!/usr/bin/env python3
"""Synthetic PostgreSQL 17 tests for atomic generation settlement."""
import os
import subprocess

OWNER = "00000000-0000-4000-8000-000000000004"

def psql(sql, ok=True):
    r = subprocess.run(["psql","-X","-v","ON_ERROR_STOP=1","-At","-c",sql],
        text=True,capture_output=True,env=os.environ.copy(),check=False)
    if ok and r.returncode: raise AssertionError(r.stderr+"\\n"+sql)
    if not ok and r.returncode == 0: raise AssertionError("expected SQL failure: "+sql)
    return [x.strip() for x in r.stdout.splitlines() if x.strip()]

def scalar(sql):
    rows=psql(sql)
    assert rows, "expected scalar output; SQL returned no non-empty rows: "+sql
    return rows[-1]

def admit(n):
    # COALESCE every return column so NULL IDs on a legitimate refusal remain
    # visible as an outcome (for example insufficient_balance), not an empty row.
    return scalar(
      "select coalesce(outcome,'')||'|'||coalesce(job_id::text,'')||'|'||"
      "coalesce(hold_id::text,'')||'|'||coalesce(outbox_id::text,'') "
      "from public.admit_generation_atomically("
      f"'{OWNER}','f{int(n,16):063x}','{'a'*64}',"
      f"'81000000-0000-4000-8000-{int(n,16):012d}',"
      f"'82000000-0000-4000-8000-{int(n,16):012d}',"
      f"'settlement-outbox-event-{n}','settlement-quote-{n}','tariff-v1',1,"
      f"'{'c'*64}',20,900)"
    )

def settle(job, status, key, credits, cost, output=None, asset=None, estimated="false"):
    return scalar(
      "select public.settle_generation_job("
      f"'{job}','{OWNER}','{key}','provider-{job[-1]}','{status}',"
      f"'{'d'*64}',{estimated},'{'c'*64}',{credits},{cost},"
      f"{('null' if output is None else chr(39)+output+chr(39))},"
      f"{('null' if asset is None else chr(39)+asset+chr(39))})"
    )

def main():
    assert scalar("select public.apply_customer_wallet_credit_event("
      f"'{OWNER}','settlement-seed-event-0001','admin_grant',100,null,null,'settlement_test')")=="applied"

    admitted=admit("1")
    assert admitted.startswith("admitted|"), admitted
    _,job,hold,_=admitted.split("|")
    psql(f"update public.customer_generation_jobs set provider_job_id='provider-1',provider_status='succeeded',state='collecting' where id='{job}'")
    out="e"*64
    asset="91000000-0000-4000-8000-000000000001"
    psql(f"insert into public.media_assets(id,owner_id,storage_path,metadata) values ('{asset}','{OWNER}','generated/{OWNER}/{job}/{out}.png',jsonb_build_object('generation_job_id','{job}','sha256','{out}'))")
    assert settle(job,"succeeded","settlement-success-event-0001",12,350,out,asset)=="captured"
    assert settle(job,"succeeded","settlement-success-event-0001",12,350,out,asset)=="already_settled"
    assert settle(job,"succeeded","settlement-success-event-0001",11,350,out,asset)=="settlement_conflict"
    assert scalar(f"select state from public.customer_generation_jobs where id='{job}'")=="succeeded"
    assert scalar(f"select state||'|'||captured_credits::text from public.customer_wallet_holds where id='{hold}'")=="captured|12"
    assert scalar(f"select available_credits::text||'|'||held_credits::text||'|'||spent_credits::text from public.customer_wallet_accounts where owner_id='{OWNER}'")=="88|0|12"

    failed=admit("2")
    assert failed.startswith("admitted|"), failed
    _,job2,hold2,_=failed.split("|")
    psql(f"update public.customer_generation_jobs set provider_job_id='provider-2',provider_status='failed',state='reconciliation_required' where id='{job2}'")
    psql(f"update public.customer_wallet_holds set outcome_status='unknown' where id='{hold2}'")
    assert settle(job2,"failed","settlement-failure-event-0002",0,0)=="released"
    assert scalar(f"select state from public.customer_generation_jobs where id='{job2}'")=="failed"
    assert scalar(f"select state||'|'||outcome_status from public.customer_wallet_holds where id='{hold2}'")=="released|confirmed_failure"
    assert scalar(f"select available_credits::text||'|'||held_credits::text||'|'||spent_credits::text from public.customer_wallet_accounts where owner_id='{OWNER}'")=="88|0|12"

    bad=admit("3")
    assert bad.startswith("admitted|"), bad
    _,job3,_,_=bad.split("|")
    psql(f"update public.customer_generation_jobs set provider_job_id='provider-3',provider_status='succeeded',state='collecting' where id='{job3}'")
    psql(f"select public.settle_generation_job('{job3}','{OWNER}','settlement-invalid-estimated-0003','provider-3','succeeded','{'d'*64}',true,'{'c'*64}',5,1,'{'e'*64}','91000000-0000-4000-8000-000000000003')",ok=False)
    psql(f"select public.settle_generation_job('{job3}','{OWNER}','settlement-invalid-no-output-0003','provider-3','succeeded','{'d'*64}',false,'{'c'*64}',5,1,null,null)",ok=False)
    assert scalar(f"select state from public.customer_generation_jobs where id='{job3}'")=="collecting"
    assert scalar(f"select count(*)::text from public.generation_settlements where job_id='{job3}'")=="0"
    # Reject mismatched job, digest and canonical storage path.
    wrong_job_asset="91000000-0000-4000-8000-000000000013"
    wrong_sha_asset="91000000-0000-4000-8000-000000000023"
    wrong_path_asset="91000000-0000-4000-8000-000000000033"
    psql(f"insert into public.media_assets(id,owner_id,storage_path,metadata) values "
      f"('{wrong_job_asset}','{OWNER}','generated/{OWNER}/{job3}/{'e'*64}.png',jsonb_build_object('generation_job_id','{job}','sha256','{'e'*64}')), "
      f"('{wrong_sha_asset}','{OWNER}','generated/{OWNER}/{job3}/{'e'*64}.png',jsonb_build_object('generation_job_id','{job3}','sha256','{'f'*64}')), "
      f"('{wrong_path_asset}','{OWNER}','generated/{OWNER}/wrong-folder/{'e'*64}.png',jsonb_build_object('generation_job_id','{job3}','sha256','{'e'*64}'))")
    for idx, bad_asset in enumerate((wrong_job_asset,wrong_sha_asset,wrong_path_asset), start=1):
        psql(f"select public.settle_generation_job('{job3}','{OWNER}','settlement-invalid-asset-{idx:04d}-0003','provider-3','succeeded','{'d'*64}',false,'{'c'*64}',5,1,'{'e'*64}','{bad_asset}')",ok=False)
    assert scalar(f"select count(*)::text from public.generation_settlements where job_id='{job3}'")=="0"
    print("PASS: atomic capture/release, immutable replay, changed-input conflict, unknown-hold terminal resolution, estimated-usage and missing-output rejection")

if __name__=="__main__":
    main()
