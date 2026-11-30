# Private media tombstone + outbox transaction contract
Date: 2026-11-30
Status: design contract only — NOT executable SQL, NOT a migration
Scope: future disposable staging database only, after schema provenance is reconciled.

## Why this exists
The live `media_assets` table has no deletion lifecycle columns or outbox table. A delete endpoint cannot safely mark rows hidden and enqueue cleanup using the current schema. This contract defines the atomic boundary without changing production.

## Proposed logical records
### media_asset_lifecycle
- `asset_id uuid PRIMARY KEY` — FK to media_assets(id), restrictive deletion behavior.
- `owner_id uuid NOT NULL` — immutable owner copied from the asset at request time.
- `state text NOT NULL` — pending_storage_delete | completed | dead_letter.
- `requested_at timestamptz NOT NULL`.
- `completed_at timestamptz NULL`.
- `lifecycle_version bigint NOT NULL DEFAULT 1`.
- `last_error_code text NULL` — allowlisted code only, never raw provider response.
- Unique pair `(asset_id, owner_id)`; a trigger or trusted function must prevent owner changes.

### media_deletion_outbox
- `id uuid PRIMARY KEY`.
- `asset_id uuid NOT NULL`.
- `owner_id uuid NOT NULL`.
- `lifecycle_version bigint NOT NULL`.
- `event_key text NOT NULL UNIQUE` — deterministic asset/version key.
- `state text NOT NULL` — pending | processing | retry | completed | dead_letter.
- `attempt_count integer NOT NULL DEFAULT 0 CHECK (attempt_count >= 0)`.
- `available_at timestamptz NOT NULL DEFAULT now()`.
- `lease_token_hash text NULL`, `lease_expires_at timestamptz NULL`.
- `created_at timestamptz NOT NULL DEFAULT now()`, `completed_at timestamptz NULL`.
- `last_error_code text NULL` — allowlisted code only.
- Unique `(asset_id, lifecycle_version)`.
- FK to lifecycle record; no client grants.

The asset's object path remains in the existing private metadata row and is read only by trusted server/worker code. Never copy the raw path into logs or user-visible outbox fields.

## RPC: request_media_deletion
Signature concept: `request_media_deletion(p_owner_id uuid, p_asset_id uuid, p_request_key uuid)`.
Execution must be SECURITY DEFINER with a fixed safe search_path, owned by a tightly controlled role, and EXECUTE granted only to service_role. The API passes owner_id only after JWT verification; the RPC still verifies the owner matches media_assets.owner_id.

One transaction:
1. SELECT media_assets row WHERE id=p_asset_id AND owner_id=p_owner_id FOR UPDATE.
2. If absent, return generic not_found (do not disclose another owner's existence).
3. INSERT lifecycle row pending_storage_delete ON CONFLICT(asset_id) DO NOTHING.
4. If existing lifecycle is completed, return completed; if pending/dead_letter, return current state without duplicating a live event unless an explicit audited retry was requested.
5. INSERT one outbox row keyed by asset_id + lifecycle_version ON CONFLICT DO NOTHING.
6. Commit and return only asset ID + lifecycle state + request correlation ID.

The read API must exclude any asset with a lifecycle row not in a user-visible restored state. For this first version, no restore state exists: all lifecycle rows hide the asset immediately. Listing, metadata get, and download must share the same predicate. Storage is not called inside this RPC.

## RPC: claim_media_deletion_batch
Signature concept: `claim_media_deletion_batch(p_worker_id text, p_limit int, p_lease_seconds int)`.
- Validate p_limit is in [1,10] and lease seconds in a reviewed bounded range.
- In one short transaction select eligible pending/retry rows or expired processing leases ordered by available_at, using FOR UPDATE SKIP LOCKED.
- Generate a fresh random lease token per row, store only a cryptographic hash, set processing/lease expiry, increment attempts, return token once to worker over the authenticated service channel plus asset_id and owner_id.
- Do not return path, filename, or bucket from outbox. Worker loads path from the owner-bound asset row after claim.
- Commit before Storage network I/O.

## RPC: finalize_media_deletion
Signature concept: `finalize_media_deletion(p_event_id uuid, p_lease_token text, p_result_code text, p_next_attempt_at timestamptz)`.
- Compare token hash in constant time inside trusted code or use a database hash primitive with a fixed algorithm.
- Require matching event ID, processing state, unexpired lease, and valid token hash.
- Success result (Storage 200/204/404): atomically mark outbox completed and lifecycle completed; set completed_at; append a minimal admin audit event.
- Transient result: set retry and available_at; clear lease.
- Permanent invalid path/4xx or max attempts: set dead_letter and lifecycle dead_letter; keep asset hidden.
- 401/403: mark operator_action/dead_letter or pause the queue with alerting; never rapid retry.
- Stale lease holders cannot finalize. If Storage deletion happened but DB finalization failed, another worker repeats DELETE; 404 is success.

## Authorization and grants
- Revoke all anon/authenticated access to lifecycle/outbox tables.
- No browser can insert, update, delete, claim, finalize, or set deletion status.
- Only API service role can call request RPC; only worker service role can claim/finalize.
- Use separate worker credential if infrastructure supports it; never ship service role to browser.
- Add audit record on request and terminal completion/dead-letter, with actor ID and correlation ID but no raw path or file contents.

## Required SQL and integration tests before any staging rollout
1. Owner can request deletion; other owner gets same generic not_found.
2. Concurrent duplicate requests produce one lifecycle row and one active outbox event.
3. Asset and outbox row commit together or neither commits.
4. DB exception after lifecycle insert rolls back both rows.
5. Pending lifecycle hides asset from list/get/download immediately.
6. Client role cannot select lifecycle/outbox or execute RPCs.
7. Authenticated role cannot mutate lifecycle/outbox.
8. Two simultaneous workers cannot hold valid leases for the same event.
9. Expired lease can be reclaimed; old token cannot finalize.
10. Invalid path never reaches Storage adapter.
11. Storage 404 finalizes successfully.
12. Storage delete success followed by DB failure recovers through repeat DELETE + 404.
13. Retry scheduling respects max attempts and backoff.
14. Dead-letter leaves asset hidden and creates sanitized audit record.
15. Repeated delete request after completion returns completed without a new event.

## Staging rollout order
1. Export and review current schema baseline in a disposable Supabase staging project; do not clone production content or secrets.
2. Reconcile the migration ledger and current media_assets schema. Existing migration history is incomplete/ambiguous; never replay the current migrations folder blindly.
3. Write a new forward-only migration against the staging baseline only.
4. Add SQL integration tests using PostgreSQL 17 and the actual Supabase roles/grants.
5. Implement API request route and shared read predicate.
6. Implement separately deployed worker, lease renewal, metrics, alerting, and bounded concurrency.
7. Test real private staging Storage failure modes.
8. Only after staging acceptance, present a separate production migration/release plan for explicit approval.

## Explicitly not implemented
No lifecycle tables, SQL functions, migrations, API delete route, worker, scheduler, alerting, or production changes are created by this document.
