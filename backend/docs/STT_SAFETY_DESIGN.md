# STT safety design — isolated Deepgram pilot

Status: design decision for PR #195. This document does not enable live STT or make provider requests.

## Current boundary

The live endpoint remains test-only and disabled by default. The client-supplied `X-Audio-Duration-Ms` value is an untrusted hint. The byte limit and request timeout are useful resource bounds, but they do not prove the media's real duration. Do not treat the current pilot as production-safe.

## Shared request and budget controls

Do not add a process-local counter or an in-memory token bucket. Render may run more than one instance and restart instances; local counters can be bypassed by routing requests to another instance or by a restart.

Before any live provider test beyond a manually approved single sample, require a shared Redis-compatible store:

- `REDIS_URL` is server-only and must use TLS/authentication when supplied by a managed provider.
- Fail closed: if the shared store is missing, unavailable, or times out, reject the live STT request before contacting Deepgram.
- Apply an atomic Redis Lua operation (or equivalent transaction) keyed by authenticated user ID and UTC time window. Enforce a per-user short-window request limit and a global daily request ceiling.
- Reserve quota atomically before the provider call. Do not increment after the call, because concurrent requests could all pass the check.
- Use idempotency/request IDs to prevent retries from double-reserving. Release a reservation only for failures known to have happened before the provider accepted the request; otherwise retain it conservatively.
- Keep separate counters for request count and verified audio duration. Until duration is server-verified, do not use client duration hints for a monetary budget or claim they enforce an audio-seconds cap.
- Configure a hard provider-side spend limit as a second independent control. An application counter is not a substitute for the provider's account-level spend controls.
- Return generic 429 responses. Never return Redis keys, provider bodies, or account/billing details.

Suggested initial pilot ceilings (to be explicitly reviewed before implementation): 3 requests per user per 10 minutes; 25 requests total per UTC day; maximum one concurrent request per user. These are conservative test defaults, not production capacity targets.

## Server-side media validation decision

Do not write an ad-hoc WebM/EBML duration parser for a security boundary. WebM can contain unknown-duration segments, malformed metadata, or misleading duration fields.

Preferred implementation for the current WebM/Opus browser recording path:

1. Add a pinned, maintained media-probe dependency to the isolated Docker image (FFprobe from a pinned FFmpeg build is the leading option).
2. Invoke it without a shell, with a strict subprocess timeout, bounded input bytes, bounded output, and no filesystem persistence where feasible (or a private temporary file with guaranteed cleanup).
3. Accept only the expected audio stream/container; reject missing, non-finite, zero, negative, or over-limit durations.
4. Treat probe failure as rejection. Never fall back to the client hint.
5. Add fixtures for valid short WebM/Opus, over-limit media, missing duration, malformed/truncated container, and a file whose duration header conflicts with its actual decoded duration.
6. Verify the probe binary is present in the exact isolated Render image before enabling the feature.

If a safe pinned FFprobe binary cannot be guaranteed in the deployment image, use a managed media-validation service or keep live STT disabled. Do not silently omit validation.

## Required tests before enabling

- Shared-store unavailable => fail closed; provider mock not called.
- Concurrent requests at the boundary => only allowed reservations pass.
- UTC day rollover and expired counters.
- Retry/idempotency behavior.
- Provider 429/5xx/timeout => no upstream details leaked.
- All media validation fixtures above.
- No raw audio, transcript, API key, Redis URL, or provider response body in logs.
- Explicit consent remains required for each individual recording; consent is not inferred from the preliminary checkbox.

## Rollout gates

1. Implement and test Redis-backed limits on a separate test branch.
2. Add and test real server-side duration probing in the isolated Docker image.
3. Verify provider-side spending cap and account terms without exposing credentials.
4. Keep the feature flag off until the user explicitly approves sending a specific recording to Deepgram.
5. Production use requires a separate review of privacy notice, retention, moderation, abuse handling, and audit requirements. This pilot does not authorize production deployment.
