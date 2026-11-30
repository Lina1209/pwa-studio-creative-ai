# Proposed private-media deletion schema migration — review draft

**Status: DESIGN ONLY — NOT AN EXECUTABLE MIGRATION.**
This file is intentionally stored under `docs/`, not `supabase/migrations/`.
Do not paste or run it in the production Supabase SQL editor.

## Confirmed starting point

The audited live `public.media_assets` table has:
- `id uuid PRIMARY KEY`
- `owner_id uuid NOT NULL`
- `project_id uuid NULL`
- `file_name text NOT NULL`
- `file_type text NULL`
- `storage_path text NULL`
- `metadata jsonb NOT NULL DEFAULT '{}'`
- `created_at timestamptz NOT NULL`

It does not currently have deletion state, `character_id`, a deletion lifecycle table, or a durable deletion outbox. Existing RLS is owner-scoped, but authenticated clients have direct table write grants. The existing media API must be updated to hide deletion-pending assets before any activation.

## Target behavior

1. The owner requests deletion through an authenticated backend/RPC path.
2. In one database transaction, the asset is hidden from all normal listing/detail/download paths, and exactly one lifecycle + outbox event is created.
3. A separately deployed worker claims events with `FOR UPDATE SKIP LOCKED`, a lease token, expiry and monotonically increasing generation.
4. The worker validates owner/path and deletes only from fixed bucket `studio-media`.
5. A fenced finalization transaction updates outbox + lifecycle together.
6. A missing object (404) is idempotent success. Transient failures retry with bounded jitter. Permission failures require operator action; permanent failures dead-letter. An asset stays hidden after a failure.

## Proposed database objects

- Add `deletion_status` to `public.media_assets`: `active | pending | completed | dead_letter`, default `active`.
- Add a composite unique key on `public.media_assets(id, owner_id)` to support ownership-preserving foreign keys.
- Add `public.media_asset_deletion_lifecycle`: one row per asset, owner-bound, with `pending_storage_delete | completed | dead_letter`, requested/completed timestamps and safe error code.
- Add `public.media_asset_deletion_outbox`: one row per asset, owner-bound, with `pending | processing | retry | completed | dead_letter`, attempt count, available time, lease token, lease expiry, lease generation, safe error code and timestamps.
- Add an index supporting eligible pending/retry and expired-processing claims.
- Enable RLS on both new tables and grant no direct access to `anon` or `authenticated`. Worker access must be server-only; verify exact grants and service-role behavior in a disposable Supabase-compatible environment.
- Provide a narrowly scoped authenticated deletion-request function that derives owner from `auth.uid()`, locks the owned asset, idempotently marks it hidden, and inserts lifecycle/outbox rows in the same transaction. It must not accept owner ID, bucket, or object path from the caller.
- Revoke function execution from `PUBLIC` and `anon`; grant only to `authenticated`. Verify function owner, SECURITY DEFINER search_path, and privilege boundaries before use.

## Important integration requirements

- The API list, detail, download, and any project/media join must exclude assets whose deletion status is not `active`.
- The upload flow must not create an asset already in deletion state.
- Existing browser direct writes must be assessed and migrated before introducing new grants or policies; do not revoke current write grants as part of this draft.
- Do not use signed URLs as persistent references. Never log Storage credentials, signed URLs, raw object paths, or provider response bodies.
- Ensure the media record and queue event are created/updated atomically. Do not use a database trigger that performs network I/O.
- The worker must have a kill switch, bounded concurrency, bounded request timeouts, readiness checks, safe metrics and an operator alert for 401/403.
- Do not physically delete the `media_assets` row until retention, audit and support requirements are settled. A completed lifecycle may retain a tombstone.

## Open questions requiring evidence before a real migration

1. Confirm whether `storage_path` can ever be null or refer to buckets other than `studio-media`; those rows must not enter this worker.
2. Confirm all current API and frontend media read paths, including project details and exports, so pending assets cannot leak.
3. Confirm Supabase role grants, function ownership and RLS behavior on a disposable project.
4. Decide whether the user's deletion request should be immediately irreversible or include a short undo window. Current design assumes immediate hiding and queued physical deletion.
5. Decide retention duration for completed/dead-letter tombstones and audit events.

## Mandatory release gates

- Implement actual SQL in a separate migration only after review against a fresh live-schema dump.
- Test migration up/down behavior and owner-isolation cases in disposable PostgreSQL and Supabase-compatible environments.
- Test that one owner cannot enqueue another owner's asset, even by guessing its UUID.
- Test that normal list/detail/download endpoints never reveal pending/dead-letter assets.
- Test transaction rollback, duplicate request idempotency, concurrent claims, stale lease fencing, retry exhaustion, and worker crash recovery.
- Obtain explicit user approval before applying any migration, changing production privileges, setting worker secrets, deploying a worker, or activating deletion.

This draft changes no database, storage bucket, user asset, Render service, environment variable or secret.
