# PWA Studio — Media Library Server API Contract
Date: 2026-11-30
Status: design/audit only; not implemented and not deployed.

## Evidence from current main
- `backend/app/main.py` registers health, auth, moderation/reports, notifications, community profiles, direct messages/blocks, AI chat, and prompt endpoints.
- It does not register media-library, asset upload, asset download, signed-URL, character CRUD, scene CRUD, or voice-profile CRUD routes.
- Current frontend path audit found no direct Supabase `.from(...)` calls for `media_assets`; Mini Cinema stores structured project snapshots in localStorage and syncs through `projects`.
- Live `media_assets` has the legacy contract: `id, owner_id, project_id, file_name, file_type, storage_path, metadata, created_at`. Normalized generator fields are not live.
- `studio-media` and `studio-exports` are private Storage buckets. Export access is server-mediated; signed URLs are bearer credentials until expiry.

## Proposed API surface (not yet implemented)
- `GET /api/media`: authenticated; cursor pagination; returns only caller-owned metadata; never returns raw storage credentials or signed URLs by default.
- `POST /api/media/uploads`: authenticated; create short-lived upload intent after validating project ownership, declared MIME, extension, byte limit, quota, and content-safety state. Return a narrowly scoped, short-lived upload target only after the Storage adapter is implemented.
- `POST /api/media/uploads/{upload_id}/complete`: authenticated; verify object exists in the expected private bucket/path, actual byte count, magic-byte MIME, checksum where available, and ownership before inserting metadata.
- `GET /api/media/{asset_id}`: authenticated; owner check; metadata only.
- `POST /api/media/{asset_id}/download`: authenticated; owner and policy check; issue a short-lived signed URL or stream through backend. Do not log URL/token.
- `DELETE /api/media/{asset_id}`: authenticated; owner check; soft-delete/tombstone first; asynchronous object deletion with retry and audit record. Never accept a client-supplied bucket/path as authority.
- `PATCH /api/media/{asset_id}`: authenticated; allowlist metadata-only fields; project reassignment must verify project owner and asset owner; no arbitrary storage path changes.

## Required security invariants
1. Identity comes only from verified Supabase JWT; ignore owner_id supplied in body/query.
2. Every asset query filters by authenticated owner UUID; every project link is checked against the same owner.
3. Private buckets remain private. No public object URLs.
4. Upload intents bind user, asset ID, bucket, normalized object path, MIME, max bytes, expiry, and one-time nonce.
5. Verify actual content server-side; declared Content-Type is not trusted. Reject path traversal, encoded separators, unexpected prefixes, double extensions, and MIME/signature mismatch.
6. Enforce per-user request rate, upload byte caps, quotas, and moderation state before issuing upload intents.
7. Use short-lived signed URLs; never store them in database metadata, analytics, logs, notifications, referrers, or persistent browser storage.
8. Do not delete Storage objects before metadata/tombstone state is committed; use retryable outbox/job semantics for cleanup.
9. Service-role key stays server-only. Authenticated browser role receives SELECT-only access to `media_assets` after dependent clients are migrated and verified; server service role owns mutations.
10. Generic client errors; detailed diagnostics only in redacted server logs. Audit upload, completion, download, metadata update, and delete events.

## Data model / migration prerequisites
- Do not apply the draft compatibility SQL to hosted Supabase.
- Reconcile actual migration provenance and dependent clients first.
- Add normalized columns and generation-job relation only via a reviewed additive, transactional migration tested against a disposable clone of live schema.
- Existing legacy columns and rows must remain intact.
- Confirm service-role grants, RLS policies, Storage policies, indexes, and rollback/recovery before production approval.
- A database transaction cannot atomically commit a Storage object operation. Use upload intents and an outbox/reconciliation process.

## Acceptance tests before implementation can be called complete
- User A cannot list, read, download, update, or delete User B's asset, even by guessing UUID.
- User A cannot attach an asset to User B's project.
- Authenticated client cannot INSERT/UPDATE/DELETE media metadata directly.
- Service role can create and mutate metadata only after verifying the Storage object and owner.
- Expired/replayed upload intents fail.
- MIME spoofing, oversized body, traversal path, wrong bucket, missing object, and duplicate completion fail safely.
- Failed Storage deletion is retried without exposing the asset to the wrong owner.
- Signed URL never appears in logs, analytics, public API metadata, or long-lived browser storage.
- Regression test covers existing legacy asset rows and project links.

## Delivery boundary
This document is a contract, not an implementation. No live schema, Storage, Render, secrets, provider calls, production data, or deployment was changed. Image generation remains unavailable until quote/credit reservation, outbox, a separately deployed worker, provider adapter, and private Storage adapter are independently tested.
