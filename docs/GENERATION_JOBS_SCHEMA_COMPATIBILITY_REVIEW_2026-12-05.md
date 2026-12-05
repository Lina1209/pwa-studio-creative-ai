# Generation jobs schema compatibility review — 2026-12-05

## Decision

**Do not merge or deploy the reconciliation API/UI stack yet. Do not apply any SQL to Supabase.**

The owner reconciliation endpoint in PR #167 currently reads `public.generation_jobs`. Existing generation services also create, read, and patch `generation_jobs`. A read-only inspection of the designated production project previously confirmed that `public.generation_jobs` does not exist there. Therefore the endpoint is not production-compatible today, and the generator persistence path itself has a schema/provisioning gap.

This document records the compatibility blocker and the safe implementation sequence. It is documentation only.

## Evidence reviewed

Repository: `Lina1209/pwa-studio-creative-ai`

Relevant implementation on the reconciliation feature branch:

- `backend/app/services/generation_service.py`
  - Inserts into `generation_jobs`.
  - Reads and updates rows by `id` and `owner_id`.
  - Uses `project_id`, `scene_id`, `kind`, `provider`, `model`, `status`, `prompt`, `settings`, `estimated_cost_usd`, `actual_cost_usd`, `currency`, `confirmation_required`, `confirmed_at`, `created_at`, `updated_at`, `completed_at`, `error_code`, and `error_message`.
- `backend/app/services/provider_submission.py`
  - Updates `generation_jobs` before the external provider call.
  - Persists `submission_state`, `submission_started_at`, and `reconciliation_required` inside JSONB `settings`.
  - Requires a returned representation to confirm the marker before the provider is called.
- Image, speech, music, and video services use the same `generation_jobs` resource for job creation, status, and cost updates.
- `backend/app/services/generation_reconciliation_admin.py` reads the same resource and expects `settings`, cost, provider, status, and timestamp columns.
- Existing `supabase/proposed/20261203_generation_reconciliation.sql` is **not compatible** with this implementation: it references `customer_generation_jobs`, `generation_outbox`, worker leases/fencing tokens, and a different job state model. It must not be treated as a migration for the current generator code.

Production schema inspection (read-only, designated project only) found:

- `public.generation_jobs`: absent.
- `public.admin_audit_log`: present, RLS enabled, service-role read/insert only; no update/delete/truncate privilege for that role, and no access for `anon` or `authenticated`.

No schema was changed during this review. The separate Mirror project was not accessed.

## Compatibility conclusion

There are two distinct gaps:

1. **Provisioning gap:** application code assumes `public.generation_jobs` exists, but it is absent from the designated project.
2. **Reconciliation readiness gap:** the owner queue only reads candidate rows. It does not establish provider acceptance, prove a no-charge outcome, or resolve actual cost. A provider `not_found` response is not proof that no charge occurred.

The current queue must remain read-only and fail visibly if its backing table is unavailable. Do not silently fall back to a different table or reinterpret the older proposed schema.

## Canonical schema contract to design next

A future migration must be derived from the current application contract, not copied from the older customer-wallet/outbox proposal. At minimum, the design must explicitly cover:

- Primary key `id uuid`; `owner_id uuid` referencing `auth.users(id)`.
- Nullable `project_id` and `scene_id` with verified foreign-key targets and deletion behavior.
- `kind`, `status`, `provider`, `model`, `prompt`, and JSONB `settings`.
- `estimated_cost_usd`, nullable `actual_cost_usd`, and `currency`.
- `confirmation_required`, `confirmed_at`, `created_at`, `updated_at`, `completed_at`, `error_code`, and `error_message`.
- Numeric precision, status/kind constraints aligned with the code, timestamp defaults, and indexes for owner history and reconciliation scans.
- RLS policies restricting end-user rows to `auth.uid() = owner_id`; server-side service-role access only where required.
- No public/anon access. Do not expose prompts, settings, provider payloads, storage paths, or error messages through the owner reconciliation API.
- The relationship used by `media_assets.generation_job_id` must be inspected and specified before adding a foreign key.
- A durable, explicit submission-state contract. Prefer dedicated columns or a versioned JSONB contract; if JSONB remains, validate allowed values and preserve unknown fields safely.

The design must explain how synchronous image/speech/music paths and asynchronous video path write terminal state and costs, including ambiguous provider submissions and local storage failures.

## Required next implementation sequence

1. Reconfirm referenced table/column/FK contracts from repository migrations and the designated project's read-only catalog.
2. Draft a **proposed-only** canonical `generation_jobs` migration matching the actual application contract. Do not apply it.
3. Add disposable PostgreSQL integration tests applying that migration and exercising exact PostgREST operations for create/list/get/patch, pre-submit marking, and the reconciliation OR filter.
4. Add RLS/privilege tests for owner isolation, service-role operations, and denial to anon/other users.
5. Add API tests against the disposable PostgREST fixture, including missing-table failure behavior and redaction.
6. Only after those gates pass, review the migration and API/UI stack as a whole. Production application requires separate explicit approval.

## Non-goals and safety boundaries

- No production SQL, migration, table creation, or data mutation.
- No provider calls, retries, refunds, quota release, or cost inference.
- No changes to the Mirror project.
- No PR merges or Render deployment.
- No secrets, prompts, raw provider responses, or signed storage URLs in audit metadata.

## Status

- Repository contract inspection: **completed for the listed service paths**.
- Production schema existence check: **read-only check previously completed; table absent**.
- Canonical migration: **not written**.
- Disposable migration/PostgREST integration: **not yet implemented**.
- Production compatibility: **blocked**.
