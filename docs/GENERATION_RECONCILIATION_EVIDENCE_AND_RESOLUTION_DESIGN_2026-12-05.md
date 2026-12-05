# Generation reconciliation: evidence and operator resolution

Status: design proposal only. This document does not add a migration, endpoint, UI mutation, provider call, or production change.

Base: owner reconciliation API branch at `cbdc3ac5ea677b22843241555c50e90821d4b4ac`.

## 1. Current verified foundation

- The owner-only read endpoint `GET /api/admin/generation-reconciliation` exposes a bounded allow-list and does not return prompts, raw settings, storage paths, provider payloads, credentials, or raw provider error messages.
- The queue classifies `unknown_submit`, `submitting`, `succeeded_cost_unknown`, and `needs_review`.
- Backend unit tests and the disposable PostgREST JSONB-filter integration test passed on the base commit.
- The owner UI is in a separate synchronized draft PR #169; frontend syntax check #191 passed.
- Provider actual-cost work is already represented by open PRs #159 (Gemini TTS usage), #160 (Gemini image usage), #161 (Lyria fixed successful-request cost), and #162 (preserve provider-confirmed costs through transient accounting-write failures). These are not merged; they must be reviewed as a coordinated cost-accounting stack before being treated as live.
- PR #58 contains a separate PostgreSQL 17 proposal with `generation_provider_attempts`, but its job schema uses `user_id/job_type/request_snapshot` and worker leases. The current generator code uses `owner_id/kind/settings`. Do not copy or apply PR #58's SQL directly; reconcile schema and identity contracts first.

## 2. Non-negotiable rules

1. Never automatically retry an ambiguous provider submission.
2. Never mark a job succeeded, failed, or free solely because a provider lookup returned no result. A missing result can mean retention expiry, wrong account/project scope, or an unsupported lookup.
3. Never infer actual cost from an estimate, local success status, generated media file, or operator guess.
4. Only provider evidence or an explicitly documented fixed-price contract can establish provider-confirmed cost.
5. Evidence must be metadata-only: no API keys, access tokens, raw prompts, raw provider responses, customer content, signed URLs, or storage object paths.
6. Every evidence attachment and resolution must be owner-only, append-only, idempotent, and recorded in the immutable admin audit trail.
7. A resolution must never overwrite an existing non-null provider-confirmed `actual_cost_usd` with null or a lower-confidence estimate.
8. Keep unresolved cases visible; “not found” is an evidence observation, not proof of no charge.

## 3. Evidence record contract

Proposed append-only table: `generation_reconciliation_evidence`.

Fields:
- `id uuid primary key`
- `job_id uuid not null references generation_jobs(id)`
- `actor_user_id uuid not null references auth.users(id)`
- `evidence_kind text not null`: `provider_operation_lookup`, `provider_billing_export`, `provider_usage_record`, `provider_support_confirmation`, `published_fixed_price_contract`, `other_documented`
- `provider text not null`, `model text`, `provider_account_ref text` (opaque internal alias only; never account secrets)
- `provider_request_ref text` (bounded opaque ID; not a URL or credential)
- `provider_outcome text not null`: `accepted`, `succeeded`, `failed`, `no_charge_confirmed`, `not_found`, `unknown`
- `observed_at timestamptz not null`
- `actual_cost_usd numeric(18,8)`, `currency char(3)`
- `evidence_ref text` (short internal reference to a separately controlled document; never a public or signed URL)
- `evidence_sha256 char(64)` (integrity fingerprint of the source artifact held outside this table)
- `operator_note text` (strict length cap; no raw provider payload or user content)
- `created_at timestamptz not null default now()`

Constraints:
- `actual_cost_usd >= 0`; currency required when cost is supplied.
- `provider_outcome='no_charge_confirmed'` requires explicit provider-origin evidence kind and an evidence reference/hash.
- `provider_outcome='not_found'` cannot be used as a no-charge resolution.
- Reject future `observed_at` values beyond a small clock-skew tolerance.
- RLS enabled; revoke all from anon/authenticated; service_role only.
- No UPDATE/DELETE/TRUNCATE grants; append-only enforced by grants and, if appropriate, a trigger.
- Index by `job_id, created_at desc`; cap records per job and per request.

## 4. Resolution contract

Do not add a generic “close” button. Use a small explicit state machine:

