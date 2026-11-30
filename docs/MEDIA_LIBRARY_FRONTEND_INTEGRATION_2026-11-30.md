# Media Library frontend integration notes — 2026-11-30

## Implemented in the PR branch

The former empty Media Library placeholder has been replaced with an authenticated UI:
- list current user's assets from `GET /api/media`;
- upload a selected file with multipart `POST /api/media/upload`;
- download an owned asset through `POST /api/media/{asset_id}/download`;
- filter visible assets by image, video and audio MIME category;
- paginate in batches of 30;
- show safe filename, MIME type, size and created date;
- display a guest sign-in prompt rather than exposing any private assets.

The browser sends only the user's Supabase access token to the backend. It does not receive a service-role key, Storage path or signed URL. Upload uses `FormData` and leaves the multipart content-type boundary to the browser.

The UI has responsive styles for mobile screens. A Node syntax-check step was added to the private media API workflow.

## Deliberate limitations

- This is a first functional library integration, not a full asset-management suite.
- No delete/rename/metadata-edit action is exposed.
- No image/video inline preview or playback yet; files can be downloaded.
- No bulk upload, resumable upload, drag-and-drop, search, sort controls or folder management.
- The API currently lists media rows from `public.media_assets`; it does not yet merge generated outputs or project-local media references from other tables.
- Guest files are not uploaded to the cloud.
- The upload route's 50 MiB cap and MIME/signature checks remain the backend enforcement boundary.

## Required next validation

1. Confirm Node syntax check and all API tests pass on the latest commit.
2. Add browser-level tests for guest state, upload, filters, pagination and download.
3. Validate multipart upload and PostgREST filters against a disposable Supabase project.
4. Integrate generated outputs and project/scene references only after their schemas and ownership rules are reconciled.
5. Do not deploy or apply production changes without explicit approval.

No production deployment, database change, Storage mutation, secret change or user-file operation was performed.
