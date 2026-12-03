#!/usr/bin/env python3
"""Race test for Pixel Work admission; uses only the disposable PG17 fixture."""
from concurrent.futures import ThreadPoolExecutor
import os
import subprocess
import sys

OWNER = "00000000-0000-4000-8000-000000000001"
ATTEMPTS = 8
EXPECTED_SUCCESSES = 4


def psql(sql: str):
    return subprocess.run(
        ["psql", "-X", "-v", "ON_ERROR_STOP=1", "-At", "-c", sql],
        text=True,
        capture_output=True,
        env=os.environ.copy(),
        check=False,
    )


def admit(index: int):
    key = f"concurrent-a-{index}"
    sql = f"""
      BEGIN;
      SET ROLE service_role;
      SELECT set_config('request.jwt.claim.sub', '{OWNER}', true);
      SELECT public.pixel_work_admit_task(
        'research',
        '{key}',
        'fingerprint-{key}',
        '{{"summary":"parallel synthetic race test"}}'::jsonb
      );
      COMMIT;
    """
    return key, psql(sql)


def main():
    with ThreadPoolExecutor(max_workers=ATTEMPTS) as pool:
        results = list(pool.map(admit, range(ATTEMPTS)))

    successes = [(key, result) for key, result in results if result.returncode == 0]
    failures = [(key, result) for key, result in results if result.returncode != 0]

    if len(successes) != EXPECTED_SUCCESSES or len(failures) != ATTEMPTS - EXPECTED_SUCCESSES:
        details = "\n".join(
            f"{key}: rc={result.returncode} stdout={result.stdout!r} stderr={result.stderr!r}"
            for key, result in results
        )
        raise AssertionError(
            f"expected {EXPECTED_SUCCESSES} admissions and {ATTEMPTS - EXPECTED_SUCCESSES} "
            f"budget rejections; got {len(successes)} and {len(failures)}\n{details}"
        )

    state = psql(f"""
      SELECT
        available_micros || ',' || reserved_micros || ',' ||
        (SELECT count(*) FROM public.pixel_work_tasks WHERE idempotency_key LIKE 'concurrent-a-%') || ',' ||
        (SELECT count(*) FROM public.pixel_work_budget_ledger WHERE idempotency_key LIKE 'reserve:concurrent-a-%') || ',' ||
        (SELECT count(*) FROM public.pixel_work_outbox o
          JOIN public.pixel_work_tasks t USING (task_id)
          WHERE t.idempotency_key LIKE 'concurrent-a-%')
      FROM public.pixel_work_budget_accounts
      WHERE owner_id = '{OWNER}' AND agent_key = 'pixel_work';
    """)
    if state.returncode != 0:
        raise AssertionError(state.stderr)
    actual = state.stdout.strip()
    expected = "0,500,4,4,4"
    if actual != expected:
        raise AssertionError(f"concurrent accounting mismatch: expected {expected}, got {actual!r}")

    print(
        f"Pixel Work concurrency test passed: {len(successes)} admitted, "
        f"{len(failures)} safely rejected; balance/reservations/ledger/outbox consistent."
    )


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"Pixel Work concurrency test FAILED: {exc}", file=sys.stderr)
        raise
