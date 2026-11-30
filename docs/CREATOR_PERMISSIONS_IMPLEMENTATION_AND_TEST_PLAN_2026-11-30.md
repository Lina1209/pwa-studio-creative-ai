# Creator permissions — implementation and verification plan
Date: 2026-11-30
Status: engineering plan only. No application code, database schema, Storage, secrets, deployment or creator media changed.

## Purpose and release boundary

Convert the unified permission blueprint into a safe implementation sequence. The first deliverable is proof that existing private creator content stays private across account boundaries and that private owner responses cannot be reused as public responses.

Public publishing, prompt disclosure, original downloads, remix, embed and paid unlock remain disabled until their gates pass. Existing owner-only functionality must continue to work.

## 1. Blocking source-of-truth inventory

Before writing a migration or changing a route, capture evidence for:

1. Exact production Supabase project identity and environment separation. Do not infer it from a host prefix.
2. Applied migration history from the live project and migration files on the selected integration branch.
3. Existing tables, columns, indexes, constraints, triggers, functions and grants for media assets, generation jobs, projects, characters, collections, profiles, blocks, reports, suspensions and audit events.
4. RLS policies and grants for every table used by an authorization decision.
5. Storage bucket names, public/private flags, object path conventions, Storage object policies and signed-URL behavior.
6. Actual route inventory for owner gallery, job history, image references, character references, scene handoff, project load/save, download/export and any public endpoints.
7. Exact source SHAs for the selected base branch and every candidate PR being integrated.

Do not apply candidate migrations to production as a discovery technique. Use schema-only read access or a disposable staging project. Preserve already-applied migration filenames and checksums. Resolve duplicate migration prefixes and incompatible candidate schemas before deployment.

Inventory output must include a redacted environment fingerprint, applied migration versions/checksums, canonical table/column map, RLS/Storage policy matrix, route-to-resource/action map, candidate PR dependency graph and unresolved discrepancies with disposition. If live migration history or Storage policies cannot be read, mark the gate BLOCKED.

## 2. Canonical authorization contract

Use one canonical resource resolver and one server-side policy decision point (PDP). Do not create parallel asset registries or trust browser-supplied ownership/visibility.

Each request resolves server-side: resource type and stable ID; owner; canonical storage object or derivative; current policy version (missing policy means private); moderation/suspension/block state; requester identity and relationship facts.

Reject mismatched owner/resource/storage paths. Never accept owner_id, user_id, bucket, object path, audience, is_public, allowed actions, follower status, plan entitlement or moderation state as authoritative client input.

### Independent action matrix

| Capability | Required action | Default |
|---|---|---|
| Owner gallery/history | owner-only private read | owner |
| Visitor creator card/preview | view_preview | denied |
| Original/high-resolution file | view_original | denied |
| Preview download | download_preview | denied |
| Original download | download_original | denied |
| Prompt summary/full prompt | view_prompt_summary / view_prompt_full | denied |
| Copy prompt | copy_prompt | denied |
| Use asset as another project's reference | save_reference | denied |
| Repost / embed / remix | repost / embed / remix | denied |
| Commercial use | commercial_use | denied |
| Create/revoke share link | share_link | owner confirmation |
| Change policy | manage_permissions | owner or audited moderator workflow |

A grant for one action never implies a grant for another.

## 3. Implementation sequence

### Milestone 0 — preserve private behavior
- Add regression tests around current owner gallery and generation history.
- Add two-account, guest and anonymous fixtures.
- Record current owner-only API response shapes.
- Confirm private Storage objects cannot be fetched anonymously.
- Do not add public routes or change existing media records.

Exit: owner access still works; all other identities are denied; unauthenticated responses contain no prompt or storage metadata.

### Milestone 1 — safe response boundaries
- Keep a private owner serializer for authenticated owners.
- Add a separate public-preview allowlist serializer, initially unused by public routes.
- Add recursive response-leak tests for prompts, negative prompts, provider settings, seeds, storage paths, signed URLs, private IDs, project/scene/character references, email and arbitrary JSON metadata.
- Validate media type, file signature, declared MIME, size and duration independently of filename extension.
- Redact bearer URLs, tokens, prompts and private object paths from logs and analytics.

Exit: serializers are tested in isolation; public publishing remains disabled.

### Milestone 2 — policy persistence and PDP
Only after Milestones 0 and 1 and the live inventory gate pass:
- Prepare one additive migration against the reconciled canonical schema.
- Add versioned resource policies, explicit selected-user grants, hashed scoped share-link grants and append-only policy events.
- Add foreign keys, uniqueness/idempotency constraints and indexes for resource identity, owner and expiry/revocation.
- Enforce RLS as defence in depth; keep the PDP as the central action decision.
- Implement deny-by-default authorization with stable reason codes.
- Treat missing policy, missing relationship data, timeout, database error or malformed identity as deny.
- Moderation hold, suspension, block and legal hold override all positive grants.
- Never store raw share-link tokens, full prompts or secrets in audit events.

Exit: unit and real PostgreSQL integration tests pass; policy reads are current; revocation blocks the next request.

### Milestone 3 — image-only staging preview pilot
- Keep original objects private.
- Generate a separate preview derivative; strip hidden metadata and validate content signature.
- Deliver preview only after view_preview authorization.
- Use a dedicated public-preview serializer and CDN cache policy with purge/short TTL.
- Never expose original signed URLs or private Storage paths.
- Run real two-account tests against staging Storage, not mocked Storage alone.

Exit: image-only staging pilot passes the complete matrix. Production launch requires separate owner approval.

