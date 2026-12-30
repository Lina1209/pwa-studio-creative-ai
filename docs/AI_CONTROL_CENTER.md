# AI Control Center — safe rollout plan

Status: **read-only foundation in progress**.

## Goals
- Owner-only view of supported AI providers and server-side readiness.
- Keep API keys and service credentials on backend only.
- Preserve credit reservation, provider spend budgets, owner switches, consent and reconciliation.
- Make provider selection explicit; never silently route user content to another company.
- Distinguish configured, enabled, price-verified and actually reachable.

## Current read-only phase
- Endpoint: GET /api/admin/ai/providers.
- Reports configured status, owner switch, pricing readiness, selected provider and manual routing mode.
- Does not return secrets, raw price rates, provider balances or prompts.
- Does not contact providers, generate content, reserve credits or incur charges.
- Automatic fallback and provider health probes remain disabled.

## Provider policy
- DeepSeek uses the existing versioned text pricing schedule.
- Gemini and Claude/Anthropic require exact-model, positive, versioned server-side prices.
- OpenAI remains blocked for paid text requests until verified exact-model pricing and reservation exist.
- Ollama is local-only. A configured URL is not evidence of reachability; its readiness remains unverified without an explicitly approved local probe.
- Google Speech and image/video providers retain separate consent, budget, quote and job controls.

## Planned phases
1. Read-only inventory and secret/fail-closed regression tests.
2. Owner UI with no browser-side secret entry.
3. Cost/usage view based on existing ledgers, distinguishing reserved, settled and uncertain.
4. Context efficiency: bounded history, token counting and privacy-safe summarization.
5. Manual fallback only after pricing, budget reservation and data-sharing disclosure.
6. Automatic routing remains disabled until equivalent auth, safety, pricing, reservation, settlement, idempotency and audit guarantees exist.

## External development tools
OmniRoute, Headroom, claude-mem, Task Observer and Claude Code Setup are developer-tooling candidates, not runtime dependencies. Evaluate separately in an isolated development environment. Do not install into production or route user data through a new gateway until security, retention, telemetry, pricing and failure behavior are reviewed.

## Release gates
- No provider call without authenticated user, owner switch, complete price schedule, customer credit reservation and provider spend reservation.
- Unknown provider outcomes remain held for reconciliation.
- No automatic provider switching or paid health probes.
- Never expose API keys, service-role credentials, provider secrets or private prompts in catalog responses or logs.
- Merge only after all required CI checks pass.
