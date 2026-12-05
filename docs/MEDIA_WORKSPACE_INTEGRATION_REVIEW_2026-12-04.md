# Media workspace integration review

Date: 2026-12-04  
Branch: `feature/media-library-api-foundation-2026-12-04`  
Status: review only; no production deployment or SQL execution.

## Executive finding

The media-link API foundation is present, and Mini Cinema now has a first UI integration slice. This is not yet a complete studio-wide integration: other workspaces remain disconnected, and the Mini Cinema picker depends on the proposed link table, canonical archive column, and service-role grants, none of which have been applied to live Supabase.

## Existing UI inventory and conservative mapping

The current `index.html` contains these view IDs: `home`, `movie`, `create`, `prompts`, `assistant`, `editor`, `library`, `voice`, `scenes`, `guide`, `about`, `guestspace`, `account`, `rules`, `settings`.

| Existing UI view | Candidate API workspace key | Evidence / limitation |
| --- | --- | --- |
| `view-movie` (Миникиностудия) | `mini_cinema` | Direct conceptual match; no link calls in the UI yet. |
| `view-create` (Создать видео) | `video_studio` | Candidate mapping only; actual generator integration remains incomplete. |
| `view-editor` (Видеоредактор) | `editor` | UI currently says the editing workspace is coming soon. |
| `view-prompts` (Prompt Studio) | `prompt_studio` | Direct conceptual match; no link calls in the UI yet. |
| `view-voice` (Голос и музыка) | `audio_studio` or `music_studio` | One combined UI view; do not split into two keys until the UI has distinct audio/music workflows. |
| `view-scenes` (Сценарий и сцены) | `script_scenes` | Candidate mapping; verify the actual workflow before wiring. |
| No distinct current view | `image_studio` | No dedicated image-studio view found in current navigation. |
| No distinct current view | `advertising`, `coaching`, `education`, `social_video` | Product directions, not current standalone views. Keep reserved until those flows exist. |
| No distinct current view | `afisha`, `character_studio` | No dedicated current view found; do not infer that a movie subpanel is a separate workspace. |
| N/A | `other` | Safe fallback only when a real workflow cannot be classified. |

## API and data-layer review

- `POST /api/media/links`, `GET /api/media/links`, and `DELETE /api/media/links/{link_id}` are authenticated routes.
- Create/list/delete operations scope rows by the authenticated owner. Asset ownership is checked server-side; optional project ownership is checked server-side and again by the proposed database trigger.
- The proposed SQL trigger validates that the linked asset and optional project belong to the link owner. The latest proposal also locks the referenced asset row with `FOR SHARE` and rejects archived assets, preventing a concurrent archive update from racing a new link insert. This trigger still needs disposable-PostgreSQL fixture validation before production use.
- `DELETE` removes only the link row; it does not delete the media asset or Storage object.
- Normal link listing excludes archived assets; `include_archived=true` is an explicit archive-management path.
- Link metadata is allowlisted to `label` and `note`, with values truncated to 300 characters; public serialization excludes owner IDs and arbitrary private metadata.
- Exact equivalent links are now idempotent at the service layer: the API returns an existing link for the same owner, asset, workspace, relation, and project instead of creating another. The companion SQL proposal adds two partial unique indexes so project-scoped and project-less links are both race-safe. The migration aborts if historical duplicates exist; reconcile those rows deliberately before retrying.
- Link routes depend on the proposed `media_asset_links` table and service-role grants. The migration is not applied to the live Supabase project, so these routes are not production-ready.

## First integration slice added to the draft branch

The Mini Cinema workspace now has a first UI connection in `app.js`:

- The film workflow panel exposes a **Материалы фильма** action.
- For signed-in users, the UI ensures the film project row exists in the owner's `projects` table before asking the backend to create links.
- The picker loads up to 100 active media assets and existing `mini_cinema` links for that exact project.
- Users can attach multiple selected assets with a chosen relation (`reference`, `input`, `attachment`, `cover`, `soundtrack`, `output`).
- Existing links can be unlinked; the underlying asset and Storage object are not deleted.
- After a partial/network failure, the picker reloads server state before another attempt, reducing accidental duplicate submissions.
- Guest drafts remain local and cannot create cloud media links.

This is a first vertical slice, not a production-ready integration. The latest commit `ee3ba675bc9bfe29666219f966234a20aafd7186` passed GitHub Actions run #1229: the job completed successfully, including auth tests, JavaScript syntax, Python syntax, and Kati UI checks. The UI has not been browser-tested against a live backend, and the live Supabase migration/grants are still unapplied.


## Mini Cinema verification notes (latest review)

