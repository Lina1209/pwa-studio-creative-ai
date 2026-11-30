# Generation job history API

Date: 2026-11-30  
Status: draft backend implementation; stacked on PR #63 and dependent on the proposed generation-jobs schema in PR #58. Not enabled in production.

## Endpoint

`GET /api/generation/jobs?limit=20&offset=0`

- Requires the existing verified Supabase Bearer JWT dependency.
- Owner identity comes only from the verified JWT subject; no user ID parameter is accepted.
- Every query includes `user_id=eq.<verified-sub>`.
- Default page size is 20; allowed range is 1–50.
- Offset is bounded from 0 to 10,000.
- Stable order is `created_at.desc,id.desc`.
- Invalid pagination values are rejected before any network request.

## Response

Returns an array with only:
- `id`
- `status`
- `job_type`
- `created_at`, `updated_at`, `completed_at`
- `attempt_count`, `max_attempts`

Prompts, request snapshots, provider/model details, idempotency keys, outbox payloads, lease tokens, and internal error codes are not selected or returned.

## Dependency and activation gate

The route depends on the proposed `generation_jobs` table and worker-state columns in PR #58 (especially proposal 0012 and 0014). It is not a live feature until those proposals are separately reviewed and applied through an approved migration process. PR #63 is also still a draft dependency.

No generation admission, provider call, credit reservation, payment, Storage write, or worker activation is added. CI tests mock the PostgREST boundary and do not claim a live Supabase integration.
