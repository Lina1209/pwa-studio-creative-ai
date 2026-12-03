# PWA Studio — Generator Studios Architecture

**Status:** product/technical proposal; not implemented and not connected to paid providers.  
**Date:** 2026-11-29  
**Goal:** turn PWA Studio into one connected creative workspace for image, video, music, sound, voice, avatars and 3D assets, while keeping projects portable, costs transparent and provider credentials private.

## 1. Product principle

PWA Studio is not a directory of disconnected AI buttons. It is a connected production environment:

**Idea → prompt/script → character & visual bible → image/keyframe → video scenes → voice/dialogue → music/SFX → timeline/edit → export → private library.**

A user should be able to create an asset once, reuse it in another studio, and keep its source, settings, license notes and generation history attached to the project. Each studio must still work independently for quick creation.

Default privacy is private. Publishing is a separate, deliberate action.

## 2. Studio map

### A. Image Studio — 2D and visual creation
- Text-to-image and image-to-image.
- Photorealism, cinematic stills, illustration, anime, comic, concept art, product imagery and custom styles.
- Edit/inpaint/outpaint, background removal/replacement, object cleanup, variations and upscale.
- Aspect ratios and quality presets for social, film frames, posters and thumbnails.
- Reference images and reusable character/style references.
- Character consistency across a project; never promise perfect identity consistency until the selected model passes repeatability tests.

### B. Video Studio — motion and cinema
- Text-to-video, image-to-video and supported video-to-video editing.
- Scene/shot generation with duration, aspect ratio, camera movement, framing, motion intensity and reference assets.
- Keyframe/reference-frame workflow, extend/continue where provider supports it, scene variants and regeneration of one shot.
- Native synchronized audio only when the selected model actually supports it; otherwise route sound and dialogue to Audio/Voice Studio.
- A director view for storyboard/shot lists and a simple view for one-prompt clips.

### C. Music & Sound Studio
- Song generation with optional lyrics, genre, mood, tempo, structure, language and vocal/instrumental choice.
- Instrumental score, cinematic soundtrack, loops, ambience and sound effects.
- Broad styles: orchestral, classical, violin, piano, tango, folk, rock, electronic, cinematic, experimental and user-defined combinations.
- Separate stems only where the model/API supplies them; otherwise do not imply source separation is native.
- Audio trim, fade, loudness preview and project attachment.

### D. Voice Studio
- Browser recording with permission preview, input meter and clear start/stop controls.
- Speech-to-text, text-to-speech, narration, cleanup/denoise, voice enhancement, dubbing and translation.
- Tone, pace, emotion and pronunciation controls when supported by the provider.
- Voice profiles are private assets. Voice cloning requires an explicit rights/consent confirmation and must never be used for deceptive impersonation.

### E. Avatar Studio
- Stylized, illustrated, anime and realistic talking avatars.
- Image-to-avatar, presenter videos, lip-sync to approved audio, expression/gesture controls and supported language dubbing.
- Reusable avatar profiles linked to the user's projects.
- A real person's face/voice can be replicated only with clear authorization; no non-consensual digital doubles or misleading impersonation.

### F. 3D Studio
- Text/image-to-3D for characters, props and environments.
- Preview, rotate, inspect mesh, materials and textures.
- Export interoperable formats such as GLB/glTF when the provider supplies them.
- Rigging, animation-ready skeletons and retopology are separate capabilities, not assumed features of every 3D generator.
- Maintain source prompt, reference images, provider/model, polygon/texture metadata and export history.

## 3. Provider strategy: adapters, not lock-in

The backend should expose one internal contract per task type and multiple provider adapters. No provider key belongs in browser code, localStorage, public config or client-side network calls.

### Initial provider shortlist for evaluation