- GitHub Actions run for the latest reviewed branch head completed successfully: auth tests, JavaScript syntax, Python syntax, and Kati UI checks all passed.
- Backend lifecycle coverage is present in `backend/tests/test_media_library.py`: active listing, archive-only listing, archive, restore, hidden foreign asset, archived download refusal, and the end-to-end link-preservation lifecycle are tested. Link service coverage is in `backend/tests/test_media_link_service.py`.
- The picker queries the cloud project by all three identifiers (`id`, authenticated `owner_id`, and `project_type=movie`). If it does not find that exact row, it attempts an insert; it never overwrites an existing row during picker open. This avoids the earlier stale-draft upsert risk. If a legacy row with the same ID has a different project_type, the insert will fail visibly rather than silently rewriting it; that edge case should be checked against the actual projects schema before production rollout.
- The picker now walks the API in pages of 100 for both active assets and project links; the link endpoint accepts `offset` as well. Search runs over the complete loaded asset set, so libraries larger than one page are not silently truncated.
- Equivalent link creation is idempotent in the API and is backed by proposed partial unique indexes. The SQL proposal remains unapplied and must be validated against a disposable PostgreSQL fixture before production use.
- The frontend picker has passed syntax and static checks, not a browser end-to-end test against a configured backend. The backend tests do not substitute for that browser test.

## Integration work still required

1. Define stable workspace contracts for each real UI flow (asset picker, accepted asset kinds, relation types, project context, and return behavior).
2. Add authenticated link creation/list/unlink calls to the relevant screens; start with Mini Cinema and Prompt Studio, then Editor and Voice & Music.
3. Build a reusable asset picker so one original can be referenced in multiple workspaces without copying or deleting it.
4. Extend automated coverage for workspace-specific filtering, archived assets, duplicate link submissions, owner/project isolation, and frontend project-sync behavior. The backend lifecycle tests already verify that a Mini Cinema link survives archive and restore unchanged.
5. Before applying SQL, test the canonical migration and link trigger against a disposable PostgreSQL database and verify live migration history/grants. Do not apply to the production project as part of this review.

## Safety boundaries

No production SQL was run. No Supabase project was changed. No Storage objects were moved or deleted. PR #133 remains Draft and no deployment was triggered.


## Pagination and duplicate-link hardening

- `GET /api/media/links` now accepts a non-negative `offset` alongside the existing bounded `limit`.
- Mini Cinema loads every page of active media assets and matching project links in batches of 100 before rendering local search and linked-item state.
- The API identifies an equivalent link by owner, asset, project (including NULL), workspace, and relation. Repeated requests return the existing safe link representation.
- The SQL proposal adds separate partial unique indexes for non-NULL and NULL project IDs. A preflight duplicate check aborts the migration rather than silently deleting or merging rows.
- Service-level preflight reduces redundant writes; the unique indexes are required to close concurrent-request races. Until the proposal is applied and tested, live database race protection is not claimed.


## Prompt Studio media-library integration

- Prompt Studio now loads all active owner media and existing `prompt_studio` links in pages of 100.
- Users can attach/detach existing media assets as `reference` links. Unlinking removes only the workspace link; the original asset remains in the private library.
- Selected filenames and MIME/type labels are included as text context in the prompt request. The underlying file bytes are not uploaded to the AI prompt endpoint and are not visually/audio interpreted by this integration; the UI states this limitation.
- Links are owner-scoped by the authenticated backend and duplicate equivalent links are returned idempotently. Guests cannot access the cloud picker; their local drafts remain unchanged.
- Browser rendering uses DOM text nodes/textContent for user-controlled filenames.


## Video Editor media handoff

- The editor placeholder now has an authenticated media picker that loads all active owner assets and existing `editor` workspace links in pages of 100.
- Users can attach/detach originals with roles `input`, `reference`, `soundtrack`, or `cover`. The backend owner-scoped link API prevents cross-account references; unlink removes only the link, never the asset.
- This is a media handoff foundation only. No timeline, trim, transitions, rendering, or export behavior is claimed; those remain separate editor implementation work.
- The picker uses safe text rendering for filenames and does not expose Storage paths or signed URLs.


## Video Studio and Voice & Music media-library integration

- The **Создать видео** workspace now has an authenticated picker using the `video_studio` workspace key. It can link existing originals as input, reference, cover, soundtrack, or output.
- The combined **Голос и музыка** workspace now has a picker with an explicit workspace selector: `audio_studio` for voice/recording work and `music_studio` for music. This preserves the current single-view UI while keeping their link namespaces distinct.
- Both panels use one shared frontend picker helper, load all active owner assets and workspace links in pages of 100, render user filenames through `textContent`, and call only the authenticated media-link API. Unlinking removes the relation only; it never deletes the original.
- These integrations store workspace references only. They do not send file bytes to a video, TTS, voice-cloning, or music provider; they do not imply generation, playback, editing, or export is connected.
- The dedicated `image_studio` UI does not yet exist in navigation, so no artificial screen or image-generation pipeline was added. It remains a reserved workspace key for when a real image workflow is implemented.
- Static syntax/CI checks are still required after these commits. No browser end-to-end test, live Supabase migration, grant change, merge, or deployment is claimed.


