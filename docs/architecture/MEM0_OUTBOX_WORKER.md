# Private Mem0 outbox worker — clean-mainline implementation

The worker is a private service component. It is not mounted as a public API route and does not run unless the Mem0 adapter is explicitly enabled and configured.

## Guarantees
- Uses Supabase service-role credentials only on the backend.
- Reads canonical assistant notes from Supabase; outbox payloads carry identifiers and consent generation, not note text.
- Serializes events per owner/assistant space and preserves FIFO ordering, including delayed retries.
- Renews leases and checks the current consent generation before each Mem0 request.
- Uses idempotent source-note reconciliation to repair interrupted add/map operations.
- Scopes mappings to owner, assistant and consent generation.
- A delayed opt-out deletes only its old-generation namespace; it cannot erase a later re-consented generation.
- Namespace rebuild uses stable UUID keyset pagination, page size 250 and a hard cap of 5,000 notes. If the cap is exceeded, the event fails/retries visibly rather than falsely completing a partial rebuild.
- Error responses and logs use bounded error codes; note text, remote response bodies and credentials are not logged.

## Private execution
The service can be invoked by a private scheduler only after a pinned self-hosted Mem0 OSS deployment, migration approval, secret provisioning and explicit activation. The API has no public worker trigger.


## Upstream Mem0 OSS API contract review

The adapter was checked against the self-hosted OSS REST API documentation and the upstream server implementation at source commit `50d6f4435b39a94fcc410fc25b45e237849d3bc5`. This is a source-level compatibility review, **not** a tested/pinned deployment version.

- OSS paths are unprefixed: `/memories` and `/search`, not the hosted Platform `/v1/*` paths.
- Programmatic authentication uses `X-API-Key`.
- Create uses `messages`, `user_id`, `agent_id`, `metadata`, and `infer`; search accepts `filters` plus `top_k`; update accepts `text` and `metadata`.
- `GET /memories` accepts `user_id`, `agent_id`, and `top_k`. The inspected server caps `top_k` at 1,000 and exposes no cursor/offset pagination on this route. A namespace rebuild must not claim complete remote reconciliation when the server may have truncated the result set.
- `GET /memories/{memory_id}`, `PUT /memories/{memory_id}`, and `DELETE /memories/{memory_id}` call the general `verify_auth` dependency; the inspected route handlers do not enforce owner/tenant scope themselves. The adapter therefore performs a read-before-write scope check, but this is not an atomic server-side authorization guarantee and has a time-of-check/time-of-use window. Treat the Mem0 API key as a highly privileged backend credential, isolate the Mem0 service on a private network, and never expose the key to clients. Namespace-wide `DELETE /memories` uses `require_admin`, so the worker needs a dedicated backend-only admin-capable Mem0 key for that operation. Add a server-side tenant authorization layer upstream or a hardened private gateway before using this service with real user data.
- The worker now passes the active consent generation when deleting individual remote memories, including orphan cleanup. Regression tests cover generation 2 rather than only the default generation 0.

Before activation, pin an immutable Mem0 OSS image digest/version and run synthetic-data integration tests against that exact image. Verify list response shape and truncation behavior, create/update/delete semantics, and that the dedicated key can perform the admin-guarded namespace deletion. Keep Mem0 disabled until these checks pass.

## Remaining gates
- Add real Mem0 OSS contract tests against a pinned image/version using synthetic fixtures.
- Add multi-process concurrency, retry ordering, crash-window, namespace deletion and pagination boundary tests.
- Confirm remote Mem0 list pagination/response limits for the exact pinned OSS release.
- Add owner-only operational visibility for pending/retry/dead counts and oldest event age without exposing note content.
- Validate export/deletion and backup-retention behavior before real user data is synchronized.
- Do not apply migration 0040 to production or enable MEM0 until separately approved.
