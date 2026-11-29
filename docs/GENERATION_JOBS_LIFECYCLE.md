# PWA Studio — Generation Jobs Lifecycle

**Status:** implementation contract / design artifact only.  
**Date:** 2026-11-29  
**Parent design:** `GENERATOR_STUDIOS_ARCHITECTURE.md`

This document defines how all creative studios should start, track, cancel, store and account for long-running generation work. It does not add endpoints, tables, provider integrations or migrations.

## 1. Current baseline

The backend currently exposes authenticated text endpoints for `/api/chat` and `/api/prompts`, plus account, community, moderation and messaging routes. The inspected FastAPI route module does not yet expose a generic generation-job API or a durable media-generation queue. DeepSeek is the configured text assistant; this must not be presented as an image, video, music, voice or 3D provider.

The existing credit-system document is a proposal, not a deployed wallet/ledger. The AI budget-admission work in PR #10 is a separate control for text-AI spend and is not a substitute for a future multi-provider generation ledger.

## 2. User-facing lifecycle

A generation is a durable job, not a request that must remain open in the browser.

1. **Draft** — user chooses a studio, prompt, output settings and private project destination.
2. **Quote** — backend validates the task and returns an expiring quote, estimated credits, provider/model, constraints and any uncertainty.
3. **Confirm** — user explicitly approves the quote. The client sends an idempotency key.
4. **Admit** — backend revalidates authentication, ownership, safety, entitlements, current price and budget; atomically reserves credits and concurrency capacity.
5. **Queue** — backend persists the job and outbox event before acknowledging it.
6. **Submit** — worker calls the provider using server-only credentials and a provider idempotency token when supported.
7. **Run** — worker updates normalized state and progress. The browser may close without losing the job.
8. **Collect** — worker retrieves output using a temporary provider URL where allowed, validates file type/signature/size, and stores it in the private media system.
9. **Settle** — verified provider cost is reconciled with the approved quote/reservation. Any additional charge requires fresh user approval; it must never be silently charged.
10. **Complete** — job becomes successful only after the output asset is safely persisted and linked to the user's project.
11. **Recover** — failures enter a classified retry, cancellation, refund or manual-reconciliation path.

The interface should distinguish provider generation success from storage persistence success. A provider may have completed a render while the platform is still safely transferring the result.

## 3. State machine

Allowed job states:

- `quoted` — quote generated, not yet approved.
- `queued` — approved, reserved and waiting for worker.
- `submitting` — provider submission in progress.
- `running` — provider accepted and is processing.
- `collecting` — provider output is ready; server is validating and persisting it.
- `succeeded` — private output asset persisted and accounting settled.
- `failed` — known terminal failure; accounting reconciled.
- `cancel_requested` — cancellation requested, provider outcome not yet confirmed.
- `cancelled` — confirmed cancellation and accounting reconciled.
- `reconciliation_required` — provider charge/job outcome or storage outcome is ambiguous; no automatic refund or duplicate submit.

Allowed transitions:

- quoted → queued (only after confirmation + atomic admission)
- queued → submitting
- submitting → running | collecting | failed | reconciliation_required
- running → collecting | failed | cancel_requested | reconciliation_required
- collecting → succeeded | failed | reconciliation_required
- cancel_requested → cancelled | running | collecting | reconciliation_required
- reconciliation_required → succeeded | failed | cancelled (operator or verified reconciliation only)

Terminal states are succeeded, failed and cancelled. A terminal job cannot be restarted; a retry creates a new job linked by `retry_of_job_id`.

Never infer failure solely from a timeout. A timeout after provider submission is ambiguous until provider status/idempotency reconciliation confirms the outcome.

## 4. API contract proposal

All endpoints require a valid Supabase access token, except a future public capability catalogue that contains no user data or secrets.

### Read capabilities
`GET /api/generations/capabilities`

Returns only currently enabled tasks/models and validated constraints. No provider credentials or private provider account data.

