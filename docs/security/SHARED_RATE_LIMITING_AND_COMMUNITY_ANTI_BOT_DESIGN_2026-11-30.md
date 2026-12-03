# Shared API abuse controls and community anti-bot design

Date: 2026-11-30  
Status: design-only proposal on a separate branch. No runtime code, dependency, database, Supabase Auth setting, Render service, secret, paid service, or production traffic rule was changed.

## 1. Why this is a separate change

The current FastAPI application has a bounded upload-body middleware for `POST /api/media/upload`, but no general shared request limiter or global concurrency gate was found in the inspected application. The backend requirements currently do not include Redis/Valkey or a rate-limiting package. Render Free is a single instance today, but process-local counters reset on restart and are not safe if the service later scales.

Do not implement a dictionary-based limiter and call it protection. Do not use ordinary Supabase table writes as a high-frequency counter: that adds database load to every request and can become the attack amplifier.

## 2. Store selection — decision required before code activation

The limiter needs an atomic shared primitive supporting increment-with-expiry, token bucket or sliding window, and a bounded concurrency lease. Candidate evaluation:

| Candidate | Advantages | Questions to resolve |
| --- | --- | --- |
| Render Key Value / managed Redis-compatible store | Same hosting ecosystem; shared across service instances; straightforward network path | Confirm current plan availability, price, region, persistence/eviction semantics, private networking, TLS/auth, and outage behavior for this exact Render workspace |
| External managed Redis-compatible provider | Independent scaling and mature atomic primitives | Confirm free/paid tier, regional latency, TLS, credentials rotation, limits, data retention and vendor dependency |
| PostgreSQL advisory/atomic RPC counter | No new vendor; can be transactionally consistent | Not preferred for hot-path per-request counting; DB connection pressure and write amplification; only consider for low-volume durable quotas, not burst protection |

**No candidate is selected or provisioned by this proposal.** Before implementation, compare real pricing and plan entitlements, choose Frankfurt/nearby region where possible, and obtain explicit approval for any paid resource or secret. Do not assume an existing Redis service or connection string exists.

## 3. Limiter architecture

Implement a small provider-neutral interface, for example:

- `consume(bucket, key, cost, window)` — atomic quota admission;
- `acquire_concurrency(bucket, key, lease_ttl)` — atomic bounded lease;
- `release_concurrency(lease)` — idempotent release;
- `health()` — bounded health probe that never exposes credentials.

Requirements:
- Atomic operations performed by the shared store, not read-then-write sequences.
- Fixed, bounded key lengths; no raw email, token, prompt, filename, or user-controlled arbitrary string in keys.
- Account key derived only from verified JWT subject. IP key derived only through a documented trusted-proxy chain. Never trust arbitrary `X-Forwarded-For` supplied by the client.
- Prefer account + network-risk dimensions rather than a single IP ban. Mobile carrier NAT and shared household networks must not punish unrelated users.
- Include a small global service bucket and route-specific buckets.
- Return HTTP 429 and a short bounded `Retry-After`; do not disclose internal store errors.
- All request and store operations have strict timeouts.
- Metrics contain bucket names and outcome labels, never bearer tokens or raw personal data.
- Exempt only health/readiness probes from user quotas; they still need edge-level abuse controls.
- Store failure policy is route-specific: fail closed for expensive AI, upload, and community mutations; fail safe only for minimal health checks and carefully selected low-risk reads. Never silently bypass limits for all routes.

Suggested ASGI/FastAPI integration order:
1. request size and method/path validation;
2. trusted client-network extraction;
3. authentication dependency resolves verified user for account buckets;
4. route-specific admission check before expensive work or Storage/provider I/O;
5. bounded concurrency lease around streaming/expensive operations;
6. release lease in `finally`, with TTL recovery if process dies.

Avoid a generic middleware that tries to infer authenticated identity before FastAPI auth has verified the JWT. Use explicit dependencies/decorators at route boundaries or a tested request context populated only after authentication.

## 4. Route classes and staging starting points

These values are **staging hypotheses only**, not production settings. Calibrate with real legitimate usage before rollout.

| Route class | Key dimensions | Staging starting point | Extra guard |
| --- | --- | --- | --- |
| `GET /api/health` | network / edge | edge-level protection; no account bucket | tiny response, no DB/provider call |
| `POST /api/chat`, `POST /api/prompts` | verified account + network + global | 5 starts/minute/account, 20/hour/account | max prompt/history size, global AI concurrency, cost/credit admission before provider call, idempotency, circuit breaker |
| `POST /api/media/upload` | verified account + network | 3 starts/10 minutes/account; daily byte budget to be product-defined | existing 50 MiB file / 51 MiB request cap, 1 active upload/account, global upload cap |
| `POST /api/media/{id}/download` | verified account + network | 20 starts/10 minutes/account | per-account and global active stream cap, total egress budget, maximum stored object size |
| community message/comment/report mutations | verified account + network | 5 writes/minute/account; per-action daily caps | duplicate detection, length bounds, idempotency, moderation |
| like/follow toggles | verified account + target object | 30 actions/minute/account | unique DB constraints and idempotent upsert/delete |
| admin mutations | verified admin + network | 5 writes/minute/admin | MFA when available, audit log, re-authentication for sensitive actions |

