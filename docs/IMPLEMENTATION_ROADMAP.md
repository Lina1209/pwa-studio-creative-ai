# PWA Studio — implementation roadmap and status

Last reviewed: 2026-11-29

For the complete product vision, platform rules, prohibited-content taxonomy, filters, bans, appeals, privacy/security requirements, rights/consent, testing strategy, and phased plan, see [ARCHITECTURE_SECURITY_AND_PRODUCT_PLAN.md](./ARCHITECTURE_SECURITY_AND_PRODUCT_PLAN.md).

This document is the working source of truth for the next implementation stages. It distinguishes deployed/verified behavior from UI prototypes and planned work. A database migration in this repository is **not** considered applied to the live Supabase project until it has been run and verified there.

## Verified foundation

- Frontend: Vanilla JavaScript / HTML / CSS, deployed through GitHub Pages.
- Backend: FastAPI on Render.
- Authentication and database: Supabase Auth and Postgres.
- AI provider: DeepSeek through LiteLLM.
- AI Companion chat endpoint responds successfully.
- AI usage telemetry writes to `public.ai_usage`; a real row was verified on 2026-11-21 (provider `deepseek`, model `deepseek-flash`, token counts and cost recorded).
- The live database required an explicit `GRANT INSERT ON TABLE public.ai_usage TO service_role`; the privilege check returned true.
- AI Companion history is connected to Supabase; a new conversation and both messages were visible after a browser refresh on 2026-11-21. RLS owner policies are present; logout/login, account-switch behavior, and two-account isolation still require end-to-end verification.
- Mini Movie Studio has a local-first cloud sync implementation in `app.js`. Migration `0005_cloud_projects_and_storage.sql` was applied to live Supabase; `public.projects` and the private `studio-media` bucket were verified. A test movie row was independently confirmed in Supabase and remained visible after browser refresh. Cross-device persistence, conflict behavior, and deletion synchronization still require verification.
- Audio Studio has a navigable UI and local microphone/file preview only. It does not yet upload media or call speech/music generation services.

## Kati assistant and guest access (2026-11-29)

- PR #27, `feature/kati-russian-live-assistant`, was merged into `main`. It adds the Russian-language Kati persona, the assistant screen and character states, and the existing authenticated chat integration. The dedicated GitHub Actions run for the PR head completed successfully.
- The merge and CI result do **not** prove that the static frontend and Render backend have both been deployed. Follow the release steps in [KATI_ASSISTANT_LAUNCH.md](./KATI_ASSISTANT_LAUNCH.md) and verify a real signed-in conversation plus persisted history before calling the launch complete.
- Guest chat remains a separate draft in PR #25 (`feature/kati-guest-chat-foundation`). It requires enabling Supabase Anonymous Sign-Ins, applying migration `0014_guest_chat_rate_limits.sql`, and deploying/testing the backend. The migration has not been verified against the live database; do not enable the guest entry point yet.
- PR #26 (`feature/studio-generators-foundation`) is a draft stacked on PR #25. It adds an authenticated capabilities endpoint and explicit provider-not-configured states. No speech, music, image, video, avatar, or rendering provider worker is connected by this change.
- Keep PR #25 and PR #26 unmerged and undeployed until their dependency chain, CI checks, Supabase setup, ownership/RLS, and end-to-end acceptance tests are verified.

## Creative generation platform foundation (2026-11-29)

- Added an authenticated `GET /api/generation/capabilities` endpoint. It explicitly reports that paid generation adapters are not configured yet; queued requests must not be mistaken for completed provider work.
- Existing `generation_jobs` and `media_assets` schema is the shared foundation for audio, voice, video, image/avatar and rendering workflows.
- Next implementation priority: speech synthesis adapter and worker, then music/sound effects, followed by video and avatar workflows. Provider selection and credentials are intentionally not guessed or hardcoded.
- Full contracts and release gates: [CREATIVE_GENERATION_PLATFORM_CONTRACT.md](./CREATIVE_GENERATION_PLATFORM_CONTRACT.md).

## Workstreams and acceptance criteria

### 1. AI Companion persistent history
**Current state:** migration `0004_assistant_chat_history.sql` was applied to live Supabase. Frontend saves and reloads conversation titles and user/assistant messages. A test conversation survived a browser refresh on 2026-11-21.

Remaining verification: test logout/login and confirm that a second account cannot read or modify the first account's conversations. Existing AI replies continue to work.

