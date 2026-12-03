# Modality-aware AI cost accounting contract

**Status:** design-only. No prices beyond separately verified provider rate cards are embedded as runtime configuration. No production schema or provider integration is changed.

## 1. Why one token counter is not enough

PWA Studio handles text, images, speech, audio, music, video, avatars, and potentially 2D/3D assets. These products do not share one billable unit. A generated video second is not interchangeable with an input token, an image, or a TTS character.

The current `public.ai_usage` table is a narrow text telemetry table:
- endpoint is constrained to `chat` and `prompts`;
- token counts are integer columns;
- provider/model and optional USD cost are stored;
- it has no modality, operation, billable unit, pricing snapshot, or provider request reference.

Do not stretch that table's existing `endpoint` field to represent every generation type.

## 2. Canonical dimensions

Every billable event should identify:

| Dimension | Required meaning |
| --- | --- |
| `request_id` | Stable studio request/idempotency identity |
| `user_id` | Authenticated owner of the usage |
| `provider` | Stable provider key, never a credential |
| `model` | Exact provider model/version returned or requested |
| `modality` | `text`, `image`, `speech`, `audio`, `music`, `video`, `avatar`, `3d` |
| `operation` | Specific action, e.g. `chat_completion`, `image_generate`, `speech_synthesis`, `speech_recognition`, `music_generate`, `video_render` |
| `usage_unit` | Explicit provider billable unit, not a generic token label |
| `quantity` | Exact non-negative measured quantity |
| `pricing_snapshot` | Immutable provider/model/operation rate version |
| `provider_cost` | Provider-reported cost if supplied |
| `cost_source` | `provider_reported`, `pricing_snapshot`, or `unavailable` |
| `internal_credits` | Separate studio debit, never conflated with provider USD cost |

Store the provider's actual model identifier. A configured alias is not sufficient if the provider resolves it to a different model.

## 3. Modality meters

Use provider-reported billable usage whenever available. The table below defines the minimum normalized meter families; provider adapters may add dimensions required by a particular tariff.

| Modality / operation | Candidate units | Required qualifiers |
| --- | --- | --- |
| Text completion | input tokens, cached input tokens, output tokens | provider, model, cache-hit/miss breakdown, effective UTC rate window where tariff varies |
| Image generation | generated image count; input image count/units where billed | model, resolution, quality tier, output count, edits vs fresh generation |
| Speech synthesis / TTS | characters, generated audio seconds, or provider-specific units | voice/model, language where price-relevant, output format if tariff-relevant |
| Speech recognition / ASR | audio seconds or audio hours | model, input duration, provider billing granularity |
| Audio transformation | audio seconds or provider-specific processing units | operation, model, duration, quality/tier |
| Music generation | tracks/jobs and/or generated seconds | model, track duration, number of variants, extension/remix mode |
| Video generation/render | output seconds or provider job units | model, resolution, frame rate, quality tier, audio inclusion, generated duration |
| Avatar / talking photo | output seconds/minutes or provider job units | avatar mode, resolution, voice/lip-sync features, duration |
| 2D/3D generation | provider job units, credits, or explicitly documented asset units | model, output complexity/tier, provider-specific meter |

Do not normalize a vendor's proprietary credit into seconds or tokens unless the vendor documents that conversion and the price snapshot records the conversion rule.

## 4. Pricing snapshots

A rate is not just `provider + model`. A price snapshot should include:
- provider, exact model, modality, operation, and usage unit;
- exact rate and currency;
- effective-from and optional effective-until timestamps;
- provider source URL and retrieval timestamp;
- tariff region/account tier if it changes the rate;
- peak/off-peak schedule and calendar version where applicable;
- adapter/schema version that maps provider usage into the normalized unit.

Use decimal arithmetic for rates and integer minor units (for example, micro-USD) for ledger amounts. Define rounding once and test it. Never use binary floating point for billing.

Historical events must reference the exact snapshot used at settlement. A provider price update creates a new snapshot; it must never rewrite old costs.

### DeepSeek text example

The separately researched DeepSeek-V4.1-Flash rate card has distinct cache-hit input, cache-miss input, and output rates, with peak/off-peak UTC windows. The event must therefore preserve the actual cache-hit and cache-miss counts and the applicable time-window snapshot. Do not reuse these token rates for TTS, ASR, image, audio, music, or video.

