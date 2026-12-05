# PWA Studio — Media Library Audit and Hardening Plan
Date: 2026-12-04
Branch: `audit/media-library-hardening-2026-12-04`
Scope: source-level review of `main` and `feature/studio-generators-foundation`; no production database, Storage, secrets, user media, or deployment changed.

## Executive status

The visible Media Library page is a placeholder in `main`. The generator candidate branch adds generation jobs and writes generated image metadata to `public.media_assets`, but the inspected candidate does **not** contain a complete media-library API or UI for browsing, searching, organizing, editing, deduplicating, downloading, or deleting assets. A prior audit document in the repository overstates the candidate's saved-image gallery, favorites, collections, version groups, and character-reference routes; those routes and related files were not present in the inspected branch tree or `backend/app/main.py`. Treat that earlier claim as unverified and do not build on it without locating the missing code.

This report is an evidence-based audit baseline. It is not a claim that all eight stages are complete or that fixes have been deployed.

## Eight-stage audit register

| Stage | Status | Evidence / next action |
|---|---|---|
| 1. Media Library structure and connected files | Reviewed at source level | Main UI contains a placeholder only. Candidate has generation services and `media_assets` metadata writes, but no dedicated media-library service or CRUD routes found. Continue tracing every room's asset handoff. |
| 2. Supabase tables, relations, indexes, RLS | Partially reviewed | Candidate migration 0013 creates `generation_jobs` and `media_assets`, owner indexes and RLS. Need compare with live applied migration history and inspect all live policies before any migration. |
| 3. Storage upload/download/privacy/limits | Partially reviewed | Main migration 0005 configures private `studio-media` and owner-folder policies. Candidate image service uses service-role REST calls, private bucket and one-hour signed URLs. Need verify live bucket policies, object path conventions, signed URL behavior and actual limits. |
| 4. Duplicate code/files/functions/migrations | Initial findings | Two migration files share the `0005` prefix. Candidate's asset table has unique(bucket_id, object_path), but no content hash or semantic duplicate strategy. Full duplicate scan and branch comparison remain. |
| 5. UI/API/file-processing errors | Initial findings | Main library is a placeholder. Candidate image service has race-prone quote replay check, treats estimated cost as actual, does not verify file magic bytes, and has best-effort cleanup that may remove an uploaded object after downstream failure. Add tests and safer lifecycle. |
| 6. Owner isolation and Lina Studio / Lina Creator boundaries | Partially reviewed | Candidate table RLS is owner_id based; Storage policies scope first object-path folder to auth.uid(). Need two-account tests and explicit project/creator sharing grants; no public serializer may reuse private asset metadata. |
| 7. Missing and unfinished functionality | Initial inventory | Missing: library listing/search/filter, collections, favorites, tags, rename, archive/trash/restore, safe delete, asset versions, previews/thumbnails, content hash, deduplication, bulk actions, upload UI/API, download authorization, audit trail, retention and cross-room asset picker. |
| 8. Fixes, tests, safe integration | Planned; no production writes | Build a minimal vertical slice on this audit branch after contract review: asset repository/API, list/detail, safe upload, signed download, ownership tests, duplicate detection, and UI. Keep generator branch isolated; do not merge it wholesale. |

## Verified source findings

### A. Main branch
- `index.html` contains `#view-library` with the text that upload and media management will be connected later.
- Main `backend/app/main.py` contains no media asset CRUD endpoints.
- Main migration set includes `0005_cloud_projects_and_storage.sql` and `0005_moderation_admin.sql`.
- Main migration 0005 cloud storage creates a private `studio-media` bucket with a 100 MiB file limit and MIME allowlist; owner folder policies govern select/insert/update/delete on `storage.objects`.
- The browser-side app code inspected does not implement a real media library API workflow.

