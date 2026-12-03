# Unified server-side permission evaluator — implementation blueprint
Date: 2026-11-30
Status: design and test contract only. No application code, schema, deployment or production data changed.

## Decision

Implement one server-side policy decision point (PDP) for all creative assets and prompt versions. The browser may request an action, but it never decides whether that action is allowed. Every delivery, export, share-link, prompt, reference, remix and embed route must call the same evaluator.

Do not implement a second media registry. Reconcile the selected `media_assets` candidate with live schema first. Preserve the existing private gallery and private owner history. The first implementation milestone is private-by-default authorization and explicit serializers; public publishing comes later.

## 1. Canonical authorization vocabulary

### Resource types
- `asset`: one image, video, audio track, speech recording, avatar, 3D file or render.
- `prompt_version`: immutable prompt revision, including negative prompt and hidden generation settings.
- `project`: script, scenes, timeline, cast, notes and project metadata.
- `character`: creator character profile and reference assets.
- `collection`: a private or shared grouping; membership does not grant access to the source resource.

### Actions (independent grants)
`view_preview`, `view_original`, `download_preview`, `download_original`, `view_prompt_summary`, `view_prompt_full`, `copy_prompt`, `save_reference`, `repost`, `embed`, `remix`, `commercial_use`, `share_link`, `manage_permissions`.

No action implies another. In particular, `view_preview` does not imply original access, download, prompt access, save-reference, remix or commercial use.

### Audience
- `private` — owner only.
- `selected_users` — explicit recipient grants.
- `followers` — accepted followers only; blocked relationships always deny.
- `unlisted_link` — unguessable revocable bearer grant, action-scoped and expiring.
- `public` — any eligible viewer, subject to action grants.

New assets and prompts start as `private`. Guests may only view explicitly public previews. No default public profile, collection or prompt.

## 2. Policy record (conceptual, not yet a migration)

One versioned policy per resource:
- resource_type, resource_id, owner_id;
- policy_version (monotonically increasing);
- audience;
- allowed_actions (validated enum array);
- optional allowed_user_ids / follower requirement;
- optional starts_at, expires_at;
- optional credit_unlock configuration (disabled by default);
- created_at, updated_at, revoked_at, revoked_by;
- policy_reason / creator confirmation version.

A separate append-only event log records policy creation, changes, grants, revocations, link creation/revocation, downloads and moderation overrides. Store actor, resource, action, prior/new policy version, timestamp and request correlation ID. Do not store secrets or full prompts in this log.

A link grant must store only a hash of a high-entropy random token, narrow resource/action scope, expiry, revocation state and usage limits. Never store or log the raw token. Do not expose sequential database IDs as link secrets.

## 3. Single policy evaluator contract

Proposed service interface:

```python
authorize(
    requester,             # resolved server-side identity/session
    resource,              # loaded canonical resource + owner
    action,                 # enum; never free-form browser text
    recipient_context,      # server-loaded follow/block/selected-user facts
    link_token=None,        # raw token only in memory; hash lookup server-side
    entitlement_context=None,
    now=utc_now(),
) -> Decision(allowed, reason_code, policy_version, obligations)
```

Required order:
1. Resolve identity; reject malformed/expired sessions.
2. Load the resource by stable ID and verify it is not deleted/quarantined.
3. Check owner access (subject to account suspension and security policy).
4. Load the current policy from the database; absent policy means private.
5. Apply legal hold, moderation restriction, owner suspension, block and safety denies. Deny rules override grants.
6. Evaluate audience: owner, selected recipient, accepted follower, valid link grant or public.
7. Check the exact requested action; no action inheritance.
8. Check expiry, revocation, territory/age/plan conditions where lawfully required.
9. For a credit unlock, validate a current server quote and perform an atomic, idempotent hold/capture only after the user confirms; never charge on preview.
10. Return a minimal decision with reason code and obligations. Never return private policy internals to the requester.

Fail closed if the policy store or identity/relationship lookup is unavailable. Do not silently fall back to public or trust a stale browser cache.

## 4. Route integration rules

All routes must load resource ownership and permissions server-side. Never accept `owner_id`, `visibility`, `allowed_actions`, `is_public`, storage path or entitlement as authoritative browser input.

| Route family | Required policy action |
|---|---|
| Owner gallery / job history | Owner-only path; use private owner serializer. |
| Public creator card / discovery feed | `view_preview`; public allowlist serializer only. |
| Original file / high-resolution delivery | `view_original` or `download_original` respectively. |
| Preview download | `download_preview`; may be allowed while original remains denied. |
| Prompt details / copy button | `view_prompt_summary`, `view_prompt_full` or `copy_prompt`; prompt has its own policy. |
| Image-to-image / character reference | `save_reference` plus source asset authorization. A character reference does not expose the character profile. |
| Repost / embed | `repost` / `embed`; include attribution only if required and granted. |
| Remix / adaptation | `remix`; check input asset and prompt rights, not just output visibility. |
| Project share/export | Separate project permission and per-asset checks; no recursive access from one published render. |
| Admin moderation | Explicit, audited, least-privilege override; no routine admin browsing of private creator works. |

Storage rule: private originals remain in a private bucket. Do not hand out service-role credentials. Signed URLs are short-lived bearer capabilities and may only be issued after authorization for the exact action. Public preview derivatives live separately from originals and must not contain hidden metadata. For high-control private access, prefer authenticated proxy delivery or very short-lived signed URLs with documented leakage limits.

## 5. Separate serializers — mandatory

### Private owner serializer
May return prompt and private settings only after owner authorization. It must return only fields needed by the owner UI.

