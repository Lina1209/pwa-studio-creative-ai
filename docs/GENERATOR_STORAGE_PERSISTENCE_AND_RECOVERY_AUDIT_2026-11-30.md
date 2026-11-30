# Generator-to-Storage and Media Asset Persistence Audit — 2026-11-30

## Scope

Read-only inspection of generator services in `feature/studio-generators-foundation` and the compatibility follow-up in PR #54 branch `fix/generator-media-legacy-compat-2026-11-30`.

Reviewed:
- `image_service.py`, `video_service.py`, `music_service.py`, `speech_service.py`;
- provider adapters for Gemini image/video, Google Lyria, and Gemini TTS;
- `generation_service.py` job creation/list/status helpers;
- PR #54 `media_asset_compat.py` and its call sites;
- live schema evidence already captured in the production reconciliation audit.

No production API call, provider request, Storage upload, database mutation, grant change, secret change, merge, or deployment was performed.

## Executive conclusion

**The generator services are not compatible with the currently verified live database schema and must remain disabled/unmerged.** The generator branch writes to a `generation_jobs` table and a normalized `media_assets` shape that are not present in the verified live schema. PR #54 correctly adds the three required legacy fields (`file_name`, `file_type`, `storage_path`) but does not solve the missing normalized columns or the absent generation-job table.

The code contains useful privacy-positive patterns—server-derived owner folder paths, private `studio-media` bucket, service-role credentials kept server-side, owner-scoped REST filters, and one-hour signed URLs—but these do not make the end-to-end flow production-ready. A successful provider response can still be lost or billed without a durable completion path, and a saved media row cannot currently be created against the live schema.

## 1. Live schema compatibility: release blocker

The verified live `public.media_assets` columns are:
`id, owner_id, project_id, file_name, file_type, storage_path, metadata, created_at`.

The verified live schema does not include:
- `generation_job_id`
- `kind`
- `bucket_id`
- `object_path`
- `mime_type`
- `file_size_bytes`
- `duration_seconds`

The generator candidate's asset insert bodies use the normalized fields above. They also omit the required legacy `file_name`, `file_type`, and `storage_path` fields.

PR #54 adds `legacy_media_asset_fields(object_path, mime_type)`, which safely derives:
- `file_name` from the generated basename;
- `file_type` from the provider MIME;
- `storage_path` from the server-generated object path.

That fixes the three missing legacy values, but the PR #54 call sites still send normalized fields that do not exist in the verified live table. It is therefore **partial compatibility, not a complete live-schema adapter**. Against the verified live schema, PostgREST will reject the unknown columns even after the legacy helper is included.

Separately, the generator services call REST endpoints on `generation_jobs`. No live `generation_jobs` table was found in the production schema audit. The candidate migration that introduces it has not been proven against a disposable clone of the actual production schema and is not authorized for production.

**Decision:** do not merge PR #54 as a claim of end-to-end schema compatibility; do not apply the candidate generator migrations to production.

## 2. Per-modality persistence path

| Modality | Provider execution | Storage path | Asset row | Main blocker |
|---|---|---|---|---|
| Image | Synchronous Gemini call in the HTTP request | Server uploads PNG/JPEG/WebP to private `studio-media` | Inserts `media_assets` with normalized fields | Missing live `generation_jobs`; incompatible media columns; synchronous long request |
| Video | Starts provider background interaction; user/browser polls status route | Poll request retrieves inline MP4 and uploads it to private `studio-media` | Inserts normalized video asset row | Completion depends on polling; no independent durable worker/recovery; same schema blockers |
| Music | Synchronous Lyria call in HTTP request | Server uploads MP3 to private `studio-media` | Inserts normalized audio asset row | Long synchronous request; same schema blockers |
| Speech | Synchronous Gemini TTS call in HTTP request | Server uploads WAV to private `studio-media` | Inserts normalized audio asset row | Long synchronous request; same schema blockers |

### Image
- The server derives an object path under `{verified_owner_uuid}/images/{random_uuid}.{extension}`.
- It uploads to the private `studio-media` bucket and requests a signed URL with a one-hour expiry.
- It writes prompt/model/format/reference digest and estimate data into asset metadata.
- The reference image is decoded and size-limited (5 MiB) and is sent to the provider for that request; the job stores its digest and MIME, not the original base64.
- The image is generated inside the request handler (provider timeout up to 180 seconds), not by a durable worker.

### Video
- The server derives an owner-scoped random object path under `{owner_uuid}/videos/`.
- It starts a background provider interaction and persists the provider interaction ID in the generation job.
- The browser status endpoint calls the provider status API. When it sees completion, that same user request extracts the inline MP4, uploads it, inserts the media row, and marks the job succeeded.
- If the user closes the browser or stops polling, there is no separately deployed worker in this branch to finish the job and persist the asset. Provider-side work may complete while the studio never records the finished file.
- The provider status call is retried only when the client asks again; no scheduled recovery or reconciliation loop was verified.

### Music and speech
- Both execute provider calls in the API request path, then upload the output and create an asset row.
- Music stores prompt and returned lyrics in asset metadata.
- Speech stores transcript, voice, and language code in asset metadata.
- Both return a signed URL with one-hour expiry. The signed URL is not the canonical asset identity and must never be stored as the durable media URL.

## 3. Storage and privacy controls: good foundations, incomplete lifecycle

