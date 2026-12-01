# Token Economy Engine — baseline audit of current AI call paths

**Audit date:** 2026-12-01  
**Reviewed ref:** `main` at `32a74906dcf02e7ee58c132481148c416cc8018c`  
**Scope:** read-only source review of current text-AI routes and usage telemetry. No production calls, migrations, secrets, or provider settings were changed.

## Executive finding

PWA Studio already has a useful first layer of provider usage metering, but it is not yet a complete cost-control system. The clearest immediate opportunity is AI Companion context control: the browser retrieves up to 20 prior messages and sends them on every chat request; each message can contain up to 12,000 characters, with no aggregate character/token budget. The backend also accepts up to 20 history turns, validates each separately, and forwards the selected history to LiteLLM.

This is a potential large and growing input-token cost as conversations become long. It does not prove every request reaches the theoretical maximum, but there is no explicit rolling context budget or summarization layer in the reviewed path.

## 1. Confirmed current call paths

### A. AI Companion / Kati — `POST /api/chat`

Files:
- `app.js`
- `backend/app/main.py`
- `backend/app/schemas.py`
- `backend/app/services/ai_service.py`

Observed behavior:
1. Frontend queries `assistant_messages` for the active conversation, newest first, limited to 20 rows.
2. It reverses those rows and sends user/assistant messages as `history`.
3. Each historical message is sliced to 12,000 JavaScript characters.
4. Current user message is sent separately.
5. Backend schema allows up to 20 history entries; current message and each turn can be up to 12,000 characters.
6. Backend appends a fixed Russian Kati system instruction and forwards the entire accepted history plus current message to LiteLLM.
7. No explicit `max_tokens`, aggregate input-character budget, token estimator, rolling summary, or retrieval filter is visible in this route.

Implication:
- Up to 20 historical messages may be sent on every request, plus the current message and system instruction. The schema permits a very large aggregate payload (up to roughly 240,000 characters of history alone, plus current message/system text), although normal user conversations may be far smaller.
- The history fetch occurs before the current user message is saved, so the current message is not duplicated in the history payload.
- The browser stores and fetches history from Supabase, but there is no context compaction in this call path.

### B. Prompt Studio — `POST /api/prompts`

Observed behavior:
- One fixed English system instruction and a structured user request are sent.
- Idea input is limited to 8,000 characters; purpose and language are bounded by schema.
- No explicit output-token ceiling, model routing, or prompt-version tracking is visible.
- Usage is recorded on successful completion.

### C. Audio-to-story bridge

Observed in `app.js`:
- Audio-to-story calls the same `/api/chat` endpoint with `history: []`.
- It embeds the complete cleaned transcript in a constructed prompt.
- The bridge rejects empty transcripts but the inspected frontend snippet does not show a transcript-specific token estimator or user-visible cost estimate.
- Backend chat message limit remains 12,000 characters, so larger transcripts should be rejected by schema rather than silently truncated at this bridge.

Implication:
- This is a distinct studio workflow but currently counted under the generic `chat` endpoint, making per-studio cost attribution incomplete.

## 2. Provider execution and retry behavior

File: `backend/app/services/ai_service.py`

Confirmed:
- LiteLLM `completion()` is the single current execution entry point.
- Timeout is 90 seconds.
- `max_retries=1` is passed.
- No explicit `max_tokens` is passed in the reviewed call options.
- The returned usage fields are read from provider/LiteLLM response as prompt, completion and total tokens.
- Provider cost is read from LiteLLM hidden response metadata `response_cost`; if absent or invalid, cost is NULL rather than guessed.
- Exceptions log only provider/model, exception type and status code; prompts and credentials are not logged.

Caution:
- Do not assume `max_retries=1` is economically harmless. Retry semantics depend on LiteLLM/provider error classification and whether the provider accepted the first request. The exact pinned LiteLLM version and retry behavior need tests before changing retry policy.
- No stable idempotency key is supplied to this generic text-completion path in the reviewed code. For paid operations, ambiguous timeouts must be investigated before adding automatic retries or retrying in a caller.

## 3. Current usage telemetry

Files:
- `backend/app/services/usage_service.py`
- `supabase/migrations/0003_ai_usage_metering.sql`
- `backend/README.md`

Positive controls:
- Stores user ID, request UUID, endpoint, provider, actual model, input/output/total tokens, provider-reported cost and cost source.
- Does not store prompt or response text.
- Uses server-side Supabase credentials only.
- RLS is enabled and no client policies are granted in the migration.
- Telemetry is best-effort and does not block a successful AI response.
- NULL cost is preserved when reliable provider cost metadata is unavailable.

Gaps:
- Current endpoint constraint is only `chat` and `prompts`; audio-to-story is therefore mixed into `chat`.
- Records only successful responses. Failed requests, retries, timeouts and ambiguous provider outcomes are not represented in this table.
- No latency, retry count, context size, cache-hit status, operation/studio classification, prompt version, price-table version or quality feedback.
- The request UUID is generated for the telemetry write after the provider call; it is not a durable pre-call operation identity.
- Best-effort telemetry can fail without affecting the response, so missing rows must not be interpreted as zero spend.

## 4. First optimization candidates — ordered by risk/value

### Candidate 1 — bounded context window for Kati (high value, low-to-medium risk)
- Replace fixed 20-message history with a token/character budget.
- Always preserve the newest complete turns; never cut a message mid-turn.
- Keep a short rolling conversation summary and refresh it only when the retained context crosses a threshold.
- Make summary account- and conversation-scoped; do not share caches between users.
- Add regression tests for empty history, long single message, many short turns, role ordering, summary refresh, account switch and token-budget enforcement.
- Compare response quality and measured input tokens before/after behind a feature flag.

### Candidate 2 — studio attribution (low risk)
- Add a controlled operation/studio label such as `assistant_chat`, `audio_to_story`, `prompt_generation`.
- Keep database enum/check constraints and telemetry schema in sync.
- Do not store raw prompt content.

### Candidate 3 — response and model controls (medium risk)
- Define output limits per operation after quality testing.
- Keep user-selected quality floors.
- Use deterministic code for validation/formatting instead of additional LLM calls.
- Do not introduce a cheaper model route until per-task baseline and quality checks exist.

### Candidate 4 — failure/retry accounting (medium/high risk)
- Introduce a pre-call operation ID and explicit lifecycle events.
- Distinguish definite failure from ambiguous provider outcome.
- Do not blindly retry a paid request whose first outcome is unknown.
- Reconcile with provider support before enabling retries for paid operations.

## 5. What is not yet verified

- Current production traffic distribution and average/percentile tokens per task.
- Actual provider invoice cost compared with LiteLLM `response_cost`.
- Whether the deployed LiteLLM version has any provider-side prompt-cache behavior active for the configured DeepSeek model.
- Exact retry behavior for the deployed LiteLLM version and DeepSeek error classes.
- Image, video, voice and music provider call paths; the reviewed main backend dependency list and routes do not establish an active media-generation pipeline.
- Whether all usage telemetry writes are currently succeeding in production.

## 6. Recommended next implementation slice

Implement only the bounded Kati context policy first, on a dedicated feature branch with tests and a feature flag. Before coding, inspect `ChatTurn`/request schema tests and frontend history behavior, then define a conservative initial context budget. Do not add automatic summarization until its privacy, cost, failure fallback and summary-quality behavior are specified. Keep the existing production behavior as the rollback path.

No changes to provider secrets, Render configuration, production database, billing, tariffs or production deployment are authorized by this audit.
