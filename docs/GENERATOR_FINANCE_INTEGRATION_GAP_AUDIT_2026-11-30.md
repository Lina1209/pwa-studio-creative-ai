# Generator ↔ finance architecture integration gap audit

Date: 2026-11-30
Scope: candidate generator branch, PR #54, PR #29 and the broader finance/generation foundation in PR #2.
Status: read-only source review; no schema or runtime changes.

## Executive result

The correct next step is **not** to add another wallet or a second quote service. PR #2 already contains a substantial finance and durable-job architecture. The generator feature branch is a separate implementation line and currently bypasses that architecture.

Do not merge the generator branch directly into the PR #2 architecture, and do not apply either branch's migrations to production. First reconcile the incompatible job contracts and adapt the provider implementations to the durable worker boundary.

## 1. Existing candidate finance/generation capabilities in PR #2

Reviewed on branch `integration/clean-review`:

- `pricing_service.py`: server-owned pricing rules, random UUID quote IDs, HMAC-signed snapshots, owner binding, request hash, idempotency key, price version, expiry, maximum customer credit debit and maximum provider USD cost.
- `generation_pricing_quotes` and `store_generation_pricing_quote`: persisted immutable owner/idempotency quote snapshots.
- `create_credited_generation_job_with_outbox`: atomic generation job + outbox event + credit hold + ledger reservation.
- `create_plan_credited_generation_job_with_outbox`: wraps the credited admission with required daily/monthly/concurrency quota reservations.
- `credit_wallets`, `credit_holds`, append-only `credit_ledger`, hold release and worker terminal settlement functions.
- Provider operation journal, stable job idempotency, worker leases, provider cost events, budget admission and recovery controls.
- Payment-order and fulfillment idempotency foundations.

These are candidate-branch capabilities, not verified live production schema. PR #2 itself is a large draft PR with merge conflicts/unresolved mergeability and no claim of deployment.

## 2. Current generator feature branch gaps

Reviewed on `feature/studio-generators-foundation` plus PR #54:

- Image, video, music and speech services call provider APIs inside the synchronous HTTP request path.
- Their quote IDs are deterministic hashes of prompt/settings. A read-before-write query tries to prevent reuse; this is race-prone.
- The services write a simpler `generation_jobs` contract using fields such as `owner_id`, `kind`, `prompt`, `settings`, `estimated_cost_usd`, `actual_cost_usd`.
- The PR #2 job contract uses a different canonical model: `user_id`, `job_type`, `request_snapshot`, `pricing_snapshot`, idempotency key, worker/outbox lifecycle and credit hold.
- The PR #2 worker currently has a provider-neutral image worker contract. It explicitly says no real provider is registered by default; health reports image generation unavailable until a provider is registered.
- The worker execution contract currently handles image jobs, not the candidate branch's Google video, Lyria music and Gemini speech flows.
- PR #29 adds an image-only quote nonce and atomic image-attempt quota RPC. It does not replace the complete signed pricing quote / credited job / worker lifecycle.

## 3. Media schema and PR #54

PR #54's helper preserves the live legacy `media_assets` columns (`file_name`, `file_type`, `storage_path`) while also writing the newer media metadata fields. This addresses a real compatibility problem found in the live project.

However, PR #54 is based on the generator feature branch. Its generation-job compatibility SQL draft must not be carried into PR #2 unchanged: the two branches use different job table contracts. The media-assets helper should be ported selectively after the canonical asset schema in the selected integration branch is compared to production.

## 4. Safe integration architecture

The target flow for every paid studio should be:

1. Frontend requests a quote using a fresh idempotency key.
2. Backend validates prompt/settings/ownership/safety and issues an owner-bound, short-lived signed quote from the canonical pricing catalog.
3. User explicitly confirms the maximum credit debit.
4. Backend verifies quote signature, expiry, request hash, owner, price version and approved maximum.
5. One database transaction creates the canonical job, outbox event, credit hold/ledger reservation and applicable plan quota reservations.
6. A durable worker claims the job and persists a provider operation journal before any provider call.
7. Provider adapters use stable job-based idempotency and lookup/reconciliation where supported.
8. Worker validates returned bytes, MIME signatures and size, stores the result privately, then atomically completes the job and settles credits.
9. Known terminal failures release the hold exactly once. Ambiguous provider outcomes remain in reconciliation and must not trigger duplicate provider submission or automatic refund.
10. Provider actual USD cost is recorded separately from the customer credit charge. Any amount above the user-approved maximum requires fresh consent.

## 5. Implementation order

### Gate A — schema reconciliation
- Compare production live schema, RLS, grants, Storage and migration history with both candidate branches.
- Select one canonical generation_jobs schema (prefer PR #2 contract if its entire lifecycle passes review).
- Resolve duplicate migration prefixes and the existing live media_assets mismatch before any migration.
- Verify the selected migration chain on a disposable database.

### Gate B — provider adapter contract
- Define a common async provider interface for image, video, music and speech.
- Include generate, status/lookup, cancellation capability, stable idempotency, normalized output and verified usage evidence.
- Keep provider secrets server-only.
- Register no provider until it passes contract tests and health readiness checks.

### Gate C — queued studio integration
- Port image first to the canonical quote/job/outbox/hold pipeline and image worker.
- Add video, music and speech worker contracts separately; do not call paid providers inside FastAPI request handlers.
- Keep each studio disabled until its provider adapter, job lifecycle, storage and recovery tests pass.

### Gate D — end-to-end verification
- Duplicate click / concurrent same idempotency key creates one job and one hold.
- Reuse key with changed prompt, model, project or quote is rejected.
- Expired/altered/wrong-owner quote is rejected.
- Insufficient credits or quota produces no provider call.
- Provider timeout after submission is reconciled by journal/lookup; no duplicate call.
- Success stores a private asset and settles once.
- Failure/cancel releases once; ambiguous outcomes stay quarantined.
- Cross-account asset and job reads are denied.

## 6. PR review disposition

- PR #2: canonical finance/generation candidate to audit deeply; not merged or deployed.
- PR #29: useful image-only quote nonce/quota work; must be reconciled with signed quote + plan-aware admission.
- PR #54: useful live media_assets compatibility helper; job-schema draft is not portable unchanged.
- PR #55: preliminary duplicate wallet sketch has been superseded; its SQL is now non-executable warning text only.

## Safety boundary

This review used repository source only. No live Supabase schema, Storage object, wallet, payment, Render secret, deployment or paid provider was changed or called. No PR was merged. Production remains on its previously observed schema until a separately approved migration and release process is completed.