Do not apply these numbers blindly. The final thresholds must be measured in staging and reviewed against legitimate mobile use.

## 5. Gallery comment and bot-spam controls

When gallery comments/replies are built:

1. Server validates authentication, publication visibility, per-asset comments-enabled setting, account suspension, block relationships, and target ownership.
2. Enforce strict maximum body length, request bytes, nesting depth, and bounded attachment count/type/size.
3. Apply per-account cooldown, burst and daily quotas; combine with network risk but do not globally block a shared IP.
4. Normalize text for duplicate/repetition checks (Unicode normalization, whitespace folding, case folding); compare recent messages within a bounded time window. Do not silently rewrite user text.
5. Add moderation states such as `pending`, `visible`, `hidden`, `rejected`; public gallery endpoints return only visible comments.
6. Escalate progressively: gentle cooldown → challenge where available → temporary write restriction → human review. Never permanent-ban solely because of high activity or shared IP.
7. Support report, block, delete-own-comment, admin hide/remove, appeal, and creator disable-comments controls.
8. Likes/follows/comments must use database uniqueness/idempotency so retries and bots cannot inflate counters.
9. Record moderation decisions and admin actions in an audit trail. Keep user-visible explanations generic and do not reveal anti-abuse thresholds.
10. Do not treat a new account, VPN, shared IP, or high activity alone as proof of abuse.

## 6. Account takeover and sign-up bot protections

Supabase Auth is the identity boundary; FastAPI's bearer-token endpoints are not the password-login endpoint. Review the actual project's Auth configuration separately before changing it.

Checklist:
- CAPTCHA/bot protection for signup and recovery where supported and compatible;
- Auth provider rate limits for password/OTP/email/SMS/recovery flows;
- generic recovery responses that do not reveal whether an account exists;
- MFA enrollment and recovery strategy;
- new-device/session alerts where reliable signals exist;
- revoke-all-sessions workflow and safe account recovery;
- monitor unusual failed login, signup, OTP and recovery patterns;
- never put service-role credentials or admin authority in browser metadata.

Do not enable CAPTCHA/MFA or change Auth settings as part of this code proposal. Those are separate reviewed configuration changes.

## 7. Observability and incident response

Collect aggregate metrics:
- request counts and 429/401/403/5xx by route class;
- p50/p95 latency, active streams, in-flight uploads, queue depth;
- limiter-store latency/errors and fail-closed decisions;
- upload/download bytes and storage egress;
- AI requests, provider concurrency, credits/cost and circuit-breaker events;
- repeated-comment detections, moderation queue size, account restrictions.

Never log access tokens, passwords, OTP codes, full prompts, raw media, signed URLs, or private object paths. Keep an incident playbook: identify affected route, preserve minimal evidence, tighten only the affected bucket, protect legitimate shared-NAT users, notify users when account access is affected, and document rollback.

## 8. Required tests before calling protection active

- Atomic increments under concurrency; exact boundary and expiry behavior.
- Two independent API processes share the same quotas.
- Restart one process during active traffic; counters and leases remain correct.
- Limiter outage follows the route-specific policy and has bounded timeout.
- Spoofed `X-Forwarded-For` cannot evade or poison the key.
- IPv4/IPv6 parsing, missing proxy headers, malformed header chains.
- Two legitimate accounts behind the same mobile carrier NAT do not share an account quota.
- User-supplied account IDs cannot influence limiter keys.
- Concurrency lease releases on success, exception, cancellation, and client disconnect; TTL recovers crashed workers.
- 429 includes bounded `Retry-After`; no sensitive store detail leaks.
- AI quota is checked before any paid provider call; concurrent requests cannot overspend.
- Upload body cap and per-account byte cap both apply.
- Comment duplicates, rapid replies, retries, Unicode tricks, and idempotent likes are tested.
- No private authenticated response is CDN-cached.

## 9. Delivery plan

1. Confirm the selected shared-store provider, exact plan, region, price and credentials model. Obtain approval before provisioning anything paid or changing secrets.
2. Implement the provider adapter and deterministic fake-store tests in a dedicated branch.
3. Add route-specific limits first to AI and media, then community and admin.
4. Add metrics and alert thresholds.
5. Implement comment anti-spam only with the gallery comment schema/API, not as a disconnected client-only filter.
6. Run multi-process staging tests and controlled load tests against disposable data.
7. Present evidence and exact production change list for approval.

## 10. Explicitly not active

This document does not install a rate-limiting dependency, create a Redis/Key Value instance, change Render, change Supabase Auth, add CAPTCHA/MFA, alter database policies, activate comment filtering, or deploy code. No application-level DDoS/bot protection is claimed active by this design.
