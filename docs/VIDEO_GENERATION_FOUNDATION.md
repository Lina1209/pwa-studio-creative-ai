# Video generation foundation

Status: authenticated, provider-neutral preparation endpoint plus an unapplied durable-job schema proposal. No provider adapter implementation, provider call, or paid operation is enabled.

## What this layer does

- Defines a bounded typed video brief: prompt/storyboard, aspect ratio, duration, resolution, optional frame rate, and up to eight private reference asset IDs.
- Resolves every reference through the authenticated owner scope. Missing or foreign IDs return the same response so account ownership is not disclosed.
- When a character is selected, verifies it belongs to the authenticated owner, is not archived, and every submitted reference is linked to that character.
- Accepts image references only. It never trusts arbitrary remote URLs and never returns storage paths or signed URLs.
- Keeps rights, identifiable-person likeness consent, and voice consent as separate declarations. It does not infer one from another.
- Exposes `POST /api/generation/video/prepare` behind the existing authenticated-user dependency and suspension/content-safety checks.
- Accepts an optional cloud `project_id`; the backend verifies project ownership before resolving references and returns only the verified project ID in the preparation snapshot.
- Returns a normalized preparation snapshot only. The provider submission flag is always false; this endpoint does not create a job or charge credits.
- Adds a Russian-language preparation form in the video workspace. It loads the signed-in user's non-archived characters and their private image references, lets the user select up to eight references, and submits only to the safe preparation endpoint; it does not upload assets, create jobs, or invoke a provider.

## Provider and job contract

The service declares a server-side provider adapter protocol for capabilities, idempotent submission, and status retrieval. The SQL proposal uses persisted lifecycle states (`prepared`, `queued`, `processing`, `succeeded`, `failed`, `uncertain`, `cancelled`); the service-level provider vocabulary (`quoted`, `reserved`, `submitted`, and so on) remains a separate future orchestration contract. A future implementation must verify signed webhooks, enforce owner scoping, and use idempotent terminal settlement.

Normalized states are: quoted, reserved, submitted, processing, succeeded, failed, and uncertain. The service now includes a pure transition validator: duplicate status events are idempotent, terminal states cannot be reopened, and `uncertain` jobs can be reconciled to a final success or failure. A late provider success must be reconciled without double charging or releasing.

## Explicitly not included

- No provider has been selected or configured.
- The preparation API and UI remain preparation-only and do not write a job or charge credits.
- Migration `0040_video_generation_durable_jobs.sql` proposes owner-scoped prepared-job persistence, idempotent creation, append-only events, and a worker queue with lease tokens, bounded attempts, recovery, and fenced completion. It is not applied to production.
- The queue claim function can see only jobs explicitly moved to `queued`; this release contains no admission route that moves a prepared request to that state. No worker is deployed.
- No quote, customer-credit reservation, provider-budget reservation, provider webhook/polling worker, cancellation route, or actual video-generation control is enabled.
- No production Supabase project or Render service is modified.
- No image, video, voice, or other provider is called.

## Next integration gate

Before enabling paid jobs, review and integrate the missing production finance migration chain as one controlled rollout; review and apply migration 0040 only after its isolated PostgreSQL assertions pass; define an atomic admission path that couples a video quote, customer-credit reservation, provider-spend reservation, and durable job; verify the chosen provider's duration/resolution/reference capabilities and pricing; then add provider submission, signed webhook/polling, cancellation, moderation, consent, settlement, and failure-recovery tests.
