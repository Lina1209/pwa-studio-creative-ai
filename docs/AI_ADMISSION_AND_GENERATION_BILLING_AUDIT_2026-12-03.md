# AI admission and generation billing audit — 2026-12-03

**Scope:** source-level review of the canonical integration branch after PRs #101 and #102. Read-only review plus this documentation record. No production database, payment, provider, Render setting, secret, balance, or deployment was changed.

## Executive result

The safety foundation is materially better, but there is **no production-ready billing/reservation path yet**.

- PR #101 adds a provider-independent admission contract and gates `/api/chat` and `/api/prompts`.
- The default adapter is `DisabledAdmissionAdapter`, which always returns `unavailable`.
- `AI_ADMISSION_ENFORCEMENT_ENABLED` defaults to `false`. If enabled without a real adapter, routes fail closed with HTTP 503 before calling the provider.
- PR #102 proves a synthetic PostgreSQL 17 reserve/replay/settle lifecycle under concurrency. Its SQL exists only in disposable test fixtures; it is not a Supabase migration or production adapter.
- The separate generation admission contract is pure validation logic. It does not persist a job, reserve a wallet, or invoke a worker.
- The customer credit wallet/ledger and payment/refund implementation remain candidate architecture, not a verified live application feature.

## Verified gaps and risks

### A. Admission is not yet wired to persistence

In `backend/app/main.py`, `ai_admission_adapter` is instantiated as `DisabledAdmissionAdapter()`. No production adapter, Supabase RPC, transaction, or durable reservation repository is present in the reviewed route path.

The returned admission decision is currently used only as a gate; no reservation ID is carried into provider usage settlement. This is safe while the adapter is disabled, but it is not a complete reserve → provider → settle lifecycle.

### B. Frontend does not yet send idempotency headers

The backend requires `Idempotency-Key` when admission enforcement is enabled. The shared frontend `apiRequest` helper supports custom headers, but the inspected `/api/chat` and `/api/prompts` call sites do not send an `Idempotency-Key`.

Therefore enabling the flag now would cause existing browser flows to receive HTTP 400. Do not enable it until client request IDs are generated once per user action, retained across transport retries, and replaced for a genuinely new action.

### C. AI idempotency contract does not bind key to payload

`AdmissionRequest.idempotency_key` hashes user ID, operation and caller request ID. It does not include a request fingerprint. The separate generation contract has a payload fingerprint, but it is not a persistent adapter and is not wired into these routes.

The provider-independent contract now exposes `fingerprint_payload()` (stable JSON key ordering, compact UTF-8 encoding and NFC Unicode normalization) and `AdmissionRequest.reservation_fingerprint`, which binds the idempotency identity to both the payload digest and requested units. The `/api/chat` and `/api/prompts` gates compute the digest from the complete validated request model; raw prompt/history text is not stored in the fingerprint. A future persistence adapter must persist and compare this reservation fingerprint atomically: same key + same payload/units must replay the same reservation, while same key + changed payload or units must reject. This remains a contract only; no durable adapter or reservation storage has been added.

### D. Generation admission is a domain contract, not a transactional implementation

`generation_admission_contract.py` correctly models quote ownership/expiry, request fingerprints, replay semantics and hold states. Its module documentation explicitly requires the caller to run checks inside an atomic database transaction protected by unique constraints and row locks. No such production repository was found in the canonical route implementation.

### E. Recovery and ambiguous provider outcomes remain unimplemented

The design document correctly requires `unknown_outcome` rather than automatic refund after timeout, plus provider reconciliation, lease/heartbeat, fencing generation, bounded retry and operator review. There is no scheduler/recovery worker or provider-specific reconciliation adapter in the reviewed integration implementation.

### F. Provider usage and user credits are separate accounting dimensions

Keep provider/model/modality usage and provider USD cost separate from user-facing studio credits and studio-wide provider exposure reservations. Text tokens must not be used as a proxy for image/audio/video units. Pricing snapshots must be immutable per accepted job.

## What passed and what it proves

- CI for integration head `09e6218241689536f612436493cbb8575a49c3e7`: 10 workflow runs completed successfully, including AI admission PG17 lifecycle, AI pricing, backend tests, Supabase access baseline and Kati checks.
- The PG17 lifecycle test exercises 40 concurrent independent reservation calls against a synthetic quota, idempotent replay, settlement replay and conflicting-settlement rejection.
- These are valuable contract and fixture results. They do **not** prove the live Supabase schema, production grants/RLS, real provider billing, durable queue recovery or customer wallet behavior.

## Required next implementation sequence

1. Keep admission enforcement off. Do not enable it in Render.
2. Agree one canonical billing authority for text AI and one for multimodal generation; eliminate overlapping provider-budget reservations.
3. Reconcile migration provenance before creating any production migration. Do not replay candidate finance migrations.
4. Implement a production persistence adapter with a single transaction for request identity, job, customer-credit hold (when applicable), provider-budget reservation and outbox.
5. Add a unique constraint on owner + idempotency key and store a request fingerprint; same-key/different-payload must fail.
6. Add frontend idempotency keys, preserving the same key across retries and creating a new key for a new user action.
7. Carry reservation IDs through provider submission and settlement; record immutable provider usage/cost evidence.
8. Implement recovery worker with leases, heartbeats, fencing, provider status reconciliation, bounded retries and an operator queue for unresolved outcomes.
9. Add real isolated-staging tests with two users, including provider failure, timeout after submit, process restart, duplicate submit, storage failure and actual usage reconciliation.
10. Enable one low-risk route gradually only after explicit approval and with a kill switch.

