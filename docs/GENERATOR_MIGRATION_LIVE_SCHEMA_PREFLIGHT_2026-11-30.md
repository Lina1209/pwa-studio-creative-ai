# Generator migration vs live Supabase schema — disposable PostgreSQL 17 preflight
Date: 2026-11-30
Status: read-only audit + test design; no SQL executed against production.

## Executive result

**BLOCKED — candidate migration 0013 is not compatible with the verified live schema. Do not apply it to production or treat PR #54's backend unit-test success as SQL validation.**

The live `public.media_assets` table has exactly these columns:

| Column | Type | Nullability | Default |
|---|---|---:|---|
| id | uuid | NOT NULL | gen_random_uuid() |
| owner_id | uuid | NOT NULL | — |
| project_id | uuid | NULL | — |
| file_name | text | NOT NULL | — |
| file_type | text | NULL | — |
| storage_path | text | NULL | — |
| metadata | jsonb | NOT NULL | '{}' |
| created_at | timestamptz | NOT NULL | now() |

Read-only live inspection also confirms:
- `public.generation_jobs` does not exist.
- Existing media constraints are only the primary key and owner/project foreign keys.
- Existing RLS policy is `media_assets_owner`, command ALL, authenticated, with owner_id = auth.uid() for USING and WITH CHECK.
- Authenticated currently has SELECT/INSERT/UPDATE/DELETE on `media_assets`.
- No production changes were made by this audit.

## Exact failure path in candidate migration 0013

File: `supabase/migrations/0013_generation_jobs_and_assets.sql` on `feature/studio-generators-foundation`.

1. `CREATE TABLE IF NOT EXISTS public.generation_jobs` creates a new jobs table and grants authenticated SELECT/INSERT/UPDATE/DELETE. Its RLS policy permits all four operations on the caller's own row.
2. `CREATE TABLE IF NOT EXISTS public.media_assets` is a **no-op** because the live table already exists. PostgreSQL does not compare or add the candidate columns.
3. The subsequent media indexes use existing owner/project/created_at fields and can be created.
4. The migration then creates policy `Users manage own media asset metadata`, whose expression references `bucket_id` and `object_path`. Those columns do not exist in the live table, so policy creation fails with an undefined-column error.
5. The migration is not wrapped in one explicit transaction. Earlier statements may already have committed, leaving a partially applied state: a new `generation_jobs` table and broad client grants/policy, while the media policy step failed.

This is not merely a theoretical drift warning: the live schema shape makes the candidate migration's `IF NOT EXISTS` behavior unsafe as an evolution strategy.

## PR #54 compatibility draft: useful but not a release migration

File: `supabase/drafts/20261130_generation_pipeline_compatibility.sql`.

Positive changes:
- Adds normalized generator columns additively to the legacy media table.
- Keeps legacy columns and allows old rows to have NULL normalized metadata.
- Creates a server-managed `generation_jobs` table with authenticated SELECT-only policy and revokes authenticated INSERT/UPDATE/DELETE.
- Grants service_role access to the jobs table.

Remaining blockers:
- It is explicitly under `supabase/drafts/`, not migrations; keep it there until clone tests and review pass.
- It does not revoke authenticated writes or remove the existing permissive owner-only ALL policy on `media_assets`. Therefore it does not close the media-metadata client-write boundary.
- It does not by itself prove all existing frontend consumers can safely move to trusted server writes.
- It does not implement atomic quote consumption, wallet hold/refund, durable worker recovery, or actual provider-cost settlement.
- It must be tested against a faithful disposable clone, including existing policies, grants, indexes, constraints, triggers and Storage metadata assumptions.

## Job-table contract comparison

Candidate 0013 creates a job table with owner, project, kind, provider/model, status, prompt, settings, estimated/actual cost, confirmation timestamp, provider job ID and lifecycle timestamps. The columns broadly cover the candidate service's basic job shape, but the authorization model is unsafe for finance-bearing state: authenticated users receive full CRUD and an ALL owner policy. A browser could attempt to forge job state, provider IDs, completion, or cost fields.

PR #54's draft is materially safer for jobs: authenticated SELECT only; service_role performs writes. That is the direction to retain, subject to integration with the signed-quote + atomic credit-hold + outbox + worker architecture already designed in PR #2.

