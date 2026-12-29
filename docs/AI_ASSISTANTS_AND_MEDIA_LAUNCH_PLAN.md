# PWA Studio — AI assistants and media launch plan

Prepared: 2026-12-29  
Scope: Кати, Пиксель, AI-бухгалтер, model routing, prompts, scripts, songs, image/video/audio generation, voice recording, avatars, character/voice/sound libraries and private Media Library.

## Release rule

A feature is **SUCCESS** only after all of the following are true:
1. provider/model is configured on the server (never in browser code);
2. required feature flags, migrations, quotas and billing controls are verified in the target environment;
3. authenticated API request succeeds with a real provider response;
4. result is persisted to the owner's private library/project and can be reopened;
5. failure, timeout, retry, cancellation and duplicate submission are handled;
6. automated tests pass and a real in-app user flow is completed.

A visible button, mock, local preview, dry-run endpoint, successful unit test, or a migration file alone is not production success.



## Assistant project boundary

PWA Studio contains **Кати** (creative assistant), **Пиксель** (technical workspace assistant) and the owner-only read-only finance auditor. **Катарина is a separate product** in `Lina1209/Katarina-` and is outside this repository's runtime scope. Do not expose Katarina in PWA Studio UI, chat schemas/routes, provider configuration or memory APIs. Preserve already-applied historical database migrations and existing rows; do not delete or rewrite them as part of this separation.

## Current evidence-based baseline

| Area | Current evidence | Status |
|---|---|---|
| Main text AI | FastAPI/LiteLLM supports configured OpenAI, DeepSeek, Anthropic/Claude, Gemini, Ollama and Cloudflare adapters. The roadmap records a successful DeepSeek chat + usage telemetry test (2026-11-21). Live provider configuration must be rechecked. | PARTIAL |
| Кати | Primary creative assistant in PWA Studio. Authenticated chat and persistent history are present; assistant-space rollout still requires migration 0045 and the corresponding server flags. | PARTIAL / gated |
| Пиксель | Separate chat role and workspace context exist in backend code; separate assistant-space and Pixel flags default off. Preview endpoint is deterministic and does not execute tools. | PARTIAL / gated |
| AI-бухгалтер | Read-only finance snapshot and owner accountant chat endpoint are implemented in the API design; requires immutable owner UUID, fresh AAL2 MFA, audit, complete canonical finance sources and OWNER_ACCOUNTANT_ENABLED. Financial execution remains off. | PARTIAL / gated |
| Prompt generation | Authenticated `POST /api/prompts` uses configured text model and records usage. Needs live end-to-end confirmation in the UI. | IMPLEMENTED / unverified live |
| Scenario generation | ShowFactory writers-room endpoint uses the authenticated, credit-gated AI path. | IMPLEMENTED / unverified live |
| Song generation | No verified end-to-end lyrics + music/audio generation pipeline identified in current baseline. | NOT CONNECTED |
| Image generation | Gemini quote/estimate and paid generation service exist; provider tier, API key, storage, credits and owner budget must all pass. Explicit confirmation required before generation. | IMPLEMENTED / gated |
| Video generation | Provider-neutral preparation endpoint exists; provider submission is explicitly disabled. Kling flag defaults off. | PREPARATION ONLY |
| Media Library | Authenticated private upload/list/preview/download/metadata API and UI are described; live upload/recovery and two-account isolation need verification. | IMPLEMENTED / unverified live |
| Character/avatar library | Character CRUD/reference API exists; full visual generation, consistency and cross-project reuse need live verification. | PARTIAL |
| Voice recording | Browser microphone recording currently supports local preview/timer/pause-resume only; no confirmed cloud persistence or TTS pipeline. | LOCAL ONLY |
| Speech-to-text | Google WAV transcription endpoint exists; requires explicit confirmation and server flags/credentials; currently disabled by default. | IMPLEMENTED / gated |
| Text-to-speech / voice library | No verified connected production TTS provider/voice catalogue found in baseline. | NOT CONNECTED |
| Sound/music/SFX libraries | UI concepts/workshops exist; no verified provider-backed generation pipeline. | UI / PARTIAL |
| Agent helpers | Architect, Security Reviewer and Reality Checker are deterministic role contracts; dispatcher/review flags default off and they do not call models/tools or perform work. | PLAN-ONLY |

