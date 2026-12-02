# Pixel Work durable task admission and reservation design

**Status:** design and test plan only. No SQL migration, runtime persistence, queue, worker, provider call, or budget mutation is introduced here.

**Depends on:** PR #75 (agent specification), PR #76 (fail-closed plan-only policy), PR #77 (budget namespace decision).

## 1. Goal of this stage

Move from a temporary in-memory plan to a durable, recoverable Pixel Work task admission flow, but do not execute tasks yet.

The first implementation milestone must prove that a task, its budget reservation, and its outbox event are committed together or not committed at all. It must also prove that retries and concurrent requests cannot reserve the same work twice or overspend Pixel's allowance.

This design is not permission to activate provider execution.

## 2. Keep task and budget concepts distinct

Do not silently reuse the existing media `generation_jobs` table as a general-purpose agent queue. The inspected candidate worker contract is image-job oriented and has image-specific assumptions. A future shared generic job substrate is possible, but only after its state machine, payload model, lease rules, tool permissions, and recovery behavior are generalized and reviewed.

For the first Pixel implementation, use a clearly namespaced task domain. Proposed logical records (names are conceptual; no migration is prescribed yet):

- **Pixel task** — task ID, authenticated owner ID, fixed `agent_id=pixel_work`, task kind, sanitized instruction/reference, immutable policy snapshot, idempotency key, status, timestamps, cancellation marker.
- **Pixel budget account** — server-owned account identity and scope. The account is not a customer wallet and not Kati's account.
- **Pixel reservation** — task ID, account ID, amount in integer USD micros (never floating point), status, idempotency key, maximum cost ceiling, immutable budget snapshot.
- **Pixel budget ledger entry** — append-only reserve/capture/release/adjustment/reconciliation records, linked to account, task, and reservation.
- **Pixel outbox event** — task-admitted event created in the same transaction. It is not yet consumed by a worker in this milestone.

The physical storage choice (separate tables or a safely generalized ledger engine) remains subject to a migration-baseline review. Do not implement a second customer-credit wallet. If the existing ledger is generalized, scope and account identity must be explicit and database-enforced; customer, Pixel, and Kati balances must be impossible to cross-debit.

## 3. Admission transaction

A future server-side admission function should perform the following in one database transaction:

1. Derive owner ID from verified Supabase JWT claims. Never accept owner ID, agent ID, account ID, or budget scope from request JSON.
2. Validate `agent_id=pixel_work`, supported task kind, bounded input size, and server-side tool allowlist.
3. Require a configured Pixel budget account and known price/rate data. Unknown cost means reject before any provider interaction.
4. Calculate a conservative estimate and enforce per-task and aggregate period ceilings.
5. Lock the Pixel budget account row (or use an equivalent serializable/atomic reservation primitive).
6. Check the idempotency key. If the same key already exists with the same canonical request fingerprint, return the existing task/reservation. If the key is reused for different content, reject with a conflict.
7. Confirm available budget is sufficient, create the reservation, and append its immutable reserve ledger entry.
8. Insert the durable Pixel task with its immutable policy/budget snapshot.
9. Insert a transactional outbox event for `pixel_work.task_admitted`.
10. Commit all records together.

If any step fails, none of the task, reservation, ledger entry, or outbox event may be left partially committed.

### Idempotency

- Unique key scope: Pixel budget account + authenticated owner + client idempotency key.
- Persist a canonical request fingerprint.
- Same key + same fingerprint: return original task; never reserve again.
- Same key + different fingerprint: conflict; do not mutate the original.
- Database unique constraints, not application pre-checks alone, must arbitrate concurrent duplicate submissions.

### Money representation

Use integer minor units with a documented scale, preferably USD micros (1 USD = 1,000,000 micros). Never use binary floating point for reservations or ledger arithmetic. Persist the currency and scale explicitly. The server authors the maximum cost ceiling; the caller cannot raise it.

## 4. State model for this milestone

Task states:
- `admitted` — durable task and reservation committed; no execution has started.
- `cancelled_before_start` — cancellation accepted before any worker claim.
- `rejected` — admission rejected; no reservation or task execution.
- `reconciliation_required` — reserved state requires operator reconciliation because integrity or accounting could not be established.

Reservation states:
- `reserved`
- `released` (only for cancellation before execution or explicit safe rollback)
- `captured` (future milestone after verified actual provider cost; not implemented in admission-only stage)

No task may transition to running or call a provider in this milestone. Do not add a worker consumer yet.

## 5. Outbox and crash safety

