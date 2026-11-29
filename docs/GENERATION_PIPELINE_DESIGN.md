# Unified generation pipeline — implementation contract

Status: foundation design; provider execution is not enabled by this document.

## Product flow

1. A project contains scenes and reusable characters.
2. A scene can request image, video, speech, music, or sound-effect generation.
3. The backend validates the authenticated owner, content, limits, and provider capability.
4. The user sees the provider/model, output settings, and a cost estimate when the provider supplies a trustworthy estimate.
5. A job is created in `awaiting_confirmation`. No paid provider call is made yet.
6. Only an explicit confirmation can move a job to `queued`.
7. A worker submits the provider request, records its provider job ID, polls/webhook-updates status, and handles retry, timeout, cancellation, and failure.
8. Successful outputs are written to the private `studio-media` bucket. Only owner-scoped metadata is stored in `media_assets`.
9. The Mini Movie Studio links assets to a project and scene. Timeline rendering and MP4 export follow only after media contracts are stable.

## Data contract

Migration `0013_generation_jobs_and_assets.sql` introduces:

- `generation_jobs`: owner, project/scene association, media kind, provider/model, prompt/settings, lifecycle status, confirmation timestamp, and cost fields.
- `media_assets`: owner-scoped metadata for private files in `studio-media`.

The database constraint prevents queued/processing/succeeded jobs without a confirmation timestamp. RLS scopes both tables to `auth.uid()`. The migration is a source file only until it is reviewed, applied to the live Supabase project, and verified.

## Provider adapters

Adapters must implement a common contract: capability discovery, cost/quote where supported, submit, status, cancel, and output retrieval. The first adapter should be selected only after checking current provider availability, regional access, rights/retention terms, supported aspect ratios/resolutions, and pricing. Never assume that a provider's advertised price is the final cost.

## Security and safety gates

- Provider keys are server-only Render secrets; never frontend config, GitHub, or chat.
- Verify JWT and project ownership on every job operation.
- Validate prompt length, file MIME/signature, size, and user quotas server-side.
- Require explicit confirmation before every billable generation job.
- Do not expose provider errors that may contain credentials or private request data.
- Respect provider moderation; do not build bypasses.
- Voice cloning and real-person likeness generation require separate consent/provenance checks.
- Keep user assets private; use short-lived signed URLs for previews.
- Record usage and actual cost when available; distinguish unknown cost from zero cost.

## Acceptance gates

- A job cannot start without a persisted confirmation.
- One user's job and assets are not visible to another account.
- Retry is idempotent and does not create duplicate billable jobs.
- Failed/cancelled jobs do not appear as completed assets.
- Generated media is playable and its metadata matches the actual file.
- MP4 export is not marked complete until a real output file passes codec, duration, dimensions, and audio/video-sync checks.

## Current scope of this first foundation change

This branch adds the durable database contract, provider-independent workflow specification, a unified request form for image/video/speech/music/sound-effect jobs, and browser-only audio/video preview. It does not yet activate external image/video/audio providers, apply the migration to live Supabase, create billable generation jobs, or change the deployed site. Those are separate verified steps.
