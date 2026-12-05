# PWA Studio — consolidation register and branch retirement policy

**Date:** 2026-12-04  
**Owner-approved working direction:** gradually assemble the existing serious components into one coherent product, then retire redundant branches only after their work is safely integrated and verified.

## 1. The working plan (preserve this order)

This is the active project plan and must be used as the checklist for implementation and progress reporting:

1. Сверить все существующие ветки, PR, экраны, API и таблицы.
2. Утвердить общие технические связи между студиями.
3. Настроить единые карточки проекта, персонажа, голоса и медиаматериала.
4. Связать сценарий → генераторы → аудио → монтаж → экспорт.
5. Добавить публикацию работ и авторские права.
6. Подключить «Афишу», взаимодействие авторов и поддержку создателей.
7. Проверить безопасность, расходы и работу на телефоне.

This is a staged integration plan, not permission to merge all open PRs or delete branches in bulk.

## 2. Branch consolidation rule

The goal is to reduce branch sprawl progressively, but **not by deleting branches first**.

A branch may be retired only after all of the following are true:
1. Its unique changes have been identified and classified as useful, obsolete, superseded, or unsafe.
2. Useful changes have been ported into the chosen canonical integration branch or deliberately merged through an approved PR.
3. Dependencies and migration order are recorded; no stacked child PR is left pointing to a deleted or rewritten parent.
4. Focused tests and CI pass on the integrated result.
5. The integrated behavior is verified against the intended primary Supabase schema and staging environment where applicable.
6. No unique user content, generated sample, migration, reference, or commit is lost.
7. Open PRs are retargeted, merged, or closed with a clear explanation.
8. The branch is confirmed redundant and can be deleted without removing the only copy of any useful work.

Keep a branch while it is the only safe home of unique work. Do not delete a branch merely because a newer branch has a similar name or purpose. Prefer a small number of durable verticals and one canonical integration/release line, with short-lived fix branches only when needed.

## 3. Initial repository inventory — 2026-12-04

This is a first-pass map from GitHub branch and open-PR searches, not a complete semantic diff review. Branch search was queried by prefixes; exact parent/child relationships and file overlap still need comparison.

### 3.1 Integration and release checkpoints
- **PR #88 — integration/canonical-studio-assembly**: earlier canonical assembly/release checkpoint; its listed scope includes earlier security, creative-core, auth, media and UI verticals. It contains a very large integration surface and is not a safe merge candidate without renewed base, migration and CI review.
- **PR #2 — integration/clean-review**: large candidate integration of security/reliability, finance and generation foundation. It has a known conflict/compatibility history and must not be merged wholesale or treated as live schema.
- **PR #131 — docs/studio-integration-authorship-gallery-2026-12-04**: this architecture and consolidation documentation; draft, docs-only.

### 3.2 Character and Mini Cinema vertical
- **PR #129 — fix/character-library-canonical-schema-2026-12-04**: character library alignment with canonical characters and media assets; migration and branch stack need schema/CI review before adoption.
- **PR #7 / #39**: character-library foundations and private references; compare unique work against #129 before consolidation.
- **PR #42 / #43 / #44 / #45**: Mini Cinema casting, production cards, saved character links and handoff of scene prompts/references to image/video generators. Likely a coherent product vertical, but review as a dependency stack, not in arbitrary order.
- **PR #40 / #46**: saved character reference reuse and authenticated private reference proxy; compare with the current canonical media API and #129.

### 3.3 Private media vertical
- **PR #118**: private Media Library backend API on current main; strongest initial mainline candidate to verify as a shared foundation.
- **PR #122**: private Media Library UI and Mini Cinema asset links; depends on a compatible backend API and deliberately defers cloud project selection because Mini Cinema drafts are browser-local in that branch.
- **PR #30 / #33 / #34 / #36**: personal image gallery, favorites, collections and version history. Compare with canonical media assets and the private Media Library before deciding which functions become shared Media Library features and which remain image-specific views.
- **PR #57 / #59 / #60 / #62 / #66** and related PR #63–65: private generated-media ingestion, atomic repository, cleanup worker, generation job status/history. These are stacked and include SQL proposal dependencies. Do not transplant individual child branches without preserving the full verified dependency chain.

