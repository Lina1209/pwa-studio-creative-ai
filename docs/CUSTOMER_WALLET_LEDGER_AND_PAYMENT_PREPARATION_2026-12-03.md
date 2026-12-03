# Customer wallet ledger and purchase/refund preparation — 2026-12-03

## Proposed data model

The SQL proposal is under `supabase/proposed/`, not `supabase/migrations/`.

- `customer_wallet_accounts`: available, held, and spent credit counters per owner.
- `customer_wallet_holds`: idempotent generation hold bound to request fingerprint and immutable tariff snapshot ID/version.
- `customer_wallet_ledger`: append-only signed deltas, with owner/event uniqueness and payment-provider event deduplication.

All tables enable RLS and revoke direct grants, including service_role. Backend access is through narrowly scoped SECURITY DEFINER RPCs granted to service_role only. Account locks precede hold locks to maintain consistent lock ordering.

## Proposed lifecycle

1. A trusted server-verified payment event or approved owner/admin grant adds credits once.
2. Generation admission moves available credits to held and records the quote and tariff snapshot.
3. Success captures measured customer credits up to the hold and returns the unused amount.
4. Proven preflight/provider failure releases the hold.
5. Ambiguous provider outcomes remain held; capture/release is blocked until reconciliation.
6. An approved wallet credit refund is a separate positive ledger event. It is not an automatic reversal of a card/bank payment.

## Payment security boundary

The SQL RPC does not verify payment signatures. A future webhook adapter must verify the signature over the raw body, validate merchant/account/currency/amount/order state, deduplicate provider event IDs, and only then invoke the credit RPC. The client must never choose the number of credits. Credit conversion must come from a published, versioned tariff snapshot.

Actual payment refunds must be initiated and confirmed by the payment provider and recorded separately. Chargebacks/disputes need a separately approved policy; this proposal does not silently claw back credits or permit negative balances.

## Not implemented

No payment provider, checkout, cards/Google Pay, webhook signature verification, tax/currency conversion, live grants, wallet routes, generation-route wiring, or tariff prices. No SQL applied to Supabase; no migration added while the live migration baseline remains unresolved. No Render settings, secrets, provider credits, or live accounts touched.

## Test boundary

`customer-wallet-pg17.yml` applies the proposal only to ephemeral PostgreSQL 17 CI with synthetic auth users and roles. A passing test is not proof of Supabase production compatibility, payment compliance, or launch readiness.
