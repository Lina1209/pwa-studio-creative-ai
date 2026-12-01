# Legacy generation and credit implementation → current proposal map

**Date:** 2026-12-01  
**Source:** PR #2, branch integration/clean-review, head 5fed507113b953574bab7e2d53c39dacc8791c4c  
**Target:** current main plus proposal chain 0012–0017  
**Status:** review map only; no migrations or runtime code changed.

## Executive decision

Do not merge PR #2 wholesale. It contains valuable, substantially more complete worker recovery and credit lifecycle work, but its old generation schema/migrations collide with current main and its queue/job model differs from proposals 0012–0017.

The safest direction is to preserve the newer queue/outbox foundation as the canonical job admission contract, and selectively port the legacy one-logical-provider-operation-per-job recovery invariant and the best-tested credit ledger/hold mechanisms into a clean, new migration sequence. Do not carry over old migrations by filename or numeric prefix.

## 1. Generation queue and provider operation

| Concern | Legacy PR #2 | Current proposals 0012–0017 | Review decision |
|---|---|---|---|
| Job lease | generation_jobs worker identity + expiry; lease reclaim increments attempt count | separate execution lease token and outbox delivery lease; token-fenced RPCs | Keep current lease-token fencing and separate outbox lease. |
| Provider journal | generation_provider_operations, one row per job | generation_provider_attempts, one row per (job_id, job_attempt) | Reconcile to one durable logical provider operation per job, or stable operation UUID. Worker claim attempts must not imply new paid provider operations. |
| Provider key | DB RPC enforces exact job_id::text; worker reuses same key across reclaims | caller supplies key; uniqueness per provider/key; no DB derivation | Port DB-derived stable key. Never derive from worker lease or claim attempt. |
| Ambiguous result | lookup by stable key; pending/unknown quarantined; not-found can resubmit only if provider explicitly supports idempotency | SQL journal records submitted/unknown but no recovery RPC/decision policy in proposal set | Port fail-closed lookup policy and provider capability contract. |
| Expired worker lease | reclaim same job; journal survives and is checked before provider work | expired lease is reset directly to retry_wait without inspecting provider journal | Block recovery to claimable state when durable provider operation is submitted/unknown/succeeded-but-not-committed. |
| Result recovery | result_received checkpoint; existing-result adoption, do not downgrade on later negative lookup | provider journal has succeeded/result_reference but no integrated result-adoption state machine | Port durable result checkpoint and idempotent asset adoption. |
| Provider cost | event key/idempotency and provider budget reservation primitives | no cost/credit ledger in 0012–0017 | Reuse after exact migration and transaction review. |

### Critical key-scope finding

Legacy worker uses str(job.job_id) as provider idempotency key, and the legacy SQL RPC rejects any other key. The same key is reused when a worker reclaims the same job. This is the right scope for one logical provider operation.

The newer proposal 0015 stores a provider attempt per job_attempt and accepts a caller-supplied key. Since proposal 0014 increments attempt_count when a worker lease is reclaimed, the worker claim counter can accidentally become the provider submission counter. That would allow a new key after a crash and defeat external deduplication. Do not include job_attempt in the provider key. Separate worker claim attempts from provider submission attempts.

## 2. Credit and budget primitives worth reusing

Legacy migrations in PR #2 contain:
- 0018: append-only credit ledger schema, wallets and quote-backed holds, owner-scoped read policies, mutation restrictions;
- 0019: hold lifecycle;
- 0020: atomic credited job admission/outbox plus atomic capture on successful completion;
- 0022: provider cost events;
- 0023: terminal worker-state hold release;
- 0025–0026: per-provider and global budget reservations;
- 0030–0033: wallet snapshot, credit lots/allocations, lot-aware expiry and entitlement policy/reconciliation;
- 0067 and later: plan-aware admission/limits and additional lifecycle work.

These are a strong source archive, not proof of current-main compatibility. Later migration dependencies, schema names and RPC signatures must be inventoried before extraction. The migration numbering overlaps existing main migrations; do not copy files by number.

### Credit safety review gates

