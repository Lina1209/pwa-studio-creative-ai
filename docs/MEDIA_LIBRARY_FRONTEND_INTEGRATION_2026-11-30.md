# Media Library frontend integration notes — 2026-11-30

## Implemented in the PR branch

The former empty Media Library placeholder has been replaced with an authenticated UI:
- list current user's assets from `GET /api/media`;
- upload a selected file with multipart `POST /api/media/upload`;
- optionally associate a new upload with one of the signed-in user's existing cloud movie projects using the existing nullable `media_assets.project_id` field; the backend independently verifies project ownership before storing the association;
- filter loaded assets by project or show unassigned files;
- download an owned asset through `POST /api/media/{asset_id}/download`;
- on-demand protected previews for images, audio and video, using short-lived in-memory object URLs that are revoked when the preview closes or the list rerenders;
- clear displayed media and revoke preview URLs when the authenticated account changes;
- attach existing library asset IDs to individual film workflow stages (visual references, characters, voices, editing) without duplicating the underlying file;
- persist lightweight filename/type snapshots alongside stage references so an assignment remains understandable if it is not in the currently loaded 30-item page;
- when opening an assigned item, fetch its owner-scoped metadata by ID if it is not already loaded, then use the protected download route for preview; inaccessible or deleted files are reported without silently removing the project reference;
- refresh the media list directly from a film stage; the refresh action reports whether the request actually succeeded rather than falsely showing success when a load is already in progress or the request failed;
- allow users to remove a stage reference without deleting the original media asset.
- filter visible assets by image, video and audio MIME category;
- search loaded items by filename and sort the loaded page by newest, oldest, name or size;
- paginate in batches of 30;
- show safe filename, MIME type, size and created date;
- display a guest sign-in prompt rather than exposing any private assets.

The browser sends only the user's Supabase access token to the backend. It does not receive a service-role key, Storage path or signed URL. Upload uses `FormData` and leaves the multipart content-type boundary to the browser.

The UI has responsive styles for mobile screens. A Node syntax-check step was added to the private media API workflow.

## Deliberate limitations

- This is a first functional library integration, not a full asset-management suite.
- No delete/rename/metadata-edit action is exposed.
- Preview is on-demand (not automatic) to avoid downloading every large file just to render the list. Browser playback depends on the device's supported codecs.
- Search and sorting currently apply to items loaded in the browser (not a server-wide query); no bulk upload, resumable upload, drag-and-drop or folder management yet.
- The API currently lists media rows from `public.media_assets`; it does not yet merge generated outputs or project-local media references from other tables. Project association is currently supported at upload time; existing assets cannot yet be reassigned.
- Stage assignments are project references, not copies or guarantees that the underlying file will remain available. If an asset is deleted, access is revoked, or the user is signed out, its reference remains in the film until the user removes it; preview requires signing into the owning account. The app does not automatically delete project references or the source file.
- Guest files are not uploaded to the cloud.
- The upload route's 50 MiB cap and MIME/signature checks remain the backend enforcement boundary.

## Required next validation

1. Confirm Node syntax check and all API tests pass on the latest commit.
2. Add browser-level tests for guest state, upload, filters, pagination, stage assignment persistence, missing-file handling and download.
3. Validate multipart upload, binary streaming and PostgREST filters against a disposable Supabase project.
4. Add a safe reassignment flow for existing assets and integrate generated outputs and scene/character references only after their schemas and ownership rules are reconciled.
5. Do not deploy or apply production changes without explicit approval.

No production deployment, database change, Storage mutation, secret change or user-file operation was performed.
