# PWA Studio financial controls

## Emergency switches — migration 0028

Owner-only API:
- `GET /api/admin/financial-controls`
- `PATCH /api/admin/financial-controls`

A global stop is available via `{"paid_generation_enabled":false}`; provider switches can be changed independently.

## Provider spend budgets — migration 0029

Owner-only API:
- `GET /api/admin/provider-budgets`
- `PATCH /api/admin/provider-budgets/{provider}`

Example:
```json
{"daily_limit_usd":"5","monthly_limit_usd":"50","enabled":true}
```

Initial conservative defaults are **USD 5/day and USD 50/month per provider**. These are safety ceilings, not a prediction of provider charges. The owner can lower or raise them; the monthly ceiling cannot be below the daily ceiling. Every budget update is audited.

For Gemini image generation, the backend reserves the quoted amount atomically before calling Gemini. Concurrent jobs serialize per provider, and reservations count against both daily and monthly caps. Successful jobs settle at the recorded estimate. If a provider/storage outcome is ambiguous, the reservation is marked **uncertain** and continues counting against the budget until reconciled; it is not silently refunded. If quote consumption fails before any provider call, the reservation is released.

## Current coverage and important limitation

The emergency switches protect Kati chat, prompt generation, and Gemini image quote/generation routes. Hard spend reservations cover Gemini image generation and DeepSeek Flash chat/prompt calls using conservative token-based preflight estimates. Other hosted providers/models fail closed until exact model/version pricing is reviewed and configured. Local Ollama does not use external provider spend budgets.

This is not full financial launch readiness. Token estimates and provider billing can differ; ambiguous outcomes remain reserved for manual reconciliation. Do not enable public paid generation until the complete quote → credit reservation → provider spend reservation → provider call → settlement/recovery flow is integrated and tested.

No payment gateway, subscription automation, customer credit debit integration, automatic credit grants, or revenue dashboard is included yet. Existing user projects remain accessible when AI operations are paused.

## Read-only financial reconciliation queue

The owner-only endpoint `GET /api/admin/financial-reconciliation` correlates stale credit reservations with provider-spend reservations by quote ID. It accepts `stale_after_minutes` (5–10,080; default 15) and `limit` (1–100; default 50). It reports matching holds, missing counterpart records, and uncertain provider outcomes, with the relevant amounts and timestamps.

This endpoint is deliberately read-only. It does not release credits, settle provider spend, issue refunds, or retry generation. Every returned row is flagged for owner review; an old matching pair can be legitimate if a provider request is still running. Check the provider dashboard and generation-job state before any manual action. Never release a hold solely because it is old: a late provider success could otherwise create an unaccounted charge or free generation.

The endpoint fails closed if either database query is unavailable. It returns only reservation metadata and does not expose prompts, image content, API keys, or payment details.

## Activation

1. Review and merge the PR.
2. Apply reviewed migrations 0028–0033 to the primary PWA Studio Supabase project only, in order.
3. Deploy the backend.
4. Verify the owner-only endpoints and test a deliberately low Gemini budget in a controlled environment.
5. Inspect reservations and audit events before enabling public paid generation.


## Token-based text requests — DeepSeek Flash

Text chat and prompt-generation requests now reserve a maximum estimated cost **before** contacting DeepSeek. Input size is estimated with LiteLLM's model tokenizer; output is hard-capped at 2,048 tokens in the provider request. The reserve uses DeepSeek's official **peak, cache-miss** rates for `deepseek-flash`: USD 0.30 per million input tokens and USD 1.20 per million output tokens. This intentionally avoids relying on cache discounts or off-peak prices when protecting the budget.

Official price source: https://api-docs.deepseek.com/quick_start/pricing/ (rates are subject to provider change and must be reviewed when model/pricing changes).

After a successful response, the reservation is settled using actual input/output token counts at those conservative rates. If usage is missing or the provider outcome is ambiguous, the reservation remains counted as uncertain for manual reconciliation. Automatic retries are disabled for these requests to avoid hidden duplicate charges.

**Fail-closed boundary:** only the explicitly priced `deepseek-flash` model is currently enabled for token-reserved text calls. Other hosted text providers/models are paused by this guard until their exact model/version pricing is reviewed and added. Local Ollama remains outside provider spend budgets. This is intentional; do not add estimated or invented prices for unverified models.


## Owner spend journal (read-only)

