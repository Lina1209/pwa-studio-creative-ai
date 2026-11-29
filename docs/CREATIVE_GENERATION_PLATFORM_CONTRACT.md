# PWA Studio — creative generation platform contract

## Product order

1. Kati: one assistant identity shared by the whole platform.
2. Audio generation: speech synthesis, music, sound effects, and private audio assets.
3. Voice generation: voice catalog and consent-gated custom voice workflows.
4. Video production: generated clips, recording/import, editing, rendering, and export.
5. Avatar studio: reusable characters, images, talking-avatar video, and animation.

The order is intentional: every studio uses the same account ownership, project references, private media library, generation queue, status model, and cost controls.

## Existing verified building blocks

- FastAPI backend and Supabase Auth.
- Owner-scoped `generation_jobs` table with explicit confirmation before a job is queued.
- Owner-scoped `media_assets` metadata and private `studio-media` storage bucket.
- Generation job API: create, list, inspect, confirm, cancel.
- Confirming a job currently records consent only. It does not call a provider or start a worker.
- `GET /api/generation/capabilities` reports the current honest execution state to authenticated clients.

## Canonical generation lifecycle

`draft → awaiting_confirmation → queued → processing → succeeded | failed | cancelled`

Rules:
- Never call a paid provider before the user sees and confirms the estimate.
- A queue row is not proof of execution. Only a worker/provider response may move a job to processing or succeeded.
- Every job belongs to one authenticated owner. Project and scene references must be checked against that same owner.
- Provider keys stay in backend environment secrets; never in HTML, JS, local storage, or API responses.
- Enforce per-user request, concurrency, duration, file-size, and cost limits before dispatch.
- Use idempotency keys for provider submissions; persist provider task IDs and safe error codes.
- Poll or receive signed webhooks, verify webhook signatures, and make status updates idempotent.
- Cancellation is best-effort after dispatch and must report whether the provider actually cancelled.
- Record provider/model, timestamps, token/second/credit usage, estimated and actual cost, and asset IDs. Never store API keys or raw sensitive prompts in logs.

## Provider adapter boundary

Each provider adapter must implement:
- `capabilities()`: supported modalities, formats, max duration/resolution, regions, and pricing metadata.
- `estimate(request)`: a server-generated estimate with currency and expiry.
- `submit(request, idempotency_key)`: returns a provider task identifier.
- `get_status(provider_task_id)`: normalized queued/processing/succeeded/failed status.
- `cancel(provider_task_id)`: normalized cancellation result where supported.
- `fetch_result(provider_task_id)`: validated result metadata and a stream/source for server-side ingestion.

The worker validates provider output, downloads it server-side where possible, checks MIME/size/duration, writes it into the private `studio-media` bucket under the owner's UUID prefix, then creates the `media_assets` record. Provider URLs must not be treated as permanent user assets.

## Studio contracts

### Audio
- Speech: text, language, voice ID, speed, format, optional pronunciation dictionary.
- Music: prompt, style, mood, duration, tempo, instrumental/vocal setting, format.
- Sound effects: prompt, duration, intensity, loop setting, format.
- Preview and download only from private owner-scoped assets.

### Voice
- Built-in voices are provider catalog entries; never claim a voice is available until provider capabilities confirm it.
- Custom voice cloning is a separate opt-in workflow. Require explicit proof of speaker authorization, private sample storage, deletion, and an audit trail.
- Do not clone public figures or another person's voice without permission.

### Video
- Prompt/scene, aspect ratio, duration, frame rate, resolution, reference assets, and audio settings.
- Generated clips are assets; editing and rendering are separate jobs.
- Timeline rendering must use explicit project versions and preserve originals.

### Avatars
- Character profiles are owner-scoped reusable records.
- Keep source/reference images private; track consent/provenance and deletion.
- Talking-avatar video requires separate speech, image/character, and video capabilities. Do not simulate lip sync if the provider has not returned it.

## Frontend behavior

- Show a studio-specific readiness state from `/api/generation/capabilities`.
- Distinguish local preview/recording, saved request, provider queued, processing, completed, and unavailable provider.
- Display estimate and confirmation before any billable dispatch.
- Keep existing local recording and playback available even when cloud generation is unavailable.
- Never show a fake progress bar or a success state before a real backend/provider result.

## Current readiness

At this stage the queue and private-asset data model exist, but no audio, voice, image, video, or avatar generation adapter/worker has been configured. The capabilities endpoint intentionally reports `provider_not_configured`. This prevents the UI from implying that a paid model is already connected.

## Release gates

1. Apply and verify migrations in Supabase; confirm RLS and private bucket policies.
2. Deploy backend changes and verify authenticated capabilities response.
3. Add one provider adapter at a time, beginning with speech synthesis (smallest end-to-end workflow).
4. Test estimate → confirmation → worker → private asset → preview/download → usage record.
5. Verify cross-account isolation, quotas, cancellation, failures, deletion, and Android/desktop behavior.
6. Only then enable the studio action for users.