### Public preview serializer
Explicit allowlist only, e.g.:
- public asset ID (opaque/non-sequential);
- safe preview URL or proxy path;
- creator display name/pseudonym if opted in;
- title, caption, media kind, safe dimensions/duration;
- creator-selected attribution;
- counters that are explicitly public;
- policy version and public action flags.

Must never include:
- full/negative prompt or prompt hash if linkable;
- hidden settings, seeds, provider request/response;
- project/scene/character IDs or private descriptions;
- source/reference image paths or signed URLs;
- original storage path, bucket, service metadata, private filename;
- account email, internal user ID, IP, moderation notes;
- arbitrary JSONB metadata.

Do not build public responses by deleting fields from private responses. Build a new allowlist response from scratch.

## 6. Prompt origin and reuse

Creator selects one declaration:
1. written by creator;
2. creator-written with AI assistance;
3. AI-generated, creator-edited;
4. AI-generated, lightly edited/unedited;
5. adapted from template or third-party source;
6. collaborative/mixed;
7. unknown/not declared.

The platform must not infer authorship using an AI detector. Store declaration history and prompt versions privately. Prompt audience and reuse actions are separate from output audience. Publishing an image/video/song never publishes its prompt. Public prompt summaries are separately authored by the creator.

## 7. Revocation and caching

- Every request checks current policy; browser visibility is not authorization.
- Public previews may be CDN cached only with a bounded TTL and purge mechanism.
- Private signed URLs are short-lived; avoid putting them in analytics, logs, referrer headers, public JSON or project snapshots.
- Revoking a grant blocks future authorization immediately. Existing downloads, screenshots and recordings cannot be recalled; tell creators this plainly.
- Revocation must increment policy_version and invalidate relevant application caches.
- Link token revocation/expiry must be checked on each request, not only when the page first opens.

## 8. Credit unlock and creator earnings separation

If a creator explicitly enables a paid download or prompt unlock:
- public preview, like, follow and share-link actions remain free;
- price, currency, tax and final amount are quoted server-side and shown before confirmation;
- Studio Credits are internal non-cash platform utility and cannot be withdrawn or transferred;
- a credit unlock is not creator cash earnings or royalty;
- creator cash tips/earnings/payouts require separate marketplace PSP, KYC/AML, tax/legal review, settlement and payout ledger;
- atomic idempotency prevents double charge; failed delivery triggers documented release/refund flow;
- no charge for simply viewing a preview.

## 9. Delivery plan and gates

### Phase A — preserve and prove private access
- Freeze public publishing.
- Reconcile migration history and candidate branch stack.
- Add private owner serializer contract and two-account tests.
- Test guest, expired session, blocked account, suspended account and guessed IDs.
- Verify current private Storage bucket policies and direct URL behavior.

### Phase B — policy storage and evaluator
- Design additive migration after live schema inventory.
- Add versioned policy, selected-user grants, link grants and append-only events.
- Implement evaluator with fail-closed behavior and reason codes.
- Add policy unit tests plus PostgreSQL/RLS integration tests.

### Phase C — controlled previews
- Add preview derivative pipeline for every modality.
- Add public allowlist serializer and preview delivery endpoint.
- Test hidden metadata removal, EXIF/audio metadata stripping where appropriate, watermarks and cache purge.
- Start with image-only staging pilot; no public release until owner sign-off.

### Phase D — action-specific sharing
- Add selected users, followers and unlisted links.
- Add separate toggles for original download, prompt display/copy, repost, embed, remix and commercial use.
- Add creator-side revoke/manage screens and audit history.
- Add moderation, abuse reports, appeals and admin least-privilege access.

### Phase E — paid access
- Only after finance source-of-truth, payment provider, legal and refund workflows are production-ready.
- Separate internal credits from creator earnings and cash payouts.
- Pilot one supported market before expanding.

## 10. Mandatory automated and staging tests

1. Private-by-default for new image/video/audio/speech/avatar/3D/prompt/project/character/collection.
2. Owner can view their own content; another account, guest, anonymous and unauthenticated users cannot.
3. Public preview returns only allowlisted fields; scan JSON recursively for prompt, paths, settings, email, private IDs and signed original URLs.
4. Preview permission does not permit original, download, prompt, reference, repost, embed, remix or commercial use.
5. Each action is independently granted and revoked.
6. Block, suspension, moderation hold and expiry override a public or follower grant.
7. Selected-user grants cannot be enumerated or used by another account.
8. Unlisted link is high entropy, hashed at rest, scoped, rate-limited, expiring and revocable.
9. Revocation increments policy version and prevents future API/Storage access; cache purge/TTL is verified.
10. Signed URL leakage tests cover logs, analytics, referrer, HTML source and project snapshots.
11. Prompt provenance declaration is creator-selected and versioned; no detector-derived authorship.
12. Cross-project linking cannot expose characters, scenes, scripts or other media.
13. File signature/MIME/size/duration checks are enforced on upload and delivery.
14. Credit unlock is quoted, confirmed, atomic and idempotent; preview never charges.
15. Staging test runs with two separate accounts and real private Storage objects.
16. Repeat the complete policy suite independently for video, music, speech, avatar and 3D before marking each modality integrated.

## Explicit non-goals

- Do not promise copy-proof media.
- Do not infer author identity or authorship from AI detection.
- Do not automatically download or mirror external URLs.
- Do not publish a whole project because one output was shared.
- Do not give administrators unrestricted access to private creative work.
- Do not enable public sharing, paid unlocks or creator payouts merely because schema/API code exists.

## Current implementation status

This document is a blueprint, not a feature implementation. The reviewed candidate branches currently establish owner-scoped private image generation/gallery/reference behavior but do not yet establish this unified permission evaluator or public creator-sharing system. All rollout phases require fresh branch/CI review and explicit production approval.
