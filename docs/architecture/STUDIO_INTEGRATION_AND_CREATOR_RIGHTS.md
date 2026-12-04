# PWA Studio — integrated studios, creator rights, and public works platform

**Date:** 2026-12-04  
**Status:** architecture specification / staged implementation plan; not a claim that all features are live.

## 1. Product decision

PWA Studio is one connected creative production platform, not a collection of isolated generators. Every workspace must operate on shared projects, reusable assets, characters, voice profiles, permissions, provenance, and export records. A creator may move from an idea or script to images, scenes, voice, music, video, editing, export, and (only by explicit choice) publication.

The public works area is provisionally called **«Афиша»**. This is a working label, not a final naming decision. It is a public discovery and creator-portfolio surface, not the private media library and not a generic chat community.

## 2. Canonical workspace map

| Workspace | Purpose | Shared records / handoff |
|---|---|---|
| Prompt Studio | Develop, version, test, and protect prompts | project, prompt version, generation brief |
| Script & Scenes | Story, lesson, ad brief, narration, storyboard, shot list | project, scene, character, dialogue, voice assignment |
| Character & Avatar Library | Reusable fictional characters and consented likenesses | character, reference asset, likeness consent/provenance |
| Image Studio | Generate/edit stills, covers, storyboards, product images | media asset, generation job, source lineage |
| Video Studio / Mini Cinema | Scene clips, ads, lessons, talking presenter, short social videos, films | scene, clip asset, character, voice, job |
| Audio Lab | TTS, voice, recording, music, sound effects, isolation/dubbing | voice profile, audio asset, track, consent |
| Video Editor | Timeline, tracks, captions, transitions, audio mix, render/export | project version, edit decision list, export asset |
| Media Library | Private source-of-truth for a user's reusable and generated media | media asset, collections, versions, rights |
| Creator Profile | Public identity, biography, portfolio settings | user profile, visibility and contact preferences |
| «Афиша» | Public works, discovery, creator cards and interactions | publication, public derivative, creator profile |
| Notifications | Events from jobs, comments, follows, moderation and payments | notification event |
| Moderation & Safety | Reports, review, restrictions, anti-spam, appeals and audit | report, moderation case, audit event |
| Owner Finance | Provider costs, customer wallet, orders, refunds, creator support accounting | separate ledgers and reconciliation |

All workspaces must use a shared navigation shell and common project context, but each keeps its own focused controls. Do not build duplicate, disconnected asset stores.

## 3. Shared technical model

### 3.1 Core entities (proposed canonical contract)

- `projects`: owner, title, project type, status, timestamps and current version.
- `project_versions`: immutable snapshots or version references for recoverable edits.
- `scenes`: ordered scene records linked to a project.
- `characters`: reusable fictional or consented character profiles.
- `voice_profiles`: provider-neutral voice identity and settings; never store provider secrets here.
- `media_assets`: canonical private asset record: owner, project, type, storage object key, MIME, size, checksum, metadata, source lineage, moderation state, rights/provenance.
- `generation_jobs`: durable job, quote/reservation reference, provider/model, status, attempts, timestamps and sanitized result metadata.
- `asset_derivatives`: public preview, thumbnail, waveform, caption file or export derivative; separate from private original.
- `publications`: explicit publication record connecting an owner-owned asset/project version to a public derivative and publication settings.
- `publication_rights`: license/permission snapshot and scope granted by the creator for that publication.
- `publication_interactions`: likes/reactions, comments, replies, bookmarks, follows; each operation authenticated, rate-limited and auditable where needed.
- `creator_support_events`: tips/boosts and their payment/refund state, separate from generation credits.
- `reports` / `moderation_cases` / `moderation_events`: public-content and account safety workflow.

These are logical contracts, not a statement that all tables exist. Before migrations, reconcile exact names and columns with the live primary Supabase project. Do not assume candidate migrations or PR schemas are applied.

### 3.2 Source of truth and identifiers

- A media asset has one canonical owner and stable ID. Workspaces refer to that ID; they do not copy the original file into independent module-specific stores.
- Projects, scenes, characters, voice profiles, jobs, and assets are linked by IDs, not by display names or browser-supplied ownership.
- Storage remains private by default. Public publication uses a generated derivative or explicitly approved public object, never a raw private storage path or a long-lived signed URL.
- Provider job IDs and voice IDs are namespaced by provider; provider credentials remain server-side.
- A publication references an immutable project/asset version. Later private edits do not silently change an already-published work; the creator explicitly publishes an update or replaces the publication version.

