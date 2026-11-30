# Private media read-path audit — 2026-11-30

## Scope and evidence

Reviewed the current branch's:
- `backend/app/main.py` media routes;
- `backend/app/services/media_service.py`;
- `backend/app/services/media_download_service.py`;
- `backend/app/services/media_upload_service.py`;
- root `app.js` and `index.html`.

## Current routes

- `GET /api/media`: authenticated owner-scoped list.
- `GET /api/media/{asset_id}`: authenticated owner-scoped metadata.
- `POST /api/media/upload`: authenticated upload proxy.
- `POST /api/media/{asset_id}/download`: authenticated server-proxied download.

The list/detail services select only confirmed legacy media columns and redact internal storage metadata. Download does a separate owner-filtered lookup, then streams from the fixed private `studio-media` bucket. These paths do not return signed Storage URLs.

## Deletion-pending visibility guard added in this branch

List, detail and download metadata lookups now include the same PostgREST visibility predicate:

`or=(metadata->>deletion_status.is.null,metadata->>deletion_status.eq.active)`

Consequences:
- Existing legacy rows with no `metadata.deletion_status` remain visible.
- Rows marked with any non-active status (including `pending_storage_delete`, `completed`, or `dead_letter`) are excluded from normal reads.
- The internal `deletion_status` and related lifecycle keys are removed from public metadata.
- The same predicate is used for downloads, so a caller cannot bypass hiding by calling the download endpoint directly.

The guard is forward-compatible only. It does not itself mark an asset pending deletion, and no user-facing deletion request route is enabled. That must wait for the reviewed persistent lifecycle/outbox schema and atomic request function.

## Frontend integration finding

The current root `index.html` describes the Media Library but still renders an empty placeholder. Root `app.js` has navigation labels for the library but contains no call to `/api/media`, no media list/detail/download UI, and no upload integration.

Therefore:
- the backend API exists as a protected building block;
- the current visible Media Library is not yet connected to it;
- this audit did not claim the user-facing library is complete;
- project cards/scenes are not yet proven to consume the new media API.

## Release gates

Before enabling user-facing deletion:
1. Complete the Media Library frontend integration against these endpoints.
2. Route every project/scene/character media read through a visibility-aware server path; audit any remaining direct Storage access.
3. Add a transactional deletion-request operation that sets the pending marker and enqueues exactly one event atomically.
4. Add route-level tests proving pending assets return 404 from detail and download and are absent from list.
5. Validate the PostgREST JSON filter against a disposable Supabase-compatible project.
6. Do not activate or apply schema changes in production without explicit approval.

No production database, Storage object, Render service, secret, or deployment was changed during this audit.
