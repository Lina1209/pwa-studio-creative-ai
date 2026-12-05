# Outbox delivery lease protocol proposal

Date: 2026-11-30  
Status: isolated SQL proposal; not applied to the live project.

## Scope

This slice implements a lease protocol for **dispatching outbox events to a future durable queue**. It does not claim a generation job, run a provider, debit credits, write generated media, or complete a generation.

The SQL is in `supabase/proposals/0013_generation_outbox_delivery_leases.sql` and is intended to run only after proposal `0012_generation_jobs_and_outbox.sql` in a disposable PostgreSQL 17 test database.

## Protocol

- A dispatcher claims a bounded batch (1–100) for 10–3600 seconds.
- Claiming uses `FOR UPDATE SKIP LOCKED`, so competing dispatchers skip rows already locked by another claim transaction rather than waiting on them.
- Each claim receives a fresh random lease token and expiry; the delivery-attempt counter increments.
- A dispatcher acknowledges only after durable downstream acceptance. Acknowledgement must present the current unexpired token.
- A retry update must present the current unexpired token, a sanitized error code, and a bounded delay (1 second–6 hours).
- Expired leases become eligible for reclaim with a new token. An old dispatcher cannot acknowledge or reschedule after the token rotates or the lease expires.
- At eight delivery attempts, an explicit retry dead-letters the event. If the process crashes on attempt eight, a later claim sweep dead-letters it after the lease expires.
- The outbox is still private; all three functions are service-role-only. No client-facing RPC is granted.

## Important delivery guarantee

This is **at-least-once dispatch**, not exactly-once execution. If the dispatcher successfully hands an event to the durable queue and crashes before acknowledging it, the event may be delivered again after lease expiry. The downstream consumer must therefore deduplicate using the immutable outbox event ID / generation job ID.

A dispatcher must never acknowledge before durable handoff. A successful database acknowledgement is only evidence that the dispatcher reported that handoff; it does not prove that a future worker completed generation.

## Explicitly out of scope

- Generation worker leases, heartbeats, fencing tokens, or job-state transitions.
- Provider idempotency, provider status reconciliation, or ambiguous timeout handling.
- Credits, pricing, reservations, settlement, moderation, quotas, or rate limiting.
- Durable queue service configuration, worker deployment, monitoring, alerting, or operator UI.
- Automatic dead-letter replay.

These remain release blockers before enabling user-facing generation.

## Tests added

The disposable SQL test covers:
- first claim and attempt counter;
- a second claim skipping an already leased event;
- expired lease reclamation with a rotated token;
- rejection of stale-token acknowledgement;
- acceptance of current-token acknowledgement;
- retry delay preventing premature reclaim;
- retries through attempt eight and dead-letter transition;
- rejection of oversized batch requests.

The workflow now applies 0012, tests its invariants, applies 0013, and runs the lease/retry invariants against PostgreSQL 17. No production database is used.

## Safety record

Branch-only GitHub work. No production Supabase DDL/DML, Storage operation, Render setting, secret, deployment, payment, provider call, or merge was performed.
