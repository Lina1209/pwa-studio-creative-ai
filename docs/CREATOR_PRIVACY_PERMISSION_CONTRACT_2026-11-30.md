# Creator privacy and permission contract — repository reconciliation

Date: 2026-11-30  
Status: architecture/audit document only; not an implementation or production authorization.

## Executive decision

PWA Studio should have one consistent creator-controlled permission model for every creative asset: image, video, audio, voice recording, script, scene, character, project, prompt and prompt version.

**No public visibility, copying, downloading, reuse, remix, embedding, or paid access is implied by uploading, generating, saving, adding to a collection, or publishing a related output.** Each permission must be explicit, independently stored, versioned, and checked by the server on every relevant request.

Private is the default. The creator may hide, share freely, share with selected people, allow viewing only, enable downloads or reuse, set conditions, or revoke future access. Revocation cannot retrieve copies already downloaded or recorded outside the platform.

This document does not create or apply database migrations, change production, or make unmerged PRs live.

## 1. Repository facts verified

### Current `main`

- The inspected `main` migration `0001_initial_schema.sql` already creates `public.studio_characters` with `user_id`, `project_id`, `name`, `description`, `reference_image_path`, `voice_settings` and timestamps.
- The inspected `main` migration `0005_cloud_projects_and_storage.sql` creates owner-scoped `projects` and a private `studio-media` Storage bucket with per-user folder policies. It does not create the newer `media_assets` registry.
- The inspected `main` API has community/profile, messages, notifications and reports, but the current `main` snapshot inspected here does not include the later image gallery / media asset service.
- The current `main` baseline therefore does not yet prove that a complete, unified public/private media-sharing feature exists.

### Unmerged candidate work — do not describe as live

- PR #24 proposes `generation_jobs` and `media_assets`. Its job row stores the full prompt in `generation_jobs.prompt`; asset metadata is JSONB. The candidate `media_assets` table has owner, bucket, object path, MIME, size, metadata and timestamps, but no creator visibility or reuse-permission model.
- PR #30 proposes an authenticated owner-scoped image gallery. It filters assets by the signed-in owner and checks the owner path. The gallery response includes `metadata.prompt` for the owner. This is acceptable only as the owner's own private view; it must never be reused as a public response serializer without an explicit field allowlist.
- PR #33 adds private owner-scoped favourites as a relation; it does not publish assets.
- PR #34 adds private owner-scoped collections and membership relations; membership changes do not delete the source asset.
- PR #35 adds collection browsing. Its route is authenticated and owner-scoped in the candidate branch.
- PR #39 proposes a character library, but its migration attempts to create `public.studio_characters` with a different shape from the table already created by `main` migration `0001_initial_schema.sql`. Since it uses `CREATE TABLE IF NOT EXISTS`, it will not reconcile the existing table; subsequent indexes on `owner_id` can fail. This is a migration blocker. Reconcile with the existing table or choose a new non-conflicting table name in a forward-only migration; do not rename or rewrite an applied migration.
- PR #46 proposes an authenticated backend proxy for private image references to avoid browser-side Storage CORS. Its candidate code checks owner, bucket, kind, path prefix, MIME and byte limits. It does not yet establish creator-public sharing, signed download policy, full content-signature validation, or a real Storage round-trip.
- PRs #24–#46 are separate draft/stacked branches and are not automatically part of `main`. Their migrations and APIs are not production-ready merely because code exists in a PR.

## 2. Data model direction — avoid duplicate asset systems

Do not create a second generic media table if `media_assets` from the generation foundation is selected as the canonical registry. First reconcile the candidate stack and live schema. Preserve legacy `studio_media` and `studio_characters` compatibility.

Conceptual records needed after reconciliation:

1. **Canonical asset** — existing `media_assets` if safely adopted; stable ID, owner, media kind, private bucket/path, verified MIME/size/hash, metadata and provenance.
2. **Prompt version** — separate versioned prompt record linked to owner, generation job and resulting assets. The generation job may retain an immutable execution snapshot, but a public gallery must never serialize that private prompt field by default.
3. **Permission policy** — versioned creator decision, scoped to asset or prompt version, with audience, allowed actions, conditions, effective time and revocation time.
4. **Explicit grants** — optional recipient-specific grants, such as a named person or collaborator, with narrowly defined actions and expiry.
5. **Permission event history** — append-only record of policy changes, grants, revocations, downloads/unlocks and admin interventions. Do not store private prompt text in routine event logs.

Potential action vocabulary: `view_preview`, `view_original`, `download_preview`, `download_original`, `copy_prompt`, `save_reference`, `repost`, `embed`, `remix`, `commercial_use`, `share_link`. Actions must not be inferred from one another.

Potential audience vocabulary: `private`, `selected_users`, `followers`, `unlisted_link`, `public`. Unlisted links are bearer access and must be revocable, unguessable, scoped, rate-limited and preferably expire.

Do not finalize SQL types, foreign keys or table names until the live migration ledger, actual database schema and selected generation PR chain are verified.

## 3. Permission rules

