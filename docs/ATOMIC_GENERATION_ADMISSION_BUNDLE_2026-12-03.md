# Atomic generation admission bundle — 2026-12-03

## Purpose

Compose the versioned tariff quote, customer-credit hold, generation job, and submit outbox event into one consistent admission bundle.

## Invariants

- One owner + idempotency key + request fingerprint maps to one job.
- The immutable quote pins quote ID, tariff snapshot ID/version, full policy digest, customer hold amount, and provider USD micro-budget.
- The wallet hold, queued job, and pending `generation.submit` outbox event must be created together.
- A replay returns the existing bundle and never reserves credits a second time.
- A changed job ID, event key, quote, tariff version, policy digest, or hold amount is rejected.
- Provider submission is forbidden before the transaction commits.
- Outbox delivery must use existing lease/fencing contract; stale workers cannot acknowledge or mutate jobs.
- Ambiguous provider submission remains unknown/reconciliation-required; do not blindly resubmit or release the hold.

## Required production transaction

Inside one DB transaction:
1. Validate authenticated owner and request fingerprint.
2. Lock the owner's wallet balance and idempotency/admission key.
3. If an exact prior admission exists, return its existing job/bundle.
4. Validate quote expiry and immutable tariff snapshot.
5. Insert wallet hold and update available/held balances.
6. Insert generation job in queued state.
7. Insert unique pending outbox event for the job.
8. Commit.

Only after commit may a worker claim the outbox event and submit to the provider. Use a lease expiry and monotonically increasing fencing token; acknowledge/retry with compare-and-swap. The worker must persist provider submission identity before advancing state. Ambiguous network outcomes transition to unknown outcome and require reconciliation, not a fresh submit.

Unique constraints should enforce owner/idempotency uniqueness, job identity, quote binding, and outbox event-key uniqueness. The production adapter must also handle transaction rollback: if any insert or balance update fails, all changes roll back.

## Scope and safety

This is a pure Python contract and tests, not a database adapter or deployed queue. It does not make DB transactions, acquire locks, call providers, or change billing. Existing proposed wallet SQL remains unapplied. No tariff prices were chosen. No Supabase, Render, payment, or production configuration was changed.
