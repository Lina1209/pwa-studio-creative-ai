# PWA Studio API

FastAPI backend for PWA Studio — Creative AI.

## Current endpoints

- `GET /` — service status
- `GET /api/health` — safe health/configuration status (never returns secrets)
- `GET /api/auth/me` — validates a Supabase access token and returns the server-assigned role
- `GET /api/admin/me` — owner-only authorization check
- `POST /api/chat` — authenticated Studio AI Companion; text safety checks run before provider calls
- `POST /api/prompts` — authenticated prompt generation; text safety checks run before provider calls

## Accounts and roles

Supabase Auth handles sign-up, sign-in, email verification and password recovery. The API validates Supabase JWTs against the project's JWKS endpoint. The owner role is assigned server-side only when the verified account email exactly matches `OWNER_EMAIL`; other signed-in accounts receive the creator role. The browser cannot request an admin role.

Guests can browse public studio pages. Creating/saving projects and using AI endpoints requires a signed-in account. Local film drafts are separated by Supabase user ID, but are still browser-local until the cloud project API is implemented.

## Supabase database and storage

- `supabase/migrations/0001_initial_schema.sql` is the original schema draft.
- `supabase/migrations/0002_storage_and_moderation.sql` adds private Storage buckets, per-user object-path policies, user-submitted moderation reports, and an admin audit log.

The second migration expects the existing `public.is_admin()` helper used by the current Supabase project. Review the migration against the live schema before running it. Storage object paths must begin with the authenticated user's UUID, for example `<user-uuid>/projects/<project-id>/...`.

Never put a Supabase service-role key or AI provider key in browser code. Only the public publishable key belongs in `supabase-config.js`.

## Safety status

The backend now requires authentication for AI chat and prompt generation and applies a first-layer text pattern guard. This is not a complete moderation system. It does not inspect generated images/video, detect every unsafe request, process reports, suspend accounts, or handle appeals. Those capabilities require dedicated moderation services, admin workflows, audit logging and testing before public launch.

## Local setup

Python 3.11+ is recommended.

