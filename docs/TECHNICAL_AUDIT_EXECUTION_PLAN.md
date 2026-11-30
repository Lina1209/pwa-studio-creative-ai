# PWA Studio — technical audit and execution plan

**Status:** working plan on the Owner Operations Office draft branch; not production implementation.  
**Scope:** image generation and Kati, audio/music/speech, video/Mini Cinema, media and character libraries, finance/accounting, provider operations, security, reliability, bugs and integration conflicts.

## 1. Operating rules

- Audit the actual `main` branch separately from every open draft PR. A draft is not a shipped feature.
- Start read-only. No production deploys, migrations, role changes, secrets, payments, provider top-ups, or destructive media actions.
- Preserve user-created images, audio, video, prompts, projects and examples. Archive or hide only with explicit owner direction.
- Every finding must state: evidence/ref, branch/commit, severity, user impact, reproduction or test, dependency, proposed fix, and whether it is safe to implement without production access.
- Never label a mock test as a real provider integration or a scene card as a finished video.
- Keep provider credentials server-side. Never expose raw secrets in UI, logs, reports or assistant context.

## 2. Audit workstreams and exact checks

### A. Image generator and image library
1. Trace UI → request validation → quote/credit admission → provider adapter → job → private Storage → gallery/history.
2. Verify supported models, resolutions, aspect ratios, output counts, prompt limits, safety checks, timeout/retry behavior, MIME/signature/size validation, ownership and signed URL expiry.
3. Verify user sees provider/model, estimated price, output count, progress, failure reason, remaining credits and saved result.
4. Test save-to-gallery, favorites, collections, version history, use-as-reference, reference proxy, character reference, restore/download and cross-device visibility.
5. Preserve all existing artwork. Check duplicate writes, orphaned files, stale URLs, CORS, broken thumbnails, race conditions and non-atomic version numbering.
6. Provider acceptance gate: a real low-cost staging generation, private Storage roundtrip, owner isolation, cost reconciliation and retry/idempotency evidence. No production generation during audit.

### B. Kati assistant and visual identity
1. Check canonical Russian name and all accepted affectionate variants in prompts, UI labels, system instructions and tests.
2. Verify canonical avatar assets, responsive rendering, fallback image, alt text, loading/error states and no accidental identity drift.
3. Separate Kati chat from Owner Operations Guardian permissions, data and history.
4. Verify text chat, history persistence, guest recovery, rate/concurrency limits, safety filtering, provider timeout and graceful errors.
5. Voice/presence audit: microphone permission, recording indicator, explicit consent, transcription, TTS voice/language, playback controls, interruption, mobile browser support, data retention and cost disclosure.
6. Do not claim a speaking avatar or voice conversation works until tested end-to-end on a real supported device/browser.

### C. Audio, music and speech
1. Trace each path separately: music generation, instrumental generation, speech/TTS, ASR/transcription, upload/reference audio, playback and export.
2. Verify accepted formats, duration/size limits, language, voice ID allowlist, pronunciation, style fields, lyrics/instrumental mode, variants, tempo, instruments, retries and provider model/API compatibility.
3. Check local audio bridge and saved audio state: refresh, project binding, mobile playback, seek, pause/resume, download, metadata and persistence.
4. Verify generated files are actually stored privately and can be reopened after browser restart and on another device.
5. Record actual provider cost units (characters, tokens, seconds, track) and distinguish preview/free-tier from paid-tier terms.
6. Add tests for malformed audio, unsupported codec, large files, silent/empty output, timeout, duplicate callback and interrupted upload.

### D. Video and Mini Cinema
1. Map script → scenes → character casting → scene cards → image/video generation → audio/voice → assembly/render → final export.
2. Mark each step as implemented, draft-only, mock, manual, provider-dependent or missing.
3. Verify scene duration totals, aspect ratio, frame rate, resolution, continuity references, prompt transfer, character consistency, soundtrack/narration alignment and project ownership.
4. Test job persistence after closing the browser, progress polling, cancel/retry, provider callback reconciliation and final asset storage.
5. Confirm whether a true stitching/render worker exists. Scene production cards alone are not a rendered film.
6. Define a durable asynchronous queue/worker before long-running production video calls; Render Free sleep/spin-down is not a reliable worker.
7. Add a staging smoke test that renders a short low-cost clip and assembles a complete playable output before calling the video studio ready.

### E. Character library and creative project continuity
1. Verify owner-scoped character CRUD/archive, reference assets, private URLs, prompt metadata and character reuse across image/video/Mini Cinema.
2. Check that archived characters remain recoverable and that references cannot be read across accounts.
3. Verify handoff from scene cards to generators preserves prompt, scene order, character references and user edits.
4. Check project autosave, version restore, local/cloud conflict resolution and cross-device sync.
5. Never delete original character artwork or project examples as part of cleanup.

### F. Finance, credits, payments and bookkeeping
1. Inventory canonical records and writers for payment orders, webhooks, subscription entitlements, credit lots, ledger entries, holds, generation jobs, provider cost events, refunds, provider invoices and accounting journal.
2. Reconcile PR #3, #10, #23, #2, #17, #29 and all generator PRs. Identify overlaps and migration dependencies.
3. Keep separate: platform cash, internal user-credit liability, provider prepaid balance, accrued provider invoice, free quota, rate limits, payment fees, tax, FX and profit.
4. Trace payment webhook → idempotent payment order → confirmed settlement → entitlement/credits → journal; trace refunds and chargebacks in reverse with compensating entries.
5. Trace generation quote → explicit confirmation → atomic reservation → durable job/outbox → provider usage → private output persistence → settlement/refund/reconciliation.
6. Require quote expiry, pricing version, model/settings, max debit, explicit consent and idempotency. No silent extra debit.
7. Verify purchased credits survive subscription cancellation according to policy; promo credits and expirations remain separately identified.
8. Build management reporting only from traceable canonical records. No arbitrary markup, pack sizes, subscriptions or owner/development percentages become policy until actual unit economics and accountant review.
9. Do not infer provider balances from usage. Show unavailable with source and last checked timestamp when provider API does not expose them.

### G. Owner Operations Office and Guardian
1. Confirm owner-only route and every API endpoint are denied server-side to non-owners; frontend hiding is not authorization.
2. Review MFA/re-auth, audit logging, export access, CSRF, IDOR, rate limiting and privacy redaction.
3. Provide read-only views first: finance, provider telemetry, health, errors, queue/jobs, demand and incident history.
4. Every metric must carry source, currency/unit, period, last checked timestamp and completeness/coverage.
5. Guardian can summarize, compare, forecast and prepare payment instructions; it cannot receive secrets, execute SQL/shell, deploy, change env, pay, refund or transfer funds.
6. Provider billing links must be verified official URLs from a reviewed registry, never generated guesses.

### H. Security, reliability, bugs and integration conflicts
1. Inspect auth boundaries, owner/admin/user/guest roles, RLS, storage policies, CORS, secret handling, input validation, upload limits, rate limits and audit coverage.
2. Review dependency and migration inventory, duplicate numeric prefixes, migration ordering, rollback, indexes, foreign keys and policy drift.
3. Look for duplicate route names, duplicate event handlers, stale API paths, inconsistent request schemas, mismatched frontend/backend contracts and service-worker cache staleness.
4. Test concurrent requests, duplicate webhook/provider callbacks, browser refresh, network loss, timeout after provider acceptance, retry and partial failure.
5. Inspect logs for secret/PII leakage and make error messages useful but sanitized.
6. Build a single integration map so each event has one canonical writer and each feature reuses shared auth, jobs, media, pricing and accounting services.