### B. Candidate generator branch
- Candidate `backend/app/main.py` has generation endpoints for capabilities, estimates, image, video, music, speech and generation jobs. It has no media library CRUD routes in the inspected file.
- Candidate tree contains image/video/music/speech provider and service files, tests, and migration 0013; no dedicated `media_library_service.py`, `media_library.py`, or media-library tests were found in the recursive tree.
- Candidate `index.html` has a generation view for media, not a complete media library interface.
- Candidate migration 0013 creates `media_assets` with owner, project, generation job, kind, bucket, object path, MIME, size, dimensions, duration, metadata, created_at and unique(bucket_id, object_path).
- Candidate migration 0013 creates owner-created and project-created indexes and enables RLS with owner_id policy. The policy constrains writes to `studio-media` and requires the first object-path segment to equal auth.uid().
- Candidate image service stores generated images in private Storage and inserts metadata into `media_assets`. It returns a one-hour signed URL.

### C. Stale or unsupported claims to correct
The earlier `GENERATOR_AND_MEDIA_LIBRARY_IMPLEMENTATION_AUDIT_2026-11-30.md` says the candidate has saved-image listing, favorites, collections, version groups, and character-reference routes. The inspected candidate tree and current candidate `backend/app/main.py` do not substantiate those claims. These capabilities are classified as **not verified / not found**, not implemented.

## Defects and risks to address

### P0 — migration history collision
Two different migration files use prefix `0005`. This is a repository-level ordering and operational risk. Before adding any new migration, inspect the actual applied migration history in the primary Supabase project and reconcile names/order in a forward-only migration plan. Never rename or replay applied production migrations blindly.

### P0 — non-atomic quote replay protection
Candidate image service performs a read-then-create check for an already-used quote. Concurrent requests can both pass the check. Add a database-enforced unique idempotency key / reservation operation and concurrency tests before any billable generator is enabled.

### P1 — estimated and actual provider cost are conflated
Candidate image service writes the estimate into `actual_cost_usd`. This is not verified provider billing. Keep estimate, provider-reported usage, and reconciled invoice cost as distinct fields; unknown actual cost must remain null until measured.

### P1 — cleanup can destroy evidence or create orphans
Candidate image service tries to delete both metadata and the uploaded object if a later operation fails. This best-effort compensation can itself fail and may remove a valid object while leaving inconsistent records. Use explicit lifecycle states and an orphan-reconciliation worker; never run broad cleanup based on assumptions.

### P1 — weak file authenticity checks
Candidate reference image validation checks base64 and declared MIME type/size, not decoded file signatures or safe decoder limits. Generated output checks declared provider MIME and size but does not establish image magic bytes or successful safe decode. Add signature verification, bounded decode, dimensions/pixel caps, metadata stripping and malformed-file tests.

### P1 — no content-hash deduplication
The database uniqueness constraint only prevents the same object path from being registered twice. It does not detect identical bytes uploaded under different paths. Add SHA-256 content hashes and owner-scoped duplicate groups. Do not automatically merge or delete; show the owner a safe duplicate suggestion and preserve all references.

### P1 — private/public boundary
Private owner metadata includes prompts and temporary signed URLs. Public creator cards must use a dedicated allowlist serializer and separately authorized derivative. Never expose prompts, object paths, signed URLs, hidden settings, or private project relations in public payloads.

### P2 — media library product gap
No full media-library UI/API has been found. Build the asset lifecycle before adding complex collections or sharing: list/detail, upload, preview, rename, tags, archive/trash, restore, authorized download, and safe permanent deletion.

## Target canonical media model

One original object should have one canonical asset ID. Rooms (Mini Cinema, Video Editor, Music Studio, Audio Lab, Image Studio, Prompt Studio, 2D/3D and social-video studio) should reference the asset ID rather than silently duplicating the original bytes.

