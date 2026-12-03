#!/usr/bin/env python3
"""Concurrent reservation and settlement tests against disposable PostgreSQL 17."""
from concurrent.futures import ThreadPoolExecutor
import os
import subprocess
import uuid

SUBJECT = "synthetic-ai-" + str(uuid.uuid4())
LIMIT = 17
ATTEMPTS = 40

def psql(sql):
    return subprocess.run(
        ["psql", "-X", "-v", "ON_ERROR_STOP=1", "-At", "-c", sql],
        text=True, capture_output=True, env=os.environ.copy(), check=False,
    )

def scalar(result):
    lines = [line.strip() for line in result.stdout.splitlines() if line.strip()]
    return lines[-1] if lines else ""

def reserve(index):
    key = f"request-{index:04d}"
    return psql(
        "SELECT admitted::text || '|' || coalesce(reservation_id::text,'') "
        "FROM public.test_reserve_ai_quota("
        f"'{SUBJECT}','{key}',3,{LIMIT});"
    )

def main():
    with ThreadPoolExecutor(max_workers=ATTEMPTS) as pool:
        results = list(pool.map(reserve, range(ATTEMPTS)))
    errors = [r.stderr for r in results if r.returncode]
    assert not errors, errors[:3]
    rows = [scalar(r).split("|", 1) for r in results]
    admitted = [(index, row[1]) for index, row in enumerate(rows) if row[0] == "true"]
    denied = sum(row[0] == "false" for row in rows)
    assert len(admitted) == LIMIT // 3, (len(admitted), denied)
    assert denied == ATTEMPTS - len(admitted), denied
    assert len({reservation for _, reservation in admitted}) == len(admitted)

    # Replay an actually admitted request; it must return the same reservation.
    replay_index, reservation = admitted[0]
    replay = psql(
        "SELECT admitted::text || '|' || reservation_id::text "
        "FROM public.test_reserve_ai_quota("
        f"'{SUBJECT}','request-{replay_index:04d}',3,{LIMIT});"
    )
    assert replay.returncode == 0
    assert scalar(replay).split("|")[1] == reservation

    # Settle below the reserved estimate; only actual usage remains consumed.
    settled = psql(f"SELECT public.test_settle_ai_quota('{reservation}'::uuid,2);")
    assert settled.returncode == 0 and scalar(settled) == "t"
    settled_again = psql(f"SELECT public.test_settle_ai_quota('{reservation}'::uuid,2);")
    assert settled_again.returncode == 0 and scalar(settled_again) == "t"
    account = psql(
        "SELECT reserved_units::text || '|' || consumed_units::text "
        f"FROM public.ai_quota_accounts WHERE subject_key='{SUBJECT}';"
    )
    assert scalar(account) == f"{(len(admitted)-1)*3}|2", scalar(account)

    mismatch = psql(f"SELECT public.test_settle_ai_quota('{reservation}'::uuid,1);")
    assert mismatch.returncode != 0, "conflicting settlement replay must fail"
    print(f"PASS: {len(admitted)} admitted, {denied} denied; idempotent replay; settlement and release verified")

if __name__ == "__main__":
    main()