## 3. Severity and release gates

- **P0 Critical:** cross-account access, exposed secrets, unauthorized money/credit mutation, data loss, unsafe public storage, payment double-charge. Block release.
- **P1 High:** incorrect charge/refund, lost generation output, broken auth, stuck paid jobs, provider calls without reservation, severe privacy leak. Block affected feature.
- **P2 Medium:** broken workflow, mobile layout/playback, stale history, retry/observability gap, inaccurate non-financial analytics. Fix before broad release or document workaround.
- **P3 Low:** cosmetic, copy, minor usability issues. Queue after correctness/security.
- A feature is “ready” only after unit + integration tests, owner isolation, staging end-to-end test, cost reconciliation, mobile browser check and rollback plan.

## 4. Execution sequence

| Phase | Work | Output / gate |
|---|---|---|
| 0 | Branch/PR/migration inventory; confirm what is truly on main | Evidence-based baseline, no production writes |
| 1 | Image generator, gallery, references, Kati identity/chat | Image/Kati gap matrix and prioritized defects |
| 2 | Audio/music/speech and media persistence | Audio capability matrix and real-provider test plan |
| 3 | Video/Mini Cinema and durable job pipeline | Scene-to-final-film map; worker/render blockers |
| 4 | Auth, RLS, storage, CORS, secrets, logs, migration drift | Security/reliability findings and release blockers |
| 5 | Finance and credit lifecycle; provider balances and accounting | Canonical ledger map, reconciliation matrix, unit economics gaps |
| 6 | Owner Operations Office UI and Guardian | Read-only implementation plan, authorization and telemetry contract |
| 7 | Integration and regression | Cross-studio test suite, staging acceptance checklist and release plan |

## 5. First deliverables

1. A main-vs-draft PR register with current head SHA and CI state.
2. A feature matrix for image, Kati, audio, video, character library and Mini Cinema.
3. A finance source-of-truth matrix, with no duplicate ledger proposal.
4. A P0–P3 defect and conflict register, each item tied to a file/route/test.
5. A staged implementation backlog with dependencies and acceptance tests.

## 6. Explicit non-goals during this audit

No production deploy, Supabase migration, live payment, provider top-up, refund, credit adjustment, role/secret change, destructive cleanup or user-media deletion. These require separate review and approval.


## 7. Preliminary evidence-based findings (2026-11-30)

These findings come from read-only GitHub inspection. They describe repository state and draft proposals, not live production behavior.

### Confirmed baseline
- The inspected `main` snapshot of `backend/app/main.py` does not expose the image/video/music/speech generation routes or media/character routes expected by the later generator drafts. The inspected `index.html` and `app.js` also lack the full generator/gallery/character features described in those drafts. Therefore these capabilities must not be presented as already shipped on main.
- PRs #22, #24, #26, #28–#47 and #48 are open drafts in the inventory inspected on 2026-11-30. Their existence is not proof of deployment. PR #27 is not in the returned open-PR list and must be checked separately as merged/closed history.
- PR #24 and PR #26 both change `backend/app/main.py`, `backend/app/services/generation_service.py`, frontend `app.js`, `index.html`, and generation-related documentation. They are overlapping foundations and require a deliberate integration/rebase review, not independent blind merges.
- PR #24 introduces migration files with prefixes `0012`, `0013`, `0014`; PR #26 adds `0015`, `0016`, `0017`; later image work adds `0018`, and character library adds `0022`. This is a coherent-looking sequence in those branches, but it is not evidence that these migrations are applied or that no other branch has conflicting prefixes. Compare against the complete repository migration inventory before any rollout.
- PR #26 contains service/provider modules for image, music, speech and video, but its unit tests do not prove a live provider call, real Storage roundtrip, queue worker, or complete user journey.
- PR #43–#45 add Mini Cinema scene production cards, character linking and handoff. The handoff transfers production instructions to generator UI; it is not proof of automatic scene generation, video stitching or finished-film export.
- PR #46 adds an authenticated owner-scoped private image reference proxy to avoid browser Storage CORS. Its tests are mocked; a real Supabase Storage read remains a staging acceptance test.
- PR #47 is the canonical Kati naming change, but remains a draft. Keep name variants accepted in Russian UI and prompts.
- PR #48 and this audit plan are documentation only. The latest plan commit is `9b4d18aee86e789968fa0f9acfdd7676e1ea8094`; combined status returned no status records, which is not equivalent to a passing CI run.

### Initial risk register

| ID | Severity | Finding | Evidence | Next safe action |
|---|---|---|---|---|
| INT-01 | P1 | Overlapping generation foundations may conflict in routes, service contracts and frontend wiring | PR #24 and #26 both touch main.py, generation_service.py, app.js and index.html | Build a file-by-file merge map and compare exact hunks before integration |
| DB-01 | P1 | Migration sequence is distributed across multiple unmerged PRs; applying one branch's migration subset could leave missing dependencies | PR #24 migrations 0012–0014; PR #26 0015–0017; PR #29 0018; PR #39 0022 | Build full migration ledger, inspect actual main history and live migration history read-only before any rollout |
| GEN-01 | P1 | Provider adapters and quote estimates are not equivalent to a durable, reconciled production job lifecycle | PR #26 provider services; PR #23 explicitly remains a lifecycle contract | Verify worker/outbox, callback recovery, idempotency, private persistence and settlement as one end-to-end chain |
| VID-01 | P1 | Mini Cinema scene cards/handoff do not establish a complete rendered-film pipeline | PR #43–#45 | Locate renderer/worker and prove short staging clip → assembly → playable export |
| IMG-01 | P1 | Image reference proxy has mocked tests but no confirmed real private Storage roundtrip | PR #46 | Stage-only test with two owners, private bucket, MIME/size checks and signed/authenticated access |
| FIN-01 | P1 | No verified production-wide wallet/payment/provider-cost reconciliation | PR #3, #10, #23 are separate drafts/contracts | Map canonical writer and idempotency key for each financial event; no duplicate ledger |
| SEC-01 | P1 | Storage write lockdown PR #17 is still a draft security gate; uploads must not bypass quota enforcement | PR #17 | Review actual live Storage policies and upload paths before any media upload rollout |
| KATI-01 | P2 | Canonical identity update is still draft and voice/presence is a separate roadmap, not a verified feature | PR #28 and #47 | Integrate naming first; separately test mic/TTS/voice/avatar on supported mobile browser |
| CI-01 | P2 | GitHub combined-status responses for the inspected draft heads returned no status records | PR #22–#48 sampled | Fetch workflow runs/jobs for each relevant head; do not interpret empty status as success |

### Immediate next actions
1. Retrieve workflow runs and job conclusions for PR #24, #26, #29, #35–#47 and #48; distinguish no-run, pending, success and failure.
2. Compare PR #24/#26/#29 and later generator PRs file-by-file to identify exact merge conflicts and dependency order.
3. Inventory every migration filename on main and all relevant branches; separately verify the real Supabase target project and applied migration history before touching the database.
4. Inspect the exact current audio-lab.js and app.js audio bridge paths, then create an audio capability/test matrix.
5. Inspect the full Kati prompt/avatar and TTS code paths; separate text chat, guest chat, TTS playback and realtime voice as distinct capabilities.
6. Inspect finance PR #3/#10/#23/#2 and security PR #17/#14–#19 in full, then write a canonical event/ledger mapping.

