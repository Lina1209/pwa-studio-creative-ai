# Atomic quote and credit reservation — design review

Date: 2026-11-30
Branch: `design/atomic-generation-credit-reserve-2026-11-30`
Base: `fix/generator-media-legacy-compat-2026-11-30`

## Current generator quote flaw

The image, video, music and speech quote functions currently derive `quote_id` as a SHA-256 hash of prompt/settings. Generation services then perform a read-before-create query against `generation_jobs` to see whether that deterministic hash was used.

This has three problems:
- identical prompts/settings always produce the same quote identifier;
- a read-before-write check is race-prone under concurrent requests;
- quote identity is not independently expiring or revocable.

A database uniqueness constraint can stop duplicate writes, but cannot by itself create a safe wallet reservation flow.

## Draft added

`supabase/drafts/20261130_atomic_generation_credit_reservation.sql` proposes:
- random UUID quote records with immutable quote snapshot, expiry, provider estimate, pricing version and credit reserve amount;
- wallet balances split into available and reserved credits;
- append-only credit ledger events;
- a service-role-only `reserve_generation_quote` RPC;
- row locks on quote and wallet rows;
- single-use quote consumption and an idempotency key;
- retry replay only when the same operation ID is bound to the same quote;
- rejection of expired, consumed, insufficient-balance or mismatched requests.

The SQL is intentionally under `supabase/drafts/`, not `supabase/migrations/`. It is not approved or safe to apply to production yet.

## Not implemented by this draft

This is a design foundation, not a complete payment or billing system. Before any paid generation:
1. Quote estimate endpoints must create and persist random quote rows, and return the UUID instead of a deterministic hash.
2. Each generation service must call the reservation RPC before any provider request.
3. Job creation and credit reservation should be one atomic transaction/RPC; the current draft reserves first and does not yet create the job in that same transaction.
4. Provider success must settle reserved credits exactly once; provider failure/cancellation must release or refund them exactly once.
5. Provider actual cost in USD must be stored separately from estimate and customer credit debit.
6. Payment top-ups, webhook idempotency, chargebacks, refunds, exchange-rate snapshots and user-visible ledger reads remain to be designed.
7. Add concurrency/integration tests on a disposable database, including duplicate operation IDs, two concurrent reservations, expired quotes, insufficient funds, retry after timeout, and mismatched quote IDs.
8. Review security-definer ownership, grants, service-role execution and all balance invariants.

## Product accounting model

- USD is the internal reference for provider cost and platform accounting.
- User credits are a separate unit with an explicit conversion/pricing policy.
- KZT, RUB, EUR and other currencies are presentation/payment currencies, stored with a dated exchange-rate snapshot.
- Estimate, provider actual cost, user credit reservation, final user debit, refund, payment top-up and creator payout are separate ledger facts.
- Never overwrite ledger history; corrections are compensating events.

## Safety boundary

No production Supabase table, function, wallet, payment method, Storage object, Render secret, deployment or paid provider was touched. No provider generation was called. The draft has not been executed against even a disposable database, and no successful database test is claimed.