## 5. Event and component model (proposed)

Prefer a new append-only usage ledger over adding modality-specific columns to `ai_usage`.

### Event header

Proposed `ai_usage_events` fields:
- `id`, `request_id`, `user_id`;
- `provider`, `model`, `modality`, `operation`;
- `provider_request_ref` (non-secret provider job/request ID only);
- `status` and lifecycle timestamps;
- `pricing_snapshot_id`;
- `provider_cost_micro`, `currency`, `cost_source`;
- `studio_credits` and `credit_policy_version`;
- `adapter_version`, `created_at`.

### Usage components

Proposed child rows `ai_usage_components`:
- `event_id`;
- `unit` (e.g. `input_token`, `cached_input_token`, `output_token`, `image`, `audio_second`, `character`, `video_second`, `provider_credit`);
- exact non-negative `quantity`;
- optional unit qualifiers (resolution, quality, sample rate) represented as validated dimensions;
- optional component cost in integer micro-currency.

A component model supports a request with multiple billable pieces (for example, text prompt + generated image, or video + speech) without conflating units. Keep normalized numeric meter data only; do not store prompts, generated content, credentials, or raw provider responses in billing rows.

### Price snapshots

Proposed `ai_provider_price_snapshots`:
- provider/model/modality/operation/unit key;
- effective time range and currency;
- exact unit rates and rate-card version;
- source URL and checked-at timestamp;
- tariff qualifiers and adapter version.

Price snapshots should be immutable once referenced by settled events.

These names and columns are conceptual contracts, not migration-ready DDL. The live migration baseline must be reconciled first.

## 6. Cost resolution and fail-closed rules

1. If the provider reports a valid authoritative cost, record it and label it `provider_reported`.
2. Otherwise calculate only when every billable quantity and an exact matching effective price snapshot are available.
3. If any required quantity, tariff dimension, or price is unknown, cost is `unavailable`; do not silently substitute zero.
4. A provider that does not bill by cache cannot be assigned a cache rate. The adapter must explicitly report zero cached units only when that is semantically correct.
5. Provider cost, studio credits, taxes/payment fees, creator share, and customer price remain separate ledger dimensions.
6. Never treat a studio credit as a fixed USD value without a versioned conversion policy.
7. Keep estimated maximum reservation separate from final actual cost.

## 7. Reservation and settlement

Use the reservation lifecycle already specified in the provider-cost settlement design:
`created → reserved → settling → settled`, with `failed_no_charge`, `unknown_outcome`, and `reconciled` paths.

A provider timeout is not proof of zero usage. Preserve unknown outcomes for reconciliation. Settlement must be idempotent and concurrency-safe, and a conflicting replay must be rejected. An actual cost overrun must be recorded, not hidden to force counters to balance.

## 8. Privacy, access, and retention

- Billing writes are server-side only.
- Do not grant browser clients direct INSERT/UPDATE/DELETE access to usage or pricing ledgers.
- Apply RLS and explicit role grants to the actual owner/operator access model; do not copy a generic owner policy blindly.
- Keep provider credentials and raw prompts/results out of usage metadata.
- Use opaque provider request references; do not store signed URLs or secret-bearing request payloads.
- Define retention and deletion behavior consistently with the product's privacy policy and accounting obligations.

## 9. Implementation gates

Before production activation:
1. Reconcile the canonical Supabase migration baseline (currently empty migration list / missing inspected ledger table).
2. Confirm the exact provider/model set and authoritative meter for each modality.
3. Implement provider adapters with fixtures from documented API response shapes.
4. Add unit tests for missing, malformed, fractional, duplicated, and conflicting usage data.
5. Add disposable PostgreSQL 17 tests for RLS/grants, atomic event + component writes, reservation, settlement, replay, and concurrent quota enforcement.
6. Add idempotency and unknown-outcome recovery.
7. Review privacy, operator visibility, retention, and alerting.
8. Roll out behind a server-side flag that remains disabled until all gates pass.

No tariff should be guessed, no quota enforcement flag enabled, and no production schema or provider settings changed by this design.
