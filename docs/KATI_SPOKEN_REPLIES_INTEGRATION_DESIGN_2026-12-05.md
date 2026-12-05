# Kati spoken replies: integration design and safety gates

Date: 2026-12-05  
Status: design only; no runtime changes.

## 1. Current verified architecture

- `POST /api/chat` returns `ChatResponse(reply, provider, model)`; it is text-only.
- The chat handler uses the configured chat provider through `ask_ai`, records chat usage, and returns the text reply.
- The existing browser voice controls use `SpeechSynthesisUtterance` and device-installed voices. The local auto-read checkbox is opt-in and is persisted in local storage.
- The paid Gemini speech pipeline already exists:
  - `POST /api/generation/speech/estimate`
  - `POST /api/generation/speech`
  - quote ID is recalculated server-side before generation;
  - generation requires `confirm_provider_charge=true`;
  - generated WAV is stored in private `studio-media`, registered in `media_assets`, and linked to a generation job.
- PR #185 stores a voice profile in `kati_voice_settings` with an owner-only GET/PUT route. The profile is not currently consumed by `/api/chat`.
- The existing chat renderer creates an assistant bubble with a copy button; it does not retain a message-level audio action or audio player.
- Guest chat supports temporary text conversation and must remain free of paid TTS calls.

## 2. Key product distinction

There are two separate voice paths and they must remain clearly labelled:

1. **Free device voice** — browser/device speech synthesis. It can optionally read each reply aloud after the user enables the checkbox. It does not call Gemini and does not use the cloud voice profile.
2. **Cloud Gemini voice** — provider-generated WAV. It may incur a charge and must never run automatically after a chat reply.

The saved cloud profile in PR #185 is owner-only today. Do not silently expose it to creators or guests by weakening RLS or removing `require_admin`.

## 3. Recommended first implementation: explicit per-reply audition

Add a separate action to each assistant reply, visible only to the authenticated studio owner while the current owner-only voice profile is in use:

- Button label: `Озвучить голосом Gemini`.
- Clicking it prepares the exact assistant reply text (bounded to the existing speech endpoint limit), reads the owner's saved voice ID/language/style, requests a speech estimate, and displays the estimated USD range, duration, model, and pricing notice.
- No provider call occurs at this stage.
- A second explicit confirmation button is required before calling the existing speech generation endpoint with the returned quote ID and `confirm_provider_charge=true`.
- On success, show an inline audio player using the returned signed URL. Do not auto-play.
- The audio URL is short-lived; if it expires, require a fresh user-initiated generation and a new quote.
- If estimate or generation fails, keep the original text reply intact and show a local error next to the audio controls.
- Never generate speech for guest conversations, never auto-generate after `/api/chat`, and never charge through the existing free device-voice auto-read checkbox.

This is an explicit owner audition workflow, not yet a general paid feature for all studio users.

## 4. Required design decision before offering cloud voice to all creators

The current table is keyed by the owner account and protected by owner-only access. A creator's request must not be allowed to read or write that owner-only endpoint.

If the product later wants one studio-wide Kati voice for every creator, introduce a deliberate public-to-authenticated, read-only voice-profile contract:

- owner-only write endpoint;
- authenticated read-only endpoint that returns only allow-listed non-secret voice fields;
- explicit studio-level configuration ownership (not arbitrary lookup of another user's row);
- RLS/service-role access review and tests;
- guest policy and quota/cost policy defined separately.

Do not change `kati_voice_settings` RLS to make it broadly readable as a shortcut.

## 5. Security, privacy and cost requirements

- Re-check the current authenticated user and auth-context version before and after each asynchronous operation; discard results after account switching.
- Send only the reply text and allow-listed voice fields to the speech API. Never send chat history or unrelated conversation content.
- Keep provider credentials server-side.
- Use the existing content-safety checks and existing speech quote/generation endpoints.
- Do not create a second TTS billing implementation or estimate price in the browser.
- Keep `confirm_provider_charge` false until the user explicitly confirms the displayed estimate.
- Do not automatically retry an ambiguous provider submission. Preserve the existing reconciliation behavior.
- Do not auto-play generated audio. Require a deliberate play action.
- Bound text length and provide a clear truncation notice if a reply exceeds the speech endpoint limit.
- Keep the device-local voice checkbox independent and clearly label it as local/browser speech.

## 6. Required tests before implementation is considered complete

### Backend
- Chat endpoint remains text-only and makes no TTS provider call.
- Speech estimate does not call the provider.
- Speech generation rejects missing explicit charge confirmation.
- Owner voice settings cannot be read by non-owner through the admin route.
- Any future authenticated studio-profile read returns only allow-listed voice fields.
- Guest chat cannot trigger speech generation.
- Speech provider uncertainty remains non-retriable automatically.

### Frontend
- Assistant reply action appears only for the eligible signed-in owner.
- Clicking the action requests an estimate only; no generation request is sent.
- No audio generation occurs until the second explicit confirmation.
- Cancel/close leaves the chat message unchanged and incurs no generation call.
- Successful generation renders a non-autoplaying inline player.
- Account switch during estimate/generation prevents stale profile/audio from being attached to the new account.
- Guest messages never expose the paid cloud action.
- Existing device voice controls continue to work independently.
- Long replies are bounded with an explicit notice.

### CI and integration
- Frontend syntax and DOM-level tests.
- Backend unit tests with mocked Gemini and mocked Supabase.
- Disposable PostgreSQL migration/RLS tests if schema changes are introduced.
- Browser E2E for owner, creator, guest, cancellation, account switch, and playback.
- No live Gemini calls in CI.

## 7. Not included in this phase

- Microphone capture or speech recognition.
- Full-duplex / streaming real-time conversation.
- HeyGen LiveAvatar or ElevenLabs integration.
- Voice cloning.
- Automatic paid speech generation on every chat turn.
- Production migration, merge, or deployment.

## 8. Acceptance boundary

This design is complete only when the user can distinguish free device speech from paid Gemini speech, see a cost estimate before generation, explicitly confirm the charge, and play the resulting audio without automatic playback. The microphone remains off and disconnected until a separate, permission-gated implementation is reviewed.
