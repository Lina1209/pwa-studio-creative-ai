# Edge CDN, WAF, and bot protection rollout

**Status:** preparation only. No DNS, Cloudflare zone, Render custom domain, or production setting was changed.

## Why this is not enabled yet

The current API origin is the Render-managed hostname:

`https://pwa-studio-creative-ai.onrender.com`

A managed Render hostname is not itself a customer-controlled Cloudflare zone. Cloudflare's reverse-proxy WAF cannot simply be switched on for that hostname. The owner must first have a domain and a Cloudflare zone, then attach a dedicated API hostname to the Render service. Do not change the frontend API URL until the custom hostname is active and TLS is valid.

The current frontend origin in `render.yaml` is `https://lina1209.github.io`. Preserve it in the backend CORS allowlist unless the frontend origin is intentionally changed.

## Required rollout sequence

1. Choose a domain controlled by the project owner and add it to Cloudflare.
2. In Render, add a custom domain such as `api.<owned-domain>` to the existing `pwa-studio-creative-ai` web service. Follow Render's exact DNS target and verification instructions; do not guess a CNAME target.
3. Create the DNS record Cloudflare/Render require. Keep proxying disabled until Render verifies the hostname and issues a valid certificate. Then enable Cloudflare proxying (orange cloud) and verify HTTPS end to end.
4. Update the frontend's API base URL to the new API hostname in a separate reviewed commit. Keep the old Render URL as a temporary rollback target, not as a public fallback in application code.
5. Confirm the Render CORS allowlist still contains only the exact production frontend origin. Never use wildcard origins with credentials.
6. Enable Cloudflare managed WAF rules in log/simulate mode first. Review false positives, then move to block mode.
7. Enable bot protections and rate limiting gradually. Start with anonymous analytics and clearly abusive request patterns; do not apply a low blanket IP limit to all authenticated API traffic because schools, workplaces, and mobile carriers share public IP addresses.
8. Verify health, sign-in, AI Companion, pricing quote, job status, wallet, and admin endpoints through the new hostname. Confirm the old direct origin is either intentionally retained for rollback or restricted according to the selected architecture.
9. Record the zone, hostname, rule IDs, thresholds, owner, and rollback procedure in the operator's private deployment record. Never commit API tokens or DNS credentials.

## Suggested initial edge policy (review before enabling)

- Managed WAF rules: enabled; begin in log mode and inspect events before blocking.
- Bot mitigation: begin with the provider's managed detection/challenge mode; avoid blanket challenges on API requests that must return JSON to the PWA.
- `POST /api/analytics/visit`: apply a conservative per-IP rate limit at the edge as a second layer. The database's visitor-token and event-ID controls remain authoritative.
- `POST /api/chat`, `/api/prompts`, `/api/movie/*`, and `/api/scenes/*/image-jobs`: do not replace the existing authenticated database-backed admission, concurrency, and provider-cost controls with IP-only limits. Add only a generous edge burst ceiling after observing legitimate traffic.
- `/api/admin/*` and `/api/finance/*`: keep authentication and server-side authorization mandatory. An edge challenge is supplementary and must not be treated as authorization.
- `GET /api/health`: keep available for Render health checks and uptime monitoring; exclude it from aggressive bot challenges.

Exact thresholds and available rule features depend on the Cloudflare plan and observed traffic. Set thresholds only after reviewing legitimate request volume; do not invent a fixed production budget or block rate.

## Verification checklist

- [ ] Render confirms the custom API hostname and certificate.
- [ ] Cloudflare proxy is active and the origin is not accidentally exposed through a second unprotected hostname.
- [ ] Browser requests from the exact frontend origin pass CORS.
- [ ] Invalid CORS origins are rejected.
- [ ] WAF logs show expected PWA requests without false positives.
- [ ] Analytics abuse is throttled at both edge and database layers.
- [ ] Authenticated AI admission and global/provider cost ceilings still reject excess work.
- [ ] Admin and finance endpoints still require valid server-verified identity and permissions.
- [ ] Render health checks continue to pass.
- [ ] Rollback to the previous API origin is documented and tested.

## Current boundary

This document does not activate a WAF, alter DNS, configure Render, change frontend routing, or deploy anything. Those steps require the project owner's domain/zone and explicit production change window. Until then, the existing backend/database controls remain the active protection layers.
