# Pixel Work durable API and RPC contract — 2026-12-03

Status: backend contract implementation only. The RPCs described here are **not installed** in Supabase. Pixel Work admission remains disabled by default. This document is not a production migration or authorization to enable the feature.

## Runtime boundary

- `POST /api/pixel-work/tasks` is the durable task-create route. It requires a verified `StudioUser`, an `Idempotency-Key`, and the `admin` or `creator` role.
- `GET /api/pixel-work/tasks/{task_id}` returns only task ID, task kind, and status for the verified requester. Missing, malformed, and cross-user tasks are indistinguishable (404).
- `POST /api/pixel-work/plan` remains a disabled planning endpoint; it must not be confused with durable admission.
- `PIXEL_WORK_ADMISSION_ENABLED` defaults to false. The backend also requires a server-owned budget account ID, a dedicated Pixel Work AES-256-GCM key, its key ID, and Supabase server credentials.
- No setting is populated or enabled by this code change. The API does not start a worker, provider call, or paid operation.

## Identity, idempotency, and payload confidentiality

- Requester ID comes only from the JWT-verified `StudioUser`; the request model forbids extra fields.
- The budget account ID and agent key (`pixel_work`) come only from server settings/code. The RPC must independently verify that the account is the canonical studio operating account.
- A stable UUIDv5 task ID is derived from a fixed namespace + verified requester ID + idempotency key. Same requester/key retries target the same task ID; a changed payload is rejected by fingerprint conflict.
- Request fingerprint is SHA-256 over normalized task kind + instruction. The plaintext instruction is never sent to PostgREST.
- Instruction and task kind are encrypted with AES-256-GCM. AAD binds ciphertext to task ID, requester ID, budget account ID, and key ID. Store only the envelope (`version`, `key_id`, `nonce`, `ciphertext`) in the task payload. The worker must resolve the key by key ID and authenticate the same AAD before reading it.
- Do not log request body, instruction, encryption key, ciphertext, JWT, service-role credential, or provider response body.

## Required narrow RPC contract (not yet implemented)

### `admit_pixel_work_task`

Input:
- `p_task_id uuid`
- `p_verified_requester_id uuid`
- `p_budget_account_id text`
- `p_agent_key text` (must equal `pixel_work`)
- `p_task_kind text` (must be in the server-owned task-class allowlist)
- `p_idempotency_key text`
- `p_request_fingerprint text` (64 lowercase hex chars)
- `p_payload_envelope jsonb` (strict envelope schema; no plaintext fields)

Return JSON:
- `outcome`: `created`, `duplicate`, `conflict`, or `rejected`
- `task_id`: exactly `p_task_id`
- `status`: `queued` or `pending` for created/duplicate outcomes

The function must be executable only by the dedicated trusted backend path (never anon/authenticated). It must reject null/unknown requester, noncanonical budget account, non-`pixel_work` agent, unknown task kind, invalid encrypted envelope, and idempotency mismatch. It must calculate pricing and reserve amounts from server-owned rate-card rows; no client-supplied price, model, provider, tools, quota, or approval state is accepted.

One database transaction must lock the single studio operating account and re-check account enabled state, global available balance, per-task cap, per-user daily and rolling quotas, global daily/monthly spend caps, queue depth, concurrency, and any owner-approval threshold. It then creates task + reservation + immutable hold ledger + outbox event atomically. Duplicate identical requests return the same task without additional holds/outbox rows. Same key/different fingerprint returns conflict. Any failure rolls back every write.

The RPC must preserve the existing financial rules: Pixel costs belong to the single studio operating account, never user creative credits or Kati's budget. Reservations, actual provider costs, and internal reporting allocations remain distinct. Unknown provider outcomes retain holds for reconciliation; there is no automatic overage or top-up.

### `get_pixel_work_task_status`

Input:
- `p_task_id uuid`
- `p_verified_requester_id uuid`

Return a single safe status object with `found`, `task_id`, `requested_by_user_id`, `task_kind`, and `status`. The function must filter by both task ID and requester ID in SQL. It must not return instruction ciphertext, provider payload, budget balance, reservation, ledger, or internal error details. The API repeats the requester/task identity check and emits only task ID, kind, and status.

## Why the RPC is deliberately not installed yet

The canonical live schema has no verified Pixel task/budget ledger tables or migration history for this feature. The PG17 fixtures prove isolated transaction behavior only. Before a migration is even proposed:
1. Reconcile the live canonical schema baseline and migration history.
2. Select the trusted backend-to-PostgREST identity handoff and verify it in an isolated staging project. Service-role authentication alone does not prove the requester UUID.
3. Design key storage/rotation and worker decryption lifecycle.
4. Add production SQL with narrowly scoped grants, fixed-account checks, all atomic quota/ledger/outbox invariants, task-owner status reads, and audit records.
5. Run two-user isolation, idempotency, concurrent overspend, rollback, ciphertext integrity, and RPC permission tests in isolated staging.

No live Supabase SQL, DDL/DML, RLS/grants, Storage changes, Render settings/deploy, secret access, provider calls, worker launch, payments, or top-ups are part of this slice.


## Synthetic API RPC contract checkpoint

A disposable PostgreSQL 17 fixture now mirrors the RPC input/output shape and verifies the atomic task/reservation/hold-ledger/outbox transaction, requester/account separation, strict encrypted-envelope validation and key-ID allowlist, duplicate/conflict idempotency, per-user quota and queue-depth rejection, no financial mutation on rejected requests, service-only function grants, and requester-scoped status reads. The fixture is executed after the existing durable-execution fixture in the Pixel Work CI workflow.

This is still only a synthetic contract. It does not establish the actual Supabase/PostgREST service-role identity handoff, production schema compatibility, live grants, production rate-card values, key management, or staging readiness. The backend setting remains false by default and no RPC is installed or called in the canonical project.