### 2. Cloud project and media persistence
**Current state:** local-first cloud sync code targets `public.projects`. Migration `0005_cloud_projects_and_storage.sql` has been applied and verified in live Supabase; the table, owner policies, private `studio-media` bucket, and a real test project row were checked. The project remained visible after browser refresh. Cross-device sync and deletion/conflict behavior are not yet verified. No media upload UI exists yet.

Next tasks:
1. Test create, edit, rename, copy, and delete flows against Supabase; verify same-account cross-device persistence.
2. Test conflict behavior and deletion synchronization without losing local drafts; review tombstone/restore behavior.
3. Add a media library upload/list/delete UI using the private bucket; validate file size and MIME type in the client and enforce Storage limits/RLS server-side.
4. Add media metadata records and signed URL previews; never make user media public by default.

Done when: cloud projects survive across devices, owner isolation is verified with two accounts, and private media can be uploaded and retrieved only by its owner.

### Local audio and video playback (browser-only)
**Current state:** a first local playback workspace is added to the Video Editor in the active feature branch. It supports selecting one audio file and one video file, native playback controls, playback-rate selection, clear/reset, and local object-URL cleanup. The files are not uploaded and no external provider is called. Browser/codec support varies by device.

Remaining work: test MP3/WAV and MP4/WebM on Android and desktop; add playlist/library integration only after private media upload and metadata are verified. This is playback, not a timeline editor or media conversion/export feature.

### 3. Audio Studio
**Current state:** six-section UI; local microphone recording and audio-file preview only. No server upload or model calls.

Tasks:
1. Keep the current interface intact while separating local preview from cloud actions.
2. Implement secure upload to private storage and user-owned audio assets.
3. Add provider-neutral backend job interfaces for text-to-speech, music, sound effects, and voice workflows.
4. Add job status, cancellation/timeouts, quota/cost metering, and clear error states.
5. Treat voice cloning as a separate consent-gated feature: verify the speaker's authorization, keep samples private, and provide deletion controls.
6. Add editing/mixing only after a stable media asset model exists.

Done when: a user can upload/record, securely store, generate or process supported audio, preview it, and export it with usage tracked.

### 4. Character Library
**Current state:** a `studio_characters` table is reported in the existing database foundation; the full workflow is not implemented or verified.

Tasks:
1. Inspect the actual schema and RLS policies before relying on the table.
2. Build owner-scoped character CRUD and private reference-image storage.
3. Store reusable character descriptions, visual references, continuity notes, and consent/provenance metadata.
4. Add provider adapters for character/reference image generation only after choosing supported providers.
5. Add scene-level character reuse and consistency controls.

Done when: a user can save, edit, reuse, and delete their own characters across projects, without cross-account access.

### 5. Video generation and production pipeline
**Current state:** production planning/editor UI and local notes exist; video generation, timeline rendering, and MP4 export are not connected.

Tasks:
1. Define provider-neutral video job and asset interfaces.
2. Add server-side provider credentials only; never expose keys in frontend code.
3. Implement queued jobs, polling/webhooks, retries, cancellation, failure handling, and cost metering.
4. Link scene prompts, character references, generated clips, audio, and project versions.
5. Implement timeline assembly and export after media contracts are stable.
6. Test provider terms, rights, safety, retention, and per-user quotas before public launch.

Done when: a project can generate scene assets, assemble a timeline, and export a playable film with ownership and usage records.

### 6. Site analytics and Live World
**Current state:** concept only; no verified visitor analytics implementation.

Tasks:
1. Define privacy-preserving first-party event collection and retention.
2. Count page visits separately from approximate unique browsers; do not claim exact human identity.
3. Count registered accounts from Supabase Auth using a server-side trusted query.
4. Track approximate active sessions with short-lived heartbeats and expiry.
5. Track peak concurrent sessions and daily/overall totals without exposing personal data.
6. Add optional country-level geolocation only from a trusted privacy-reviewed source; never store precise location or expose IP addresses.
7. Build the statistics panel and globe only after data quality and privacy rules are settled.
8. Exclude known bots where feasible and label all visitor figures as estimates.

Done when: totals persist across deploys, refreshes do not inflate unique visitors, active counts expire correctly, and public output contains aggregates only.

### 7. Community chat and moderation
**Current state:** concept only; no verified public chat implementation.

