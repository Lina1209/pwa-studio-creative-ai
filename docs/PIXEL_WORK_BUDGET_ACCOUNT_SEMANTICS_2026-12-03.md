# Pixel Work — budget account semantics and trusted requester handoff

Status: architecture decision for the next implementation slice. This document does not create a ledger, migration, API, worker, or provider integration.

## Decision

Use one **studio-wide operating budget account** for Pixel Work, funded and controlled by the studio owner. Do not create one Pixel operating wallet per end user.

Every task must separately record:
- `requested_by_user_id`: the authenticated studio user who asked Pixel to do the work;
- `budget_account_id`: the studio-owned Pixel operating account that reserves/captures provider cost;
- `agent_key`: always `pixel_work`;
- `task_id`, idempotency key, request fingerprint, approval reference, and cost/usage evidence.

The account is not the user's creative-credit wallet and not Kati's model/voice budget. Pixel cannot transfer between these accounts or initiate top-ups.

## Why this model

Pixel is a shared studio capability. Its provider costs are studio operating expenses, not charges against the user's image/video generation credits. A per-user account model would incorrectly imply that every creator must fund a separate Pixel wallet and would blur customer credits with platform operating costs.

The studio-wide account still needs abuse controls:
- per-task hard cap;
- per-user daily and rolling-period task/cost caps;
- global daily/monthly studio spend caps;
- concurrency and queue-depth caps;
- allowlisted task classes and tool capabilities;
- owner-configured budget enable/disable switch;
- explicit user confirmation for a task above the configured approval threshold;
- owner approval for any top-up or change to global budget limits.

A user-specific quota is a policy limit, not a separate money balance.

## Trusted identity handoff

The current synthetic SQL fixture derives `owner_id` from `auth.uid()` inside a `SECURITY DEFINER` function and grants execution only to `service_role`. The test manually sets `request.jwt.claim.sub` while assuming the service role. That proves transaction logic in the fixture, but it does **not** prove that a real service-role request will carry a trustworthy end-user subject.

Do not ship this pattern unchanged.

The backend must:
1. Verify the caller's Supabase JWT using the existing auth dependency.
2. Derive the requester UUID from verified claims only; ignore/reject a client-supplied user ID.
3. Apply role, account status, task policy, per-user quotas, and approval checks.
4. Call a narrowly scoped service-only admission RPC with the verified requester ID and fixed studio Pixel account ID.
5. Keep service-role credentials server-side; never expose them to the browser.
6. Ensure the RPC cannot be invoked by `anon` or `authenticated`, and ensure only the trusted backend path can supply requester identity. Treat the service-role boundary as privileged; it is not a substitute for JWT verification in the API.
7. Persist both requester and budget account identity on every task, reservation, ledger event, and audit record.

Before implementation, choose one of these trusted handoff mechanisms and test it explicitly:
- a dedicated backend-only database connection/role with a narrow stored procedure and a server-verified identity parameter; or
- a carefully verified Supabase request context that preserves the end-user JWT while enforcing the service-only operation separately.

Do not infer the correct mechanism from synthetic PG17 tests. Verify actual Supabase/PostgREST semantics in an isolated staging project before proposing any live migration. The user's canonical project is the only approved project for later staging decisions; never use the mirror project.

## Atomic admission invariants

A single database transaction must:
1. lock the studio Pixel budget account;
2. validate account enabled state, global available amount, per-task cap, per-user quota, and idempotency;
3. reserve the server-calculated amount (never a client-provided price);
4. create the task with requester and budget-account IDs;
5. create one active reservation;
6. append one immutable reserve ledger entry;
7. enqueue one outbox event;
8. commit all records together or roll everything back.

Idempotency must be scoped to the requester and task namespace, with a stable request fingerprint. Reusing the same key with a different fingerprint must fail without any additional writes.

## Cost model and settlement

Keep three distinct measures:
- reserved estimate: temporary hold before execution;
- actual provider cost: provider-reported usage and rate-card calculation, with evidence and timestamp;
- internal allocation/reporting: studio operating expense attributed to task/requester for analytics only.

Never call an estimate actual cost. If the provider does not return reliable usage/cost, mark it unknown and follow a conservative reconciliation policy; do not silently capture an invented amount. Release unused reservation or settle the verified actual amount idempotently. Ledger entries are append-only; corrections use compensating entries.

## Required tests before runtime

