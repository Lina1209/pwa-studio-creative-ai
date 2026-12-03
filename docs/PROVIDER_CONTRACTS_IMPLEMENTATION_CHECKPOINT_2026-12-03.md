# Provider contracts implementation checkpoint — 2026-12-03

**Branch:** `integration/canonical-studio-assembly`  
**Status:** provider-neutral contracts and deterministic test doubles added; no live provider was invoked.

## Existing building blocks confirmed

- `backend/app/services/ai_pricing.py` — text-token cost calculation from an explicit versioned USD-per-million-token snapshot; cached input is handled separately and unknown usage fails closed.
- `backend/app/services/image_provider.py` — isolated Gemini image request/response adapter with image signature/MIME/size validation. It explicitly leaves admission, idempotency and durable execution to callers; it is not a unified generation pipeline.
- `backend/app/services/generation_admission_contract.py` — pure validation of request fingerprint, quote ownership/expiry, replay semantics and hold state. It is not persistence.
- `backend/app/services/ai_admission_contract.py` — provider-independent text admission boundary; current configured adapter remains disabled.

## Added in this checkpoint

### `backend/app/services/provider_contract.py`

- Shared modality enum: text, image, audio, speech, video, music, 2D and 3D.
- Typed usage units: input/cached/output tokens, images, audio seconds, video seconds, characters and jobs.
- Explicit provider/model capability metadata, including asynchronous status lookup, cancellation, idempotency and usage-reporting declarations.
- In-memory allowlist rejects duplicate provider/model pairs and exposes only explicitly enabled models.
- No secret fields, HTTP clients, persistence or implicit enablement.

### `backend/app/services/provider_adapter.py`

- Worker-facing Protocol for submit, status reconciliation, cancellation and output collection.
- Normalized job statuses and typed request/submission/status/output records.
- Separate `ProviderOutcomeUnknown` error so an ambiguous submit is not treated as a definitive failure or safe retry.
- Output is returned as bytes for server-side validation; provider URLs and credentials are not part of the shared interface.

### Deterministic tests

- `backend/tests/test_provider_contract.py` checks disabled-by-default capability discovery, duplicate rejection, async status/cancel invariants, typed usage and cached-token bounds.
- `backend/tests/test_provider_adapter.py` supplies a fake image adapter with no HTTP, secrets or external side effects and exercises submit → status → collect.

## Deliberate non-implementation

- No real provider adapters were enabled or called.
- No provider price rates were guessed or hard-coded.
- No customer credits, wallet, reservation, job queue, outbox, worker, settlement, recovery, Supabase schema or storage behavior was changed.
- Existing Gemini image helper is not wired into a generation route by this checkpoint.
- The new interfaces do not constitute a launch-ready generation service.

## CI evidence

The latest branch head is `ee2adb573a660e34eda9cdc855e4d105e33ab4d3`. At the time of this checkpoint, GitHub Actions had created 15 runs for that exact SHA: Kati PR check had completed successfully; the other 14 were queued or in progress. Full backend unit tests, backend contract tests and pricing tests were still running. Do not treat this commit as green until those exact-head runs complete successfully.
