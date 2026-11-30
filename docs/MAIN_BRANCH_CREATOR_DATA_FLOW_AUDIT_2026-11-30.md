# Main-branch creator data flow and access boundary audit
Date: 2026-11-30
Reviewed baseline: main commit base recorded in PR #51 as `073afe01ae20c8e3c17f847de18ed514f63400c0`.
Status: read-only source inspection. No code, schema, Storage, user content, secrets or deployment changed.

## Executive finding

The inspected main branch has two distinct creative-data paths:

1. **Mini Movie Studio projects** are stored in browser localStorage and synchronized directly from the browser to Supabase `public.projects` for authenticated users.
2. **Kati/chat, prompt creation, community, messages, reports and notifications** use the FastAPI backend.

The inspected main FastAPI route file does not expose image/video/music/speech generation, media gallery, creator publishing, asset download, prompt-sharing, remix, or a unified media permission API. Those capabilities exist only in separate candidate branches or as UI/local workflows, and must not be described as production-ready on main.

## 1. Verified main-branch routes

Source: `backend/app/main.py`, blob `ace08435b8c2d8674bf44951d4cf0d50d1654df5`.

| Route family | Main API routes observed | Identity gate |
|---|---|---|
| Health | GET /api/health | public |
| Authentication | GET /api/auth/me | authenticated user |
| Admin identity | GET /api/admin/me | admin |
| AI chat | POST /api/chat | authenticated user + assistant suspension check |
| Prompt drafting | POST /api/prompts | authenticated user + assistant suspension check |
| Reports | POST /api/reports | authenticated user |
| Admin reports | GET /api/admin/reports; PATCH /api/admin/reports/{id} | admin |
| Notifications | GET /api/notifications; POST /api/notifications/{id}/read; POST /api/notifications/read-all | authenticated user |
| Community profile | GET/PATCH /api/community/profile | authenticated user + community suspension check |
| Public community profile/search | GET /api/community/users; GET /api/community/profiles/{id} | authenticated user + community suspension check |
| Direct messages | GET /api/conversations; GET /api/conversations/{thread_id}/messages; POST /api/conversations/{recipient_id}/messages; POST /api/conversations/{thread_id}/read | authenticated user + community suspension check |
| Message edit/delete | PATCH/DELETE /api/messages/{message_id} | authenticated user + community suspension check |
| Blocks | GET/POST/DELETE /api/blocks | authenticated user + community suspension check |
| Admin suspensions | GET/POST /api/admin/suspensions; POST /api/admin/suspensions/revoke | admin |

No image/video/audio/voice/3D generation, asset gallery, creator-publication, media-download, prompt-visibility or share-link endpoint was found in this inspected main API file. This is a bounded source-file finding, not a claim that no client-side or candidate-branch feature exists anywhere.

## 2. Mini Movie Studio: local-first project path

Source: `app.js`, main blob `e86cb864cc77cc0c12635ea7975c3c29fb8c1f9a`.

Observed behavior:
- Project key is `pwa-studio-movie-projects:<authenticated-user-id>` or `pwa-studio-movie-projects:guest`.
- Project content is written to localStorage first.
- For authenticated accounts, a debounced browser-side Supabase sync upserts rows into `public.projects`.
- Cloud load selects project rows for `project_type = movie`; it relies on Supabase RLS to constrain the signed-in user.
- The row maps project title/description and a settings JSON object. The local project payload contains screenplay/story, storyboard, characters, voices, editing notes, completion state and version snapshots.
- A separate tombstone list is stored locally and later used to delete matching cloud project rows.
- Guest projects are local-only, have a 24-hour active lifetime, and can be exported/imported as JSON. Expired guest projects are moved into a local archive; the archive is still device/browser storage, not cloud backup.
- The client checks the signed-in user ID before queued cloud writes and after cloud reads, which is a useful account-switch guard.

### Security and reliability implications

