# Kati guest chat — safe rollout plan

Status: design/implementation gate. The studio already has a browser-local guest movie workspace with a 24-hour expiry and JSON export. This document covers the separate feature: talking to Kati without registering.

## Verified current behavior

- `app.js` sends `POST /api/chat` only after a signed-in Supabase session exists.
- The backend `get_current_user` dependency verifies Supabase JWTs and currently treats every valid Supabase identity as a normal creator unless it matches the configured owner.
- The guest movie workspace is local to the browser. It is not a guest AI chat and does not provide server-side retention.
- `record_ai_usage` writes usage telemetry only when the server-side Supabase URL and service-role key are configured.

## Required implementation before enabling guest AI

1. Enable Supabase Anonymous Sign-Ins in the project's Auth provider settings. Do not expose any service-role key in the browser.
2. Add a dedicated guest-token dependency that accepts only Supabase JWTs whose signed claims explicitly identify an anonymous user. Keep the normal `get_current_user` dependency rejecting anonymous identities so guest sessions cannot access community, profile, moderation, generation-job, or account endpoints.
3. Add a separate `POST /api/guest/chat` route. It must apply the same content-safety checks and Kati system instructions as registered chat, but must not create account history or access registered-user data.
4. Add a persistent, atomic server-side guest quota (for example, a Supabase SQL function/table keyed by the anonymous auth user UUID). Do not rely on browser counters, localStorage, or a process-local Python dictionary: these are trivial to reset or bypass and fail across multiple API workers.
5. Record guest AI usage without storing message text or replies. Enforce a per-session request limit and a daily global budget before calling the AI provider. Fail closed if the quota service is unavailable.
6. In the browser, start an anonymous session only after the visitor explicitly presses “Познакомиться с Кати”. Keep guest conversation history in memory/sessionStorage only, label it temporary, and clear it on explicit “Завершить гостевой разговор” and sign-out. Do not silently convert a guest session into a registered account.
7. Add tests for anonymous-vs-registered route access, quota exhaustion, quota-service outage, content safety, session switching, and ensuring guest messages never appear in another user's history.

## Launch policy

Guest chat must remain unavailable until the anonymous-auth setting and persistent quota migration are both deployed and verified. A valid anonymous JWT alone is not a usage limit. The public UI must explain that guest conversations are temporary and may be lost when the browser session ends.

Suggested initial limits for owner review: 10 guest messages per rolling hour, 30 per day per anonymous identity, and a configurable global daily spend ceiling. These are proposed defaults, not active limits.