| Workload | Candidate route | Why evaluate it | Important caveat |
|---|---|---|---|
| Multi-model image/video/audio | fal.ai and Replicate | Broad model catalog and usage-based routing | Per-model availability, latency, commercial terms and costs differ |
| Video editing and controllable clips | Runway API | Generation plus editing, extension and production-oriented controls | Verify exact model/API access and current unit pricing |
| Cinematic video alternatives | Google Veo, Seedance, Kling, Wan via supported APIs/aggregators | Compare quality, motion, audio and reference control | Model access changes frequently; do not hard-code a leaderboard winner |
| Image generation/editing | FLUX family, Google image models, other top-ranked endpoints through supported APIs | Compare prompt adherence, editing, consistency and cost | Evaluate text rendering, hands, identity consistency and commercial rights |
| Music | Dedicated music provider APIs (evaluate Suno-like and licensed alternatives) | Song and instrumental workflows need music-specialized models | API availability and commercial licensing must be verified separately from consumer web plans |
| Voice/TTS/dubbing | Dedicated voice APIs (evaluate ElevenLabs-class and alternatives) | Voice quality, multilingual support and speech workflows | Consent, voice retention, cloning restrictions and per-character/minute pricing |
| Talking avatars | HeyGen, Synthesia, D-ID/Tavus-class APIs | Presenter, lip-sync and translation workflows | Avatar rights, source image requirements and pricing vary |
| 3D assets | Meshy, Tripo and other text/image-to-3D APIs | Mesh generation and possible rigging/export | Inspect topology, texture rights, rigging quality and output format before selecting |

This is a research shortlist, not a vendor commitment. Before implementation, re-check official API docs, account/API access, regional availability, price units, data retention, training opt-out, commercial rights, cancellation/refund behavior and service-level constraints. Consumer subscriptions do not automatically grant API or resale rights.

### Recommended integration shape

- Start with one aggregation layer for image/video model breadth (evaluate fal first, compare Replicate and direct APIs).
- Keep direct adapters for specialist providers where quality or capabilities justify them.
- Never route all media through the general text assistant.
- DeepSeek remains the default text assistant for prompt help, scripts and planning; it is not treated as an image/video/music generator.
- Store provider/model IDs in a server-side registry so a model can be disabled or replaced without changing the UI.

## 4. Shared generation contract

Every provider adapter should implement a stable internal interface:

- `capabilities()`: supported task types, input/output formats, constraints and features.
- `quote(request)`: estimated provider cost, currency, pricing unit, assumptions and expiry.
- `submit(request, idempotency_key)`: start a generation job.
- `status(provider_job_id)`: queued/running/succeeded/failed/cancelled.
- `fetch_result(provider_job_id)`: output metadata and temporary provider URLs.
- `cancel(provider_job_id)`: only where supported.
- `normalize_error(error)`: safe internal error code without leaking provider secrets or raw payloads.

A normalized job record should include:
- job ID, owner ID, project ID, studio/task type;
- provider and model version;
- input asset IDs and validated parameters;
- status, progress, timestamps and safe failure code;
- quoted cost, reserved credits, actual provider cost and pricing version;
- output asset IDs, dimensions/duration/format and checksum;
- consent/license attestations where relevant;
- idempotency key and provider request ID.

Never store temporary provider download URLs as permanent asset links. Download outputs server-side where provider terms allow, validate them, and move them into private object storage.

## 5. Shared user experience

Every studio uses the same predictable flow:
1. Choose what to create.
2. Enter a natural-language prompt or upload a permitted reference.
3. Pick a guided preset or open advanced controls.
4. See model, output limits, estimated wait and credit quote.
5. Confirm generation.
6. Watch job progress; safely leave the page and return later.
7. Compare variants, preview, keep, regenerate or delete.
8. Attach the result to a project or export it.

Mobile-first requirements:
- Large touch targets and a compact step-by-step mode.
- Advanced settings collapsed by default.
- Upload progress and retry for interrupted connections.
- Generation continues server-side when the browser closes.
- Notifications only after user opt-in.
- Clear distinction between local preview, saved private asset and published content.

## 6. Orchestration and reliability

- Long-running generation is asynchronous; do not hold an HTTP request open while a video/audio model renders.
- Use a durable job queue with bounded concurrency, provider-specific rate limits, retries only for safe/idempotent cases, cancellation and dead-letter handling.
- Persist job state before returning a job ID.
- Webhooks must be signature-verified; polling is the fallback where supported.
- Use idempotency keys to prevent double jobs and double credit deductions.
- Reconcile stale jobs and ambiguous provider outcomes; do not automatically refund when the provider may have charged.
- Keep per-provider circuit breakers and a kill switch.
- Separate generation status from asset persistence status: a provider may succeed while storage transfer fails.
- Log IDs, timing, model, status and costs; never log prompts, raw audio, private image URLs, tokens or API keys by default.

