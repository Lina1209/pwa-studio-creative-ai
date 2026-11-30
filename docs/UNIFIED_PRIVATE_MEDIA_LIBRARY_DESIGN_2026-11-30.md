# Unified private media library: canonical model and rollout gates
Date: 2026-11-30
Status: design/audit only; no SQL migration, API change, frontend change, data mutation, Storage operation or deployment performed.

## 1. Decision

PWA Studio should have **one canonical media-asset identity** shared by image, video, audio, speech, exports, character references and future 3D/avatar outputs. Do not create a parallel gallery asset table or a second character/media subsystem.

The existing live `public.media_assets` table is the starting identity, but its current shape is a legacy minimum:
`id, owner_id, project_id, file_name, file_type, storage_path, metadata, created_at`.
It does not currently have the candidate branch's normalized `kind`, `bucket_id`, `object_path`, `generation_job_id`, or `character_id` columns. The live schema also has owner-scoped authenticated write grants/policies. Candidate code that assumes those absent columns is not production-compatible.

**Do not apply candidate migrations as-is.** First design a compatibility migration from the actual live schema and inventory every writer/reader. Preserve existing rows and storage objects.

## 2. Canonical asset record

Keep `media_assets.id` as the stable asset ID. A reviewed future migration should add normalized, nullable-then-backfilled fields rather than replace legacy fields in place:

- `kind`: image | video | audio | speech | document | 3d_model | avatar | export | other.
- `media_role`: original | preview | thumbnail | waveform | poster | transcript | export | reference.
- `bucket_id`: allowlisted private Storage bucket identifier; never accept arbitrary bucket names from clients.
- `object_path`: canonical private object path, owner-scoped and server-generated.
- `mime_type`, `byte_size`, `sha256`, `width`, `height`, `duration_ms`, `codec`, `metadata_stripped_at`.
- `generation_job_id` nullable FK to the canonical generation job.
- `parent_asset_id` nullable self-FK for derivatives/exports.
- `visibility` default private; visibility is not itself a share grant.
- `deleted_at`, `retention_state`, `created_at`, `updated_at`.

Compatibility during rollout:
- Keep writing the required legacy `file_name`, `file_type`, and `storage_path` until every legacy reader is migrated.
- Dual-write legacy and normalized path/MIME fields in one trusted backend transaction.
- Backfill normalized fields from legacy data only after verifying bucket/path mapping; quarantine ambiguous rows for manual review.
- Add constraints only after backfill validation. Never infer MIME from file extension alone.
- Avoid storing signed URLs. Store only bucket + object path and mint short-lived signed URLs on authorized download.

## 3. Related records (not duplicated assets)

| Record | Purpose | Key rules |
|---|---|---|
| `media_asset_derivatives` | Preview, thumbnail, waveform, poster, safe transcoded copy | Each derivative points to one parent asset; private by default; processing is idempotent. |
| `media_asset_versions` | User-visible revisions/version lineage | Same logical work can have versions without overwriting originals; immutable source hash and parent links. |
| `media_collections` + `media_collection_items` | Private folders/collections | Owner-scoped; adding one item never changes asset visibility. |
| `media_favorites` | Owner's saved/favorite assets | Unique (owner, asset); never a public like counter. |
| `media_asset_permissions` | Explicit grants for view, preview, download, prompt view/copy, reference use, remix, repost, embed, commercial use | One asset at a time; grantor must own asset or hold delegation; recipient/scope/expiry/revocation tracked. |
| `media_shares` | Revocable share token/link and its scope | Token stored hashed; expiry and revoke; no public bucket; rate-limit resolution. |
| `media_asset_events` | Security/rights audit trail | Append-only; actor, action, target, reason, timestamp; no raw signed URL or secret. |

These are **proposed names/contracts**, not existing live tables. Reconcile with current tables and migration history before implementation. Do not introduce a second source of truth for assets, characters or prompts.

## 4. Ownership and relationship invariants

1. The authenticated user ID is derived from the verified server token. Never accept `owner_id` as authoritative from browser JSON.
2. Every asset belongs to exactly one owner. Project, scene, character and asset links must be same-owner relationships enforced in trusted backend code and, where practical, composite foreign keys.
3. A foreign key to `projects(id)` alone does not prove the project has the same owner as the asset. The live `scenes.project_id` relationship has this exact gap; validate both owners in the server before linking and design a reviewed database-level same-owner constraint.
4. Character reference links do not grant permission to publish or download the referenced media. Resolve reference access at use time.
5. Collections, favorites and version groups are private organization features; they do not confer sharing rights.
6. Deleting a project must not silently cascade-delete media the owner expects to retain. Define archive/detach behavior and retention before adding cascades.
7. A user block, suspension, permission revocation or asset deletion must be checked on every new request, including signed URL minting and reference use.

## 5. Privacy and rights model

Default state is private. Each asset gets independent capabilities:

- discover/list;
- view safe preview;
- download original;
- view prompt;
- copy prompt;
- use as generation reference;
- remix/derivative creation;
- repost;
- embed;
- commercial use.

A creator may grant one capability without granting the others. A public card must use a dedicated allowlist serializer and a separate safe derivative. It must never return private prompt text, negative prompt, hidden settings, object path, owner email, moderation notes, internal IDs, provider metadata or signed URL.

**Project privacy is not inherited as a blanket public permission.** Sharing one image does not expose the project, other scenes, characters, source media or prompt history.

AI-assistance/provenance should be represented as optional disclosure metadata (e.g. human-authored, AI-assisted, AI-generated, mixed, unknown) with evidence/source and disclosure policy. Do not claim that a detector can reliably prove authorship. Copyright/licence and AI-provenance are separate fields.

## 6. Storage and file-safety boundary

