# Unified generator integration blueprint — 2026-11-30

**Status:** design and source-reconciliation plan only. This document does not implement or activate generators, billing, public sharing, migrations, Storage changes or deployment.

## Executive decision

Build PWA Studio as one product with a shared generation lifecycle and separate modality adapters. Do not build four independent billing/job/media stacks, and do not merge the existing generator candidate branch wholesale. Current `main` is the preservation baseline; candidate generator code is selectively reusable after reconciliation.

The first release should be a controlled **image-generation pilot**, followed by speech, then video and music only after each modality has its own provider and storage evidence. Video editor/rendering, avatars and 3D are separate later tracks.

## 1. Product architecture

```
PWA Studio UI
  ├─ Image Studio ───────────────┐
  ├─ Video Studio ───────────────┤
  ├─ Music Studio ───────────────┤
  ├─ Voice & Speech Studio ──────┤
  ├─ Mini Cinema / scene handoff ┤
  └─ Character & Media Library ─┘
                 │
                 ▼
        Authenticated API boundary
                 │
       Safety + permission checks
                 │
       Quote / entitlement service
                 │
       Atomic admission transaction
       ├─ idempotency record
       ├─ generation job
       ├─ user-credit hold
       ├─ provider-cost reservation
       └─ outbox event
                 │
                 ▼
          Durable job workers
       ├─ Image provider adapter
       ├─ Video provider adapter
       ├─ Music provider adapter
       ├─ Speech provider adapter
       └─ later: avatar / 3D / render
                 │
       Validate output + provenance
                 │
       Private Storage + asset metadata
                 │
       Cost settlement + credit capture
                 │
       Owner gallery / project handoff
                 │
       Separate permission evaluator
       ├─ private owner access
       ├─ selected users / followers
       ├─ unlisted link
       └─ public preview (only if opted in)
```

A browser form is not a provider adapter. A job row is not proof of durable execution. A signed URL is not a public sharing policy. A provider estimate is not a customer debit.

## 2. Shared contracts

### 2.1 Generation request

Every modality request should normalize to:
- `request_id`: client-generated UUID used only as an idempotency key, not as authority.
- `kind`: image | video | music | speech | sound_effect | render | avatar | 3d_model.
- `prompt` and optional negative prompt, stored privately and redacted from general logs.
- `settings`: modality-specific validated allowlist, not arbitrary client JSON.
- `references[]`: owner-scoped asset IDs plus explicit reference-use authorization; never trust browser-supplied Storage paths.
- `project_id` / `scene_id`: optional owner-verified linkage only; does not grant access to linked assets.
- `pricing_version_id` and `quote_id`: server-created immutable quote identity.
- `consent`: explicit user confirmation of displayed price, provider/model and output parameters.

The server derives the owner from the authenticated session. Never accept owner_id, role, credit balance, provider cost or allowed actions from the browser.

### 2.2 Job lifecycle

Recommended state machine:
`draft → quoted → awaiting_confirmation → admitted → queued → running → provider_succeeded → storing → succeeded`.

Terminal or controlled states:
`rejected`, `cancelled`, `failed_retryable`, `failed_final`, `unknown_provider_outcome`, `needs_reconciliation`.

Rules:
- A unique constraint binds (owner, idempotency key); request hash mismatch returns conflict.
- One database transaction creates the admitted job, credit hold, provider-cost reservation and outbox record.
- Worker lease + heartbeat supports recovery after process restart.
- Provider calls occur outside database transactions.
- Use provider idempotency keys when supported. If unsupported, ambiguous timeouts are reconciled, not blindly retried.
- Store output privately and verify checksum/size/type before marking success.
- Capture only the confirmed maximum user credit amount; release unused hold.
- Unknown provider outcome remains explicitly unknown and retains reservation until operator reconciliation.
- Every state transition records timestamp, actor/component, correlation ID and safe error class.

### 2.3 Asset lifecycle