Tasks:
1. Design channels/messages, membership, reports, moderation actions, and audit history.
2. Require authenticated accounts to post; optionally allow guests to read only if explicitly configured.
3. Enforce all permissions in Postgres RLS and/or backend authorization, not merely by hiding UI controls.
4. Support message deletion, user mute/temporary ban/permanent ban, unban, report review, pinning, and chat lock.
5. Make administrator identity derive from the trusted server-side admin configuration/role; never accept an admin flag from the browser.
6. Add rate limits, spam/link controls, retention policy, and abuse-report handling.
7. Keep community chat separate from private AI Companion conversations.

Done when: users can chat safely, moderation is enforced server-side, and admin actions are auditable.

## Recommended implementation order

1. Stabilize current foundation: account switching, AI context/isolation, admin authorization, Mini Movie Studio labels, version restore, cloud conflict/deletion behavior.
2. Build private media upload and asset metadata on the already-applied Storage foundation.
3. Verify schema/RLS and build Character Library.
4. Implement platform rules, backend safety filters, moderation, reports, bans, appeals, and audit controls before opening community posting or unrestricted generation.
5. Build Audio Studio upload and provider/job framework.
6. Build image/video provider/job pipeline and then timeline/export.
7. Implement privacy-preserving visitor analytics and Live World.
8. Implement community chat after moderation controls are enforceable.
9. Complete quotas, billing, rights/privacy review, and launch readiness.

## Release and safety rules

- Work in small commits and verify each change before proceeding.
- Never put Supabase service-role keys or AI provider keys in frontend code, GitHub, or chat.
- Do not apply migrations blindly to production; inspect live schema first and apply one reviewed migration at a time.
- Preserve existing local drafts and user content during cloud migration.
- Enforce ownership and admin privileges server-side and with database policies.
- Record AI/media usage and enforce quotas server-side before opening paid features.
- Obtain explicit consent for voice cloning and use of real people's likenesses.
- Clearly distinguish implemented, prototype, and planned features in the UI and documentation.


## Platform rules and moderation

The detailed policy and moderation plan is maintained in [ARCHITECTURE_SECURITY_AND_PRODUCT_PLAN.md](./ARCHITECTURE_SECURITY_AND_PRODUCT_PLAN.md), including policy taxonomy, layered filters, enforcement ladder, temporary/permanent bans, appeals, audit logging, and privacy requirements. These capabilities are planned and must be enforced server-side; frontend-only filters or hidden buttons do not count as security.


### Gemini speech adapter preparation (2026-11-29)

- Added server-only `GEMINI_API_KEY` and `GEMINI_TTS_MODEL` settings; no credential value is committed or exposed to the browser.
- Added an isolated Gemini TTS adapter that validates transcript length, voice/language inputs, provider response shape and audio MIME type. It is not wired to a public endpoint or worker, so no user request can trigger a paid provider call yet.
- Added unit tests for audio extraction, invalid responses, missing credentials, transcript limits and the request contract, plus a GitHub Actions backend test workflow.
- Next gate: obtain verified server-side Gemini API access, then implement cost estimate → explicit confirmation → worker dispatch → private audio asset → usage metering. Do not infer API access from a consumer subscription.


### Gemini TTS execution path (2026-11-29)

- Added authenticated estimate and generation routes. Estimates use the published Gemini 3.8 Flash TTS Standard paid-tier token rates through 2026-12-31 and return a low/high range; they do not call the provider.
- Generation requires the exact quote ID and an explicit confirmation flag, creates an owner-scoped generation job, invokes the Gemini TTS adapter, uploads the WAV into the existing private `studio-media` bucket, registers `media_assets`, and returns a one-hour signed playback/download URL.
- The UI in Audio Lab → Озвучка текста now supports Russian/English, voice selection, delivery style, quote review, explicit billing consent, playback and WAV download.
- Server readiness requires `GEMINI_API_KEY`, Supabase service-role storage settings, and an explicit `GEMINI_API_TIER=paid`. The default is `unverified`; do not set it to paid until Google AI Studio confirms the Developer API project is on a paid tier. Consumer Gemini subscriptions are not proof of API billing.
- Pricing is an estimate, not a hard cap. Current table must be refreshed after 2026-12-31. Google says free-tier data may be used to improve products; paid-tier data is not used for that purpose.
- Supabase migrations `0005` and `0013` must already be applied. No production environment secrets were set by this code change.
- Backend tests mock provider calls and are wired to GitHub Actions; no paid provider request has been sent during development.