## 4. Creator authorship, ownership, and rights

### 4.1 Ownership baseline

- The creator retains ownership/rights they actually hold in their uploaded source material and original creative contributions, subject to applicable law and provider terms.
- PWA Studio must not claim ownership of creator works merely because it stores, processes, or displays them.
- AI output rights and commercial-use permissions vary by provider, model, account plan, source material, and jurisdiction. Do not promise universal copyright protection or exclusive ownership.
- Each work should preserve provenance: human-authored source, AI-assisted/generative steps, provider/model where safe to disclose, uploaded references, and consent/license declarations.
- A creator must be able to keep a work private, publish it, unpublish it, archive it, or delete it subject to narrowly documented legal/safety retention requirements.

### 4.2 Publication permission

Publication is opt-in and separate from generation. The publish action must show a clear preview of:
- what will be public (title, description, cover, selected media, author profile);
- whether downloads are allowed;
- whether remix/reuse is allowed and under what license;
- whether the prompt, source images, voice samples, project files or production metadata remain private (default: private);
- whether the work may be used in platform promotional materials (default: no, separate opt-in).

No public card serializer may reuse the private media-library serializer: generation prompts and sensitive metadata must never leak into public cards.

### 4.3 Rights and consent record

For each publication, preserve a versioned declaration:
- creator/owner ID and publication version;
- rights basis: original work, licensed material, public-domain material, permitted AI output, or other documented basis;
- license selected for viewers (all rights reserved / view-only / download permitted / remix permitted with conditions);
- third-party assets and attribution requirements;
- voice/likeness consent where real people are represented;
- provider terms snapshot or reference/version where available;
- publication timestamp and later changes/revocation events.

This record is evidence of the creator's declaration, not a legal determination that the declaration is true.

### 4.4 Real-person likeness and voice

- Voice cloning, face/likeness replication, and digital doubles require explicit, verifiable consent from the person represented or a documented lawful authorization.
- Consent must be purpose-scoped, revocable for future processing where feasible, and linked to the exact voice/reference asset.
- Do not treat an uploaded file as proof of consent.
- Provide deletion and disable controls; retain only the minimum audit record needed to establish the prior permission and its revocation.
- Fictional characters and real-person digital doubles must be distinguishable in metadata and user-facing controls.

## 5. «Афиша»: public creator works

### 5.1 Public card

Each card may show:
- cover/preview derivative;
- title and short description;
- creator display name and public profile;
- category (film, ad, lesson, lecture, narration, music video, social short, illustration, etc.);
- duration/format and publication date;
- rights badge and permitted actions;
- like/reaction, comment, bookmark, share and follow controls where enabled.

Do not show private prompts, source files, private voice samples, provider keys, internal cost metadata, signed storage URLs, or unpublished project details.

### 5.2 Interaction model

- Reactions/likes: one idempotent reaction per user and target, with server-side rate limits and anti-abuse checks.
- Comments/replies: authenticated users only for posting; validation, rate limits, report, hide/delete and moderation states.
- Follows: explicit follow/unfollow, privacy setting and notification preference.
- Bookmarks: private to the bookmarking account.
- Share: stable public publication URL, not private storage URL.
- Creator profile: public/private and directory listing are separate settings.
- Counters: derive from trusted records; protect against bots, repeated toggles and coordinated manipulation.

### 5.3 Creator support and promotion

Tips and paid boosts are separate from generation credits:
- tip = voluntary support for a creator;
- boost = paid promotion/discovery placement with a clearly described duration and scope;
- generation credit = prepaid/allocated provider usage and never a tip.

Before enabling payments, define currency conversion, provider/payment fees, refunds, chargebacks, tax/legal responsibilities, payout eligibility, fraud review and owner reconciliation. Do not display an amount as creator earnings until the payment is settled and reconciliation rules are clear. Do not promise payouts before the payment provider and legal flow are verified.

## 6. Technical integration across studios

### 6.1 Canonical handoff

1. Creator chooses a project goal/template (film, ad, course, lecture, social short, narration, etc.).
2. A structured brief is created with audience, platform, duration, aspect ratio, language, tone, CTA, rights constraints and budget/credit ceiling.
3. Script & Scenes produces a versioned script, storyboard and scene plan.
4. Character Library and Audio Lab provide reusable character/voice IDs; creator can override AI suggestions.
5. Image/Video/Audio generators create durable jobs and private assets through provider-neutral adapters.
6. Editor references assets by ID, assembles tracks and produces a versioned export.
7. Media Library stores private originals, derivatives and lineage.
8. Creator reviews rights/provenance and explicitly publishes a selected version to «Афиша».
9. Notifications, moderation, analytics and creator support react to publication events without bypassing permissions.