One canonical asset record should identify:
- owner, generation job and modality;
- private bucket + owner-scoped object path;
- MIME, verified file signature, byte size, checksum;
- duration/dimensions/page/frame count where relevant;
- source provider/model and usage evidence;
- prompt metadata pointer stored privately;
- parent/version relationships;
- retention/deletion state;
- policy version and provenance declaration.

Do not place public URLs or full prompts in the canonical public-facing asset row. Store private prompt/settings separately or behind a strict owner-only serializer.

### 2.4 Media library contract

Gallery, favorites, collections, versions and character references are organization features, not publication rights.

- Gallery lists only assets owned by the current user.
- Favorites/collections reference assets; they do not copy or transfer ownership.
- Versions are immutable lineage links; restoring creates a new current version rather than overwriting source bytes.
- Character references are links to private assets and do not expose them to a project collaborator automatically.
- Archive/soft-delete is preferred; preserve audit trail and recovery window.
- A project/scene may link to an asset without making either public.
- Public previews are separate derivatives with an allowlist serializer and independent access policy.

## 3. One policy evaluator for every modality

All read, reference, download and publication routes must call the same server-side authorization decision point. Actions are independent:
`view_preview`, `view_original`, `download_preview`, `download_original`, `view_prompt_summary`, `view_prompt_full`, `copy_prompt`, `use_as_reference`, `repost`, `embed`, `remix`, `commercial_use`, `manage_permissions`.

Default is private. Block, suspension, moderation hold, owner revocation and expiry override grants. No public endpoint may reuse private gallery/job serializers. Never recursively expose linked projects, scenes, characters or prompts because one output was shared.

This evaluator must cover image/video/audio/speech/voice/avatar/3D and project/scene relationships. If one modality has not integrated the evaluator, public sharing for that modality remains disabled.

## 4. Billing and provider-cost boundaries

Keep four separate ledgers/quantities:
1. User Studio Credits (internal integer units).
2. Provider cost/exposure in USD (estimated, reported or unknown).
3. Actual provider cash/prepaid balance and invoice evidence.
4. Payment receipts, refunds, settlement currency and FX.

The user quote must show the debit unit, maximum debit, provider/model, settings, expiry and cancellation/refund behavior. Use one atomic admission/reservation lifecycle per endpoint. Do not stack PR #2 generic reservations with PR #10 synchronous AI reservations for the same cost event without an explicit parent-child model.

Payment orders, user credits and provider cost events must reconcile by stable job/order/event IDs, but must not be collapsed into one balance.

## 5. Selective candidate port map

| Candidate | Reusable idea/code | Required before port |
|---|---|---|
| PR #26 generator foundation | Modality forms, quote-first routes, provider adapter patterns, private storage writes | Compare current main API, schema, settings and auth; replace synchronous work with durable worker; atomic quote admission; live staging proof |
| PR #29 atomic image quota | Reservation and quote freshness patterns | Reconcile with canonical wallet and provider budget; concurrency/Postgres tests |
| PR #30 image gallery | Owner-scoped gallery model | Private serializer review, signed URL lifetime, actual Storage tests |
| PR #33 favorites | Asset relationship pattern | Confirm owner constraints, idempotency and no duplicate canonical favorite tables |
| PR #34/#35 collections | Collection organization model and UI | Preserve owner isolation, version compatibility, no implied sharing |
| PR #36/#37 versions/history | Version lineage and save-to-history | Atomic version allocation, race tests, immutable original objects |
| PR #39 character library | Character CRUD/archive and references | Critical collision: current main already has `studio_characters` with `user_id`; candidate migration expects `owner_id`. Reconcile existing table or use a truly additive compatible design; never rely on CREATE TABLE IF NOT EXISTS to change existing columns |
| PR #40/#41/#42 character continuity/casting | Project/scene continuity and selected character references | Character permission evaluator; no implicit reference disclosure |
| PR #43/#44/#45 scene cards/handoff | Production cards and prompt handoff | Keep clearly labelled as work orders; no claim of generated video or final montage |
| PR #46 private image proxy | Authenticated server-side private reference streaming | Real two-account Storage round-trip; file signature validation; strict response limits; audit and no-store |
| PR #47 Kati naming | Canonical assistant naming | Keep isolated from generator service integration |

