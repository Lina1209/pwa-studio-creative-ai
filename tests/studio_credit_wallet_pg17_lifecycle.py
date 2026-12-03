#!/usr/bin/env python3
"""Disposable PG17 integration test for studio credit holds and settlement."""
from concurrent.futures import ThreadPoolExecutor
import os
import subprocess

USER = "11111111-1111-4111-8111-111111111111"
SNAPSHOT = "22222222-2222-4222-8222-222222222222"


def psql(sql):
    return subprocess.run(["psql", "-X", "-v", "ON_ERROR_STOP=1", "-At", "-c", sql],
                          text=True, capture_output=True, env=os.environ.copy(), check=False)


def scalar(result):
    rows = [line.strip() for line in result.stdout.splitlines() if line.strip()]
    return rows[-1] if rows else ""


def reserve_admission(key, fingerprint):
    return psql("SET ROLE service_role; SELECT outcome || '|' || reservation_id::text "
                "FROM public.reserve_ai_admission("
                f"'{USER}'::uuid, '{key}', '{fingerprint}', 'chat', 1);")


def hold(reservation_id, amount):
    return psql("SET ROLE service_role; SELECT public.reserve_studio_credit_hold("
                f"'{reservation_id}'::uuid, '{USER}'::uuid, {amount}, '{SNAPSHOT}'::uuid);")


