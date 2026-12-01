# Token Economy Engine — architecture and staged implementation

**Status:** design proposal on the audit branch; not implemented, not enabled in production.
**Scope:** creative studio generation and AI-assisted workflows. This is an economic efficiency layer, not a security subsystem and not a replacement for provider billing records.

## 1. Goal

Reduce avoidable provider spend while preserving output quality, user intent, privacy, and predictable completion. Do not promise a fixed percentage saving. Measure savings per task and provider against a baseline.

Optimize **text-model token consumption** separately from **image, audio, video, and other provider units**. A token-saving technique for an LLM must never be represented as an 80% reduction in video-rendering cost unless measured provider invoices prove it.

## 2. Where the savings come from

1. **Context selection:** send only the project facts, current step, relevant assets metadata, and recent conversation turns needed for the task. Use summaries plus retrieval, not the entire chat or project history.
2. **Prompt reuse:** stable system instructions and repeated prefixes; use provider prompt caching only when the provider/model actually supports it and telemetry confirms cache hits.
3. **Response shaping:** request the required format and length; avoid asking for explanations or duplicate variants when not needed.
4. **Model routing:** use a lower-cost model for classification, extraction, tagging, simple rewrites and structured checks; route complex creative reasoning to a stronger model. User-visible quality requirements override cheap routing.
5. **Task decomposition:** perform deterministic parsing, validation, formatting, duration arithmetic, and file metadata work in application code rather than asking an LLM.
6. **Deduplication:** cache only safe, deterministic, non-personal results keyed by normalized input, prompt version, model/provider and relevant settings. Never share user-specific outputs across accounts.
7. **Retry discipline:** bounded retries, exponential backoff and idempotency. A timeout or lost response is not proof that a paid provider operation did not happen. Reconcile before resubmitting.
8. **Provider cost controls:** estimate before execution, reserve budget/credits, enforce per-user and global limits, record actual usage after completion, and retain reservations when spend is unknown.

## 3. Request lifecycle

1. Resolve intent: identify studio, operation, output type, quality tier, language, duration, aspect ratio and whether the operation is text-only or media generation.
2. Build a minimal context package: include only relevant project state and user-approved assets. Redact credentials and exclude unrelated account data.
3. Estimate: count input tokens where possible; estimate output tokens and non-token provider units separately; use the current provider/model price table with effective date and currency.
4. Authorize: check entitlement, available credits, provider budget, concurrency and operation limits. Reserve the estimated amount atomically before a billable call.
5. Route: select a model/provider from an explicit capability and cost matrix. DeepSeek remains the current default until a separately reviewed configuration change.
6. Execute: use stable logical-operation idempotency. Keep provider submission identity distinct from worker lease/reclaim attempts.
7. Reconcile: record provider request/operation reference securely, usage, status, result pointer and actual cost. If outcome is unknown, quarantine for reconciliation; do not blindly resubmit or release the hold.
8. Settle: capture actual user credits and provider budget, release unused reservation, and write append-only accounting events in one transaction where possible.
9. Explain: show the user a clear estimate/actual credit cost and whether the result is still processing. Do not expose provider secrets or internal cost controls.

## 4. Studio-specific policy

| Workflow | Optimization |
|---|---|
| AI Companion / Kati | rolling conversation summary, relevant-turn retrieval, explicit context window, no repeated full-history send |
| Prompt Studio | compact reusable prompt templates, parameterized variables, prompt-version cache |
| Script & scenes | structured scene records; send only selected scenes and character facts |
| Mini Movie Studio | reuse approved project synopsis/character bible; avoid regenerating unchanged stages |
| AI Content & Presenter Studio | short-form script first; separate text planning from paid voice/video generation; preview estimated spend |
| Voice & Music Studio | count audio seconds/characters/provider units independently; avoid duplicate synthesis on retry |
| Video Editor / Mini Cinema | deterministic timeline/render metadata in code; provider generation only for actual AI media tasks |
| Media Library / Gallery | metadata search and filtering in database; do not send entire media catalogs to an LLM |

## 5. Pricing and measurement model

Maintain versioned provider price records with provider, model/service, modality and operation; input, output, cached-input and other billable unit rates; currency, effective dates and source; region/tier where pricing differs; and whether the value is official, estimated or manually configured.

Record per operation: operation ID and owner ID; studio and operation type; provider/model and price-table version; input/output/cached tokens when returned; media units (images, seconds, characters, resolution or other provider-specific units); estimated and actual provider cost; reserved, captured and released user credits; cache hit, retry count, latency, terminal/reconciliation status; prompt/template version and context-size class (not raw prompt text by default).