Recommended fields, subject to schema review:
- identity: id, owner_id, optional workspace/project_id, kind, status;
- storage: bucket_id, object_path, mime_type, size_bytes, sha256;
- media facts: width, height, duration, codec, sample_rate, channels, waveform/thumbnail derivative IDs;
- organization: title, description, tags, collection IDs, favorite flag or relation;
- provenance: source type, generation_job_id, provider/model, prompt reference (private), parent_asset_id, version_group_id;
- rights: visibility, license, attribution, commercial-use flag, source/consent references;
- lifecycle: created_at, updated_at, archived_at, deleted_at, retention deadline;
- integrity: checksum verification state, scan status, moderation status.

Do not put raw secrets, long-lived signed URLs, or sensitive provider credentials in metadata.

## Proposed API contract (not yet implemented)

- `GET /api/media/assets`: paginated owner-scoped list; filters for kind, date, project, tags, favorites and status; stable cursor pagination.
- `GET /api/media/assets/{asset_id}`: owner-scoped detail, excluding signed URLs from persistent metadata.
- `POST /api/media/uploads/prepare`: validate intent, size, MIME allowlist and quota; return a short-lived upload authorization or server upload session.
- `POST /api/media/uploads/complete`: verify object exists, size and file signature; calculate checksum; create canonical metadata idempotently.
- `POST /api/media/assets/{asset_id}/download-link`: re-check owner/permission and return short-lived signed URL.
- `PATCH /api/media/assets/{asset_id}`: allowlisted metadata edits only.
- `POST /api/media/assets/{asset_id}/archive` and `/restore`: reversible lifecycle operations.
- `DELETE /api/media/assets/{asset_id}`: soft-delete first; permanent deletion only after reference checks and retention window.
- Later: collections, favorites, version groups, duplicate review, batch actions, authorized public derivatives.

All endpoints must authenticate, scope by owner/workspace, validate project ownership, return safe serializers, rate-limit, and log security-relevant actions.

## Duplicate detection policy

1. Exact duplicates: SHA-256 match within the same owner and compatible visibility boundary.
2. Near duplicates: perceptual image hash / normalized audio fingerprint / video keyframe fingerprint; suggestion only.
3. Never deduplicate across different owners.
4. Never merge assets across license, consent, project, or privacy boundaries.
5. Before merge, update every reference transactionally and preserve an alias/redirect from old asset ID.
6. Do not auto-delete originals. User-approved cleanup only after reference and retention checks.

## Test matrix required before release

- Account A cannot list, read, edit, download, archive, restore or delete Account B assets.
- Lina Studio and Lina Creator remain isolated unless an explicit share grant exists.
- Guest uploads remain browser-local and expire according to the guest policy; they must not enter another user's cloud library.
- Private bucket denies anonymous direct reads; signed URLs expire; no public response leaks a signed URL.
- Upload retry and duplicate completion create one metadata row, not duplicates.
- MIME spoofing, invalid magic bytes, huge dimensions, decompression bombs, malformed media, unsupported codecs and over-limit files are rejected.
- Storage upload succeeds but metadata insert fails; metadata insert succeeds but response is lost; retries remain idempotent.
- Asset in active project cannot be permanently deleted without reference handling.
- Archived/trash assets can be restored; permanent deletion follows retention and owner confirmation.
- Account switch during upload/listing cannot leak stale results between users.
- Android mobile: background/resume, network loss, low memory, large file, upload cancellation and retry.
- Public share response excludes prompt, object path, signed URL, internal provider metadata and private project IDs.

## Safe execution sequence

1. Complete the source and schema inventory; record exact branch SHAs.
2. Inspect live migration history and RLS/Storage policies in the primary project read-only.
3. Create a dedicated media-library implementation branch from current main; do not merge the large generator branch wholesale.
4. Implement database contract with forward-only migration after staging review.
5. Implement owner-scoped API and secure upload/download flow.
6. Implement list/detail/search/filter UI and room asset picker.
7. Add exact duplicate detection and reversible archive/trash.
8. Run unit, integration, RLS, Storage and Android acceptance tests.
9. Open a draft PR; no merge, production migration, deployment or paid provider request without explicit approval.


