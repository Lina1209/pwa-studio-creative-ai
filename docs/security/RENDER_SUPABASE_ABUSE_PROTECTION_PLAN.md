# Render + Supabase abuse and DDoS protection plan

Status: architecture plan only. No Render settings, DNS, Supabase Auth settings, database objects, secrets, or production traffic rules are changed by this document.

## 1. Verified current state

Repository and deployment configuration inspected on 2026-11-30:

- The API is a FastAPI application in a Docker Web Service.
- `render.yaml` declares a service named `pwa-studio-creative-ai-api`, while the previously identified live service is named `pwa-studio-creative-ai`. Treat this as configuration drift. Do not apply the Blueprint or rename/recreate a service until the live Render service and its linked repository settings are reconciled.
- The Blueprint's CORS allowlist contains the GitHub Pages frontend origin. CORS is a browser-origin policy, **not** an anti-bot, authentication, or DDoS control.
- A read-only Render account inspection confirmed the live production service: `pwa-studio-creative-ai`, ID `srv-dc003cuc6qcc73ap4tsg`, branch `main`, Frankfurt, Free plan, one instance, public hostname `pwa-studio-creative-ai.onrender.com`, and public IP allowlist `0.0.0.0/0`. The Render service listing did not show a custom domain. The public `onrender.com` subdomain is enabled.
- The same Render workspace also contains separate test/preview services. They must not be confused with the production service or changed as part of this plan.
- The application currently installs `UploadBodyLimitMiddleware` only for the media upload route. It enforces a bounded upload body; it is not a general API rate limiter.
- FastAPI routes use verified Supabase bearer tokens for protected actions. The backend does not implement the user's password sign-in form; Supabase Auth is the identity provider boundary.
- AI chat and prompt-generation routes call the configured AI provider and record usage, but the inspected route file does not show per-user admission quotas, a shared request limiter, or a global AI concurrency gate.
- The existing upload limit is 50 MiB for the file plus bounded multipart overhead. This is a useful resource guard, not protection against request floods.
- Render documents automatic network/edge DDoS protection for public Web Services. That does not replace application-level controls for credential stuffing, repeated API calls, spam, or expensive authenticated operations.
- Render Free Web Services are single-instance and spin down after inactivity. Per-process counters would reset on restart and would not be safe if the service later scales to multiple instances.

## 2. Recommended protection layers

### Layer A — Render edge (already provided)

Keep the existing Render edge DDoS protection. Do not add another DNS proxy in front of the `onrender.com` hostname as a shortcut.

If a custom domain is introduced later:
1. Add and verify it through the Render service settings.
2. Decide deliberately whether DNS is managed by Cloudflare or another provider.
3. Verify Render's documented custom-domain requirements and test TLS, redirects, health checks, and the direct `onrender.com` hostname.
4. Do not claim that a separate Cloudflare WAF protects the API until traffic is demonstrably routed through it and the origin bypass path is addressed. Render's built-in protection remains active regardless.

A custom domain is not required to benefit from Render's built-in DDoS protection.

### Layer B — API rate limiting (not implemented yet)

Add a reusable FastAPI/ASGI rate-limit layer with a shared counter store. Do not use an in-memory dictionary as the production source of truth.

Use distinct buckets and conservative initial thresholds, calibrated with staging telemetry:
- Public health/read-only endpoints: generous IP-based limits.
- Authentication-sensitive API routes: strict burst limits and progressive delays. Password verification and account recovery are governed at the Supabase Auth boundary, not by pretending the FastAPI bearer-token middleware is a login endpoint.
- Authenticated community actions: per-account limits for comments, replies, likes, follows, reports, and direct messages; combine account identity with IP/network risk signals.
- AI routes: per-account quota, global concurrency ceiling, bounded queue admission, idempotency, and a provider circuit breaker.
- Media upload/download: per-account and per-IP limits, concurrent upload cap, existing body limit, storage quota, and egress monitoring.
- Admin routes: very low rate limits, strong authentication, audit logging, and no public caching.

