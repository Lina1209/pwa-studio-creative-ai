# Generator media compatibility patch — review notes

Date: 2026-11-30
Branch: `fix/generator-media-legacy-compat-2026-11-30`
Base: `feature/studio-generators-foundation`

## Changes prepared

1. Added `backend/app/services/media_asset_compat.py`.
   - Derives the legacy `file_name`, `file_type`, and `storage_path` fields from server-generated object path and validated MIME type.
   - Rejects absolute paths, traversal segments, missing file names and missing MIME values.
2. Updated image, video, music and speech service inserts to populate the legacy columns as well as the candidate normalized media fields.
3. Added unit tests for the compatibility helper, including path traversal and invalid input cases.
4. Removed the assignment of estimated image/music provider prices to `generation_jobs.actual_cost_usd`. Those actual-cost fields now remain unknown until a provider-reported actual cost is available.
5. Added a proposed additive SQL draft under `supabase/drafts/`, not under `supabase/migrations/`. It preserves the legacy `media_assets` columns, proposes the missing normalized columns, adds the generation job table, and makes authenticated generation-job access read-only.

## Important boundaries

- This patch is based on the generator candidate branch, not the production `main` branch.
- The SQL file is a review artifact and is deliberately excluded from automatic migration discovery.
- No live Supabase schema, RLS policy, Storage object, Render environment variable, deployment, payment, or provider call was changed.
- No code has been merged into the candidate branch or production.
- Backend unit-test workflow run `46388539549` passed on the original helper/service patch head `6bd3f65532ec23be7f9db8635cf556e91a47eba9`. This validates the Python unit suite only; it does not execute the draft SQL against PostgreSQL or a clone of the live Supabase schema.

## Remaining release blockers

- Replace deterministic quote hashes with expiring random quote tokens and atomic one-time consumption.
- Add an atomic credit reservation/refund ledger before paid execution.
- Reconcile the migration baseline and duplicate migration prefixes before considering the SQL draft for a real migration.
- Add database integration tests against a disposable clone of the observed legacy schema.
- Review all service-role writes, job state transitions, durable worker recovery, and media cleanup.
- Confirm actual provider billing evidence before populating `actual_cost_usd`.

This PR is a partial compatibility fix for review only. It must not be merged into `main` or deployed as a complete generation release.


## Follow-up: draft SQL syntax correction
A static review found a malformed dollar-quote delimiter in the second PL/pgSQL `DO` block in `supabase/drafts/20261130_generation_pipeline_compatibility.sql`. The opening `DO $` / closing `END $` pair has been corrected to `DO $$` / `END $$;` in commit `aa3c9208fd04e81c7f5b2252569cbdb0a8cac7e8`.

This corrects the obvious block delimiter typo only. The draft still requires disposable PostgreSQL integration tests and full schema/RLS review; it remains outside automatic migrations and must not be applied to production.
