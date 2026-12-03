# Generation pipeline blockers — 2026-11-30

Status: READ-ONLY AUDIT / DESIGN NOTES. This document is not an executable migration and authorizes no production changes, paid provider calls, deployment, or merge.

## Scope

Reviewed the generator candidate branch `feature/studio-generators-foundation`:
- `supabase/migrations/0013_generation_jobs_and_assets.sql`
- quote-index migrations `0015`–`0017`
- image, video, music, speech and generation-job services.

Compared against the live Supabase schema observations recorded in the production schema reconciliation audit.

## Release blockers

### 1. Existing media_assets schema is incompatible with candidate inserts

Live `public.media_assets` currently has legacy columns:
- `owner_id` (NOT NULL)
- `project_id`
- `file_name` (NOT NULL, no default)
- `file_type`
- `storage_path`
- `metadata`
- `created_at`

Candidate image/video/music/speech services POST these newer fields:
- `kind`
- `bucket_id`
- `object_path`
- `mime_type`
- `file_size_bytes`
- `generation_job_id`
- optional `duration_seconds`

They omit `file_name`, which is NOT NULL in the live table. They also do not populate the legacy `file_type` and `storage_path` columns. Therefore the current candidate asset inserts cannot work against the observed live table.

Migration 0013 uses `CREATE TABLE IF NOT EXISTS public.media_assets`. Since the table already exists, this does not evolve it by adding the missing columns. Its subsequent policy/index statements can then fail because the referenced new columns do not exist.

**Required compatibility approach:** keep existing legacy columns and add new nullable/validated columns through a reviewed additive migration only after migration-history reconciliation. Update every service insert to populate both representations:
- `file_name`: server-generated safe basename (never client-supplied)
- `file_type`: validated MIME type
- `storage_path`: server-generated private object path
- `kind`, `bucket_id='studio-media'`, `object_path`, `mime_type`, `file_size_bytes`, `generation_job_id`

The server must derive owner, path, basename, MIME and byte count. Do not trust client values for these fields.

### 2. Generation job table does not exist in the observed live schema

The live schema check found no `public.generation_jobs` table. Candidate routes/services depend on it for every generation request and polling operation. No candidate generator can be considered production-ready until a reviewed additive schema has been reconciled with the live database and tested in a disposable environment.

### 3. Candidate RLS grants too much write authority

Migration 0013 grants authenticated users SELECT, INSERT, UPDATE and DELETE on `generation_jobs`, with an owner-only row policy. Owner scoping is not enough for a financial job ledger: an owner could potentially alter their own job status, provider identifiers, estimated/actual cost, confirmation timestamp or settings, or delete the record.

**Required approach:** authenticated clients should receive read-only access to their own safe job projection, or no direct table access; writes and state transitions should be performed through trusted server-side functions/service role with strict state-transition validation. Never accept client-supplied costs, provider job IDs, owner IDs or completion state.

### 4. Quote IDs are deterministic and do not expire

Image, video, music and speech quote IDs are hashes of content/settings. Repeating the exact same request produces the same ID. The unique index makes that quote permanently single-use, so a legitimate retry/repeat of identical content can remain blocked indefinitely.

The services perform a read-before-create check, which is not atomic. The unique index is useful as a final guard against concurrent duplicate insertion, but the losing request must map the unique-constraint conflict to a safe 409 response. A read-before-write check alone is not concurrency protection.

**Required approach:** issue a cryptographically random, one-time quote token with server-side expiry and a stored immutable snapshot of quote basis/pricing. Consume it atomically in a database transaction/RPC when the user confirms. Expired quotes can be recalculated; retries must be idempotent by request/operation ID without charging twice.

### 5. Estimates and actual provider costs are conflated

- Image flow writes the estimate into `actual_cost_usd`.
- Music flow writes the estimate into `actual_cost_usd`.
- Speech flow stores estimate bounds but does not consistently persist an actual provider cost.
- Video attempts to calculate actual cost from provider usage tokens; if unavailable, it falls back to the estimate in the response.

This makes accounting reports misleading. Provider estimate, provider-reported actual cost, customer credit debit and any platform margin must be separate immutable ledger entries. Unknown actual cost must remain NULL/unknown, not be replaced with an estimate.

### 6. Generation execution and confirmation are not consistently separated

The generic generation-job confirmation helper records consent and explicitly says no provider is called. However, the image/music/speech/video service functions create/advance jobs and call providers within the same request flow. Before release, all paid actions must use one consistent server-side confirmation path, verify the current quote, atomically reserve the user's credits, persist an idempotency key, and only then enqueue durable work.

### 7. Durable job recovery is not yet proven

Provider calls and storage uploads are performed in request handlers with long HTTP timeouts. A Render restart, client disconnect, provider timeout or process crash can leave a paid provider operation running while the app loses the result or leaves a job stuck. Video polling is present, but durable recovery, worker leasing, retries, reconciliation and orphan cleanup have not been demonstrated.

Use a durable queue/worker with idempotent transitions and a reconciliation process before exposing generation to users.

## Required test gates before any production release

1. Build a disposable test database using the exact observed legacy `media_assets` shape.
2. Apply only the proposed additive migration to that disposable database; verify it preserves all existing columns, constraints, rows and owner RLS.
3. Test all four media inserts (image, video, music, speech) and assert both legacy and new columns are populated.
4. Test that authenticated users cannot forge job status, provider IDs, costs, ownership, confirmation, or delete jobs.
5. Race two concurrent confirmations using the same quote token; exactly one operation may reserve/execute.
6. Test quote expiry, identical repeated prompts, client retries, provider timeouts, Render restarts and worker recovery.
7. Verify estimate, actual provider cost, user credit debit and refund are distinct ledger events.
8. Verify private storage, owner-folder enforcement, signed URL expiry, and cleanup after partial failures.
9. Do not run a paid provider test until a specific cost cap and explicit approval are agreed.

## Current decision

The generator branch is a useful implementation prototype, not a safe production release. Do not merge it, replay migration 0013, enable its routes in production, or call paid providers yet. First reconcile the migration baseline, add backward-compatible media fields, restrict job writes, implement atomic quote/credit reservation, and pass the disposable-database test gates.