The candidate job schema still is not the complete finance contract: it has no atomic quote-consumption record, wallet hold, append-only ledger, outbox, worker lease, provider-operation journal, or settlement/refund lifecycle by itself.

## Required disposable PostgreSQL 17 test fixture

Create a new CI database/container only. Never point this test at the production Supabase URL, production credentials, or Render environment.

### Fixture setup
1. Start PostgreSQL 17 with a fresh disposable database.
2. Create minimal Supabase-like roles `anon`, `authenticated`, and `service_role`; create schema `auth`, function `auth.uid()`, and a minimal `auth.users(id uuid primary key)` table.
3. Create a minimal `public.projects(id uuid primary key, owner_id uuid not null)` table.
4. Create `public.media_assets` using the exact eight-column live definition in the table above, including the owner/project foreign keys.
5. Enable RLS and reproduce the live `media_assets_owner` ALL policy and authenticated CRUD grants.
6. Record a schema snapshot (columns, defaults, nullability, constraints, indexes, policies, grants) before applying any candidate SQL.

### Negative compatibility test
- Apply candidate migration 0013 to the disposable fixture inside a test harness that captures the expected failure.
- Assert that the migration fails when its media policy references missing `bucket_id` / `object_path`.
- Assert that the test detects any partially created `generation_jobs` table or grants after failure. This explicitly demonstrates why the migration must be transaction-wrapped and why it cannot be deployed as-is.
- The test must never continue by silently treating the partial schema as success.

### Draft migration acceptance tests (after a reviewed test-only revision)
- Apply the revised additive compatibility migration to a reset fixture and require a single transaction to succeed.
- Assert all legacy columns remain unchanged and present.
- Assert all normalized columns have the expected types/nullability; legacy rows remain valid.
- Assert FK/index/constraint definitions are present exactly once and are idempotent on a second test application where intended.
- Assert authenticated has SELECT only on `generation_jobs`; INSERT/UPDATE/DELETE are denied by both grants and RLS.
- Assert service_role can perform the intended job lifecycle operations.
- Assert existing `media_assets_owner` policy is explicitly accounted for; do not claim the media write boundary is server-only while authenticated CRUD remains.
- Add adversarial tests: user A cannot read user B's jobs/assets; user A cannot forge owner_id; users cannot change job status, provider_job_id, estimated/actual cost, or completion timestamps; duplicate job/quote replay and concurrent admission cannot double-reserve.
- Run the entire migration and RLS suite against PostgreSQL 17, matching the production major version.

### Storage and API acceptance tests (separate from SQL migration tests)
- Use a fake private Storage adapter and mocked provider; no paid API.
- Verify owner-derived object path, project/scene same-owner validation, MIME magic/container signature, byte limits, private bucket, and no public ACL.
- Verify database metadata is inserted only after successful object upload and cleanup/reconciliation handles failure between provider response, upload and DB insert.
- Verify signed URLs are short-lived and never stored in public metadata, logs, analytics, or long-lived browser storage.
- Verify a lost browser connection does not stop job completion; worker/outbox recovery must finish persistence independently of polling.
- Verify actual provider cost is recorded from provider evidence and settled against the held quote; estimates must never be mislabeled as actual spend.

## Safe implementation order

1. Freeze candidate migration 0013; do not apply it.
2. Build the disposable PG17 fixture and make the negative test reproduce the failure above.
3. Revise the additive compatibility draft transactionally and explicitly define the media write-boundary transition.
4. Run positive/negative schema, RLS, grant, replay and concurrency tests on the disposable clone.
5. Integrate the job lifecycle with PR #2's verified signed quote, atomic hold, outbox and append-only ledger. Keep all job writes service-side.
6. Implement the image-only worker and private Storage adapter with mocked provider and recovery tests.
7. Only after code review and test evidence, prepare a separate production migration plan with backup, rollback and explicit approval. No production change is part of this audit.

## Evidence and boundaries

- Live schema evidence: read-only query of `information_schema.columns`, `pg_constraint`, `pg_policies`, and `information_schema.role_table_grants` against Supabase project `kpfhliahuhdwskldilrl`.
- Candidate SQL inspected: migration 0013 and quote-idempotency migrations 0015–0017.
- PR #54 compatibility SQL inspected as draft only.
- No migration was applied; no row was written; no Storage object or provider call was made; no secrets, grants, deployments, payments or production data were changed.
