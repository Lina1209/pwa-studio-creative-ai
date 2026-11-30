# Private Media Library API Contract
**Status:** design-only, isolated branch based on current `main` (2026-11-30). No runtime code, SQL migration, Supabase policy, Storage bucket, Render setting, or production data is changed by this document.

## Why this API is needed
The live `public.media_assets` table is a legacy schema with required `file_name` and nullable `file_type` / `storage_path`. The generator candidate code expects additional normalized fields that are not present in production. The frontend currently has no demonstrated CRUD API for media assets. Do not revoke authenticated write grants until every supported client has been migrated and tested against this API.

## Contract invariants
1. **Identity comes only from the verified bearer token.** Never accept `owner_id`, bucket, storage path, role, or signed URL as authority from the request body.
2. **Private by default.** Both existing buckets (`studio-media`, `studio-exports`) remain private. No public object URLs.
3. **One asset, one permission boundary.** A user can only list, inspect, update metadata for, download, or delete assets they own. A project association must also belong to the same owner.
4. **Server owns metadata.** Browser clients cannot write `media_assets` rows directly after a separately approved cutover. All row changes use the trusted backend/service role.
5. **Storage paths are server-generated.** Use `<verified-user-uuid>/<asset-uuid>/<safe-filename>`; reject traversal, encoded separators, absolute paths, dot segments, and client-supplied bucket/path values.
6. **Validate content, not just headers.** Enforce allowlisted MIME types, file size per media class, file signature/magic bytes, and actual media metadata. Never trust browser-provided MIME, dimensions, duration, or filename.
7. **Short-lived capabilities.** Upload and download tokens are bearer credentials. Keep their TTL short; never log them, place them in analytics, or persist them in public metadata.
8. **Safe errors and audit.** Return generic non-owner/not-found responses; do not reveal whether another user's asset exists. Log structured event IDs and safe metadata, never tokens or file contents.
9. **Idempotency and cleanup.** Upload completion and delete must be retry-safe. Failed or abandoned uploads need an expiry/cleanup process; deletion must not leave a publicly accessible object.
10. **Moderation and quota gates.** Check account status, upload quota, file limits, abuse rate limits, and moderation policy before accepting an asset into the visible library.

## Proposed endpoints
All endpoints require `Authorization: Bearer <Supabase access token>` except health checks. All responses use JSON and request IDs.

### `GET /api/media`
List only the authenticated user's assets.
- Query: `cursor` (opaque), `limit` (default 30, max 100), optional `kind`, `project_id`, `search`.
- Return: `items[]` with `id`, `file_name`, normalized `kind`, `mime_type`, `file_size_bytes`, `width`, `height`, `duration_seconds`, `project_id`, `created_at`, safe `metadata`; plus `next_cursor`.
- Do not return storage paths, bucket IDs, service-role data, or signed URLs in list responses.

### `POST /api/media/upload-intents`
Create a pending upload record and short-lived upload capability.
- Input: `file_name`, declared `mime_type`, `file_size_bytes`, optional `project_id`, optional `kind`, client-generated idempotency key.
- Server: validate auth/suspension/quota/rate limits; normalize safe filename; verify project ownership; select bucket by server policy; generate asset UUID and path; create an expiring intent bound to user, object path, MIME, max bytes, nonce, and idempotency key.
- Return: `asset_id`, `upload_url` or upload token, required headers, `expires_at`, max bytes. Do not expose service-role credentials.
- Do not insert a visible, completed media asset at this stage.

### `POST /api/media/{asset_id}/complete`
Finalize an upload.
- Input: upload intent token/nonce only where required; no owner or path fields.
- Server verifies the intent belongs to caller and is unexpired, checks the exact object at the server-generated path, validates actual size/content signature/MIME and media metadata, runs moderation/quota checks, and then atomically marks the asset complete.
- On failure, mark the intent failed/expired and enqueue safe object cleanup; do not expose it in the normal library.
- Idempotent: repeating a successful completion returns the same asset record.

### `GET /api/media/{asset_id}`
Return safe metadata for an asset owned by the caller. No storage path or token.

