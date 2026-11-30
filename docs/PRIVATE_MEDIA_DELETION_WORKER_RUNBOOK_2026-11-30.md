# Private media deletion worker — implementation runbook
Date: 2026-11-30
Status: design/runbook only; no worker, migration, or production action
Parent design: `PRIVATE_MEDIA_DELETION_AND_QUOTA_DESIGN_2026-11-30.md`

## 1. Non-negotiable invariants
- A deletion request is an intent, not permission to immediately remove bytes without a durable record.
- The asset becomes unavailable to list/get/download as soon as the deletion transaction commits.
- The worker may delete only from the fixed private bucket `studio-media`.
- The worker never trusts a browser-supplied owner, bucket, or object path.
- The stored path must be canonical, relative, and start with exactly `<owner_uuid>/uploads/`.
- Never follow redirects to a different host when calling Storage.
- Never log service-role credentials, authorization headers, signed URLs, raw object paths, or original filenames.
- A failed cleanup never makes an asset visible again.
- No hard-delete of metadata until object cleanup is confirmed and the retention policy allows it.

## 2. Transaction boundary
The future service-role-only `request_media_deletion(owner_id, asset_id, request_id)` function must:
1. Lock the matching `media_assets` row by both asset ID and owner ID.
2. Return a generic not-found result if no row matches.
3. Insert or return the unique lifecycle tombstone for that asset.
4. Mark the asset unavailable (either a lifecycle join consulted by all read routes, or a reviewed status column).
5. Insert exactly one outbox event with an idempotency key derived from the asset ID and lifecycle version.
6. Commit all changes together.

The function must not delete from Storage. Storage is outside the database transaction. A repeated request returns the existing pending/completed state and must not create another active event.

## 3. Worker claim protocol
- Claim a small bounded batch (for example 10 events) in one short database transaction.
- Use `FOR UPDATE SKIP LOCKED` or an equivalent atomic claim operation.
- Set `lease_owner`, a cryptographically random lease token hash, `lease_expires_at`, increment attempt count, and set a bounded processing deadline.
- Commit before network I/O; do not hold database locks while calling Storage.
- A worker may finalize only if its lease token hash still matches and lease has not expired.
- If a lease expires, another worker may claim the event. Duplicate Storage DELETE is safe and expected.

## 4. Path validation before any Storage call
Parse the stored path as POSIX path. Reject if it is:
- empty, absolute, contains backslashes, NUL/control characters, query/fragment delimiters, or percent-encoded separators;
- contains empty, `.`, or `..` segments;
- not exactly under `<verified_owner_uuid>/uploads/<generated_filename>`;
- inconsistent with the owner UUID stored on the tombstone and original asset row.

Do not attempt path repair or URL decoding. Invalid paths are dead-lettered and require review; no Storage call is made.

## 5. Storage deletion behavior
- Use the fixed Storage REST endpoint and fixed bucket constant.
- Use service-role credentials only in the worker runtime.
- Disable redirects and cap connect/read/write timeouts.
- HTTP 200/204 means deleted; HTTP 404 means already absent and is idempotent success.
- 401/403 means configuration/permission failure: pause or dead-letter after bounded attempts and alert an operator; never retry rapidly.
- 408/429/5xx and network timeouts are transient: exponential backoff with full jitter and a maximum delay.
- Other 4xx responses are permanent until reviewed.
- Never put response bodies or credentials in logs. Record only sanitized status class and correlation ID.

## 6. Retry and dead-letter policy
Suggested staging-only defaults:
- Maximum 8 attempts.
- Backoff base 30 seconds, exponential, full jitter, capped at 6 hours.
- A lease lasts 2 minutes and is renewed only while active work is progressing.
- On attempt exhaustion, state becomes `dead_letter`; asset remains hidden.
- Dead-letter review can retry the same tombstone with a new event version after correcting the underlying issue. Do not create a new public asset or restore visibility as a shortcut.
- A periodic reconciler checks expired leases and pending events; it must not scan or delete arbitrary Storage objects.

All timing values require staging load tests and operator approval before production.

## 7. Finalization and audit
On confirmed Storage deletion or 404, one transaction:
- verifies current lease token and lifecycle state;
- marks lifecycle `completed` and sets `completed_at`;
- marks outbox event complete;
- writes a minimal admin audit event;
- retains a tombstone for the approved retention period.

If finalization fails after Storage deletion, the next worker repeats DELETE, receives 404, and finalizes. This is the required recovery path for the non-atomic DB/Storage boundary.

## 8. Upload orphan reconciliation
The upload flow currently performs a compensating Storage DELETE if metadata insertion fails, but that cleanup is best-effort. A future upload-intent/outbox design should persist an upload intent before writing bytes and record the generated object key. If Storage upload succeeds but metadata insert/commit fails, a durable cleanup event must be available. Until that exists:
- keep the current upload compensation;
- emit a sanitized correlation ID for failures;
- do not add a broad bucket sweeper;
- do not guess object age or delete unreferenced files automatically.

## 9. Required test matrix
| Scenario | Expected result |
| --- | --- |
| Owner A deletes Owner B asset | Generic 404; no tombstone; no Storage call |
| Duplicate delete request | Same pending/completed lifecycle; one active event |
| Two workers claim concurrently | Only one valid lease |
| Worker crashes before Storage call | Lease expires; another worker retries |
| Worker crashes after Storage deletion | Retry gets 404 and finalizes |
| Storage returns 404 | Completed idempotently |
| Storage timeout / 429 / 5xx | Pending retry with bounded backoff |
| Storage returns 401 / 403 | No tight loop; operator-visible sanitized failure |
| Malformed or cross-owner path | Dead-letter; zero Storage calls |
| DB finalization unavailable | Tombstone stays hidden; retry later |
| Client calls list/get/download while pending | No file disclosure or download |
| Old lease holder returns late | Cannot finalize after lease was replaced |
| Duplicate outbox delivery | Idempotent Storage DELETE and DB finalization |
| Upload metadata insert fails | Compensating delete attempted; orphan remains observable for future durable reconciliation |

## 10. Release gates
1. Build a disposable staging project from a reviewed schema baseline; do not clone production secrets or user content.
2. Resolve current schema/migration drift before authoring executable DDL.
3. Add database lifecycle/outbox functions with service-role-only grants and SQL integration tests.
4. Build a separately deployed worker with bounded concurrency and explicit health/readiness.
5. Test Storage behavior against a private staging bucket, including timeout and 404.
6. Test duplicate delivery, lease expiry, process restart, dead-letter, and finalization-after-delete recovery.
7. Add API visibility checks and frontend pending/deleted states.
8. Obtain separate explicit approval before any production migration, Render setting change, merge, or deployment.

## 11. Current implementation status
- Delete API: not implemented.
- Tombstone/outbox schema and RPC: not implemented.
- Worker/lease/retry/dead-letter: not implemented.
- Frontend delete UX: not implemented.
- Current branch contains design only; production remains unchanged.
