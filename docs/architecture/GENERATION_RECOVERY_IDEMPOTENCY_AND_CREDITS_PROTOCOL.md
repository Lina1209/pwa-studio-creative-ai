# Generation Recovery, Idempotency and Credits Protocol

**Status:** design proposal; not production code  
**Date:** 2026-12-01  
**Applies to:** generation job proposals 0012–0017 and dependent API/UI PRs #63–#65  
**Safety:** do not merge, migrate, enable workers, or call paid providers based on this document alone.

## 1. Why this protocol is required

The current worker lease recovery can return an expired `running` job to `retry_wait` without inspecting `generation_provider_attempts`. The provider-attempt preparation RPC accepts a caller-supplied idempotency key. If a provider accepted a paid request but the worker lost its lease or crashed before recording the result, a later attempt can submit another paid request with a different key.

A database lease fences writes to our database. It cannot cancel or fence a request already accepted by an external provider. Therefore a worker lease timeout is not proof that the provider did nothing.

**Safety invariant:** never submit a second billable provider request while the previous attempt may still be running, may have succeeded, or has an unknown outcome.

## 2. State model

### Job states exposed to the product

- `queued`: admitted, not yet claimed.
- `running`: currently held by a valid worker lease.
- `retry_wait`: safe to retry after a confirmed non-billable/terminal failure or before any provider submission.
- `reconciliation_required`: provider outcome is ambiguous or a completed provider result must be adopted; no new paid submission is allowed.
- `succeeded`: canonical output committed.
- `failed`: terminal failure.
- `cancelled`: cancelled before an external billable submission, or after provider cancellation is confirmed.

Do not label an ambiguous job simply “failed”. That could encourage a user to click Generate again and pay twice.

### Provider attempt states

- `prepared`: durable attempt identity created; no provider request has been sent.
- `submitted`: the system durably recorded intent immediately before making the external request; provider may have received it.
- `unknown`: timeout, connection loss, process crash, or otherwise ambiguous provider result.
- `succeeded`: provider completion and durable result reference are known.
- `failed`: provider returned a definitive terminal failure, with billing outcome known.

Allowed transitions:
- prepared → submitted → succeeded | failed | unknown
- submitted → unknown | succeeded | failed
- unknown → succeeded | failed, only through reconciliation
- succeeded and failed are terminal and immutable (corrections require a separately audited operator action).

A worker must not overwrite a terminal provider attempt with another state.

## 3. Stable provider idempotency

1. The client never supplies the provider idempotency key.
2. The backend/database derives the key from the immutable logical provider operation: provider namespace + generation job UUID (or another stable operation UUID created once at admission). Do not include the worker lease number or job claim/retry counter. Worker crashes/reclaims are not new logical provider operations.
3. Separate worker_claim_attempt from provider_submission_attempt. A worker may be reclaimed many times while recovering the same provider operation. The provider key must remain identical across those claims. A genuinely new paid provider submission is allowed only after the previous provider operation is definitively terminal and a separately authorized new operation/attempt is created.
4. Repeated prepare/recovery calls for the same logical operation return the same durable operation and same key. Any mismatch in provider, model, canonical request hash, account namespace, or key fails closed.
5. Do not use (job_id, worker_attempt) as the provider operation identity. If the schema stores multiple provider attempts, it must explicitly distinguish recovery/claim attempts from new billable submissions and prevent a new key while an earlier operation is unresolved.
6. Provider idempotency guarantees differ. The adapter must declare whether a provider supports idempotency, its key scope, and retention period. For providers without reliable idempotency or query-by-request support, ambiguous outcomes remain blocked for manual reconciliation; do not auto-retry.

The key and provider request ID are internal secrets/operational identifiers: never return them to the browser, logs visible to users, or analytics.

## 4. Lease recovery and retry algorithm

Expired lease recovery must lock each job row and inspect the latest provider attempt in the same transaction:

| Latest attempt | Recovery action |
|---|---|
| no attempt | safe transition to `retry_wait` (no external request began) |
| `prepared` | safe transition to `retry_wait`; retain audit record, then next claim may create the next attempt |
| `submitted` | transition to `reconciliation_required`; clear expired worker lease; never auto-submit |
| `unknown` | remain `reconciliation_required`; never auto-submit |
| `succeeded` | transition to `reconciliation_required` for result adoption/asset commit; do not call provider again |
| `failed` | retry only when failure is definitive and provider billing outcome is known non-billable or accounted for; otherwise reconcile |

The same check is required in `fail_generation_job`. A caller-provided `p_retryable=true` is not sufficient evidence that a paid retry is safe.

Before network submission, the worker must:
1. hold a valid job lease;
2. create/obtain the durable `prepared` attempt;
3. atomically transition that exact attempt to `submitted` while verifying the active lease;
4. only then send the HTTP request using the stable provider idempotency key.

This intentionally prefers a false-positive reconciliation (crash after marking submitted but before sending) over a duplicate paid generation. If the provider supports safe idempotent replay, the reconciler may replay the exact same request with the exact same key according to provider-specific rules; it must never invent a new key for the same attempt.

## 5. Reconciliation workflow

A separate service-role-only reconciliation operation must lock the job and attempt and require an explicit, allowlisted decision:
- `provider_succeeded`: verify/query the provider result, persist a safe result reference, then resume the canonical private media commit.
- `provider_failed_no_charge`: record definitive failure and permit a later job attempt.
- `provider_failed_charged`: record actual provider cost and settle the reservation; retry only under a new, separately reserved attempt if policy permits.
- `provider_still_unknown`: keep blocked; retain reservation; do not retry.
- `manual_override`: require operator identity, reason code, evidence reference, timestamp, and append-only audit entry. Never expose a general-purpose SQL bypass.

The reconciler must be idempotent. A repeated decision with the same decision ID returns the same result; a conflicting decision is rejected. It must not accept arbitrary provider URLs or user-supplied object paths. Provider result retrieval must use fixed provider adapters, strict timeouts, redirect restrictions, response size limits, and validated result references.

## 6. Credit reservation, settlement and refund ledger

The job queue is not a billing ledger. Before paid provider execution is enabled, implement a separate append-only, integer-minor-unit ledger. Do not use floating-point currency values.

Minimum records:
- account balance / credit account, keyed by user and currency/credit unit;
- ledger transaction with immutable ID, user, job, entry type, amount, unit, idempotency key, created timestamp;
- reservation with reserved maximum, remaining amount, status, and job linkage;
- provider cost record per provider attempt with provider/model, measured usage, provider invoice/cost reference, and amount;
- settlement/refund references linking back to the original reservation.

Required invariants:
1. Reserve the maximum permitted cost before the first provider submission, in the same transaction that authorizes the job to proceed.
2. Lock the user's credit account row and verify available balance atomically; concurrent jobs cannot overspend the same balance.
3. A unique key such as `(job_id, ledger_entry_type)` or a stronger per-attempt idempotency key prevents duplicate reserve/capture/release entries.
4. Every provider attempt has a configured maximum spend. No automatic retry can exceed the user's job-level approved maximum.
5. On definitive success, settle actual measured cost and release unused reservation atomically.
6. On definitive no-charge failure before provider acceptance, release the reservation or the unused attempt portion.
7. On charged failure, settle the known charge; do not refund it merely because the generation failed.
8. On unknown provider outcome, keep the reservation held and block new paid attempts until reconciliation. Do not silently release credits or charge again.
9. Ledger corrections are compensating entries, never UPDATE/DELETE of historical ledger rows.
10. Admin adjustments require role checks, reason, audit record, and bounded limits.
11. UI balance is informational only; backend ledger is authoritative.
12. Display the estimated maximum before generation and the actual final cost after settlement. No hidden paid retries.

For multiple currencies, never mix currency units in one balance. If the product uses internal credits, define the conversion and pricing version in the reservation snapshot so later price changes do not rewrite an existing job's approved maximum.

## 7. Safe API/UI contract

Add `reconciliation_required` to the server's validated status enum and history UI only after the SQL state machine is deployed in a controlled test environment.

User-facing copy should be calm and actionable, for example:
- “Проверяем результат у сервиса генерации. Повторно запускать пока не нужно — это поможет избежать повторного списания.”
- “Результат найден, завершаем сохранение файла.”
- “Сервис подтвердил, что запрос не был выполнен. Можно повторить генерацию.”