### `POST /api/media/{asset_id}/download`
Return a short-lived signed download URL (target TTL 30–60 seconds) only after owner check and policy check. For export assets, apply subscription/credit and export entitlement checks. Never persist or log the signed URL.

### `PATCH /api/media/{asset_id}`
Allow only explicitly safe metadata fields such as display name, description, tags, and project association. Revalidate project ownership. Reject attempts to alter owner, path, bucket, MIME, size, moderation status, or generation cost.

### `DELETE /api/media/{asset_id}`
Idempotent owner-only deletion. Mark asset pending deletion/tombstoned first, remove Storage object through trusted backend, then finalize metadata deletion or retain a minimal tombstone according to audit/retention policy. Retry failed storage cleanup via an outbox/worker; never claim deletion succeeded while object cleanup is pending.

## Storage adapter requirements
- Use a single backend adapter around Supabase Storage REST/API; keep service-role key exclusively server-side.
- Explicit connect/read/write timeouts and bounded retries; do not retry non-idempotent upload blindly.
- Enforce bucket allowlist and server-generated object keys.
- Upload-intent capabilities must be single-use where supported and expire quickly.
- Verify object existence, actual byte count, and content signature at completion. If Storage cannot provide trustworthy content metadata, stream through a bounded server-side verifier before publishing.
- Keep exports server-mediated; no broad client policy for `studio-exports`.

## Data model transition — not a migration
The existing `media_assets` columns remain canonical compatibility fields for now: `file_name`, `file_type`, `storage_path`, `owner_id`, `project_id`, `metadata`, `created_at`. New normalized fields (`kind`, `bucket_id`, `object_path`, `mime_type`, size/dimensions/duration, job link) are **not live today** and must not be assumed present until an additive schema change is separately reviewed against a disposable clone of the live database.
- Preserve both old and new fields during a gradual transition.
- Never use `CREATE TABLE IF NOT EXISTS` as a substitute for altering the existing live table.
- Avoid duplicate parallel asset tables.
- Add same-owner project relation enforcement before relying on asset/project associations.
- Keep `generation_jobs` and all financial state server-managed; clients must not write job state or actual costs.

## Frontend cutover order
1. Implement backend list/get and tests first; frontend remains unchanged.
2. Implement upload-intent + complete flow with mocked Storage adapter and content validation tests.
3. Implement signed download, metadata patch, and delete with owner-isolation tests.
4. Migrate every media-library and generator UI call site to `/api/media`; search for any direct Supabase writes and verify no legacy path remains.
5. Add telemetry that excludes tokens/paths and verifies owner-scoped access.
6. Only after deployed API is verified in a staging environment and every client is migrated, prepare a separate permission migration to remove browser INSERT/UPDATE/DELETE on `media_assets`. This requires explicit production approval.
7. Deploy only after staging acceptance and rollback plan.

## Required automated acceptance tests
- Missing, expired, malformed, wrong-role, oversized, or invalid-subject JWT is rejected before Storage access.
- User A cannot list/read/download/patch/delete User B's asset, even with guessed UUID.
- Client cannot choose another owner, bucket, path, or project.
- Project association from another owner is rejected.
- Path traversal, encoded traversal, null bytes, and malformed Unicode filenames are rejected or safely normalized.
- Declared MIME mismatch, invalid magic bytes, oversized body, zero-byte file, and disallowed media type are rejected.
- Upload-intent replay and completion replay are safe and deterministic.
- Expired/abandoned upload is not visible and is cleaned up.
- Download URL expires quickly and is never returned by list/get.
- Delete retries are safe; Storage cleanup failure leaves a retryable tombstone.
- Authenticated direct table writes remain untouched until the approved cutover; after cutover they fail while owner-scoped SELECT still works and service role retains backend access.
- Logs and errors contain no bearer token, signed URL, service key, or private object path.

## Explicit non-goals for this phase
No production migration, no RLS/grant change, no bucket visibility change, no direct upload rollout, no provider generation calls, no credit/payment logic, no Render deployment, and no merging this branch. This document is a reviewable contract only.