- user A cannot submit a task as user B;
- client-supplied requester ID, budget account ID, price, model, or approval flag is ignored/rejected;
- only the studio Pixel account is used;
- user quota exhaustion rejects before reservation/provider call;
- studio budget disabled/exhausted rejects new tasks while Kati chat remains available;
- concurrent admission cannot overspend global or per-user limits;
- idempotent retry creates no duplicate reservation, ledger, or outbox event;
- outbox insertion failure rolls back the entire admission;
- task owner can read only their task; financial ledger remains service/owner-only;
- a service-role RPC without a verified backend identity handoff is rejected;
- no production/provider action occurs in the test suite.

## Implementation order

1. Amend the Pixel PG17 fixture to distinguish requester from studio budget account.
2. Add tests for trusted identity handoff, global cap, per-user quota, concurrency and rollback.
3. Implement backend auth/policy service and no-provider task API.
4. Only after staging verification, prepare a proposed migration and a separate review.
5. Add a worker/provider adapter only after explicit budget approval, pricing/usage verification, cancellation and recovery tests.

## Explicit non-goals

This decision does not authorize production DDL/DML, enabling Pixel, provider calls, automatic top-ups, customer billing, Kati budget changes, GitHub write actions, deployment, or data deletion.


## PG17 trusted-handoff contract — 2026-12-03

A separate disposable fixture now models the chosen boundary without relying on `auth.uid()` inside a service-role `SECURITY DEFINER` function:

- The RPC accepts an explicit `p_verified_requester_id` and a fixed `p_budget_account_id`.
- The only permitted account key is `studio-pixel-operating-account`; it is not derived from the requester and is not supplied by browser input.
- The RPC is executable only by the synthetic `service_role`; `anon` and `authenticated` cannot invoke it.
- The task row stores `requested_by_user_id` and `budget_account_id` separately. Idempotency is scoped to requester + agent + key.
- The fixture checks missing requester rejection, account substitution rejection, client-role denial, distinct requester/account persistence, and idempotent retry.

**Trust limitation:** PostgreSQL can verify that the call arrived through the privileged service-role path and that a requester value is present, but it cannot independently prove that this UUID came from a valid end-user JWT once the backend has exchanged that JWT for a service-role request. The backend is the identity-verification trust boundary. Therefore the real API must source the value only from `get_current_user`'s verified `StudioUser`, never from the request body. The current helper is a planning-only service; there is not yet a Pixel API route or production RPC adapter.

The test workflow now also runs `test_pixel_work_admission.py` and the new isolated SQL contract. No live schema or Supabase project is modified.


## Atomic quota prototype — 2026-12-03

A second disposable PG17-only fixture now models the quota checks under the same studio-account row lock used for budget reservation. It reads server-owned task pricing and policy values, then checks per-user daily and rolling-24-hour task counts, global daily and monthly reserved spend, per-task hard cap, active-task concurrency, and available studio balance before inserting the task and updating the reservation balance. A single account lock serializes competing admissions so two transactions cannot both pass based on the same stale spend snapshot.

The contract tests cover per-user daily rejection, global daily and monthly spend rejection, concurrency rejection, and the invariant that rejected admissions do not create task rows or debit the account. The Python quota helper remains a planning-only precheck; the SQL fixture is the authoritative synthetic transaction contract.

**Important limitations:** this is not a production migration or a live Supabase/PostgREST test. Spend caps conservatively count reserved task amounts in the current day/month; a production ledger must distinguish reservations from measured actual provider cost and handle releases/settlements with idempotent compensating entries. The fixture does not yet implement durable rolling-window indexes, queue-depth limits, approval thresholds, or an atomic multi-row quota counter. The account-row lock is intentionally simple and serializes all Pixel admissions; throughput and lock contention must be measured before production design. No real API route, RPC adapter, worker, provider call, or live schema change is enabled.


## Synthetic reservation and actual-cost settlement prototype

The PG17-only ledger fixture extends the isolated identity/quota contract; it is not a production migration or runtime adapter.

