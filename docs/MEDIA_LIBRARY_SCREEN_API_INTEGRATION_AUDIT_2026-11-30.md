# Media Library Screen-to-API Integration Audit — 2026-11-30

## Scope and method

Read-only comparison of `main` with `feature/studio-generators-foundation`:
- `index.html` media-library and editor sections;
- `app.js` media/generation handlers;
- `backend/app/main.py` route registration.

No application code, database, Storage, grants, secrets, provider settings, or deployments were changed.

## Executive finding

The current `main` branch has a navigation item called **Медиатека**, but its screen is an explicit placeholder. It has no upload, asset listing, preview, download, delete, favorite, collection, version, or sharing workflow.

The generator candidate branch adds image/video generation forms and a private generation-job list to that same screen. It does **not** turn it into a unified media library: the visible list is generation jobs, not a paginated catalogue of stored assets. The candidate has no media-asset CRUD/list routes or collection/favorite/version/permission routes in `backend/app/main.py`.

Therefore the safe next step is not to copy the candidate branch wholesale. First define a canonical private asset read contract and reconcile it with the live legacy `media_assets` table; then build a read-only gallery UI against that contract. Upload, mutation, sharing, and generator integration should follow only after their independent security and schema gates pass.

## Screen → API → data map

| Screen / control | Current `main` | Candidate branch | Data / API status |
|---|---|---|---|
| Sidebar “Медиатека” | Present | Present | Navigation only |
| Media-library screen | Empty placeholder: “Загрузка файлов и управление материалами будут подключены вместе с системой хранения.” | Image generator + video generator + generation-job panel | Candidate does not provide a media-asset gallery |
| Local audio/video player in editor | Not present in the inspected main editor section | Present; accepts local device files and explicitly says files are not sent to server | Browser-local preview only; not upload or persistent library |
| Image generation | Not present on main | Quote/estimate + explicit charge confirmation + generation request | Candidate routes under `/api/generation/image...`; provider readiness and live end-to-end success not established |
| Video generation | Not present on main | Estimate + confirmation + status check | Candidate routes under `/api/generation/video...`; no proof of a complete durable worker lifecycle |
| “Мои задания генерации” | Not present | Present | `GET /api/generation/jobs` and job detail/confirm/cancel routes; this is a job list, not an asset catalogue |
| Asset upload | No UI/API route found | No general-purpose asset upload UI/API route found | No user-facing upload-to-library path verified |
| Asset listing / pagination | No UI/API route found | No general-purpose media asset listing route found | No gallery query contract |
| Favorites / collections / versions | No controls or routes found in inspected files | No controls or routes found in inspected files | Candidate generator branch is not the gallery implementation |
| Per-asset visibility / sharing / prompt permissions | No controls or routes found | No controls or routes found | Must be designed separately; default private |

## Current main branch

### UI
- `index.html` contains `<section id="view-library">` with a heading and an empty-workspace panel. Its copy explicitly says upload and asset management are not connected.
- The main editor section is a placeholder and does not contain the candidate's local-file audio/video players.
- The sidebar label must not be interpreted as evidence that a working media library exists.

### JavaScript and API
- The inspected `main` `app.js` has no media-library asset handlers, Supabase Storage upload calls, signed-URL calls, or `media_assets` table calls.
- The main `backend/app/main.py` registers the current auth/admin/community/notification/messaging/AI prompt routes, but no media asset list, upload, download, delete, or metadata routes.
- Prompt Studio's existing prompt endpoint generates prompt text; no save-to-`studio_prompts` flow was found in the inspected app path.

### Existing live database contract (from the separate production schema audit)
The live `public.media_assets` table is legacy-shaped and currently contains:
`id, owner_id, project_id, file_name, file_type, storage_path, metadata, created_at`.

It does not currently have the normalized fields used by the candidate generator/media code, including `kind`, `bucket_id`, `object_path`, and `generation_job_id`. The table is currently empty, but emptiness does not make a schema change safe to apply without migration provenance and compatibility testing.

## Candidate branch

### What is genuinely present
- The media-library view is repurposed into an AI image/video generation workbench.
- Image and video forms have explicit estimate and separate provider-charge confirmation controls.
- Image reference files are client-read as base64 and sent in the generation request; the UI states they are sent to the provider for that generation and not saved in the job history.
- The UI renders a generation-job list and displays each job's prompt with `textContent` (rather than injecting prompt text as HTML).
- The editor adds local audio/video file players. Their copy says the selected files stay on the device and are not uploaded.
- The backend registers generation capabilities, estimate/generate endpoints for speech/music/image/video, and generation-job list/detail/confirm/cancel routes.

