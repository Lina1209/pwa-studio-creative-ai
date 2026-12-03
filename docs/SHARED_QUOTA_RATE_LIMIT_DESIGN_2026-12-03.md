# Shared quota and rate-limit design — implementation gate

Date: 2026-12-03  
Branch: `audit/shared-quota-rate-limit-design`  
Status: **DESIGN ONLY — no schema or runtime changes**

## Why this work is needed

The API currently records AI usage through best-effort inserts into `public.ai_usage`. Telemetry is useful for reporting, but it is not an admission-control mechanism: it happens after provider work and cannot safely prevent two concurrent requests (or two Render instances) from overspending the same allowance.

The repository's security source audit also describes service-role-only RPCs named `consume_message_rate_limit` and `consume_ai_rate_limit`. Their exact deployed definitions, migration provenance and call sites must be reconciled before reusing or replacing them. The current app migration ledger is absent, so this design intentionally does not add or replay a migration.

## Decision

Use **PostgreSQL as the shared atomic authority** for admission control. Do not rely on process-local dictionaries, per-instance counters, browser state, or best-effort `ai_usage` telemetry for enforcement.

Keep three independent controls:

1. **Request rate** — limits burst/frequency (requests per user and optionally per trusted client network).
2. **Resource quota** — limits accumulated units (AI credits/cost, upload bytes, generated seconds, export bytes).
3. **Concurrency cap** — limits simultaneous expensive jobs/uploads, released by lease expiry or explicit completion.

A request must pass every applicable dimension atomically or consume none of them.

## Proposed database contract (not a migration)

A future, reviewed schema should contain:

- `rate_limit_counters`: policy key, pseudonymous subject key, fixed-window start, used units, updated timestamp; unique key on (policy, subject, window).
- `quota_accounts`: subject, quota kind, period, granted units, reserved units, consumed units, version.
- `quota_reservations`: opaque reservation ID, idempotency key, subject, quota kind, reserved units, state, expiry, created/settled timestamps; unique (subject, idempotency key).
- Optional `concurrency_leases`: policy, subject, opaque lease ID, expiry; unique lease ID.

Never persist raw IP addresses as quota subjects. Derive a keyed HMAC subject digest server-side from a normalized client address only when the deployment's trusted-proxy chain is explicitly configured. Ignore arbitrary `X-Forwarded-For` from untrusted clients. User identity comes only from the verified Supabase JWT.

## Atomic admission algorithm

Implement one service-role-only database function (or one transactionally equivalent repository operation) with a narrow, typed input contract:

1. Derive user identity in the backend from the verified session; callers cannot supply another user's subject.
2. Accept only allowlisted policy keys and positive bounded integer units. Never accept caller-supplied cost, role, provider result, limit, or period.
3. Sort all requested counter keys deterministically and lock/upsert them in that order to avoid deadlocks.
4. In one transaction, read current usage and verify **all** request-rate, resource-quota and concurrency dimensions.
5. If any dimension would exceed its limit, return a typed denial and mutate none of the dimensions.
6. Otherwise increment/reserve all dimensions and return a random reservation/lease identifier.
7. Enforce unique idempotency keys so retries cannot reserve twice.
8. On provider completion, settle reservation using server-measured actual usage. Release unused reservation; record actual consumption. On timeout/crash, expire and reconcile reservations conservatively.
9. Keep `ai_usage` as an append-only audit/analytics record, not as the locking primitive.

For AI calls, reserve a conservative maximum or configured estimate **before** contacting the provider; settle from trusted provider usage afterward. If provider usage is missing, apply a documented conservative fallback and flag the row for reconciliation. Never trust client-reported tokens or cost.

For uploads, enforce both request count and byte allowance before streaming. The existing request-body cap remains a separate hard ceiling. Count actual bytes while streaming; reject over-limit streams and release/settle reservations safely.

## Policy layers

| Surface | Request-rate key | Resource quota | Additional control |
|---|---|---|---|
| AI chat / prompt | user + endpoint class | estimated/actual provider cost or tokens | per-user concurrency |
| Image/video/audio generation | user + generation class | credits, seconds, provider cost | job concurrency and provider circuit breaker |
| Media upload | user + upload class | actual bytes/day and storage allocation | body cap, MIME/signature checks |
| Download/export | user + download class | bytes/day or export units | bandwidth concurrency |
| Community messages/comments | user + action class | message count | link/repeat/spam moderation |
| Authentication endpoints | trusted network digest + endpoint | separate abuse budget | Supabase Auth's own limits remain in force |

Use distinct policies for guests (short-lived server-issued guest identity) and authenticated users. A guest must not be able to choose or rotate its own subject identifier without friction controls.

## Failure behavior

- Protected expensive operations: fail closed with a generic `503` when the shared limiter is unavailable; do not silently fall back to per-instance counters.
- Policy denial: return `429` with a bounded `Retry-After` value and a stable machine-readable error code. Do not disclose quota internals.
- Provider outage: release or safely expire reservations; apply bounded retries and circuit breakers.
- Never log tokens, prompts, raw IP addresses, reservation secrets, or provider response bodies.

## Required PG17 synthetic acceptance tests

Build these against a disposable PostgreSQL 17 fixture, not the live Supabase project:

