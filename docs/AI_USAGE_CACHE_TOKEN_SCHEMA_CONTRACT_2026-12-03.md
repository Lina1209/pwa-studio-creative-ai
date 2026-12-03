# AI usage cache-token schema contract

**Status:** read-only production schema inspection + proposed additive contract.  
**Observed:** 2026-12-03.  
**Target:** canonical Supabase project `PWA Studio Cr AI` only. No schema changes were applied.

## 1. Live `public.ai_usage` snapshot

The connected canonical project reports:

| Column | Type | Nullable | Notes |
| --- | --- | --- | --- |
| `id` | bigint | no | identity primary key |
| `request_id` | uuid | no | unique |
| `user_id` | uuid | no | FK to `auth.users(id)`, ON DELETE CASCADE |
| `endpoint` | text | no | CHECK currently allows only `chat`, `prompts` |
| `provider` | text | no | |
| `model` | text | no | |
| `input_tokens` | integer | yes | non-negative CHECK |
| `output_tokens` | integer | yes | non-negative CHECK |
| `total_tokens` | integer | yes | non-negative CHECK |
| `cost_usd` | numeric | yes | non-negative CHECK |
| `cost_source` | text | yes | |
| `created_at` | timestamptz | no | default `now()` |

Observed constraints: primary key on `id`, unique `request_id`, FK on `user_id`, endpoint allowlist, and non-negative checks for token counts and cost.

Security boundary observed:
- RLS is enabled.
- No row policies were returned for this table.
- `service_role` has INSERT; no authenticated/anon table grants were returned.
- Keep this as server-side telemetry. Do not add client grants or client-facing policies for this change.

The table currently has 16 rows. No row contents were read.

## 2. Proposed additive cache field

Add one nullable integer column:

```sql
ALTER TABLE public.ai_usage
  ADD COLUMN cached_input_tokens integer;

ALTER TABLE public.ai_usage
  ADD CONSTRAINT ai_usage_cached_input_tokens_check
  CHECK (
    cached_input_tokens IS NULL
    OR (
      cached_input_tokens >= 0
      AND input_tokens IS NOT NULL
      AND cached_input_tokens <= input_tokens
    )
  );
```

Semantics:
- `NULL` means the provider did not supply a trustworthy cache breakdown, or the breakdown was unavailable.
- `0` means the provider explicitly reported zero cached input tokens (or the adapter has a verified no-cache billing contract).
- A positive integer is the provider-reported cache-hit subset of `input_tokens`.
- Do not add a default of zero: it would turn unknown historical usage into falsely precise data.
- Do not infer cached tokens from pricing or from a cache hit-rate estimate.

The proposed constraint is additive and does not rewrite existing rows. It intentionally rejects a cached count if the total input count is unknown.

## 3. Safe rollout order

This is a proposal, not an executable production migration.

1. Reconcile the repository's migration baseline with the live database first.
2. Produce a correctly numbered migration only after that reconciliation.
3. Review the SQL, constraint, and rollback implications.
4. Apply the additive migration to a disposable database fixture and run schema/constraint tests.
5. Obtain separate approval before applying it to the canonical production project.
6. Verify the column and constraint on the live project after an approved migration.
7. Only then update `record_ai_usage` to include `cached_input_tokens`.
8. Verify one server-side insert with a synthetic request in a safe test environment; do not create synthetic production telemetry rows.

Do not deploy backend code that sends the new field before the column exists. PostgREST rejects an unknown JSON column, and the current telemetry writer sends one row payload; a premature field could cause the entire telemetry insert to fail.

## 4. Migration-history blocker

The canonical project currently returns an empty migration list, and the previously inspected database did not expose `supabase_migrations.schema_migrations`. The repository contains historical SQL files whose early schema does not match the current live project. Therefore:

- Do not invent a migration sequence number.
- Do not replay historical migrations.
- Do not apply the SQL above directly.
- Do not change RLS, grants, or service-role boundaries to make this field work.

The baseline must be reconciled before any production DDL.

## 5. Out of scope

This field is only token-usage telemetry. It does not by itself calculate provider cost, settle reservations, or represent image/audio/video generation units.

Future modality accounting should be designed separately rather than stretching the current `endpoint` allowlist. Keep provider/model, modality, unit type, pricing version, and provider-reported cost as explicit dimensions in a later reviewed contract. Never compare unlike units as if they were tokens.

## 6. Compatibility with current application code

The current `AIResult` model has an optional `cached_input_tokens` value, but the current usage writer intentionally omits it. This is the safe compatibility state until the schema addition is reviewed and deployed.

No production database, RLS policy, grant, storage bucket, Render setting, provider key, or deployment was changed during this inspection.
