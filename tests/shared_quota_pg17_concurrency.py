#!/usr/bin/env python3
"""Concurrent fixed-window admission race test for the disposable PG17 fixture."""
from concurrent.futures import ThreadPoolExecutor
import os
import subprocess
import sys
import uuid

ATTEMPTS = 50
LIMIT = 10
SUBJECT = "synthetic-subject-" + str(uuid.uuid4())
WINDOW = "2026-12-03T13:00:00Z"


def psql(sql: str):
    env = os.environ.copy()
    env["PGAPPNAME"] = "shared-quota-pg17-test"
    return subprocess.run(
        ["psql", "-X", "-v", "ON_ERROR_STOP=1", "-At", "-c", sql],
        text=True, capture_output=True, env=env, check=False,
    )


def last_output(result):
    lines = [line.strip() for line in result.stdout.splitlines() if line.strip()]
    return lines[-1].lower() if lines else ""


def attempt(index: int):
    # Each subprocess owns a separate PostgreSQL connection; independent
    # pools are simulated by separate client processes.
    sql = (
        "SET ROLE quota_test_service; SELECT public.quota_test_try_consume("
        "'chat.request', "
        f"'{SUBJECT}', "
        f"'{WINDOW}'::timestamptz, "
        f"{LIMIT});"
    )
    return index, psql(sql)


def main():
    with ThreadPoolExecutor(max_workers=ATTEMPTS) as pool:
        results = list(pool.map(attempt, range(ATTEMPTS)))

    errors = [(i, r.stderr) for i, r in results if r.returncode != 0]
    if errors:
        raise AssertionError(f"PostgreSQL admission calls failed: {errors[:5]}")

    admitted = sum(last_output(r) == "t" for _, r in results)
    denied = sum(last_output(r) == "f" for _, r in results)
    if admitted != LIMIT or denied != ATTEMPTS - LIMIT:
        raise AssertionError(
            f"expected {LIMIT} admitted and {ATTEMPTS-LIMIT} denied; "
            f"got {admitted} admitted and {denied} denied"
        )

    counter = psql(
        "SELECT used_units FROM public.quota_rate_counters "
        "WHERE policy_key='chat.request' "
        f"AND subject_key='{SUBJECT}' "
        f"AND window_start='{WINDOW}'::timestamptz;"
    )
    if counter.returncode != 0 or counter.stdout.strip() != str(LIMIT):
        raise AssertionError(
            f"counter must equal {LIMIT}; got {counter.stdout!r}; {counter.stderr!r}"
        )

    # Exercise independent subjects: one exhausted subject must not block another.
    independent = psql(
        "SET ROLE quota_test_service; SELECT public.quota_test_try_consume("
        "'chat.request', 'synthetic-independent-user-0002', "
        f"'{WINDOW}'::timestamptz, {LIMIT});"
    )
    if independent.returncode != 0 or last_output(independent) != "t":
        raise AssertionError("independent subject was incorrectly throttled")

    # Invalid policy/limit arguments must be rejected, not treated as admission.
    invalid = psql(
        "SET ROLE quota_test_service; SELECT public.quota_test_try_consume("
        "'bad policy', 'synthetic-subject-invalid', "
        f"'{WINDOW}'::timestamptz, 10);"
    )
    if invalid.returncode == 0:
        raise AssertionError("invalid policy key was accepted")

    print(
        f"PASS: {ATTEMPTS} concurrent independent connections; "
        f"{admitted} admitted, {denied} denied, counter={LIMIT}; "
        "independent subject and invalid-input checks passed."
    )


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"FAIL: {exc}", file=sys.stderr)
        raise
