# Transactional outbox and worker contract checkpoint

**Date:** 2026-12-03  
**Status:** provider-free contract and unit tests added; persistence and worker runtime are not implemented.

## Added
- `backend/app/services/outbox_worker_contract.py`
  - Stable event identity: job ID, event type and unique event key.
  - Claim rules: pending events are claimable; leased events can be reclaimed only after lease expiry; delivered/dead events are not claimable.
  - Exact lease matching for acknowledgement and retry, including worker ID, attempt and fencing token.
  - Bounded retry policy returns events to pending until the configured attempt cap, then marks them dead.
  - Event-key replay is idempotent only for the exact same job and event type.
  - Strict validation rejects boolean and non-integer lease counters.
- `backend/tests/test_outbox_worker_contract.py`
  - Claim eligibility, expired lease recovery, stale-worker rejection, acknowledgement constraints, bounded retry, event replay and input validation.

## Required production transaction
The future persistence adapter must commit the generation job, credit/provider reservation and outbox event in one database transaction. It must claim work with row locking (or an equivalent atomic compare-and-swap), increment a monotonic fencing token, persist lease expiry and attempt count, and acknowledge/retry only if the current lease still matches. Provider calls must occur outside the database transaction.

A dead-letter state is an operational alert, not proof that a provider request was never accepted. If submission outcome is ambiguous, reconcile provider status/idempotency before any resubmission or reservation release.

## Verification and boundary
The backend unit workflow runs `pytest -q` for the complete backend test suite. No successful Actions result has yet been confirmed for the latest PR head; this checkpoint does not claim tests passed.

No live Supabase schema or data was changed. No Render configuration or deployment, provider integration, customer wallet, paid generation, provider credit spend or PR merge was performed. PR #88 remains a draft integration PR.
