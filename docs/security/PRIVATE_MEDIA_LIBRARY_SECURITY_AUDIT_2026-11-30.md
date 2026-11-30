# Private Media Library security audit — 2026-11-30

Status: read-only audit; findings and release gates only. No runtime code, database, Storage, Render, secrets, or user data changed.

## Scope reviewed

Branch: `feature/private-media-read-api-2026-11-30` (PR #57).

Reviewed:
- `backend/app/main.py` media routes and authentication dependencies;
- `backend/app/services/media_service.py`;
- `backend/app/services/media_upload_service.py`;
- `backend/app/services/media_download_service.py`;
- `backend/app/middleware/upload_body_limit.py`;
- Media Library integration in `app.js`;
- route, upload, download, and middleware tests;
- current private-media deletion/quota and upload-inspection contracts.

This is a source review, not a live penetration test or a live Supabase integration test.

## Positive controls verified in code

1. All media routes require the verified `get_current_user` dependency. The owner UUID is passed from the authenticated server-side user, not accepted from a browser query/body field.
2. List, detail, and download metadata queries filter by both asset ID (where applicable) and verified `owner_id`. Missing and foreign detail/download records return 404.
3. Upload paths are server-generated under `<verified-owner-uuid>/uploads/<random-uuid>.<extension>`; client filenames are display-only and sanitized.
4. Uploads are allowlisted by declared media type, checked against a leading file signature, copied into a bounded immutable snapshot, and capped at 50 MiB. The ASGI middleware caps the raw upload request at 51 MiB before multipart parsing, including chunked bodies.
5. Project association is checked against both project ID and verified owner before upload.
6. The Storage bucket is fixed in code to private `studio-media`; upload uses no-upsert. Download uses the authenticated private-object endpoint through the backend proxy; no signed URL or internal object path is returned to the browser.
7. Download checks the stored path against the verified owner's prefix, rejects absolute paths, backslashes and traversal segments, constrains the MIME header, and sends attachment, `no-store`, `nosniff`, and `no-referrer` headers.
8. Internal storage fields and credential-like metadata keys are redacted from metadata responses.
9. Frontend media requests attach the current Supabase access token. On account change the library state and preview object URLs are reset; stale asynchronous responses are checked against the account/context version before rendering.
10. List pagination is bounded (1–100, offset 0–10,000) and ordered deterministically.

## Findings and risks

### M1 — No shared upload/download admission limits or concurrency caps

The upload and download routes have byte/time bounds but no shared per-user or platform-wide rate limiter, no upload-byte quota, and no concurrent upload/download stream cap in the reviewed code. Process-local counters would not be sufficient across Render instances/restarts.

Risk: an authenticated or compromised account can repeatedly consume API threads, network bandwidth, Storage operations, and temporary disk/memory. This is an abuse/cost-availability gap, not an observed cross-account data leak.

Required before broad production activation:
- shared atomic limiter keyed by verified account plus network-risk signal;
- separate upload request, upload-byte, download-start and concurrent-stream buckets;
- global concurrency/backpressure and provider/storage budget alerts;
- 429 with bounded Retry-After; fail closed for upload admission if the shared limiter is unavailable;
- tests across independent API instances and process restarts.

### M2 — Upload signature checks are not full file inspection

The code verifies a small leading signature only. It does not prove the complete image/audio/video is structurally valid, safe to decode, malware-free, or suitable for publication. Upload metadata is marked `moderation_status=pending`, but there is no parser sandbox, malware scanner, quarantine promotion pipeline, or moderation decision integration in this slice.

The current Media Library is private and owner-scoped, which limits exposure, but these files must not be treated as approved gallery/publication assets. Do not enable public sharing, gallery publication, remixing, or public previews based only on these checks.

Required before publication:
- quarantine-only intake;
- bounded format-specific parser in an isolated worker/container;
- malware and content moderation stages;
- explicit approved/rejected state and promotion to canonical media;
- fail closed on scanner/parser unavailable or indeterminate outcomes.

### M3 — Download streams have no explicit application-level byte ceiling or range policy

The download service streams the stored object in chunks but does not enforce an application-level maximum object size, per-account download budget, or concurrent stream limit. The current bucket configuration and legacy rows may contain files larger than the new upload API's 50 MiB cap.

Risk: repeated downloads can amplify bandwidth and keep worker threads/connections occupied. Define a product-level maximum and enforce it against trusted stored metadata and/or upstream response size, with a deliberate policy for legacy assets. Add range/resume only as a separately reviewed feature.

### M4 — Account-switch media reload race (addressed in PR branch)

The initial review found that a previous account's in-flight list request could interfere with the new account's loader state. The PR branch now assigns each list request a generation ID and AbortController. Resetting the library invalidates and aborts the prior request; stale `finally` handlers cannot clear the busy state belonging to a newer request. Responses are accepted only when request ID, auth-context version, and user ID still match. This is a code-level fix; a browser-level account-switch regression test is still required.

### M5 — Client-side search/filter/sort only covers the loaded page

The frontend filters and sorts the current 30-item page locally. This is not a security flaw, but users may incorrectly assume they searched the whole library. Add server-side filtering/sorting or clarify the UI; preserve bounded query limits and owner scoping.

### M6 — No user-facing deletion, rename, or bulk lifecycle controls

No direct delete endpoint is present, which is the safer choice until durable tombstones/outbox/worker handling is live. Do not add a naive Storage delete or database-row delete. The existing deletion design is appropriate as a future gate but remains design/proposal only.

### M7 — Validation is not yet a live Supabase/Storage round-trip

The current automated tests mock HTTPX/PostgREST/Storage boundaries. They prove application behavior against the mocks, not the exact live project's Storage policies, Data API grants, bucket behavior, or RLS. Before activation, run a disposable Supabase staging round-trip with two test users and a private test bucket. Do not experiment against production.

## Required staging acceptance matrix

- User A lists, previews and downloads their own file successfully.
- User B cannot list, inspect, preview, download, overwrite or delete User A's object, including by guessing UUIDs or supplying a foreign project ID.
- Guest/no token, invalid token, expired token, and suspended account are denied.
- Traversal, absolute path, backslash, malformed UUID, mismatched MIME/signature, empty file, exact 50 MiB, 50 MiB + 1 byte, and raw request over 51 MiB are tested.
- Chunked upload without Content-Length is bounded.
- Storage timeout/5xx, metadata insert failure, and compensation failure are observable and recoverable; orphan cleanup is durable before production deletion is enabled.
- Large/slow download, client disconnect, upstream interruption, repeated downloads, and concurrent stream caps are tested.
- Account switching during list/upload/preview/download cannot display prior-account data and the new account can reload without a page refresh.
- No private response is CDN-cached; no service key, signed URL, object path, bearer token, or raw media bytes enter logs.
- Two independent API instances share the same limiter/quota state.

## Release decision

**Do not treat this PR as a fully production-ready Media Library release yet.**

The owner-scoped API and proxy boundary have useful security controls, and the current CI unit/contract checks are valuable. Remaining blockers are shared abuse limits, full inspection/quarantine before public publication, bounded download admission, account-switch loader recovery, and a disposable Supabase/Storage integration test.

The existing production database, private buckets, Storage policies, Render services, environment variables, deployments, and user files were not changed by this audit.


## Follow-up implementation — 2026-11-30

- Fixed the Media Library account-switch list race in `app.js` on this PR branch.
- A reset now invalidates and aborts the previous list request.
- Request-generation fencing prevents an older request's `finally` block from changing the state of a newer request.
- A response is applied only when request generation, auth context version, and authenticated user ID all still match.
- The change was read back from GitHub after commit. No automated workflow run was returned for this commit, so JavaScript CI/browser regression is **not yet verified**.

### Shared rate limiting decision

No shared Redis/Valkey/Upstash or equivalent atomic rate-limit store has been verified as configured for this project. An in-memory limiter would reset on restart and would not coordinate across instances, so it would create false confidence. Therefore no fake/process-local limiter was added.

Before implementing API admission limits, select and provision an approved shared store or another atomic shared primitive, then add:
- separate buckets for upload starts, upload bytes, downloads, and concurrent streams;
- verified account keys plus carefully normalized network-risk keys;
- global concurrency and backpressure;
- explicit outage behavior and bounded `Retry-After`;
- staging tests across independent API processes.

This remains a release blocker. No paid service was enabled and no secret, Render environment variable, Supabase object, or production traffic rule was changed.
