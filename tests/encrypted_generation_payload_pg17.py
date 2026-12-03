#!/usr/bin/env python3
"""Synthetic PostgreSQL 17 tests for encrypted payload + atomic wallet admission."""
import os
import subprocess

OWNER = "00000000-0000-4000-8000-000000000003"
KEY = "7" * 64
FINGERPRINT = "6" * 64
JOB = "61000000-0000-4000-8000-000000000001"
OUTBOX = "62000000-0000-4000-8000-000000000001"
NONCE = "AQEBAQEBAQEBAQEB"  # 12 bytes
CIPHERTEXT = "AgICAgICAgICAgICAgICAg=="  # 16 bytes; opaque test bytes

def psql(sql, *, expect_success=True):
    result = subprocess.run(
        ["psql", "-X", "-v", "ON_ERROR_STOP=1", "-At", "-c", sql],
        text=True, capture_output=True, env=os.environ.copy(), check=False,
    )
    if expect_success and result.returncode:
        raise AssertionError(result.stderr + "\\nSQL: " + sql)
    if not expect_success and result.returncode == 0:
        raise AssertionError("Expected SQL failure: " + sql)
    return [line.strip() for line in result.stdout.splitlines() if line.strip()]

def scalar(sql):
    rows = psql(sql)
    assert rows, "expected scalar output"
    return rows[-1]

def admit(*, nonce=NONCE, ciphertext=CIPHERTEXT, provider="test-provider", model="test-model", modality="image"):
    return scalar(
        "select outcome||'|'||coalesce(job_id::text,'')||'|'||"
        "coalesce(hold_id::text,'')||'|'||coalesce(outbox_id::text,'') "
        "from public.admit_generation_with_encrypted_payload("
        f"'{OWNER}','{KEY}','{FINGERPRINT}','{JOB}','{OUTBOX}',"
        "'encrypted-payload-event-0001','payload-quote','tariff-v1',1,"
        f"'{ 'c'*64 }',10,500,'{provider}','{model}','{modality}',1::smallint,"
        f"'{nonce}','{ciphertext}')"
    )

def main():
    assert scalar(
        "select public.apply_customer_wallet_credit_event("
        f"'{OWNER}','encrypted-payload-seed-0001','admin_grant',50,null,null,'test_seed')"
    ) == "applied"

    first = admit()
    parts = first.split("|")
    assert parts[0] == "admitted" and all(parts[1:]), first
    job_id, hold_id, outbox_id = parts[1:]

    stored = scalar(
        "select provider||'|'||model||'|'||modality||'|'||"
        "encode(nonce,'base64')||'|'||encode(ciphertext,'base64') "
        f"from public.generation_job_payloads where job_id='{job_id}'"
    )
    assert stored == f"test-provider|test-model|image|{NONCE}|{CIPHERTEXT}", stored

    replay = admit()
    assert replay == f"duplicate|{job_id}|{hold_id}|{outbox_id}", replay
    assert scalar(
        f"select count(*)::text from public.generation_job_payloads where job_id='{job_id}'"
    ) == "1"

    mismatch = admit(provider="different-provider")
    assert mismatch.startswith("payload_conflict|"), mismatch

    fetched = scalar(
        "select job_id::text||'|'||owner_id::text||'|'||provider||'|'||model||'|'||"
        "modality||'|'||encryption_version::text||'|'||nonce_base64||'|'||ciphertext_base64 "
        f"from public.fetch_generation_job_encrypted_payload('{job_id}')"
    )
    assert fetched == f"{job_id}|{OWNER}|test-provider|test-model|image|1|{NONCE}|{CIPHERTEXT}", fetched

    assert scalar(
        "select has_function_privilege('authenticated',"
        "'public.fetch_generation_job_encrypted_payload(uuid)','EXECUTE')::text"
    ) == "false"
    assert scalar(
        "select has_function_privilege('service_role',"
        "'public.fetch_generation_job_encrypted_payload(uuid)','EXECUTE')::text"
    ) == "true"
    assert scalar(
        "select has_table_privilege('authenticated',"
        "'public.generation_job_payloads','SELECT')::text"
    ) == "false"

    before = scalar(
        "select available_credits::text||'|'||held_credits::text "
        f"from public.customer_wallet_accounts where owner_id='{OWNER}'"
    )
    psql(
        "select * from public.admit_generation_with_encrypted_payload("
        f"'{OWNER}','{'d'*64}','{'e'*64}',"
        "'61000000-0000-4000-8000-000000000002',"
        "'62000000-0000-4000-8000-000000000002','encrypted-invalid-event-0002',"
        "'payload-quote-2','tariff-v1',1,'{'c'*64}',10,500,"
        "'test-provider','test-model','image',1::smallint,'bad-base64!','{CIPHERTEXT}')",
        expect_success=False,
    )
    after = scalar(
        "select available_credits::text||'|'||held_credits::text "
        f"from public.customer_wallet_accounts where owner_id='{OWNER}'"
    )
    assert before == after, (before, after)
    assert scalar(
        "select count(*)::text from public.customer_generation_jobs "
        f"where id='61000000-0000-4000-8000-000000000002'"
    ) == "0"

    print("PASS: encrypted bytes persisted atomically, exact replay, metadata conflict, trusted fetch, service-only access and invalid-payload rollback")

if __name__ == "__main__":
    main()
