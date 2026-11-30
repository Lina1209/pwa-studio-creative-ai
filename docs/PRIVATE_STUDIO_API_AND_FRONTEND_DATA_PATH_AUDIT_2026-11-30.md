# Private studio tables: API and frontend data-path audit — 2026-11-30

## Scope and method
Read-only review of the current `main` branch files `backend/app/main.py` and `app.js`, compared with the live Supabase schema/RLS/grants inspection recorded in the companion production-schema audit. No provider calls, database writes, migrations, deployment, or production configuration changes were performed.

This is a source-level snapshot, not proof of runtime behavior in every browser or a complete repository-wide static analysis. The GitHub code-search connector returned no indexed matches for the table-name queries, so conclusions below are limited to the fetched source files and already verified live database evidence.

## Findings

### 1. Current backend API surface
The current `backend/app/main.py` registers routes for health/auth/admin, reports, notifications, community profiles, direct messages/blocks, AI chat, and AI prompt generation. It does **not** register CRUD/upload routes for:
- `characters`
- `scenes`
- `media_assets`
- `studio_prompts`
- `voice_profiles`
- `kati_realtime_voice_usage`

The prompt route is `POST /api/prompts`; it invokes the AI service and records AI usage. It returns a generated prompt response. There is no source evidence in this route that the result is inserted into `studio_prompts`.

### 2. Current frontend persistence paths
The fetched `app.js` uses the Supabase browser client for `assistant_conversations`, `assistant_messages`, and `projects`. It does not contain direct Supabase `.from(...)` calls for any of the six tables in scope.

The Mini Cinema project workflow stores project snapshots and its structured text fields (including characters and voices) in browser localStorage, with cloud synchronization through the `projects` table. This means the current “characters” and “voices” in the Mini Cinema form are project text/snapshot data, not demonstrated CRUD against the dedicated `characters` or `voice_profiles` tables.

The Prompt Studio UI calls `POST /api/prompts` and displays/copies the returned prompt. The inspected code does not persist it to `studio_prompts`.

### 3. Table-by-table status

| Live table | Current source path found on main | Assessment |
|---|---|---|
| `characters` | No dedicated API route or direct frontend table call found | Schema exists, but dedicated character-library workflow is not evidenced on main. Mini Cinema character descriptions are stored as project text. |
| `scenes` | No dedicated API route or direct frontend table call found | Schema exists, but no evidence that the current UI/API persists scene rows. Mini Cinema scene cards are project snapshot data in the frontend workflow. |
| `media_assets` | No dedicated API route or direct frontend table call found | Table exists, but current main-branch API does not expose a media-asset upload/management lifecycle in the inspected entrypoint. |
| `studio_prompts` | `POST /api/prompts` generates and returns a prompt; no insert found | Prompt generation exists; prompt-library persistence/ownership controls are not evidenced. |
| `voice_profiles` | No dedicated API route or direct frontend table call found | Voice instructions are project text fields; reusable voice-profile CRUD/consent lifecycle is not evidenced. |
| `kati_realtime_voice_usage` | No route or frontend access found | Treat as backend-only accounting/rate-limit data. Existing RLS/grants already indicate no ordinary authenticated client access. |

### 4. Security and integrity implications

1. **Do not open direct browser writes as a shortcut.** Live authenticated users currently have direct CRUD grants plus owner-only RLS on `characters`, `media_assets`, `scenes`, `studio_prompts`, and `voice_profiles`. RLS restricts row ownership, but does not itself enforce application-specific moderation, MIME/byte validation, project ownership linkage, audit history, prompt confidentiality settings, voice consent, or generation billing state.

2. **Move high-impact writes behind trusted API/service logic before enabling the dedicated studios.** The API should derive owner ID from the verified access token, never trust a client-supplied owner ID, validate all referenced project/character/media records belong to that same owner, apply safety/moderation checks, and write audit events for privileged changes.

3. **Scenes need same-owner project enforcement.** The live FK `scenes.project_id -> projects.id` does not by itself prove that `scenes.owner_id` equals the referenced project's owner. Enforce that in trusted server logic and plan a reviewed database-level composite ownership constraint. Do not make this production change until migration provenance and compatibility have been validated.

4. **Media uploads require server-side byte validation.** Before enabling `media_assets` writes, validate file size, actual file signature/magic bytes, MIME allowlist, image dimensions/duration where relevant, ownership-scoped Storage path, and malware/content moderation. Never rely only on browser-provided filename or Content-Type. Keep buckets private; expose media through short-lived signed URLs or an explicit public-publication path.

5. **Prompt privacy must be explicit.** A saved prompt should default to private. Sharing/copying/remixing/reposting/commercial permissions should be separate, explicit asset-level grants. Do not expose prompt text or metadata in public gallery serializers unless the creator has explicitly allowed it.

6. **Voice data needs consent and provenance.** Reusable voice profiles should record whether the voice is user-owned, licensed, synthetic, or a third-party likeness; require documented consent for cloning/likeness use; restrict access and deletion; and keep provider credentials server-side. A text field describing a voice is not equivalent to an authorized voice profile.

7. **Kati usage accounting stays server-owned.** Keep `kati_realtime_voice_usage` inaccessible to browser clients. Update it only through authenticated backend/service-role paths with atomic rate-limit operations.

8. **Avoid destructive schema cleanup.** The six tables being empty at the time of the separate preflight does not mean they are obsolete. They are product foundations with unclear migration lineage; preserve them while provenance is reconstructed.

## Recommended implementation order

1. Complete repository-wide route/service and branch audit; locate any unmerged feature branches that may implement these tables.
2. Decide one canonical schema for each concept (especially `characters` versus historical `studio_characters` naming) and write a migration provenance map.
3. Add owner-scoped backend services and API contracts, with request schemas and tests; initially keep feature flags off.
4. Add project/character/media same-owner validation and private Storage upload/download service.
5. Add moderation, audit trail, asset-level privacy/permission model, and voice-consent records before public sharing.
6. Add integration tests using two distinct users to prove one user cannot read, modify, attach, or download another user's assets.
7. Only after tests pass, prepare a reviewed migration for a disposable PostgreSQL 17 clone; production rollout remains a separate approval gate.

## Status
**Audit finding: dedicated library/media/scene/voice CRUD is not evidenced in the current main-branch entrypoint/frontend.** The live tables exist and are owner-protected by RLS, but the product paths appear partly planned or represented as project-local text/snapshots. This is a functionality gap, not evidence that the tables should be dropped.

No production changes were made.
