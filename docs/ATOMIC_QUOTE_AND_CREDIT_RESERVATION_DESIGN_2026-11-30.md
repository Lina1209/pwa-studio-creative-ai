# Generation quote and credit integration — reconciliation note

Date: 2026-11-30
Status: investigation / integration plan only.

## Important correction

A preliminary schema sketch was created in this branch before the existing finance implementation in PR #2 had been fully inspected. That sketch proposed parallel `generation_quotes`, `credit_wallets` and `credit_ledger` objects. It is now explicitly superseded and its SQL file contains no executable SQL.

**Do not create a second wallet, quote store, hold system or ledger.**

## Existing finance foundation found in PR #2

PR #2 (`integration/clean-review`) already contains a more complete architecture, including:

- server-owned signed pricing quotes, with UUID quote IDs, expiry, price version, request hash and owner binding;
- persistent quote snapshots and owner/idempotency-key uniqueness (`generation_pricing_quotes`);
- atomic generation job + outbox + credit-hold admission (`create_credited_generation_job_with_outbox`);
- append-only `credit_ledger`, `credit_wallets`, `credit_holds`;
- credit release on terminal worker failure and lease expiry;
- generation worker lifecycle and durable outbox;
- provider cost events and budget admission;
- lot-aware credit lifecycle and plan quota reservations;
- payment-order, provider-event and fulfillment idempotency foundations.

This is the preferred candidate source of truth, subject to full review and production schema reconciliation. It is not proof that any of those migrations or endpoints are live in the user's production Supabase project.

## Generator-specific gaps still to reconcile

The generator candidate branch (`feature/studio-generators-foundation` plus PR #54) still uses a different, simpler `generation_jobs` model and deterministic SHA-256 quote IDs. Its image/video/music/speech endpoints call providers directly in request handlers and perform a read-before-write check for quote reuse. These flows are not yet wired to the canonical PR #2 pricing and atomic job/hold/outbox RPCs.

PR #29 already contains a narrower image-only improvement: per-quote nonce and atomic rolling image-attempt quota reservation. It does not solve the full multi-studio pricing/credit lifecycle, and its migration must be reconciled with the migration history before use.

## Required next integration sequence

1. Treat PR #2 as the canonical finance/generation lifecycle candidate; inspect its SQL functions, constraints, grants, worker states, recovery and payment flows end-to-end.
2. Compare every object and migration in PR #2 against the live Supabase schema, migration history, RLS, grants and Storage. Production is the source of truth; do not replay or infer migrations.
3. Compare the current generator endpoints against the canonical signed quote contract and the atomic `create_credited_generation_job_with_outbox` / plan-aware admission RPCs.
4. Replace deterministic client quote IDs with server-issued signed, expiring quote snapshots persisted by the canonical quote store.
5. Bind one client idempotency key to one immutable request + quote. A retry with the same key returns the same job; a changed request/quote is rejected.
6. Make job creation, outbox event, credit hold and applicable plan quota reservations one database transaction before any provider call.
7. Move provider submission to the durable worker. The browser request must not hold the provider operation open.
8. Settle or release credit holds only through the canonical terminal lifecycle. Ambiguous provider outcomes must enter reconciliation, not automatic refund or duplicate submit.
9. Record provider actual cost separately from the user's approved credit debit; enforce the approved maximum and request fresh consent for any additional customer charge.
10. Add disposable-database concurrency, retry, failure, cancellation, provider-timeout and worker-recovery tests.
11. Keep public publishing and downloads private/disabled until separate creator permission gates pass.

## Safety boundary

No production Supabase table, function, wallet, payment, Storage object, Render secret, deployment or paid provider was touched. No live schema change or generation request was performed. The preliminary SQL sketch is non-executable and superseded. PR #2, PR #29, PR #54 and this branch remain separate review candidates; none is merged by this work.
