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

    # Multi-dimensional admission is all-or-nothing: once the token policy
    # is exhausted, the request counter must not be incremented again.
    policies = """'[{"policy_key":"chat.request.multi","max_units":5},{"policy_key":"chat.tokens.multi","max_units":2}]'::jsonb"""
    multi_subject = "synthetic-multi-subject-0003"

    def multi_admit():
        return psql(
            "SET ROLE quota_test_service; SELECT public.quota_test_try_consume_many("
            f"'{multi_subject}', '{WINDOW}'::timestamptz, {policies});"
        )

    multi_results = [multi_admit() for _ in range(3)]
    if any(r.returncode != 0 for r in multi_results):
        raise AssertionError(f"multi-policy admission SQL failed: {[r.stderr for r in multi_results]}")
    multi_values = [last_output(r) for r in multi_results]
    if multi_values != ["t", "t", "f"]:
        raise AssertionError(f"expected multi-policy results ['t','t','f']; got {multi_values}")

    multi_state = psql(
        "SELECT policy_key || '=' || used_units FROM public.quota_rate_counters "
        f"WHERE subject_key='{multi_subject}' ORDER BY policy_key;"
    )
    expected_state = "chat.request.multi=2\nchat.tokens.multi=2"
    if multi_state.returncode != 0 or multi_state.stdout.strip() != expected_state:
        raise AssertionError(
            f"multi-policy rejection must leave both counters at 2; "
            f"got {multi_state.stdout!r} {multi_state.stderr!r}"
        )

    # Concurrent multi-dimensional admission must honor the tightest policy
    # and never partially increment the other dimension.
    race_subject = "synthetic-multi-race-0004"
    race_policies = """'[{"policy_key":"race.requests","max_units":7},{"policy_key":"race.tokens","max_units":11}]'::jsonb"""

    def multi_race_attempt(_index: int):
        return psql(
            "SET ROLE quota_test_service; SELECT public.quota_test_try_consume_many("
            f"'{race_subject}', '{WINDOW}'::timestamptz, {race_policies});"
        )

    with ThreadPoolExecutor(max_workers=40) as pool:
        race_results = list(pool.map(multi_race_attempt, range(40)))
    race_errors = [r.stderr for r in race_results if r.returncode != 0]
    if race_errors:
        raise AssertionError(f"concurrent multi-policy SQL failed: {race_errors[:5]}")
    race_admitted = sum(last_output(r) == "t" for r in race_results)
    race_denied = sum(last_output(r) == "f" for r in race_results)
    if race_admitted != 7 or race_denied != 33:
        raise AssertionError(
            f"multi-policy race expected 7 admitted / 33 denied; got {race_admitted}/{race_denied}"
        )
    race_state = psql(
        "SELECT policy_key || '=' || used_units FROM public.quota_rate_counters "
        f"WHERE subject_key='{race_subject}' ORDER BY policy_key;"
    )
    expected_race_state = "race.requests=7\\nrace.tokens=7"
    if race_state.returncode != 0 or race_state.stdout.strip() != expected_race_state:
        raise AssertionError(
            f"multi-policy race must keep both counters at 7; got {race_state.stdout!r}"
        )

    duplicate = psql(
        "SET ROLE quota_test_service; SELECT public.quota_test_try_consume_many("
        f"'{multi_subject}', '{WINDOW}'::timestamptz, "
        """'[{"policy_key":"chat.request.multi","max_units":5},{"policy_key":"chat.request.multi","max_units":5}]'::jsonb);"""
    )
    if duplicate.returncode == 0:
        raise AssertionError("duplicate policy keys were accepted")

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
