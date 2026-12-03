# Generation job lifecycle contract checkpoint

**Date:** 2026-12-03  
**Status:** provider-free domain contract and unit tests added; no durable queue or production integration.

## Added
- `backend/app/services/generation_job_lifecycle.py`
  - Explicit lifecycle states from created/reserved/queued through provider submission, collection, terminal outcomes and reconciliation.
  - Allowlisted transitions; terminal states cannot restart.
  - Ambiguous provider submission cannot be blindly resubmitted.
  - Worker lease identity includes a monotonically increasing fencing token and attempt; stale worker writes are rejected by the contract.
  - Settlement replay is accepted only when the complete immutable record matches; changed data under the same key is rejected.
  - Strict integer validation rejects booleans and non-integer counters/amounts.
- `backend/tests/test_generation_job_lifecycle.py`
  - Happy path, cancellation semantics, ambiguous provider outcome, terminal-state protection, stale worker fencing and settlement idempotency.

## Important implementation boundary
This is deliberately a pure Python contract. It does not create tables, outbox rows, workers, lease heartbeats, provider calls, wallet entries, refunds, or storage writes. The production implementation must enforce lease expiry, fencing, state changes, unique settlement keys and outbox/job atomicity in one transactional persistence layer.

The contract's `may_resubmit_after_ambiguous_submit` only describes safe pre-submit states; a production worker must still consult provider idempotency/status before recovering an expired lease. It must never treat a timeout as proof that no provider job exists.

## Verification
- The backend unit-test workflow is configured to run `pytest -q` across `backend/tests`, so the new test file is in its normal discovery path.
- GitHub Actions had no workflow runs returned for the latest PR head at the time of this checkpoint. Earlier head runs were still in progress; they do not verify this final code revision.
- No claim of passing tests is made until Actions reports a completed successful run for the exact head SHA.

## Not performed
No Supabase SQL/migrations or live data changes; no Render settings, secrets or deployments; no provider credits or paid generation; no PR merge. PR #88 remains a draft integration PR targeting `main`.
