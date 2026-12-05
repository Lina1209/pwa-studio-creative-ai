# Kati Microphone and Speech Input — Safety-First Design (2026-12-05)

## Audit result (verified in repository)

- `POST /api/chat` accepts `ChatRequest(message, history)` and returns text-only `ChatResponse(reply, provider, model)`. There is no audio input field, transcription route, streaming response, or real-time audio session in the inspected API.
- The chat UI submits typed text to `/api/chat`; authenticated history is stored as text in `assistant_messages`, and guest history remains in tab memory.
- Kati's current spoken replies use browser `SpeechSynthesisUtterance` (device-local output). This is output-only and does not capture microphone audio.
- The Voice & Music page contains a local recording UI with `audioRecordStart` / `audioRecordStop` controls and a privacy note, but the inspected `app.js` contains no `MediaRecorder`, `getUserMedia`, `SpeechRecognition`, or event handlers for those controls. Treat the recording UI as a nonfunctional placeholder, not a working recorder.
- No server-side speech-to-text provider, upload endpoint, transcription storage model, or real-time duplex transport was found in the inspected paths.
- The backend AI adapter uses a synchronous LiteLLM `completion` call with a 90-second timeout and one retry. This is not a streaming voice transport.

## Recommended first release: explicit push-to-talk, browser recognition

Implement a small, opt-in speech-to-text layer in the Kati chat UI using the browser Web Speech API (`SpeechRecognition` / `webkitSpeechRecognition`) where supported.

User flow:
1. User taps **«Говорить»**. Only then request/start microphone recognition.
2. Before first use, show a concise disclosure that the browser's speech-recognition service may process audio outside PWA Studio; do not claim audio stays on-device. Ask for explicit consent.
3. Show a persistent visible recording indicator and a live transcript preview. Never start on page load, on assistant reply, or from an automatic preference.
4. User taps **«Остановить»** to stop. Only a final transcript is inserted into the message input; the user reviews/edits it and presses the existing Send button. No automatic chat submission.
5. Provide an obvious cancel action that discards the transcript. Clear transient transcript state on account switch/navigation where appropriate.
6. If recognition is unsupported or unavailable, keep text chat fully usable and explain that microphone dictation is unavailable in this browser. Do not silently switch to uploading raw audio.
7. Default to one-shot recognition (not continuous listening); cap transcript length to the existing chat request limit and handle permission-denied, no-speech, network, and aborted states.
8. Do not persist raw audio. Only the user-approved final text follows the existing chat/history flow.

## Privacy and security requirements

- No microphone permission prompt until a direct user gesture.
- No background capture, wake-word detection, hot microphone, or recording while the tab is hidden.
- A visible active state, elapsed-time indicator, explicit stop, and cancel are required.
- Stop recognition on `visibilitychange` to hidden, `pagehide`, auth/account change, and component teardown.
- Do not log audio, transcript drafts, recognition errors containing user content, or microphone device details.
- Do not put transcript text into analytics or diagnostic logs.
- Do not store consent as blanket permission to start later; consent to browser recognition does not authorize automatic capture.
- Use the browser's own permission controls; explain that browser speech recognition may use a remote service and behavior varies by browser/device.
- Keep the existing backend chat endpoint unchanged in this first release. The transcript is ordinary user-entered text after review.

## Why not MediaRecorder + backend transcription yet?

The repository has no speech-to-text provider configuration, transcription endpoint, upload contract, retention policy, quota/price estimator, or audio-specific abuse controls. Sending recordings to the current chat endpoint is not supported. Adding a cloud transcription provider would introduce a new paid data path and require a separate provider/cost/privacy design, explicit estimate/consent, file-size/duration limits, secure temporary storage, deletion guarantees, and tests. Do not invent or reuse the speech-generation endpoint for transcription.

## Real-time conversation: later phase only

Full-duplex speech (streaming microphone audio to a model and streaming spoken output back) is not supported by the current text-only chat route or synchronous LiteLLM adapter. Treat it as a separate architecture project requiring a provider capability review, short-lived session credentials, server-side authorization, cost controls, interruption handling, explicit session start/stop, and audio retention/privacy decisions. Do not describe push-to-talk transcription plus TTS as real-time duplex.

## Test gates before implementation can be called ready

- Unit tests for recognition state machine: idle → requesting → listening → stopped / denied / unsupported / error.
- Browser tests for user-gesture-only activation, stop/cancel, final transcript review, no automatic send, and no hidden-tab recording.
- Verify no `getUserMedia`/recognition starts on load or from the assistant response path.
- Account-switch and guest/account tests; confirm no transcript leaks between users.
- Manual Android Chrome test with microphone permission allowed/denied and unsupported-browser fallback.
- No provider billing, backend audio upload, Supabase schema, or production changes in this first release.

## Current status

Audit and design only. No microphone code, provider integration, schema migration, production call, merge, or deployment is included in this document.