Requirements:
- Derive account keys only from verified JWT claims; never trust a client-supplied user ID.
- Treat forwarded IP headers as trusted only when supplied by the known Render proxy chain; reject spoofed values and document the exact trusted-proxy parsing rule.
- Return HTTP 429 with a bounded `Retry-After` value.
- Set request, upstream, and database timeouts; cap concurrency and apply backpressure.
- Decide explicitly whether limiter-store failure is fail-closed for expensive/mutating routes and fail-safe for low-risk health checks.
- Do not make every request perform an unbounded Supabase query just to count requests.

### Layer C — Supabase Auth and account takeover protection

Review the live Auth settings before changing them:
- Enable the available CAPTCHA/bot protection for sign-up and recovery flows where compatible with the app.
- Review configured Auth rate limits for sign-up, OTP/email/SMS delivery, token verification, and password recovery.
- Keep MFA as a planned account-security feature; do not assume it is already enabled.
- Ensure recovery messages do not reveal whether an email/account exists.
- Alert on unusual failed sign-in and recovery patterns where the available logs support it.
- Never place the service-role key in the browser. Keep authorization decisions out of user-editable metadata.

These are configuration review items, not instructions to change the live Supabase project without a separately approved change plan.

### Layer D — Community anti-spam and comment integrity

When gallery comments are implemented:
- Enforce comment length, request size, per-account cooldown, burst and daily limits on the server.
- Add duplicate/repetitive-message detection and a moderation state before broad visibility where risk is elevated.
- Support report, hide, delete-own-comment, block-user, and admin moderation actions.
- Allow creators to disable comments per published asset.
- Prevent like/follow/comment counter inflation with unique constraints and idempotent actions.
- Use graduated responses: slow down, challenge, temporary restriction, then review. Do not automatically ban people solely for high activity or shared IP addresses.
- Do not expose hidden/quarantined comments in public gallery APIs or cached pages.

### Layer E — Cost and dependency protection

- Put per-user and global budgets around DeepSeek/other provider calls; enforce them before contacting a paid provider.
- Bound prompt size, history length, media duration/size, and concurrent generation.
- Queue expensive work; do not synchronously fan out unbounded provider calls from a request.
- Use circuit breakers and bounded retries to prevent retry storms.
- Monitor storage growth, downloads/egress, database connections, and provider spend. Configure alerts and hard limits where the provider supports them.

## 3. Implementation sequence

1. Reconcile Render service identity and Blueprint drift read-only; do not apply `render.yaml` until the mismatch is resolved.
2. Add tests and a shared rate-limiter abstraction in a feature branch. First choose the shared store based on actual plan, cost, latency, and availability; no paid add-on is assumed.
3. Add route-specific limits for AI, media, community mutations, and admin actions.
4. Review Supabase Auth settings in a separate read-only pass, then propose exact setting changes for approval.
5. Implement gallery comments with server-side cooldowns, idempotent likes, report/block tools, and creator controls.
6. Add dashboards/alerts and an incident runbook. Validate in staging with controlled load tests only.
7. Only after successful staging tests and explicit approval consider production configuration, database changes, paid resources, or deployment.

## 4. Release gates

Do not mark protection as active until all relevant checks pass:
- Rate limits work across restarts and multiple instances using the shared store.
- Spoofed `X-Forwarded-For` values cannot evade or poison client identity.
- Legitimate creators behind shared mobile/carrier NAT are not broadly blocked.
- AI spend and concurrency limits are enforced before provider calls.
- Upload, comment, like, follow, and message bursts are bounded.
- Limiter outage behavior is tested.
- Supabase Auth controls are reviewed and tested without exposing account existence.
- Monitoring and incident response are documented.
- A staging load test confirms API, database, and storage backpressure.
- The Render service identity/Blueprint mismatch is resolved without accidentally creating or changing a different service.

## 5. Explicitly not done

This plan does not add active rate limiting, CAPTCHA, MFA, WAF rules, a custom domain, Redis/Key Value, Supabase Auth changes, SQL migrations, monitoring alerts, or deployment. Render's platform-level DDoS protection is provided by Render; application-level abuse protection remains to be implemented and verified.
