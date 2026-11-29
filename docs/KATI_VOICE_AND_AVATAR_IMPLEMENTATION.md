# Kati — voice and avatar implementation notes

## Character identity

Kati (Кати, full name Катарина) is the single virtual creative companion of PWA Studio. She is a fictional, friendly, curious, cheerful, tactful and slightly mischievous young adult woman with copper-red hair, freckles and lively eyes. Her approved visual direction is a polished, mobile-friendly 2D/2.5D character first, with a consistent 3D model planned later.

## First welcome voice sample

A first standalone AI voiceover preview has been generated and embedded in the Kati welcome panel as a manual-play sample. It is not used for dynamic chat replies.

Voice direction: gentle, warm, clear, welcoming Russian delivery. The selected generator preset was `delicate`. This is a provisional voice direction, not a locked final voice identity.

Transcript:

> Привет! Я Кати. Добро пожаловать в нашу творческую вселенную! Не знаешь, с чего начать? Не переживай — я всё покажу и помогу. А если просто захочешь поболтать, я тоже здесь.

Preview: https://storage.googleapis.com/adm--audio-playback--7d--public/mcp-preview/3bc2d4ce-9dbf-4af4-948d-006b48329b73.mp3

Additional voice audition (2026-11-29): a warmer, more conversational welcome sample was generated with the `delicate` preset. Transcript: “Привет! Я Кати. Добро пожаловать в нашу творческую вселенную! Я так рада знакомству. Если у тебя уже есть идея — давай вместе превратим её в красивую историю. А если пока ничего не придумалось, ничего страшного: можем просто поболтать.” Preview: https://storage.googleapis.com/adm--audio-playback--7d--public/mcp-preview/3bc2d4ce-9dbf-4af4-948d-006b48329b73.mp3 · Full audio: https://www.aidocmaker.com/g0/audio?name=aef08a7689bf412599359895b44cdade

Full voiceover: https://www.aidocmaker.com/g0/audio?name=b85319b6c6ff42c8ba171c173d089cb5

## Integration contract

1. The website must use one Kati character profile and one conversation identity across all PWA Studio sections.
2. Text chat remains the current working interaction. Voice input and spoken replies must be opt-in: microphone access is requested only after an explicit user action.
3. Voice playback must have visible play, pause and mute controls. Never autoplay speech on page load.
4. The generated welcome clip is a prototype with a manual-play HTML audio control in the Kati panel. Dynamic replies currently use the browser SpeechSynthesis API where supported, with user-triggered per-message playback and local voice/rate/volume preferences. This browser voice is device-dependent and is not yet a consistent branded voice service.
5. The same character state should drive the 2D/2.5D avatar and future 3D model: idle, greeting, listening, thinking, speaking, happy and concerned.
6. Lip movement must be driven by actual audio timing/visemes where supported; do not claim lip-sync until implemented and tested.
7. Guest and signed-in conversations must remain isolated server-side. Never expose provider keys in browser code.
8. Keep mobile performance first: lazy-load character assets, respect reduced-motion preferences, and provide a static fallback.

## Current status

- Character specification: documented in `KATI_CHARACTER_AND_ASSISTANT_SPEC.md`.
- Text chat: existing project feature; retain its current authentication and server-side AI flow.
- Voiceover prototype: generated, embedded in the Kati panel with manual playback, and linked above.
- Browser speech output: implemented for individual AI replies; the user must click the message playback control. Available Russian voices depend on the browser/device.
- Browser speech recognition: opt-in; recognized text is inserted into the input and is not sent automatically. Recognition stops when the page is hidden.
- Avatar artwork: the shared SVG asset is mounted inline in the Kati panel and home-page companion card, allowing the controller to animate its internal facial layers. A malformed nested SVG style element was corrected so the XML can be parsed by the inline-mounting code. The fallback `<img>` remains visible if inline mounting fails.
- Avatar expressions: `listening`, `thinking` and `answering` apply distinct eyebrow/eye-gaze treatments to the same SVG character; `speaking` toggles the mouth overlay. These are lightweight visual states, not facial capture or phoneme-accurate lip-sync. The avatar's gentle blink and head movement respect `prefers-reduced-motion`.
- Browser verification is still required on Android and desktop. In particular, confirm that the SVG loads inline, the fallback remains available, and the facial states update during a real request and playback.
- A custom consistent Kati voice provider, high-quality server-side dynamic speech generation, true audio-driven lip-sync, animated 2D/2.5D avatar rig and 3D model: planned, not yet implemented.
- Production deployment: do not publish from this feature branch without the owner's explicit approval.


## Live voice conversation foundation — 2026-11-29

A separate opt-in Realtime WebRTC path has been added to the feature branch:
- Authenticated backend route `POST /api/voice/realtime-session` accepts a bounded SDP offer and creates the call server-side only when `OPENAI_REALTIME_ENABLED=true`, a server-side `OPENAI_API_KEY`, and the Supabase quota store are configured. The browser never receives a long-lived or ephemeral provider key.
- The browser shows a dedicated “Голосовой разговор” button only when the backend advertises the capability. Starting requires a click, a privacy confirmation, and browser microphone permission.
- The browser uses WebRTC for two-way audio and shows available user/Kati transcript events. Stop, a 10-minute session cap, page hide, page close, and errors close the peer connection and stop microphone tracks.
- The default model is `gpt-realtime-2.1-mini`, voice preset `marin`; this is a configurable starting voice direction, not a final custom Kati voice identity.
- The feature flag is OFF by default. No server key has been added to the repository and no production deployment has been made.

A durable Supabase RPC quota is included: by default it allows up to 3 session starts per user per UTC hour and 10 per UTC day. The SQL migration `supabase/migrations/0014_kati_realtime_voice_quotas.sql` must be applied before the capability appears. A provider-wide spend cap/alert still must be configured before enabling the flag. Not yet complete: integration with saved text-chat history, device QA, a custom consistent voice identity, and true viseme-driven lip-sync.
