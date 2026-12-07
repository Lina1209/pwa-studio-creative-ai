# Media library quota, deletion and recovery plan

Status: design/audit only. No production database or Storage changes have been made.

## Verified current behavior

- The authenticated upload API accepts the allowlisted image, audio and video MIME types and caps a single upload at 50 MiB.
- Upload bytes are copied into a bounded temporary snapshot, signature-checked, then that exact snapshot is sent to the private `studio-media` bucket.
- A media metadata row is inserted after Storage upload. On an upload or metadata failure, the service attempts a compensating Storage DELETE; failure is logged, but there is no confirmed durable retry worker.
- The canonical media listing and protected preview/download are owner-scoped. Signed-URL refresh, character-reference lookup, saved-image gallery, favorites, collection insertion, and image-version insertion are also owner-scoped and apply the same visibility filter: rows whose `metadata.deletion_status` is neither null nor active are hidden.
- The canonical media listing and saved-image gallery return asset IDs and metadata only. Saved-image thumbnails, open/download links, image-generation results, favorites, collections and image versions use the authenticated private preview endpoint; the browser does not receive signed Storage URLs from these flows. A repository-wide frontend/backend audit found no remaining in-repository caller of the separate legacy signed-URL refresh endpoint. The endpoint remains available for older external clients; remove it only after an explicit deprecation window and compatibility review.
- No media-specific durable upload rate limit, aggregate per-owner storage quota, reservation ledger, complete asset-delete endpoint, or confirmed orphan-reconciliation worker was found in the inspected code.
- The 50 MiB application cap is lower than the 100 MiB bucket cap in migration 0005. Keep the application limit authoritative unless product requirements deliberately change it.
- Image validation currently checks declared MIME against file signatures. It does not decode images, impose pixel/frame limits, scan malware, or sanitize EXIF metadata. Pillow is not currently listed in `backend/requirements.txt`.

## Confirmed relational dependencies

Migrations declare these foreign keys to `public.media_assets`:

- `character_media_references.asset_id` (migration 0023)
- `studio_character_references.asset_id` (migration 0022)
- `media_asset_favorites.asset_id` (migration 0019)
- `media_asset_collection_items.asset_id` (migration 0020)
- `media_asset_versions.asset_id` (migration 0021)
- `generation_jobs` has the reverse relationship only if a deployment schema adds one; migration 0013 defines `media_assets.generation_job_id -> generation_jobs.id`, not the other way around.

The declared asset foreign keys use `ON DELETE CASCADE`. A physical DELETE from `media_assets` therefore destroys these relationships. It must not be the normal user-facing delete operation.

Mini Cinema movie projects also serialize character/reference asset IDs inside JSONB project snapshots. Those references are not discoverable through PostgreSQL foreign-key metadata and can survive independently of the relational rows. Historical snapshots must be considered before any destructive cleanup.

## Recommended implementation sequence

### 0. Schema preflight — required before migrations

Run `supabase/diagnostics/inspect_media_asset_dependencies.sql` in the intended primary project's SQL Editor and save the output. Confirm:
- actual columns and nullability for `media_assets`;
- all live foreign keys and delete actions;
- indexes and row counts;
- missing canonical `file_name`, `file_type`, or `storage_path` values;
- recorded per-owner byte totals.

Do not apply migrations 0023/0024 until this output is reviewed. Migration 0024 intentionally aborts when canonical fields are missing. Migration 0023 only backfills legacy `object_path`/`mime_type` when both columns exist; on a materially different schema, canonical fields may remain null and 0024 will stop.

### 1. Durable quota reservation

Use a database-backed reservation ledger and a SECURITY DEFINER RPC, not a process-local counter.

The reservation transaction should:
1. Validate owner, requested byte count, asset count and configured plan limits.
2. Serialize concurrent reservations per owner using a transaction-scoped advisory lock (or a locked owner quota row).
3. Sum active asset bytes/count plus unexpired in-flight reservations.
4. Reject if the new reservation would exceed either limit.
5. Insert a reservation with a bounded expiry and unique request/idempotency key.

