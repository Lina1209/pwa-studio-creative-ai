# Generated media atomic repository adapter

Date: 2026-11-30  
Status: isolated backend implementation; not wired to FastAPI, a worker, or production.

## What this slice adds

`backend/app/services/generation_media_repository.py` implements the repository contract required by the existing generated-media ingestion service. It is intentionally separate from app startup and API routes.

### Lease-bound binding lookup

- Uses the server-only Supabase service credential.
- Reads only the required `generation_jobs` fields: job ID, owner ID, project ID, attempt, lease token, status, and lease expiry.
- Filters by the exact job, attempt, lease token, and `running` state.
- Rejects missing, ambiguous, malformed, or expired leases.
- Does not accept owner/project IDs from the browser or provider.

### Atomic media commit

- Calls only the proposed `commit_generation_media_asset` RPC from PR #60.
- Sends the exact job/attempt/lease plus validated object path, generated display name, MIME type, byte size, and SHA-256.
- Does not send owner ID or project ID: the database derives both from the locked generation job.
- The RPC contract inserts one row into the existing legacy `media_assets` schema and marks the job succeeded in the same transaction.
- Validates the returned asset owner, project, filename, moderation state, category, size, checksum, and schema version.
- Maps the database stale-lease SQLSTATE to a safe `WorkerLeaseLost` error.
- Rejects invalid paths before any RPC call and keeps raw PostgREST response bodies out of exceptions.

### Durable orphan cleanup

- Implements `record_orphan_cleanup` using the proposed `enqueue_generation_media_cleanup` RPC.
- Validates the fixed private bucket path, owner prefix, and reason allowlist before enqueue.
- The actual cleanup claim/retry worker and its repository adapter remain separate in PR #62.

### Lost-response reconciliation

A worker may lose the HTTP response after the database committed the asset and marked the job succeeded. A blind retry would fail the active-lease check. This slice therefore adds a reconciliation read:

1. Look up the job by its server-side job ID.
2. Require the same attempt and `succeeded` status.
3. Read only the `result_asset_id` attached by the atomic commit.
4. Fetch the asset using both its ID and the job-derived owner ID.
5. Require the media row's owner, project, generation-job metadata, attempt, filename, and moderation fields to match.
6. Return the canonical asset receipt without uploading a second object.

The reconciliation query never selects or returns `storage_path`, bucket IDs, signed URLs, provider URLs, or raw metadata to the browser.

If the RPC transport fails or returns an ambiguous server error and reconciliation cannot prove whether the transaction committed, the ingestion service **retains the uploaded object** and reports an unknown outcome. It does not enqueue deletion or run compensating delete in this state, because the database may already reference that object. A definitive 4xx rejection or stale-lease response is handled separately and may safely trigger exact-object compensation.

## Security and trust boundaries

- Service credentials stay server-side.
- All HTTP requests use short bounded timeouts and disable redirects.
- Only fixed Supabase REST/RPC paths are called; no provider URL or browser-supplied URL is accepted.
- Owner and project bindings come from the verified job row and are checked again in the atomic RPC result.
- The generated object must use the fixed private `studio-media` bucket and exact owner-prefixed UUID path.
- The database RPC must remain service-role-only and must be reviewed as a `SECURITY DEFINER` boundary before use.
- New assets remain private and `moderation_status=pending`; this slice does not publish or grant download rights.

## Validation

The new workflow runs:
- backend compile;
- repository adapter tests (lease binding, atomic RPC payload, stale lease mapping, receipt validation, cleanup enqueue, lost-response reconciliation, error redaction);
- existing ingestion, private Storage, cleanup worker/repository, and media upload regression tests.

The tests mock HTTP/PostgREST boundaries. They do not prove a live Supabase Storage roundtrip or a deployed RPC.

## Dependencies and release gates

- Code stack: PR #57 → PR #59 → PR #62 → this PR.
- SQL dependency: PR #60, proposals 0016–0017. Those files remain proposal-only and are not copied into production migrations by this slice.
- Review the exact SQL and its PostgreSQL 17 disposable tests before considering any staging use.
- Next staging gate: disposable Supabase project + private test bucket + approved schema/RPC proposal + live upload/commit/read/delete roundtrip + cleanup recovery test.
- Only after that, separately review worker startup, scheduling, observability, rate limits, media scanning, moderation, and user-facing media-library refresh.

## Explicitly not done

- No API route, worker process, scheduler, provider fetcher, generator, or frontend call is wired.
- No new generation jobs can be submitted from the app.
- No credits, billing, or payments are touched.
- No production Supabase schema/data, Storage, Render, environment variables, secrets, or user files were changed.
- No PR was merged and no deployment was made.
