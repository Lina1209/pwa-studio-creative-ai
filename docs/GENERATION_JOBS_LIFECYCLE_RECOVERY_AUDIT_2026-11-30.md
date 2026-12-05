# Generation Jobs: lifecycle, delivery, and crash-recovery audit

Date: 2026-11-30  
Status: design review only; no worker or live generation endpoint is enabled.

## Executive finding

The current proposal safely persists a job and its first outbox event in one database transaction, and its idempotency path is tested under concurrent admission. It is **not yet a runnable queue** and must not be treated as one.

The current schema intentionally has no worker claim, lease, heartbeat, retry scheduler, provider execution, or terminal-state transition API. The job status is limited to `queued`, `succeeded`, `failed`, and `cancelled`; the outbox has `available_at`, `published_at`, and `delivery_attempts`, but no claim owner/token or lease expiry. Therefore a process crash after reading an event cannot currently be recovered by a defined protocol. This is a known release blocker, not a hidden working feature.

## Verified current behavior

1. Job row and `generation_job.created` outbox row are inserted inside the same RPC transaction.
2. A concurrent retry with the same owner/idempotency key returns the original job and event; the disposable PostgreSQL 17 test covers a 12-connection race.
3. The owner/key uniqueness constraint prevents a second job for the same idempotency key.
4. The stored request hash and full request snapshot are compared on replay.
5. The outbox is not directly accessible to `anon` or `authenticated`; its RPC is service-role-only.
6. The current schema does not yet define queue dispatch, delivery claims, worker leases, retry/backoff, dead-letter handling, provider idempotency, cancellation races, or worker recovery.

## Additional integrity gap found and closed in this proposal

Before this audit, an idempotent replay could return a job with a NULL event ID if its outbox row had been removed, and the database did not independently prevent two events of the same type for one aggregate.

The proposal now:
- enforces `UNIQUE (aggregate_id, event_type)` on outbox events;
- fails closed with SQLSTATE `55000` if a replay finds the job but its required admission event is missing;
- includes a disposable SQL invariant that deletes the event inside a rolled-back test transaction and verifies that replay is rejected instead of returning a misleading success receipt.

This protects integrity; it does not implement recovery. A missing event requires an explicit operator reconciliation procedure, not an automatic guess.

## Required future lifecycle model

Do not add all of this to the current proposal until each part has a separate reviewed implementation and tests. The following is the target contract.

### 1. Admission

- Validate the bearer token and derive owner identity only from the verified JWT subject.
- Apply suspension/moderation, rate, quota, request-size, and policy checks before admission.
- Canonicalize the request server-side and compute its hash server-side.
- In one transaction, reserve the request/idempotency key, create the job, and append the outbox event.
- Return only a minimal owner-scoped receipt. Never return outbox payloads or provider credentials.

### 2. Outbox delivery

Use an explicit delivery state machine such as `pending -> leased -> published`, with `retry_wait` and `dead_letter` outcomes.

A future claim operation should:
- claim a bounded batch transactionally using row locks (for PostgreSQL, `FOR UPDATE SKIP LOCKED` is an appropriate queue primitive);
- set a random lease token, lease expiry, and incremented attempt count;
- commit the claim before dispatch;
- acknowledge only when the downstream durable queue has accepted the event;
- require the current lease token for acknowledgement or retry updates;
- make expired leases eligible for reclamation.

Do not mark an event published before durable handoff. If the dispatcher crashes after downstream acceptance but before acknowledgement, redelivery is expected. Consumers must be idempotent.

### 3. Worker/job state machine

A reviewed worker contract should define at least:
- `queued -> processing`;
- `processing -> succeeded`;
- `processing -> retry_wait -> queued/processing`;
- `processing -> failed` after non-retryable failure or retry exhaustion;
- `queued/retry_wait -> cancelled` when cancellation is still safe;
- `processing -> needs_reconciliation` when provider outcome is ambiguous and safe retry cannot be established.