### Request a quote
`POST /api/generations/quote`

Example request:
```json
{
  "studio": "image",
  "operation": "text_to_image",
  "project_id": "uuid",
  "parameters": {
    "prompt": "A moonlit observatory above the clouds",
    "aspect_ratio": "16:9",
    "quality": "standard",
    "outputs": 1
  }
}
```

Response should include:
- `quote_id`, `expires_at`, `provider`, `model`, `pricing_version`;
- normalized constraints and any unsupported parameter notices;
- estimated provider cost and user-facing credit amount;
- approved maximum debit (not a promise that provider cost cannot exceed it);
- clear notes about uncertainty, output count and expected duration.

A quote is short-lived and is not a reservation.

### Create a job
`POST /api/generations`

Example request:
```json
{
  "quote_id": "uuid",
  "idempotency_key": "client-generated-unique-value",
  "confirm": true
}
```

The server reloads the quote, confirms it is unexpired and unchanged, revalidates owner/project permissions, safety and balance, then atomically creates the job and reserves the approved maximum. The client cannot send an authoritative price, provider cost, user ID, owner role, or balance.

Response: `202 Accepted` with `job_id`, current state and status URL. Repeating the same idempotency key for the same user returns the same job, not another charge or provider call.

### Read status
`GET /api/generations/{job_id}`

Only the owner of the job (or narrowly authorized moderation/admin workflows) may read it. Response contains safe progress, timestamps, output metadata after persistence, quote/reservation/settled credits and a user-safe error code. Do not expose provider raw errors, private provider URLs, internal prompts or credentials.

### List jobs
`GET /api/generations?project_id=...&cursor=...`

Returns only the caller's jobs, paginated and newest first. Never allow arbitrary user_id filtering.

### Cancel
`POST /api/generations/{job_id}/cancel`

Idempotent. Cancellation is a request, not a guarantee. If provider cancellation is unsupported or the provider has already incurred cost, show the actual outcome and apply the disclosed accounting policy.

### Retry
`POST /api/generations/{job_id}/retry`

Creates a new linked job with a fresh quote and explicit confirmation. Never silently rerun a paid operation.

## 5. Durable worker design

Recommended logical components:

- **Generation API:** auth, ownership, validation, quote and idempotent job admission.
- **Job repository:** durable state and optimistic/row-lock transition checks.
- **Outbox:** atomically records that a job needs processing in the same transaction as admission.
- **Worker:** claims jobs with a lease/heartbeat, submits provider requests and updates state.
- **Provider adapters:** normalize provider-specific submit/status/cancel/output operations.
- **Asset ingestor:** retrieves output, validates bytes and writes to private object storage.
- **Settlement service:** reconciles credit reservation and actual provider cost.
- **Reconciler:** finds expired leases, stale provider jobs, incomplete transfers and ambiguous charges.
- **Notification dispatcher:** emits opt-in notifications after state changes; notification failure must not roll back a completed generation.

A worker lease must expire safely if a worker crashes. A second worker may resume only after checking provider idempotency/status; it must not blindly submit a duplicate job.

## 6. Idempotency and concurrency rules

Use unique constraints at the database level, not only in application memory:
- unique `(owner_id, idempotency_key)`;
- unique provider job ID within provider namespace when present;
- one active reservation per generation job;
- unique outbox event key per job/event type.

Admission must be a single transaction that:
1. validates user entitlement and quote;
2. locks or atomically updates the relevant wallet/limit rows;
3. reserves credits and concurrency capacity;
4. inserts generation job;
5. inserts outbox event.

If any step fails, the transaction rolls back. Provider submission happens only after commit.

## 7. Cost and failure matrix