Never expose:
- worker IDs or lease tokens;
- provider idempotency keys or raw provider request IDs;
- raw prompts or request snapshots in history;
- raw provider response/error bodies;
- service-role credentials or storage object paths.

The user must not be offered a “retry now” action while the job is `reconciliation_required`.

## 8. Required automated tests before integration

Run against disposable PostgreSQL 17 with the exact ordered migrations, plus service-level tests:
1. crash before attempt preparation;
2. crash after `prepared`, before submission;
3. crash after durable `submitted`, before HTTP request;
4. provider accepted request, worker crashed before response persistence;
5. timeout with provider request ID available;
6. timeout with no request ID;
7. provider succeeded, worker crashed before asset commit;
8. expired lease racing with a stale worker's outcome write;
9. two workers racing to reconcile the same attempt;
10. repeated prepare returns identical key and attempt ID;
11. different request hash/provider/model on same attempt is rejected;
12. same attempt cannot be marked failed after success;
13. expired lease with submitted/unknown never becomes claimable;
14. definitive no-charge failure permits one later attempt;
15. concurrent credit reservations cannot overspend;
16. duplicate reserve/capture/release calls create one ledger effect;
17. unknown provider outcome retains reservation and blocks another paid attempt;
18. actual cost above approved maximum is quarantined for review, not silently charged;
19. foreign user cannot read another user's job or ledger;
20. API and UI do not expose internal identifiers or show retry while reconciliation is required.

All tests must assert both database state and the exact number of simulated provider submissions/charges.

## 9. Integration sequence

1. Implement SQL state-machine changes and provider-key derivation in a new proposal migration; do not edit already reviewed migration files in place.
2. Add a dedicated reconciliation service/RPC with append-only operator audit.
3. Update PR #63/#64 API allowlists and tests; update PR #65 UI and browser tests.
4. Add the credit reservation/settlement ledger in a separate migration and service with concurrency tests.
5. Run all proposals 0012 onward from a clean PostgreSQL 17 database in order.
6. Run a disposable Supabase Auth + Postgres + private Storage end-to-end test with two separate test users.
7. Verify provider adapter idempotency and cost behavior using a provider sandbox or a deterministic fake provider. Do not use production API keys for tests.
8. Only after all gates pass, propose a small integration PR. Production migrations, paid provider calls, billing, and deployment require separate explicit approval.

## 10. Current non-goals

This design does not enable a provider worker, change production schema, create real reservations, charge credits, change DeepSeek/Gemini settings, or deploy anything. It is a reviewable protocol contract only.


## Repository reuse note
A legacy integration branch (`integration/clean-review`, PR #2) already contains substantial implementations for provider-operation recovery, credit holds/ledger, provider cost evidence and budget reservations (migrations 0018–0026 and 0030–0034, plus `generation_worker.py` and `provider_operation_recovery.py`). This protocol is the target safety contract, not an instruction to duplicate those systems. Before implementation, compare and selectively extract the strongest tested mechanisms from PR #2 into the newer 0012–0017 queue contract. PR #2 is currently a 273-file draft with migration collisions and divergent history; do not merge or copy it wholesale. The audit triage document records the detailed reuse/review checklist.


## Correction: provider key scope is logical-job scope, not worker-attempt scope
The legacy implementation in PR #2 derives provider_idempotency_key = str(job.job_id) and stores one generation_provider_operations row per job. Its begin_generation_provider_operation RPC enforces that exact job-derived key. This is a useful safety property: a worker lease expiry does not create a fresh provider key. The newer proposal 0015 instead creates a row unique by (job_id, job_attempt) and accepts a caller-provided key, while proposal 0014 increments attempt_count on lease reclaim. Unless the meaning of job_attempt is redesigned, this can turn a worker reclaim into a new provider key and duplicate paid work. Do not implement the earlier draft suggestion to derive the key from job_attempt. The canonical design should use one durable logical provider operation per job (or a separate stable operation UUID), and only create a new billable operation after a definitive terminal outcome plus a fresh authorized budget reservation.
