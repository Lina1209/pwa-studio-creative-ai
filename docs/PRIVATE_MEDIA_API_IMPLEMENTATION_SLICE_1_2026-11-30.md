# Private Media API — implementation slice 1
Date: 2026-11-30
Branch: `feature/private-media-read-api-2026-11-30`
Base: current `main` at branch creation.

## Delivered in this branch
- `GET /api/media?limit=30&offset=0`: authenticated owner-scoped listing.
- `GET /api/media/{asset_id}`: authenticated owner-scoped single-item metadata read.
- Backend derives owner UUID from the verified `StudioUser`; request parameters cannot choose owner.
- Uses only columns confirmed in the live legacy table: `id, project_id, file_name, file_type, created_at, metadata`.
- Explicit PostgREST `owner_id=eq.<verified UUID>` filter even though service-role access bypasses RLS.
- No `storage_path`, bucket, signed URL, or private credential metadata returned; nested metadata keys containing path/url/token/bucket/secret/service-role/access-key are stripped.
- Fixed timeout, generic upstream errors, bounded page size (1–100), bounded offset (0–10000).
- Tests cover owner filter, redaction, missing/not-owned asset response, invalid owner rejection, and missing server credentials.
- Dedicated CI workflow installs only the minimal test dependencies, compiles backend and runs unittest suite.

## Not delivered / not enabled
- No upload, upload intent, completion, Storage read/write, signed download URL, metadata mutation, delete, background cleanup, or moderation of uploaded bytes.
- No schema migration, RLS/grant change, bucket change, frontend integration, production call, Render deployment, or merge.
- Authenticated browser writes to `media_assets` remain unchanged in production until a separately approved full client cutover.

## Review notes
- The live table is still the legacy schema. Do not select normalized columns such as `kind`, `bucket_id`, `object_path`, `mime_type`, `file_size_bytes`, or `generation_job_id`; they are not established in production.
- The backend's service-role key is used only server-side and never returned. Legacy JWT service-role keys use Authorization Bearer; new `sb_secret_*` keys are sent in the apikey header only.
- The media suspension check currently checks platform-wide restrictions and the media scope label; no new suspension enum or schema value is introduced.
- Before frontend adoption, add route-level auth tests, verify Supabase REST behavior with a disposable project/clone, and run staging acceptance. The current unit tests mock HTTPX and do not prove live Supabase behavior.
