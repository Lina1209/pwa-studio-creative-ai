# Kati voice provider contract

Status: API contract scaffold added; no external voice provider is enabled.

## Purpose and boundaries

Kati has two different audio needs:

1. **Interactive reply speech** — convert one assistant reply to audio with low latency, initiated by the user's explicit playback action or an explicitly enabled voice-conversation session.
2. **Studio speech generation** — create a reusable narration/voice asset for a scene, script, or video. This is a billable generation job and must use the existing confirmation-and-job workflow.

Do not route every short conversational reply through the durable `generation_jobs` queue: that workflow is designed for confirmed creative jobs, not low-latency playback. Do not pretend that browser `speechSynthesis` is a neural provider. Browser speech remains the fallback until a server provider is configured and tested.

## Proposed interactive API

### `GET /api/voice/capabilities`

Authenticated or public according to the final guest-session policy. Returns only safe capability metadata; it must never reveal provider keys, account IDs, internal endpoints, raw environment values, or vendor error messages.

Example response:

```json
{
  "enabled": false,
  "mode": "browser_fallback",
  "locale": "ru-RU",
  "formats": [],
  "streaming": false,
  "lip_sync": false,
  "max_text_characters": 4000
}
```

When a server provider is configured, report only verified capabilities (supported locales, formats, streaming, and whether timestamp/viseme metadata is actually returned). Do not advertise voices or features that have not been tested.

### `POST /api/voice/speech`

Request:

```json
{
  "text": "Короткий ответ Кати",
  "locale": "ru-RU",
  "voice": "default",
  "rate": 1.0,
  "format": "audio/mpeg"
}
```

Validation:
- Require a non-empty, trimmed text value; hard maximum 4,000 Unicode characters for interactive replies.
- Allow only configured locales, voice aliases, playback rates (0.75–1.25), and output formats.
- The client sends a stable alias such as `default`, never a vendor-specific voice ID unless the server maps it from an allowlist.
- Reject unsupported settings with a safe 422 response. Enforce per-user and per-IP rate limits and usage budgets.
- Apply the same content-safety policy used for assistant replies before provider submission.
- Require a valid user session or a short-lived, server-issued guest session token. Never trust a user ID supplied in the request body.
- No microphone capture, voice recording, or voice cloning is part of this endpoint.

Success: return audio bytes with a verified `Content-Type`, `Cache-Control: no-store`, and a request/correlation ID. If streaming is supported by the chosen provider, stream bytes without buffering the entire response. If it is not supported, return a normal audio response and report `streaming: false` in capabilities. Do not return a provider URL that exposes credentials or private storage.

Safe failures: use stable error codes such as `voice_disabled`, `voice_rate_limited`, `voice_text_too_long`, `voice_provider_unavailable`, and `voice_generation_failed`. Log correlation IDs and operational metadata only; never log API keys, full audio payloads, or unnecessary conversation text.

## Studio narration jobs

For reusable narration, use the existing `POST /api/generation/jobs` workflow with `kind: "speech"`. The user must see the configured provider, supported output settings, any trustworthy estimate, and explicitly confirm before a billable call. The current foundation only records and confirms jobs; it does not execute them. A worker and a real provider adapter are still required.

The future speech adapter should implement:
- capability discovery;
- quote/estimate when the vendor supports a trustworthy quote;
- idempotent submit;
- status and cancellation where supported;
- output retrieval and private Storage upload;
- usage/cost recording and safe error mapping.

Unknown price must be shown as **unknown**, never as zero. Confirmation is consent to submit the displayed request, not a claim that generation has already succeeded.

## Lip-sync and avatar timing

Lip-sync is a separate optional capability. Only enable it when the provider or a verified alignment service returns word/phoneme timestamps or viseme cues. Define a normalized internal cue format (start/end milliseconds plus viseme key) and map it to the avatar's own small viseme set. If timing metadata is unavailable, animate a subtle speaking state only; do not invent mouth timing from audio duration.

Audio playback and avatar animation must share one playback clock. On pause, stop, error, tab hide, route change, or user cancellation, stop both audio and animation and release object URLs/audio resources. Respect reduced-motion preferences and provide captions/text as an equivalent alternative.

## Provider and secret management

- Provider selection is server-side configuration, not a client parameter.
- Store vendor credentials only in the backend deployment's secret manager. Never put them in frontend files, localStorage, GitHub, logs, API responses, or user-visible diagnostics.
- Do not assume that a user's subscription to a vendor grants API access or includes API credits. Verify the exact API product, account entitlement, regional availability, terms, and current pricing before implementation.
- Do not choose a provider based on a guessed endpoint or undocumented request schema. Build an adapter only from current official API documentation and a test account.
- Keep the browser Web Speech API as an explicit fallback. Expose which mode is active so Kati does not imply that neural speech is running when it is not.

## Privacy, consent, and retention

- Playback starts only after a user action or a clearly enabled voice mode. Never autoplay speech on page load.
- This TTS contract accepts text and returns synthesized speech; it does not accept microphone recordings.
- Default to no persistent audio retention for conversational replies. If a provider necessarily retains requests, disclose that before enabling it and verify its retention controls and terms.
- Studio narration assets are saved only after explicit generation confirmation and remain private to their owner. Use short-lived signed links for playback.
- Voice cloning, impersonation, and generation intended to imitate a real person require a separate consent and provenance design; they are out of scope here.

