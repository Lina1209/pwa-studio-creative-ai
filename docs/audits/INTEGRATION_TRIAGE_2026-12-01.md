# Integration triage — PWA Studio
Date: 2026-12-01
Base inspected: main @ 32a74906dcf02e7ee58c132481148c416cc8018c
Related audit branch: audit/current-project-review-2026-12-01

## Executive decision
Do not merge PR #1 or PR #2 as a whole. Do not bulk-rebase/cherry-pick the 273-file PR #2. The PR #2 migration inventory confirms direct filename/sequence collisions with migrations already present on main. Treat PR #2 as a source archive for focused extraction only.

## Live PR metadata snapshot
All items below were open when checked. Mergeability is GitHub's current metadata, not a substitute for code review or final CI.

| PR | Base → head branch | Draft | Mergeable | Current assessment |
|---|---|---:|---:|---|
| #1 | main ← audit/full-project-review | no | no | Large 162-file review branch; inspect by subsystem, not bulk merge |
| #2 | main ← integration/clean-review | yes | no | 273-file integration; unsafe as whole due migration collisions and divergence |
| #56 | main ← security/auth-hardening-review-2026-11-30 | yes | yes | Focused auth change; review compatibility and test matrix before integration |
| #57 | main ← feature/private-media-read-api-2026-11-30 | yes | yes | Focused media API; requires staging Storage roundtrip, quotas and download bounds |
| #58 | main ← proposal/generation-jobs-outbox-postgres17-2026-11-30 | yes | yes | Base generation schema proposal; PostgreSQL 17 CI reported SUCCESS |
| #59 | #57 branch ← feature/generation-private-ingestion-adapter-2026-11-30 | yes | yes | Stacked on older parent SHA; synchronize with latest #57 before considering |
| #60 | main ← proposal/generation-media-asset-commit-2026-11-30 | yes | yes | SQL proposals 0016–0017; disposable PostgreSQL tests reported SUCCESS; not production-applied |
| #62 | #59 branch ← feature/generation-media-cleanup-worker-cycle-v2-2026-11-30 | yes | yes | Worker implementation; remains isolated and not wired to runtime |
| #63 | #58 branch ← feature/generation-job-owner-status-api-2026-11-30 | yes | yes | Status API stacked on proposal schema |
| #64 | #63 branch ← feature/generation-job-history-api-2026-11-30 | yes | yes | History API stacked on #63 |
| #65 | #64 branch ← feature/generation-history-ui-2026-11-30 | yes | yes | UI stacked on #64; syntax checks only, no browser E2E |
| #66 | #62 branch ← feature/generation-media-atomic-repository-2026-11-30 | yes | yes | Adapter stacked on #62 and SQL #60; no live Supabase roundtrip |
| #67 | main ← security/shared-abuse-controls-design-2026-11-30 | yes | yes | Documentation/design only; no active shared limiter/CAPTCHA/MFA |

## Confirmed PR #2 migration collision
The inventory at docs/PR2_MIGRATION_INVENTORY_AND_MAIN_OVERLAP_2026-11-30.md on PR #57's branch documents:
- PR #2 0005_cloud_projects_and_storage.sql conflicts by identity with current main's 0005_moderation_admin.sql.
- PR #2 0009_generation_jobs_and_outbox.sql conflicts with main's 0009_user_profiles.sql.
- PR #2 0010_create_generation_job_rpc.sql conflicts with main's 0010_unique_profile_display_names.sql.
- PR #2 0011_link_generation_jobs_to_movie_scenes.sql conflicts with main's 0011_allow_direct_message_notifications.sql.
- PR #2 also modifies 0002_storage_and_moderation.sql; this requires a three-way review.
- PR #2 has 273 changed paths and GitHub reports mergeable=false. Its body reports a divergent history (719 commits ahead / 163 behind at the documented comparison point).

Conclusion: never copy PR #2's migration files into current supabase/migrations as-is. First reconcile the actual applied production migration ledger and schema. New proposal migrations must use a clean, newly allocated sequence and be tested from the actual current baseline in disposable PostgreSQL/Supabase.

## Dependency graph for generation/media work
- Generation schema: #58 (proposals 0012–0015).
- Media API: #57 (main-based).
- Private ingestion adapter: #57 → #59.
- Atomic media commit and cleanup SQL: #60 (proposals 0016–0017; separate SQL dependency).
- Cleanup worker: #59 → #62.
- Atomic ingestion repository: #62 → #66, with SQL #60.
- Job status/history/UI: #58 → #63 → #64 → #65.
- These are independent dependency chains, not a single ready-to-merge series. Synchronize stacked branches and resolve duplicated workflow/SQL changes before integrating.