Every claim needs a lease token (fencing token) and expiry. Heartbeats and state updates must match the current token. A worker whose lease expired must not be able to overwrite the result of a newer worker. A reaper may reclaim expired work, but only through a transaction that rotates the fencing token.

Store bounded attempt metadata and sanitized error codes, not raw credentials, full provider responses, or unfiltered prompts in operational logs.

### 4. Provider idempotency and ambiguous outcomes

Exactly-once execution across PostgreSQL and an external provider cannot be assumed.

- Use a stable provider idempotency key derived from the immutable job identity for all retries of the same logical operation, where the provider supports it.
- Persist provider request/reference IDs and reconcile provider status after timeouts.
- If a provider does not support idempotency or status lookup, an ambiguous timeout must not trigger a blind duplicate charge/generation. Move to an explicit reconciliation state or require operator review.
- Persist validated output references before marking a job successful; only then allow downstream media ingestion/settlement to proceed.
- Never expose provider-signed URLs as durable asset references.

### 5. Retry and dead-letter policy

- Classify failures into retryable, permanent, rate-limited, and ambiguous.
- Use bounded exponential backoff with jitter and a documented maximum attempt count.
- Respect provider `Retry-After` where applicable, with a hard upper bound.
- Keep dead-letter records inspectable by trusted operators, with redacted diagnostics and a replay action that creates an auditable new attempt.
- Replaying a dead-letter event must not bypass owner, moderation, quota, credit, or idempotency checks.

### 6. Cancellation and deletion

- Cancellation is a state transition, not deletion of the job or its audit history.
- Define the race between cancellation and provider submission. If submission has started, cancellation may be best-effort and must report the actual outcome.
- Account deletion and project deletion must have separately documented semantics. The current proposal detaches a deleted project from a job; it does not delete the job when the project is deleted.
- Retention and privacy deletion must not silently erase financial or security audit records where retention is legally required.

## Required tests before any worker is enabled

- Dispatcher crash before claim commit: event remains claimable.
- Dispatcher crash after claim commit: event becomes claimable after lease expiry.
- Crash after durable queue acceptance but before acknowledgement: duplicate delivery does not create duplicate work.
- Two dispatchers racing: one valid lease at a time.
- Expired worker lease: stale worker cannot heartbeat, settle, or overwrite newer worker state.
- Retryable failure: bounded backoff and attempt counter behave correctly.
- Permanent failure and exhausted retries: dead-letter/failed state is durable and visible only to trusted roles.
- Provider timeout with known idempotency support: same provider key is reused and result is reconciled.
- Provider timeout without idempotency support: no blind duplicate execution.
- Cancellation racing with claim/provider submission: one consistent terminal outcome.
- Malformed or stale event: quarantine without infinite retry.
- Outbox/job transaction rollback: neither row is partially committed.
- Owner A cannot read, cancel, or replay owner B's job.
- A stale or expired lease token cannot mutate state.
- Logs and API errors contain no service key, bearer token, signed URL, or raw provider secret.

## Release gates

Do not merge/apply this proposal or enable generation until all are independently reviewed:
1. Authentication hardening is merged and verified on the intended base.
2. A backend-only admission and owner-scoped status/cancel API is implemented and tested.
3. Outbox claim/lease/ack/retry/reaper logic and crash tests pass on disposable PostgreSQL 17.
4. Provider idempotency and ambiguous-outcome reconciliation are proven for each provider/model integration.
5. Moderation, suspension, rate/quota controls and credit reservation/settlement are integrated transactionally.
6. Live schema compatibility, explicit Data API grants, RLS, RPC privileges, and clean-install/upgrade paths are reconciled.
7. Operational metrics, alerting, dead-letter review, retention, and operator audit are ready.

## Safety record

This document and the accompanying proposal changes are branch-only GitHub commits. No production Supabase DDL/DML, Storage operation, Render setting, secret, deployment, payment, provider call, or merge was performed.