After Storage and metadata insert succeed, finalize the reservation against the new asset row. On any failure, release it. A periodic recovery task must expire abandoned reservations after worker crashes. The reservation must remain counted until finalization/release, preventing concurrent uploads from oversubscribing quota.

Rate limiting should be a separate durable rolling-window counter (owner and optionally IP), with an atomic RPC. Do not couple request-rate policy to byte quota. Decide limits by subscription tier only after product pricing and guest policy are confirmed.

The existing migration 0018 RPC, reserve_image_generation_slot, is not a storage-quota primitive: it reserves one of five image-generation attempts per rolling 24 hours, including failed attempts. It does not reserve bytes or asset counts, has no finalize/release lifecycle, and cannot prevent storage quota oversubscription. The guest chat quota RPC is likewise endpoint-request limiting, not media storage accounting. Reuse neither as-is for media uploads.

### 2. Soft deletion and reference-safe lifecycle

Expose an owner-scoped delete request that marks metadata as `deletion_status = 'pending'`, records request time and an opaque reason/code, and immediately hides the asset from ordinary listing/preview/download. Do not delete the row or Storage object in the request.

A durable cleanup worker should:
- claim pending items with row locking / `SKIP LOCKED`;
- check declared FK dependencies and known application references;
- check Mini Cinema project snapshots and other JSONB references where feasible;
- retain or detach favorites/collections/version records according to explicit product policy;
- delete the Storage object only after the reference policy permits it;
- mark success as completed; retry transient failures with bounded backoff;
- mark exhausted failures as dead_letter and alert the owner/admin without exposing internal paths;
- preserve an audit trail and support safe restore before physical cleanup.

Because declared FKs currently cascade, do not physically delete the media row until all dependent records have been intentionally handled. Prefer retaining a tombstone row for audit and idempotency; a later retention/purge policy can be designed separately.

### 3. Image validation hardening

Before adding dependencies, confirm deployment/runtime support. If Pillow is introduced:
- decode from the already bounded immutable snapshot;
- enforce pixel-count, dimensions and animation-frame limits;
- verify decoded format agrees with declared MIME;
- preserve supported animated GIF behavior;
- reject truncated/corrupt images;
- consider stripping metadata only on a derivative, never silently overwrite the original;
- keep video/audio parsing limits separate from image limits.

This is not a malware scanner. Do not describe it as one.

### 4. Streaming limit correctness

Preview/download pre-check Content-Length when present and count streamed bytes independently. Preview rejects malformed Content-Length before response start and does not forward Content-Length to the browser, because an upstream value may be inaccurate. If a stream without a usable length exceeds 50 MiB after response headers have been sent, the upstream stream is closed and the response is terminated; a clean HTTP 413 cannot reliably be returned at that point, so the client may receive a truncated response. Regression tests cover unknown and malformed preview lengths and over-limit download streaming. Real HTTP/browser behavior still needs isolated staging verification.

### 5. Required verification before release

- Migration chain tested from a clean disposable Supabase-compatible database and from a representative legacy schema.
- Concurrent reservation tests proving no quota oversubscription.
- Failure-injection tests for Storage success / metadata failure, timeout ambiguity, reservation expiry and cleanup retry.
- Two-owner tests proving no cross-account list, preview, download, delete or quota leakage.
- Reference-retention tests covering character references, favorites, collections, image versions and archived Mini Cinema snapshots.
- Real private Storage upload/list/preview/download/delete roundtrip in isolated staging.
- Browser tests for account switching and preview lifecycle.
- No production deployment or migration until explicitly approved.

## Current decision

Do not implement physical deletion or quota writes against the live database yet. The next safe coding step is to add isolated service/unit tests and migration drafts only after the actual schema diagnostic output has been reviewed.