Do not copy entire `main.py`, `app.js`, `index.html` or schema files from old branches. Port narrow functions/modules and preserve current-main behavior.

## 6. Integration phases and gates

### Phase 0 — Freeze and inventory
- Record exact main and candidate PR heads.
- Capture route/schema/migration inventory.
- Identify duplicate services, duplicated JS listeners, repeated UI forms, duplicate DB objects and conflicting migration prefixes.
- Confirm the target Supabase project identity before any live read-only inventory.
- No code merge, schema change or production mutation.

Exit gate: one source-of-truth inventory and a reviewed integration branch based on current main.

### Phase 1 — Shared core, no provider spend
- Define typed generation request/quote/job/asset contracts.
- Add server-side permission and ownership checks.
- Build idempotency and atomic admission in disposable PostgreSQL.
- Build durable worker/outbox/lease/recovery path with fake providers.
- Build private asset repository and owner serializer.
- Add job/asset state machine tests.

Exit gate: all tests pass with fake providers; duplicate requests and process restarts are safe; no live provider keys required.

### Phase 2 — Image-only staging pilot
- Port one image adapter and image UI.
- Use isolated staging provider account/key and isolated Supabase project/bucket.
- Run a small approved test set with explicit per-call confirmation and strict spend cap.
- Verify provider response, private upload, signed owner retrieval, gallery, history and failure cleanup.
- Run two-account, guest, RLS, Storage and prompt-leak tests.

Exit gate: real staging provider + Storage round-trip passes and provider invoice/usage evidence reconciles.

### Phase 3 — Speech/TTS
- Port speech as a separate modality adapter with output codec/duration validation.
- Durable job lifecycle, cost evidence and private audio asset.
- Android playback/download, background/resume and network interruption tests.

Exit gate: real staging speech generation and owner-only playback/download proven.

### Phase 4 — Video generation
- Port video operation polling into durable worker; provider operation ID and idempotency/reconciliation are mandatory.
- Validate duration, dimensions, codec, file size and completion state.
- Store original privately; support preview derivative and explicit export.
- Test worker restart during provider polling and upload.

Exit gate: real staging video generation, storage, playback and export proven. This does not yet mean a multi-scene editor exists.

### Phase 5 — Music generation
- Port music provider adapter; verify current API access and price/rights.
- Validate codec, duration, sample rate, file size and metadata.
- Add track versions and optional lyrics metadata with private prompt handling.
- Test real provider cost and playback/download.

Exit gate: real staging generation and provider billing reconciliation pass.

### Phase 6 — Library, characters and Mini Cinema
- Port favorites, collections, versions and character library only after schema reconciliation.
- Integrate scene-card handoff without auto-running or charging.
- Add multi-reference support only after request contract, rights and provider capabilities are explicit.
- Preserve project version history and all existing creative source media.

Exit gate: two-account isolation, version/restore and project-to-asset relationship tests pass.

### Phase 7 — Creator sharing and monetized access
- Enable only after the unified policy evaluator, public preview serializers, revocation/cache behavior and abuse reporting pass.
- Separate prompt visibility from output visibility and commercial-use permission.
- Paid access must be separate from Studio Credits and creator payout; payout remains disabled until marketplace PSP, KYC/AML, tax and legal requirements are satisfied.

Exit gate: policy matrix, takedown, revocation, public leak scans and legal review signed off.

### Phase 8 — Editor, render, avatars and 3D
Separate projects with modality-specific provider support, durable job contracts, file validators, costs, permissions and QA. Do not imply these exist because the shared job table lists their kind.

## 7. Duplicate and conflict register

