# Pixel Work: implementation-readiness plan against the live PWA Studio schema

**Status:** documentation only; no SQL, API, worker, provider, or production changes.  
**Evidence baseline:** read-only inspection of the intended Supabase project `kpfhliahuhdwskldilrl` (PostgreSQL 17.12).  
**Related design:** `docs/PIXEL_WORK_LIVE_SCHEMA_MAPPING.md` (PR #80) and live-schema reconciliation (PR #79).  
**Scope:** define the safe next engineering milestone; do not authorize execution or spending.

## 1. Confirmed integration boundary

The live application uses `public.projects`, `public.scenes`, and `public.media_assets`. It does not currently expose the legacy `studio_projects`, `studio_scenes`, or `studio_media` names expected by part of the older candidate migration chain. No Pixel Work tables or admission functions were found in the read-only catalog inspection.

Therefore:
- Do not apply the older migration chain wholesale.
- Do not create duplicate `studio_*` tables to satisfy it.
- Do not infer FK types, delete behavior, grants, or ownership from table names alone.
- Treat the current catalog snapshot as evidence, not a complete migration-history reconstruction.

## 2. Proposed object relationship map

| Pixel concept | Relationship to existing application data | Rule |
|---|---|---|
| Task | Independent `pixel_work_tasks` record | Own lifecycle and audit history; no dependency on a media-generation job. |
| Project context | Optional reference to `public.projects` | Validate existence and owner on the server. A task must also be valid without a project. |
| Scene context | Optional reference to `public.scenes` | Validate owner and, if applicable, project consistency. |
| Media context | Optional reference to `public.media_assets` | Read-only context in the initial milestone; never overwrite or delete user media. |
| Pixel budget | Separate Pixel-only account, reservation and append-only ledger | Never debit customer credits, subscriptions, or Kati's budget. |
| Provider cost evidence | Pixel-only append-only cost events | No provider calls in the first milestone. |
| Dispatch | Transactional outbox | Persist only; no consumer or worker in the first milestone. |

References to creative objects should be nullable and optional. Before choosing FK constraints, inspect exact column types, primary/unique keys, ownership columns, triggers, and deletion behavior from a reproducible baseline. Prefer preserving Pixel audit history if a referenced creative object is later removed; the exact FK action must be tested rather than assumed.

## 3. Ownership and authorization contract

1. Backend verifies the Supabase JWT and derives the owner UUID from the verified subject.
2. Request JSON cannot select `owner_id`, `agent_key`, budget account, provider, price, or cost ceiling.
3. Every optional project/scene/media reference is checked server-side for ownership and cross-reference consistency.
4. Service-role access is not authorization: backend ownership checks remain mandatory.
5. Client roles receive no direct write permissions to tasks, reservations, ledger, outbox, or provider-cost events.
6. RLS must be tested with at least two synthetic owners, including negative cross-owner reads and writes.
7. Operational snapshots and logs must redact tokens, API keys, authorization headers, and private provider payloads.

## 4. Accounting and admission invariants

- Pixel has its own accounting namespace; no shared balance with customer wallets or Kati.
- Money is integer USD micros (1 USD = 1,000,000 micros), never floating point.
- Reservation, ledger entry, task, and outbox event are committed atomically or not at all.
- Idempotency scope is `(owner_id, agent_key, idempotency_key)`; same key + same canonical fingerprint returns the existing task, while same key + different fingerprint is rejected.
- Ledger is append-only; corrections use compensating entries.
- Unknown cost ceilings, disabled policy, zero available budget, and exceeded caps fail closed.
- A reservation is not a provider charge; actual provider cost is separately recorded and reconciled.
- No account funding or positive budget is established by this document.

## 5. First implementation milestone (still no execution)

The first code milestone should implement only a dry-run/admission boundary:
- strict task-kind and request-size allowlists;
- verified-owner derivation;
- optional creative-context validation;
- deterministic request fingerprint and idempotency behavior;
- zero-budget fail-closed behavior;
- structured, redacted rejection reasons;
- tests proving no provider adapter, worker, queue consumer, or external side effect is invoked.

If durable admission is later authorized, its transaction must create task + reservation + ledger + outbox atomically. The outbox must remain unconsumed until a separately reviewed worker milestone.

## 6. Required test matrix before any production migration

| Area | Positive test | Negative / race test |
|---|---|---|
| Owner isolation | Owner reads own task | Owner A cannot read/write Owner B task or creative references |
| Context links | Owned project/scene/media accepted | Foreign, missing, mismatched, or deleted reference rejected safely |
| Idempotency | Same key and fingerprint returns same task | Same key with changed fingerprint rejected |
| Budget | Within configured synthetic cap admitted | Zero budget, unknown price, daily/task cap rejected |
| Concurrency | Concurrent admissions preserve cap | Simultaneous requests cannot oversubscribe |
| Atomicity | All four admission records appear together | Forced failure leaves no partial reservation/ledger/task/outbox |
| Ledger | Reservation entry appended | UPDATE/DELETE denied; correction uses compensating entry |
| RLS/grants | Backend path works under intended role | Authenticated client cannot directly mutate internal records |
| Privacy | Redacted task snapshot persists | Secrets and auth headers never appear in snapshots/logs |
| Isolation | Pixel tests use synthetic DB and fake adapters | No Kati route, customer-credit, provider, or production DB side effect |

The disposable PostgreSQL 17 fixture must model only the relevant live schema shape and roles, with synthetic data. Do not copy production user data into the fixture.

## 7. Explicitly out of scope

No SQL migration, production DDL/DML, schema changes, provider calls, provider spending, Pixel budget funding, worker, queue consumer, shell/code execution, GitHub repository writes by Pixel, payment flow, Kati prompt/route/voice changes, deployment, or merge.

## 8. Gate before a migration proposal

A migration proposal may be prepared only after:
1. the actual deployed baseline is reconstructed from repository and deployment evidence;
2. exact types, constraints, indexes, triggers, grants, RLS policies, and FK behavior are verified;
3. a disposable PG17 fixture passes the full matrix above;
4. the migration is proven not to touch customer credits, global synchronous provider reservations, `ai_usage` as accounting, or Kati's chat route;
5. the resulting diff is reviewed as a separate draft PR.

This plan records a safe sequence; it is not approval to execute any of those gated actions.