The outbox row is committed with the task and reservation. A later publisher may deliver it at least once; consumers must be idempotent. The database is the source of truth, not an in-memory queue.

For this milestone, leave events unconsumed. Do not connect Redis, Celery, Render background services, or a polling loop. A later worker stage must add claim leases, heartbeat, cancellation checks, stale-lease recovery, retry limits, dead-letter/reconciliation handling, and per-tool authorization at execution time.

## 6. Cancellation and rollback

- Before admission commit: transaction rollback leaves no records and no reservation.
- After admission but before worker claim: cancellation and release must be atomic and idempotent.
- A repeated cancellation must not release twice.
- If a task could possibly have reached a provider, do not auto-release based on a timeout. Mark reconciliation required until provider outcome and cost are known.
- The admission-only implementation has no provider calls, so only pre-start cancellation is in scope for its first tests.

## 7. Required tests before any durable implementation is accepted

Use real PostgreSQL integration tests for transactional and concurrency guarantees. Unit tests alone are insufficient.

### Admission and ownership
1. Valid owner + valid task + configured Pixel budget creates exactly one admitted task, one reservation, one reserve ledger entry, and one outbox event.
2. Missing/invalid authenticated owner is rejected.
3. Client-supplied owner/account/agent/scope fields are ignored or rejected; trusted claims determine ownership.
4. Customer-credit and Kati account identifiers cannot be selected by Pixel admission.
5. Unsupported task kinds and disallowed capabilities fail closed.

### Budget and idempotency
6. Insufficient Pixel budget creates no task, reservation, ledger entry, or outbox event.
7. Unknown pricing or missing cost ceiling rejects admission.
8. Same idempotency key + same fingerprint returns the original task and creates no second reservation.
9. Same idempotency key + different fingerprint returns conflict and changes nothing.
10. Concurrent requests with the same key create one task and one reservation.
11. Concurrent requests with different keys cannot reserve more than the available Pixel budget.
12. Integer-micros arithmetic has no rounding/float drift and rejects negative/overflow values.

### Atomicity and lifecycle
13. Injected failure after each write step rolls back the entire transaction.
14. Repeated pre-start cancellation releases the reservation exactly once.
15. Cancellation racing with any future worker claim has one deterministic winner (test before worker activation).
16. Ledger entries cannot be updated or deleted by application roles.
17. RLS prevents users from reading another owner's tasks; clients cannot write tasks, reservations, budgets, or ledger rows.
18. Audit events do not contain provider secrets, auth tokens, or sensitive raw payloads.

### Separation regression
19. Exhausting Pixel's budget does not affect Kati availability or budget.
20. Pixel admission cannot alter customer generation credits, holds, or balances.
21. Customer generation admission cannot reserve Pixel's operating budget.

## 8. Implementation sequence

**A. Schema baseline (read-only first)**
- Inventory the actual intended Supabase project's migration history and live table/RPC definitions.
- Reconcile duplicate migration prefixes and determine whether PR #2 candidate migrations are present, absent, or partially applied.
- Do not apply candidate migrations based on branch contents alone.
- Review the entire ledger migration chain and RLS policies before deciding on shared physical storage.

**B. Admission-only implementation**
- Add typed Pixel task/reservation domain models.
- Implement a single database transaction/RPC for admission, with unique constraints and row locking.
- Add RLS and service-role-only mutation boundaries.
- Add PostgreSQL integration tests above.
- Keep outbox unconsumed and provider execution disabled.

**C. No-cost verification**
- Run unit tests and PostgreSQL integration tests against an isolated disposable test database.
- Prove rollback, duplicate concurrency, overspend prevention, owner isolation, and separation from customer/Kati accounts.
- Verify no Render deployment, production migration, provider call, or actual budget funding occurred.

**D. Separate future approval gate**
Only after this milestone passes may a separate proposal add a worker that performs read-only repository access, web search, and file analysis. That future stage requires explicit owner approval of a real budget ceiling and tool permissions.

## 9. Explicit non-goals and safety boundary

This document does not:
- create or fund a real Pixel budget;
- add SQL migrations or modify Supabase;
- add API routes, background workers, queues, or production configuration;
- call DeepSeek, OpenAI, or any other AI provider;
- change Kati's prompt, chat route, identity, or budget;
- debit customer credits or process payments;
- access secrets, deploy, merge, or write to the production database.

**Acceptance gate:** no Pixel task may be executed until durable admission, atomic reservation, concurrency tests, RLS isolation, cancellation, and audit controls have passed in an isolated PostgreSQL environment and the owner has explicitly approved the operating budget.