### 3.4 Generator and durable job vertical
- **PR #24** and branch feature/studio-generators-foundation: broad generator foundation; not assumed production-integrated.
- **PR #54 / #55**: legacy media compatibility and reconciliation of generator quote flow with the finance foundation. #55 warns that generator-specific quote/job contracts can bypass the candidate finance architecture.
- **PR #58 / #60**: proposed durable owner-scoped generation jobs/outbox and atomic media commit/cleanup SQL. Proposals require live-schema reconciliation and isolated PostgreSQL testing before any production migration.
- **PR #126 / #127 / #128**: atomic per-owner quota reservation and safe recovery of uncertain video submissions. Preserve with their stacked dependencies.
- **PR #123 / #124 / #125**: shared Supabase secret-key header compatibility and quote replay conflict handling. Review overlaps and select one canonical helper rather than duplicating fixes.
- **Graphify branch experiment/graphify-readonly-audit**: static code graph only; useful for locating dependency paths and duplicate logic, not runtime proof.

### 3.5 Other important verticals
- **Kati voice/live test PRs #112 / #113 and related branches**: keep separate from production video/audio integration until microphone, consent, cost and runtime behavior are verified.
- **Kati memory PRs #130 / #73 etc.**: distinct assistant-memory scope; preserve Kati companion role and separate Pixel production-work budgets.
- **Owner finance / Pixel Work PRs #48, #76–#87**: separate owner/agent operational budget and customer-generation wallet. Do not collapse these ledgers.
- **Community profile/moderation/security PRs**: foundations for creator identity and safety, but a profile directory is not proof of a published-work feed, creator tips or boost payments.

## 4. Initial recommended integration order

The order prioritizes substantial reusable foundations and minimizes duplicated work.

### Track A — shared private media foundation
1. Verify PR #118 against current main, live primary Supabase schema, storage bucket and owner-isolation tests.
2. Verify PR #122 against #118; confirm browser account-switch handling, upload/preview/download and Mini Cinema asset-ID handoff.
3. Compare #30/#33/#34/#36 image gallery features and move compatible collection/favorite/version behaviors onto the canonical media asset model without duplicating original files.
4. Integrate only after CI and staging upload/list/download roundtrip pass.

### Track B — character and scene continuity
1. Compare #129 with #7/#39/#40/#42–46.
2. Confirm one canonical character schema and one private media-reference relationship.
3. Preserve scene cards and current Mini Cinema project snapshots.
4. Ensure a character reference is passed by canonical asset ID through the authenticated backend; never expose a raw private storage path.
5. Test account switching, cross-owner denial and no accidental source deletion.

### Track C — durable generator pipeline
1. Reconcile generator branch with the existing finance/quote architecture before porting routes.
2. Choose one canonical job, quote, reservation, ledger and outbox contract.
3. Integrate provider adapters only after the canonical media ingestion contract is settled.
4. Preserve quota reservation, idempotency, uncertain-provider recovery and cleanup safeguards.
5. Run disposable PostgreSQL integration tests and staging provider tests with bounded spend.

### Track D — project-to-export handoff
1. Map Mini Cinema's local draft/project model against backend projects and scenes.
2. Introduce a versioned project brief and canonical IDs through compatibility adapters.
3. Connect script/scenes → character/voice assignments → generator jobs → private media assets → editor timeline → export.
4. Keep browser-local drafts working until cloud persistence is proven; do not upload fake project IDs.
5. Add regression tests for old projects and account switching.

### Track E — publication and creator economy
1. Reuse verified creator profiles and moderation foundation.
2. Add explicit publication records and public derivatives with rights/consent snapshots.
3. Build «Афиша» interactions only after public/private serializers and report flows pass.
4. Add tips/boosts only after payment, refund, fraud, tax and payout rules are tested in sandbox.