- New assets, projects, prompts, characters and collections are private by default.
- Publishing an output never publishes its prompt, negative prompt, seed, hidden settings, source references or private project/scene notes.
- A collection is a private organizational relation unless the owner separately publishes the collection and separately authorizes each contained asset for that audience.
- A character reference linked to a project remains private unless the character owner explicitly shares it. Reusing a reference in a generation job does not grant the job's viewers access to the original.
- Likes, favourites, follows, comments, saves and sharing links are separate social actions; none grants original-file or prompt access.
- Preview, original view, preview download, original download, prompt copy, remix, repost, embed and commercial use are independent permissions.
- A credit unlock must state exactly what is unlocked, for whom, for how long, and under what reuse licence. Credits are not cash, royalties or creator payout.
- A free named share must be possible without forcing payment.
- Revocation blocks future requests and invalidates active short-lived access where technically possible. Explain that downloaded copies, screenshots and recordings cannot be recalled.
- Admin access to private assets/prompts is denied by default; exceptional access must be purpose-limited, authorized and audited.

## 4. API and storage requirements

- Every private/public endpoint derives identity from the authenticated server-side session; never trust client-supplied owner IDs.
- Every object lookup verifies both asset ownership and permission to perform the requested action.
- Use private Storage buckets for originals. Public preview derivatives, if any, are separate assets with their own watermark and permission policy.
- Never expose permanent Storage object paths or service-role credentials. Use short-lived, narrowly scoped URLs or authenticated streaming.
- Public serializers use explicit allowlists. Never serialize raw `metadata`, generation-job rows, prompt fields, private file names, or arbitrary JSONB wholesale.
- Apply the same authorization to HTML pages, REST endpoints, signed URL creation, download endpoints, thumbnails, exports, search indexes, social cards, analytics and cached responses.
- Set private responses to `private, no-store` where appropriate; avoid CDN/public caching of private content. Purge caches when access is revoked.
- Validate file signatures in addition to claimed MIME type. Enforce size, dimensions, duration, codec and decompressed-size limits. Quarantine suspicious uploads.
- Never fetch arbitrary third-party URLs automatically. Explicit import must pass SSRF protections and a rights/permission confirmation; otherwise save only a link/reference.
- Do not promise absolute copy prevention. Once displayed to a recipient, content can be captured externally.

## 5. Prompt privacy and authorship

- The prompt is a first-class private creative asset, not public metadata.
- Keep prompt text private even when its output is public unless the author explicitly chooses a disclosure level.
- Disclosure choices: hidden; short summary; selected excerpt; full prompt; full prompt with copy/reuse permission. Disclosure and reuse are separate.
- Capture a creator-selected origin declaration: written by creator; creator-written with AI assistance; AI-generated then creator-edited; AI-generated mostly unedited; adapted from a template/source; collaborative; unknown/not declared.
- This declaration is a provenance statement, not an automated legal conclusion. Do not infer authorship from AI detectors.
- Store prompt versions, timestamps, contributor declarations, optional AI tool/model involvement, source/template attribution, content hash and links to generation jobs/outputs.
- Prompt licences separately state view, copy, template, adaptation/remix, attribution, commercial use and payment conditions.
- Preserve parent prompt/source lineage where licence requires it. Attribution alone is not permission.

## 6. Migration and integration gates

1. Freeze new privacy-related migrations until the live Supabase project and migration history are verified.
2. Select one canonical generation/media foundation; reconcile PR #24/#26 migration numbering and the PR #25 `0014` collision before applying anything.
3. Resolve the PR #39 `studio_characters` table-name/shape conflict with main `0001`.
4. Confirm whether legacy `studio_media` rows exist and define a non-destructive mapping to the canonical asset registry. Never move/delete originals as part of metadata migration.
5. Confirm all existing media and prompt endpoints, including gallery, references, collections, character library, jobs, downloads and exports.
6. Design a single authorization service/policy evaluator and explicit response serializers; avoid scattered UI-only checks.
7. Build isolated test databases from both empty schema and a representative populated legacy schema.
8. Run two-account, guest, unauthenticated, blocked-user, suspended-user, expired-link, revoked-link, private-prompt and admin-boundary tests.
9. Run real staging Storage tests for private originals, previews, signed URLs, revocation, wrong-owner denial, MIME spoofing and byte limits.
10. Only after all gates pass: review a minimal additive migration, obtain explicit owner approval, then separately approve any production application.

## 7. Required acceptance tests

- User B and guests cannot discover or retrieve User A's private asset, prompt, collection, character or project by ID, guessed path, search, direct API or signed URL.
- Publishing an image/video/audio output does not publish its prompt or source references.
- A public preview does not grant original download.
- A visible prompt does not grant copy, remix or commercial rights.
- Every allowed action works only for the selected audience and is denied for all others.
- Permission revocation blocks subsequent API access and expires/rejects old links within the documented lifetime.
- Collections/favourites never duplicate or delete original media.
- Legacy media and character records remain intact after migration.
- Public responses contain only explicitly approved metadata; no prompt, filename, private path, internal IDs or private profile details leak.
- Credit unlocks are quote-first, explicit, idempotent and scoped to the stated item/action.
- Creator authorship declaration changes are timestamped and auditable.
- Admin access to private content is denied unless a specific audited exception is approved.
- Screenshots/downloads already obtained externally are clearly outside the platform's revocation guarantee.

## 8. Source PRs reviewed

- PR #24 — generation jobs and media asset foundation (candidate schema).
- PR #30 — personal image gallery.
- PR #33 — private image favourites.
- PR #34 — personal image collections.
- PR #35 — collection browser.
- PR #39 — private character library (migration conflict identified).
- PR #46 — authenticated private image reference proxy.
- Main migrations `0001_initial_schema.sql` and `0005_cloud_projects_and_storage.sql`.

All findings are repository-source observations. No live Supabase query, migration, production database write, media deletion, provider call, secret change, merge or deployment was performed.