## Auth hardening PR #56 — first-pass code review
Files changed: backend/app/services/auth.py, backend/tests/test_auth.py, .github/workflows/kati-checks.yml.
Positive controls observed in the candidate:
- Rejects bearer tokens over 8 KiB before JWKS lookup.
- Sets JWKS timeout to 5 seconds and cache lifetime to 300 seconds.
- Requires JWT role=authenticated, canonical lowercase UUID sub, expiry, issuer and audience.
- Keeps existing OWNER_USER_ID and transitional OWNER_EMAIL behavior.
- Adds tests for service-role rejection, malformed UUID, signature/JWKS failures, oversized token and issuer/audience/algorithm pins.
- backend/requirements.txt on main includes PyJWT[crypto]>=2.10,<3.0, compatible with the configured PyJWKClient options.
- Latest reported CI run 46425884802 was SUCCESS.
No defect confirmed in this narrow first pass. Remaining review: test missing/malformed role, owner ID config normalization, JWKS cache refresh/timeout behavior, full backend test suite, and route-level admin denial tests. Do not change owner identity environment values as part of this PR.

## Private media PR #57 — first-pass risk review
Positive controls observed:
- Owner identity comes from verified JWT and owner filters are explicit.
- Upload is proxied through backend, bounded to 50 MiB in service logic, uses server-generated object paths, MIME allowlist and signature checks.
- Media remains private and marked pending moderation.
- Download proxies bytes rather than exposing signed URLs.
- Reported CI runs for private media API and PostgreSQL deletion tests succeeded on a prior/latest documented head; tests mock HTTPX/Storage and do not prove a real Supabase roundtrip.
Additional review gates before merge:
- Enforce a maximum downloaded byte count and/or verify stored object size against a hard ceiling; the current download stream path has a long timeout but no visible byte ceiling in the reviewed service.
- Add rate/concurrency and per-owner storage quota enforcement before public upload exposure.
- Verify upload body middleware limit, request disconnect cleanup, spool/tempfile cleanup and rollback behavior.
- Run disposable Supabase Storage upload/list/download/delete roundtrip with two owners and wrong-owner IDs.
- Add malware/content scanning and media moderation before any public gallery promotion.
These are release gates/review findings, not a claim that production is currently exposed to this PR.

## Work order now
1. Keep main and production untouched.
2. Finish focused review of #56 and prepare a regression checklist; no merge until explicit integration gate.
3. Review #57 end-to-end including download bounds, request middleware, upload rollback and account isolation.
4. Synchronize #59 to the latest #57 parent; then revalidate #62 and #66 against the exact dependency heads.
5. Independently validate #58/#60 SQL proposals from the current main migration baseline in disposable PostgreSQL 17 and disposable Supabase.
6. Only after the above, create one clean integration branch with a small, ordered set of commits and final CI.
7. Keep PR #67 design-only until shared-store cost/region/retention and CAPTCHA/MFA product behavior are decided.

## Safety boundary
This triage is read-only. No PR was merged, no review state changed, no production code/DB/Storage/Render/secrets/users/media changed, no migration applied, no paid provider called, and no deployment triggered.


## Follow-up security fix opened during this audit — PR #68
On 2026-12-01, the focused review confirmed the private media download service in PR #57 did not enforce a maximum response size. A separate follow-up was created:
- PR #68: https://github.com/Lina1209/pwa-studio-creative-ai/pull/68
- Branch: fix/media-download-byte-cap-2026-12-01
- Parent: exact PR #57 head d66d6b323ed81c444a1ac72dd5915ef83e5af255
- Base: feature/private-media-read-api-2026-11-30 (stacked follow-up; not based on main)
- Change: 50 MiB hard cap; rejects oversized Content-Length before streaming; counts bytes when length is absent/inaccurate; closes upstream resources on early rejection and completion; adds two regression tests.
- PR #68 is draft and unmerged. No production change.
- GitHub Actions currently reports no workflow runs/status for its head. This is expected from the current workflow branch filters: the media CI workflows are configured for pull requests targeting main, while #68 targets the parent feature branch. Therefore the new tests are NOT yet verified by CI. Do not call them passing.
- Integration caveat: when Content-Length is absent or inaccurate and the byte cap is exceeded after response streaming begins, the server terminates the stream; clients may see a failed/partial download rather than a clean 413 response. This still bounds transferred bytes, but user-facing handling should be tested.

This follow-up corrects the earlier open risk item above for the #68 candidate branch only. PR #57 itself still lacks this fix until the stacked follow-up is integrated. Other PR #57 release gates remain open: concurrency/rate limits, owner quota, live Supabase Storage roundtrip, and malware/content moderation.