## 5. First implementation milestone

**Milestone 1: verify and consolidate the private Media Library + Mini Cinema asset handoff.**

Why this first:
- It is a serious shared component used by multiple studios.
- It reduces duplicate storage and inconsistent asset handling.
- It provides stable asset IDs required by character references, generation outputs, editor tracks and future public derivatives.
- It can be verified without first enabling creator payments or a public social feed.

Acceptance criteria:
- One canonical owner-scoped media asset record and private storage object.
- Upload/list/detail/preview/download work through authenticated API.
- Browser never receives service-role keys or raw storage paths.
- Mini Cinema attaches existing media by canonical asset ID without copying/deleting the original.
- Account switch clears stale UI requests and preview object URLs.
- File size/MIME/signature and owner/path checks are enforced server-side.
- Existing local drafts and generated samples remain intact.
- CI passes and staging roundtrip is recorded before considering merge.

## 6. First technical inspection results — private Media Library

The first concrete integration slice has now been inspected at file and commit-graph level.

### 6.1 PR #118 backend and PR #122 frontend are a clean stack
- Backend branch: feat/private-media-api-mainline-2026-12-04.
- Frontend branch: feature/private-media-library-ui-final-2026-12-04.
- Comparing frontend branch to backend branch shows exactly **4 commits ahead, 0 behind**, with only four additional files: app.js, index.html, styles.css and the frontend contract test. This is a clean vertical relationship; the frontend adds the UI layer on top of the backend without duplicating the backend service files.
- Comparing PR #118 branch with main shows 25 commits ahead and 1 behind, with 17 changed files.
- Comparing PR #122 branch with main shows 29 commits ahead and 1 behind, with 21 changed files.
- This makes #118 → #122 the first candidate stack to verify, not an automatic merge approval.

### 6.2 What the inspected code already provides
- Backend service uses owner-scoped media metadata reads.
- Upload validates file signatures and size, uses server-generated owner-scoped object paths and writes to private studio-media storage.
- Download looks up asset by both asset ID and verified owner, validates owner-prefixed path and streams through backend with a size cap.
- Public-facing metadata serializer filters private storage paths, URLs, tokens and other sensitive fields.
- UI uses backend media endpoints rather than direct browser Storage access.
- Account changes invalidate pending media requests and revoke preview object URLs.
- Mini Cinema attaches private media by canonical asset ID and keeps display snapshots in local draft state.
- Cloud project association is intentionally deferred in the UI because the inspected Mini Cinema draft model is browser-local and no verified cloud project persistence API was available in that slice.

### 6.3 Remaining blockers before integration
- PR #118's own description says isolated staging upload/list/download and two-user cross-owner roundtrip have **not** been completed.
- Metadata-failure compensation needs a staging test.
- Upload malware/content inspection and shared atomic rate limiting are follow-ups before broad exposure.
- Need confirm how the current mainline's creator/profile/account-switch code composes with the UI changes.
- Need verify that all expected MIME types, size caps and storage bucket constraints match the current live primary project without writing to it.
- Do not add project_id to browser upload until cloud project ownership/persistence is implemented and verified.

### 6.4 PR #129 is not a small follow-up
Comparisons show the character/generator candidate branch is **294 commits ahead and 10 behind main**, with 55 changed files; compared with the private-media UI branch it is 294 ahead and 38 behind. It contains generator providers/services, character services, canonical media adapter, UI changes and migrations. It must be treated as a separate large candidate stack and decomposed/reconciled by vertical; do not merge it wholesale into the first media milestone.

### 6.5 Current decision
Proceed with the #118 → #122 vertical as the first integration candidate. Keep it unmerged until isolated staging validation and CI evidence are complete. Reconcile #129's canonical media adapter with the already-established media API contract before choosing which generator/character components to port next. No branch deletion yet.

## 7. Status vocabulary

