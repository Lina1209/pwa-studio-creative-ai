# Generation output ingestion into the private Media Library

Date: 2026-11-30  
Status: architecture contract / release gate only. This document does not add an ingestion worker, Storage write, media row, live endpoint, or provider call.

## Goal

After a generation provider returns an output, the platform must save a validated copy into the owning user's private Media Library and return only a safe asset identifier. A provider URL, signed URL, storage path, or provider response must never become the browser's durable asset reference.

The contract is designed around the currently verified legacy `public.media_assets` table. Do not assume that a separate generation-specific media schema exists.

## Confirmed live media_assets shape

The live table was inspected read-only and currently contains:

- `id uuid`
- `owner_id uuid`
- `project_id uuid NULL`
- `file_name text NOT NULL` (no database default)
- `file_type text NULL`
- `storage_path text NULL`
- `metadata jsonb NOT NULL DEFAULT '{}'`
- `created_at timestamptz`

It does **not** currently have `generation_job_id`, `kind`, `bucket_id`, `object_path`, `mime_type`, `file_size_bytes`, or `character_id`. The existing Media API already uses the legacy fields. Any future code must map into these exact columns unless a separately reviewed schema proposal is approved and reconciled.

The existing private Storage bucket is `studio-media`. Its current bucket-level upload limit is 100 MiB, but the existing backend Media API intentionally enforces a more conservative 50 MiB application limit. This contract does not increase either limit.

## Trust boundaries

1. The authoritative owner is the verified JWT `sub` resolved by the backend. The job row's immutable `user_id` is the source for background work. Never accept owner identity from provider output, request JSON, prompt metadata, file metadata, or a callback URL.
2. The project association comes from the admitted job's `project_id`. Before writing, verify that the project still belongs to the job owner. If the project was deleted and the job was detached, store the asset with `project_id = NULL`.
3. The provider response is untrusted input, including its URL, declared MIME type, filename, dimensions, duration, and metadata.
4. The browser receives only a minimal asset receipt and uses the authenticated Media API to list, preview, or download. It never receives a service-role key, raw Storage path, provider URL, or durable signed URL.

## Required ingestion pipeline

### A. Claim and bind

- Claim the generation job using the existing worker lease protocol.
- Load the job and provider-attempt journal from the trusted database, checking owner, job type, provider/model, attempt number, and current unexpired fencing token.
- Resolve the provider adapter from a server-side allowlist. Never allow a job payload to select an arbitrary host, scheme, bucket, or filesystem path.
- Preserve provider idempotency semantics. If the provider outcome is `unknown`, reconcile using the same provider idempotency key before starting another external generation. Do not blindly create a new attempt.

### B. Fetch provider output safely

- Accept only HTTPS URLs from an explicit provider-host allowlist; reject redirects by default. If redirects are required for a provider, validate every hop and cap the redirect count.
- Defend against SSRF: reject localhost, private, link-local, loopback, multicast, reserved, and metadata-service IP ranges after DNS resolution; re-resolve and validate at connection time to resist DNS rebinding. Do not accept user-supplied URLs.
- Enforce connect/read/overall timeouts, bounded response headers, streaming byte limits, and cancellation when the worker lease is lost.
- Do not log full provider URLs, query strings, bearer tokens, signed query parameters, raw prompts, or raw provider bodies.
- Stream into a bounded quarantine/temp file; never buffer an unbounded response in memory.

### C. Validate bytes, not declarations

- Determine file type from magic bytes and a maintained parser, not from filename or HTTP Content-Type alone.
- Allow only explicitly supported output types: JPEG, PNG, WebP, GIF, MP3, WAV, OGG, MP4, QuickTime, and WebM, subject to the actual Media API's currently supported set.
- Reject mismatched declared/detected MIME types, malformed/truncated files, polyglot or unsupported formats, empty files, and files over 50 MiB.
- Apply media-specific limits before publication: image pixel/dimension limits; audio duration and decoder limits; video duration, dimensions, frame-rate and container limits. Values must be centrally configured and documented before implementation.
- Run malware scanning where supported and media parser validation in an isolated, resource-limited process. A failed or unavailable required scanner must fail closed or leave the asset quarantined; it must not silently publish.
- Compute SHA-256 while streaming and record only the digest and safe technical facts. Do not store raw provider response bodies.

### D. Private Storage write

- Use the fixed private bucket `studio-media`; never accept a bucket name from the job, provider, or browser.
- Generate a random object key server-side, e.g. `<owner-uuid>/generated/<random-uuid>.<validated-extension>`. Never use provider filenames, prompts, user filenames, or provider IDs as path components.
- Use non-upsert semantics. A collision must fail safely; never overwrite an existing user's object.
- Set the content type from byte validation. Keep the bucket private; do not create public URLs or long-lived signed URLs.
- Enforce the stricter application limit (50 MiB) even though the bucket limit is higher.
- If the worker loses its fencing lease before the write or commit, it must stop and must not publish a media row. Any already-created object becomes a tracked orphan for cleanup.

### E. Persist legacy media_assets row

Insert exactly the confirmed columns:

- `owner_id`: immutable `generation_jobs.user_id`
- `project_id`: job's project only if it still belongs to the same owner; otherwise NULL only when the project was deleted/detached, not when an ownership mismatch is detected
- `file_name`: safe generated display name, bounded length, no path separators or control characters
- `file_type`: validated MIME type
- `storage_path`: server-generated object key (internal only)
- `metadata`: allowlisted JSON only, e.g. `source: "generation"`, `generation_job_id`, `sha256`, `size_bytes`, `category`, `moderation_status: "pending"`, validated dimensions/duration, and a schema version
- `created_at`: database default

