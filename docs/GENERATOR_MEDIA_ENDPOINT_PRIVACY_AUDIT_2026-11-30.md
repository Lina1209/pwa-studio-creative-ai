# Generator and media API privacy audit — 2026-11-30

Status: source-code review of candidate branches only. This is not a live security certification. No production deployment, database, Storage object, provider call, or user media was changed.

## Scope and source snapshots

Reviewed repository source snapshots:
- `main`: `backend/app/main.py` blob `ace08435b8c2d8674bf44951d4cf0d50d1654df5`; `app.js` blob `e86cb864cc77cc0c12635ea7975c3c29fb8c1f9a`.
- `feature/studio-generators-foundation`: `backend/app/main.py` blob `424551ff867a1e47fb11577892a04b66f8a56bef`; `backend/app/services/generation_service.py` blob `57e4453d13ec4799f184df5a70907597aecc793f`; `backend/app/schemas.py` blob `33f6bc0a32b483322c2139e5f1a39ed3ed0cd646`; `app.js` blob `a45bfd177054771ee5600a60266db3488f472658`.
- `feature/private-image-reference-proxy`: `backend/app/main.py` blob `659b18a9bf9e516a090ff4660a0a9f937e3dc411`; `backend/app/services/image_service.py` blob `e6af7105f4b93f7263f8a9e0171931f57591a8bf`.

Branches are unmerged candidates. These findings must not be read as production behavior.

## Endpoint and data exposure matrix

| Surface | Current candidate behavior | Privacy interpretation | Required change before public sharing |
|---|---|---|---|
| `POST /api/generation/image/estimate`, `POST /api/generation/image` | Authenticated user; suspension and content checks; image prompt submitted to provider; generation stored against owner. | Generation is owner-initiated, not publication. No audience policy is consulted. | Keep private by default; snapshot prompt privacy/provenance/rights at creation. |
| `GET /api/media/images` | Authenticated owner-scoped query against `media_assets`; returns short-lived signed image URL and selected metadata. It also returns `metadata.prompt` as `prompt`. | Prompt is visible to the owning creator in their own gallery. It is not a public endpoint in the inspected candidate. This serializer is unsafe to reuse for public cards or social previews. | Split owner-private serializer from public-preview serializer. Public serializer must use a fixed allowlist and omit prompt, negative prompt, hidden settings, source references, private paths and arbitrary JSON metadata. |
| `GET /api/media/images/{asset_id}/reference` | Authenticated; owner-scoped asset lookup; checks image kind, private bucket, owner path prefix, allowed MIME and 5 MB metadata/header/stream size; returns bytes with `private, no-store` and `nosniff`. | Good private reference boundary in the candidate; not a creator sharing/download endpoint. Claimed MIME is not proof of actual file signature. | Add canonical path-segment validation and file-signature sniffing; test real private Storage round-trip and cross-account denial. Never reuse as public media delivery. |
| `GET /api/generation/jobs`, `GET /api/generation/jobs/{job_id}` | Owner filter in REST query; returns job fields including full `prompt` and settings. | Owner-only private history is appropriate. A public job-status response must not reuse this payload. | Keep prompt-bearing responses owner-private; public status should expose only opaque job ID, safe status and explicitly public output references. |
| `POST /api/generation/jobs` and confirm/cancel | Owner ID comes from authenticated server user; project ownership is checked when project_id is supplied. Prompt is stored in job row. | Job creation is not consent to publish the prompt, project or output. | Persist explicit prompt-origin declaration and prompt version privately; require separate publication consent for each asset. |
| Favourites, collections, image versions | Owner-scoped relations; collections and versions reuse owner gallery data and signed URLs. | Organizational features, not sharing grants. A collection must not become public merely because an asset is published. | Maintain independent collection audience policy; public collection responses must independently check each asset's visibility. |
| Characters and Mini Cinema scene cards | Candidate character routes are owner-scoped; scene cards and character IDs are carried in a creator's project snapshot. | A public generated image/video must not expose character profiles, project JSON, casting notes, scene prompts or reference originals. | Publish only the selected output derivative; do not recursively publish linked project/character/scene records. |
| Audio → Story bridge | Browser composes a prompt and calls authenticated `/api/chat`; transcript/material is sent to the text assistant. | This is a private generation input, not a public prompt or media licence. | Keep transcripts, source file names and generated text private unless separately shared; avoid logging full request bodies. |
| Movie projects | Browser cloud-save snapshot stores the project JSON in owner-scoped project settings; guest drafts are device-local. | A project may contain scripts, scenes, cast, prompts and personal notes. Publishing one render must not publish the whole snapshot. | Project-level visibility must remain separate from output-level visibility; export/share serializers need explicit field allowlists. |

## Confirmed implementation gaps

