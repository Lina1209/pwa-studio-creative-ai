# Media Upload API — Security Contract

## Status

Design contract only. No upload endpoint is enabled by this document.
The implementation must remain disabled until the storage quota ledger and
direct-write lockdown are reviewed in dependency order and the live Supabase
project is positively identified.

## Why this is a separate gate

The repository has a server-owned quota ledger and byte-signature validator,
but the historical Storage migrations granted direct authenticated-client
writes. PR #17 removes those known policies. The live project's effective
policies and bucket settings have not yet been inspected, so the repository
state is not proof of the deployed state.

## Proposed endpoint

`POST /api/media`

- Requires a valid Supabase access token; guests are not allowed.
- Accepts a raw binary request body (not multipart) to avoid unbounded multipart
  parsing overhead. The browser sends the original filename in a bounded
  `X-File-Name` header; that value is metadata only and never becomes a path.
- Requires a valid positive `Content-Length`; reject absent, malformed, zero,
  or over-limit values before reserving quota.
- Accepts only the allowlisted MIME type in `Content-Type`; never trust the
  extension or browser-supplied size by itself.
- Initially targets only the private `studio-media` bucket. Exports require a
  separate policy and must not be enabled implicitly.

## Required server flow

1. Authenticate the user from the verified JWT. Derive the user UUID only from
   the verified token; ignore any client-supplied owner ID, bucket, path, quota,
   or reservation ID.
2. Require a server-side feature flag to be enabled and a configured per-user
   quota. Missing configuration fails closed with 503. Do not invent or infer
   subscription quota values from the browser.
3. Validate MIME/extension pair and declared length using
   `media_upload_policy.py`. Enforce the byte limit while consuming the body;
   Content-Length is only an early admission hint.
4. Generate a fresh UUID object path under the authenticated user's UUID.
5. Atomically reserve quota before reading/uploading the full body. Reject
   over-quota with 413. Reservation is server-owned.
6. Stream the request into a bounded temporary file while counting bytes.
   Abort if actual bytes exceed the reservation or per-file cap. Do not buffer
   the full object in process memory.
7. Validate a bounded prefix using `media_signature.py`. This is format
   sniffing only, not malware scanning, a full decoder, or content moderation.
8. Upload to the private bucket with service-role credentials, a server-owned
   path, and overwrite/upsert disabled. Never return a public URL.
9. Read the stored object's size and content type from trusted Supabase Storage
   metadata (not request headers, temporary-file metadata, or browser claims).
   Finalize the quota ledger using that trusted size.
10. If finalization fails or the stored size is inconsistent, delete the
    Storage object first. Mark the ledger row deleted only after Storage
    confirms deletion. If cleanup fails, retain the reservation and emit a
    reconciliation-required server log/metric.
11. If the request fails before an object is created, release the reservation.
    If object creation may have succeeded but the response is ambiguous, do not
    release blindly; reconcile by checking the server-generated object path.
12. Return only object ID/path, bucket ID, verified size, and media type.
    Subsequent reads must use authenticated owner-scoped access or a
    server-authorized download route.

## Mandatory limits and abuse controls

- Enforce request body limit at both reverse-proxy and application layers.
- Add atomic per-user upload rate/concurrency limits before accepting body data.
- Add an overall timeout and bounded temporary-disk usage.
- Reject unsupported MIME types, extension mismatches, malformed paths, and
  signature mismatches.
- Do not permit client-selected overwrite, object path, bucket, or owner.
- Keep buckets private; no signed upload URLs and no browser service-role key.
- Log request/reservation/object IDs and outcome, never bearer tokens or file
  contents.
- Add an asynchronous reconciliation job before relying on the ledger for
  billing or hard quota enforcement.

## Configuration gates

The implementation must require explicit server-side values for:
- upload feature enablement (default false);
- per-user quota bytes (no browser override);
- maximum single-object size (must not exceed the effective bucket limit);
- allowed bucket ID (initially fixed to `studio-media`).

A mismatch between configured application limits and actual Supabase bucket
limits must disable uploads, not silently choose the larger limit.

## Required tests before implementation is enabled

- unauthenticated, guest, malformed JWT, and cross-user attempts;
- feature flag off and missing quota configuration fail closed;
- missing/invalid/oversized Content-Length;
- streamed body shorter/longer than declared length;
- oversized chunk and temp-disk failure;
- MIME/extension mismatch and bad magic bytes;
- reservation denial and reservation service outage;
- Storage upload rejection and ambiguous timeout;
- metadata lookup failure and stored-size mismatch;
- finalize rejection, successful cleanup, failed cleanup, and reconciliation;
- duplicate path/upsert prevention and parallel reservations;
- no public URL or service-role secret in response/logs.

## Open product decision

The actual per-user storage quota must be tied to the platform's guest/free/paid
plans and cost model. Until those limits are approved and represented in trusted
server configuration, the endpoint must remain disabled.
