# Generator and creative-library branch audit — 2026-11-30

## Scope
Read-only review of generator and character-library pull requests/branches, compared with current `main` and the live Supabase schema inventory recorded in this PR. No provider requests, database writes, migrations, merges, deployments, or secret changes were made.

Reviewed PR/branch snapshots:
- PR #26 `feature/studio-generators-foundation` (image/video/music/speech services, provider adapters, migration 0013).
- PR #31 `fix/gemini-tts-interactions-api` (speech adapter correction; stacked on #26).
- PR #39 `feature/character-library-v1` (private character library; stacked on gallery/reference work).
- PR #40, #44, #45 (character reference handoff and Mini Cinema scene casting).
- PR #46 `feature/private-image-reference-proxy` (authenticated private-reference proxy; stacked on #45).
- PR #54 `fix/generator-media-legacy-compat-2026-11-30` (legacy media metadata helper).
- PR #2 finance/durable-generation foundation, already audited separately.

All the above feature PRs are open and draft in the inspected snapshot. Their branch stacking matters: they are not independent patches that can safely be merged straight to main.

## Executive conclusion
The repository contains substantial generator and character-library implementation work, but it is not live production functionality. The current main branch does not expose these generator or character routes. The candidate branches still depend on unapplied migrations, have live-schema incompatibilities, and do not demonstrate a complete durable worker + billing + provider + private-media lifecycle. Keep these studios disabled until the blockers below are resolved.

## 1. Generator foundation (#26)

### What exists in code
- Image: Gemini image adapter and quote/confirm flow.
- Video: Gemini asynchronous interaction start/status/result retrieval.
- Music: Google Lyria adapter and quote/confirm flow.
- Speech: Gemini TTS adapter and quote/confirm flow.
- Frontend studio forms and backend routes are present on the feature branch.
- The feature migration creates `generation_jobs` and attempts to create normalized `media_assets` fields.

### Blockers
1. **Migration 0013 is not compatible with the live media_assets table.** It uses `CREATE TABLE IF NOT EXISTS public.media_assets`; when the table already exists, PostgreSQL does not add the candidate columns. The live table has legacy fields `file_name`, `file_type`, `storage_path`, `metadata`; it does not have the candidate normalized fields `kind`, `bucket_id`, `object_path`, `generation_job_id`. Generator queries and inserts use those missing fields. PR #54 adds legacy values but still writes the normalized fields, so it is only a partial compatibility helper, not a live-schema migration or a complete fix.
2. **Required legacy values were omitted in the original generator inserts.** PR #54 correctly identifies the non-null `file_name` requirement and derives `file_name`, `file_type`, `storage_path` from server-generated paths. This fix must remain paired with a separately reviewed schema strategy for normalized fields.
3. **Provider calls occur inside request-path service functions.** Image/music/speech calls synchronously invoke the provider during the HTTP request. Video starts a provider interaction and relies on a later API status check. This is not equivalent to a durable worker/outbox. Client disconnects, Render restarts, timeouts, and retries can leave provider work and job state ambiguous.
4. **Quote IDs are deterministic hashes of request parameters.** In #26, a repeat of the same prompt/settings creates the same quote ID; a read-before-create check is race-prone and not atomic. PR #29 improves image nonce/quota behavior only; it does not replace the complete signed quote + atomic job/outbox/credit-hold admission in PR #2.
5. **Estimates are written as actual provider costs in the generator branch.** Image/music/speech/video services assign estimated quote values to `actual_cost_usd` in paths where authoritative provider billing evidence is not established. Treat estimates and provider-reported actual cost as separate fields; never present an estimate as an actual cost.
6. **Generation job client authority is too broad.** Candidate migration 0013 grants authenticated users SELECT/INSERT/UPDATE/DELETE on `generation_jobs` with owner RLS. A user must not be able to directly rewrite status, provider operation IDs, confirmation, actual costs, or terminal settlement. Job state transitions belong to trusted backend/worker functions.
7. **The generic confirmation route only records consent.** `generation_service.confirm_generation_job` explicitly returns `execution=not_configured` and says no provider was called. This is honest and safe, but the UI must not imply a generation has started or completed.
8. **No production proof.** No live provider call, storage roundtrip, durable worker deployment, idempotent provider retry/reconciliation, or two-account end-to-end test was found in the inspected evidence.

### PR #31 speech correction
PR #31 changes Gemini TTS request/response parsing to the Interactions API and includes tests. It is still draft and stacked on #26; no live paid request was made. The code has not been proven against the configured Gemini project/model or a real response. Keep speech disabled until model/API contract, voice availability, consent, provider billing, byte validation, and storage are verified in a test project.

## 2. Character library and Mini Cinema links (#39–#46)

### What exists in code
- PR #39 implements private character create/list/update/archive and reference attach/detach routes.
- PR #40 adds “use reference in image/video” actions and invalidates old estimates when the reference changes.
- PR #44 links saved characters to Mini Cinema scene cards.
- PR #45 transfers scene prompts/cast notes into image/video forms.
- PR #46 proposes an authenticated proxy for reading private image references, avoiding browser-side Storage CORS reliance.

