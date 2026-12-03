# PWA Studio API

FastAPI backend for PWA Studio — Creative AI.

## Current endpoints

- `GET /` — service status
- `GET /api/health` — safe health/configuration status (never returns secrets)
- `GET /api/auth/me` — validates a Supabase access token and returns the server-assigned role
- `GET /api/admin/me` — owner-only authorization check
- `POST /api/chat` — authenticated чат Кати; text safety checks run before provider calls
- `POST /api/prompts` — authenticated prompt generation; text safety checks run before provider calls
- `GET /api/voice/capabilities` — reports whether the protected Realtime voice path is actually available
- `POST /api/voice/realtime-session` — authenticated, quota-gated WebRTC session setup; disabled by default
- `POST /api/voice/speech` — reserved authenticated speech endpoint; returns `voice_disabled` until a verified server TTS adapter is integrated

## Accounts and roles

Supabase Auth handles sign-up, sign-in, email verification and password recovery. The API validates Supabase JWTs against the project's JWKS endpoint. The owner role is assigned server-side by exact match against `OWNER_USER_ID` (the immutable Supabase Auth user UUID) when configured. `OWNER_EMAIL` is a transitional fallback only when `OWNER_USER_ID` is absent. Other signed-in users receive the creator role; the browser cannot request an admin role.

The backend's environment-based owner role and the database `public.is_admin()` check are separate authorization paths. Keep the configured owner UUID aligned with the owner's Supabase Auth/profile identity and verify both with the read-only procedure in [the production admin authorization smoke test](../docs/PRODUCTION_ADMIN_AUTH_SMOKE_TEST_2026-12-03.md). Never paste JWTs, UUIDs or secret values into GitHub or chat.

Guests can browse public studio pages. Creating/saving projects and using AI endpoints requires a signed-in account. Local film drafts are separated by Supabase user ID, but are still browser-local until the cloud project API is implemented.

## Voice status and safety

Browser speech synthesis and browser speech recognition are device/browser capabilities, not a branded server TTS provider. Microphone access must remain opt-in. The server-side Realtime path is opt-in and must remain disabled until OpenAI billing/spend limits, the private Supabase quota table/RPC, and backend secrets are verified. See [the Russian Realtime enablement runbook](../docs/KATI_REALTIME_ENABLEMENT_RU.md).

Do not claim that server TTS is active: `POST /api/voice/speech` is currently a contract stub that returns `503 voice_disabled`. The separate Realtime WebRTC path is only advertised when its configuration and durable quota store are reachable. A successful capabilities response alone does not prove that microphone permission, audio transport, transcription, or spoken replies work end to end.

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