Every feature and PR must be labelled with one of:
- **LIVE-VERIFIED** — verified in the intended deployed environment.
- **MAIN-CODE** — present in current main source, but not necessarily runtime verified.
- **CANDIDATE-PR** — implemented in an unmerged branch/PR.
- **PROTOTYPE** — proof of concept or isolated test.
- **DOCS-ONLY** — design/specification only.
- **PLANNED** — not implemented.

Never describe a candidate or documentation item as already deployed.

## 8. Safety boundaries

- Primary Supabase project only after explicit target confirmation; never touch the separate Mirror project.
- No production SQL, schema changes, Storage mutations, Render deployment, billing activation or paid provider calls as part of a read-only inventory.
- No branch deletion, force-push, history rewrite, bulk PR merge or mass close in this phase.
- Preserve user-generated sample media and all recoverable project drafts.
- Keep secrets out of repository files and client code.
- A clean branch strategy is an outcome of verified integration, not a shortcut around it.


## 9. Character integration status — correction and explicit gap

Do not treat the character work as complete.

The earlier avatar work covered a **limited set of 9 standard 2D profile avatars** (people/portraits, fantasy, animals, robots, cartoon, space, nature, abstract and the assistant character Kitty/Katti) with selection/preview/reset and profile display described in a feature branch. This is not evidence that the full 2D character library, Mini Cinema character system, reusable character assets or all planned character categories are integrated into main or connected end-to-end.

**3D characters are not integrated.** The earlier UI only had a “3D · скоро” placeholder; no verified real 3D model catalogue, model storage/reference contract, viewer, animation/rig support or 2D↔3D identity continuity was established.

