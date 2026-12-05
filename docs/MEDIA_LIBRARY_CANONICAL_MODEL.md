# Canonical Media Library Model

Status: design proposal accompanying the additive SQL proposal. Not deployed.

## Product rule

A media file is an owned creative asset, not a disposable copy tied to one screen. The same original may be used in Mini Cinema, image/video generation, audio, editor, advertising, coaching, education and social-video workflows. A new render, crop, transcode, mix or edited version is a separate derived asset linked to its source. Never overwrite or automatically delete the source.

## Canonical asset record

The existing `public.media_assets` row remains the canonical identity. Its legacy columns remain intact:

- `id`: stable asset identity.
- `owner_id`: account boundary; all reads and writes are owner-scoped.
- `project_id`: legacy/default project association, not the only way to reuse an asset.
- `file_name`, `file_type`, `storage_path`, `metadata`, `created_at`: preserved for backward compatibility.

The additive proposal adds typed metadata: `asset_kind`, `bucket_id`, `mime_type`, `file_size_bytes`, dimensions, duration, verified `sha256`, parent/version links, source/provenance, rights status, visibility, archive and soft-delete timestamps.

Do not backfill a guessed bucket or hash for old records. Compute SHA-256 on the server from verified bytes after upload. An owner/hash index supports exact-duplicate discovery, but it is deliberately non-unique: a second upload remains the user's content. Never auto-merge or delete it. The UI can offer an explicit choice to reuse the existing asset, keep both copies, or delete the duplicate only after the owner confirms.

## Reuse across studio modules

A later additive table `public.media_asset_links` should model many-to-many usage without duplicating the original:

- `id`, `owner_id`, `asset_id`, nullable `project_id`.
- `workspace_key`: e.g. `mini_cinema`, `image_studio`, `video_studio`, `audio_studio`, `editor`, `advertising`, `coaching`, `education`, `social_video`, `afisha`.
- `relation_type`: `input`, `reference`, `output`, `attachment`, `cover`, ` soundtrack`.
- `created_at`, optional display/order metadata.

The link table must enforce same-owner asset and project references in the database, have owner RLS, and never grant cross-owner visibility. A workspace may detach its link without deleting the asset. Deleting a project removes that project's workspace-link rows (`project_id ON DELETE CASCADE`) but never deletes the canonical assets (`asset_id ON DELETE RESTRICT`). Project deletion must not turn project-specific links into workspace-global links. The canonical asset is archived or soft-deleted only through explicit owner action.

## Lifecycle

1. Prepare upload: authenticated owner, allowed bucket/MIME/size, random server-generated object key under the owner's UUID, idempotency token.
2. Upload: private bucket; verify actual bytes, magic signature and safe decode/transcode server-side. Do not trust browser MIME, dimensions, duration or SHA.
3. Complete: compute SHA-256 server-side and register the legacy asset row. A workspace link is created through the separate link API. Atomic cross-upload deduplication remains future work.
4. Read: owner-filtered list/detail; public serializers omit owner IDs, object paths, prompts, provenance secrets and signed URLs.
5. Download: short-lived signed URL generated only after owner authorization; never persist it in metadata or logs.
6. Archive/restore: metadata-only state transition.
7. Soft-delete: metadata-only and reversible during retention. Physical object purge is a separate delayed retention job with reference checks and explicit policy; no auto-delete in normal CRUD.
8. Derivative: create a new asset with `parent_asset_id` and `version_group_id`; keep source intact.

## Security invariants

- Authenticate before every route; never accept owner_id from request payload as authority.
- Verify the authenticated owner on the asset and every linked project.
- Keep service-role credentials on backend only.
- Keep both Storage buckets private; object keys start with the authenticated owner's UUID.
- Apply RLS for browser-facing access; service-role routes still enforce owner predicates in every query.
- Treat signed URLs as bearer credentials.
- Exact duplicates are owner-scoped only. Perceptual similarity is a suggestion, never an automatic merge/delete.
- Guest drafts remain browser-local and expire after 24 hours; they are not silently uploaded.

## Current implementation boundary

Implemented in the companion PR (draft): authenticated owner-scoped asset list/detail; read-only exact-duplicate discovery by verified SHA-256; signed upload preparation and completion with server-side byte-length, magic-signature and SHA-256 verification; legacy `media_assets` registration with retry-safe completion; owner-scoped five-minute signed download URLs; archive/restore that changes only `archived_at`; and owner-scoped create/list/unlink workspace-link API with safe metadata allowlisting. The private media-library UI supports upload, active/archive filtering, pagination, download, duplicate inspection, archive and restore. Mini Cinema character references and scene materials use workspace links; archived assets are excluded from active pickers and cannot receive new links. Deleting a character or scene removes only its matching workspace links; the original assets and Storage objects remain. Unlinking never deletes the underlying asset or Storage object.

The current branch also refreshes scene-picker assets on each open and derives scene relation type from the verified MIME metadata/file type. Project-specific link cleanup is specified in the proposed SQL: deleting a project cascades only its link rows; the canonical asset FK is restrictive, so the source file remains. The app's project deletion path and this proposed database behavior still require an end-to-end integration test after the migration is approved and applied.

Proposed only: additive canonical columns, checks, indexes and same-owner project/parent trigger in `supabase/proposed/20261204_media_library_canonical_assets.sql`; the `media_asset_links` table migration and its same-owner asset/project trigger; and service-role grants. No production SQL has been run. Workspace-link endpoints depend on applying the proposed link-table migration and grants.

Not implemented yet: database-enforced cross-upload deduplication, atomic completion under concurrent requests, safe media decoding/transcoding, and physical retention/purge policy. SHA-256 currently lives in legacy JSON metadata; the canonical column and non-unique owner/hash discovery index are not live. CI runs the repository's discovered backend unittest suite plus JavaScript/Python syntax checks; it is not a live Supabase integration test. No production SQL, Storage write/delete, merge or deployment has been performed.
