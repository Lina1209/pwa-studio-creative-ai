# PWA Studio — TTS provider strategy and safe rollout
Date: 2026-12-01
Status: documentation proposal only; no provider connected, no API key added, no migration or deployment performed.

## Decision summary

Build a provider-neutral speech layer rather than binding the product to one vendor or one voice catalogue.

Recommended evaluation order:
1. **Alibaba Cloud Model Studio — Qwen3-TTS Flash** as the first multilingual system-voice candidate for Russian narration and fast short-form content.
2. **Alibaba Cloud Model Studio — CosyVoice v3 Flash** as the second candidate, especially for expressive Russian speech and later consent-based custom voice workflows. Confirm the exact region/model availability in the account before implementation.
3. **TTS.ai** as a discovery and preview catalogue, not the default production provider. Its catalogue is useful for comparing model families and voices, but some free voice entries are explicitly personal/non-commercial only. Production rights must be checked per voice and plan.
4. Keep the existing Gemini TTS candidate adapter as a comparison/fallback candidate only; it is not evidence of a live, verified production integration.

This is an evaluation recommendation, not a claim that any provider has passed a live test or is the cheapest option.

## Evidence checked

- QwenCloud speech synthesis documentation lists Russian among Qwen3-TTS Flash supported languages and documents CosyVoice model/language differences. The available model IDs and regions vary; verify the account's region and exact model before coding.
- QwenCloud voice cloning documentation describes supported audio formats and limits, and states voice creation is free for the listed workflows while synthesis is billed by the target model. Do not interpret free voice creation as free speech generation.
- TTS.ai Russian catalogue currently shows a small set of Russian system voices (including Russian Female, Denis, Dylan and Vivian) and many more English catalogue entries. It does not match the remembered Zara/Svetlana/Evgeniya list based on the current visible page.
- TTS.ai's own catalogue marks some Piper voices as personal/non-commercial only. Do not use a restricted voice for paid customer content unless a suitable commercial license is explicitly confirmed.

## Product requirements

### A. Kati voice
- One stable, recognizable Russian voice identity for Kati, selected only after listening to comparable samples.
- No voice cloning of a real person without documented authorization.
- Explicit "Listen to answer" and "Stop" controls; no autoplay.
- Text chat must continue working if speech synthesis fails.
- Do not send private conversation text to an external speech provider without clear notice and consent.
- No audio retention by default.

### B. Studio voice library
- Separate language filter and voice catalogue; English may contain more voices than Russian.
- Russian female and male voices, with voice names, provider, model, language, gender/voice presentation, license class, preview availability, and supported capabilities.
- Use cases: mini-film characters, narration, ads/UGC, explainers and learning content.
- A project may assign different voices to different characters.
- Store provider voice IDs server-side; frontend receives only safe catalogue metadata.
- Do not assume that a voice speaking Russian naturally is a native Russian voice; test pronunciation, stress, punctuation, numbers, names and mixed Russian/English text.

## Provider-neutral backend contract

Create a server-side adapter interface with these operations:
- list_voices(language, filters) — return normalized metadata; never expose provider secrets.
- estimate(text_length, model, voice_id, output_format) — return estimated units/cost and any restrictions.
- synthesize(text, model, voice_id, settings, idempotency_key) — return a job or completed audio reference.
- get_job(job_id) — retrieve status without repeating a billable synthesis.
- cancel_job(job_id) — best-effort cancellation when supported.

Normalized voice record:
- id (internal stable ID)
- provider and provider_voice_id
- display_name
- language_tags (BCP-47 where possible)
- gender_presentation (optional; do not infer from voice audio)
- voice_type (system / licensed community / user-authorized custom)
- quality_tier and supported_models
- preview_url (short-lived or provider-hosted public sample only)
- commercial_use (allowed / restricted / unknown)
- attribution_required
- status and last_verified_at

Never persist raw provider credentials in browser storage, HTML, JavaScript bundles, logs or API responses.

## Cost, safety and reliability gates

- Quote before any paid generation; confirm when the action consumes paid credits or money.
- Add atomic quote reservation / idempotency before allowing billable requests. A UI double-tap must not create two paid jobs.
- Move provider work to durable jobs/workers; do not keep long synthesis calls in the user's HTTP request.
- Reconcile quoted cost against provider usage/invoice data; estimates are not final charges.
- Enforce per-user quotas, text length, audio duration, concurrency and rate limits.
- Keep generated audio in private Storage; owner-check all playback/download operations.
- Do not put signed URLs, private prompts or conversation text in public catalogue responses or analytics.
- Define retention and deletion behavior before storing user audio.
- Keep provider failure isolated from the text chat and project save flow.

## Evaluation protocol (no paid calls without separate approval)

1. Use provider-hosted preview samples or genuinely free demo paths first; record whether a preview is free and whether commercial rights apply.
2. Prepare one identical Russian test script (short, medium and expressive variants) containing stress-sensitive words, dates, numbers, punctuation and character names.
3. Listen on Android phone speaker and headphones. Score: Russian naturalness, stress, sibilants, emotion, pauses, speed, consistency and intelligibility.
4. Test at least one female and one male voice per shortlisted provider where available.
5. Check official price, region, free quota, API availability, rate limits, commercial license and data-processing terms on the day of testing.
6. Only after a separate user approval, run a small paid staging synthesis. Never use production customer text for provider evaluation.
7. Do not choose a provider until the test results and cost per minute/1,000 characters are recorded.

## Remembered catalogue search: Zara / Svetlana / Evgeniya

The current TTS.ai Russian catalogue page does not display those three names in its visible Russian voice list. Therefore TTS.ai must not be presented as the recovered catalogue. Continue searching voice libraries and aggregators for the exact trio and the remembered two-list language layout. Keep this as an open research item.

## Integration sequence

1. Confirm a dedicated staging service/branch and the provider account region.
2. Implement a provider-neutral voice catalogue schema and adapter contract; keep provider keys server-side.
3. Add read-only catalogue and preview first; no generation route enabled.
4. Add quote/atomic reservation and durable job lifecycle before synthesis.
5. Add one provider behind a feature flag and a staging-only allowlist.
6. Test private Storage, owner isolation, duplicate submissions, cancellation, process restart and provider billing reconciliation.
7. Add Kati's explicit playback controls.
8. Expand to per-character voice assignment only after the first provider passes acceptance.
9. Keep the existing text-only Kati experience as a permanent fallback.

## Current implementation truth

- Main branch has text-only Kati; no verified end-to-end TTS route.
- A candidate generator branch contains a Gemini TTS adapter and speech generation route, but the audit found request-path execution and no verified live provider/Storage round-trip.
- The Kati voice roadmap is a proposal only.
- This document adds no runtime code and does not activate any feature.