## Second private-media follow-up — PR #69
A second first-pass review gap was found in the upload compensation boundary: if the Storage upload request times out or disconnects after the object was accepted, the original PR #57 code returned an error without attempting cleanup. The object key is already server-generated and known, so an idempotent DELETE is safe to attempt.

- PR #69: https://github.com/Lina1209/pwa-studio-creative-ai/pull/69
- Branch: fix/media-upload-ambiguous-failure-cleanup-2026-12-01
- Parent: exact PR #57 head d66d6b323ed81c444a1ac72dd5915ef83e5af255
- Change: attempt DELETE to the same generated private object path on any Storage upload request exception; log only a sanitized failure message; preserve the original failure response; add a timeout regression test.
- Draft, unmerged, no production changes.
- No CI run exists for this stacked PR because the current workflow pull_request filters target main; no test pass is claimed.
- This is best-effort compensation, not durable orphan recovery. A durable upload intent/outbox remains a separate future design gate.

## Additional PR #57 release observations
- The deletion lifecycle, repository, Storage adapter and worker cycle are deliberately not wired into FastAPI or a production worker. The PostgreSQL repository targets the disposable `media_delete_test` schema. These are testable building blocks/proposals, not a live delete feature.
- The current metadata sanitizer recursively filters sensitive-looking keys, but it does not whitelist allowed metadata values. Before exposing arbitrary legacy metadata to the browser, prefer a strict allowlist of public metadata fields or validate the schema.
- Upload and download paths still need shared cross-instance rate/concurrency controls and per-owner storage quotas. The current byte limits do not by themselves prevent many concurrent 50 MiB transfers.
- Private media CI workflows trigger on pull requests targeting `main`; stacked PRs #68/#69 target the parent feature branch and therefore have no automatic PR workflow run under the current filters. The integration branch should adjust CI trigger strategy or run equivalent tests explicitly before any merge.


## Generation pipeline review — 2026-12-01

### Confirmed positive controls in proposals 0012–0017
- Admission is transactionally paired with one outbox event and protected by (user_id, idempotency_key) uniqueness; a repeated key with different request identity is rejected.
- Request snapshots are JSON objects capped at 64 KiB.
- Jobs have an owner-scoped read policy; direct authenticated writes and outbox reads are revoked; privileged RPC execution is service-role-only.
- Project ownership is bound through the composite (project_id,user_id) foreign key.
- Outbox delivery and job execution use separate lease tokens, bounded batch/lease parameters, SKIP LOCKED, and fenced acknowledgement/retry functions.
- Provider attempt journal is private to service_role and avoids storing API keys or raw provider responses.
- Generated asset commit verifies the active job lease, exact owner/path/attempt identity and file size/hash; media row, private canonical receipt and job success are committed atomically.
- Cleanup queue uses exact object paths, lease fencing, and a path tombstone/trigger to prevent a queued object from being re-adopted while cleanup runs.
- The SQL proposals explicitly do not debit credits, call providers, or enable production workers. These are foundations, not a live generation/billing system.

### Release-blocking finding: ambiguous provider outcomes can be retried
In 0015_generation_provider_attempt_journal.sql, prepare_generation_provider_attempt accepts p_provider_idempotency_key from its caller and only checks uniqueness. It does not derive or enforce a stable key from (provider, job_id, job_attempt).

In 0014_generation_job_worker_leases.sql, an expired worker lease is automatically returned to retry_wait (unless max attempts are exhausted), without checking the provider journal. fail_generation_job(..., p_retryable=true) likewise schedules another attempt without inspecting whether the previous provider attempt is submitted or unknown.

This creates a duplicate-cost / duplicate-generation risk: a worker may submit a paid provider request, lose its lease or crash before persisting a definitive outcome, and a later worker may start a new provider attempt with a different idempotency key. Provider-side idempotency cannot be assumed across providers, nor can it be relied on if the key changes.

Decision: do not integrate/activate provider execution until the protocol explicitly fences unresolved submitted/unknown attempts. Required behavior:
1. Derive a stable provider idempotency key server-side from a canonical job/attempt identity (or provider-specific deterministic mapping); never trust a caller-supplied fresh key on retries.
2. Before retrying an expired lease, inspect the latest provider journal state under the same transaction/lock. submitted or unknown must enter a reconciliation-required path, not automatic paid retry.
3. A succeeded provider attempt must be resumed/reconciled from its stored result reference, not regenerated.
4. A new paid provider attempt is allowed only after a known terminal failed result or an explicit, audited reconciliation decision.
5. Add PostgreSQL 17 concurrency/recovery tests for crash-before-submit, crash-after-submit, unknown outcome, succeeded-before-job-completion, expired lease, stale worker, and stable idempotency key.
6. Expose a safe user-visible reconciliation status without exposing provider request IDs, raw errors, lease tokens, or prompts.

