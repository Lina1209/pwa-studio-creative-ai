# PWA Studio — Production schema reconciliation audit
Date: 2026-11-30
Status: read-only audit; no production changes made.

## Executive result

The generator foundation branch is not safe to merge or deploy as-is. The live Supabase database already contains a legacy `public.media_assets` table with a different contract from the generator branch. The generator migration `0013_generation_jobs_and_assets.sql` uses `CREATE TABLE IF NOT EXISTS public.media_assets (...)`; because the table already exists, PostgreSQL skips the new table definition, but the migration later creates an RLS policy that references `bucket_id` and `object_path`, which do not exist in the live table. The migration therefore cannot be applied unchanged.

The live table is currently empty (0 rows), which lowers data-migration risk, but does not remove the need for a compatibility migration. Preserve the existing table and legacy columns; do not create a second media library or rename/drop existing columns.

## Verified live schema

Live `public.media_assets` columns:
- `id uuid NOT NULL DEFAULT gen_random_uuid()`
- `owner_id uuid NOT NULL`
- `project_id uuid NULL`
- `file_name text NOT NULL`
- `file_type text NULL`
- `storage_path text NULL`
- `metadata jsonb NOT NULL DEFAULT '{}'`
- `created_at timestamptz NOT NULL DEFAULT now()`

Live constraints:
- primary key on `id`
- `owner_id` references `auth.users(id)` with cascade delete
- `project_id` references `projects(id)` with set null

Live RLS:
- RLS is enabled.
- Existing policy `media_assets_owner` is `ALL`, with both USING and WITH CHECK constrained to `owner_id = auth.uid()`.

Current row counts from the audit:
- `projects`: 7
- `media_assets`: 0
- `characters`: 0
- `voice_profiles`: 0
- `studio_prompts`: 0
- `ai_usage`: 16
- `user_reports`: 1
- `admin_audit_log`: 4
- `user_suspensions`: 2

No live `generation_jobs` table was found. No complete wallet, credit transaction, payment, refund, or payout ledger tables were found. `ai_usage` is telemetry, not a wallet or financial ledger.

## Generator branch contract mismatch

The candidate generator services write and read:
- `generation_jobs`
- `media_assets.generation_job_id`
- `media_assets.kind`
- `media_assets.bucket_id`
- `media_assets.object_path`
- `media_assets.mime_type`
- `media_assets.file_size_bytes`
- optional dimensions and duration

The live media table instead uses legacy `file_name`, `file_type`, and `storage_path`. The services in the candidate branch write the newer fields directly. The mismatch is a production blocker.

## Other migration sequencing risk

The main branch currently contains two files with the same migration prefix:
- `0005_cloud_projects_and_storage.sql`
- `0005_moderation_admin.sql`

The candidate branch has additional migration files, including `0012_moderation_admin.sql`, `0013_generation_jobs_and_assets.sql`, and quote-idempotency migrations `0015`–`0017`.

The live migration history previously appeared empty in the available audit. Before any production migration, reconcile the repository migration set against the actual live schema and migration history. Do not assume that every SQL file has or has not been applied based only on the file names.

## Required safe implementation plan

### Gate 1 — Establish one canonical migration history
1. Export/read the live schema and migration history.
2. Compare each existing table, constraint, index, policy, function, and Storage policy with repository migrations.
3. Resolve duplicate migration prefixes without replaying already-applied DDL.
4. Produce a reviewed baseline/reconciliation record before adding new migrations.

### Gate 2 — Additive media compatibility migration
1. Keep the existing `media_assets` table and all legacy columns.
2. Add the new generator fields with `ADD COLUMN IF NOT EXISTS`.
3. Backfill only when a mapping is deterministic (for example, `object_path` from `storage_path`); do not guess MIME type, byte size, media kind, or file metadata.
4. Because the current table has zero rows, establish required values for new records without rewriting or deleting old user data.
5. Add foreign key from `generation_job_id` only after creating `generation_jobs`.
6. Reconcile the existing owner-only RLS policy with the stricter owner-folder rule. Do not accidentally broaden access or leave conflicting policies.
7. Verify private Storage bucket and object path ownership rules independently from database metadata RLS.

### Gate 3 — Durable generation lifecycle
1. Add `generation_jobs` with owner-scoped RLS and explicit confirmation before any paid provider call.
2. Make quote IDs unique per owner and single-use; do not derive a reusable idempotency token solely from prompt/settings.
3. Use atomic credit reservation before dispatch. A preflight balance check alone is vulnerable to concurrent requests.
4. Persist queued/processing/provider IDs and recover jobs after Render restarts, timeouts, or client disconnects.
5. Distinguish estimated provider cost, actual provider cost, unknown cost, and zero cost. Unknown must never be represented as zero.
6. Release or reconcile reservations on failure/cancellation and ensure retries cannot double-charge.

### Gate 4 — Financial source of truth
1. Implement an immutable USD-denominated ledger as the internal accounting source of truth.
2. Keep provider cost, platform price, user credit debit, payment, refund, and payout as distinct entries.
3. Store price-list version and quote snapshot on each confirmed job.
4. Convert/display local currencies (KZT, RUB, EUR, etc.) separately from the USD ledger, with timestamped exchange-rate snapshots.
5. Never allow frontend state or localStorage to set balances, role, or admin bypass.

### Gate 5 — Provider and release verification
1. Keep all provider keys server-side in Render.
2. Run unit/contract tests with mocked providers first.
3. Verify real provider access and price/region/rights limits in a controlled non-production test.
4. Verify Storage upload, signed URL expiry, playback, ownership isolation, and cleanup.
5. Only then open a pull request for review; merge and production migration remain separate explicit release steps.

## Current safety boundary

This audit created a separate documentation branch only. It did not modify `main`, merge a pull request, run SQL writes, change Supabase tables or policies, upload/delete Storage objects, change Render settings/secrets, trigger a deployment, or call a paid AI provider.

## Acceptance criteria before enabling generators

- Existing seven projects and all existing user data remain intact.
- A user cannot read, update, delete, or obtain a signed URL for another user's asset.
- No generation begins before the user sees and confirms its quote.
- Concurrent requests cannot overspend or create duplicate billable jobs.
- A failed job cannot appear as a completed media asset.
- Provider actual cost and user-facing price are independently auditable.
- No paid provider key is present in frontend bundles, logs, public metadata, or repository history.
