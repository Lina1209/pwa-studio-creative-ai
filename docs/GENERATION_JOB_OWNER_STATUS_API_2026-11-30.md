# Owner-scoped generation job status API

Date: 2026-11-30  
Status: draft backend implementation; depends on the generation-jobs SQL proposal (PR #58). Not enabled in production.

## Endpoint

`GET /api/generation/jobs/{job_id}`

- Requires a valid Supabase Bearer access token through the existing `get_current_user` dependency.
- The owner identity comes only from the verified JWT `sub`; there is no owner/user ID request parameter.
- The service validates both UUIDs as canonical lowercase UUID strings.
- The server queries the private generation-jobs table with both `id=eq.<job_id>` and `user_id=eq.<verified_sub>`.
- Missing and foreign-owned IDs return the same `404 Generation job not found` response.
- No client-supplied filters, project IDs, provider identifiers, or request snapshots are accepted.

## Response allowlist

Only these fields are returned:
- `id`
- `status` (`queued`, `running`, `retry_wait`, `succeeded`, `failed`, `cancelled`)
- `job_type`
- `created_at`, `updated_at`, `completed_at`
- `attempt_count`, `max_attempts`

The route never returns prompts, `request_snapshot`, idempotency keys, provider request IDs, outbox payloads, lease tokens, internal error codes, or service credentials.

## Server-to-Supabase boundary

- Uses only the server-side service-role key.
- Sends an explicit owner filter in addition to the job UUID.
- Uses a short bounded timeout and disables redirects.
- Upstream errors are converted to a generic 503 without returning response bodies, URLs, or credential material.
- The service-role key is never sent to the browser.

## Dependency and activation gate

This route depends on the schema from PR #58, especially:
- `generation_jobs` and its owner field from proposal 0012;
- status/attempt fields from proposal 0014.

The SQL remains under `supabase/proposals/`; no production migration has been applied. The route must not be deployed or considered live until the schema proposal is reviewed and applied through an approved migration process. This change does not admit jobs, call providers, spend credits, write Storage objects, or start workers.

## Tests

Mocked HTTP tests cover owner filters, minimal field selection, hidden/foreign job indistinguishability, invalid UUID rejection, missing server configuration, upstream error redaction, malformed receipts, and duplicate-row fail-closed behavior. These tests do not claim a live Supabase integration.