## Scenario & scenes media-library handoff

- The `Сценарий и сцены` view now has a shared-library picker using the `script_scenes` workspace key. It supports source material, visual references, script attachments, cover/frame, soundtrack, and scene output relations.
- This is a reference/link layer only. It does not claim that a storyboard editor, scene records, script generation, shot sequencing, or rendering exists; those remain future work.
- The `Создать видео` picker now offers separate namespaces for general video, social video, advertising/product presentation, coaching/expert content, and education. It uses the existing `video_studio`, `social_video`, `advertising`, `coaching`, and `education` workspace keys.
- Changing the selected video direction clears the current picker display; the next load fetches links for that distinct workspace key, avoiding accidental mixing between social, advertising, coaching, and education projects.
- These additions still store metadata-level relationships only. They do not send file bytes to providers, start generation, create a campaign, or publish to social platforms.
- No SQL or live Supabase changes were made; PR #133 remains a draft and no deployment or merge was triggered.


## Structured storyboard editor (first functional slice)

- Replaced the former storyboard placeholder with a project selector, create-project form, and structured scene cards. A scene stores a stable ID, title, action/dialogue, visual prompt, camera framing/movement, characters, voice/lines, soundtrack/sound notes, and duration in seconds.
- Scene cards can be added, deleted, and moved up/down. Every field saves into the existing movie project object; signed-in projects use the existing owner-scoped project sync, while guest projects retain the existing 24-hour browser-only expiry behavior. No new database schema or migration is required for these scene fields because they are stored inside the existing project settings JSON snapshot.
- Authenticated users can open a scene-specific media picker. Existing media links are scoped to the project and tagged with the scene ID in the allowlisted metadata note; audio assets default to soundtrack, video assets to input, and other files to reference. Unlinking removes only that scene relation, never the original asset.
- This is a structured pre-production storyboard, not a video editor: no generated scenes, image/audio/video bytes are sent to providers, no playback/rendering/export is performed, and character identity/voice profiles are descriptive text fields only at this stage.
- Browser end-to-end behavior and live Supabase persistence have not been verified in this change. The API's project/asset owner checks and unapplied media-link SQL prerequisites remain in force.


## Project character bible and scene assignments

- Added a project-level character library to the structured storyboard. Each character has a stable project-local ID and editable fields for name, role, appearance, wardrobe/signature details, personality, voice description, and continuity rules.
- Scene cards can assign one or more characters by stable ID. The original free-text character field remains available for backwards compatibility with existing scene drafts.
- Character cards and scene assignments are saved inside the existing movie project JSON snapshot; no database migration or new table is introduced. Existing projects without structured characters are initialized safely when opened.
- This is a descriptive continuity bible only. It does not yet bind reference images, trained identities, voice IDs, or provider-specific conditioning to generation jobs. No reference media is uploaded or transferred by this feature.
- Removing a character asks for confirmation, unlinks that character's matching media-link rows first, and then removes only that character's scene assignments. Original media assets and Storage objects are never deleted; if unlinking fails, the character card is retained.


## Character appearance references from the private media library

- Each project character card now has a reference-image picker backed by the existing owner-scoped media API.
- The picker lists image assets only and creates/removes media_asset_links relations with workspace_key='character_studio', relation_type='reference', the current project ID, and a character-specific metadata note. It stores asset IDs in the project character snapshot as a convenience cache; the canonical association is the owner-scoped media link.
- Multiple references can be attached to one character. Unlinking removes only that workspace relation; it never deletes the underlying media asset.
- The picker refreshes the asset and link lists each time it opens, then reconciles the character's reference asset ID cache into the existing project snapshot. Character deletion removes only links whose metadata note matches that character ID; a failed unlink prevents deletion of the card so the operation can be retried.
- The picker requires an authenticated account and a UUID-backed cloud project. Guest drafts remain local and can still store character descriptions, but cannot create cloud media links.
- No image bytes, signed URLs, storage paths, or provider requests are sent by this picker. This is a media organization and reference-selection layer; actual image conditioning, face consistency, or generator handoff remains a future integration.
- Runtime use depends on the proposed media schema and grants being approved and installed. No production SQL or Storage changes were made.