Never send unverified provider metadata through into `metadata`. Never store raw prompts, provider URLs, signed URLs, provider credentials, or provider response JSON in this row.

The insert must be owner-bound and performed by the trusted backend. The current browser CRUD grants on `media_assets` are not changed by this proposal; do not revoke them until the frontend has been migrated and a separate compatibility plan has been approved.

### F. Reconcile the Storage/database boundary

Storage and Postgres are not one atomic transaction. Treat ingestion as a small saga:

1. Validate and stage output.
2. Upload object to a random private key.
3. Insert `media_assets` row.
4. Record the asset ID and safe result reference against the generation job under the current worker lease.
5. Complete the job only after the durable asset receipt is recorded.

If step 3 or 4 fails, attempt a compensating delete of the exact object key created by this worker. If deletion fails or the process crashes, record a durable cleanup task/outbox item and retry with idempotent semantics. Do not delete by prefix and do not accept an arbitrary path from a cleanup payload.

A job must never be marked succeeded before the media row and durable asset receipt exist. A stale worker must not overwrite a newer attempt's result. The worker lease token must fence every database transition; the object key must be unique per attempt so stale workers cannot overwrite newer outputs.

## Safe browser receipt

Return only fields such as:

- `asset_id`
- `category`
- `file_name`
- `file_type`
- `size_bytes`
- `created_at`
- `job_id` (optional, if the owner-scoped job API is ready)

Do not return `storage_path`, bucket identifiers, provider request IDs, provider URLs, signed URLs, raw metadata, or internal error details. The client obtains previews and downloads only through authenticated owner-scoped Media API endpoints.

## Moderation and visibility

- Generated output begins with `moderation_status: "pending"` and is not publicly visible.
- Private owner access may be governed by the existing product policy, but publishing, sharing, remixing, embedding, commercial use, or gallery listing must require separate explicit asset-level permissions and moderation approval.
- A failed moderation check keeps the asset private/quarantined and may block delivery according to the safety policy.
- A generation job's success must not imply permission to publish or share the asset.

## Failure handling and observability

Use stable, non-sensitive error codes such as:

- `provider_output_unavailable`
- `provider_output_too_large`
- `provider_output_type_rejected`
- `provider_output_invalid`
- `provider_output_scan_failed`
- `storage_upload_failed`
- `media_record_failed`
- `asset_receipt_failed`
- `worker_lease_lost`

Metrics may include counts, durations, byte sizes, and safe provider/model identifiers. Logs must not include prompts, file contents, credentials, signed URLs, or other users' identifiers. Admin diagnostics should use the existing protected audit model and redact internal object paths.

## Required tests before implementation

### Ownership and isolation
- User A's job cannot create a row for user B.
- A project belonging to user B is rejected; no fallback to NULL on an ownership mismatch.
- Deleted/detached project stores with NULL project_id while preserving job owner.
- A forged owner_id in provider metadata or client payload has no effect.
- User A cannot read/download user B's generated asset, even with its UUID.

### Provider fetch and file validation
- HTTP, non-allowlisted host, redirect to private IP, DNS rebinding, localhost, IPv6 loopback, link-local, metadata IP, and malformed URL are rejected.
- Redirect loops and excessive redirects fail safely.
- Declared MIME spoofing, extension spoofing, truncated file, zero-byte file, unsupported format, oversized streamed response, decompression bomb, huge image dimensions, malformed audio/video, and parser timeout are rejected.
- A worker lease lost mid-download cancels processing and cannot publish.
- Secrets and signed query strings are redacted from logs and API responses.

### Storage and database consistency
- Fixed bucket only; object key is random and owner-prefixed.
- Upload collision does not overwrite.
- A failed media insert triggers compensating deletion.
- A failed compensating deletion creates a retryable cleanup task.
- A process crash after upload but before insert is recoverable by cleanup reconciliation.
- A stale worker cannot attach or overwrite a result after lease reclaim.
- Job cannot enter succeeded before a durable media row and asset receipt exist.
- Duplicate processing of the same completed attempt is idempotent and does not create duplicate media rows.

### Access and publication
- Storage bucket remains private; no public URL is generated.
- Browser receives no storage path, provider URL, signed URL, service key, or raw provider response.
- New generated assets default to private and pending moderation.
- Sharing/publishing/download permissions are asset-scoped and explicit; sharing one output never publishes the entire project.

## Release gates

This document is not implementation authorization for production. Before enabling ingestion:

1. Keep the generation schema under `supabase/proposals/` until the live schema and migration history are reconciled.
2. Implement the worker adapter and ingestion service on an isolated branch with unit and disposable integration tests.
3. Add a durable orphan-cleanup protocol and test crash windows.
4. Verify the exact current Storage bucket policies and global/bucket upload limits without changing them.
5. Verify media parser/scanner dependencies, licensing, resource limits, and supported formats.
6. Confirm backend service-role operations never leak into browser code or logs.
7. Review the end-to-end lifecycle: auth binding, owner/project FK, job lease, provider idempotency, quotas, moderation, asset insertion, cleanup, and credit settlement.
8. Obtain explicit approval before any production migration, Storage write, deployment, provider call, payment, or activation of a live generator.

## Current state

The PR #58 proposal contains job/outbox admission, delivery leases, worker leases, and a provider attempt journal. These are database protocols only. No provider is called, no generated file is fetched, no Storage object or media row is written, and no generation endpoint is enabled. This document defines the next safe engineering boundary without claiming it has been implemented.