### 6.2 Shared project brief fields

Use a versioned schema with:
- `goal_type`: film | advertisement | education | lecture | narration | presenter | coaching | social_short | music_video | product_demo | other;
- audience, platform, CTA, language, tone, duration target, aspect ratio;
- script/scene references and character/voice assignments;
- output requirements: captions, music, SFX, tracks, export preset;
- rights/consent constraints and publication intent;
- max estimated cost/credits and confirmation state.

Do not silently change user selections when switching workspace. Each section can add its own fields but should preserve the shared brief.

### 6.3 Workspace preconfiguration

Each studio should open with a coherent set of defaults, not a blank generic generator:
- **Video goal selector:** film/ad/lesson/lecture/voice-over/presenter/coach/social short/product demo/music video.
- **Prompt Studio:** prompt templates filtered by goal, output modality and selected provider capability.
- **Script & Scenes:** templates for narrative, ad structure, lesson outline, lecture, presenter monologue, CTA and short-form hooks.
- **Characters/Avatars:** role, visual direction, continuity references, fictional-vs-real-person flag and consent state.
- **Audio Lab:** voice purpose (narrator, character, presenter, teacher, ad voice), language, tone, speed, pronunciation, consent and licensing status.
- **Image/Video:** format presets, duration, scene continuity, reference assets and transparent estimate/confirmation.
- **Editor:** separate dialogue/voice-over/music/SFX/captions/video tracks; non-destructive edits and version restore.
- **Media Library:** private collections, filters, versions, source lineage and rights status.
- **«Афиша»:** publication wizard, public derivative preview, license/download/remix settings, moderation and author profile.
- **Creator profile:** display name, bio, categories, portfolio visibility and follow settings.
- **Moderation:** reports, review queues, restrictions, appeal and audit trail.
- **Owner finance:** separate provider cost, customer credit, creator-support and refund ledgers.

## 7. Advantages, trade-offs and mitigations

| Design choice | Advantages | Costs / risks | Mitigation |
|---|---|---|---|
| Shared asset/project contracts | Reuse across all studios; no duplicate files; easier cross-device continuity | Migration and schema reconciliation are complex | Canonical IDs, adapters, staged migrations, compatibility tests |
| Separate focused studio workspaces | Clear user experience; each tool can evolve independently | More navigation and integration points | Shared shell, project context and handoff contract |
| Provider-neutral adapters | Avoids lock-in; easier fallback and capability routing | Lowest-common-denominator API may hide advanced features | Capability matrix and provider-specific extension fields |
| Private originals + public derivatives | Better privacy, revocation and access control | More storage and derivative-processing cost | Retention policy, short-lived access, cleanup jobs |
| Explicit publication + rights snapshot | Clear creator control and auditability | More steps before publishing | Plain-language publish wizard and reusable rights presets |
| Social interactions | Discovery, community and creator feedback | Spam, harassment, bots and moderation load | Auth, rate limits, reporting, anti-abuse, moderation |
| Tips and boosts | Creator economy and promotion | Payment, fraud, tax, refund and payout complexity | Separate ledger, staged rollout, payment reconciliation |
| AI-selected voice/appearance | Faster onboarding and coherent productions | Wrong choices, likeness/consent risks, provider cost | Suggestions only; user approval and consent gates |
| Rich project lineage | Easier revision and reproducibility | Metadata volume and privacy risk | Minimize metadata, separate private/public serializers |

## 8. Current repository reality (do not overstate)

The following distinctions were established by repository documentation and source searches; they must be rechecked against the exact current branch before implementation:
- Main branch has a working creative workflow shell, project planning, script/storyboard/character/voice planning sections, Kati text assistant, creator profile/community directory foundations and moderation APIs.
- Main-branch creator community profile is not the same thing as a public work feed. A complete publication feed with likes/comments/follows/tips was not verified.
- Existing roadmap describes Audio Studio as local recording/file preview only in the inspected baseline; actual provider generation and durable upload must be verified in the candidate branches.
- A separate generator candidate contains image/video/music/speech routes, generation jobs, private media, image gallery/favorites/collections/versions and character-reference endpoints. These were documented as candidate-only and not proven production-live in the 2026-11-30 audit.
- Video editor timeline rendering/export, full 3D generation, and complete avatar lifecycle were not verified in that audit.
- The repo's candidate branches contain substantial durable generation-job, private-media ingestion, cleanup, finance and Pixel Work design work. These are separate draft PR stacks and cannot be assumed integrated or live.
- Graphify provides static code-graph insight only; inferred edges and UI/runtime/provider/database behavior need tests.

