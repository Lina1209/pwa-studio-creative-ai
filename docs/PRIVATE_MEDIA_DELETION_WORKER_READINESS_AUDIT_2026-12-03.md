# Private media deletion worker — readiness audit

Date: 2026-12-03
Source reviewed: former PR #57 deletion prototype and design documents
Status: **NOT READY FOR INTEGRATION OR ACTIVATION**

## Executive result

The prototype contains useful pure policy/state-transition logic and disposable PostgreSQL tests, but it is not an end-to-end deletion implementation. It has no authenticated deletion request route, no transactional request repository/RPC, no executable Supabase migration, no actual worker process/scheduler, and no live Storage acceptance.

Do not merge or activate the deletion worker from the old stacked PR. Keep this feature disabled until the schema, read visibility, worker persistence, and real staging behavior are reconciled.

## Findings

### 1. Read-visibility contract is inconsistent — release blocker

The canonical media read service currently hides records using a PostgREST JSON predicate on `metadata->>deletion_status` (legacy null or active). The proposed deletion migration instead adds a dedicated `media_assets.deletion_status` column and the tombstone/outbox contract describes hiding assets through a lifecycle-table relationship.

These are three different sources of truth. A worker that updates the proposed column or lifecycle table would not automatically be reflected by the current JSON-only list/detail/download filter. A pending asset could remain visible unless every read path shares the exact same predicate.

**Required decision:** choose one canonical lifecycle source. Prefer a dedicated, constrained `deletion_status` column plus owner-bound lifecycle/outbox records, with one reviewed read predicate shared by list/detail/download and any project/scene media joins. Backfill legacy rows to `active` in the migration. Do not implement a hybrid JSON/column/lifecycle state machine.

### 2. No durable deletion-request implementation — release blocker

`media_deletion_lifecycle.py` provides a pure `request_deletion()` model only. There is no route, database method, or SQL function that:
- derives the owner from the verified session;
- locks the asset and verifies ownership;
- hides it immediately;
- creates exactly one lifecycle row and one outbox event in the same transaction;
- handles duplicate requests and transaction rollback.

The design docs describe this transaction but the repository prototype does not implement it. A worker cannot be safely enabled until this atomic request boundary exists.

### 3. PostgreSQL repository is fixture-specific, not a live-schema adapter

`media_deletion_postgres_repository.py` hardcodes `media_delete_test.outbox`, `media_delete_test.lifecycle`, and `media_delete_test.assets`. The test fixture calls the object path `object_path`, whereas the audited live `public.media_assets` column is `storage_path`. The fixture is useful for concurrency/transaction behavior, but it is not a production repository or proof of live-schema compatibility.

The repository finalizer updates event state and lifecycle state, but the fixture does not include all fields described by the design (for example completion timestamps, sanitized error fields, lifecycle version/audit). It does not update a canonical status column on the media asset row.

### 4. Lease token storage does not match the security contract

The design contract says only a hash of the worker lease token should be persisted. The current disposable fixture and repository persist and compare raw `lease_token` values. This is acceptable only as an isolated test simplification; it must not be carried into a real migration.

A real implementation must return the random token once to the worker, store only a cryptographic hash, use a bounded constant-time or database-safe comparison, and fence finalization by event ID, token hash, generation, state and unexpired lease.

### 5. Operator-action path is not operationally implemented

The policy correctly classifies Storage 401/403 as `operator_action`, but the pure finalizer converts all non-retry terminal outcomes into `dead_letter`. The worker cycle counts the outcome as dead-lettered and has no alert, queue pause, operator notification, or explicit operator-action metric. This can hide a systemic credential/permission failure inside a dead-letter count.

A real worker needs an operator-action state or explicit pause/alert policy. Permission failures must not be silently treated as ordinary permanent object failures.

### 6. Storage adapter is an interface, not a concrete Supabase client

The adapter receives a protocol with `delete_object()`; no concrete authenticated Supabase Storage client or HTTPX implementation is present. It catches `TimeoutError`, `ConnectionError`, and `OSError`, but a future HTTPX adapter must also map `httpx.HTTPError`/transport exceptions safely. It must use the fixed private bucket, owner-path validation, bounded connect/read/write timeouts, and never log raw paths or response bodies.

### 7. Worker lifecycle/operations are absent

The worker cycle is dependency-injected orchestration only. It is not started by the FastAPI application, and no separately deployed Render worker, scheduler, health/readiness, kill switch, lease renewal, bounded concurrency, metrics, or alerting is included. Lease duration must be proven longer than the maximum Storage request or be renewable; otherwise a valid delete can outlive its lease.

### 8. Test evidence is useful but incomplete

The disposable PG17 tests cover transaction rollback, unique enqueue, composite owner FK, `SKIP LOCKED`, expired-lease reclaim and stale-token fencing. Pure tests cover path validation, retry classification and state transitions.

They do **not** validate:
- Supabase Auth roles, RLS, grants, SECURITY DEFINER ownership/search_path or RPC execute privileges;
- the actual `public.media_assets` schema or migration upgrade path;
- visibility across list/detail/download/project joins;
- real Supabase Storage DELETE behavior, timeout classes or permission failures;
- request-deletion API authorization;
- worker deployment, crash/restart, alerting or lease renewal.

No production or live staging Storage deletion has been performed.

## Required implementation sequence

1. Freeze a reviewed live-schema baseline and reconcile the app migration ledger before creating any migration. Do not replay the legacy migrations folder.
2. Choose one lifecycle source of truth and specify exact constraints, indexes, retention and backfill behavior.
3. Implement a new forward-only migration for a disposable Supabase staging project, with dedicated PG17 fixture tests and actual role/grant/RLS tests.
4. Implement an atomic owner-derived deletion-request RPC/route; no caller-supplied owner ID, bucket or object path.
5. Update list/detail/download and project/scene joins to share one visibility predicate; prove pending/dead-letter rows are invisible.
6. Implement a production-shaped repository using the reconciled canonical table/column names, hashed lease tokens, fencing generation, timestamps, safe error codes and audit records.
7. Implement a concrete Storage adapter with fixed private bucket, owner-path validation and bounded HTTP timeouts.
8. Add operator-action pause/alert behavior, bounded retries, lease renewal/timeout policy, kill switch and metrics.
9. Run two-user isolated staging acceptance: owner deletion, cross-owner denial, duplicate request, rollback, retry, 404 idempotency, permission failure, stale lease, restart recovery and read invisibility.
10. Only after those gates, prepare a separate production migration/worker release plan for explicit approval.

## Branch hygiene

The backend media API was transferred through PR #96 and the Media Library/Mini Cinema frontend through PR #98. The old PR #57 is no longer the canonical integration path. Its deletion-worker prototype remains historical source material only and must not be merged wholesale.

No migration, production database write, Storage deletion, RLS/grant change, Render worker, secret access, provider spend, or deployment was performed during this audit.
