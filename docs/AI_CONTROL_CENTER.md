# AI Control Center — safe rollout plan

Status: **read-only foundation in progress**. This document distinguishes current controls from planned orchestration.

## Goals
- One owner-only view of supported AI providers and their server-side readiness.
- Keep API keys and service credentials on Render/backend only.
- Preserve existing credit reservation, provider spend budgets, owner switches, consent and reconciliation.
- Make provider selection explicit; do not silently route user content to another company.
- Show clear distinctions between configured, enabled, price-verified and actually ready.

## Current implementation in this phase
- Read-only owner endpoint: `GET /api/admin/ai/providers`.
- Reports configured status, owner switch, pricing readiness, selected provider and manual routing mode.
- Does not return secrets, raw price rates, provider account balances, or prompts.
- Does not contact provider APIs, generate content, reserve credits, or incur charges.
- Automatic fallback and provider health probes remain disabled.

## Provider policy
- DeepSeek: existing verified text pricing schedule and financial reservation.
- Gemini and Claude/Anthropic: exact-model, positive, versioned server-side text prices are mandatory; unset values block hosted requests.
- OpenAI: remains blocked for paid text requests until a verified exact-model price schedule and reservation path exist.
- Ollama: local-only path; no hosted provider spend. A configured URL does not prove the local service is reachable.
- Google Speech and image/video providers retain their separate consent, budget, quote and job controls; they are not interchangeable with text chat providers.

## Planned phases
1. **Read-only inventory** — this phase; tests must prove no secret leakage and fail-closed pricing.
2. **Owner UI** — display provider readiness and manual selection; no secret entry in the browser.
3. **Cost/usage view** — aggregate usage from existing ledgers, distinguish reserved/settled/uncertain; never estimate balances from frontend state.
4. **Context efficiency** — bounded history, token counting, safe summarization and cache only where privacy and correctness permit.
5. **Manual fallback** — owner-configured explicit policy, only after per-provider pricing, budget reservation, data-sharing disclosure and tests are complete.
6. **Automatic routing** — disabled until each candidate route has identical auth, safety, pricing, reservation, settlement, idempotency and audit guarantees.

## External development tools
OmniRoute, Headroom, claude-mem, Task Observer and Claude Code Setup are developer-tooling candidates, not runtime dependencies. Evaluate them separately in an isolated development environment. Do not install them into production backend or route user data through a new gateway until its security, retention, telemetry, pricing and failure behavior are reviewed.

## Release gates
- No provider call without authenticated user, owner switch, complete price schedule, customer credit reservation and provider spend reservation.
- Unknown provider outcomes remain held for reconciliation.
- No automatic provider switching or paid health probes.
- Never expose API keys, service-role credentials, provider secrets or private prompts in catalog responses or logs.
- Each phase lands through a feature branch and pull request; merge only when all checks pass.