No production mutation is authorized by these findings.


## 8. Detailed integration findings — generation foundations (2026-11-30)

This section records a second read-only pass over PR metadata, file lists, commit comparisons and workflow runs.

### Exact branch topology and CI evidence

| PR | Head branch / SHA | Base branch | Current state | Workflow evidence |
|---|---|---|---|---|
| #24 | `feature/unified-generation-foundation` / `c3c3a72688c84a6d34df43b60ac57446e3f528eb` | `main` | Open draft, unmerged | “Проверка Кати” completed successfully |
| #26 | `feature/studio-generators-foundation` / `bd608e01040af06fc95cdfd6a3fd8c12ef0bc992` | `feature/kati-guest-chat-foundation` | Open draft, unmerged | “Frontend syntax check” and “Backend unit tests” completed successfully |
| #23 | `docs/generation-jobs-lifecycle-2026-11-29` / `0e1557cf2c0da9af76a80ca1a62e0c554e1f47ec` | `docs/generator-studios-architecture-2026-11-29` | Open draft, unmerged | Design contract only |
| #17 | `feat/lockdown-direct-storage-writes-2026-11-29` / `66acfc1370729a251e3c69516de051c878b63d4b` | `feat/storage-quota-ledger-foundation-2026-11-29` | Open draft, unmerged | Migration + rollout specification |
| #48 | `docs/owner-operations-office` / `ea3efc14d0a7b5f79a8c5af84bac83041bc76bf5` | `main` | Open draft, unmerged | “Проверка Кати” completed successfully |

CI success above means only the named workflow(s) completed successfully on those commits; it does not establish production readiness or prove live provider/Storage flows. In particular, PR #24's sampled run is not a full backend integration suite.

### Critical branch and migration integration issue

- PR #26 is **not based on PR #24**. Its base is `feature/kati-guest-chat-foundation`, whereas PR #24 is based directly on `main`.
- Comparing PR #26's head with `main` reports a diverged history, 207 commits ahead and 1 behind, with a merge base at `aeb7c4047ab6b9cf1d1f1a67b3222069ab304333`. This is a large ancestry difference, not a simple small feature branch. Do not merge/rebase it mechanically.
- The two branches reuse migration prefix `0014` for different migrations:
  - PR #24: `0014_kati_realtime_voice_quotas.sql`
  - PR #26: `0014_guest_chat_rate_limits.sql`
  These cannot safely coexist under the current numbered migration convention without a reviewed renumber/reconciliation and a verified applied-migration ledger.
- PR #26's branch also reports `0005_moderation_admin.sql` renamed to `0012_moderation_admin.sql`; on `main`, `0005_cloud_projects_and_storage.sql` and `0005_moderation_admin.sql` coexist. Renaming an already-applied migration is unsafe in many migration systems because the database records the old version/name. Preserve historical identity and add a forward migration rather than silently rewriting history, after confirming the project's migration mechanism.
- Main migration inventory currently includes duplicate numeric prefix `0005`; PR #24's branch has a normalized `0012_moderation_admin.sql` instead. This confirms DB-01 is a release blocker until the migration ledger and migration runner behavior are established.

### Shared-file integration map: PR #24 vs PR #26

Both PRs change:
- `app.js`
- `index.html`
- `styles.css`
- `backend/.env.example`
- `backend/README.md`
- `backend/app/core/config.py`
- `backend/app/main.py`
- `backend/app/schemas.py`
- `backend/app/services/generation_service.py`
- `docs/IMPLEMENTATION_ROADMAP.md`

Additional overlap in functionality:
- PR #24 adds Kati Realtime voice/session and browser-local audio/video preview behavior, plus a generic generation-job foundation.
- PR #26 adds separate image/music/speech/video provider and service modules, generation UI, audio-lab controls, provider tests and quote/idempotency migrations.
- PR #24 changes the assistant navigation label from “Кати” to “AI Companion”; PR #47 later proposes canonical name restoration. Preserve the agreed Russian name “Кати” and allow natural variants (Катя, Катюша, Катерина, Рина, etc.).
- Treat the generic job layer and studio-specific provider adapters as one integration design. There must be one canonical job state machine, one pricing/quote contract, one persistence path and one set of idempotency rules. Do not retain parallel competing endpoints for the same operation.

### Newly identified implementation risks

| ID | Severity | Finding | Evidence | Required remediation |
|---|---|---|---|---|
| INT-02 | P1 | PR #24/#26 cannot be stacked as-is; they have different bases and overlapping core files | PR metadata and changed-file lists | Build a clean integration branch from current main; selectively port/reconcile commits and re-run full CI |
| DB-02 | P0/P1 | Migration prefix 0014 collision and historical 0005 rename risk | Branch migration directory inventories | Freeze migration rollout; retain applied migration identities; create unique forward-only migration sequence after ledger review |
| GEN-02 | P1 | Generic job foundation and studio-specific services may duplicate lifecycle responsibility | Overlapping main.py, schemas.py and generation_service.py | Define a single API/state machine and adapt image/music/speech/video services behind it |
| KATI-02 | P2 | PR #24 voice feature is distinct from browser-local preview and from TTS; a successful Kati workflow does not prove mobile microphone/TTS reliability | PR #24 changed app.js and voice routes | Test consent, mic start/stop, permission denial, disconnect cleanup, mobile playback, quotas and provider billing separately |
| CAP-01 | P1 | “configured/ready” capability flags may overstate provider readiness if they only check environment variables | PR #26 generation service capability contract | Expose separate states: credentials_configured, provider_reachable, quota_ready, storage_ready, execution_enabled; enable only after real health/staging checks |

### Required integration order (revised)

1. Freeze production migration changes; read the actual Supabase migration history and effective Storage policies first.
2. Establish a clean integration branch from current `main`; preserve PR #24 and #26 as source drafts.
3. Reconcile migration names and dependencies before combining code; do not rename/rewrite applied migrations.
4. Define one canonical durable job/outbox/state machine and quote/reserve/settle interface using PR #23 as the lifecycle contract.
5. Port generic generation routes once; attach image/music/speech/video adapters from PR #26 behind the shared contract.
6. Port Kati voice as a separate capability with explicit provider/quota checks; keep the assistant identity “Кати”.
7. Integrate gallery, saved references and character library after the shared private-media path is verified.
8. Run full backend/frontend CI, then staging-only tests for real provider calls, real private Storage roundtrip, cross-user isolation and accounting reconciliation.

No production migration, deployment, billing, secret change or media deletion was performed during this review.


## 9. Audio, music, speech and video deep audit — 2026-11-30