- `provider_success_cost_confirmed`: requires evidence outcome `succeeded` or `accepted` plus non-null non-negative actual cost, or a validated published fixed-price contract record. Updates job cost only if currently null; sets reconciliation flag false only after all consistency checks pass.
- `provider_failure_no_charge_confirmed`: requires evidence outcome `no_charge_confirmed`; does not claim that a mere `not_found` proves no charge. It may close the provider-submission ambiguity but must preserve a separate cost state if billing remains unknown.
- `provider_outcome_still_unknown`: records operator review and leaves the job in the queue. This is not a terminal resolution.
- `provider_not_found`: records a lookup observation and leaves the job unresolved unless independent provider billing evidence confirms no charge.

Resolution request must include:
- `evidence_id`
- `resolution`
- `idempotency_key` (UUID or sufficiently random opaque key)
- optional bounded note
- expected current job `updated_at` or version for optimistic concurrency.

Atomic transaction requirements:
1. Lock the target generation job row.
2. Verify authenticated actor is the configured immutable owner (same `require_admin` policy as the read endpoint).
3. Verify evidence belongs to this job, was created by an authorized owner operator, and has a compatible outcome.
4. Verify idempotency key has not been used for a different request.
5. Validate current job status, submission marker and existing actual cost.
6. Apply only the allowed state/cost transition.
7. Insert an immutable `admin_audit_log` row with actor, action, entity type/id and safe metadata (evidence id/hash, prior/new status, prior/new cost, currency, resolution, request id).
8. Commit all writes atomically; on any failure, change nothing.

The API must not accept a caller-supplied arbitrary SQL patch, raw settings object, cost basis, provider payload, or arbitrary audit metadata.

## 5. API proposal

- `POST /api/admin/generation-reconciliation/{job_id}/evidence` — append a validated evidence record; no job state change.
- `POST /api/admin/generation-reconciliation/{job_id}/resolve` — perform one evidence-backed, idempotent state transition.
- Keep the existing GET endpoint read-only.
- No retry endpoint in this tranche. No refund, quota release, user credit adjustment, or provider resubmission.
- Return a safe read model after mutation; never return raw evidence documents or internal secrets.

## 6. UI proposal

Inside the existing owner reconciliation panel:
- “Добавить доказательство” opens a compact form with evidence kind, outcome, provider/model, observed time, request reference, optional actual cost/currency, evidence reference/hash and short note.
- Show evidence timeline with who/when/source/outcome and whether it is sufficient for resolution.
- Show separate actions only when valid evidence exists: “Подтвердить успех и стоимость” or “Подтвердить отказ без списания”.
- “Не найдено” and “Исход неясен” are informational outcomes and must leave the case open.
- Confirmation dialog displays the exact job ID, evidence ID, proposed state change and cost before submission.
- Show immutable audit event after success. Disable duplicate submissions while request is in flight.

## 7. Required tests before implementation can be accepted

- Non-owner receives 403 on GET, evidence POST and resolve POST.
- Owner cannot attach evidence to another job by changing job ID.
- Reject malformed IDs, unsupported evidence kinds/outcomes, oversized notes/references, negative cost, invalid currency and future timestamps.
- Reject `not_found` as proof of no charge.
- Reject success resolution without compatible evidence and actual cost.
- Reject no-charge resolution without provider-origin no-charge evidence.
- Existing non-null actual cost cannot be erased or overwritten by lower-confidence evidence.
- Concurrent resolution requests: exactly one state transition and one audit event; idempotent replay returns the original result.
- Failure between job update and audit insert rolls back both.
- Evidence and audit rows cannot be updated/deleted by service_role through ordinary REST permissions.
- PostgREST integration verifies exact filters and response shape against disposable PostgreSQL.
- Browser test verifies owner-only rendering, form validation, confirmation and refresh.
- No live provider calls, no production data, no Supabase Mirror.

## 8. Sequencing and dependencies

1. Review/coordinate PRs #159–#162 for evidence-based cost capture and transient accounting-write resilience.
2. Keep PR #167 read-only and validate its final API contract.
3. Keep PR #169 read-only UI aligned with the API.
4. Confirm the actual deployed `generation_jobs` schema from a controlled schema snapshot before writing any migration. Existing historical proposal PR #58 is a different schema and is not a drop-in migration.
5. Implement evidence storage + atomic SQL resolution in a separate migration/PR with disposable PostgreSQL tests only.
6. Add owner-only API and unit/route tests.
7. Add UI evidence timeline and explicit confirmation workflow.
8. Only after review and explicit owner approval: plan staging migration and deployment. No production action is implied by this design.

## 9. Explicitly out of scope

- Provider API calls or retries.
- Billing portal scraping.
- Refunds, payments, credits, quota restoration or user balance changes.
- Automated “no charge” conclusions.
- Production schema changes, deployments, or touching the separate Supabase Mirror project.
