# Kati test voice audit — 2026-12-03

## Scope

Read-only inspection of the Render test service `pwa-studio-kati-test`, its deployed Git branch, backend voice routes, frontend WebRTC flow, quota migration, and available runtime logs. No environment-variable values, provider keys, access tokens, microphone audio, or production resources were read or changed.

## Test service and deployed code

- Render service: `pwa-studio-kati-test`
- URL: `https://pwa-studio-kati-test.onrender.com`
- Service branch: `feature/unified-generation-foundation`
- Latest listed live deploy: 2026-11-29 19:56 UTC
- Deployed commit: `c3c3a72688c84a6d34df43b60ac57446e3f528eb`
- Related PR: #24, open, targeting `main`; not merged.
- The service is configured for automatic deploys on commits to its feature branch. Do not push to that branch for a source-only fix unless a test deployment is intended.

This is a separate experimental test deployment, not the canonical integration branch and not the production service.

## What is present in the deployed feature branch

- `GET /api/voice/capabilities`: checks the opt-in flag, OpenAI API key presence, Supabase URL/service-role key presence, and reachability of the private quota table.
- `POST /api/voice/realtime-session`: authenticated WebRTC SDP exchange; checks user suspension, validates request type/size, atomically consumes a per-user quota via the service-only RPC, and requests an OpenAI Realtime call.
- `POST /api/voice/speech`: intentionally returns `503 voice_disabled`; there is no server-side TTS adapter.
- Frontend requests microphone permission only after the user presses the voice button and confirms the disclosure. It uses WebRTC and stops tracks when the session ends, the page is hidden, or navigation occurs.
- The temporary configured voice preset in source is `marin`; it is not the agreed final Russian voice identity for Kati.
- Lip-sync is explicitly false. The voice session transcript is displayed locally; it is not synchronized with the saved text-chat history.

## Runtime evidence

Render logs show:
- `GET /api/voice/capabilities` returned HTTP 200 on 2026-11-29.
- `POST /api/voice/realtime-session` returned HTTP 401 on 2026-11-29.
- `POST /api/chat` also returned HTTP 401 during the same test window.
- No later voice-route requests were present in the queried log window.

The HTTP 200 only proves that the capability route answered. Render request logs do not contain its JSON body, so they do not prove `realtime_enabled: true`. The 401 responses show that the observed session/chat requests did not carry an accepted user access token. No authenticated voice session, microphone capture, transcription, or spoken reply has been proven.

## Static issues found

1. **Cancellation can leave the frontend busy flag stuck.** In `stopKatiRealtime()`, the code increments the run ID and resets active state, but does not set `katiRealtimeBusy = false`. If a pending microphone permission/session setup is canceled by navigation, page hide, or the stop button, the old async flow's `finally` block skips cleanup because its run ID no longer matches. The busy flag may remain true and block a subsequent attempt. Fix this in a reviewed change and add a regression test before treating the flow as stable.
2. **No dedicated automated voice tests were found in this feature branch.** The existing Kati workflow checks JavaScript syntax, Python compilation, and basic screen elements; it does not assert the voice consent, cancellation, track-stop, quota, or session lifecycle behavior.
3. **Speech endpoint is a stub.** Do not present server TTS as connected or select a production Kati voice until a real adapter, response format, limits, and tests are implemented.
4. **Realtime configuration is not verified.** Secret values were intentionally not read. The public capabilities response body was not available through Render logs. Therefore the current OpenAI billing/key status and `realtime_enabled` value remain unverified.
5. **Quota consumption precedes upstream session creation.** A user quota slot is consumed before the OpenAI call is made. This is conservative against repeated attempts, but failed provider handshakes also consume a slot. Decide whether the intended policy is attempt-based or successful-session-based and document it before public launch.

## Security boundary

The quota migration in this feature branch creates a private RLS-enabled usage table, revokes direct access from `public`, `anon`, and `authenticated`, and grants the quota RPC only to `service_role`. The previously inspected canonical Supabase project already showed this table/RPC with service-only access. No migration was run during this audit.

Do not expose the service-role key, OpenAI key, access/refresh tokens, or user UUIDs to the browser, logs, PRs, or chat. Keep the realtime feature disabled until project-level provider spend caps and alerts, backend secret configuration, quota-store reachability, and authenticated end-to-end tests are confirmed.

## Readiness decision

**Status: experimental / not yet verified end to end.**

The test service has the necessary Realtime route code, but the available runtime evidence does not prove a successful authenticated call. The next engineering slice is to fix cancellation state, add focused frontend/backend tests, then run a short authenticated Android Chrome test with explicit microphone consent and confirmed provider budget. This audit does not authorize enabling paid voice, changing Render environment variables, deploying production, or merging PR #24/#88.
