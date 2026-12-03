#!/usr/bin/env python3
"""Exercise proposed wallet RPCs on a disposable PostgreSQL 17 instance only."""
import os
import subprocess

OWNER = "00000000-0000-4000-8000-000000000001"

def psql(sql):
    result = subprocess.run(
        ["psql", "-X", "-v", "ON_ERROR_STOP=1", "-At", "-c", sql],
        text=True, capture_output=True, env=os.environ.copy(), check=False,
    )
    if result.returncode:
        raise AssertionError(result.stderr + "\nSQL: " + sql)
    return [line.strip() for line in result.stdout.splitlines() if line.strip()]

def scalar(sql):
    rows = psql(sql)
    assert rows, "expected scalar output"
    return rows[-1]

def main():
    # Grant test credits, then replay the same event and reject a reused event key.
    assert scalar(
        "select public.apply_customer_wallet_credit_event("
        f"'{OWNER}','grant-event-00000001','admin_grant',100,null,null,'test_seed')"
    ) == "applied"
    assert scalar(
        "select public.apply_customer_wallet_credit_event("
        f"'{OWNER}','grant-event-00000001','admin_grant',100,null,null,'test_seed')"
    ) == "already_applied"
    assert scalar(
        "select available_credits::text||'|'||held_credits::text||'|'||spent_credits::text "
        f"from public.customer_wallet_accounts where owner_id='{OWNER}'"
    ) == "100|0|0"

    # Same payment event cannot be credited twice, even under a different event key.
    assert scalar(
        "select public.apply_customer_wallet_credit_event("
        f"'{OWNER}','purchase-event-0000001','purchase_credit',25,"
        "'provider-event-1','test-provider','verified_payment')"
    ) == "applied"
    assert scalar(
        "select public.apply_customer_wallet_credit_event("
        f"'{OWNER}','purchase-event-0000002','purchase_credit',25,"
        "'provider-event-1','test-provider','verified_payment')"
    ) == "external_event_conflict"

    # Reserve 30, mark unknown, and prove neither capture nor release can settle it.
    unknown = scalar(
        "select outcome||'|'||hold_id::text from public.reserve_customer_wallet_credits("
        f"'{OWNER}','{'a'*64}','{'b'*64}','quote-unknown','tariff-v1',1,30)"
    ).split("|")[1]
    assert scalar(f"select public.mark_customer_wallet_hold_unknown('{unknown}'::uuid)") == "marked_unknown"
    assert scalar(f"select public.capture_customer_wallet_hold('{unknown}'::uuid,20)") == "conflict"
    assert scalar(f"select public.release_customer_wallet_hold('{unknown}'::uuid,'preflight_failed')") == "conflict"

    # Exact reservation replay returns the same hold; changed quote conflicts.
    replay = scalar(
        "select outcome||'|'||hold_id::text from public.reserve_customer_wallet_credits("
        f"'{OWNER}','{'a'*64}','{'b'*64}','quote-unknown','tariff-v1',1,30)"
    )
    assert replay == "duplicate|" + unknown
    changed = scalar(
        "select outcome from public.reserve_customer_wallet_credits("
        f"'{OWNER}','{'a'*64}','{'b'*64}','changed-quote','tariff-v1',1,30)"
    )
    assert changed == "conflict"

    # A different account cannot reserve more credits than it owns.
    other = "00000000-0000-4000-8000-000000000002"
    assert scalar(
        "select public.apply_customer_wallet_credit_event("
        f"'{other}','small-grant-event-01','admin_grant',2,null,null,'test_seed')"
    ) == "applied"
    insufficient = scalar(
        "select outcome from public.reserve_customer_wallet_credits("
        f"'{other}','{'1'*64}','{'2'*64}','quote-too-large','tariff-v1',1,3)"
    )
    assert insufficient == "insufficient_balance"

    # Preflight failure returns all held credits.
    released = scalar(
        "select outcome||'|'||hold_id::text from public.reserve_customer_wallet_credits("
        f"'{OWNER}','{'c'*64}','{'d'*64}','quote-release','tariff-v1',1,10)"
    ).split("|")[1]
    assert scalar(f"select public.release_customer_wallet_hold('{released}'::uuid,'preflight_failed')") == "released"
    assert scalar(f"select public.release_customer_wallet_hold('{released}'::uuid,'preflight_failed')") == "already_released"

    # Successful generation captures measured credits and releases the unused portion.
    captured = scalar(
        "select outcome||'|'||hold_id::text from public.reserve_customer_wallet_credits("
        f"'{OWNER}','{'e'*64}','{'f'*64}','quote-capture','tariff-v1',1,12)"
    ).split("|")[1]
    assert scalar(f"select public.capture_customer_wallet_hold('{captured}'::uuid,8)") == "captured"
    assert scalar(f"select public.capture_customer_wallet_hold('{captured}'::uuid,8)") == "already_captured"
    assert scalar(f"select public.capture_customer_wallet_hold('{captured}'::uuid,7)") == "conflict"

    # Refund is a distinct positive credit event, idempotent by event identity.
    assert scalar(
        "select public.apply_customer_wallet_credit_event("
        f"'{OWNER}','refund-event-0000001','refund_credit',3,null,null,'approved_refund')"
    ) == "applied"

    # Account arithmetic: 125 initial; unknown hold -30; release hold -10/+10; capture hold -12/+4 unused; refund +3.
    assert scalar(
        "select available_credits::text||'|'||held_credits::text||'|'||spent_credits::text "
        f"from public.customer_wallet_accounts where owner_id='{OWNER}'"
    ) == "100|30|8"
    assert scalar(
        "select count(*)::text from public.customer_wallet_ledger where owner_id="
        f"'{OWNER}'"
    ) == "6"
    print("PASS: grant/purchase idempotency, payment event dedupe, hold, unknown hold protection, release, capture, refund and ledger totals")

if __name__ == "__main__":
    main()