### Google Lyria music generation (2026-11-29)

- Added `lyria-3.5` full-length music and `lyria-3-clip-preview` 30-second clip provider adapter using the documented Gemini Interactions REST API (`/v1beta/interactions`, Api-Revision `2026-05-20`).
- Added quote-first estimate and confirmed-generation endpoints, registered-account gate, moderation check, per-account limit of three music requests per rolling 24 hours, and quote integrity check.
- On success, MP3 is uploaded to the existing private `studio-media` bucket, indexed in `media_assets`, a one-hour signed URL is returned, and the fixed successful request cost is recorded in `generation_jobs.actual_cost_usd`.
- Added Audio Lab music controls, model choice, price display, explicit consent, player, MP3 download and generated lyric/structure panel.
- Pricing last checked 2026-11-29: Lyria 3.5 $0.08 per full song; Lyria 3 Clip $0.04 per 30-second clip. Confirm live pricing and model availability before activation.
- This first implementation is synchronous inside the API request; it is not yet a durable background worker. Do not scale public access until the provider call is moved to a durable queue/worker with retry/idempotency and operational timeouts.
- No provider request or production billing was initiated during implementation. Server secrets and the paid-tier verification flag must be configured separately.

- Added single-use quote protection for paid speech/music. Migration `0015_generation_quote_idempotency.sql` adds a partial unique index on owner + quote ID; apply it before production activation.


### Local audio mixer (2026-11-29)

- Replaced the static mixer card with three local tracks: voice/dialogue, music and sound effects.
- Users can load local audio files, adjust track gain, mute tracks, render a combined WAV (16-bit PCM, 44.1 or 48 kHz), preview it and download it.
- Processing uses browser Web Audio / OfflineAudioContext. Source files are never uploaded. Inputs are capped at 30 MB per file / 50 MB total and three minutes of duration to protect mobile memory.
- This is a simple start-at-zero mix, not yet a timeline editor: per-clip trimming, positioning, fades, automation, project save and MP3 export remain future work.


### Gemini Nano Banana image and avatar generation (2026-11-29)

- Corrected the image adapter to the supported Gemini `generateContent` endpoint (the 3.1 Flash Image model does not support Interactions API). Added optional inline reference image input for PNG/JPEG/WebP up to 5 MiB.
- Added quote-first 1K/2K pricing, paid-tier and private-storage readiness checks, registered-account gate, content moderation, five-per-day quota, single-use quote protection, private storage and signed preview/download URLs.
- Added an image lab UI that supports portrait/avatar prompts, optional reference image, visual style, aspect ratio, resolution, cost estimate and explicit billing consent. Quote IDs include the reference image SHA-256 digest; raw reference bytes are not persisted.
- Price checked 2026-11-29: $0.067 per 1K image and $0.101 per 2K image. This is an estimate based on the published paid-tier image-token price.
- Added migration `0016_image_quote_idempotency.sql`; apply it after migration 0015 before enabling paid generation.
- No real Gemini image request was sent. API credentials and paid tier remain server-side setup tasks. The reference image guides one generation only; persistent character profiles and guaranteed cross-scene identity remain future work.


### Gemini Omni video generation (2026-11-29)

- Added asynchronous `gemini-omni-1.1-flash` Interactions API adapter. It starts a background video interaction and supports status polling.
- Added quote-first pricing for 5/8/10-second 720p clips, explicit billing consent, registered-account gate, moderation, two-per-day account quota, single-use quote protection, private MP4 storage and signed playback/download URL.
- UI supports text-to-video, horizontal/vertical aspect ratio, 5/8/10 seconds, cost estimate and automatic status polling.
- Pricing checked 2026-11-29: approximately $0.10136 per second at 720p; final cost uses the provider's video output token usage when returned.
- Added migration `0017_video_quote_idempotency.sql`; apply it after 0015 and 0016 before enabling paid video generation.
- Added optional image-to-video using an uploaded PNG/JPEG/WebP first-frame reference (maximum 5 MiB). Quote IDs include the reference SHA-256 digest; raw image bytes are not persisted in job metadata. This guides the opening frame but does not guarantee exact character identity throughout the clip.
- No real provider request was sent. API credentials, paid tier and Supabase storage must be configured. Durable worker, video editing/extension and retry orchestration remain future work.