### Positive controls observed
- The Gemini/Lyria/TTS provider keys and Supabase service-role key are read from server settings; no browser-side service-role key is used in these services.
- The object bucket used is `studio-media`, already verified as private.
- Object paths are generated by trusted server code and start with the authenticated user's UUID.
- REST reads and updates filter by `owner_id` as well as the job ID where applicable.
- Signed URLs are time-limited to one hour.
- Provider reference images are limited to PNG/JPEG/WebP and 5 MiB; provider outputs have modality-specific upper byte limits.
- Errors returned to the browser are generally sanitized instead of exposing raw provider or PostgREST response bodies.

### Gaps before release
1. **No canonical media schema:** current live media table cannot store the fields the services write.
2. **No verified job table:** job create/list/update calls cannot be assumed to work in production.
3. **No durable worker:** image/music/speech run synchronously; video completion depends on browser polling.
4. **Non-atomic lifecycle:** provider call, object upload, asset insert, and job completion are separate network operations. Cleanup is best-effort and can itself fail. A crash between steps can leave orphaned objects, incomplete jobs, or a paid provider operation with no completed asset.
5. **Quote replay/race:** modality quote IDs are deterministic hashes of the same prompt/settings, with no nonce or expiry. The service checks whether a quote has already been used and then creates a job in a separate operation. Identical content can become permanently non-repeatable for that owner, while concurrent requests can pass the read-before-create check together. A server-signed, expiring, owner-bound quote plus atomic one-time admission is required.
6. **No credit hold/refund:** provider charge confirmation is a boolean in the request; there is no integrated customer credit reservation, provider budget reservation, append-only ledger, or reliable refund/reconciliation path in this candidate flow.
7. **Estimated versus actual costs:** PR #54 removes some incorrect estimated-to-actual assignments for image/music, but provider actual-cost evidence is still incomplete. Speech records an estimate range and no verified actual charge. Video actual cost may remain null when token usage is absent. A successful provider response is not a billing receipt.
8. **No output signature verification:** provider MIME labels and base64 decoding are checked, but file magic/container signatures are not independently validated. MIME alone is not proof of content type.
9. **No metadata stripping/derivatives:** images/audio/video are stored as provider output without a verified metadata-scrubbing or thumbnail/transcode pipeline.
10. **Prompt privacy:** prompts/transcripts/lyrics are written into asset metadata. Keep them private and return them only through a separately authorized prompt field; never include them in public gallery cards by default.
11. **URL handling:** one-hour signed URLs are appropriate as temporary bearer links, but they must not be persisted as canonical URLs, logged, placed in public metadata, or cached in long-lived browser storage. The UI must request a fresh URL after ownership checks.
12. **Missing recovery state:** no reconciler was verified for provider success + upload failure, uploaded object + metadata failure, or job stuck in processing.

## 4. Cost/consent and operational concerns

- The UI's explicit checkbox is a useful consent affordance, but the server's `confirm_provider_charge` boolean is not a financial reservation or an atomic authorization.
- Image/music/speech service flows invoke the provider after that boolean reaches the route; they do not first reserve the user's platform credits or enforce a maximum debit through a durable ledger.
- Video starts a paid provider interaction in the request handler after its quote check.
- The quote check is not atomic with job creation and has no explicit expiry or unique nonce.
- The service sets estimated cost fields before or around provider execution. Do not treat estimates as actual provider spend or customer charges.
- Rate limits are read-before-create counts against recent job rows, not an atomic quota reservation; concurrent requests can exceed the intended caps.

## 5. Recommended production-safe architecture

1. **Schema adapter first:** settle one canonical `media_assets` model that preserves legacy fields and has normalized fields, plus a reviewed migration baseline and backfill. Validate against a disposable database cloned from the live schema—not only a clean empty PostgreSQL database.
2. **Job/quote admission:** use server-signed, expiring, owner-bound quotes and idempotency keys. Atomically consume quote, reserve customer credits/provider budget, create job and outbox record. No browser-supplied authoritative price.
3. **Worker only:** a separately deployed worker claims jobs using leases, calls providers, uploads private objects, verifies file signatures, creates the canonical asset row, and settles/release holds. HTTP routes only create/read/cancel jobs.
4. **Provider adapters:** start with one modality (image) and a mocked provider. Add video, music, and speech only after each has worker, timeout, retry, cancellation, cost evidence, and recovery tests.
5. **Private media API:** gallery lists canonical assets by verified owner with cursor pagination. Preview/download routes recheck owner/permissions and mint fresh short-lived URLs.
6. **Reconciler:** periodically find expired leases, stale processing jobs, uploaded-but-unregistered objects, and provider-completed jobs without assets; recover or mark with auditable terminal states.
7. **Acceptance testing:** cross-owner access, URL expiry, object cleanup, concurrent duplicate quotes, repeated identical prompts, provider timeout, API restart, client disconnect, malformed output bytes, cost settlement, refund, and retries.

## 6. Gate decision

- **Image:** not production-ready; best first modality after schema + atomic admission + worker foundation.
- **Video:** not production-ready; browser polling must not own completion.
- **Music:** not production-ready; synchronous long provider call and no durable settlement.
- **Speech:** not production-ready; synchronous long provider call and missing actual-cost settlement.
- **PR #54:** useful partial legacy compatibility helper; does not make generator writes compatible with the verified live schema.
- **Current action:** documentation-only. Keep generator routes disabled/unmerged and all production resources unchanged.