Required follow-up before marking the character vertical complete:
1. Re-inventory every 2D character/avatar asset and UI category across main and candidate branches; distinguish profile avatars from reusable story/production characters.
2. Identify which 2D characters/assets are actually present in main, which exist only in unmerged PRs/branches, and which are still planned. Preserve all sample images and source assets.
3. Reconcile character-library PRs (#7, #39, #129) with Mini Cinema casting/scene handoff (#42–46) and private media (#118/#122); do not create duplicate character or media tables.
4. Define one canonical character record with owner, display identity, description/personality, visual references, optional voice assignment, and links to projects/scenes. Store private references through canonical media asset IDs, not public storage paths.
5. Add the 3D track as **PLANNED / NOT INTEGRATED** until real models, secure asset storage, a usable viewer, model format/size validation, and runtime tests are present.
6. Preserve the user's requirement that the assistant character has one consistent identity across 2D and 3D; do not assume the 2D and 3D designs are already matched.
7. Test character selection and continuity across profile, Mini Cinema, scene cards, image/video generation, account switching and owner isolation.

Status summary:
- Standard 2D profile avatar subset: **CANDIDATE/BRANCH-IMPLEMENTED; mainline and complete-catalog status must be reverified**.
- Full 2D reusable character library and production handoff: **PARTIAL / NOT YET VERIFIED COMPLETE**.
- Real 3D character catalogue and viewer: **PLANNED / NOT INTEGRATED**.
- Consistent assistant identity across 2D and 3D: **REQUIREMENT; NOT YET VERIFIED**.

This correction supersedes any broad wording that could imply “characters are integrated” merely because a small set of profile avatars exists.


## 10. Creative asset libraries — 2D, 3D, voices and phonotheque

The product must have three coordinated library areas, not just a character picker:

### 10.1 Character libraries
- **2D character library** — profile avatars and reusable production/story characters are distinct views/types, but share canonical character identity and media references.
- **3D character library** — real 3D models, not a “coming soon” placeholder. Model records must track format, preview image, model asset ID, polygon/texture/animation metadata where available, compatibility and validation status.
- A character card should contain: name, portrait/preview, short description, role/type, style, visual traits, personality, owner/creator, tags, reference media IDs, optional voice ID, allowed uses/rights, project/scene links, version and status.
- Character variants (outfits, expressions, age/stage, 2D/3D representations) must remain linked to one canonical character where they are genuinely the same identity; distinct characters must not be merged just because they look alike.
- Kati's identity continuity across 2D and 3D is a specific acceptance requirement.

### 10.2 Voice library
A searchable voice library with reusable voice cards, separate from character records:
- voice name and provider/model;
- language(s), locale and accent;
- voice type (female/male/childlike/character/neutral — descriptive presets, not demographic inference);
- timbre, pitch/range, pace, emotional styles and speaking use cases;
- sample audio preview and preview script;
- supported TTS modes, pronunciation/dictionary support, streaming/latency and format limits;
- provider availability, free/paid status and estimated per-use cost where verified;
- consent/voice-cloning authorization, usage restrictions, attribution and license;
- status (available/test-only/disabled) and last verification date.
A character may select a voice by canonical voice ID. Do not store provider API keys or private credentials in cards or client code. Cloned or user-supplied voices require explicit documented consent and rights.

### 10.3 Phonotheque — music and sound library
Create a dedicated **Фонотека** for background music, sound effects and natural/ambience recordings. Organize it with searchable collections:
- Background music: cinematic, orchestral, piano, strings, electronic, ambient, jazz, tango, folk/world, uplifting, dramatic, suspense, calm and children's/family-safe.
- Orchestra and instruments: full orchestra, strings, brass, woodwinds, percussion, solo instruments, ensembles, stingers and transitions.
- Nature and ambience: forest, wind, rain, thunder, river, sea, waves, fire, footsteps on natural surfaces, day/night ambience.
- Animals and birds: species/animal group, bird calls and song, farm/wild animals, insects; record species/source only when known and verified.
- Everyday and cinematic SFX: doors, vehicles, city, household, machinery, impacts, movement, whooshes, UI sounds and scene transitions.
- Voice/audio assets: narration, dialogue, room tone and user-owned recordings should be filterable without confusing them with licensed music or SFX.

Every phonotheque card should include: title, category/subcategory, preview/waveform, duration, loopable flag and loop points where applicable, BPM/key only when known, mood/energy, instruments/source, tags, language if vocal, loudness/technical format, creator/source, license/rights, attribution requirements, permitted use (personal, commercial, social, film), restrictions, owner/public-private status, canonical media asset ID, version and moderation/verification status. Never invent species, recording source, license, BPM or key; unknown values remain unknown.

### 10.4 Shared library card and asset architecture
- Use one canonical private media asset record/storage object for each uploaded/generated source file; library cards reference it by asset ID. Do not copy the same original audio/image/model into separate buckets for each library.
- Keep domain metadata in typed records (character, voice, sound/music item) linked to the canonical media asset; do not overload the generic media table with every domain-specific field.
- Common card behavior: preview, search, filters, favorites, collections, creator/source, rights, version history, report/disable, and “use in project” action.
- Filters must include category, style/mood, duration, language, creator, license/usage rights and availability. Search should support tags and synonyms.
- “Use in project” adds a reference/assignment to a scene, character, timeline or narration track; it must not duplicate or delete the original library asset.
- Public catalogue visibility must be separate from private source storage. Public previews/derivatives must not expose private source paths or owner metadata.

### 10.5 Workflow integration and acceptance
1. A scene/project can assign a character, voice, music bed and sound effects using stable IDs.
2. Timeline placement supports start/end, trim, gain/volume, fades, loop, mute and track grouping; preserve source asset and non-destructive edits.
3. Music ducking under dialogue/narration and basic mixing/export loudness checks are planned requirements; do not claim implemented until tested.
4. Search/preview must work on mobile with low-bandwidth-friendly previews; full source downloads remain permission-controlled.
5. Verify rights before generation/publication/export; retain license and consent snapshots with published works.
6. Preserve existing samples and local drafts. Do not bulk-download or re-upload provider catalogues without license permission.

Status:
- 2D character library: **PARTIAL / inventory and integration required**.
- 3D character library: **PLANNED / NOT INTEGRATED**.
- Voice library with reusable metadata cards: **PLANNED / must be audited against existing TTS/HeyGen work**.
- Phonotheque (music, orchestra, animals, birds, nature and SFX): **PLANNED / NOT INTEGRATED until catalogue and workflow are verified**.
- Shared card model and project/timeline assignment: **ARCHITECTURE REQUIREMENT; implementation to be verified**.

## 11. One shared creative space — studios as rooms, one working fund

**Owner-approved product principle, recorded 2026-12-04:** PWA Studio is one shared creative space — conceptually, one large room with doors into specialized studios. The studios are not separate applications, disconnected products, or independent asset silos. Each door opens a focused workspace within the same connected environment.

### 11.1 One space, specialized rooms

Each studio may have its own tools, controls and workflow, while sharing the same account, project context, permissions, creator identity and working resources. Moving between rooms must not require recreating a project, re-uploading the same source, or manually rebuilding character and voice assignments.

The room/workspace map is extensible. Current and proposed rooms include Mini Cinema, 2D and 3D creation, image and video generation, audio/voice, music, script and scenes, editing, advertising/social content, education/coaching, Prompt Studio and «Афиша». This list is a product map, not a claim that every room is already implemented.

### 11.2 One shared working fund

The shared libraries form the **PWA Studio working fund** — a common, reusable pool of creative resources available to authorized studios and projects:

- characters and visual identities (2D and 3D);
- voice profiles, recordings and authorized voice assets;
- the Phonotheque: music, orchestral pieces, instruments, sound effects, nature ambience, animal and bird sounds;
- images, video, textures, models and other media;
- prompts, templates, scene elements, reusable settings and production starting points.

A studio can find and use an eligible resource from the fund, create a new resource, or add a permitted result back to the fund. Reuse must respect ownership, visibility, licensing, consent and project permissions. Private resources remain private unless their owner explicitly shares or publishes them.

### 11.3 Canonical resource, many permitted uses

**Non-negotiable rule: one shared fund, not duplicate libraries in every room.**

- Keep one canonical asset and stable ID for each original source file.
- Use typed domain cards for characters, voices, music and sound items, models, templates and other resource types; link them to canonical media assets rather than copying originals.
- Let each studio present its own relevant view, filters and actions over the same authorized resources.
- Record project/scene/timeline assignments by stable IDs. Reuse creates a reference or assignment, not a second original file.
- Keep private originals, public previews/derivatives, rights and consent records distinct.
- Preserve versions and provenance so a resource can be updated without silently changing an already-published work or a frozen project snapshot.

### 11.4 Shared navigation and cross-room continuity

The application shell should make it clear that users remain inside one PWA Studio environment as they move between rooms. A shared project context and consistent resource picker should be available where relevant. A user should be able to move from script to character/voice selection, generation, audio, editing and export without losing the project or manually transferring files.

The shared working fund is a product-level concept. Its technical implementation must be verified against the repository, candidate PRs and primary Supabase schema; this document does not assert that every library, room or cross-room handoff is already live.

### 11.5 Acceptance checks

1. A resource created or added through one authorized studio can be found and reused in another eligible studio by its canonical ID.
2. Reuse does not duplicate, expose or delete the original asset.
3. Ownership, private/public visibility, licensing, voice/likeness consent and access controls remain enforced across every room.
4. Project and scene assignments survive navigation between studios and are recoverable after refresh when the project is durably saved.
5. New resource types can be added to the shared fund without creating a separate disconnected storage system.
6. The mobile experience preserves the shared-space navigation and provides usable previews and resource selection.
7. Existing generated examples, user uploads and local drafts remain intact during consolidation.

**Status: OWNER-APPROVED ARCHITECTURE PRINCIPLE / DOCS-ONLY RECORD.** The shared working fund and room-based experience are approved product direction; implementation coverage remains subject to the staged technical audit and integration gates above.
