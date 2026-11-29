# Kati guest chat — setup and verification

This change adds an anonymous Supabase Auth session for visitors who want to talk to Kati without creating a permanent account.

## What the code does

- Uses Supabase Anonymous Sign-Ins in a separate browser client; it does not replace or modify a signed-in user's normal session.
- Sends the anonymous access token to the existing authenticated `POST /api/chat` endpoint. The backend validates it through the same Supabase JWT/JWKS verification used for normal accounts.
- Keeps guest conversation context in memory in the current tab only. It is not written to the signed-in user's conversation history and disappears when the tab is closed or refreshed.
- Reserves each guest request through a server-only Supabase RPC before calling the AI provider. The initial quota is 10 messages per guest identity per rolling hour.
- Does not expose service-role keys or provider keys in frontend code.

## Required Supabase setup

1. In Supabase Dashboard, open **Authentication → Providers**.
2. Enable **Anonymous Sign-Ins** for the project.
3. Open **SQL Editor** and run `supabase/migrations/0014_guest_chat_rate_limits.sql`.
4. In **Authentication → Rate Limits**, keep anonymous sign-in protections enabled; configure CAPTCHA/Turnstile if available to reduce automated creation of throwaway guest identities.
5. Confirm the backend deployment has its existing server-side `SUPABASE_URL` and `SUPABASE_SERVICE_ROLE_KEY` environment variables. Never add the service-role key to `supabase-config.js` or browser code.
6. Redeploy the backend after the code change. The static frontend is not deployed automatically by this pull request.

If Anonymous Sign-Ins are disabled, the Kati guest button displays a setup message. If the migration or server-side quota credentials are missing, the backend fails closed with HTTP 503 instead of calling a paid AI provider without quota protection.

## Acceptance checks

- A visitor can start a guest conversation without entering an email or password.
- A guest can send a message and receive a Kati response from the configured AI provider.
- Refreshing/closing the tab discards the guest session and its local conversation context.
- A signed-in user's existing conversation history remains unchanged.
- A guest cannot read another user's assistant conversations or messages.
- The 11th guest message within the one-hour window is rejected with HTTP 429; the AI provider is not called for that rejected request.
- With the quota RPC unavailable, guest chat returns HTTP 503 and does not call the AI provider.
- Microphone and audio playback remain off unless the user explicitly starts them.

## Current scope

This is the first Kati access milestone, not the voice/avatar milestone. Voice capture, speech synthesis, lip sync, and 3D avatars remain separate integrations and must be connected and tested before being described as available.
