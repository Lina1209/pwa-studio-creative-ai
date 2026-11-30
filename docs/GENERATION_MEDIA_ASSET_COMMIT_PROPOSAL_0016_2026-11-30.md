# Generation media asset commit and orphan cleanup — proposal 0016

Date: 2026-11-30  
Status: proposal only; SQL is under `supabase/proposals/` and is not an active migration.

## Purpose

Close the database half of private generated-output ingestion. The function commits the validated Storage object into the existing legacy `public.media_assets` schema and terminally completes the generation job in one PostgreSQL transaction, only when the exact worker lease is still current.

## Compatibility gate

The migration preflight requires the confirmed legacy `media_assets` columns and nullability:

- `id uuid NOT NULL`
- `owner_id uuid NOT NULL`
- `project_id uuid NULL`
- `file_name text NOT NULL`
- `file_type text NULL`
- `storage_path text NULL`
- `metadata jsonb NOT NULL`

It does not add assumed generator-specific columns to `media_assets`. The descriptive association is stored in allowlisted metadata, but metadata is not trusted as the canonical job receipt because authenticated owners can write their own legacy `media_assets` rows. The canonical association is stored separately in `public.generation_media_asset_commits`, a private RLS-enabled table with no `anon`/`authenticated` grants and service-role-only access. Its primary key on `job_id`, unique `asset_id`, and unique object path enforce one canonical receipt per job. The commit RPC locks the job and atomically inserts both the media row and private mapping.

## Atomic commit RPC

`commit_generation_media_asset`:

1. Locks the generation job row.
2. Requires status `running`, exact attempt number, exact lease token, and an unexpired lease.
3. Derives owner and project exclusively from the locked job row.
4. Enforces the supported MIME-to-extension mapping, exact server-generated display filename, owner-prefixed random object path, SHA-256 format, and 50 MiB size cap.
5. Inserts only legacy media columns and a small allowlisted metadata object.
6. Sets `result_asset_id`, transitions the job to `succeeded`, stamps completion, and clears the worker lease in the same transaction.
7. Inserts a private canonical mapping containing the job, asset, owner/project, attempt, exact object path, MIME, size and checksum; this is the authoritative idempotency record.
8. Returns the safe asset row and whether it was newly created.

If the response is lost after commit, the job row already contains the canonical result asset ID and is terminal. A stale worker cannot repeat the commit because its lease was consumed. The backend must expose a separately owner-scoped job receipt/status read before production activation; it must not retry the Storage upload blindly.

The unique media metadata index and unique job result reference add database-level one-asset-per-job protections. The RPC is service-role-only; browser roles receive no direct access.

## Orphan cleanup queue

`generation_media_cleanup_jobs` stores exact owner-prefixed object paths when immediate Storage compensation fails. `enqueue_generation_media_cleanup` validates the fixed generated-path format, owner binding and safe reason code, and is idempotent per object path. It refuses to enqueue a path already referenced by a canonical media row. The table and function are service-role-only.

### Cleanup path tombstone and race fence

A queued cleanup path is now a permanent tombstone: it is never reusable, even
after the Storage delete completes. Proposal 0016 installs a narrowly scoped
`BEFORE INSERT OR UPDATE OF owner_id, storage_path` trigger on the legacy
`media_assets` table. For generated object paths, the trigger validates that
the path is bound to the row owner, acquires the same transaction-scoped
advisory lock used by the cleanup enqueue RPC, and rejects any path already
present in the private cleanup queue (regardless of queue status).

The enqueue RPC acquires that advisory lock before checking `media_assets`
and inserting the tombstone. Therefore concurrent enqueue versus legacy
direct insert/update is serialized: either the media reference wins and
enqueue refuses, or the tombstone wins and the media write refuses. The
worker's final owner-scoped reference check remains defense in depth; the
tombstone closes the gap while external Storage deletion is in flight.

This deliberately prevents object-key reuse rather than trying to hold a
database transaction open across an external Storage request. Advisory hash
collisions can only serialize unrelated paths; they cannot weaken the fence.

This proposal intentionally does not add the cleanup worker/claim lease protocol. Until that worker is implemented, the queue records orphans durably but does not delete them automatically.

## Tests

The PostgreSQL 17 workflow now builds a disposable fixture matching the live legacy `media_assets` schema, applies proposals 0012–0016 in order, and runs the new 0016 SQL invariants:

- successful atomic asset insertion and job completion;
- trusted owner/project binding and pending moderation metadata;
- exactly one media row for the job;
- consumed lease rejection;
- cross-owner object path rejection;
- provider/user filename spoof rejection;
- idempotent exact-object cleanup enqueue;
- cleanup enqueue refusal when the object is already referenced by a canonical media row;
- unsafe cleanup path rejection;
- browser-role denial and service-role-only access.

No production DB is accessed by the workflow.

## Remaining gates

- Add a concrete backend repository adapter that calls this RPC and maps its result into the ingestion service's repository protocol.
- Add a private owner-scoped generation job receipt/status endpoint so a worker can reconcile a lost commit response without re-uploading.
- Implement cleanup queue claim/lease/retry/dead-letter worker and test crash recovery.
- Add integration tests for Storage upload followed by atomic RPC commit and compensation.
- Complete SSRF-safe provider fetch, media parser/scanner, quota/rate limiting and moderation.
- Review the live schema, privileges, lock duration and index build strategy before any production migration.
- Keep provider execution, billing, generation API, and deployment disabled until separately approved.

## Safety

This is a proposal only. No live schema, data, Storage objects, Render service, secrets, provider calls, credits, payments or user files were changed. Do not move this SQL into `supabase/migrations/` or apply it without explicit approval.