## Acceptance checklist

- [x] Capabilities endpoint reports disabled/browser fallback until a real adapter is configured.
- [x] Speech request endpoint validates inputs and returns a safe `voice_disabled` response until a real adapter is configured.
- [ ] No provider secret or vendor-specific internal detail is exposed to the browser.
- [ ] Text, locale, voice alias, rate, format, authentication, and quotas are validated server-side.
- [ ] No paid request occurs without explicit user confirmation where the action is a studio generation job.
- [ ] Interactive speech does not create misleading completed generation-job records.
- [ ] Errors are safe, stable, and correlated without logging secrets or audio payloads.
- [ ] Audio and avatar state stop together on every cancellation/lifecycle event.
- [ ] Mobile Safari/Chrome, desktop browsers, guest sessions, authenticated sessions, and reduced-motion behavior are tested.
- [ ] Provider terms, regional access, data retention, and actual costs are verified before activation.

## Current implementation truth

The existing browser voice controls use Web Speech APIs where available. The backend now exposes `POST /api/voice/speech` with authenticated access, suspension/content checks, and validated request fields (`text`, `locale`, `voice`, `rate`, `format`). Until a verified provider adapter is configured, it returns HTTP 503 with the stable `voice_disabled` code; it does not synthesize audio. The generic `speech` generation-job confirmation still only records consent and returns `execution: "not_configured"`. No neural TTS provider, streaming audio response, speech worker, or lip-sync timing service is enabled.

## Provider discovery note — 2026-11-29

The connected Everygen integration exposes a voice picker and a text-to-voiceover action that returns an audio asset and timing metadata. This makes Everygen a practical candidate for **studio narration experiments** after the user chooses a voice and approves a generation. The connector's availability inside ChatGPT does not automatically give the deployed PWA backend permission or credentials to call Everygen. It is not evidence of a public backend API contract, realtime streaming support, or lip-sync viseme output. Therefore:
- do not wire the ChatGPT connector directly into browser code;
- do not claim that Kati's live conversational voice is powered by Everygen;
- before a server adapter is built, verify Everygen's official developer API, authentication method, account/API entitlement, regional availability, retention terms, and pricing;
- use the connector's voice picker for a user-led voice audition only when an actual voiceover is requested; do not select a character voice on the user's behalf.


## Live voice conversation — Realtime WebRTC adapter (2026-11-29)

A first authenticated Realtime session bootstrap has been added behind an explicit server feature flag. It is separate from the single-reply Speech API: it creates a short-lived client secret for a browser WebRTC session, so microphone input and generated audio can flow in a live two-way conversation.

### Server configuration

- `OPENAI_API_KEY`: server-only OpenAI API key with Realtime API access and billing configured.
- `OPENAI_REALTIME_ENABLED=false`: must remain false until the owner has verified account access, budget controls, and privacy/retention settings.
- `OPENAI_REALTIME_MODEL=gpt-realtime-2.1-mini`.
- `OPENAI_REALTIME_VOICE=marin`.

The key is never returned to the browser. The authenticated endpoint `POST /api/voice/realtime-session` accepts one bounded SDP offer and creates the call server-side through the Realtime WebRTC unified interface. The long-lived API key and any ephemeral token are never exposed to the browser. It includes a hashed internal user identifier in the upstream safety header. Suspended users are rejected. The session is configured for Russian input transcription, server voice activity detection, audio output, and a 512-token response ceiling.

### Browser behavior

The new “Голосовой разговор” control is hidden unless the server reports `realtime_enabled: true`. Starting it requires an explicit button click, a confirmation explaining that microphone audio is sent to the configured AI provider for processing, and browser microphone permission. It uses WebRTC and an ephemeral token; it never embeds the long-lived API key in the page. A stop button closes the peer connection, stops every microphone track, and clears remote audio. Hiding the page also stops the session. The current prototype displays recognized and generated transcript events in a small live transcript area.

### Important limitations before enabling

- The flag is off by default. The code is not live until an owner configures a server secret and deliberately enables it.
- This bootstrap does not add a persistent per-user usage ledger or global spend cap. Add durable quotas and provider budget alerts before enabling in production; the 10-minute token expiry and output-token ceiling are not a substitute for quota controls.
- The Realtime session is a separate voice conversation; it is not yet synchronized with the saved text-chat history or the normal `/api/chat` context. The browser ends a session after 10 minutes, on explicit stop, page hide, or page close.
- Realtime audio output is not viseme data. Accurate lip-sync is still not implemented; do not animate mouth phonemes from audio duration.
- Browser and mobile WebRTC behavior still requires device testing, including Android Chrome and desktop Chrome.
- The voice is AI-generated and must be disclosed to users. Provider-side processing and retention are governed by the configured provider's terms and account controls; do not claim that provider processing is zero-retention unless verified.

Official integration references:
- Realtime client secrets: https://developers.openai.com/api/reference/resources/realtime/subresources/client_secrets/methods/create
- WebRTC browser connection: https://developers.openai.com/api/docs/guides/voice-webrtc
- Realtime guide: https://developers.openai.com/api/docs/guides/realtime