The owner-only endpoint `GET /api/admin/provider-spend` exposes a paginated view of provider reservations and their final states. Optional filters: `provider` (`deepseek`, `openai`, `anthropic`, `gemini`) and `status` (`reserved`, `settled`, `uncertain`, `released`). Pagination is bounded to 1–100 rows per request.

Each row includes the provider, quote ID, owner ID, reserved amount, state, creation/settlement timestamps, actual settled cost, and a short internal note. This endpoint is read-only: it cannot release or alter an uncertain reservation. An uncertain entry remains counted against the provider budget until an explicitly authorized reconciliation workflow is implemented. Access is protected by the backend owner/admin dependency; the service-role credential never reaches the client.


## Credit wallet and Gemini image integration — migrations 0030–0032

Migration `0030_immutable_credit_ledger.sql` adds:
- Separate credit lots for monthly free, subscription, purchased, bonus, and administrative adjustments.
- An append-only ledger. Corrections are represented by compensating entries; direct edits/deletes are blocked.
- FIFO reservation across lots by earliest expiry, with atomic database locking and per-lot allocation.
- Idempotent reservation by quote and idempotency key. Exact replays are safe; conflicting parameters fail.
- Explicit finalization as either `settled` or `released`. Repeated finalization is safe and conflicting finalization is rejected.
- User-scoped `GET /api/credits/balance` and `GET /api/credits/ledger` endpoints.

Migration `0031_credit_expiry_and_refunds.sql` adds bounded expiry and owner/admin credit compensation. Migration `0032_credit_idempotency_hardening.sql` tightens exact-replay and conflict checks for grants and reservations. Migration `0033_credit_refund_idempotency.sql` binds refund retries to the same actor and normalized reason and serializes competing uses of one refund key.

The Gemini image-generation flow is now connected end-to-end to the wallet in this PR branch:
- Initial internal conversion: 1 credit = USD $0.01 (`usd-cent-v1`); estimated provider cost is rounded up to whole credits.
- The estimate endpoint returns the credit estimate and the authenticated user's available balance. The UI displays available/reserved credits and blocks generation when the balance is insufficient.
- Before contacting Gemini, the backend reserves user credits and provider USD budget, then consumes the quote. Failures before the provider call release the credit reservation.
- Confirmed provider completion settles credits even if subsequent storage/linking fails. An ambiguous provider outcome leaves the reservation held for owner reconciliation.
- Current Gemini estimates are 7 credits for 1K and 11 credits for 2K, subject to server-side pricing updates.

No public grant or payment endpoint exists. No credits are automatically issued; subscription billing, payment processing, and commercial retail pricing remain out of scope. The initial conversion is cost-equivalent, not an approved selling price.

## Credit expiry and owner compensation — migration 0031

- `POST /api/admin/credits/expire` accepts an optional `batch_size` from 1 to 500 (default 100). It expires only unreserved portions of expired lots. Reserved credits are preserved. If a reservation is later released after the lot's expiry, a subsequent expiry batch can expire that newly available remainder.
- Expiry writes a negative `expire` entry to the append-only ledger. The idempotency key includes the lot ID and the prior remainder, so later partial expiry passes are independently auditable.
- `POST /api/admin/credits/refunds` accepts `quote_id`, `reason`, and `idempotency_key`. It is owner/admin protected and refunds only a reservation whose status is `settled`. The refund is a new non-expiring compensation lot and a positive `refund` ledger entry; original spend entries are never edited or deleted.
- A reservation can be refunded only once. Repeating the same request with the same key returns the existing refund; a different key or different reservation conflicts.
- These endpoints call service-role-only RPCs. No public grant, expiry, or refund RPC access is granted.

Example owner refund request:

```json
{"quote_id":"<settled-quote-uuid>","reason":"Generation failed after charge","idempotency_key":"refund:<support-case-id>"}
```

**Operational boundary:** expiry is currently an owner-triggered bounded batch, not an automatic scheduled job. The refund is a credit compensation only; it does not issue a payment-provider refund. Neither endpoint is a payment processor. Before enabling paid generation, add a trusted quote lifecycle and connect wallet reserve/finalize with the provider spend reservation, including timeout recovery and concurrency tests. Migration 0031 is committed to the draft PR only and has not been applied to Supabase.

## Image generation credit pricing (initial internal rate)