Scope: read-only inspection of the generator branch `feature/studio-generators-foundation` (PR #26), including frontend wiring, provider adapters, service lifecycle and unit tests. This is not evidence that the branch is deployed or that real Google/Supabase calls succeeded.

### What exists in code

- **Music:** UI in `index.html` + handlers in `app.js`; Lyria adapter in `music_provider.py`; quote/storage service in `music_service.py`. Two model choices are represented: a full composition (~2 minutes) and a short clip (30 seconds). User confirms provider charge before the request. Output is intended to be stored in private `studio-media` and registered in `media_assets`.
- **Speech/TTS:** UI in `index.html` + handlers in `app.js`; Gemini TTS adapter and WAV persistence service. Voice, language and delivery style are selectable; quote returns a range; user confirms before generation.
- **Video:** UI in `index.html` + handlers in `app.js`; Gemini background interaction adapter; image-to-video accepts an inline reference image; status is polled from the browser; completed MP4 is stored in private media and registered.
- **Local audio tools:** `audio-lab.js` records microphone audio for local preview, previews selected audio files, offers browser speech dictation for text, transforms supplied transcript through `PWAStudioAudioBridge`, and mixes up to three local tracks (voice/music/effects) into a WAV export. The mixer does not upload source tracks.
- **Not implemented in the inspected audio-lab path:** upload-to-server transcription, analysis of the uploaded audio itself, sound-effects generation/library playback, persistent multitrack project/timeline, cloud mix save, or direct provider-backed processing of a selected recording. The Audio → Story panel explicitly warns that file transcription and audio analysis are not connected.

### Confirmed risks and required fixes

| ID | Severity | Finding | Evidence | Required remediation |
|---|---|---|---|---|
| AUD-01 | P1 | Music and speech provider calls execute synchronously inside API request handlers; Lyria client timeout is 300 seconds and TTS is also request-bound | `music_service.py`, `speech_service.py`, provider adapters, route handlers in `main.py` | Move provider execution and media collection to durable worker/outbox jobs; return job ID quickly; survive Render sleep/restarts and browser closure |
| AUD-02 | P1 | Quote replay and per-user rate-limit checks are read-then-write sequences, not atomic reservations | Music/speech/video services query `generation_jobs` for used quote and recent count before inserting a job | Replace with one database RPC/transaction: unique owner+quote/idempotency constraint, atomic quota reservation, job/outbox insertion; concurrency test two simultaneous requests |
| AUD-03 | P1 | Music records the estimated flat price as `actual_cost_usd`; speech does not persist a verified actual cost; provider usage/billing reconciliation is absent | Music service writes quote price to actual cost; speech sets only estimated max; tests mock provider | Store provider usage when available; distinguish estimated, observed and invoiced cost; do not label an estimate as actual; reconcile provider invoice later |
| AUD-04 | P1 | If provider generation succeeds but media persistence fails, music/speech/video generally mark job failed and attempt cleanup; this can hide a provider charge or ambiguous outcome | Exception handlers in three services | Add `reconciliation_required` state and preserve provider operation/usage evidence; never auto-refund or tell user “not charged” when provider outcome is ambiguous |
| VID-01 | P1 | Video completion/persistence is driven by user polling; there is no independent worker to finish the job if the user closes the page | `check_video_generation` fetches provider status and stores MP4 when the status endpoint is called | Worker must poll provider, collect, validate, store and settle independently; browser polling should only read normalized job status |
| VID-02 | P1 | Video estimate uses a fixed per-second amount and an approximate reference-image add-on; final cost is computed from usage only if the provider returns video token usage | `estimate_video`, `check_video_generation` | Confirm model-specific current pricing and usage schema against official billing; preserve a cost-unknown flag when usage is missing; don't silently treat quote as invoice |
| AUD-05 | P2 | TTS estimate is approximate (words/sec and chars/4) and has a hard-coded price validity date; only English/Russian are offered in UI although the service accepts a language code | `speech_service.py`, `index.html` | Mark quote as range/estimate; verify model names and current rates; expose only tested languages/voices; keep pricing version and source timestamp |
| AUD-06 | P2 | Music model pricing is hard-coded at $0.08/$0.04 and date-stamped; no live price/usage check is present | `music_service.py` | Verify exact model availability and pricing from official Google docs/billing before enabling; version pricing and disable on expiry |
| AUD-07 | P2 | UI says “server configuration ready” when boolean configuration checks pass; it does not mean provider is reachable, has quota, or Storage upload works | `generation_service.py` capability flags and generator quote responses | Separate configured, authenticated, reachable, quota-available, storage-tested and enabled states; show last-check timestamp and explicit unknown state |
| AUD-08 | P2 | Local audio mixer starts all tracks at time zero and exports a flat 16-bit PCM WAV; no track offsets, project save, cloud asset registration or editing timeline | `audio-lab.js` OfflineAudioContext mixer | Keep it as a useful local quick mixer, but label it accurately; later add timeline/offset/fades/trim/normalization and optional project save |
| AUD-09 | P2 | Uploaded audio preview is local-only; browser dictation is not transcription of the selected file and may depend on browser/network support | `audio-lab.js` Audio → Story panel | Clarify labels and keep local privacy promise; add explicit opt-in server transcription only after file validation, quote, consent, secure upload and deletion/retention rules |
| AUD-10 | P2 | Music UI currently exposes a small set of styles and two output lengths; no separate lyric editor, vocal/instrumental switch, vocal type, tempo, instrument controls or two-variant workflow | `index.html` music form and `app.js` payload | Expand product controls only after confirming provider API supports them; preserve free-form prompt as primary control; don't imply unsupported controls |
| VID-03 | P2 | Browser polls at most 36 times and then stops automatic polling; user must return and manually check | `app.js` `pollVideoJob` | Replace with durable server worker and a refreshable job list; do not rely on a foreground tab |
| AUD-11 | P2 | Media records store prompts/transcripts in metadata; retention, user deletion/export and sensitive voice consent policy need explicit product treatment | Music/speech `media_assets.metadata` payloads | Define privacy notice, retention and deletion semantics; do not retain raw recordings unless necessary and disclosed |

### Test quality assessment

The inspected music, speech and video tests use mocked HTTP clients and mocked `_rest` calls. They verify request shape, parsing, basic quote changes, paid-tier gating, quote replay rejection in a sequential case and rate-limit behavior in a sequential case. They do **not** prove:
- real Google model access or billing tier;
- real audio/video output compatibility, duration, codec or media signatures;
- real Supabase private bucket upload, signed URL, RLS or cross-user isolation;
- concurrent quote replay/rate-limit protection;
- worker restart/retry/reconciliation;
- Render request duration or background execution reliability;
- actual provider invoice reconciliation.

### Practical product status

- Local recording/preview and local WAV mix: implemented on the generator branch, not proven deployed.
- Browser dictation: implemented where browser supports SpeechRecognition; it is not audio-file transcription.
- Text-to-speech and Lyria music: provider adapters and UI exist on the generator branch, but require real paid-tier/model/storage smoke tests before public enablement.
- Video generation: asynchronous provider interaction and user-triggered polling exist on the branch; autonomous background completion and full film rendering do not.
- Mini Cinema: scene cards/handoff remain prompts/work orders; no verified end-to-end multi-scene render, audio sync, stitching, final MP4 export or resumable render queue was found in this pass.

### Next engineering actions

1. Introduce a single durable worker lifecycle shared by music, speech and video; keep provider adapters pure and separate.
2. Implement atomic quote/idempotency/quota admission and a canonical ledger before any public paid launch.
3. Add `reconciliation_required` and provider-usage evidence; distinguish estimates from actual/invoiced cost.
4. Add real staging tests using a dedicated test provider project and isolated private Storage bucket; never use production user media for tests.
5. Verify official current model names, API availability, pricing, usage payloads, allowed voices/languages and output codecs before marking each capability enabled.
6. Upgrade audio-lab UX honestly: local preview/mix now; transcription, generated effects and timeline editing as separate clearly-labelled future capabilities.

No provider request, payment, production Storage operation, database migration, deployment or user-media deletion was performed in this audit.


## Image generator, gallery, versions and character library — focused audit (2026-11-30)

### Verified branch and mainline state

The current default-branch main does not contain the image-generation routes/service, gallery routes, character routes or their UI. The relevant implementation is distributed across open draft branches/PRs and is not live merely because the code exists in GitHub.

Reviewed implementation branches:
- feature/persistent-image-gallery (PR #30): first private gallery and image-generation service.
- feature/image-version-history (PR #36): version groups and version entries.
- feature/image-generation-history-link (PR #37): selected history target on new generation.
- feature/reuse-saved-image-as-reference (PR #38): select a saved image as reference.
- feature/character-library-v1 (PR #39): owner-scoped characters and image references.
- feature/character-reference-to-image-video (PR #40), feature/character-prompt-continuity (PR #41), scene-casting/handoff PRs #42–45.
- feature/private-image-reference-proxy (PR #46): authenticated server-side image-reference retrieval.

### What the code already provides on draft branches

- Quote-first Gemini image generation, accepted aspect ratios (1:1, 3:4, 4:3, 9:16, 16:9), 1K/2K options, PNG/JPEG/WebP reference validation, a 5 MB reference cap and an 18 MB generated-image cap.
- Private Storage object paths scoped by owner; gallery queries filter by owner, image kind and bucket; gallery creates short-lived signed URLs.
- Favorites and personal collections, plus image version groups and version labels.
- Saved image reference selection and an authenticated API proxy to avoid browser Storage CORS. The proxy checks ownership, expected object path prefix, allowed MIME types and size while streaming with a hard 5 MB cap.
- Character records with owner-scoped create/update/archive and owner-scoped reference attachment. Archiving is soft (sets is_archived), not media deletion.

### Newly confirmed risks and remediation

| ID | Severity | Finding | Required remediation |
|---|---|---|---|
| IMG-02 | P1 | Image provider execution is synchronous in the request path; a slow image response can outlive browser/API request limits and can fail on Render sleep/restart. | Move provider call, validation, upload and settlement into the shared durable worker/outbox lifecycle; keep request path to quote + atomic admission + job creation. |
| IMG-03 | P1 | Image service checks whether a quote was used with a GET, then separately reserves a daily attempt. A simultaneous replay can pass the GET twice; the daily reservation does not itself establish unique quote idempotency. | Enforce unique owner+quote/idempotency in one Postgres transaction/RPC that atomically reserves quota and creates the job/outbox row. Add a concurrent replay test. |
| IMG-04 | P1 | Provider success followed by Storage or metadata failure is a multi-system partial-failure case; cleanup cannot prove that the provider did not charge. | Persist provider operation ID/usage before storage; use explicit reconciliation_required state; retry idempotent storage/metadata steps; never refund on ambiguous provider outcome. |
| IMG-05 | P1 | Gallery/reference code uses private signed URLs with 30-minute expiry. The proxy is a safer server path for references, but UI paths must handle expired URLs and refresh rather than showing broken thumbnails. | Refresh signed URLs on demand; prefer authenticated proxy for internal reference transfer; do not expose service-role credentials or permanent public URLs. |
| IMG-06 | P1 | The image proxy is a good security improvement but current tests are mocked; no verified real private-bucket roundtrip or cross-user denial test exists. | In isolated staging, upload a synthetic image, read it through the authenticated proxy as owner, assert another account gets 404, and test MIME/size/path rejection. |
| IMG-07 | P2 | Gallery listing is capped at 60 assets; character-library assembly also maps references against at most 60 recent images. Older referenced assets can disappear from the character response even though the reference row remains. | Add cursor pagination and fetch only referenced asset IDs for character views; don't silently omit valid old references. |
| IMG-08 | P2 | Version creation computes max(version_number)+1 through separate REST reads/writes. Concurrent additions can race; conflict resolution may not preserve the intended sequential version number. | Move version numbering to a database transaction/RPC with unique (owner, group, version_number); test concurrent additions. |
| IMG-09 | P2 | Creating a version group and inserting its original version are two separate writes. A failure between them leaves an empty group. | Create group and first version atomically in one RPC/transaction; add repair/cleanup for legacy empty groups. |
| IMG-10 | P2 | Character library list is capped at 100 characters and 500 references; archive is implemented but a visible restore/unarchive workflow was not confirmed. | Paginate; add explicit restore action and archived-items view; preserve all references when archiving. |
| IMG-11 | P2 | Generation pricing is hard-coded and date-stamped; a configured key + a manually-set paid-tier flag is not proof of current model availability, quota or a successful Storage roundtrip. | Before enablement, verify current official model/rates and run isolated live smoke tests; expose configured/reachable/quota/storage-tested as separate states. |
| IMG-12 | P2 | Browser-to-provider handoff and character prompt continuity are spread across several draft PRs. Mergeable status alone does not prove the combined UI works against one compatible API contract. | Integrate on one staging branch, establish a typed request/response contract, then test gallery→reference→character→image/video→scene handoff end-to-end. |

### Image-library test coverage gap

Existing unit tests and PR CI can validate service logic with mocked HTTP/REST responses. They do not prove:
- real Gemini image generation with the configured project/tier;
- actual generated file signatures, dimensions, MIME and output-size handling;
- upload/download through the real private Supabase bucket and storage policies;
- owner isolation across two authenticated users;
- signed URL expiry/refresh behavior;
- concurrent quote replay, quota reservation or version numbering;
- cross-device persistence and pagination;
- full browser flow on a phone.

### Product status (do not overstate)

- The draft branches contain substantial image/gallery/character implementation; the current main branch does not expose it as a finished production feature.
- A saved-image reference proxy exists in draft code and has mocked tests; live private Storage verification is outstanding.
- Character records and soft archive exist in draft code; recovery UX and pagination are not yet confirmed.
- The gallery/history features must preserve all existing user media. Audit and migration work must never delete images or clean up creative examples.

### Next safe engineering sequence

1. Reconcile the image feature branches against the unified generation foundation and one canonical API schema; do not merge PRs independently in arbitrary order.
2. Implement durable job/outbox execution and a single atomic quote/quota/idempotency admission.
3. Make image version numbering and group initialization transactional.
4. Add cursor pagination and robust character reference resolution; add restore-from-archive UI.
5. Run isolated live staging tests against a dedicated provider project and private test bucket, including two-user isolation and expiry.
6. Only after evidence is recorded, propose a reviewed PR sequence for merge; production migration/deployment remains a separate approval gate.

No image, character, collection, version, Storage object or user creative asset was deleted or modified during this audit.


## Cross-studio architecture, project persistence and finance integration — focused audit (2026-11-30)

### Important distinction: there is a substantial integration branch, but it is not production

PR #2 (draft, open, not merged) is based on current main and carries a clean integration branch `integration/clean-review` at commit `11abb23ae53fcd70c3e039d43c7e213453125b58`. Its PR description records a successful source-branch GitHub Actions run `45081015951`, including backend unit tests and PostgreSQL migration/concurrency integration tests, but explicitly requires CI to run again on the clean integration branch. It also says no production migrations, payment provider, billing, provider spend limits or secrets were changed. Render remains on main. Do not treat PR #2 code as live.

PR #1 is a separate, large open non-draft audit branch `audit/full-project-review`; it changes overlapping backend/frontend and finance/generation areas. PR #2's clean integration work is not a license to merge PR #1 wholesale. Establish ancestry, exact file diffs and test evidence before choosing one canonical integration line.

### Project persistence and Mini Cinema

The clean integration branch includes `movie-storage.js`, a local IndexedDB recovery vault (`pwa-studio-local-vault`, database version 1, store `records`) while retaining localStorage as a synchronous compatibility cache. In `app.js`, account refresh triggers generation-job restoration, restores local movie storage for the active user, loads cloud movie projects, roles and entitlements. The branch also includes account-scoped project synchronization work and generation-job restoration hooks.

This is a meaningful resilience improvement, but local IndexedDB is a device-local recovery copy, not a cloud backup. A device change, browser-data clear or storage eviction can still lose local-only drafts. Cloud persistence must be tested separately, including offline edits, two devices, account switching, concurrent edits, deletion tombstones, restore and network interruption. Never describe IndexedDB alone as cloud save.

### Shared generation worker and lifecycle

The clean integration branch contains a provider-neutral generation job service, worker, worker runtime/repository, result storage validation and storage-recovery planner. The worker uses leased jobs/heartbeats, checks provider identity and requires provider idempotency support before submission; it uses the stable job ID as the provider idempotency key across retries. Result validation checks owner-scoped object path, bucket and SHA-256. Recovery logic classifies pending/orphan storage objects rather than blindly deleting them.

Critical scope limitation: the inspected worker implementation is image-centric (`ImageGenerationProvider`, `PrivateImageStorage`, image upload). Its existence does not prove all music, speech, video, avatar and 3D providers are connected to the same durable worker. Provider adapters must be added one modality at a time and verified end-to-end.

### Credits, payments and owner operations

The clean integration branch includes distinct services for credit wallet, pricing, payment orders, plan quotas/entitlements, finance authorization and finance operation requests. Payment order creation is server-priced and idempotent; catalog-backed purchase orders derive authoritative price/currency from approved database snapshots. Finance operations are represented as explicit requests rather than unrestricted wallet mutation. Initial entitlement grant is disabled unless explicitly configured.

PR #3 (draft) adds read-only one-statement finance integrity snapshots across wallet, ledger, holds, credit lots, generation provider costs, payment orders, verified provider events, purchase snapshots, fulfillment outbox, subscriptions, approved plans, quotas and refund evidence. It includes migrations 0099–0103 and disposable-database tests. It is based on `integration/clean-review`, not main, and must be reviewed as an extension of PR #2—not merged independently against main. It is an audit layer, not proof that production accounting is populated or reconciled.

PR #10 (draft) is a separate atomic AI budget admission change, based on `fix/supabase-secret-key-headers-2026-11-29`. It is not the shared customer credit wallet. Reconcile it with the canonical provider-cost reservation functions in the integration branch before selecting a single admission path; avoid double reservations and duplicate ledgers.

PR #23 is documentation-only lifecycle design. It must be reconciled with the concrete job/outbox implementation already in PR #2 so the design does not create a second incompatible schema or worker model.

### Newly confirmed risks and remediation

| ID | Severity | Finding | Required remediation |
|---|---|---|---|
| SYS-01 | P1 | Several broad branches overlap: PR #1 audit/full-project-review, PR #2 integration/clean-review, PR #3 finance audit, PR #4 auth/key compatibility and PR #10 budget admission. | Select one canonical base branch; rebase/rebuild dependent PRs onto it and compare migrations/routes/schema before any merge. |
| SYS-02 | P1 | PR #2 CI success belongs to its source branch run, not necessarily its current clean integration head. | Trigger and inspect fresh CI for exact head SHA 11abb23...; require backend, frontend, migration and concurrency jobs green before merge. |
| SYS-03 | P1 | Durable worker inspected in PR #2 is image-centric. Other modalities may still execute synchronously or use separate provider polling. | Inventory each adapter's execution path; route all modalities through one durable job contract and worker/outbox with provider-specific retry/idempotency support. |
| SYS-04 | P1 | Local IndexedDB recovery and cloud project persistence are separate layers. | Test device-local recovery and cloud synchronization independently; report save status truthfully (local, syncing, cloud-confirmed, conflict, offline). |
| SYS-05 | P1 | Finance has several layers (AI budget, user credits, plan quota, payment orders, provider costs, refund ledger). | Keep them distinct but reconcile through stable job/order IDs; define one authoritative wallet ledger and one provider-cost ledger. Never subtract provider budget directly from user balance. |
| SYS-06 | P1 | Finance snapshot migrations 0099–0103 are on PR #3 based on PR #2, not production. | Validate the full ordered migration inventory and disposable PostgreSQL test suite; only then propose a migration release plan. |
| SYS-07 | P2 | Worker requires provider idempotency support; unsupported providers are rejected rather than risking duplicate paid operations. | For each provider document native idempotency guarantees or implement a safe operation journal/reconciliation path; do not simply disable the guard. |
| SYS-08 | P2 | Storage recovery planner identifies orphan candidates but this audit did not verify any automated cleanup or production run. | Keep recovery report read-only first; require retention/grace period, job-state cross-check and human-reviewed deletion before any cleanup automation. |
| SYS-09 | P2 | Local IndexedDB can be unavailable, blocked by another tab or evicted by the browser. | Add visible fallback/error states, quota monitoring and verified cloud save; do not silently report saved when IndexedDB write fails. |
| SYS-10 | P2 | PR #3 finance audit and PR #10 AI budget admission may overlap provider-cost evidence. | Assign ownership of provider reservation, actual-cost event, settlement and snapshot fields; add duplicate-write/replay tests across services. |

### End-to-end acceptance matrix required before production

1. Project lifecycle: create/edit/save offline/reconnect/sync on second device/switch accounts/restore version/soft-delete and restore; assert no cross-user leakage or lost update.
2. Generation lifecycle: quote, explicit confirmation, idempotent job admission, worker lease, provider operation, private storage, integrity verification, settlement, notification; simulate process restart at every boundary.
3. Shared media: generated asset appears once in gallery, can be attached to a character and scene, remains private, and can be handed to the correct studio without copying or deleting source media.
4. Finance: one confirmed payment fulfills once; one generation reserves once; provider actual cost records once; ambiguous timeout remains under reconciliation; refunds do not over-refund; purchased credit and subscription quota remain distinguishable.
5. Operations office: metrics carry source, timestamp, currency and coverage; read-only account-wide views; secrets excluded; every proposed financial or production mutation requires separate owner approval.

### Next safe engineering sequence

1. Obtain exact current head SHAs and fresh CI for PR #1/#2/#3/#4/#10; inspect changed migrations and route contracts.
2. Treat `integration/clean-review` as a candidate integration base only; do not merge until fresh CI and dependency graph are verified.
3. Build a modality matrix showing provider, adapter, durable worker support, idempotency, output ingestion, cost settlement and staging evidence.
4. Run isolated two-account project/media/worker/finance tests; no production data or user assets.
5. Update PR #48 with the final integration graph and prioritized remediation tickets.

No production account, user project, media asset, wallet, provider balance, payment, secret or deployed service was modified during this audit.


## Kati, account boundaries, moderation and Owner Operations — focused audit (2026-11-30)

### Verified current architecture and branch boundaries

The current main branch contains authenticated text chat, chat history-related UI in the broader integration branch, direct messaging, notifications, user reports, suspensions and public-profile services. PR #2 (`integration/clean-review`) adds a broader set of account, privacy, direct-messaging, support and owner-finance controls, but is still open/draft and not deployed. The Kati canonical-name change is PR #47 (`fix/kati-canonical-name`), a separate draft branch. The Owner Operations Office is PR #48 and currently documentation/specification only; no dedicated production owner route or Guardian runtime was verified.

The clean integration branch includes `backend/app/services/ai_service.py`; it explicitly enables only DeepSeek and deliberately has no automatic provider fallback. Synchronous AI calls use bounded in-process concurrency and reserve estimated provider cost before the call; ambiguous provider failures are not blindly retried. This is useful protection for text chat but is not durable queued processing and does not itself establish Kati voice/TTS.

### Authentication and owner authorization

The integration branch `auth.py` verifies bearer tokens through Supabase JWKS and provides `require_admin` plus a narrow `OWNER_CAPABILITIES` allowlist. Unknown capabilities fail closed; denied access is audited. Finance authorization primitives require explicit grants and scope, prohibit self-approval and require an independent executor for high-risk actions. However, the inspected `FinanceGrant` is a trusted server-resolved snapshot primitive; this audit did not confirm a complete persistent grant-resolution registry and owner-office MFA/re-auth enforcement. An admin role alone must not be treated as a blanket finance or production mutation permission.

### Kati / assistant experience

- Current main has Kati/text-assistant UI and authenticated chat route; the integration branch adds assistant API tests and account/history integration.
- PR #47 updates canonical identity documentation and name variants. It does not deliver speech recognition, microphone permissions, TTS, a live speaking avatar or an always-on agent.
- The inspected `ai_service.py` is DeepSeek text/vision, not a TTS implementation. No verified Kati TTS provider adapter or voice playback lifecycle was found in the integration branch paths inspected.
- Conversation history must be owner-scoped and account-switch safe; client-side UI state alone is not a privacy boundary. The browser must never store provider credentials.

### Moderation, messages and notifications

Main branch includes services/routes for reports, suspension/revocation, notifications, direct messaging, blocks/unblocks, message edits and delete-for-self. Integration branch adds a direct-messaging API module, profiles and support inbox. This is a solid base for a creator community and admin inbox.

However, the content-safety module explicitly describes itself as a conservative first-layer text keyword/pattern guard, not complete moderation. It says image/video moderation, reports, appeals and human review are separate. Thus it must not be represented as a comprehensive safety system. Need independent image/video/audio checks, spam/rate controls, report review, appeal lifecycle, moderator audit trail and safe handling of user uploads. Do not make a permanent-ban claim without verified enforcement on every relevant API path.

### Owner Operations Office

PR #48 specifies a private owner-only route, allowlist/deny-by-default, read-only first, audit and finance separation. The integration branch already has useful admin read-only APIs for AI provider readiness, AI budget/usage, site analytics, provider costs and wallet summaries; sensitive reads are audited and financial endpoints return no-store. Provider status exposes only safe metadata, and only DeepSeek is enabled in the inspected implementation.

Gaps before an owner office can be called operational:
- dedicated route/UI and independent owner authorization are not present on main;
- MFA or step-up re-authentication for sensitive views/actions was not verified;
- no complete cross-studio system-health dashboard/alerting pipeline was verified;
- no unified incident journal linking deploy SHA, request/job IDs, provider operation IDs and finance reconciliation was verified;
- no Guardian agent execution surface was verified. Keep any future Guardian read-only by default, with narrowly scoped actions and separate explicit approval for writes.

### Newly confirmed risks and remediation

| ID | Severity | Finding | Required remediation |
|---|---|---|---|
| KAT-02 | P1 | Kati canonical-name PR #47 is documentation/prompt identity work, not voice/avatar implementation. | Keep identity and voice milestones separate; build explicit mic consent, recording indicator, cancel/stop, TTS playback, language/voice controls and mobile permission tests. |
| KAT-03 | P1 | No verified TTS adapter/voice lifecycle was found in the inspected integration branch; text DeepSeek service is not speech synthesis. | Add a dedicated provider adapter, cost/retention policy, generated audio storage and playback tests; never imply voice is live until tested. |
| KAT-04 | P1 | Chat history and browser state can leak across account switches if caches are not keyed and cleared by verified user ID. | Test two-account switching, sign-out, token expiry, guest→registered transition and server-side owner scoping; never trust a client-supplied owner ID. |
| MOD-02 | P1 | Existing keyword guard is explicitly not comprehensive and does not cover image/video moderation. | Add layered modality-specific checks, human review, reports/appeals, rate limits and adversarial tests; fail safely when required moderation service is unavailable. |
| MOD-03 | P1 | Reports/suspensions/direct messaging exist on main, but comprehensive enforcement coverage across every write/upload/generation endpoint was not proven. | Map all user-controlled ingress routes and enforce suspension, block, rate and moderation gates consistently at server boundaries. |
| OWN-02 | P1 | Owner office is a spec only; admin role/capabilities are not equivalent to a verified private owner-only office with step-up auth. | Implement server-side owner UUID allowlist, deny-by-default route, MFA/reauth, audited reads, no-store responses and explicit capability map before UI exposure. |
| OWN-03 | P1 | Finance authorization primitives exist, but persistent grant resolver and complete two-person execution workflow were not verified. | Implement trusted grant registry, expiry/revocation, scope checks, independent requester/approver/executor and audit evidence; keep all money-moving actions unavailable until complete. |
| OWN-04 | P2 | Current admin AI/provider reports cover selected operational metrics but not a unified all-modality health/incident ledger. | Add source/timestamp/freshness/coverage fields and correlation IDs across deploy, job, provider, storage and finance events. |
| SEC-02 | P1 | A passing text safety test or a hidden admin button does not prove complete platform security. | Test authorization at every backend endpoint and storage policy, including direct API calls, guest sessions and cross-account object IDs. |
| SEC-03 | P2 | Privacy consent and privacy-request primitives exist on integration branch, but end-user data export/deletion completion and retention jobs were not verified. | Define operational retention/deletion workflow, evidence and provider/storage propagation; distinguish submitted request from completed erasure. |

### Acceptance tests required

1. Kati: two accounts cannot read each other's history; sign-out clears in-memory/private caches; provider key never reaches browser; rate limit and timeout do not create duplicate charges.
2. Voice: microphone permission denied/granted/revoked; visible recording state; stop/cancel; Russian and Kazakh sample tests; TTS failure fallback; no recording retention without explicit policy/consent.
3. Community: suspended user cannot send messages, upload, publish or generate; blocked pair cannot message; report creates a reviewable case; moderator action and appeal are audited; cross-user data access denied.
4. Owner office: non-owner denied by backend even with guessed URL; owner without step-up denied for sensitive actions; no secrets in response/logs; reads audited; finance mutation requires independent approval/execution and remains disabled in phase 1.
5. Privacy: consent version and withdrawal recorded; export/deletion requests are idempotent; deletion is not marked complete until all defined systems confirm.

### Next safe sequence

1. Keep PR #47, PR #48 and PR #2 distinct; establish exact dependency/CI state before merging.
2. Complete Kati text/history isolation tests first, then design voice/TTS as a separate provider and privacy workstream.
3. Map moderation/suspension enforcement to every API and storage ingress, then add missing modality moderation and appeals.
4. Implement Owner Office read-only route with server allowlist + step-up auth + audit before any Guardian automation.
5. Only after tests, propose a reviewable PR series; no production roles, migrations, secrets, media or deployments changed in this audit.


## Infrastructure, CI, migrations and deployment audit (2026-11-30)

### Render: live account metadata (read-only inspection)

The Render workspace currently lists four services associated with this repository:
- Production API `pwa-studio-creative-ai`: Docker web service, Free plan, Frankfurt, branch `main`, auto-deploy on commit, public IP allowlist `0.0.0.0/0`, URL `https://pwa-studio-creative-ai.onrender.com`.
- `pwa-studio-kati-test`: separate Docker web service, Free plan, Frankfurt, branch `feature/unified-generation-foundation`, auto-deploy on commit, public IP allowlist `0.0.0.0/0`, URL `https://pwa-studio-kati-test.onrender.com`.
- `pwa-studio-creative-ai PR #6`: preview-like Docker service on `fix/movie-sync-account-guards`, parented to production.
- `pwa-studio-pr-6-ui-test`: static test service on `fix/movie-sync-account-guards`.

Production's latest recorded build and deploy events in the inspected event page succeeded on 2026-11-29. The Kati test service also has recent successful build/deploy events. This confirms successful Render build/deploy events only, not application-level functional health or end-to-end feature correctness. Direct health endpoint inspection from this audit environment was inconclusive.

Important discrepancy: live Render service metadata reports an empty `healthCheckPath` for production and Kati test, while the repository `render.yaml` declares `/api/health` for the Blueprint service. Confirm the active service's intended health-check configuration and apply only after approval. A health check is not a substitute for dependency readiness or synthetic tests.

The test service is publicly reachable at the Render subdomain and uses `0.0.0.0/0`, just like production. This may be acceptable for a deliberately public test, but it must be treated as internet-exposed. Verify that it has separate test-only Supabase credentials, AI provider keys, data and buckets; never reuse production service-role keys or production data in the test branch. No secret values were read.

### Docker and dependency baseline

`backend/Dockerfile` uses Python 3.12 slim, disables bytecode, runs as non-root UID 10001 and binds Uvicorn to `0.0.0.0:${PORT:-8000}`. These are positive baseline choices. However:
- `backend/requirements.txt` uses broad version ranges (FastAPI, Uvicorn, Pydantic Settings, LiteLLM, PyJWT, HTTPX) and there is no committed lock/constraints file on main;
- the Docker build installs directly from those ranges, so identical source commits can resolve different dependency versions over time;
- no automated dependency vulnerability/SBOM scan was verified on main;
- no container image scan or reproducible build attestation was verified.

Recommended: introduce a tested constraints/lock strategy, automated Dependabot or equivalent updates, pip audit/SCA and image scan in CI; update versions only in isolated PRs with full tests. Do not perform blind mass upgrades.

### CI and test coverage on main

The only workflow file in `.github/workflows` on main is `kati-checks.yml`. It checks JavaScript syntax, Python compilation and presence of selected Kati UI strings. It does not run backend pytest, PostgreSQL migration tests, browser/mobile tests, security tests, dependency scanning or end-to-end generation tests. The main commit inspected had no combined status entries returned by the GitHub status endpoint; that is not proof that no workflow ever ran, but it means no status evidence was available for that SHA through this query.

Broader backend/unit/integration workflows exist in draft feature branches (including PR #2 and PR #10), not as confirmed main-branch gates. Their checks must be rerun against the chosen clean integration head before merge. A passing syntax check is not a release gate.

### Migration inventory and collision

The main branch currently contains migrations 0001–0011, but has two distinct files with the same `0005` version prefix:
- `0005_cloud_projects_and_storage.sql`
- `0005_moderation_admin.sql`

This is a migration-history collision risk for tools that identify migrations by version prefix. Do not apply migrations blindly or rename an already-applied migration. First compare the live Supabase migration history to the exact repository files, determine which version(s) actually ran, and create a forward-only repair plan. Draft branches add further migration numbering and previously identified duplicate-prefix conflicts; build one canonical ordered migration manifest across all candidate PRs before any schema change.

### Runtime logs

A read-only Render log query returned two historical `400 Bad Request` errors from Supabase REST reads of `user_notifications` on 2026-11-25. No newer warning/error app log entries were returned in that query window. The error's underlying cause is not established by the log line alone; likely areas to check are deployed schema/policy/column compatibility and notification service query shape. Reproduce with a sanitized test account against staging, inspect the exact response body there, and verify the table/policy migration state before changing production.

### Additional infrastructure risks

| ID | Severity | Finding | Required remediation |
|---|---|---|---|
| INF-01 | P1 | Production Render metadata has no configured HTTP health-check path despite `/api/health` being declared in `render.yaml`. | Reconcile dashboard/Blueprint state; configure the intended lightweight health check after explicit approval and verify success events. |
| INF-02 | P1 | Separate Kati test service is internet-exposed and auto-deploys from a feature branch. | Verify strict separation of credentials, database, buckets and test data; add rate limits/abuse controls; disable or restrict the test service if it is no longer needed, only with approval. |
| INF-03 | P1 | Duplicate migration version prefix `0005` on main. | Freeze schema rollout; compare live migration history; prepare a forward-only, collision-free migration plan. |
| INF-04 | P1 | Main CI validates syntax and Kati markers only; no backend test or migration test gate is confirmed on main. | Add backend unit tests, disposable PostgreSQL migration/concurrency tests, frontend tests and security checks as required branch protection gates. |
| INF-05 | P2 | Runtime dependency ranges are not locked, reducing build reproducibility. | Adopt lock/constraints and automated vulnerability scanning with controlled upgrades. |
| INF-06 | P2 | Render Blueprint and live service settings differ for health check; `render.yaml` also declares several legacy provider variables while current inspected AI adapter enables DeepSeek only. | Make IaC the documented source of truth; remove stale provider declarations only after confirming no service depends on them. |
| INF-07 | P2 | Historical notification REST 400 errors lack correlated request IDs and response diagnostics in the observed log line. | Add sanitized structured error category, request/job correlation ID and schema/policy diagnostics without logging message bodies or credentials. |
| INF-08 | P2 | No confirmed continuous uptime/synthetic checks, alert routing, backup-restore drill or disaster-recovery RTO/RPO evidence was found in this audit. | Define uptime checks, alert owner, backup schedule, restore drill, RPO/RTO and recovery runbook; verify actual Supabase backup plan separately. |

### Release readiness gates

Do not call the platform publicly launch-ready until all of the following are evidenced:
1. one canonical integration branch and a fresh green CI run on its exact head;
2. unique, ordered migrations reconciled against live Supabase migration history;
3. staging isolated from production secrets, users, data and Storage;
4. production health check and alerting verified;
5. backup restore rehearsal and documented RPO/RTO;
6. two-account authorization/RLS/Storage isolation tests;
7. representative image, video, audio, speech and export workflows tested against real staging providers and storage;
8. finance quote/reserve/settle/refund/idempotency and provider-cost reconciliation tests;
9. mobile browser/PWA offline, account switching, upload recovery and accessibility checks;
10. rollback procedure and owner sign-off.

No Render configuration, secrets, production database, migration history, deployment, user data or creative media were changed during this inspection.
