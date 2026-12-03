# DeepSeek API rate-card reference — 2026-12-03

This is a dated research snapshot, not a hard-coded runtime tariff. Re-check the official pricing page before activating billing or changing a pricing snapshot.

Official source: https://api-docs.deepseek.com/quick_start/pricing/
Context-cache behavior: https://api-docs.deepseek.com/guides/kv_cache/

## Current model mapping

The official pricing page identifies `deepseek-flash` as DeepSeek-V4.1-Flash-1017. The legacy `deepseek-v4-flash` and `deepseek-v4-flash-vision-exp` names are routed to the same current Flash model and billed at the Flash rate.

The canonical PWA Studio backend currently defaults to `AI_PROVIDER=deepseek` and `AI_MODEL=deepseek-flash`, so this is the relevant current rate card to validate against actual account usage.

## DeepSeek-V4.1-Flash rates

USD per 1,000,000 tokens:

| Usage | Off-peak | Peak |
| --- | ---: | ---: |
| Input cache hit | $0.003 | $0.006 |
| Input cache miss | $0.15 | $0.30 |
| Output | $0.60 | $1.20 |

Peak windows are 01:00–04:00 UTC and 06:00–10:00 UTC, Monday through Friday, excluding Chinese public holidays. Other times are off-peak. Off-peak rates are half of peak rates.

## Illustrative token-only request costs

These examples are arithmetic illustrations, not forecasts:

| Request usage | Off-peak | Peak |
| --- | ---: | ---: |
| 10,000 uncached input + 2,000 output | $0.0015 + $0.0012 = $0.0027 | $0.0030 + $0.0024 = $0.0054 |
| 100,000 uncached input + 10,000 output | $0.015 + $0.006 = $0.021 | $0.030 + $0.012 = $0.042 |
| 1,000,000 uncached input + 1,000,000 output | $0.15 + $0.60 = $0.75 | $0.30 + $1.20 = $1.50 |

Cache-hit tokens must be counted separately from cache-miss input tokens. The API documents `prompt_cache_hit_tokens` and `prompt_cache_miss_tokens` in usage for this purpose. Cache is best-effort and not guaranteed.

## Implementation notes

- Never assume every prompt is a cache hit. Calculate actual cache-hit and cache-miss portions from returned usage.
- Preserve the model identifier and rate-card version on each ledger row.
- Resolve peak/off-peak using the provider's UTC schedule and a versioned holiday calendar; do not infer it from the user's local timezone.
- Do not use these token rates for TTS, ASR, image generation, video, file parsing/OCR, or Search/Fetch. Those are separate billable units.
- DeepSeek's pricing page also lists TTS, ASR, OCR, and Search/Fetch prices. Those require their own modality-specific meter and contract.
- Prices may change; the provider explicitly recommends checking the current pricing page.

## Important discrepancy to close before production accounting

The current PWA Studio `AIResult` extracts generic `prompt_tokens` / `completion_tokens` and LiteLLM's optional response cost. It does not yet preserve DeepSeek's documented cache-hit/cache-miss breakdown. The pricing contract in PR #104 supports cached input separately, but the provider adapter must normalize these fields and tests must prove the exact LiteLLM response shape before a DeepSeek-specific price estimate is considered authoritative.