1. **RLS is the actual account boundary for cloud projects.** The browser's localStorage key naming is not a security boundary. The policy on `public.projects` must remain owner-scoped and be tested with two real accounts.
2. **Project JSONB is sensitive private content.** The whole screenplay/story, storyboard, character/voice notes and version history may reside in `settings`. Do not expose it through public profile or gallery APIs just because a related image or film preview is shared.
3. **Local-first does not equal cloud backup.** Guest projects and unsynced drafts can be lost if browser data is cleared, device storage is evicted or the device is lost. The UI correctly warns when cloud sync fails, but users need a visible export/backup path.
4. **Conflict handling is timestamp-based, not collaborative merging.** Cloud/local merge selects the row with the newer `updatedAt`; this does not resolve simultaneous edits from two devices. Add version/concurrency tests before promising safe multi-device editing.
5. **Deletion tombstones are local state.** Test interrupted deletion sync, account switching, failed writes and stale tombstones. Do not change the existing deletion behavior during permission work without regression tests.
6. **No project-level creator sharing control is present in this path.** Current RLS gives the owner access; public sharing must be introduced as a separate server-checked policy, not by relaxing the existing owner policy.

## 3. Verified Supabase schema and RLS baseline

### Initial schema
Source: `supabase/migrations/0001_initial_schema.sql`, blob `b6af66802c1d3ea27bf0c80ffb6cf6f8421f8b35`.

The initial schema creates:
- `studio_projects`, owned by `user_id`;
- `studio_characters`, owned by `user_id`, optionally linked to `studio_projects`;
- `studio_scenes`, owned by `user_id`, linked to a project;
- `studio_media`, owned by `user_id`, optionally linked to a project;
- `profiles`.

RLS is enabled on these tables. The inspected policies restrict each row to the authenticated user's matching `user_id` (or profile ID). These policies are private owner boundaries; they are not a creator-sharing permission system.

### Cloud project and Storage migration
Source: `supabase/migrations/0005_cloud_projects_and_storage.sql`, blob `5e627c595aaf65967d77e47a2f2f6b9597a81766`.

The migration creates/extends `public.projects` with `owner_id`, project fields and `settings jsonb`; enables RLS; grants authenticated CRUD; and defines an all-operations policy requiring `auth.uid() = owner_id` for both USING and WITH CHECK.

It also configures bucket `studio-media` as private, with a 100 MiB configured limit and allowed image/audio/video MIME types. Object read/insert/update/delete policies require the first storage folder to equal the authenticated user's UUID.

These source definitions are positive evidence for a private owner-scoped baseline. They do **not** prove the live production project's applied migration history, current bucket flags, current policy definitions or real anonymous URL behavior. Those still require a read-only live inventory or isolated staging test.

## 4. Cross-project and linked-resource risk

The initial schema links characters, scenes and media to projects. The newer movie project payload also stores related content in a JSON settings field. Therefore:
- sharing one output must not implicitly expose its project, scenes, scripts, character profiles, voice settings, references or other media;
- a public card must be serialized from an explicit allowlist, never from the full project/settings row;
- collection membership or character-reference linkage must not confer permission to read the linked resource;
- project exports must authorize every included asset independently.

## 5. Immediate engineering gates

Before implementing creator permissions:
1. Verify live Supabase migration history and compare it with the repository migrations; the duplicate 0005 migration prefix remains a release blocker until reconciled.
2. Verify actual RLS policies and grants on `projects`, `studio_projects`, `studio_characters`, `studio_scenes`, `studio_media` and Storage objects.
3. Run two-account tests against a staging Supabase project: read, insert, update, delete, guessed IDs, account switching and direct Storage URL access.
4. Add project/settings serializer tests to ensure no public endpoint can leak the full JSONB payload.
5. Add concurrent-edit and interrupted-sync tests for cloud/local project reconciliation.
6. Keep public sharing, public media URLs, prompt disclosure and paid unlock disabled until the policy evaluator is implemented and independently tested.

## 6. Evidence and limitations

This audit is based on the inspected main-branch source blobs listed above. It did not query the live Supabase project, inspect production Storage objects, invoke provider generation, inspect customer data, change database state, or deploy anything. Candidate generator/gallery PRs are separate and must be reviewed against their exact current SHAs before integration.

**Conclusion:** main has a useful private owner-scoped foundation for projects and media storage, but it is not yet a unified creator-sharing platform. Preserve that boundary and layer any future sharing on top of explicit server-side permissions.