This was not patched blindly because it requires a coordinated status/API/schema change across proposals 0014–0015 and dependent PRs #63–#65. A local SQL edit without disposable PostgreSQL 17 validation would be unsafe.

### Credits and billing boundary
Proposal 0012 explicitly creates a job and outbox event only; it does not reserve/debit credits. Proposals 0013–0017 do not add a ledger, reservations, refunds, provider cost accounting, or payment handling. Therefore no production credits should be consumed by this pipeline today. Before any paid provider call is enabled, implement a separate atomic credit reservation/settlement/refund ledger with idempotency and a cap on concurrent spend. Never treat a UI-only credit balance as authoritative.

### API/UI dependent-chain review
- PR #63 status endpoint uses the verified JWT subject, filters by both job UUID and owner UUID, returns uniform 404 for foreign/missing jobs, and explicitly excludes request snapshots, idempotency keys, provider request IDs, outbox payloads and lease tokens.
- PR #64 history endpoint is owner-filtered, bounded to 1–50 rows and offsets up to 10,000, with the same minimal select/allowlist.
- Both API layers currently allow only queued/running/retry_wait/succeeded/failed/cancelled; introducing a reconciliation-required state must update their allowlists and tests before that state can be surfaced.
- API tests mock PostgREST. They do not prove live Supabase authorization, latency, indexes, or account isolation.
- PR #65 is a dependent branch on #64; its frontend files need a browser-level integration check after the backend state contract is finalized.

### SQL migration ordering
The canonical proposal sequence is 0012–0017. PR #60 carries 0016–0017 and repeats 0012–0015 with identical blob contents in the reviewed branches; keep one canonical copy of each migration. Do not move proposal files into supabase/migrations until the provider ambiguity gate, clean PostgreSQL 17 run, and disposable Supabase validation pass.


## Follow-up protocol artifact
A dedicated design contract was added and read back from the audit branch: `docs/architecture/GENERATION_RECOVERY_IDEMPOTENCY_AND_CREDITS_PROTOCOL.md`. It defines job/provider state transitions, deterministic provider idempotency, expired-lease reconciliation, safe result adoption, user-visible status, append-only credit reservation/settlement/refund ledger, and 20 required recovery/concurrency/billing tests. It is documentation only; no SQL, API, UI, production, or billing code was changed by this step.


## Existing credit/recovery work discovered in legacy integration PR #2
A deeper inventory of PR #2 (`integration/clean-review`, head `5fed507113b953574bab7e2d53c39dacc8791c4c`) found that the earlier statement “the generation proposals 0012–0017 do not contain a credit ledger” is correct for those proposals, but it is not the whole repository history: PR #2 contains a substantial separate credit and provider-recovery implementation.

Relevant files on PR #2 include:
- migrations 0018–0026: append-only credit ledger, wallet/holds, reserve/release, atomic credited generation admission/capture, provider cost events and budget reservations;
- migrations 0030–0034: wallet snapshot, credit lots/allocations, lot-aware lifecycle, entitlement policy and wallet reconciliation;
- `backend/app/services/provider_operation_recovery.py`: fail-closed provider lookup decisions; unknown/pending outcomes quarantine rather than being treated as absence; resubmit only with provider-supported idempotency;
- `backend/app/services/generation_worker.py`: stable job-derived provider key, durable provider-operation journal, provider budget authorization before submission, lookup/recovery of an existing result, and durable result checkpointing;
- design docs `GENERATION_JOBS_AND_LEDGER_DESIGN.md`, `CREDIT_SYSTEM_SPEC.md`, `CREDIT_COMPENSATION_DESIGN.md`, and `PROVIDER_IDEMPOTENCY_AUDIT_2026-11-23.md`.

This is valuable prior work and should be mined before writing a second credit ledger or worker recovery engine. However, PR #2 remains a 273-file draft, `mergeable=false`, with the already documented migration identity collisions and divergent history. It is not safe to merge or cherry-pick wholesale. The old implementation uses a different provider-operation journal and job schema than the newer proposal chain 0012–0017; these contracts must be compared field-by-field and consolidated into one canonical migration sequence. Do not apply PR #2 migration files directly to current main.