## Live primary Supabase project — read-only inspection (2026-12-04)

The project was identified by exact project ref `kpfhliahuhdwskldilrl` and name `Lina1209's ProjectPWA Studio Cr AI` in `eu-central-1`. The separate `Mirror AI Studio` project was identified during account discovery and deliberately not queried for schema, data, or policies.

### Live schema facts
- `public.media_assets` exists, RLS is enabled, and row count is 0.
- Its live columns are legacy-shaped: `id, owner_id, project_id, file_name, file_type, storage_path, metadata, created_at`. It does **not** have the richer candidate migration 0013 columns such as `kind, bucket_id, object_path, mime_type, file_size_bytes, generation_job_id`.
- `public.projects` has 7 rows; `characters` and `scenes` have 0 rows. No media records were found, so no duplicate media bytes or metadata records could be measured from the table.
- RLS is enabled on media_assets, projects, characters and scenes.
- Live media_assets policy is `media_assets_owner` for authenticated users, with `owner_id = auth.uid()` in both USING and WITH CHECK.
- Live Storage policies for `studio-media` scope select/insert/update/delete to authenticated users whose first object-path folder equals auth.uid().
- Both `studio-media` and `studio-exports` are private. Live `studio-media` limit is 100 MiB; live `studio-exports` limit is 1 GiB. The observed MIME allowlists include image/audio/video formats for studio-media and video/audio/subtitle formats for studio-exports.
- Live indexes include `idx_media_owner(owner_id)`; no project_id index was observed on media_assets.

### Migration history discrepancy
The Supabase migration-history tool returned only `create_kati_realtime_sessions` (version `20261203210523`). This does not match the repository's sequence of SQL migration files. The live schema also has a legacy media_assets shape that differs from candidate migration 0013. Therefore repository file numbering cannot be treated as the authoritative live migration history. Before any DDL, reconcile dashboard migration records, SQL history and live schema. Do not apply candidate 0013 as-is.

### Live advisor findings relevant to the wider studio
- Security advisor: five RLS-enabled tables have no policies: `admin_audit_log`, `ai_usage`, `kati_realtime_sessions`, `kati_realtime_voice_usage`, `user_suspensions`. This may be intentional server-only isolation, but verify grants and service-only access; do not add broad client policies just to silence the warning.
- Security advisor: `public.handle_new_user()` and `public.rls_auto_enable()` are SECURITY DEFINER functions executable by anon; `public.is_admin()` and the same two functions are executable by authenticated. These are broader than the least-privilege target and need a separate security fix after inspecting function bodies and legitimate callers.
- Auth advisor: leaked-password protection is disabled. This is an account security setting, outside the media-library implementation branch.
- Performance advisor: media_assets.project_id foreign key lacks a covering index. Add only after query patterns are verified; an index on project_id is likely useful for project asset lookups.
- Performance advisor: media_assets owner RLS policy re-evaluates auth.uid() per row; Supabase recommends `(select auth.uid())` for policy expressions. This is a safe performance candidate, but must be tested with owner and cross-owner cases before applying.
- Performance advisor: duplicate permissive policies exist on projects; the live table has both `projects_owner` and `Users manage own studio projects`. They are redundant and should be consolidated in a carefully reviewed migration, not dropped ad hoc.
- Several indexes are marked unused, including `idx_media_owner`, but current tables are tiny and media_assets is empty. Do not drop them based on a cold usage snapshot.

### Stage 2 and 6 updated status
Live schema and policies are now inspected read-only for the primary project. The current media_assets table is owner-scoped, but its schema is too sparse for the intended unified media library. There is no evidence yet of cross-account leakage; this requires authenticated two-account tests, not merely policy text inspection. The candidate schema is incompatible with the live legacy table without a deliberate forward migration/backfill plan.

