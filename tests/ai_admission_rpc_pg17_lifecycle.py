#!/usr/bin/env python3
"""Exercise the proposed Supabase RPC contract against disposable PostgreSQL 17."""
from concurrent.futures import ThreadPoolExecutor
import os
import subprocess
import uuid

USER = "11111111-1111-4111-8111-111111111111"
KEY = "a" * 64
FINGERPRINT = "b" * 64
OTHER_FINGERPRINT = "c" * 64


def psql(sql: str):
    return subprocess.run(
        ["psql", "-X", "-v", "ON_ERROR_STOP=1", "-At", "-c", sql],
        text=True, capture_output=True, env=os.environ.copy(), check=False,
    )


def scalar(result):
    lines = [line.strip() for line in result.stdout.splitlines() if line.strip()]
    return lines[-1] if lines else ""


def reserve(key: str, fingerprint: str):
    sql = (
        "SET ROLE service_role; SELECT outcome || '|' || reservation_id::text "
        "FROM public.reserve_ai_admission("
        f"'{USER}'::uuid, '{key}', '{fingerprint}', 'chat', 1);"
    )
    return psql(sql)


def main():
    # Forty concurrent independent connections: exactly one insert, all other
    # identical requests resolve to the same reservation identity.
    with ThreadPoolExecutor(max_workers=40) as pool:
        attempts = list(pool.map(lambda _: reserve(KEY, FINGERPRINT), range(40)))
    errors = [item.stderr for item in attempts if item.returncode]
    assert not errors, errors[:3]
    values = [scalar(item).split("|", 1) for item in attempts]
    created = [row for row in values if row[0] == "created"]
    duplicates = [row for row in values if row[0] == "duplicate"]
    assert len(created) == 1, (len(created), len(duplicates))
    assert len(duplicates) == 39, len(duplicates)
    reservation_id = created[0][1]
    assert {row[1] for row in values} == {reservation_id}

    # A changed payload under the same idempotency key is a conflict.
    changed = reserve(KEY, OTHER_FINGERPRINT)
    assert changed.returncode == 0 and scalar(changed).split("|")[0] == "conflict"

    # Exact settlement replay succeeds; changed measured usage/cost conflicts.
    settle_sql = (
        "SET ROLE service_role; SELECT public.settle_ai_admission("
        f"'{reservation_id}'::uuid, 'deepseek', 'deepseek-chat', "
        "120, 40, 35, 1234, 'litellm_response_cost');"
    )
    settled = psql(settle_sql)
    assert settled.returncode == 0 and scalar(settled) == "settled", settled.stderr
    replay = psql(settle_sql)
    assert replay.returncode == 0 and scalar(replay) == "already_settled", replay.stderr
    mismatch = psql(settle_sql.replace("1234,", "1235,"))
    assert mismatch.returncode == 0 and scalar(mismatch) == "conflict"

    # Ambiguous provider outcomes are held, never automatically refunded.
    unknown_key = "d" * 64
    unknown_fp = "e" * 64
    unknown = reserve(unknown_key, unknown_fp)
    assert unknown.returncode == 0
    unknown_id = scalar(unknown).split("|", 1)[1]
    mark = psql(
        "SET ROLE service_role; SELECT public.mark_ai_admission_outcome("
        f"'{unknown_id}'::uuid, 'unknown_outcome', 'provider_or_response_error');"
    )
    assert mark.returncode == 0 and scalar(mark) == "marked"
    mark_again = psql(
        "SET ROLE service_role; SELECT public.mark_ai_admission_outcome("
        f"'{unknown_id}'::uuid, 'unknown_outcome', 'provider_or_response_error');"
    )
    assert mark_again.returncode == 0 and scalar(mark_again) == "already_marked"
    blocked_settle = psql(
        "SET ROLE service_role; SELECT public.settle_ai_admission("
        f"'{unknown_id}'::uuid, 'deepseek', 'deepseek-chat', 1, 0, 1, 10, 'test');"
    )
    assert blocked_settle.returncode == 0 and scalar(blocked_settle) == "conflict"

    # Failed preflight is a distinct no-charge terminal outcome.
    failed = reserve("f" * 64, "9" * 64)
    failed_id = scalar(failed).split("|", 1)[1]
    failed_mark = psql(
        "SET ROLE service_role; SELECT public.mark_ai_admission_outcome("
        f"'{failed_id}'::uuid, 'failed_no_charge', 'provider_preflight_failed');"
    )
    assert failed_mark.returncode == 0 and scalar(failed_mark) == "marked"

    # service_role has RPC access but no direct table access.
    direct = psql("SET ROLE service_role; SELECT count(*) FROM public.ai_admission_reservations;")
    assert direct.returncode != 0, "service_role unexpectedly has direct table access"
    print("PASS: concurrent idempotency, payload conflict, exact settlement replay, "
          "unknown-outcome hold, no-charge terminal state, and RPC-only table boundary")


if __name__ == "__main__":
    main()
