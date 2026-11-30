# PWA Studio — generator/media compatibility implementation checklist
Date: 2026-11-30
Status: design review only; do not apply to production.

## Additional blocker discovered

The existing live `media_assets.file_name` column is `NOT NULL` and has no default. The candidate image/video/music/speech services insert new media rows with `kind`, `bucket_id`, `object_path`, `mime_type`, and `file_size_bytes`, but omit `file_name`. Therefore, even if the missing generator columns were added, those inserts would still fail with a not-null violation unless the services are adapted or a carefully reviewed database compatibility mechanism is added.

The candidate services also do not consistently populate the legacy `file_type` and `storage_path` fields. The preferred fix is to keep the legacy columns as the canonical compatibility surface and have the service populate both old and new fields during the transition:
- `file_name`: safe basename derived from the generated object path.
- `file_type`: validated MIME type.
- `storage_path`: private object path.
- `bucket_id`: fixed server-side value `studio-media`.
- `object_path`: same private object path.
- `kind`: normalized media kind.
- `mime_type`: validated MIME type.
- `file_size_bytes`: measured byte length, never client-supplied.
- `generation_job_id`: the persisted job ID.

Do not use a client-provided file name, object path, owner ID, MIME type, or byte count as trusted server values.

## Recommended compatibility strategy

1. Preserve all existing `media_assets` columns and current owner-only RLS.
2. Add generator metadata columns additively only after canonical migration ordering is established.
3. Add a foreign key from `generation_job_id` to `generation_jobs(id)`.
4. Add a check that a non-null object path is owner-prefixed and uses the expected private bucket.
5. Keep actual Storage object policies as the enforcement point for client object access.
6. Keep export bucket access server-mediated until the signed URL authorization flow has been verified.
7. Change each generator service to write both legacy and new columns, then run mocked tests for image, video, music, and speech.
8. Add contract tests that exercise PostgREST inserts against the exact live schema shape (using a disposable test database, not production).
9. Only after the compatibility migration and service tests pass, open a code PR that is separate from the migration PR.

## Required failure tests

- Insert without `file_name` must fail in the current live schema; the corrected service payload must pass in a disposable test DB.
- A path whose first folder is not the authenticated owner must be rejected.
- A bucket other than `studio-media` must be rejected for generated private media.
- A signed URL request for another owner's object must be denied.
- A failed provider call must not leave a completed asset row or orphaned object.
- A duplicate retry with the same quote must not create a second billable job.
- A request without an explicit confirmed quote must not call a paid provider.
- Concurrent reservations must not overspend a wallet.

## No production changes

This checklist records source/schema incompatibilities only. No code, database, Storage, secrets, provider settings, or deployment were changed.
