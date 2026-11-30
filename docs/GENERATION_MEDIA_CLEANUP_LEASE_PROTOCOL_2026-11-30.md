# Generation media cleanup lease protocol — proposal 0017

Date: 2026-11-30  
Status: proposal only; depends on 0016 and remains under `supabase/proposals/`.

## Purpose

Provide a fenced, recoverable claim protocol for the private exact-object orphan cleanup queue created by proposal 0016. The SQL does not perform Storage requests; it only controls ownership of cleanup work and records its outcome.

## Lease lifecycle

- Claims a bounded batch of 1–20 due rows using `FOR UPDATE SKIP LOCKED`.
- Lease duration is bounded to 30–1800 seconds.
- Each claim receives a fresh UUID lease token, worker ID and expiry; attempt count increments atomically.
- Expired processing leases are recovered. Attempts below eight return to retry; attempts at the cap move to dead-letter.
- Heartbeat extends only a currently owned, unexpired lease.
- Completion requires the current unexpired token and clears all lease fields.
- Failure requires the current unexpired token. Retryable failures schedule a caller-computed delay (bounded to six hours); permanent failures and exhausted attempts become dead-letter.
- Stale workers cannot heartbeat, complete or fail a job after a lease is reclaimed.

## Access control

The cleanup table remains RLS-enabled and inaccessible to `anon` and `authenticated`. All four RPCs revoke default PUBLIC execute and grant execution only to `service_role`. The browser never sees cleanup object paths or lease tokens.

## Worker contract

A future worker must:
1. Claim a small batch and commit before network I/O.
2. Delete exactly one validated object from fixed private bucket `studio-media`.
3. Treat 200/204/404 as complete; 408/425/429/5xx and transport failures as retryable; 401/403 as operator action; other 4xx and malformed paths as permanent review cases.
4. Use the returned lease token for completion/failure. Never trust a queue message's owner/path over the claimed database row.
5. Avoid logging full object paths, credentials, response bodies or exception text.

The worker-cycle implementation is tracked separately in PR #61 and is not wired to this SQL proposal yet.

## Tests and CI

The disposable PostgreSQL 17 workflow applies proposals 0012–0017 in order and runs the 0017 SQL invariants for:
- first claim and heartbeat;
- stale-token rejection;
- retry with a fresh token;
- successful completion;
- eight-attempt dead-letter cap;
- expired-lease recovery and re-claim;
- browser-role denial and service-role access.

Latest workflow recorded on PR #60: **46431701269 — SUCCESS**. This proves the SQL and tests run on the disposable PostgreSQL 17 fixture only, not that the proposal has been applied to the live project.

## Safety

No production database, Storage, Render service, secret, provider, billing, user asset, or application route was changed. Do not move this proposal into `supabase/migrations/` or activate a worker without separate review and explicit approval.