- Task admission, reservation creation, the initial hold ledger entry, and a durable `pixel.task.requested` outbox event now share one outer synthetic transaction; the quota admission routine is called inside that transaction.
- Settlement records a provider usage reference and actual cost, consumes only the actual amount, and returns the unused portion of the reservation to the studio operating account.
- Repeated identical settlement callbacks are idempotent; conflicting duplicate settlements are rejected.
- A confirmed pre-execution provider failure releases the full hold. A release retry is idempotent.
- An unknown provider outcome moves the reservation to `reconciliation_required`; the hold remains reserved and cannot be released as if failure were confirmed.
- Actual cost above the approved per-task reservation is rejected. There is no automatic overage or owner top-up path.
- A failure-injection contract forces the settlement-ledger insert to fail and checks that provider usage, reservation state, task state, reserved balance, and actual spend all roll back together. The test then cleans up the still-held reservation.
- Provider usage references are unique per provider, avoiding false collisions between providers that happen to issue the same reference string.
- All test ledger rows remain attached to the single `studio-pixel-operating-account`; no user wallet or Kati budget is touched.
- A failure-injection test forces the outbox insert to fail after task, reservation, and hold creation, then verifies the entire admission and budget mutation roll back. An identical admission retry must return the same task without duplicating the hold or pending outbox event. A committed pending outbox event represents a recoverable dispatch after a process crash; no Pixel worker is enabled yet.

Remaining production gates: durable production ledger schema and RPC review; trusted backend service adapter; provider usage authenticity and callback signature validation; settlement/release crash recovery; owner-approved overage workflow; atomic integration with task lifecycle/outbox; retention/reconciliation policy; staging-only concurrency and rollback tests. None of these tests authorizes live database changes, provider calls, or worker activation.

## Queue leases and crash recovery — synthetic PostgreSQL 17 contract

The isolated queue fixture now models the worker handoff without enabling a real worker:
- Queue-depth admission cap is checked under the studio account lock; an idempotent retry of an already-admitted task remains valid even when the queue is full.
- Workers claim one pending or expired event using `FOR UPDATE SKIP LOCKED`. Each claim increments attempts and a monotonic lease generation and issues a fresh random lease token.
- Heartbeats extend only a currently valid lease. Acknowledgement and retry require the matching worker, token, generation, and an unexpired lease; stale workers are fenced out after another worker reclaims the task.
- Acknowledgement additionally requires the task and reservation to have reached a durable terminal state (settled/completed or released/cancelled). Retry is permitted only while the reservation is still held; an unknown provider outcome cannot be retried or acknowledged before reconciliation.
- Expired leases are reclaimable. Retry delays can requeue work; reaching the maximum attempt count moves the event to `dead_letter`.
- The contract simulates a worker crash by expiring its lease, then proves a second worker can reclaim it and the first worker cannot acknowledge it.

This is an **at-least-once delivery** design, not exactly-once execution. A worker can perform an external side effect and crash before acknowledging; the task runner must use provider idempotency keys where supported and reconcile uncertain outcomes before retrying non-idempotent operations. Dead-letter review/replay, durable execution checkpoints, owner alerting, real worker authentication, and production adapter/monitoring remain future gates. No production worker is started.

## Durable execution boundary and checkpoints — synthetic PostgreSQL 17 contract

The next isolated fixture adds a durable execution state machine on top of the queue lease model:
- Each task has a durable execution state (`queued`, `executing`, `provider_unknown`, `completed`, `cancelled`), a first-start timestamp, a stable provider idempotency key, and cancellation/checkpoint timestamps.
- `start_task_execution` validates the current lease and atomically crosses the execution-start boundary. A duplicate delivery returns `started=false` and the same idempotency key; it must not call the provider again.
- A worker may append named JSON checkpoints under its current lease. Repeating the same checkpoint key and payload is idempotent; reusing a key with different content is rejected.
- Lease expiry before execution starts can be reclaimed. Lease expiry after execution starts is different: the task is quarantined as `provider_unknown`, its reservation becomes `reconciliation_required`, an unknown ledger event is recorded, and the outbox is moved to dead-letter. The task is never automatically redelivered to a second provider call.
- Cancellation before execution starts releases the hold and closes the outbox event. Cancellation after execution starts is recorded as a cooperative request; the financial hold is retained until a confirmed provider outcome or reconciliation.
- The worker can poll cancellation through a lease-bound control read. A running cancellation cannot use the pre-execution release path; after provider confirmation, a lease-bound cancellation-settlement routine records actual partial cost, marks the task cancelled, and only then permits acknowledgement.
- This intentionally favors financial safety over automatic recovery. A crash after the provider was called but before the response/ack cannot be safely retried unless the provider supports the stable idempotency key or an operator reconciles the outcome.

The new fixture and contract run only in disposable PostgreSQL 17 CI after the queue contract. They do not create a production worker, provider adapter, production migration, or live Supabase change. The SQL contract is not considered passed until a fresh workflow run for the exact latest commit succeeds.
