# Generated media cleanup worker lease protocol — proposal 0017

Date: 2026-11-30  
Status: proposal only; applies after 0012–0016 on disposable PostgreSQL 17.

## Scope

Adds a service-role-only claim/heartbeat/complete/fail protocol for the exact-object orphan cleanup queue introduced by proposal 0016.

## Lease behavior

- Bounded batch size: 1–20.
- Lease duration: 30–1800 seconds.
- Claim uses row locks with `FOR UPDATE SKIP LOCKED`.
- Every claim issues a fresh UUID lease token and increments attempt count.
- Expired processing leases are recovered to retry, or dead-lettered after eight attempts.
- Heartbeat extends only the current unexpired token.
- Completion requires the current unexpired token.
- Failure requires the current unexpired token and a safe error code; retry delay is bounded from 1 second to 6 hours.
- Before claiming, pending/retry entries already referenced by `media_assets.storage_path` are marked completed without deleting the object.
- The worker performs a second owner-scoped reference check immediately before Storage deletion; if the object is referenced, it completes the cleanup record without deleting.
- At most eight claims are allowed; exhausted jobs enter `dead_letter`.
- Queue table and all RPCs remain inaccessible to anon/authenticated roles; service_role only.

## Required worker behavior

The worker must:
1. Claim exact cleanup rows from the RPC.
2. Validate the owner-prefixed generated object key again.
3. Query `media_assets` by both owner ID and exact storage path; if a canonical row exists, complete the cleanup record without deleting.
4. Delete only from the fixed private `studio-media` bucket.
4. Treat Storage 200/204/404 as complete; retry transient network/408/425/429/5xx responses; dead-letter invalid paths or permanent authorization/configuration errors for operator action.
5. Acknowledge or fail using the lease token; stale workers must never update a reclaimed row.
6. Never log the object path, service credentials, or signed URLs.
7. Alert operators for dead-letter and inability to persist cleanup state.

This proposal adds only the database protocol; it does not call Storage or run a worker.

## Tests

The PostgreSQL 17 workflow applies proposal 0017 and verifies:
- current-token heartbeat and completion;
- stale token rejection;
- retry transition and fresh token on re-claim;
- eight-attempt dead-letter cap;
- expired-lease recovery;
- queued object already referenced by `media_assets` is marked complete and never claimed;
- service-role-only table/RPC access.

## Safety

No production schema/data, Storage objects, Render, secrets, provider calls, credits, payments, deployment, or user files were changed. SQL remains in `supabase/proposals/`; do not activate it without explicit approval.
