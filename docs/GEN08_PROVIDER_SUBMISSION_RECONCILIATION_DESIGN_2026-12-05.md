# GEN-08 — Provider submit ambiguity and reconciliation design

Date: 2026-12-05  
Status: design proposal; not implemented; no provider calls or database changes.

## Problem

A network failure after a provider POST has been sent does not prove that the provider rejected the request. The provider may have accepted and started a billable operation while the response was lost. Marking the local job as ordinary `failed`, refunding customer credits, or automatically repeating the POST can therefore cause duplicate work and duplicate provider charges.

A quote ID replay guard protects the local job-creation boundary. It is not a provider idempotency key and cannot resolve a lost provider response.

## Required state model

Keep provider submission state separate from the overall generation job state.

Suggested persisted fields (names are proposals, not an existing schema):

- `provider_submission_state`: `not_started`, `submitting`, `accepted`, `rejected`, `outcome_unknown`, `reconciliation_required`.
- `provider_name`, `provider_model`, `provider_request_key` (opaque, unique per logical submit; never include secrets).
- `provider_operation_id` (nullable; provider-issued identifier only).
- `submit_started_at`, `provider_accepted_at`, `last_reconciled_at`.
- `submission_attempt_count`, `last_submission_error_code` (sanitized, no raw credentials or sensitive prompt data).
- `reconciliation_reason`, `reconciliation_actor`, `reconciliation_resolution`.

Do not overload `generation_jobs.status` with all provider transport states. A job with unknown provider outcome must remain non-terminal for billing/refund purposes and be visibly marked “Проверяем результат запроса”.

## Submit protocol

1. Validate auth, ownership, quote, quota reservation and request parameters.
2. In one database transaction, create/claim the generation job and persist a unique logical submission intent before any provider network call. Enforce uniqueness for the logical job/provider submit.
3. Set submission state to `submitting` and commit.
4. Call provider outside the database transaction. Never hold a DB transaction open across network I/O.
5. If the provider returns a documented acceptance response and operation ID, persist `accepted` plus the operation ID before acknowledging acceptance to the client.
6. If the provider returns a documented definitive rejection, persist `rejected`; only then may normal failure handling proceed.
7. If timeout, connection reset, malformed response, process crash, or persistence failure leaves acceptance uncertain, persist/derive `outcome_unknown` and move to `reconciliation_required`. Do not blindly repeat the paid POST and do not issue an automatic customer refund.
8. If provider acceptance is known but persisting the operation ID fails, retry only the database persistence using the already received response. Do not repeat provider POST.
9. Reconcile using provider lookup/list APIs or provider support logs when documented. If no lookup exists, route to an owner-only manual review queue. Record who resolved it and the evidence used.

## Idempotency policy

- Generate a stable opaque key for one logical provider submission, not one per HTTP retry.
- Send it only where the provider's official API contract explicitly documents idempotency semantics, scope, retention window and conflict behavior.
- Do not assume a generic `Idempotency-Key` header is honored.
- If the provider has no idempotency support and no operation lookup, an ambiguous submit is not automatically retryable. Require reconciliation or explicit operator decision with duplicate-charge risk shown.
- A user retry after an ambiguous result must attach to the existing job/reconciliation record, not create a new paid provider submission by default.

## Customer credits and provider costs are separate

- Provider usage/list-price accounting records what the studio may owe the provider.
- Customer credit ledger records what the customer is charged or refunded under the product's published policy.
- Neither value may be copied into the other.
- The current credit-system specification is design-only; this document does not claim wallet, ledger, debit, refund or settlement exists.
- A customer refund is allowed only after the provider outcome and product policy are resolved. Unknown provider outcome must not silently become “free generation” or “refunded”.

## Modality-specific requirements

| Modality | Current audit concern | Minimum safe behavior |
|---|---|---|
| Image | Synchronous POST; no durable provider request/operation ID observed in reviewed adapter | Persist intent first; verify official idempotency/lookup support; ambiguous POST enters reconciliation |
| Music | Synchronous POST; no durable provider request/operation ID observed | Same; preserve any known fixed/per-request provider charge evidence even if local media validation fails |
| Speech/TTS | Synchronous POST; no durable provider request/operation ID observed | Same; keep usage-derived provider cost distinct from customer credits |
| Video | Provider operation ID is persisted after response; lost POST response can still leave no ID | Preserve current DB-only retry for saving a received ID; ambiguous POST must not become ordinary failed or be resubmitted blindly |

## Required tests before implementation is considered complete

1. Provider definitively rejects before acceptance → state is `rejected`; no reconciliation hold.
2. Provider accepts and returns operation ID → ID and `accepted` persist before client success.
3. Provider accepts but HTTP response is lost → `outcome_unknown` / reconciliation; exactly one provider POST.
4. Connection fails before request bytes are sent, where transport can prove this → safe retry policy may apply; otherwise classify unknown.
5. Process crashes after intent commit but before provider call → recoverable `submitting` intent; worker must distinguish whether call began.
6. Process crashes after provider acceptance but before ID persistence → reconciliation; never repeat submit solely because ID is missing.
7. DB write fails after provider response → retry DB persistence only, never provider POST.
8. Duplicate client submit / concurrent retries → one logical job and one provider submission intent.
9. Provider lookup says accepted/completed/failed/not found → idempotent reconciliation transitions with audit record.
10. Provider offers no lookup/idempotency → owner-only manual resolution; no automatic retry/refund.
11. Unknown provider usage → provider cost remains null and finance view says “usage unavailable / reconciliation needed”; never substitute quote as actual.
12. Customer credit debit/refund tests are deferred until a real customer ledger is implemented; provider-cost tests must not imply customer settlement.

## Implementation sequencing

- Phase A: verify each provider's official idempotency, lookup and error contract; document evidence per exact model/API endpoint.
- Phase B: schema and repository layer for submission intent/state, with migration tested only on disposable PostgreSQL.
- Phase C: adapt one modality at a time behind tests; video first because it already has operation-ID persistence, then image/music/speech.
- Phase D: reconciliation worker/owner queue with bounded leases, audit trail and metrics; no automatic paid retries without provider proof.
- Phase E: only after separate customer-ledger implementation, connect credit settlement to resolved outcomes.
- Before code changes, establish a cumulative branch that includes the intended provider-cost changes #155–#162 and quota/quote protections. Do not base this work on stale PR #163 alone.

## Acceptance criteria

- Every provider POST has a durable local intent before network I/O.
- No ambiguous outcome is automatically labeled refundable/terminal failed.
- No ambiguous provider POST is blindly repeated.
- Provider operation IDs and documented idempotency keys are persisted without secrets.
- Reconciliation is auditable and idempotent.
- Provider costs and customer credits remain separate.
- All tests use mocks/disposable PostgreSQL; no paid provider calls or production migrations are required for CI.

## Explicit non-goals

This proposal does not implement a wallet, customer ledger, automatic refund, provider scheduler, or live provider reconciliation. It does not authorize production migration, Render deployment, PR merge, or paid provider testing.