| Situation | Job outcome | Credit treatment |
|---|---|---|
| Validation or safety rejection before admission | no job or rejected quote | no debit |
| Insufficient balance / limit reached | not admitted | no debit |
| Worker fails before provider call, verified | failed | release reservation |
| Provider rejects request and confirms no billable work | failed | release or settle confirmed provider fee |
| Provider accepted, then client/browser disconnects | continues | keep reservation |
| Provider timeout after submission; outcome unknown | reconciliation_required | retain reservation; do not auto-refund or resubmit |
| Provider succeeds, storage transfer fails | reconciliation_required | preserve provider cost; retry transfer safely |
| Provider succeeds and output saved | succeeded | settle verified cost within approved amount |
| Actual cost exceeds approved maximum | reconciliation_required | do not silently debit extra; operator/platform absorbs or obtains new approval |
| User cancels while provider is running | cancel_requested until confirmed | settle only verified incurred cost under disclosed policy |
| Duplicate create request | same job | never reserve/debit twice |

If provider pricing metadata is unavailable, use a conservative pre-agreed settlement rule and disclose it. Never present an estimate as an exact provider charge.

## 8. Privacy and asset handling

- Every job and asset has an immutable owner ID.
- Project association is validated against that owner at admission and again before linking output.
- Provider credentials stay server-side.
- Temporary provider result URLs are treated as secrets and never returned as permanent public links.
- Persist outputs only to the approved private storage bucket after byte-level validation.
- Store file metadata, checksum, MIME detected from bytes, size, duration/dimensions and provider/model provenance.
- User deletion should remove or schedule deletion of the associated asset and record a minimal audit event.
- Admin access is limited to a legitimate moderation/operations purpose and audited.
- Do not use user uploads or generated likenesses for model training without explicit, separate consent.

## 9. Observability and operator controls

Track:
- queue wait, provider duration, transfer duration and end-to-end duration;
- provider/model success and failure rates;
- estimated vs actual cost and reconciliation variance;
- stale leases and jobs in reconciliation_required;
- storage transfer failures and orphaned assets;
- per-user/provider concurrency and budget usage.

Operator controls:
- disable a provider/model immediately;
- pause new paid jobs while allowing status reads and user project access;
- drain or cancel queued jobs safely;
- retry only jobs known to be safe;
- reconcile ambiguous charges with a reason and append-only audit record.

Logs must use job/request IDs and normalized error codes. Do not log raw prompts, uploaded media, provider tokens, signed URLs or secrets by default.

## 10. Minimum test matrix before first provider integration

1. Guest cannot create a paid generation.
2. Creator cannot read or cancel another user's job.
3. Creator cannot attach output to another user's project.
4. Admin role supplied by client has no effect.
5. Expired quote is rejected.
6. Quote price/model change after quote invalidates confirmation.
7. Same idempotency key returns the same job and reservation.
8. Concurrent create requests cannot overspend wallet or concurrency limit.
9. Worker crash after claim can be resumed without duplicate provider submission.
10. Timeout after provider submission enters reconciliation_required.
11. Storage validation rejects mismatched MIME, extension and byte signature.
12. Storage transfer retry does not duplicate asset or credit settlement.
13. Provider actual cost above approved amount does not trigger silent extra debit.
14. Cancellation handles both supported and unsupported provider cancellation.
15. User can still access, edit and export existing project data at zero credits.
16. Notification failure does not reverse a successful job.
17. Provider kill switch blocks new submissions without exposing provider credentials.
18. Audit records are created for operator reconciliation and manual adjustments.

## 11. Delivery gates

Do not implement a live provider endpoint until:
- correct PWA Studio Supabase project and migration ledger are identified;
- duplicate legacy migration prefixes are reconciled without renaming already-applied versions;
- credit ledger and pricing decisions are approved;
- storage bucket/policies/quota ledger are verified in a non-production project;
- durable queue/worker and reconciliation path exist;
- one provider adapter passes the test matrix in non-production;
- privacy, consent, licensing and deletion behavior are documented.

**Implementation recommendation:** ship the job lifecycle foundation once, then add Image, Voice, Video, Music, Avatar and 3D adapters behind feature flags. This prevents six studios from inventing six different queue, billing and asset-saving systems.
