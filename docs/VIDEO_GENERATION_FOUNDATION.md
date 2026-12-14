# Video generation foundation

Status: authenticated, provider-neutral preparation endpoint only. No quote table, durable job row, provider adapter implementation, provider call, or paid operation is enabled by this change.

## What this layer does

- Defines a bounded typed video brief: prompt/storyboard, aspect ratio, duration, resolution, optional frame rate, and up to eight private reference asset IDs.
- Resolves every reference through the authenticated owner scope. Missing or foreign IDs return the same response so account ownership is not disclosed.
- When a character is selected, verifies it belongs to the authenticated owner, is not archived, and every submitted reference is linked to that character.
- Accepts image references only. It never trusts arbitrary remote URLs and never returns storage paths or signed URLs.
- Keeps rights, identifiable-person likeness consent, and voice consent as separate declarations. It does not infer one from another.
- Exposes `POST /api/generation/video/prepare` behind the existing authenticated-user dependency and suspension/content-safety checks.
- Returns a normalized preparation snapshot only. The provider submission flag is always false; this endpoint does not create a job or charge credits.\n- Adds a Russian-language preparation form in the video workspace. It loads the signed-in user's non-archived characters and their private image references, lets the user select up to eight references, and submits only to the safe preparation endpoint; it does not upload assets, create jobs, or invoke a provider.

## Provider and job contract

The service declares a server-side provider adapter protocol for capabilities, idempotent submission, and status retrieval. A future implementation must persist a durable job and provider job ID before returning, verify signed webhooks, enforce owner scoping, and use idempotent terminal settlement.

Normalized states are: quoted, reserved, submitted, processing, succeeded, failed, and uncertain. The service now includes a pure transition validator: duplicate status events are idempotent, terminal states cannot be reopened, and `uncertain` jobs can be reconciled to a final success or failure. A late provider success must be reconciled without double charging or releasing.

## Explicitly not included

- No provider has been selected or configured.
- No price estimate, customer-credit reservation, provider-budget reservation, database migration, durable job row, queue, webhook, polling worker, cancellation route, or actual video-generation control is added. The UI is preparation-only.
- No production Supabase project or Render service is modified.
- No image, video, voice, or other provider is called.

## Next integration gate

Before enabling jobs, review and integrate the missing production finance migration chain as one controlled rollout; define a video-specific quote and durable job contract; verify the chosen provider's duration/resolution/reference capabilities and pricing; then add queue, webhook/polling, cancel/retry, moderation, consent, billing, and failure-recovery tests.