1. **No unified permission evaluator exists in the reviewed candidate routes.** Authentication and owner scoping protect private creator operations, but there is no policy decision for preview, original view, download, prompt copy, save-reference, repost, embed, remix or commercial use.
2. **No public creator publishing/read/download API was found in the reviewed route snapshots.** The inspected gallery is personal and authenticated. Therefore Pinterest-like public discovery, private links, followers-only access, selected-person grants and creator-controlled downloads are not implemented by this source set.
3. **Prompt is stored in two private places in the candidate generation foundation:** `generation_jobs.prompt` and `media_assets.metadata.prompt`. The owner gallery explicitly returns it. This is acceptable for owner-private history but creates a high-risk serialization boundary.
4. **Raw JSONB metadata must never be serialized to public clients.** The gallery currently selects metadata internally and returns a small hand-built response. Preserve that allowlist discipline and create a separate stricter public schema.
5. **Short-lived signed URLs are still bearer links during their lifetime.** The gallery signs private image URLs for 30 minutes; anyone who obtains the URL may be able to use it until expiry, depending on Storage behavior. Do not expose these URLs in public cards, logs, analytics, referrers or shared project snapshots.
6. **The private image reference proxy validates declared MIME and byte count, not actual file signatures.** Add PNG/JPEG/WebP magic-byte verification, canonical path parsing, and tests for polyglot/malformed files.
7. **The candidate image pipeline writes provider prompt into media metadata and job history.** This is a private audit/history feature; access logs, error logs, public metadata and social previews must never copy it by default.
8. **No media sharing revocation/caching contract exists in these routes.** Future public previews need revocable application authorization, short cache lifetimes or cache purge, separate derivatives, and no permanent original URL.
9. **No cross-modality proof exists.** Image candidate routes do not prove video, music, speech, avatar or 3D use the same private asset registry, permission checks or job lifecycle.

## Required server-side authorization contract

Create one policy evaluator called by every route that reads or mutates a creative asset. Inputs must be server-derived: requester ID/session state, asset owner, asset ID, action, audience, recipient/follow relationship, block/suspension state, permission version, expiry and any purchase/unlock record. Never trust owner ID, audience or entitlement supplied by the browser.

Evaluate each action independently:
- `view_preview`
- `view_original`
- `download_preview`
- `download_original`
- `copy_prompt`
- `save_reference`
- `repost`
- `embed`
- `remix`
- `commercial_use`
- `share_link`

Audience choices: `private`, `selected_users`, `followers`, `unlisted_link`, `public`. New records default to `private`. An unlisted link is a revocable bearer grant with an unguessable token, narrow action scope, expiry and rate limit. Profile privacy, collection privacy, project privacy, character privacy, prompt privacy and individual asset privacy are separate policies.

## Prompt origin and protection

Prompt text, negative prompt, source references, seeds, hidden settings, character notes and private filenames remain private by default even when the output is public. The creator chooses the origin declaration:
- written by creator;
- creator-written with AI assistance;
- AI-generated then creator-edited;
- AI-generated mostly unedited;
- adapted from template/source;
- collaborative/mixed;
- unknown/not declared.

Do not use an AI detector to decide who authored a prompt. Prompt visibility (hidden/summary/excerpt/full) and reuse rights (view/copy/template/adapt/remix/commercial use/attribution) are independent. Keep prompt versions and declarations in private owner-scoped records; avoid storing full chat transcripts merely to prove origin.

## Non-destructive implementation order

1. Freeze public publishing until the selected generation/media PR chain and live schema are reconciled.
2. Add tests around current private owner serializers and prove a second account, guest and anonymous request cannot access assets/jobs/prompts by guessed IDs or Storage paths.
3. Define canonical asset and prompt-version records without duplicating `media_assets`; reconcile the existing `studio_characters` table before adopting PR #39.
4. Add versioned permission policies and an append-only permission event log through a reviewed additive migration only after the live migration ledger is checked.
5. Implement the policy evaluator and explicit serializers; keep the current private gallery behavior intact.
6. Add separate preview derivatives and delivery endpoints; do not return Storage service credentials or permanent object paths.
7. Add revoke/expiry/cache tests, then a small staging-only publishing pilot.
8. Only after owner approval, separately approve production migration, deployment and public feature enablement.

## Release-blocking acceptance tests

- Owner A can read their private asset, prompt and generation history; owner B, guest, blocked user and unauthenticated caller cannot.
- Public output cards contain no prompt, negative prompt, private settings, project/scene/character data, object path or original signed URL.
- Public preview does not imply original view/download, prompt copy, remix, repost, embed or commercial use.
- Every permission is checked server-side on every request, including direct Storage/signed URL issuance and exports.
- Revoking permission blocks future API access; expired/revoked unlisted links fail; cached previews are purged or expire within a documented bound.
- A public image does not expose its source character, collection, project or other linked assets.
- Prompt origin declaration and prompt versions are creator-controlled, immutable as history, and never inferred by detector.
- PNG/JPEG/WebP signature validation rejects MIME spoofing and malformed content.
- Real staging Storage round-trip, two-account denial, expired signed URL and account-switch tests pass.
- Video, music, speech, avatar and 3D each pass the same policy suite before being called integrated.

## Conclusion

The candidate work has a useful foundation for **private, owner-scoped generation history and image reuse**. It does not yet implement the creator-controlled social publishing system requested. Preserve the current private behavior; do not expose gallery/job serializers publicly. The next implementation should be one permission evaluator plus separate private-owner and public-preview serializers, not scattered frontend hiding.