Before reusing:
1. Verify reserve, capture and release lock order is consistent across wallet, hold, job, outbox and ledger to avoid deadlocks.
2. Verify every financial RPC is service-role-only and SECURITY DEFINER has a safe fixed search_path.
3. Verify ledger immutability covers UPDATE/DELETE and table privileges prevent TRUNCATE or replacement.
4. Verify hold state and ledger entry are committed in the same transaction as job state.
5. Verify a repeated admission with same idempotency key returns the original job/hold and rejects changed request/quote/amount.
6. Verify a timeout after commit can be safely replayed without double reserve/capture/release.
7. Verify terminal failure releases only when provider billing is definitively known; unknown provider outcome must retain reservation.
8. Verify lot expiry, partial allocations, FIFO and expiry during an active hold.
9. Verify provider usage cost, budget reservation and user credit capture are distinct accounting dimensions.
10. Run clean PostgreSQL 17 concurrency/crash tests and disposable Supabase RLS tests after extraction.

## 3. Exact architectural consolidation proposal

1. Keep current proposals 0012–0013 for job/outbox admission and delivery leases, subject to their own PG17 tests.
2. Revise proposal 0014 lease recovery so it locks the job and provider-operation journal before releasing/reclaiming an expired job. A submitted/unknown/result-received operation must go to a non-claimable reconciliation state.
3. Replace or redesign proposal 0015 so a logical provider operation has a server-derived stable key and cannot multiply merely because worker claim attempt increments. Prefer one row per job for the first provider operation; if future multi-stage generation needs multiple provider calls, add explicit operation sequence/type and independent budgets, not implicit worker attempts.
4. Port the legacy pure recovery policy and adapter capability declaration, but strengthen it: a provider lookup not_found is safe to resubmit only if endpoint-specific documentation confirms both key deduplication and the relevant visibility/consistency window.
5. Port result-received checkpoint, existing-result adoption and provider cost idempotency.
6. Bring forward credit wallet/hold/ledger/budget mechanisms only after migration dependency cleanup and exact transaction/grant/RLS review.
7. Update PR #63–#65 status allowlists and UI to represent reconciliation-required without exposing provider IDs or internal operation keys.
8. Keep payment webhooks, subscription entitlements, and real billing disabled until concrete verified payment adapters and operational controls exist.

## 4. Findings from the old implementation that still require scrutiny

- The legacy worker cancels its local asyncio task if the worker lease is lost. This does not cancel an external provider operation. Safety depends on the durable journal remaining in a recoverable state and the next worker querying the provider by the same key. Test the exact race where provider accepted the request while local task was cancelled.
- Legacy recovery permits resubmission after lookup not_found when the provider declares idempotency. That is not enough by itself if lookup is eventually consistent or idempotency retention has expired; adapter contract must include key scope, retention and lookup visibility window.
- Legacy worker currently requires both provider idempotency and lookup capability before entering its recovery flow. This is conservative, but the capability booleans must be backed by provider-specific documented evidence, not self-declared optimism.
- Legacy provider operation table is one-row-per-job and stores provider request ID. It must remain backend-only; user-facing APIs must never expose it.
- Legacy job lease is worker-ID fenced rather than random-token fenced. Prefer the newer proposal's lease token model.
- The old and new schemas use different status, lease and project/scene relationship fields. Do not mix repository adapters or RPC implementations without a deliberate mapping.

## 5. Verification status

- PR #2 is open, draft, 273 files, mergeable=false; it is not a safe integration unit.
- Existing historical CI/test claims on PR #2 do not prove compatibility with current main or the newer 0012–0017 proposals.
- No local test suite or clean PostgreSQL 17 replay was run during this documentation review.
- No Supabase production schema, Render environment, provider key, credit balance, or billing setting was changed.

## 6. Next work items

1. Review legacy migration 0019, 0022, 0023, 0025, 0026 and the later migration dependencies (0030+, 0067+) against the target schema.
2. Inspect SQL function ownership, grants, SECURITY DEFINER search paths, trigger coverage and privilege edges.
3. Inspect the complete legacy worker/repository tests around lease loss, ambiguous submit, retry and result adoption.
4. Produce one consolidated migration dependency graph and identify what can be extracted without importing old generation table definitions.
5. Only then create a focused implementation branch and run the adversarial PostgreSQL 17 test matrix.