## Workstreams to run in parallel

### A. Foundation, model router and provider health
- Inventory Render environment variables and feature flags without exposing secret values.
- Verify one production text model first (DeepSeek baseline); then separately test Gemini, Claude, OpenAI and Ollama only when credentials, model identifiers and billing controls are confirmed.
- Add a provider health/capability matrix: configured, authenticated, test response, price schedule, allowed operations, last successful check.
- Ensure model fallback is explicit and logged; never silently report a different model.
- Add per-feature provider selection and fail-closed budget/credit checks.

**Acceptance:** authenticated real responses for every enabled model, correct provider/model telemetry, safe failure when a provider is not configured, no secrets in frontend or logs.

### B. Кати
- Verify assistant-space migrations and server flags before enabling the separate persistent chat.
- Test Russian conversation, context/history after refresh, consented memory, logout/login and account isolation.
- Connect the existing prompt, scenario, image and audio workflows through explicit tools with visible progress and result links.
- Keep a clear capability registry so Кати never claims a tool ran when it did not.

**Acceptance:** in-app real chat plus each advertised action completes and returns a saved asset or a precise unsupported/gated message.

### C. Пиксель / Work
- Preserve Pixel's technical/research role and separate conversation/memory space.
- Move beyond dry-run preview only after read-only GitHub/file/search tools have explicit allowlists and audit logs.
- First release is read-only: inspect repository, summarize files, plan tasks, run approved checks. No merge/deploy/delete/paid provider actions by default.
- Add bounded task execution only as a later, separately approved capability.

**Acceptance:** Pixel can answer using actual authorized workspace context, cite evidence, distinguish suggestions from executed work, and cannot cross user/owner boundaries.

### D. AI-бухгалтер / Finance Guardian
- Verify owner UUID, fresh AAL2 MFA, audit writes, all canonical finance tables and completeness markers.
- Validate report arithmetic against source ledgers; missing data must remain `not_ready`, never zero.
- Enable chat only after a real read-only finance snapshot is complete and provider pricing/limits are configured.
- Keep refunds, credit adjustments, budget changes and all financial mutations disabled.

**Acceptance:** owner-only read-only report and Q&A, complete evidence, audit trail; no write/transfer/refund capability.

### E. Creative text: prompts, scripts, songs
- Exercise `/api/prompts` and writers-room endpoint from their actual UI forms.
- Add structured outputs: prompt variants, screenplay scenes/dialogue, lyrics/sections/tempo/mood/instrumentation metadata.
- Keep song lyrics generation separate from audio/music generation; do not label lyrics-only as a generated song.
- Save versions to the project and private Media Library where applicable.

**Acceptance:** repeatable Russian outputs, edit/regenerate/version flows, usage metering and persistence.

### F. Images, avatars and character consistency
- Verify Gemini estimate response, price quote expiry, credit sufficiency, provider tier and private storage before enabling generation.
- Test one owner-approved paid generation only after the user sees the quote and confirms.
- Link output asset to project/character; verify preview/download/recovery.
- Keep character references private, consent/provenance-aware and reusable across scenes.

**Acceptance:** real image file returned and stored privately; quote/confirmation enforced; owner isolation proven.

### G. Voice, TTS, music, SFX and recording
- Keep local microphone preview distinct from cloud upload.
- Verify recording format/permissions, private upload, playback and download.
- Add provider-neutral job contracts for speech-to-text, TTS, music, SFX and voice workflows; each requires job state, timeout, retry, cancellation and cost accounting.
- Voice cloning requires explicit speaker authorization and deletion controls; no cloning by default.
- Select actual providers only after account/credential/price/rights review.

**Acceptance:** a real recording is saved and replayable; enabled speech/TTS/music/SFX jobs return playable private assets and usage records.

### H. Video
- Keep prepare-only endpoint labelled as preparation until provider submission, queue, polling/webhook, retry, cancellation and media persistence exist.
- Verify provider account, prices and terms before any paid video job.
- Connect clips, audio, character references and scene prompts; then timeline and export.

**Acceptance:** one consented test clip saved privately and playable; full job lifecycle and budget checks proven.

## Release gates

