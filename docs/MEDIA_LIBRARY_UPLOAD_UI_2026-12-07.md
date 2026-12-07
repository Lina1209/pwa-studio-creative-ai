# Private media library upload UI — 2026-12-07

## Scope

This change adds a signed-in user interface for uploading private image, video, and audio files to the existing `POST /api/media/upload` endpoint.

- Uses multipart `FormData` with the field name `file`.
- Sends the authenticated Supabase access token as a Bearer token.
- Creates one `Idempotency-Key` per selected file and retains that key in the in-page pending queue for retries after network errors, timeouts, and server errors.
- Uses `XMLHttpRequest` upload progress events.
- Performs client-side MIME and 50 MiB size checks; the backend remains authoritative.
- Refreshes the owner-scoped `GET /api/media` metadata list after successful uploads.
- Renders filenames and safe metadata with DOM text nodes; it does not render untrusted HTML or expose Storage paths or service-role credentials.

## Supported client-side MIME types

Images: JPEG, PNG, WebP, GIF.
Video: MP4, WebM, QuickTime/MOV.
Audio: MPEG/MP3, MP4/M4A, WAV, OGG, WebM.

The backend validates file signatures and enforces its own allowlist and 50 MiB limit. A browser-reported MIME type is not trusted by the backend.

## Retry behavior

A pending file retains its idempotency key while the page remains open. A retry button reuses the same key, allowing the backend operation record to return an existing completed result or report an in-progress/conflict state without blindly creating another Storage object.

Pending file objects and keys are held in memory only. A page reload clears the local retry queue; durable recovery of server-side ambiguous uploads remains the responsibility of PR #208's recovery worker.

## Privacy and current limitations

- Uploads require an authenticated account.
- The UI does not use the service-role key and does not create public Storage URLs.
- The list endpoint returns safe metadata only. Preview uses the authenticated owner-scoped `GET /api/media/assets/{asset_id}/content` proxy; download uses the authenticated owner-scoped `POST /api/media/{asset_id}/download` proxy. Both stream through the backend and do not expose Storage paths, signed URLs, or public URLs.
- Preview blobs are held as temporary browser object URLs and revoked when the preview is closed or replaced. Download uses a temporary object URL revoked after the browser receives the file.
- Delete, sharing, and public gallery controls are intentionally not included.
- The separate audio/video local-preview controls remain local to the browser and are not silently uploaded.
- The reconciliation CLI is not scheduled by this change. No Render Cron Job, migration, deployment, or production setting is changed.

## Manual verification checklist

1. Sign in and open **Медиатека**.
2. Upload one valid image, one audio file, and one video file under 50 MiB.
3. Confirm progress appears and successful files appear in the private metadata list.
4. Select an unsupported MIME type or a file larger than 50 MiB; confirm it is rejected before network submission.
5. Simulate a network failure or timeout and use **Повторить**; confirm the retry uses the same in-memory idempotency key.
6. Sign out and confirm uploads and the private list require authentication.
7. Open each supported media type with **Просмотр** and confirm content loads through the authenticated backend proxy.
8. Download an owned file with **Скачать** and confirm the browser receives the original filename.
9. Try an asset ID belonging to another account; preview and download must return not found.
10. Confirm no public or signed Storage URL is exposed in the page.
11. Confirm local audio/video preview still states that files stay in the browser.

This PR is intentionally based on the Draft idempotency backend PR and must not be merged independently of its dependency chain.