Metrics:
- actual cost per successful task and per user-visible output;
- tokens per task and cache-hit rate;
- retry/duplicate-generation rate;
- estimate-to-actual variance;
- quality acceptance/revision rate;
- cost and latency by studio, provider, model and quality tier.

Savings formula: (baseline comparable cost - optimized actual cost) / baseline comparable cost. Compare like-for-like tasks and quality; publish sample size and date range. Do not compare token savings to total multimodal provider spend.

## 6. User credits and tariff integrity

- Credits are an internal product unit, not a direct synonym for provider tokens or dollars.
- Price each operation from measured cost, provider fees, payment fees, tax/FX exposure, free-tier allowance, support/infra overhead and a sustainable margin.
- Display estimated credit cost before expensive operations and actual cost after completion.
- No negative wallet, no client-authoritative balances, no direct balance edits.
- Purchased credits only after verified payment and exactly-once fulfillment.
- Manual grants require explicit finance permission, reason, immutable audit record and dual approval above a configured threshold.
- Refunds, chargebacks, provider spend unknown and partial failures require explicit ledger workflows.
- Never claim that a $20 tariff provides $250 of usage until measured cohort economics, abuse limits and worst-case exposure support it.

## 7. Privacy and safety boundaries

- No secrets, API keys, service-role keys, access tokens, raw payment data or private customer media in prompts, caches, Graphify maps or telemetry.
- Account-scoped retrieval and cache keys; no cross-account semantic cache of private content.
- Minimize retention of prompt/response text; prefer token counts, hashes, version IDs and safe metadata.
- Do not lower moderation, consent, rights or safety checks to save tokens.
- Never let a cheap model silently downgrade a user-selected quality tier.
- Treat provider output and retrieved documents as untrusted input.

## 8. Implementation sequence and gates

### Phase A — baseline (read-only)
Inventory all LLM/media call sites, current telemetry, price sources, retry paths and credit logic. Create a per-provider capability/pricing matrix. Do not alter production behavior.

### Phase B — measurement
Add or normalize operation-level usage events in a disposable test environment. Validate token counts and modality units against provider responses/invoices. No prompt content or secrets in logs.

### Phase C — low-risk context optimization
Pilot on AI Companion and Prompt Studio: bounded context, summaries, selective retrieval, output limits and deterministic preprocessing. Feature-flagged, with before/after quality and cost comparisons.

### Phase D — budget and settlement
Integrate with the canonical credit ledger and provider budget reservation. This requires resolving the provider-ambiguity/reconciliation gate in GENERATION_RECOVERY_IDEMPOTENCY_AND_CREDITS_PROTOCOL.md and the payment fulfillment review. No production billing until PG17 concurrency tests, RLS/privilege review and sandbox payment/provider tests pass.

### Phase E — media workflows
Add modality-specific estimates and usage reconciliation for image, voice, music and video providers. Each provider adapter must define idempotency, lookup/reconciliation, cancellation semantics, rate limits and price units.

### Phase F — adaptive routing
Only after reliable measurement, enable policy-based routing with quality floors, per-task allowlists, user-selectable quality, rollback switch and cost/quality dashboards.

## 9. Acceptance criteria

- Every billable operation has one logical operation ID and idempotency behavior.
- No blind duplicate paid submission after ambiguous timeout/worker loss.
- Estimate, reservation, actual usage, capture and release reconcile without unexplained balance drift.
- Usage is attributable to owner, studio, provider, model and price version.
- Cross-account data cannot enter context or cache.
- Feature flags and rollback are tested.
- Savings claims are based on measured comparable tasks and disclose quality/sample size.
- Unit/integration tests cover concurrency, retries, unknown provider outcomes, cache isolation, budget exhaustion and provider price changes.
- Production rollout requires separate explicit approval; this document alone authorizes no deployment, migration, provider spend or tariff change.

## 10. Relationship to Graphify

Graphify is a developer-side codebase map that can help the engineering agent find relevant call sites and dependencies with less repeated repository context. It is not in the runtime request path, does not proxy provider traffic, and does not itself reduce end-user provider invoices. Token Economy Engine is the runtime/application architecture that controls context, routing, retries, credits and spend.

## 11. Immediate next audit tasks

1. Map every current LiteLLM/DeepSeek call and every planned image/audio/video provider call.
2. Map ai_usage, credit/ledger proposals and any frontend-only balance display.
3. Identify which operations currently send full conversation/project history.
4. Identify retry loops and calls that can duplicate paid work.
5. Produce a measured baseline before changing prompts or routing.
