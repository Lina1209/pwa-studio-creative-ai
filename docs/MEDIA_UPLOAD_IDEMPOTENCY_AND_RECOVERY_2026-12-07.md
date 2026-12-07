# Durable media-upload idempotency and recovery

## Request contract

POST /api/media/upload accepts an optional Idempotency-Key header. Clients should generate a fresh random key (UUID is suitable) once per logical upload and reuse that exact key for retries of the same file. The key is scoped to the authenticated owner.

The server fingerprints the exact immutable upload snapshot using SHA-256 over the declared media type, project ID, and bytes. Reusing a key with different content returns HTTP 409. A completed retry returns the original media asset. An operation still being processed or awaiting recovery returns HTTP 409; it never starts a second Storage POST.

The header remains optional for compatibility with older clients. When omitted, the backend generates a key for that single request, so callers do not get cross-request retry deduplication until the frontend sends and reuses a key.

## State machine

- uploading: reservation committed before Storage is called.
- reconcile_required: Storage or metadata outcome was ambiguous; no blind retry or destructive delete is performed.
- completed: the media asset metadata row is committed and linked to the operation.
- failed: recovery confirmed that the generated Storage object does not exist.

The ledger stores only a generated object path and safe metadata; it does not store file bytes, provider secrets, auth tokens, or signed URLs. It is private to the backend service role. A unique constraint on (owner_id, idempotency_key) plus a transaction-scoped advisory lock serializes competing requests for the same key.

## Recovery worker

Run python -m scripts.reconcile_media_uploads from the backend directory on a trusted server with the server-only Supabase environment variables. Schedule it periodically (for example, every 5–10 minutes) using a private Render Cron Job or another trusted scheduler. No scheduler has been created or enabled by this change.

The worker claims stale rows using FOR UPDATE SKIP LOCKED and expiring leases. It first looks for an existing metadata row. If none exists, it checks the exact generated object path with Storage HEAD. A confirmed object is registered in media_assets; a confirmed 404 is marked failed. Transient errors leave the lease to expire for a later pass. The worker never deletes objects and never repeats Storage POST.

## Rollout requirements

1. Review and apply migration 0026 only after its disposable PostgreSQL CI passes and earlier dependent migrations are approved.
2. Deploy backend code only after the migration is present.
3. Update frontend upload code to create one UUID per logical upload and send it as Idempotency-Key; reuse it only for retries of that same file.
4. Configure a private scheduled worker with the same server-only Supabase URL and service key.
5. Monitor counts of uploading, reconcile_required, completed, and failed; alert on old unresolved rows.

This PR does not apply migrations to the live Supabase project, alter Storage objects, change Render configuration, or create a Cron Job.