- Initial conversion unit: **1 credit = USD $0.01** (`usd-cent-v1`).
- Image generation credits are rounded **up** to the next whole credit from the server-side estimated provider cost. At the current Gemini estimates this is 7 credits for 1K and 11 credits for 2K; reference-image processing may affect the estimate but does not reduce the rounded charge.
- The estimate endpoint returns `estimated_credits` and `credit_price_version`; the request fingerprint binds the quote to the price version and credit amount.
- Before contacting Gemini, the backend atomically reserves the user's credits and the provider's USD budget. If provider-budget reservation or quote consumption fails before the provider call, the credit reservation is released.
- On confirmed provider completion, credits are settled even if a later storage/link step fails, because the provider operation has already completed. If the provider call starts but its outcome is ambiguous (for example, a timeout), credits remain reserved for owner reconciliation rather than being silently released or prematurely charged.
- This is an initial cost-equivalent conversion, **not a retail price or profit margin**. It does not yet include payment fees, taxes, FX conversion, platform margin, or subscription benefits. Do not sell or grant purchased credits based on this rate until commercial pricing is approved.


## Text AI customer-credit settlement — migration 0038

DeepSeek Flash chat and prompt requests reserve customer credits and provider USD budget before the provider call. The initial internal conversion is **100 studio credits per USD 1** (usd-cent-v1); the estimated provider-cost ceiling is rounded up to a whole credit for the reservation.

After a successful response with verified input/output token counts, the backend calculates cost using the conservative official cache-miss rates and rounds the resulting customer charge up to a whole credit. Migration 0038_actual_text_credit_settlement.sql finalizes the reservation by recording the actual spend and releasing the unused portion in separate immutable ledger entries. Exact retries are idempotent; conflicting retries fail.

If the provider outcome is ambiguous, token usage is missing, or actual customer credits exceed the reserved ceiling, the credit hold is retained for owner reconciliation. If the provider-budget reservation fails before the provider call, the customer credit hold is released. An empty provider response is treated as ambiguous because the provider may still have billed the request.

The wallet conversion has cent-level precision: any positive cost below USD 0.01 rounds up to 1 credit. This is a conservative minimum-charge rule, not a claim that every request costs one cent. The actual provider cost remains separately recorded in USD. No prompt or generated text is written to the credit ledger.

This implementation is fail-closed when the required wallet tables/RPCs are unavailable. The production project still needs the previously identified financial migrations 0028–0035 and the safe-default migration 0037 applied in a separately approved, controlled rollout; migration 0038 must not be applied alone. No production migration, switch, secret, or paid provider call was performed as part of this code change.


## Kling account balance (read-only)

Owner-only endpoint: `GET /api/admin/kling/account-balance`. It queries Kling's free `GET /account/costs` endpoint, returns normalized resource-package quantities and validity dates, and never submits a generation task or changes studio credits. Responses use `Cache-Control: no-store`; the server caches the provider result for 60 seconds to stay below Kling's QPS limit. Kling reports that remaining-package statistics may lag by up to 12 hours. The API key remains server-side and is never returned. Paid-generation switches and budgets remain disabled.


## Katarina-only Cloudflare Workers AI free tier

Cloudflare Workers AI is a separate optional provider route for Katarina; it does not alter the global paid-provider switches, credit wallet, or Kati routing. The backend defaults all Cloudflare flags off and rejects the provider unless the owner has supplied the account ID and server-side API token and explicitly confirmed Workers Free.

Cloudflare currently documents 10,000 Neurons per day on Workers Free and says further inference fails when the allocation is exhausted. Workers Paid can charge above the same free allocation. The application cannot independently verify the Cloudflare account plan; `CLOUDFLARE_WORKERS_AI_FREE_TIER_CONFIRMED` is an owner attestation, not a technical billing cap. Never enable it on Workers Paid. Before activation, verify the account plan and model eligibility in Cloudflare. Default model: `@cf/zai-org/glm-4.7-flash`.

Required Render settings (all remain disabled by default): `KATARINA_AI_PROVIDER=default`, `CLOUDFLARE_WORKERS_AI_ENABLED=false`, `CLOUDFLARE_WORKERS_AI_FREE_TIER_CONFIRMED=false`; server-only secrets `CLOUDFLARE_ACCOUNT_ID` and `CLOUDFLARE_API_TOKEN`. Only after the owner verifies the free plan should the routing/confirmation flags be changed. No credentials belong in GitHub or frontend code.