1. **Concurrent boundary:** with a limit of 10, launch at least 50 independent transactions simultaneously; exactly 10 admissions succeed and the counter is exactly 10.
2. **Multi-dimensional atomicity:** when request-rate passes but byte/cost quota fails, no request-rate counter is incremented.
3. **Cross-instance simulation:** two independent connection pools share the same fixture and cannot exceed the same user limit.
4. **Idempotency:** repeat the same request ID concurrently; exactly one reservation is created and returned consistently.
5. **Reservation settlement:** partial use releases the unused amount; actual usage above estimate is either charged within a configured overage rule or rejected/flagged without corrupting counters.
6. **Expiry/recovery:** abandoned reservations expire and are reconciled once; duplicate cleanup is harmless.
7. **Isolation:** one user cannot consume, inspect or release another user's quota by changing an input identifier.
8. **Policy validation:** unknown policy, negative units, zero units, huge units and malformed keys are rejected.
9. **Deadlock resistance:** concurrent multi-key requests in opposite input order complete without deadlock because the implementation sorts lock keys.
10. **Fail-closed contract:** simulated database outage denies protected operations; no local in-memory fallback is used.

Tests must verify transaction rollback and actual concurrent connections, not just sequential unit tests.

## Existing implementation reconciliation checklist

Before implementation, inspect the exact canonical branch and live read-only metadata to answer:

- Where are the historical rate-limit migration files now, and are they actually included in the canonical branch?
- Do the two described RPCs exist in the target project, with exact argument types, return values, grants, owner, `search_path`, and backing table constraints?
- Which API routes currently call them, if any?
- Are counters per-user, per-IP, per-process, or per-instance?
- Do they use atomic conditional upserts, or read-then-write logic vulnerable to races?
- Are AI quotas checked before provider invocation, and are estimated reservations settled?
- Can the current usage telemetry write fail without allowing an otherwise over-quota request?

Do not infer production behavior from filenames or synthetic tests. Do not use the mirror project.

## Explicit non-actions

This branch does not add a migration, modify existing RPCs, change RLS/grants, touch production rows, change Render configuration, deploy a worker, call an AI provider, or spend credits. The next code change should be a disposable PG17 fixture plus concurrency tests after the current RPC definitions and route call sites have been reconciled.


## Reconciliation results — 2026-12-03

The checklist above was executed against the canonical integration branch and the confirmed target Supabase project using read-only inspection.

### Repository findings

- The canonical branch contains 11 SQL files under `supabase/migrations`, with a duplicate `0005` prefix. The latest migration is `0011_allow_direct_message_notifications.sql`.
- There are **no** `0011_message_rate_limits.sql` or `0012_ai_rate_limits.sql` files in the canonical migration directory. The repository-only security audit dated 2026-11-25 refers to a different/unreconciled migration set; it is not evidence that these rate-limit migrations are present in the canonical branch.
- `backend/app/services/messaging_service.py::send_message` performs a PostgREST count-style read of the sender's messages in the last minute (limit 21), then separately inserts a message. The check and insert are not atomic. Concurrent requests can all pass the check before any insert commits. It is also a per-user one-minute count only; it is not a cross-endpoint, byte, cost, or concurrency quota.
- `backend/app/main.py::chat` and `create_prompt` call the provider first and write usage telemetry afterward. There is no admission/reservation call before `ask_ai`.
- `backend/app/services/usage_service.py::record_ai_usage` is explicitly best-effort: errors are logged and swallowed. It is therefore not an enforcement or billing ledger boundary.
- The media upload service enforces a 50 MiB hard file cap and validates file signatures, but there is no shared per-user upload-rate or daily-byte reservation in the inspected route/service.

### Target Supabase read-only findings

- The target project currently has `public.ai_usage` and `public.kati_realtime_voice_usage` among matching usage/rate/quota table names.
- The target project has **no** `public.consume_message_rate_limit` or `public.consume_ai_rate_limit` functions.
- No public table matching `%rate%` or `%quota%` was found.
- These results are from read-only catalog queries against the confirmed target project. No mirror project was queried.

### Updated risk assessment

1. **AI cost admission is absent in the inspected request path.** A burst of authenticated chat/prompt calls can reach the provider before telemetry is attempted. Current per-provider limits are not a substitute for per-user platform budgets.
2. **Direct-message throttling is race-prone.** The sequential read-then-insert check can be bypassed by concurrent requests and should be replaced by a database-atomic admission check in the same transactional boundary as message creation, or by a strictly atomic shared counter called before insertion.
3. **Upload size ceiling is not an account quota.** The per-object body cap prevents a single oversized upload but does not cap aggregate daily bytes or concurrent uploads.

### Implementation sequencing update

- First implementation target: disposable PostgreSQL 17 fixture for a generic atomic fixed-window counter and reservation ledger, including independent connection pools and concurrent boundary tests.
- Then integrate message admission using a database transaction/RPC that owns the count and insert boundary; avoid a separate "check then insert" network roundtrip.
- Integrate AI admission before `ask_ai`, with an idempotent reservation ID, conservative estimated units, and post-provider settlement. If admission storage is unavailable, expensive AI calls must fail closed.
- Add upload byte reservations before streaming and settle using actual streamed bytes.
- Only after synthetic tests and a reviewed migration baseline should a forward migration be proposed for isolated staging.

No runtime code, SQL migration, live data, RLS/grants, Storage, Render configuration, or provider usage was changed during this reconciliation.