1. **Code gate:** unit/integration tests, static checks, dependency/security scan, no duplicate/stub routes presented as live capabilities.
2. **Schema gate:** inspect actual live migrations/RLS/buckets; never replay old migrations blindly.
3. **Provider gate:** credentials exist server-side, model responds, price/budget is verified, limits are enforced.
4. **Privacy gate:** two-account isolation, owner-only finance MFA, no secret leakage, private assets.
5. **UX gate:** test from the actual PWA on mobile and desktop, including permissions, loading/error states and result reopening.
6. **Release gate:** deploy staging, smoke test, then production; verify deployment URL and health after release.

## Today’s execution order

1. Resolve current live configuration and schema blockers; do not turn on all flags blindly.
2. Establish a working authenticated text-model path for Кати and Pixel; validate accountant separately under owner MFA.
3. Verify prompt and screenplay generation in the actual app.
4. Verify private Media Library and Character Library.
5. Bring image generation to a quote-first, user-confirmed live test if Gemini paid tier, credits, budget and storage are verified.
6. Test voice recording/upload and Google speech recognition only if enabled and explicitly confirmed.
7. Implement/verify TTS, music, SFX, video and song audio only where a real provider and full job lifecycle are available.
8. Publish only features that pass all release gates; mark the rest clearly as unavailable or in preparation.

## Explicit non-goals without separate approval

- No secrets in frontend or source control.
- No enabling paid generation, changing provider budgets, billing, credits or account tiers without owner approval.
- No live schema migration without inspection and backup/rollback plan.
- No financial mutations for AI accountant.
- No production merge/deploy for untested features.


## Live infrastructure audit — 2026-12-29

Read-only checks were performed against the connected Render workspace and the primary PWA Studio Supabase project. Secret values were not read or exposed.

- Render service `pwa-studio-creative-ai` is not suspended; its latest listed production deployment is **live/succeeded** on commit `31138dd` (2026-12-26), region Frankfurt, Free plan. This confirms deployment health at the platform level, not that every assistant/provider endpoint works.
- Direct Render environment-variable names include `AI_PROVIDER`, `AI_MODEL`, `DEEPSEEK_API_KEY`, `OPENAI_API_KEY`, `GEMINI_API_KEY`, `KLING_API_KEY`, Supabase server credentials, `ASSISTANT_SPACES_ENABLED` and `ASSISTANT_MEMORY_ENABLED`. The connector lists direct key names only; linked environment-group values are not included.
- No direct key names were returned for `ANTHROPIC_API_KEY`, `GOOGLE_SPEECH_SERVICE_ACCOUNT_JSON`, `PIXEL_ASSISTANT_ENABLED`, `OWNER_ACCOUNTANT_ENABLED`, `GEMINI_API_TIER`, `GOOGLE_SPEECH_ENABLED`, `GOOGLE_SPEECH_PAID_REQUESTS_ENABLED` or the optional Cloudflare settings. Missing direct keys are not proof that linked environment groups do not supply them; the live effective settings still need authenticated health checks.
- The primary Supabase project is active/healthy. Applied migrations include assistant memory `0044`, conversation spaces `0045`, historical Katarina-specific migrations `0048`/`0049`, and service-role memory write guard `0050`. Do not replay these migrations. The Katarina-specific migrations are historical schema artifacts only; PWA Studio runtime, UI, chat routing and memory must not expose Katarina.
- Relevant live table counts: one financial-control row and five provider-budget rows exist; spend reservations, credit lots, credit ledger, video generation jobs and cross-device conversation-sync settings currently have zero rows. These counts alone do not prove every finance source is complete or every provider budget is safe.
- The database has separate assistant memory settings/notes and the main conversation tables. Actual cross-device sync and assistant-space availability still require authenticated app-level checks.

### Immediate blockers derived from this audit

1. Verify the effective Render values/feature flags in the dashboard or by authenticated API health checks; the connector intentionally does not reveal secret values.
2. Confirm a complete, priced and budget-approved text provider configuration before enabling additional paid models.
3. Pixel's assistant flag and the accountant-chat flag were not found among direct environment keys; verify linked groups, then stage each flag independently.
4. Gemini image generation remains gated until the paid API tier is verified, credits and provider budget are sufficient, and a user confirms the quote.
5. Google speech recognition remains gated until its server credential and two enable flags are verified; no TTS/music/SFX provider configuration was found in the direct key list.
6. Accountant remains read-only and should not be enabled until the finance snapshot endpoint confirms all canonical sources complete under owner MFA.
