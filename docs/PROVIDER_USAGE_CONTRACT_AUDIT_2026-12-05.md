# Provider usage contract audit — 2026-12-05

Scope: read-only review of the draft provider-cost workstream PRs #155–#162, with official Google API/pricing documentation and mocked test patches. No live Gemini/Lyria requests, no charges, no production or Mirror access.

## Verified status

- PRs #155–#162 are open, draft, and unmerged.
- PR #162 head: `75aa0abce99f4269fd8cd3fb23443e19ac4e2f21`.
- PR #162 Backend unit workflow run `47517521826`: completed, success.
- This CI is mocked/unit evidence only; it does not prove live provider behavior, final invoice reconciliation, or production rollout.

## Contract and cost review

### Gemini 3.8 TTS / Interactions API — PR #155, #159

- The adapter patch uses `POST /v1beta/interactions`, `user_input` text content, optional `speech_metadata` annotation, audio response format, and `steps[].content[]` audio extraction.
- The request shape and raw REST audio extraction are consistent with the public Interactions TTS examples reviewed.
- The usage helper uses `total_input_tokens` + optional `total_tool_use_tokens` at the input rate and audio modality output tokens at the audio rate. Missing optional tool-use tokens default to zero; malformed or incomplete data leaves actual cost unset.
- Thought/non-audio output is deliberately fail-closed rather than guessed.
- Pricing schedule switches on 2027-01-01 using the published Standard rates. The stored amount is usage-derived at published rates, not invoice-confirmed.

### Gemini 3.1 Flash Image — PR #160

- The helper uses the published Standard rates: input $0.50/M, text/thinking output $3/M, image output $60/M.
- 1K and 2K image token counts are checked against the documented 1,120 and 1,680 token sizes. Missing or contradictory modality metadata leaves actual cost unset.
- Prompt input and tool-use input are counted at input rate; text and thought output at text rate; image tokens at image rate.
- No evidence in the reviewed patch that estimate is copied into actual cost.

### Gemini Omni 1.2 video — PR #156, #158, #162

- The helper uses input $1.50/M, text/thinking output $9/M, and 720p video output $12/M; 5,792 video tokens/sec is used for the output component of the estimate.
- Missing optional `total_tool_use_tokens` defaults to zero; malformed or inconsistent usage fails closed.
- The completed response and media metadata now keep `estimated_cost_usd` separate from `actual_cost_usd`, including subsequent status polling.
- Usage is captured before MP4 extraction/validation so a completed provider operation does not lose its known billable usage if media extraction fails.

### Google Lyria — PR #161, #162

- The fixed published per-successful-request amount is recorded after provider success and before local MP3 validation/storage, so later local failures do not erase the provider-success charge.
- This is a published list-price basis, not an invoice reconciliation.

### Persistence failure handling — PR #162

- Early cost persistence is best-effort; transient PostgREST write failure should not discard successfully generated media.
- Terminal success/failure paths retry persistence of known provider cost.
- Regression tests cover transient accounting write failures, malformed video extraction, invalid Lyria MP3, and estimate/actual separation.

## Remaining risks / not yet proven

1. No live sandbox contract test has been run. Real API payloads, voice availability, MIME/container behavior, model availability and billing must be checked in a separately approved sandbox with a hard budget.
2. No provider invoice/credits/tax/discount reconciliation exists in this workstream. Label these values as `provider_usage_cost_estimate` / published-rate-derived amounts in owner reporting, not as a settled invoice amount.
3. Lyria's fixed price assumes the exact selected model/request type is eligible for that published per-successful-request tariff. Keep model-to-price mapping explicit and fail closed for unknown models.
4. A malformed or missing usage response can leave `actual_cost_usd` null even when a provider request was billed. Owner finance UI must expose “usage unavailable / reconciliation needed” rather than silently substituting the quote.
5. Ensure any customer credit settlement remains separate from provider cost. Provider cost must never be used as the customer's charge amount.

## Official references reviewed

- Gemini API pricing: https://ai.google.dev/gemini-api/docs/pricing
- Interactions API streaming/response structure: https://ai.google.dev/gemini-api/docs/streaming
- Interactions API getting started / REST response shape: https://ai.google.dev/gemini-api/docs/get-started

## Safety

All reviewed PRs remain draft/open/unmerged. No merge, deployment, production Supabase/Render change, Mirror access, live provider call, or paid test was performed.