## 9. Release and integration gates

Before any production enablement:
1. Inventory current open PRs and branch dependencies; choose one compatible integration stack, avoid merging conflicting migration branches blindly.
2. Compare current main, selected candidate branches, and live primary Supabase schema/RLS; never touch the separate Mirror project.
3. Establish canonical contracts and compatibility adapters before changing UI flows.
4. Add tests for owner isolation, cross-studio asset reuse, project versioning, account switching, consent, publication permissions, public/private serialization, signed URL exposure, moderation and rate limits.
5. Verify provider calls in staging with bounded budgets, retries, cancellation, idempotency and cost reconciliation.
6. Verify creator interactions under concurrent requests and abuse scenarios.
7. Verify payments/refunds/payout accounting in a sandbox before showing real monetary balances.
8. Keep generated examples and existing user media; no cleanup/deletion without explicit authorization.
9. Deploy only after CI, staging, security review and explicit release approval.

## 10. Rollout sequence

**Phase A — inventory and contracts:** map every current studio screen, route, API, table, storage bucket, branch and PR; label implemented / candidate / UI-only / planned. Freeze shared IDs and project brief schema.

**Phase B — private production foundation:** canonical projects/scenes/characters/voice profiles/media assets; private uploads, versions, durable jobs, provider adapters, quotas and cost ledger.

**Phase C — studio handoffs:** connect script → characters/voices → generators → editor → export; preserve existing project state and add cross-workspace navigation.

**Phase D — creator identity and publishing:** creator profile, publication wizard, public derivative storage, rights snapshot, attribution and unpublish/update flow.

**Phase E — «Афиша» interactions:** public feed/discovery, likes, comments/replies, follows, bookmarks, notifications, reporting and anti-abuse.

**Phase F — creator economy:** tips and boosts with separate payment/refund/reconciliation ledger, then staged payouts after legal/payment validation.

**Phase G — quality and operations:** Graphify snapshots in CI, integration tests, provider-cost monitoring, moderation operations, privacy and release checks.

## 11. Non-negotiable safety boundaries

- Do not merge, deploy or apply live SQL merely because a candidate PR exists.
- Never change the separate Mirror Supabase project.
- Never expose provider keys, private source media, voice samples or internal prompts in public serializers.
- Never infer ownership, admin rights or consent from browser fields.
- Keep owner/admin controls server-side and audited.
- Preserve generated samples and user content.
- Keep Kati's companion memory and Pixel's production/work execution budgets separate.
- Use Graphify as a navigation and dependency-analysis aid, not as proof that runtime behavior is correct.
- Clearly label implemented, candidate, prototype and planned features in code, docs and UI.

## 12. Product architecture principle — one creative space and one working fund

PWA Studio is one connected creative space with specialized rooms. The studios are focused workspaces inside the same product, not separate applications or isolated asset repositories. The user moves through doors between rooms while retaining the same account, project context, permissions and reusable resources.

The **shared working fund** is the common resource pool available to authorized rooms:
- 2D/3D characters and visual identities;
- voice profiles and authorized voice assets;
- the Phonotheque: music, orchestral and instrumental recordings, sound effects, nature ambience, animal and bird sounds;
- images, video, textures, models and other media;
- prompts, templates, reusable scene elements and production presets.

Each room can provide its own specialized view and tools over this common fund. A resource created in one room may be reused in another when its owner, permissions, license and consent allow it. Reuse is by canonical resource/asset ID; it must not create duplicate originals or bypass access controls.

The implementation should therefore provide:
1. one shared navigation shell and persistent project context;
2. canonical resource identities and typed domain cards linked to canonical media assets;
3. shared search, preview, filtering, favorites/collections and “use in project” behavior where applicable;
4. room-specific workflows that preserve resource assignments and project versions;
5. consistent ownership, privacy, licensing, consent, provenance and moderation checks across every room.

This principle is the approved product direction. It is **not** a claim that every room, library or cross-room handoff is already implemented. Coverage must be verified against main, candidate branches, tests and the primary Supabase schema before any feature is marked live.