## Release decision

**NO-GO for real customer credit charging, payment checkout, or paid multimodal generation.** Keep existing provider usage telemetry separate from the not-yet-deployed customer wallet. No claim of fixed token-cost reduction or fixed subscription-to-generation equivalence is supported without workload benchmarks and verified provider pricing.


## Browser idempotency header checkpoint

The browser now creates one cryptographically random `Idempotency-Key` per explicit AI action for every `/api/chat` and `/api/prompts` call site. On a fetch-level network `TypeError`, it retries once after a short delay with the exact same serialized body and the same key. It does not retry HTTP responses, aborts, or provider errors, because those outcomes may be ambiguous. A later user-initiated action receives a new key. This provides transport-retry continuity but does not itself prevent duplicate provider work until the backend has a durable atomic reservation adapter that stores and compares `reservation_fingerprint`.

The frontend helper fails closed if secure random generation is unavailable. No prompt text or request body is persisted in browser storage.


## Proposed durable idempotency reservation slice (2026-12-03)

Added a server-side Supabase RPC adapter and a proposed, unapplied additive SQL migration. The adapter sends only the authenticated user UUID, operation, units, opaque idempotency digest, and canonical reservation fingerprint; it never sends prompt text or chat history to the ledger. The RPC atomically inserts a unique reservation. An exact duplicate is currently rejected as unavailable (no cached result/replay yet), while the same key with a changed fingerprint is rejected as a conflict. RPC/network/schema errors fail closed. The service-role-only function uses a fixed search path and direct table access is revoked from public/anon/authenticated.

Important limits: this slice provides durable duplicate prevention only. It does not enforce user quotas, settle reservations, release failed reservations, cache successful replies, or reconcile ambiguous provider outcomes. The enforcement flag remains disabled by default. The proposed SQL is stored outside the standard Supabase migrations directory because the live project's migration ledger is not reconciled and the existing migration filenames contain a duplicate 0005; do not apply it or enable enforcement until the baseline and rollback plan are reviewed.


## Provider usage settlement lifecycle (2026-12-03)

Extended the proposed reservation slice with a settlement adapter and two service-only RPC proposals:

- Successful AI responses attempt an idempotent reservation settlement with provider, actual model, input/cached/output token counts, cost source, and measured provider spend converted from Decimal USD to integer micro-USD.
- AIConfigurationError is marked failed_no_charge because provider preflight fails before a provider call.
- Other provider/response errors are marked unknown_outcome; they are not automatically refunded because a timeout or malformed response may occur after the provider accepted and charged the request.
- Settlement RPC supports exact replay only. A different usage/cost payload for an already-settled reservation conflicts.
- If settlement persistence is unavailable after a successful provider response, the API still returns the completed response and logs a pending settlement for later reconciliation; it does not silently invent a cost or charge the customer.
- Provider cost is actual provider spend only. It is not the customer tariff, wallet debit, or credit amount.

The route admission call now occurs after content-safety validation and returns its reservation identity to the settlement step. The enforcement flag remains false by default. The SQL remains under supabase/proposed/ and is not applied. No wallet, customer debit, payment checkout, automatic refund, recovery worker, or provider reconciliation has been implemented. The proposed functions need PostgreSQL integration tests, security review, and baseline/rollback reconciliation before any production use.


## Verification checkpoint (2026-12-03)

GitHub Actions completed successfully for the proposed RPC implementation at commit ad5439f10f2d48701984781167088fcbcae5c985:

- Dedicated disposable PostgreSQL 17 test applied the proposed SQL and passed concurrent duplicate reservation (40 connections, exactly one created reservation), payload conflict, exact settlement replay, changed settlement conflict, unknown-outcome hold, failed-no-charge outcome, and service-role RPC-only table access.
- Backend unit tests passed, including adapter and route settlement tests.
- Backend contract tests, shared-quota PostgreSQL 17 tests, prior AI reservation lifecycle PostgreSQL 17 tests, DeepSeek cache normalization, AI pricing tests, and Kati JavaScript/Python checks passed.

These are CI results against disposable PostgreSQL and test doubles only. The migration has not been applied to the live Supabase project, no live JWT or provider request was used, and no paid customer-credit ledger or automatic refund path is active.


## Studio credit wallet implementation checkpoint (2026-12-03)

Added an integer-only wallet domain contract, versioned customer credit pricing snapshot, and a proposed private wallet/append-only ledger SQL design. Reservation moves available credits to held; successful settlement charges actual credits and releases unused remainder; confirmed no-charge failure releases the full hold; unknown outcome retains the hold. The proposal has service-only RPCs and no direct table grants. A dedicated disposable PostgreSQL 17 workflow tests 40-way concurrent holds, idempotent settlement, remainder release, overcharge rejection, insufficient balance, no-charge release, unknown-outcome retention, immutable pricing/ledger records, and ledger delta invariants. See docs/STUDIO_CREDIT_WALLET_IMPLEMENTATION_CHECKPOINT_2026-12-03.md.

This is not connected to the customer-facing routes: no price card is published, no credits are debited, and no payment/top-up/refund integration exists. Both SQL proposals remain unapplied; the feature flag remains disabled.