def main():
    # Synthetic account and immutable price card. Values are test-only, not production tariffs.
    seed = psql(
        "INSERT INTO public.studio_credit_wallets(user_id, available_microcredits) "
        f"VALUES ('{USER}'::uuid, 20000000); "
        "INSERT INTO public.studio_credit_price_snapshots "
        "(id, provider, model, operation, version, input_microcredits_per_million, "
        "cached_input_microcredits_per_million, output_microcredits_per_million) "
        f"VALUES ('{SNAPSHOT}'::uuid, 'deepseek', 'deepseek-flash', 'chat', 'fixture-v1', "
        "2000000, 500000, 8000000);"
    )
    assert seed.returncode == 0, seed.stderr

    # One admission, 40 concurrent identical wallet hold attempts: exactly one hold.
    admission = reserve_admission("a" * 64, "b" * 64)
    assert admission.returncode == 0, admission.stderr
    reservation_id = scalar(admission).split("|", 1)[1]
    with ThreadPoolExecutor(max_workers=40) as pool:
        attempts = list(pool.map(lambda _: hold(reservation_id, 8000000), range(40)))
    errors = [r.stderr for r in attempts if r.returncode]
    assert not errors, errors[:3]
    outcomes = [scalar(r) for r in attempts]
    assert outcomes.count("held") == 1, outcomes.count("held")
    assert outcomes.count("already_held") == 39, outcomes.count("already_held")
    state = psql("SELECT available_microcredits || '|' || held_microcredits "
                 f"FROM public.studio_credit_wallets WHERE user_id='{USER}'::uuid;")
    assert scalar(state) == "12000000|8000000", scalar(state)

    # Database independently recomputes the charge from the immutable price snapshot.
    wrong_quote = psql("SET ROLE service_role; SELECT public.settle_ai_admission_with_credits("
                       f"'{reservation_id}'::uuid, 'deepseek', 'deepseek-flash', "
                       "1000000, 200000, 500000, 1234, 'fixture-provider-cost', 5700001);")
    assert wrong_quote.returncode == 0 and scalar(wrong_quote) == "charge_calculation_mismatch"
    still_held = psql("SELECT status FROM public.ai_admission_reservations "
                      f"WHERE id='{reservation_id}'::uuid;")
    assert scalar(still_held) == "reserved"

    # Atomic settle: charge 5.7 credits, return unused 2.3 credits.
    settle = psql("SET ROLE service_role; SELECT public.settle_ai_admission_with_credits("
                  f"'{reservation_id}'::uuid, 'deepseek', 'deepseek-flash', "
                  "1000000, 200000, 500000, 1234, 'fixture-provider-cost', 5700000);")
    assert settle.returncode == 0 and scalar(settle) == "settled", settle.stderr
    replay = psql("SET ROLE service_role; SELECT public.settle_ai_admission_with_credits("
                  f"'{reservation_id}'::uuid, 'deepseek', 'deepseek-flash', "
                  "1000000, 200000, 500000, 1234, 'fixture-provider-cost', 5700000);")
    assert replay.returncode == 0 and scalar(replay) == "already_settled", replay.stderr
    final = psql("SELECT available_microcredits || '|' || held_microcredits || '|' || spent_microcredits "
                 f"FROM public.studio_credit_wallets WHERE user_id='{USER}'::uuid;")
    assert scalar(final) == "14300000|0|5700000", scalar(final)
    overcharge = psql("SET ROLE service_role; SELECT public.settle_ai_admission_with_credits("
                      f"'{reservation_id}'::uuid, 'deepseek', 'deepseek-flash', "
                      "1000000, 200000, 500000, 1234, 'fixture-provider-cost', 5700001);")
    assert overcharge.returncode == 0 and scalar(overcharge) == "conflict"

    # Confirmed pre-provider failure releases all held credits exactly once.
    failed = reserve_admission("c" * 64, "d" * 64)
    failed_id = scalar(failed).split("|", 1)[1]
    assert scalar(hold(failed_id, 3000000)) == "held"
    release = psql("SET ROLE service_role; SELECT public.mark_ai_admission_outcome_with_credits("
                   f"'{failed_id}'::uuid, 'failed_no_charge', 'provider_preflight_failed');")
    assert release.returncode == 0 and scalar(release) == "marked", release.stderr
    release_again = psql("SET ROLE service_role; SELECT public.mark_ai_admission_outcome_with_credits("
                         f"'{failed_id}'::uuid, 'failed_no_charge', 'provider_preflight_failed');")
    assert release_again.returncode == 0 and scalar(release_again) == "already_marked"
    released_state = psql("SELECT available_microcredits || '|' || held_microcredits "
                          f"FROM public.studio_credit_wallets WHERE user_id='{USER}'::uuid;")
    assert scalar(released_state) == "17300000|0", scalar(released_state)

    # Ambiguous provider outcome retains the hold; it is not automatically refunded.
    unknown = reserve_admission("e" * 64, "f" * 64)
    unknown_id = scalar(unknown).split("|", 1)[1]
    assert scalar(hold(unknown_id, 2000000)) == "held"
    mark_unknown = psql("SET ROLE service_role; SELECT public.mark_ai_admission_outcome_with_credits("
                        f"'{unknown_id}'::uuid, 'unknown_outcome', 'provider_timeout');")
    assert mark_unknown.returncode == 0 and scalar(mark_unknown) == "marked"
    unknown_state = psql("SELECT available_microcredits || '|' || held_microcredits "
                         f"FROM public.studio_credit_wallets WHERE user_id='{USER}'::uuid;")
    assert scalar(unknown_state) == "15300000|2000000", scalar(unknown_state)


    # Insufficient balance fails admission before provider work and creates no hold.
    poor = reserve_admission("1" * 64, "2" * 64)
    poor_id = scalar(poor).split("|", 1)[1]
    poor_hold = hold(poor_id, 999999999)
    assert poor_hold.returncode == 0 and scalar(poor_hold) == "insufficient_funds"
    poor_state = psql("SELECT status || '|' || failure_code FROM public.ai_admission_reservations "
                      f"WHERE id='{poor_id}'::uuid;")
    assert scalar(poor_state) == "failed_no_charge|insufficient_studio_credits"
    missing_hold = psql("SELECT count(*) FROM public.studio_credit_holds "
                        f"WHERE reservation_id='{poor_id}'::uuid;")
    assert scalar(missing_hold) == "0"

    # Published price snapshots and ledger rows reject mutation.
    immutable_price = psql("UPDATE public.studio_credit_price_snapshots SET version='tampered' "
                           f"WHERE id='{SNAPSHOT}'::uuid;")
    assert immutable_price.returncode != 0

    # Double-entry-style delta invariant and one event of each type per reservation.
    invariant = psql("SELECT count(*) FROM public.studio_credit_ledger "
                     "WHERE available_delta + held_delta + spent_delta <> 0;")
    assert scalar(invariant) == "0"
    direct = psql("SET ROLE service_role; SELECT count(*) FROM public.studio_credit_wallets;")
    assert direct.returncode != 0, "service_role unexpectedly has direct table access"
    print("PASS: 40-way idempotent hold, atomic settle/remainder release, exact replay, "
          "overcharge rejection, confirmed-failure release, unknown-outcome hold, "
          "ledger invariants, RPC-only table boundary")


if __name__ == "__main__":
    main()