| Risk | Conflict | Required resolution |
|---|---|---|
| DB-CHAR-01 | Main `studio_characters.user_id` vs candidate `owner_id` | Live schema inventory; additive forward-only reconciliation |
| DB-MIG-01 | Duplicate numeric migration prefixes across main/candidate histories | Re-number only new unapplied migrations; never rewrite applied history |
| API-01 | Main `main.py` vs generator branch adds routes to same large file | Extract routers/services; selective port; regression tests |
| UI-01 | Main single-page navigation vs generator branch expanded views/forms | Preserve existing IDs/state; modular feature registration; mobile test |
| BILL-01 | Generic provider budget vs synchronous AI budget | Exactly one reservation path per external call |
| JOB-01 | Request-path generation vs durable worker architecture | Workers for all billable modalities |
| MEDIA-01 | Prompt-bearing metadata vs public asset views | Private prompt store/serializer; public allowlist |
| STORAGE-01 | Signed URLs and private reference fetches | Server authorization, short TTL, real Storage tests, no-store |
| VIDEO-01 | Scene cards/handoff mistaken for rendered film | Label as planning/work order; separate render acceptance |
| QA-01 | Unit/mocked tests mistaken for real integration | Staging evidence per provider/modality and Supabase Storage |

## 8. Required test suite

### Authentication and privacy
- Owner A cannot read, list, download, favorite, collect, reference, restore or mutate Owner B's assets/jobs/characters/collections.
- Guest data remains temporary and cannot be used to impersonate an account.
- Account switch clears/partitions UI state and in-flight writes.
- Private original cannot be fetched anonymously; public preview cannot reveal prompts, negative prompts, seeds, hidden settings, source paths, signed URLs, project IDs or character references.
- Block/suspension/moderation hold/revocation overrides existing grants.

### Idempotency and billing
- Double tap, browser retry, network timeout and duplicate webhook produce one job/one hold/one provider-cost event.
- Same idempotency key + same request replays same result; changed request conflicts.
- Stale quote or changed model/settings requires a new quote and confirmation.
- Concurrent quote use cannot double-start.
- Provider success + upload failure, upload success + DB failure and ambiguous timeout all reconcile without blind retry or data loss.
- User debit never exceeds confirmed maximum.

### Media and worker
- File signature/MIME mismatch, malformed files, oversized files, decompression bombs, duration and codec limits rejected.
- Worker lease expiry and process restart recover safely.
- Provider idempotency supported/unsupported behavior tested explicitly.
- Storage orphan planner reports candidates; destructive cleanup requires a separate retention policy and never deletes user creative examples blindly.
- Signed URL expiry, cache behavior and revocation are tested.

### Product journey
- Android browser: create, estimate, confirm, wait, background app, resume, preview, save to library, attach to scene, download.
- Low memory, slow network, interrupted upload and Render cold start tested.
- Accessibility labels, Russian error text and recoverable states tested.

## 9. Operational and safety constraints

- Production remains unchanged until a separate explicit approval.
- No secrets in browser, PR comments, test logs or docs.
- Use isolated staging provider credentials and database.
- Spend ceilings must be server-enforced and fail closed; never rely on UI-only limits.
- User-created media is preserved. Soft-delete/retention is separate and transparent.
- Provider terms, commercial rights, region eligibility, output limits and pricing must be checked before each modality launch.
- If a provider does not support idempotency, do not pretend the platform can guarantee exactly-once external generation; use explicit unknown-outcome reconciliation.
- Public sharing is opt-in and per-action. Prompt privacy defaults to private.
- Never promise that already downloaded/copied content can be recalled.

## Final recommendation

Create one current-main-based integration branch only after exact candidate head and migration inventories are refreshed. Start with shared contracts and fake-provider tests, then a tightly limited image-only staging pilot. Add speech, video and music one at a time. Keep public sharing, payment activation, creator payouts, 3D and final multi-scene rendering disabled until their independent gates pass.

No code has been merged, no migration executed and no production service altered by this blueprint.