### Immediate implementation blockers
1. Do not apply candidate migration 0013 directly: it assumes a different media_assets schema.
2. Do not rely on repo migration prefixes alone: live migration tracking is incomplete or uses a different mechanism.
3. Do not enable new media APIs until the ownership model for project_id is enforced as well as owner_id. A user must not attach their asset to another owner's project by supplying an arbitrary project UUID.
4. Add a project_id index after query design and validate with EXPLAIN on representative queries.
5. Keep private Storage. Do not switch buckets public to make previews easier; use short-lived signed URLs or authenticated downloads.

## Change safety

No production database, Storage, user media, secrets, payment settings, or deployment were modified for this report. No files or media were deleted. This branch contains audit documentation only.


## Дополнительная проверка и первый безопасный кодовый срез (2026-12-04, вечер)

### Storage duplicate inventory
- Read-only запрос к `storage.objects` по `studio-media` и `studio-exports` вернул 0 объектов в обоих bucket.
- Вместе с 0 строк в `public.media_assets` это означает, что в этих двух live buckets сейчас не обнаружено объектов для дедупликации. Проверка не распространяется на другие buckets, внешние провайдеры и локальные browser drafts.
- Ничего не удалялось и не изменялось.

### Backend privilege blocker
- Проверено фактическое право `has_table_privilege`: `service_role` не имеет SELECT на `public.media_assets` и `public.projects`, тогда как authenticated имеет SELECT на media_assets.
- Для используемых backend REST services (service-role key) это означает, что новые read endpoints не заработают в live до согласованного узкого GRANT.
- Добавлен только proposal-файл `supabase/proposed/media_library_service_role_read_grant.sql` с `GRANT SELECT` на две таблицы. Он не является применённой миграцией и не выполнялся. Секретный ключ остаётся только backend-side; API фильтрует каждый asset по owner_id и отдельно проверяет owner_id проекта.
- Перед применением нужно сверить grants, service-role usage и провести review. Не выдавать эти права браузерным ролям.

### Первый кодовый срез
- В отдельной ветке от main `feature/media-library-api-foundation-2026-12-04` добавлены read-only endpoints `GET /api/media/assets` и `GET /api/media/assets/{asset_id}`.
- Реализованы owner-scoped queries, UUID validation, проверка принадлежности проекта, bounded pagination и serializer без `storage_path`/внутреннего `owner_id`.
- Учтено, что live `file_type` nullable. Никаких upload/delete/Storage changes/UI/DDL в этом срезе нет.
- Добавлены 4 unit-теста. Первый CI прогон выявил ошибку в тестовом assertion (позиционный аргумент URL); исправлено. Локальный повторный прогон 4 тестов сервиса прошёл. Повторный GitHub Actions прогон ожидается.
- Draft PR: https://github.com/Lina1209/pwa-studio-creative-ai/pull/133 — не объединён и не развёрнут.

### Stage progress correction
Эти действия продвигают аудит и первый backend vertical slice, но не означают завершения всех восьми этапов. UI, upload/complete, signed download, dedup hash, archive/restore, canonical schema extension, authenticated two-account RLS/Storage tests и Android acceptance ещё не выполнены.


### Ownership integrity detail
- Live FK definitions: `media_assets.owner_id → auth.users(id) ON DELETE CASCADE`; `media_assets.project_id → projects(id) ON DELETE SET NULL`.
- The current project FK checks only that the project exists; it does not prove that `media_assets.owner_id` matches `projects.owner_id`. The first read API checks project ownership before project-scoped listing, and all asset reads filter by asset owner. The upload/attach path must also enforce this invariant at the database boundary (RLS check/trigger or a carefully designed composite constraint), not trust a client-supplied project UUID.
- No SHA-256 field or per-owner exact-dedup constraint exists in the live legacy schema. Deduplication remains unimplemented; no live media objects were found to compare.