### What is not present or not proven
- No general asset-library API in the inspected route registration: no `GET /media-assets`, upload, asset detail, delete, favorite, collection, version, share, or per-asset permission endpoints.
- No dedicated UI to browse assets by type, project, character, date, or generation status.
- No pagination/infinite-scroll contract for assets.
- No verified upload/download lifecycle for user-supplied files into the private Storage buckets.
- The generated image UI binds the returned `image_url` directly to an image preview and download link. This audit does not establish whether the URL is a short-lived signed URL, how long it lives, whether it is refreshed, or whether it can leak through logs/referrers. Those properties must be verified in the service implementation before adoption.
- The video status UI similarly consumes a returned `video_url`; URL lifetime and access semantics require verification.
- The generation-job list is not a substitute for asset rows. Jobs and media assets have different lifecycle, retention, retry, and permission semantics.
- Candidate copy still uses legacy-looking download names such as `mirror-studio-avatar` / `mirror-studio-video`; these are cosmetic leftovers to clean up before any future release, not evidence of a Mirror integration.
- Candidate screens describe some provider/storage readiness conditions, but a UI message or successful unit-test workflow is not proof of live provider, Storage, worker, or end-to-end generation readiness.

## Security and product gaps to close before a gallery release

1. **Private by default.** Every new asset must belong to one verified user; no public bucket or public object path.
2. **Server-owned storage paths.** The client must not choose another user's object path, bucket, owner ID, or asset ID.
3. **Same-owner relationships.** Validate project, scene, character, and asset ownership together in trusted server code/database constraints; do not rely on a browser-supplied foreign key.
4. **Signed URL discipline.** Generate short-lived URLs only after owner/permission checks; never persist them as canonical asset URLs, expose them in public metadata, or log them. Refresh on demand.
5. **No prompt leakage.** Keep prompts private by default and separate permission to view/download media from permission to view/copy the prompt or remix.
6. **Safe file intake.** Enforce byte limits, MIME allowlists plus file-signature checks, image dimension/pixel limits, safe video/audio duration/codec limits, malware scanning where applicable, and metadata stripping.
7. **Pagination and resource bounds.** Cursor pagination, maximum page size, explicit sort order, and bounded metadata payloads.
8. **Lifecycle.** Distinguish upload pending, processing, ready, failed, deletion requested, and retained/tombstoned states. Do not delete an object before its database state and retry/recovery behavior are safe.
9. **Auditability.** Record actor, asset, operation, permission decision, and result without recording signed URLs or secret-bearing headers.
10. **Mobile.** Cards and actions must be usable on narrow screens; provide accessible loading/empty/error states and avoid loading full originals for thumbnail grids.

## Recommended smallest safe implementation sequence

### Stage A — contract and read-only gallery
- Reconcile the legacy live `media_assets` fields with a canonical asset response model; do not assume candidate normalized columns exist.
- Add a **read-only** authenticated endpoint that derives owner identity from the verified bearer token and returns only the caller's assets.
- Return safe metadata and a short-lived preview URL generated after owner verification; never return storage secrets or unrestricted object paths.
- Add cursor pagination and strict page-size bounds.
- Build the gallery screen with filters for image/video/audio/document, project association, and creation date; provide preview and empty/loading/error states.
- Initially do not add upload, delete, public sharing, favorites, collections, prompt display, or direct browser Storage writes.

### Stage B — controlled upload
- Add a server-issued upload intent with validated type/size and a server-generated object path.
- Complete upload to a private bucket, verify the resulting object and metadata, then create/commit the asset record.
- Add retry/abandon cleanup and tests for cross-user path manipulation, oversized files, spoofed MIME, and partial uploads.
- Only then enable the UI upload button.

### Stage C — generation-to-library integration
- Treat a generation job as a job, not an asset.
- On successful, verified worker completion, create/link the canonical asset record transactionally or through a recoverable outbox.
- The gallery reads assets; the job panel reads jobs. Link them using a server-owned asset/job relation.
- Adopt only after the generator's legacy media columns and normalized media contract are reconciled and worker/provider/Storage integration tests pass.

### Stage D — creator controls
- Add per-asset permissions for view, download original, view/copy prompt, use as reference, remix, repost, embed, and commercial use.
- Add favorites, collections, versions, and public-safe derivatives as separate features with explicit authorization and audit events.
- Sharing one asset must never publish the whole project or sibling assets.

## Acceptance tests required before enabling the gallery

- User A cannot list, preview, download, mutate, or infer User B's assets by changing IDs, project IDs, or storage paths.
- Anonymous/guest users cannot access private account assets.
- Expired preview URLs stop working; refreshed URLs are issued only after rechecking ownership.
- List pagination is stable and bounded; empty results and deleted/failed assets are handled safely.
- Prompt text, object paths, storage keys, and signed URLs do not appear in public profile responses, public gallery cards, analytics, or application logs.
- Cross-owner project/scene/character references are rejected.
- MIME spoofing, malformed images, huge pixel dimensions, oversized files, and unsupported codecs are rejected.
- Failed uploads and interrupted generation completion can be retried without duplicate asset records or orphaned public objects.
- Mobile gallery remains usable with long filenames and large asset counts.
- No public visibility is possible until the creator explicitly enables it for that asset and the permission model has been tested.

## Decision

**Do not copy the candidate media-library screen as a finished gallery and do not merge the generator branch wholesale.** The candidate contributes useful generator workbench and local preview controls, but the unified private media library is still a separate missing product/API capability. The safest next implementation slice is a read-only, owner-scoped gallery contract built against the verified live legacy schema, followed by a small UI that does not expose public sharing or direct browser writes.
