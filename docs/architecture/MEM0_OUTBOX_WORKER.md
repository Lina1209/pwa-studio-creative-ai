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

## Remaining gates
- Add real Mem0 OSS contract tests against a pinned image/version using synthetic fixtures.
- Add multi-process concurrency, retry ordering, crash-window, namespace deletion and pagination boundary tests.
- Confirm remote Mem0 list pagination/response limits for the exact pinned OSS release.
- Add owner-only operational visibility for pending/retry/dead counts and oldest event age without exposing note content.
- Validate export/deletion and backup-retention behavior before real user data is synchronized.
- Do not apply migration 0040 to production or enable MEM0 until separately approved.