### Blockers
1. **The candidate character model is a second schema.** PR #39 creates `studio_characters` and `studio_character_references`, while the live project already has `characters`. The candidate migration is not applied. Do not create both models without an explicit canonical-model decision and a data/ownership migration plan.
2. **PR #39 assumes the new normalized media schema.** Its reference lookup filters `media_assets.kind`, `bucket_id`, and selects `object_path`; these fields are absent from the live `media_assets` table. Therefore its reference attach path is not compatible with the live table as currently inspected.
3. **Character migration does not bind owner IDs across related rows at database level.** It has separate FKs to the owner, character, and asset, but the shown schema does not enforce that the character and asset referenced by a row belong to the same owner. Service checks are useful but a reviewed composite owner-bound FK/constraint is safer.
4. **PR #39 list logic has a possible reference visibility gap.** It fetches at most 60 saved images, then only returns references whose asset appears in that truncated image set. A character with older references may show fewer references than it actually has. The list should resolve the exact referenced asset IDs under owner scope, not rely on the first page of gallery items.
5. **PR #46 is a good privacy direction, but still unmerged and stacked.** The proxy must be reviewed for strict path normalization, byte cap, MIME signature validation, no-store/nosniff headers, owner check, rate limiting, and generic errors. Do not expose a service-role key or permanent public URL to the browser.
6. **Scene cards currently persist inside project snapshots, not the live `scenes` table.** This is acceptable as an interim product path, but do not assume relational scene rows are populated. If/when scene rows are introduced, enforce same-owner project links at the database boundary as well as the API.
7. **One reference per generation is a current limitation.** The scene handoff chooses the first available reference image. This is not multi-reference composition or a guarantee of character identity continuity. UI copy should be honest about that limitation.

## 3. Storage and privacy requirements
The current live buckets `studio-media` and `studio-exports` are private. Preserve that default. Supabase documents that private objects require authenticated access or time-limited signed URLs; a signed URL is a bearer capability until expiry. Signed upload URLs also bypass a later policy re-check after issuance, so keep them short-lived and bind them to an exact owner/path/operation. Never log them, put them in public metadata, or store them as durable asset identifiers.

The upload path must validate:
- server-generated owner-scoped path (not a client path);
- actual file signature/magic bytes, not just claimed MIME/extension;
- allowed MIME/extension pairing and size limit;
- image dimensions, audio/video duration and codecs where relevant;
- moderation/safety before public publication;
- ownership and storage quota reservation before accepting bytes;
- cleanup and reconciliation when upload or metadata insertion fails.

A private asset and its public publication are separate states. Gallery, downloads, prompt visibility, remix, repost, embed, and commercial permissions must be explicit per asset and default to private.

## 4. Safe dependency / merge strategy
Do not merge #39, #40, #44, #45, #46, #31, or #26 directly into main in their current stacked form. Do not apply migrations 0013 or 0022 to production.

Recommended sequence:
1. Choose one canonical character schema: adapt the live `characters` model or explicitly migrate to `studio_characters`; do not maintain parallel libraries.
2. Reconcile the live `media_assets` table with the normalized asset contract through a tested, additive migration on a disposable PostgreSQL 17 clone. Keep the legacy columns populated during transition.
3. Integrate PR #54 helper only after it is extended/tested against the final schema contract; it does not alone resolve missing normalized columns.
4. Adopt PR #2's immutable signed quote, idempotency, atomic job + outbox + credit hold, append-only ledger, worker lease, provider operation journal, and terminal settlement design as the finance/state source of truth.
5. Move provider submissions and polling to durable workers; HTTP routes should create/read/cancel jobs, not perform long-running paid work.
6. Add provider adapters with live sandbox/test-project proof, storage byte-signature checks, private upload/download tests, and provider cost reconciliation.
7. Add two-user tests for character, reference, scene, image, prompt, and download isolation; test account switching and signed-URL expiry.
8. Keep each generator behind a server-controlled feature flag and leave all paid generation disabled until owner approval of a tested release plan.

## Current status by studio
| Studio | Code on feature branches | Live mainline / production status | Decision |
|---|---|---|---|
| Image | Provider adapter + quote form + service | Not present in current main API; schema mismatch | Disabled |
| Video | Provider start/status adapter | Not present in current main API; no durable worker proven | Disabled |
| Music | Lyria adapter + quote form + service | Not present in current main API; inline provider call and schema mismatch | Disabled |
| Speech | Gemini TTS adapter; API correction in draft #31 | Not present in current main API; live provider contract unverified | Disabled |
| Character library | Draft CRUD/UI in #39 and scene links #44–45 | Not present in current main API; candidate schema conflicts with live model | Disabled |
| Media gallery | Draft image gallery, favorites, collections, versions | Feature branches only; candidate media schema not live-compatible | Disabled |
| Kati realtime voice | Earlier quota/schema foundation only | No verified production TTS/realtime deployment | Not enabled |

No production changes were made.
