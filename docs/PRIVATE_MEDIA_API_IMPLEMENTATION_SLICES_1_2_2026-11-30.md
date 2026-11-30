# Private Media API — implementation slices 1 and 2
Date: 2026-11-30
Branch: `feature/private-media-read-api-2026-11-30`
Base: current `main` at branch creation.

## Delivered
### Read-only metadata
- `GET /api/media?limit=30&offset=0`: authenticated owner-scoped listing.
- `GET /api/media/{asset_id}`: authenticated owner-scoped single-item metadata read.
- Owner UUID comes only from the verified JWT; explicit PostgREST owner filter is applied.
- Only confirmed legacy columns are selected.
- Private path/URL/token/bucket metadata is recursively redacted.
- Bounded pagination and generic upstream errors.

### Private upload
- `POST /api/media/upload` accepts multipart file and optional `project_id`.
- Upload is streamed to the existing private `studio-media` bucket in 1 MiB chunks.
- Server-generated object path begins with verified owner UUID; original filename is display-only and sanitized.
- MIME allowlist matches the actual live bucket's allowlist.
- File magic-byte checks reject common MIME spoofing.
- Size is capped at 50 MiB, aligned with the Supabase Free-plan global upload ceiling; the bucket's own per-file limit is 100 MiB.
- Optional project association is checked against both project UUID and verified owner before upload.
- Metadata row uses only known legacy columns and marks `moderation_status=pending`.
- If metadata insertion fails after Storage upload, service attempts compensating object deletion; failed compensation is logged without leaking path/credentials.
- Service-role key remains server-only; explicit owner checks are applied because service-role requests bypass RLS.

## Validation
- Dedicated CI: compile backend + 13 unit tests, all passed on the latest tested code commit.
- Route-level tests confirm missing bearer session is rejected, client-supplied owner IDs are ignored, and upload/download calls use the authenticated owner.
- Service tests cover streaming, size/type checks, metadata persistence, private path construction, redaction and compensating delete.
- Kati workflow: passed on the previous implementation head; the media workflow passed on the latest test commit.
- CI validates mocked HTTPX behavior and route wiring; it does not prove a real Storage upload or PostgREST insert against staging.

### Private download
- `POST /api/media/{asset_id}/download` streams the owned file through the backend; it does not issue or expose a signed Storage URL.
- Metadata lookup explicitly filters by both verified asset UUID and owner UUID, and retrieves `storage_path` only internally.
- Storage path must be relative and begin with the verified owner UUID; traversal and backslash paths are rejected.
- Upstream object is checked before response headers are sent; download response uses attachment disposition, `nosniff`, `no-store`, and `no-referrer`.
- MIME response header is constrained to a conservative syntax; filename has safe ASCII fallback and UTF-8 encoded form.
- Unit tests cover owner scoping, path validation, private authenticated object URL, streaming cleanup, cache headers, and missing assets.

## Still not delivered
- Delete/update, quotas/rate limits, malware scanning, full image/audio/video moderation, resumable uploads, and frontend integration.
- Uploads remain private and are marked pending moderation; no publishing workflow is enabled.
- No SQL migration, RLS/grant change, bucket change, production data write, Render environment change, deployment, or merge.
- Existing authenticated browser write permissions to `media_assets` remain unchanged until a separately reviewed client cutover.

## Important safety limits
- Supabase signed upload URLs are intentionally not used here: they are bearer credentials valid for two hours and cannot be revoked individually. Uploads pass through the backend so size and content checks run before Storage writes.
- Free-plan global file size ceiling is 50 MiB according to current Supabase documentation. If plan/global limits change later, adjust only after checking the actual project settings.
- Signature checks are a first validation layer, not antivirus or deep media moderation. Do not make these assets public until moderation and publishing controls exist.
- Before release: add route-level auth tests, staging Storage roundtrip, verify rollback/orphan cleanup, add per-user quotas/rate limiting, and confirm no other client path bypasses the backend.