## 7. Cost, credits and user trust

Use the existing credit-system specification as the financial source of truth:
- Quote before execution; server validates balance and entitlements.
- Reserve credits atomically, then settle against verified provider cost.
- Never accept a client-supplied price or balance.
- Snapshot model, parameters, quote and pricing version per job.
- If actual cost exceeds the approved maximum, do not silently charge more; absorb/reconcile the difference or ask for new approval.
- Show the estimated cost for multi-step workflows before the first paid call and show each paid stage separately.
- Free editing, project organization, prompt drafting and local preview remain available even when credits are zero.
- Admin unlimited user credits do not mean unlimited provider spend; retain infrastructure budgets and abuse controls.

## 8. Security, privacy, rights and safety

- Authenticate all paid generation routes; authorize project and asset ownership on every operation.
- Provider credentials remain server-only.
- Uploads pass size, extension/MIME and byte-signature checks; consider malware scanning and media decoding in an isolated worker before broad rollout.
- Store assets privately; use short-lived signed downloads and ownership checks.
- Apply content safety to prompts and generated outputs across modalities; text regex alone is insufficient.
- Add reporting and review workflow for published/shared assets.
- Require consent for real-person likeness and voice cloning; preserve consent record scope and revocation state.
- Do not allow public sharing by default.
- Document provider data retention, training use, geographic processing, commercial rights and deletion procedures before selecting a provider.

## 9. Data model — conceptual only

Potential entities (names to reconcile with the existing schema before migrations):
- `generation_jobs`
- `generation_job_events`
- `provider_catalog` / `provider_model_capabilities`
- `pricing_catalog_versions`
- `media_assets`
- `project_asset_links`
- `character_profiles`
- `voice_profiles`
- `consent_records`
- `credit_reservations` / existing credit ledger integration

Do not create duplicate user, project, media or credit tables if equivalent tables already exist. Inspect the live PWA Studio migration ledger and schema first. This document does not authorize a migration.

## 10. Phased delivery

### Phase 0 — readiness and provider evaluation
- Confirm correct PWA Studio Supabase project and migration history.
- Reconcile duplicate legacy migration prefixes before applying anything.
- Finish security PR review chain and non-production SQL verification.
- Evaluate 2–3 candidates per modality using a fixed test set and score quality, speed, cost, consistency, safety and rights.
- Establish baseline cost and failure-rate dashboards.

### Phase 1 — generation foundation
- Add provider registry, normalized job contract, job persistence and queue.
- Add quote/reserve/submit/status/settle/reconcile lifecycle.
- Add private output ingestion into the approved storage path.
- Ship with feature flags off until end-to-end security and billing tests pass.

### Phase 2 — first user-facing studios
- Image Studio first (fast feedback and lower workflow complexity).
- Voice Studio next (recording, transcription and TTS without voice cloning in the first release).
- Video Studio after job queue, storage and credit controls are proven.
- Add Music, Avatar and 3D through the same job and asset contracts.

### Phase 3 — connected mini-cinema
- Character bible and continuity references.
- Storyboard and scene-level video generation.
- Dialogue, narration, music and sound layers.
- Timeline assembly and MP4 export.
- Reusable project assets and version history.

### Phase 4 — creator ecosystem
- Optional publishing, likes/comments/follows, licenses and downloads.
- Creator notifications and moderation queue.
- Public gallery only after rights, safety, storage and takedown flows are operational.

## 11. Acceptance criteria

A studio is not “done” merely because its button appears. It is ready only when:
- a real provider call works end-to-end in a non-production environment;
- access and ownership tests pass for guest, creator and admin;
- the provider's cost is quoted, reserved and reconciled correctly;
- duplicate submissions do not create duplicate charges/jobs;
- output is validated and saved privately;
- users can see status, retry safe failures, delete assets and export their work;
- consent, licensing, retention and safety rules are documented;
- mobile layout and accessibility are tested on a real phone;
- operational monitoring and a provider kill switch are in place.

**Product promise:** PWA Studio should make advanced creative technology feel simple, connected and understandable — while being honest about cost, quality, limitations and rights.
