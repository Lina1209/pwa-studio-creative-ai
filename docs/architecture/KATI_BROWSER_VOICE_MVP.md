# Kati browser voice MVP

Status: prototype for manual testing; not a production voice provider integration.

## Flow
- The user explicitly taps the microphone button; the browser then requests/uses microphone permission.
- Web Speech API (SpeechRecognition / webkitSpeechRecognition) recognizes Russian speech (ru-RU) and places the transcript into the existing Kati text-chat request.
- The existing backend generates and saves Kati's text reply.
- Only for a message initiated by the microphone, the browser reads the reply using device/browser speech synthesis (speechSynthesis, ru-RU voice when available).

## Privacy and limitations
- The app does not upload raw microphone audio to PWA Studio backend and does not store recordings.
- Browser speech recognition may process audio through the browser/OS speech service; behavior and data handling depend on browser, OS, and user settings. The UI must disclose this before use.
- Recognition support varies. Chrome on Android is the first manual test target; some in-app browsers/WebViews do not expose Web Speech API.
- Speech synthesis uses voices installed/provided by the device/browser. It is not HeyGen, ElevenLabs, voice cloning, or a fixed Kati voice.
- No microphone starts automatically. Typed chat remains available if voice APIs are unsupported or permission is denied.
- This prototype is not a real-time streaming conversation: user speaks one utterance, waits for Kati's backend reply, then hears it read aloud.