```bash
cd backend
python -m venv .venv
pip install -r requirements.txt
cp .env.example .env
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

## AI configuration

Set `AI_PROVIDER`, `AI_MODEL` and the matching provider secret in the host's environment settings. Supported initial providers: `openai`, `deepseek`, `anthropic` and `ollama`. Never expose provider keys in frontend code or health responses.

## AI usage metering (no credit deductions)

Successful `/api/chat` and `/api/prompts` calls now attempt to record token usage and provider-reported cost in the private `public.ai_usage` table. Prompt and response text are never stored. Cost remains NULL when LiteLLM/provider metadata does not supply a reliable value; no price is guessed. Telemetry is best-effort and does not block an AI response.

Before enabling this in production:

1. Review and manually apply `supabase/migrations/0003_ai_usage_metering.sql` in the intended Supabase project.
2. In Render, set `SUPABASE_SERVICE_ROLE_KEY` as a secret environment variable alongside `SUPABASE_URL`. Use the server-side service-role key from Supabase; never place it in frontend files, GitHub, or a client request.
3. After deployment, check `GET /api/health`. The boolean `usage_telemetry_configured` should be `true`; it does not expose credentials or prove a database write has succeeded.
4. Make one authenticated chat or prompt request, then inspect the new row in Supabase Table Editor. Verify user, endpoint, model, token counts and cost fields.

This phase only measures usage. It does not create wallets, deduct credits, charge users, or change plans. Rows are accessible only to the server-side service role because RLS is enabled and no client policies are granted.


## Google AI media providers

The server-only Gemini Developer API credential is used by the authenticated speech and music endpoints below. Never put a real key in this repository, `.env.example`, frontend code, or chat. A paid consumer Gemini subscription alone does not guarantee Developer API access or billing.


## Working speech generation (Gemini TTS)

The authenticated speech workspace now has a quote-first path:

1. `POST /api/generation/speech/estimate` calculates a low/high Standard paid-tier estimate without calling Gemini.
2. The user reviews the estimate and explicitly confirms the provider charge in the UI.
3. `POST /api/generation/speech` verifies the quote again, creates an owner-scoped generation job, calls Gemini TTS, uploads WAV to the existing private `studio-media` bucket, registers the file in `media_assets`, and returns a one-hour signed URL.
4. The job is marked succeeded or failed. Provider credentials and service-role credentials never reach the browser.

### Server configuration required

Set these in the Render service's Environment (not in GitHub and not in frontend files):

- `GEMINI_API_KEY`: Gemini Developer API key for the project.
- `GEMINI_TTS_MODEL`: `gemini-3.8-flash-tts` by default; `gemini-3.8-flash-lite-tts` is also supported by the current estimate table.
- `GEMINI_API_TIER`: leave as `unverified` until the Google AI Studio project is confirmed to use the paid Developer API tier; set to `paid` only after verifying billing is active.
- `SUPABASE_URL` and `SUPABASE_SERVICE_ROLE_KEY`: existing server-only Supabase configuration.

The UI intentionally refuses to execute a paid request while the API tier is unverified. Only registered (non-anonymous) accounts can generate speech, transcript content is checked by the existing safety filter, and the server limits each account to three speech runs per rolling hour. A consumer Gemini subscription does not automatically enable or pay for Gemini Developer API usage. The current estimate is approximate, assumes Standard paid-tier rates, and is valid through 2026-12-31 only. It is not a hard spending cap. Check Google's live [pricing page](https://ai.google.dev/gemini-api/docs/pricing) before changing the price table.

**Privacy:** Google's pricing documentation says data from the free tier may be used to improve Google products, while paid-tier data is not used for that purpose. Do not set `GEMINI_API_TIER=paid` unless the actual API project billing tier has been verified. See the [official TTS guide](https://ai.google.dev/gemini-api/docs/speech-generation).

### Supabase prerequisite

Apply the existing migrations in order, especially `0005_cloud_projects_and_storage.sql` (private `studio-media` bucket and owner-scoped storage policies) and `0013_generation_jobs_and_assets.sql` (`generation_jobs` and `media_assets`). Do not rerun migrations blindly on production. The API uses the existing private bucket and the `media_assets` metadata table; it does not make audio public.

### Validation

Backend tests run through `.github/workflows/backend-tests.yml` using `python -m unittest discover -s tests -v` from the `backend` directory. Tests mock provider responses; they do not make paid Gemini calls.


## Lyria music generation

- `POST /api/generation/music/estimate` returns the currently published per-request price without calling Google.
- `POST /api/generation/music` requires a registered account, moderation check, exact quote ID and explicit charge confirmation. It creates a generation job, calls the Gemini Interactions API with Lyria, stores MP3 privately in `studio-media`, registers `media_assets`, and returns a one-hour signed playback/download URL.
- Models: `lyria-3.5` (full-length composition, approximately a couple of minutes, $0.08/request) and `lyria-3-clip-preview` (30-second clip, $0.04/request), based on Google's published pricing checked 2026-11-29.
- Each account is limited to three music generations per rolling 24 hours. The successful request's fixed model price is written to `actual_cost_usd`.
- Generated lyrics/structure are retained in media metadata and returned to the player when present.
- This is currently a synchronous API request, not a separate background worker. Long generation can take several minutes; production should move provider execution to a durable worker before higher traffic.

See Google's [Lyria 3.5 music generation guide](https://ai.google.dev/gemini-api/docs/music-generation) and [current pricing](https://ai.google.dev/gemini-api/docs/pricing). Pricing may change; recheck before activating or changing the model.


The quote ID is single-use: requests are rejected if that owner already has a job using the same quote. Apply `supabase/migrations/0015_generation_quote_idempotency.sql` before enabling paid speech/music generation; it adds a partial unique index to protect against concurrent replay attempts.


## Audio Lab browser mixer

The Audio Lab mixer works locally in the browser: it accepts separate voice, music and effects files, applies per-track gain/mute, renders a combined 16-bit PCM WAV at 44.1 or 48 kHz, and provides playback/download. Source files are not uploaded. To protect phones, each file is limited to 30 MB, total inputs to 50 MB, and rendered duration to three minutes. This is a simple start-at-zero mix; timeline editing, fades and per-clip positioning are not implemented yet.


## Nano Banana image and avatar generation

- `POST /api/generation/image/estimate` calculates a fixed per-image estimate without calling Google.
- `POST /api/generation/image` requires a registered account, moderation check, exact single-use quote ID and explicit billing consent.
- Model: `gemini-3.1-flash-image` (Gemini 3.1 Flash Image / Nano Banana 2). Uses the supported Gemini `generateContent` endpoint (not Interactions API); supports 1K and 2K images and aspect ratios 1:1, 3:4, 4:3, 9:16 and 16:9.
- Pricing last checked 2026-11-29: $0.067 for 1K and $0.101 for 2K output. Recheck Google's pricing before changing model or activating the service.
- Each account is limited to five image generations per rolling 24 hours. On success, PNG/JPEG/WebP is stored privately in `studio-media`, registered in `media_assets`, and returned as a one-hour signed URL. Successful provider output records the estimated image charge.
- Optional reference input accepts PNG/JPEG/WebP up to 5 MiB. The client sends the image inline for the current estimate and generation only; backend quote binds to its SHA-256 digest, and raw image bytes are not written to `generation_jobs` or `media_assets`. Reference image input adds the estimated image-input token charge. Users must have rights/permission to use the image.
- Apply migration `0016_image_quote_idempotency.sql` after `0015_generation_quote_idempotency.sql` before production activation; it extends the unique owner + quote index to image generation.
- The UI supports text prompts plus an optional one-request reference image. This improves visual guidance but does not guarantee exact identity across separate generations. Persistent owner-managed character profiles, reference storage, image editing and multi-image consistency are not implemented yet.



## Gemini Omni video generation

- `POST /api/generation/video/estimate` calculates an approximate cost without calling Google.
- `POST /api/generation/video` requires a registered account, content moderation, a single-use quote ID and explicit billing consent. It starts a background interaction and returns a generation job ID.
- `GET /api/generation/video/{job_id}` checks the provider operation; when complete, it downloads the inline MP4, stores it privately in `studio-media`, registers `media_assets`, and returns a one-hour signed URL.
- Model: `gemini-omni-1.1-flash`, GA Gemini Omni Flash, 720p, text-to-video, 5/8/10 seconds, 16:9 or 9:16.
- Price checked 2026-11-29: Google lists $17.50 per 1M video output tokens and 5,792 tokens/second at 720p, approximately $0.10136/second. The quote is an estimate; successful output usage tokens are used for final cost metering when available.
- Each account is limited to two video generations per rolling 24 hours. Provider interactions are polled by the signed-in client and retained by Google for a limited time; this is not yet a durable background worker.
- Apply migration `0017_video_quote_idempotency.sql` after migrations 0015 and 0016 before enabling paid video generation.
- Optional image-to-video accepts a PNG/JPEG/WebP reference frame up to 5 MiB. The quote binds to the reference SHA-256 digest; raw reference bytes are sent inline only for the current request and are not stored in job metadata. This guides the first frame but does not guarantee exact character identity throughout the clip. Video editing/extension, resumable queue workers and retry orchestration remain future work.

