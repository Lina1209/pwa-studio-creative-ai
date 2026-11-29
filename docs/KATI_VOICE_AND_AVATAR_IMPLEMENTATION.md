# Kati — voice and avatar implementation notes

## Character identity

Kati (Кати, full name Катарина) is the single virtual creative companion of PWA Studio. She is a fictional, friendly, curious, cheerful, tactful and slightly mischievous young adult woman with copper-red hair, freckles and lively eyes. Her approved visual direction is a polished, mobile-friendly 2D/2.5D character first, with a consistent 3D model planned later.

## First welcome voice sample

A first standalone AI voiceover preview has been generated and embedded in the Kati welcome panel as a manual-play sample. It is not used for dynamic chat replies.

Voice direction: gentle, warm, clear, welcoming Russian delivery. The selected generator preset was `delicate`. This is a provisional voice direction, not a locked final voice identity.

Transcript:

> Привет! Я Кати. Добро пожаловать в нашу творческую вселенную! Не знаешь, с чего начать? Не переживай — я всё покажу и помогу. А если просто захочешь поболтать, я тоже здесь.

Preview: https://storage.googleapis.com/adm--audio-playback--7d--public/mcp-preview/d615d140-2b72-4e30-97a0-9f745558d5f4.mp3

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
- Avatar artwork: the shared SVG asset includes a gentle eyelid blink. The blink is hidden when `prefers-reduced-motion: reduce` is active. Browser rendering has not yet been verified across target devices.
- Mouth overlay: retained as a static placeholder for future viseme work; it does not animate with speech and must not be described as lip-sync.
- Avatar expressions: the current image remains a single friendly expression. Because the SVG is loaded through an `<img>` element, page CSS cannot reach its internal eyes or mouth; facial selectors in the stylesheet do not create true eye or mouth animation. Only the outer portrait/container motion and glow are available today. Emotion-specific facial assets or an inline, uniquely-scoped SVG rig are still needed for real expression control.
- A custom consistent Kati voice provider, high-quality server-side dynamic speech generation, true audio-driven lip-sync, animated 2D/2.5D avatar rig and 3D model: planned, not yet implemented.
- Production deployment: do not publish from this feature branch without the owner's explicit approval.