Important follow-up review targets inside PR #2 before reuse:
1. Compare provider-operation journal and worker recovery transitions against the newer `generation_provider_attempts` journal; verify whether the job-derived key is stable for the provider's true idempotency scope and whether it is reused for every retry of one logical provider operation.
2. Inspect worker behavior after lease loss during an in-flight provider request; local task cancellation does not prove the provider stopped. Verify the journal becomes unknown and that expired lease recovery cannot make a second paid submission claimable.
3. Review `create_credited_generation_job_with_outbox`, `complete_credited_generation_job`, hold release, provider cost events, and budget reservations for one atomic financial boundary and all concurrency/idempotency cases.
4. Confirm actual database constraints, grants, SECURITY DEFINER search_path, RLS, ledger immutability (including TRUNCATE), and cross-owner constraints in the exact migration order.
5. Re-run all relevant PostgreSQL 17 tests on a clean disposable database after rebasing/extracting only the needed files. The old branch's reported test results do not prove compatibility with current main.

Revised plan: treat PR #2 as a source archive for focused extraction, not as the current billing implementation. First map its best-tested recovery/ledger mechanisms to the newer queue schema; then choose one canonical provider journal and one canonical credit ledger before authoring migration 0018+ for the current line. No billing implementation was changed in this audit step.


## Detailed legacy-to-current architecture map
The field-by-field comparison is recorded in `docs/audits/LEGACY_GENERATION_CREDIT_REUSE_MAP_2026-12-01.md`. A critical refinement: the old worker uses one stable provider idempotency key derived from the logical job UUID and reuses it across worker lease reclaims. Do not derive provider idempotency keys from `job_attempt`: in proposal 0014 that counter increments on worker reclaim, while proposal 0015 creates a new provider-attempt row per job_attempt. This conflates worker execution attempts with billable provider operations and can reopen the duplicate-charge risk. The current design contract was corrected to use logical-job/provider-operation scope. The newer random lease-token model should be retained, while the old stable-key and fail-closed recovery policy are selectively adapted.


## Legacy credits and provider-budget deep review (2026-12-01)

The focused financial review is complete at source-code level. See `docs/audits/LEGACY_CREDITS_AND_PROVIDER_BUDGET_DEEP_REVIEW_2026-12-01.md`.

Summary:
- Preserve the legacy append-only ledger, quote-backed holds, source-separated FIFO credit lots, expiry-aware release/capture, provider-cost evidence, global USD exposure reservations and read-only reconciliation as candidate building blocks.
- No arithmetic defect was confirmed in the reviewed reserve/capture/release transaction path; full PostgreSQL 17 concurrency replay is still required.
- Do not expose generic credit grants, provider-budget configuration or manual provider-reservation resolution through an admin UI until a verified human finance actor, scoped permission, immutable audit event and appropriate approval controls are enforced.
- Keep purchased-credit grants tied exclusively to verified payment fulfillment; internal credit compensation remains distinct from cash refunds.
- Provider cost uncertainty intentionally retains global exposure reservations. This is safe but requires an audited reconciliation queue/runbook before launch.
- PR #2 remains a source archive only. Do not merge it wholesale or copy its migrations directly into current main because of migration identity collisions and branch divergence.

No migrations, production balances, provider budgets, paid requests, deployment settings or live Supabase resources were changed. No local SQL replay or new CI run was performed in this review.


## Payment orders, webhook intake and fulfillment review (2026-12-01)

A focused source review of PR #2 migrations 0052–0053 and 0072–0079, the payment order/provider/fulfillment services and their tests is recorded in `docs/audits/PAYMENT_ORDERS_WEBHOOKS_AND_FULFILLMENT_REVIEW_2026-12-01.md`.

Positive controls: exact order idempotency including merchant reference; provider-event deduplication and normalized replay validation; server-side approved-catalog pricing snapshots; service-role-only webhook intake behind a concrete adapter contract; atomic success-to-outbox handoff; bounded lease-fenced fulfillment; and a transaction that creates one credit lot or plan assignment while completing the outbox.

**Launch blockers:** no concrete provider adapter, no checkout/webhook route, no live worker/scheduler; no refunds/partial refunds/chargebacks/disputes; and no automatic recurring-subscription renewal/cancellation lifecycle. Current subscription fulfillment is a fixed-duration paid plan assignment, not a complete auto-renewing subscription product. The queue has a manual-review state but no established finance operations/reconciliation UI or dual-control workflow.

PR #2's metadata reports a PostgreSQL 17 payment/concurrency integration run on its historical head. No fresh test run or live Supabase/provider sandbox test was performed in this audit. Treat the work as a strong source foundation, not launch-ready payment code. Do not enable or merge it wholesale. See the detailed review for the exact test gates and safety boundary.