### Milestone 4 — independent action controls and social features
Implement selected-user, follower and unlisted-link audiences only after the preview pilot. Add independent controls for download, prompt disclosure/copy, reference use, repost, embed, remix and commercial use. Include creator-visible permission history and revocation, abuse reports, appeals, moderation and least-privilege audit.

Exit: every action can be granted and revoked independently; cache invalidation and link revocation are verified.

### Milestone 5 — modality-by-modality integration
Image tests do not prove the whole studio is protected. Repeat the full policy and delivery suite independently for:
- video and rendered exports;
- music and sound effects;
- speech and voice recordings;
- avatars and character assets;
- 3D models and textures;
- project/scene packages and downloadable bundles.

Each modality needs a documented owner, route inventory, serializer, storage strategy, preview derivative, metadata stripping, authorization tests and real staging round-trip.

### Milestone 6 — paid access (separate release)
Paid downloads or prompt unlocks remain disabled until payment and finance controls are production-ready. Require server-side quote, explicit user confirmation, idempotent reserve/capture, delivery verification, failure release/refund, processor evidence and reconciliation. Internal Studio Credits are not creator cash earnings or royalties. Creator payouts require separate marketplace PSP, KYC/AML, tax/legal and payout-ledger readiness.

## 4. Minimum test suite

Fixtures: owner A; unrelated user B; selected recipient C; accepted follower D; blocked user E; suspended user F; anonymous visitor; expired/revoked link; moderator with narrowly scoped moderation permission.

| ID | Scenario | Expected result |
|---|---|---|
| AUTH-01 | New resource has no policy row | owner only; others denied |
| AUTH-02 | Owner reads own resource | allowed for owner UI only |
| AUTH-03 | User B guesses resource ID | deny without existence leak |
| AUTH-04 | Guest/anonymous requests private preview | deny |
| AUTH-05 | Preview grant, request original | deny |
| AUTH-06 | Preview grant, request original download | deny |
| AUTH-07 | Preview grant, request full prompt/copy | deny |
| AUTH-08 | Preview grant, request reference/repost/embed/remix | deny |
| AUTH-09 | Selected-user grant to C | C gets exact action; B denied |
| AUTH-10 | Follower grant | accepted follower allowed; non-follower denied |
| AUTH-11 | Blocked E has otherwise valid grant | deny |
| AUTH-12 | Suspended F or moderation-held resource | deny |
| AUTH-13 | Expired/revoked link token | deny immediately |
| AUTH-14 | Link token at rest/in logs | only hash stored; raw token absent |
| AUTH-15 | Policy DB/relationship lookup unavailable | fail closed |
| AUTH-16 | Client forges owner_id/audience/action list | ignored; server values win |
| SER-01 | Public preview serialization | allowlist only; no prompt, paths or private IDs |
| SER-02 | Non-owner calls private owner serializer | deny before serialization |
| SER-03 | Signed URL appears in logs/referrer/analytics | test fails |
| SER-04 | EXIF/audio metadata contains private data | stripped from preview or delivery denied |
| FILE-01 | MIME/extension mismatch or invalid signature | reject |
| FILE-02 | Oversize, malformed or unsupported media | reject safely |
| REV-01 | Owner revokes permission | next request denied; policy version increments |
| REV-02 | Cached preview after revocation | purge or bounded TTL verified |
| LINK-01 | Link scope, expiry and use limit | exact resource/action only |
| PROJECT-01 | Public render references private scene/character | no recursive disclosure |
| PROJECT-02 | Shared collection contains private asset | private asset stays inaccessible |
| AUDIT-01 | Policy change/moderator override | append-only actor/action/version/time/correlation |
| FIN-01 | Preview viewed | no wallet hold or charge |
| FIN-02 | Paid unlock without confirmation | no charge |
| FIN-03 | Duplicate unlock request | idempotent; no double charge |
| FIN-04 | Charge succeeds, delivery fails | documented release/refund and reconciliation |
| MOD-01 | Report/appeal/moderation transition | decision follows audited state |
| MOD-02 | Moderator opens private content without case/permission | deny and audit |

### Required test layers
- Pure unit tests for action matrix and deny precedence.
- API tests for identity, resource resolution and serializer boundaries.
- PostgreSQL integration tests for policy rows, RLS, constraints, transactions and revocation.
- Storage integration tests using real private staging objects and two independent accounts.
- Browser/mobile tests for account switching, cached URLs, logout, offline state and device-local drafts.
- Per-modality provider tests for generated outputs and metadata.
- Security tests for IDOR, enumeration, SSRF-safe imports, MIME confusion, token leakage and rate limiting.

Mocks cannot satisfy PostgreSQL, Storage, provider or end-to-end release gates.

## 5. Rollback and incident handling

Feature flags default off for public publishing, prompt disclosure, original downloads, share links, remix and paid unlock. Rollback disables new sharing actions; it must not delete user assets, prompts, policies or audit history. Avoid destructive rollback migrations; prefer forward repair. Preserve creator media and generation history during every repair.

If a privacy leak is detected: disable the affected action, revoke exposed links, purge caches where possible, preserve incident evidence, notify the owner through the approved process and document scope. Do not claim already downloaded copies can be recalled.

## 6. Release evidence checklist

A milestone is not complete until its PR contains:
- exact tested commit SHA;
- CI run links and green results;
- migration inventory and disposable-DB result where applicable;
- two-account and guest test results;
- real staging Storage result where applicable;
- per-modality test result;
- security review and known limitations;
- rollback/feature-flag instructions;
- owner sign-off for any public or paid capability.

**Current status:** design and verification plan only. Production sharing, policy schema changes, payment behavior and media access remain untouched.
