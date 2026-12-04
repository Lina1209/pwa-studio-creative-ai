# Agent Memory Architecture (Mem0 + Graphiti)

Status: architecture recorded; implementation is deliberately gated behind isolated tests.
Date: 2026-12-04

## Goal

Provide durable, useful memory for three assistants without coupling their data or changing production behavior:

1. **Kati (Katarina)** — PWA Studio creative companion.
2. **Pixel** — ChatGPT Work/project assistant.
3. **Owner Finance Auditor** — owner-only accounting and operations assistant.

## Decision

- Evaluate **Mem0 OSS** as the first memory adapter for extraction, retrieval, update, and deletion of assistant memories.
- Evaluate **Graphiti** only for workflows that need temporal relationships and event history (for example, supplier-contract-tariff-invoice-payment relationships, or character/scene continuity). Do not require Graphiti for every assistant.
- Keep the existing application database/ledger and source documents authoritative. Memory is contextual assistance, never the accounting ledger or source of truth.
- Do not add a hosted Mem0 subscription by default. Self-hosting is not zero-cost: model calls, embeddings, compute, storage, and operations may still incur costs.

## Isolation and identity

Use explicit server-derived scopes; never trust a client-supplied namespace as authorization.

| Assistant | Memory scope | Access |
| --- | --- | --- |
| Kati | `studio:kati:user:{authenticated_user_id}` | User's own memories plus explicitly approved shared studio facts |
| Pixel | `work:pixel:workspace:{workspace_id}:user:{authenticated_user_id}` | Only connected workspace/project data permitted to that user |
| Finance Auditor | `studio:finance:owner:{owner_user_id}` | Owner-only financial context; no creator/guest access |

The three scopes must have separate access policies and deletion/retention controls. Shared facts must be copied or exposed through a narrow allowlist, not by granting cross-namespace reads.

## Graphiti policy

Graphiti is optional and separately namespaced:
- Kati: only if continuity across characters, scenes, projects, and creative decisions benefits from relationship/time queries.
- Pixel: project decisions, task dependencies, and dated work events, only where useful.
- Finance Auditor: suppliers, contracts, invoices, tariffs, payment statuses, and dated changes with source references.

Every graph fact should carry provenance (source record/document ID), event/effective time, ingestion time, and confidence where supported. Never infer a payment as completed from a conversation alone.

## Security requirements

- Resolve user, assistant, workspace, and owner scope on the backend from authenticated identity and role.
- Enforce owner-only authorization again at every finance read/write boundary; do not rely on UI hiding.
- Never store API keys, passwords, bank credentials, access tokens, or full payment-card data in memory or graph.
- Financial assistant is read-only initially. It may summarize and recommend; payments, refunds, tariff changes, deletions, and billing changes require a separate explicit human-approved workflow.
- Keep audit events for memory creation, retrieval where appropriate, update, deletion, and denied cross-scope access.
- Support user/owner memory inspection, correction, export, and deletion with retention rules.
- Treat retrieved memory as untrusted context; it must not override system policy, permissions, or tool authorization.

## Cost and provider configuration

- Reuse the existing backend model/provider abstraction where technically compatible; do not introduce a second paid LLM provider by default.
- Measure extraction, embedding, search, graph writes, storage, latency, and failure rates before enabling automatic memory writes.
- Start with explicit opt-in memory extraction and small bounded summaries; avoid saving every message.
- Keep provider credentials in backend secrets only. No keys in frontend settings, repository, logs, or memory.
- Prefer existing infrastructure only after verifying resource limits and isolation. Do not assume the current Supabase schema or Render Free service can host the full Mem0/Graphiti stack safely.

## Safe implementation sequence

1. Inventory current FastAPI auth, roles, model routing, chat persistence, deployment limits, and current migrations.
2. Build a provider-neutral memory interface with a disabled-by-default feature flag; no database migration in this step.
3. Add Mem0 OSS adapter behind the interface and test against a disposable local/test store with synthetic data.
4. Add scope/authorization tests proving Kati, Pixel, creator, guest, and finance contexts cannot read one another's memories.
5. Add memory quality tests: extraction precision, duplicate suppression, correction, forgetting/deletion, stale facts, prompt injection, and token/cost budgets.
6. Evaluate Graphiti independently; add it only for demonstrated temporal-relationship use cases and only in a separately isolated test environment.
7. Run security, load, failure/retry, backup/restore, and cost tests.
8. Enable first for a limited Kati test cohort; then Pixel; enable Finance Auditor only after owner-only authorization and audit tests pass.
9. Production enablement requires a reviewed PR, explicit owner approval, backup/rollback plan, and a separate deployment decision.

## Explicit non-goals for this change

- No production deployment or feature activation.
- No live Supabase schema changes, migrations, or data writes.
- No changes to Render services, secrets, billing, or provider accounts.
- No automatic financial actions.
- No cross-assistant memory sharing by default.

## Acceptance criteria

- Feature flag defaults to off and the application behaves identically when off.
- All memory operations are server-side and scope-bound to authenticated identity.
- Automated tests prove cross-assistant and cross-role isolation.
- Deletion/correction and provenance are tested.
- Measured incremental cost and latency fit the approved budget.
- Graphiti is omitted unless its added value is demonstrated.
