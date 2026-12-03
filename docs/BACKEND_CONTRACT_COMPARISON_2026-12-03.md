# Backend Contract Comparison — Historical Feature Code vs Canonical Studio — 2026-12-03

## Scope

Read-only comparison of selected backend services from historical branch `integration/clean-review` with the current canonical integration branch. This is source inspection only; no application code or production configuration was changed.

## Findings

### AI request admission

Historical branch:
- `backend/app/services/ai_admission.py` calls `/rest/v1/rpc/reserve_ai_request` and `finish_ai_request`.
- It creates a request UUID for each reservation and maps database rejection reasons to application-level rate/concurrency errors.
- It expects the historical migrations 0029 and later revisions to have been installed.

Canonical branch:
- No `backend/app/services/ai_admission.py` exists at the canonical branch ref inspected.
- Current AI routes call the provider before best-effort usage telemetry is recorded, according to the existing source audit.

Decision:
- Do not copy the historical service as-is. The RPC dependency is absent from the current canonical migration chain and has not been proven present in the live project.
- Future safe slice: define a provider-independent admission interface and unit tests first, then adapt the atomic multi-policy contract already exercised in the disposable PG17 fixture. Keep the live RPC adapter disabled until a reviewed migration baseline exists.

### Provider cost admission

Historical branch:
- `backend/app/services/ai_cost_admission.py` estimates worst-case cost from server-side provider/model pricing, reserves estimated spend before provider invocation, and settles actual spend afterward.
- It supports text and a constrained vision path; the historical SQL dependency is `reserve_ai_provider_cost_v2` / `settle_ai_provider_cost_v2` from migrations 0050 and 0088.
- It treats unknown settlement as a distinct state and fails closed when budget controls are unavailable or pricing is not approved.

Canonical branch:
- No matching `ai_cost_admission.py` service was found at the canonical ref inspected.
- Current `usage_service.py` records usage telemetry to `public.ai_usage`; errors are best-effort and do not prevent provider spend.
- Existing owner finance and AI cost-control code elsewhere in the historical branch is not evidence that it is wired into the canonical application.

Decision:
- Strong candidate for selective future extraction because reserving estimated cost before provider calls directly protects the studio's provider balance.
- Before extraction, reconcile actual model price schedules, modality/token estimation, unknown outcomes, refund/release semantics, owner budget policy, and provider invoice reconciliation.
- Do not activate any cost reservation until the backend and DB contracts are both available and tested.

### Direct messaging

Historical branch:
- `backend/app/services/direct_messaging.py` is a broad RPC-backed service for conversations, messages, edit/delete, notifications, directional blocks, reports, moderation, and appeals.
- It expects historical database RPCs such as `create_direct_conversation`, `send_direct_message`, `set_direct_user_block`, `report_direct_message`, and moderation RPCs.
- Historical migrations 0093–0098 supply this schema and function family.

Canonical branch:
- `backend/app/services/messaging_service.py` uses a different thread/message model and direct PostgREST operations.
- Its `send_message` path performs a recent-message count read before inserting the message; this is not a single atomic database operation.
- Owner-protection checks exist in the current service, so replacing the service wholesale could regress an already implemented protection.

Decision:
- Do not replace canonical messaging with the historical service. It is a different persistence contract.
- Preserve current owner-protection behavior.
- Future safe slice: add an atomic admission/rate-limit primitive behind the existing canonical service contract, with race tests, while leaving conversation/thread schema untouched. Only later consider migrating to the richer historical messaging model as a separately reviewed feature.

## Cross-cutting security observations

- Historical services use server-side Supabase service-role credentials; those must remain backend-only.
- Several historical SECURITY DEFINER RPCs accept user IDs as parameters. The backend must derive actor IDs from verified access tokens and authorize the operation before calling them; the RPC signature alone does not authenticate the actor.
- Historical cost and quota reservation services fail closed when their control plane is unavailable. That behavior should be preserved for any future spend-protection path.
- Request idempotency must be consistent across retries; a fresh request ID generated on every client retry is not equivalent to a stable idempotency key.
- Provider timeout after request submission creates an unknown-cost outcome; blindly releasing the reservation can undercount spend.
- The existing canonical media API is intentionally proxy-based and private; do not reuse older direct Storage access patterns.

## Recommended implementation sequence

1. Add a pure Python admission contract and tests to canonical branch without DB dependencies.
2. Add an adapter contract for atomic multi-policy admission using the existing disposable PG17 fixture; include duplicate request IDs, concurrent policies, partial failures, and timeout/retry cases.
3. Add backend route integration behind a disabled server-side feature flag only after unit/contract tests pass; no provider call should occur before successful admission.
4. Reconcile live schema provenance and write a forward-only migration proposal separately.
5. Validate the proposed migration against a disposable fixture reconstructed from the live catalog, then run integration tests with ordinary authenticated users.
6. Only after explicit approval, activate production enforcement and monitor denials, reservations, unknown outcomes, and provider cost reconciliation.

## Explicit non-actions

No live SQL, migration replay, RLS/grant/policy edits, production data access beyond prior read-only catalog evidence, Storage mutation, Render deploy, secret reads, provider API calls, or credit spend.
