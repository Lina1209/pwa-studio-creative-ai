# Gemini audio integration — production contract audit

Status: design/audit only. No provider is enabled and no paid API request is made.

## Verified provider facts (2026-12-30)

### Gemini text-to-speech

- The current TTS model family is `gemini-3.8-flash-tts` and `gemini-3.8-flash-lite-tts`, but their access paths differ. The flagship `gemini-3.8-flash-tts` is documented for Gemini Enterprise / Vertex AI Agent Platform and requires Google Cloud project/location plus bearer authentication; the existing Gemini Developer API key is not sufficient for that model.
- Both `gemini-3.8-flash-tts` and `gemini-3.8-flash-lite-tts` are documented for Gemini Enterprise / Vertex AI Platform, not the Gemini Developer API-key endpoint. The correct REST route is `aiplatform.googleapis.com/v1/projects/{PROJECT_ID}/locations/{LOCATION}/publishers/google/models/{MODEL}:generateContent`; authentication is a Google Cloud OAuth bearer token (service-account/ADC), not `x-goog-api-key`. The current adapter is being aligned to this contract. Unary generation returns a complete WAV (16-bit PCM, 24 kHz, mono) by default.
- The documented request uses `contents[].parts[].text`, optional `speechMetadata.style`, `generationConfig.responseModalities=["AUDIO"]`, and `generationConfig.speechConfig.voiceConfig.voice`.
- The TTS guide documents `generateContent` and `streamGenerateContent`; the Gemini Developer API Interactions endpoint and API-key auth are not the documented access path for Gemini 3.8 TTS.
- The documented model pricing changes on 2027-01-01. On 2026-12-30 the published rates are $0.50/M text input and $9/M audio output for Flash TTS; $0.50/M text input and $6/M audio output for Flash-Lite TTS. From 2027-01-01 the rates become $1/M input and $18/M audio output, or $1/M input and $12/M audio output respectively. These are published prices, not confirmation of this project's actual account eligibility, region, discounts, or billing setup.
- Pricing and actual usage must be configured/verified server-side. If price schedule or modality-specific usage is missing, the route must fail closed before submission or settle no less than the full reserved ceiling after a confirmed success. The new adapter deliberately returns modality-specific usage only and does not infer audio charges from aggregate token counts.

### Lyria music generation

- Do not reuse the old candidate model identifiers `lyria-3.5` or `lyria-3-clip-preview` without an authoritative model-list check.
- Google currently documents Lyria 3 (30-second clip), Lyria 3 Pro (184-second track), and Lyria 2. The Model Garden pricing page lists $0.04 per Lyria 3 clip, $0.08 per Lyria 3 Pro track, and $0.06 per Lyria 2 request.
- The Lyria API documentation also describes a Vertex/Agent Platform prediction route for `lyria-002`, with WAV output and a distinct Google Cloud authentication/project/location contract. This is not interchangeable with the existing Gemini Developer API key setting.
- Lyria integration therefore remains a separate follow-up until the exact model IDs, Developer API vs Vertex endpoint, auth method, billing SKU, output format, and account availability are verified for this project.

## Current PWA Studio backend contracts

- `generation_jobs.kind` already allows `speech` and `music`. Its status constraint is limited to `awaiting_confirmation`, `queued`, `processing`, `succeeded`, `failed`, and `cancelled`. Unknown submission outcomes must remain in a supported status (normally `processing`) with a durable reconciliation marker in `settings`; do not invent an `uncertain` status.
- The production media upload contract is the canonical `media_assets` schema: `owner_id`, `file_name`, `file_type`, `storage_path`, `project_id`, and `metadata`. Use `upload_media(...)` with an idempotency key for generated WAV/MP3 assets. Do not write the obsolete `bucket_id/object_path/mime_type` candidate schema or expose signed URLs in public asset metadata.
- Migration 0053 already extends the creative financial RPC with a server-verified `owner_credit_exempt` path: it skips the internal credit-ledger reservation only when the backend snapshot and durable job settings agree, while provider spend is still reserved for every account. The RPC still requires a positive estimated-credit value as an input, even when the owner is exempt. Reuse this atomic job/credit/provider binding only after verifying the exact quote/job admission sequence; do not bypass it casually or assume the old candidate quota helper is compatible.
- The generic provider-spend ledger accepts UUID reservation IDs. The reservation ID must be durably bound to the generation job before provider submission. A user-facing SHA-256 quote fingerprint is not a UUID and must never be passed as the financial reservation ID.
- Provider submission must be preceded by: server-side auth and suspension checks, content checks, explicit charge confirmation, verified current price, global/provider paid-operation gates, rate limits, durable job admission, and successful external-spend reservation.
- If submission outcome is ambiguous, do not retry automatically and do not release the reservation. If provider success is confirmed but storage/linking fails, settle the provider cost and preserve a recoverable job/asset-link state.
- Provider keys remain backend-only. Feature flags remain off by default. No production price, budget, provider switch, API key, or Supabase schema change is authorized by this PR.

## Required implementation sequence

1. Implemented in this branch: a Gemini 3.8 Flash-Lite Vertex AI GenerateContent adapter with service-account OAuth bearer auth, configurable project/location (global/us/eu), strict WAV validation, timeout/transport ambiguity handling, modality-specific usage parsing, and mock tests. This replaces the incorrect Developer API key route and is called only after durable admission and financial reservation.
2. Implemented in this branch: price-config-gated quote creation, a durable `speech_generation_quotes` table, and migration 0055's atomic `admit_speech_generation_job` RPC. It creates the generation job and calls the existing combined financial RPC so owner internal-credit exemption and Gemini provider-spend reservation are bound together. The migration is not applied to production; the full migration chain passes in isolated CI.
3. Implemented in this branch: authenticated estimate/generate/recovery routes, durable submission markers, explicit charge confirmation, provider execution, canonical private `upload_media` persistence, owner-scoped WAV recovery, and conservative financial settlement. Backend unit tests pass on the audited implementation.
4. Implemented in this branch: a Russian Gemini TTS panel in «Голос и музыка» with authenticated estimate, clear owner-credit display, explicit browser confirmation before provider submission, and private-audio preview. It remains inert while server feature flags, verified pricing, and Vertex credentials are unset.
5. Integrate Lyria separately after model/auth/price verification. Do not infer that a Gemini API key is sufficient for a Vertex-only endpoint.
6. Keep all paid features disabled until separate explicit owner approval and account-specific configuration verification.

## Scope of this audit

This document records verified contracts and blockers. It does not claim that TTS/Lyria is wired into the application, production-ready, or tested against a paid provider.
