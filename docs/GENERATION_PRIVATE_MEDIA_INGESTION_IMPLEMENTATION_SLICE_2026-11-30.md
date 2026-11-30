# Private generation media ingestion — isolated implementation slice

Date: 2026-11-30  
Branch: `feature/generation-private-ingestion-adapter-2026-11-30`  
Status: isolated, not wired into the running application.

## Implemented in this slice

### `backend/app/services/generation_media_ingestion.py`

- Accepts a trusted worker handoff containing job ID, attempt number, and lease token; it does not accept an owner ID, project ID, filename, path, bucket, URL, or arbitrary metadata from the browser/provider.
- Resolves immutable owner/project binding through a repository contract that must verify the exact current worker lease.
- Rejects unsupported MIME types, empty/non-seekable/oversized files, and signature mismatches.
- Computes SHA-256 while streaming in bounded chunks.
- Ignores provider-supplied filenames and creates a deterministic safe display name.
- Generates a random object key under the immutable owner's `generated/` prefix.
- Uploads only to the fixed private `studio-media` bucket through an injected storage adapter.
- Commits the media row only through an atomic repository contract tied to the current lease.
- Compensates by deleting the exact newly-created object if the metadata commit fails or the lease is lost.
- If compensation fails, asks the repository to durably enqueue cleanup of that exact validated key.
- If an asset for the job already exists, removes the redundant object and returns the canonical existing receipt.
- Returns a minimal browser receipt; no Storage path, bucket, provider URL, signed URL, or raw provider metadata is exposed.
- New assets are marked pending moderation in the safe receipt.

### `backend/app/services/generation_private_storage.py`

- Concrete HTTPX adapter for the fixed private Storage bucket.
- Validates bucket, owner-prefixed generated path, random UUID object component, extension/MIME consistency, and file-size cap.
- Uses server-side service credentials only.
- Uploads with `x-upsert: false`, bounded timeouts, and redirects disabled.
- Deletes only one validated object; it does not delete by prefix and does not create public or signed URLs.

### Tests

- `backend/tests/test_generation_media_ingestion.py`: owner/lease binding, invalid signature, stale lease before and during commit, idempotent existing-asset reuse, upload/metadata failure, compensating delete, orphan cleanup enqueue, and safe browser receipt.
- `backend/tests/test_generation_private_storage.py`: fixed bucket, validated object paths, no-upsert upload, no redirects, and exact-object deletion.
- `.github/workflows/generation-private-media-ingestion.yml`: isolated CI for these tests plus existing media-upload regression tests.

## Deliberately not implemented / activation blockers

1. **No production repository adapter exists yet.** The live database has no verified RPC that atomically checks the current worker lease, inserts one row into legacy `media_assets`, and guarantees one asset per generation job. An application-only preflight query is not sufficient for idempotency or stale-worker fencing.
2. **No cleanup outbox adapter is wired.** The repository must durably enqueue exact-object cleanup when immediate compensation fails.
3. **No worker or provider fetcher is wired.** This slice accepts a trusted seekable quarantine file; it does not fetch URLs, make provider calls, parse remote provider responses, or run antivirus/deep media parsers.
4. **No route or frontend code calls this service.** It is not reachable from the browser and does not enable generation.
5. **No moderation or publication workflow is activated.** Assets remain private and pending moderation; publishing is out of scope.
6. **No database, Storage, Render, environment, secret, billing, or provider changes were made.**

## Required next engineering step

Create a separate proposal-only SQL protocol for an atomic `commit_generation_media_asset` operation and cleanup outbox. It must:
- lock and validate the exact job attempt/lease token and expiry;
- bind owner/project only from the generation job;
- enforce one canonical media asset per job with a database uniqueness constraint;
- insert only the verified legacy `media_assets` columns;
- store only allowlisted metadata (`source`, `generation_job_id`, `sha256`, `size_bytes`, `category`, moderation status, schema version);
- return an existing canonical asset on idempotent replay;
- reject stale worker tokens and cross-owner projects;
- keep RPCs and cleanup queue inaccessible to anon/authenticated roles;
- include PostgreSQL 17 tests for concurrent commits, stale workers, owner isolation, project detach, and orphan cleanup.

Only after that protocol passes disposable integration tests should a concrete repository adapter be added. Production schema changes, Storage writes, provider calls, deployment, and activation each require separate explicit approval.

## Current result

This is a tested implementation slice with interfaces for the missing atomic database contract. It is not yet an end-to-end active generation pipeline and must not be wired to production until the blockers above are closed.