- Keep original media in private buckets. No public bucket for user originals.
- Use owner-scoped object paths generated by the server; normalize and reject traversal, absolute paths, encoded traversal and unexpected separators.
- Verify actual file signatures and safely decode media; MIME header and filename are not proof.
- Enforce per-modality byte, pixel, duration, frame, archive expansion and decode-time limits before expensive processing.
- Strip EXIF/location and other sensitive metadata from public derivatives; preserve originals privately only when justified.
- Create preview/thumbnail derivatives in a separate private path. Public sharing serves only a sanitized derivative through an authorization-aware route.
- Signed URLs are short-lived bearer credentials. Never persist them in database metadata, logs, analytics, public cards, referrers or long-lived localStorage.
- Deletion is a state machine: mark pending, revoke new access, remove or retain according to policy, verify Storage deletion, then finalize. Retry safely and record orphan cleanup; do not claim deletion if Storage failed.
- Exports and originals remain server-mediated. Never grant broad client access to the exports bucket.

## 7. API contract

All routes require authentication unless explicitly documented as public share resolution.

Private owner endpoints (proposed):
- `GET /api/media` with cursor pagination and filters (kind, project, date, collection, favorite).
- `GET /api/media/{asset_id}` private metadata only.
- `POST /api/media/{asset_id}/download-url` short-lived URL after fresh owner/permission check.
- `PATCH /api/media/{asset_id}` allowlisted metadata only; never owner/path/bucket/hash.
- `POST /api/media/{asset_id}/archive` and `DELETE /api/media/{asset_id}` soft-delete workflow.
- `POST /api/media/collections` and collection item routes.
- `PUT /api/media/{asset_id}/favorite` / `DELETE .../favorite`.
- Version, derivative and reference endpoints use the same asset ID and permission evaluator.

Creator sharing endpoints (proposed):
- create/revoke share; grant/revoke individual capabilities; inspect active grants.
- Public share resolution returns only a safe card and safe derivative.
- No endpoint accepts a client-supplied arbitrary Storage URL or object path.

All write operations validate ownership, same-owner links, allowed fields, current moderation state and audit context server-side. Use cursor pagination, bounded filters, rate limits and generic cross-owner 404 responses.

## 8. Client write boundary

Live owner-only RLS is valuable but is not enough to enforce app business rules. Current live `media_assets` grants/policies allow authenticated owners direct writes. Candidate draft SQL does not yet close this boundary.

Before moving writes:
1. Inventory all browser, backend, admin and worker reads/writes against `media_assets`.
2. Implement backend endpoints and read-back verification.
3. Add tests proving every current screen still works.
4. Only in a separately reviewed migration, remove direct client INSERT/UPDATE/DELETE if all consumers are migrated; keep owner-scoped SELECT only if the response cannot leak private metadata.
5. Use service-role only inside trusted backend/worker; never expose it to browser.

Do not revoke existing grants in production until the consumer inventory and mobile regression tests pass.

## 9. Migration and delivery sequence

**Stage A — read-only inventory (current):** live schema, RLS, grants, Storage buckets, current main API/browser consumers, candidate branch assumptions. Completed in part; the current audit has identified legacy schema mismatch and direct-write risk.

**Stage B — canonical contract:** freeze field names, ownership invariants, permissions matrix, serializer schemas, deletion/retention semantics and migration provenance. This document is the proposal; it is not a migration.

**Stage C — isolated test database:** create a production-schema clone from verified migrations/schema snapshot; test forward migration, backfill, rollback plan, RLS, same-owner constraints and old/new client compatibility. Never use production as the test database.

**Stage D — backend-first compatibility:** dual-read/dual-write adapter, safe serializers, private URL minting, cursor pagination, collection/favorite endpoints and audit events. No public sharing yet.

**Stage E — staged rollout:** feature flag, owner-only test accounts, Android mobile journey, cross-account denial tests, storage roundtrip, retry/restart, large file and malformed file tests. Keep a rollback switch and preserve legacy fields.

**Stage F — creator sharing:** independent capability grants, revocation, expiry, safe derivative pipeline, abuse reports, blocks/suspensions and public serializer. Release only after security review.

**Stage G — client write lockdown:** after all readers/writers are moved and proven, remove direct browser writes in a separate reviewed migration.

## 10. Release acceptance tests

- Owner A can list/read/download own asset; owner B and guest cannot infer its existence.
- Project/scene/character links with a different owner are rejected even if the referenced UUID exists.
- One shared preview does not reveal original, prompt, project, collection, character or sibling assets.
- Each capability is independently enforced; revoke blocks future access and URL minting.
- Signed URL expires at configured time; URL is never cached or logged.
- Cross-account collection/favorite/version/reference manipulation is denied.
- File signature mismatch, malformed payload, decompression bomb, oversize and duration/pixel limits are rejected.
- Duplicate upload and retry are idempotent; upload-success/DB-failure leaves a reconcilable orphan, not a broken public record.
- Delete/retry and restore behavior is tested with actual private Storage.
- Android: gallery paging, previews, background/resume, network loss, low memory, upload/download and account switching.
- No public response contains prompts, object paths, signed URLs, private metadata or moderation details.

## 11. Current blockers and explicit non-actions

- Live schema provenance for several private studio tables is incomplete; migration ledger not identified.
- Candidate generator/media code assumes normalized columns absent from live `media_assets`.
- Existing live direct owner writes must be migrated carefully; not revoked.
- Same-owner relationship integrity needs a database-level design.
- No live provider, Storage roundtrip or worker is proven by this design.
- No public gallery/share capability should be enabled until permission evaluation and safe derivative serialization exist.

No SQL was executed, no migration was created, no production data or Storage object was modified, no secrets changed and no deployment occurred.
