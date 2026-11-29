# API abuse and AI spend-control source review — 2026-11-29

## Scope

Read-only source review of the current `main` branch. Reviewed `backend/app/main.py`, `backend/app/schemas.py`, `backend/app/services/ai_service.py`, `backend/app/services/usage_service.py`, `backend/app/services/content_safety.py`, and `backend/app/services/messaging_service.py`.

No code, environment variables, provider settings, database objects, or production services were changed. No live provider spend data or Render secrets were read.

## Findings

### Critical release blocker — AI routes have no admission or spend guard in current main

Both `POST /api/chat` and `POST /api/prompts` require a valid signed-in user and apply a first-layer text safety check. However, the route flow calls the AI provider directly and records telemetry only after a successful provider response.

In the inspected current main source, there is no pre-call per-user rate limit, global concurrency cap, daily/monthly provider budget reservation, per-request cost ceiling, or fail-closed spend admission check.

The usage recorder is explicitly best-effort: if Supabase telemetry is not configured, it skips recording; if a telemetry write fails, it logs a warning and does not stop the request. This is useful for diagnostics but is not a billing control. A successful AI call may therefore incur provider cost even when usage telemetry later fails.

The chat schema permits up to 20 history turns, each up to 12,000 characters, plus a 12,000-character current message. The prompt schema permits an 8,000-character idea. These validation limits do not constitute a token budget or cost ceiling.

The AI provider call has a 90-second timeout and one retry. This further reinforces the need for explicit admission, concurrency and spend controls before exposing AI generation broadly.

**Release decision:** do not enable broad public/guest AI access, paid credits, or high-volume generation until a server-side admission layer reserves budget before provider calls and settles/releases reservations based on verified provider outcomes. Telemetry must remain separate from the authoritative budget ledger.

### Medium priority — direct-message throttle is not atomic

The messaging service checks the number of messages sent by a user in the previous minute and rejects when 20 or more are found. It then creates the message in a separate request.

Concurrent requests can all pass the read-before-write check before any of them inserts, exceeding the intended limit. This is a useful basic friction layer, but it is not a strict rate limiter.

Before public community launch, move this check to an atomic database operation (for example, a carefully permissioned server-only RPC or transactional counter), test concurrent requests, and retain a generous anti-abuse policy for shared IP/mobile networks.

### Medium priority — content safety is a first-layer pattern filter

The content safety module itself describes its implementation as a conservative keyword/pattern guard, not a complete moderation system. It checks the AI chat and prompt input but does not replace output review, image/video moderation, abuse reporting, human review, or appeals.

This is acceptable as one layer in a broader system, but must not be represented as complete platform moderation.

## Positive controls observed

- AI endpoints require verified Supabase authentication.
- Suspended accounts are checked before AI use.
- Chat and prompt input have explicit length limits.
- Chat history roles are restricted to `user` and `assistant`.
- AI service logging avoids prompt contents, credentials, and raw provider errors.
- Usage telemetry avoids storing prompts/replies and avoids exposing provider secrets.
- Direct-message reads, edits, and deletes are scoped by the authenticated user in backend queries.
- Direct-message send checks user blocks and includes a basic per-user throttle.
- Admin moderation routes use `require_admin`.

These are source observations, not production verification.

## Required next implementation sequence

1. Reconcile the Supabase migration history and missing/duplicate migration versions first.
2. Design a server-only AI admission service with per-user and global limits, concurrency controls, maximum input/output tokens, and a hard provider budget ceiling.
3. Reserve budget atomically before calling the provider; settle only from trusted usage/cost evidence; preserve ambiguous reservations for reconciliation.
4. Ensure retries do not create duplicate reservations or double-charge the budget ledger.
5. Add bounded abuse controls for guest, creator, and administrator tiers without relying only on IP addresses.
6. Replace the direct-message read-before-write throttle with an atomic limit and add concurrency tests.
7. Add moderation/output handling appropriate to each modality, with report, appeal and human-review workflows.
8. Add automated tests for 401/403, suspended users, per-user quota, global budget exhaustion, concurrent reservations, provider timeouts, telemetry failure, and retry idempotency.

## Release gate

Until the AI admission and budget controls are implemented and tested on the exact release commit, treat the current mainline AI endpoints as authenticated but not financially bounded. Keep paid generation and unrestricted public access disabled.

## Change record

- Documentation only.
- No production deployment triggered.
- No AI provider request or paid generation initiated.
- No database SQL or migrations executed.
