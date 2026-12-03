# Generation Jobs: backend identity binding contract

Status: design gate only. This document does not add a live route or enable generation.

## Security boundary

The SQL proposal deliberately grants EXECUTE on
`public.create_generation_job_with_outbox(...)` only to `service_role`.
The RPC accepts `p_user_id`, so it is a privileged internal operation, not a
client API. It MUST only receive an identity obtained from a verified Supabase
access token by the backend.

The browser must never:
- call this RPC directly;
- supply an authoritative `user_id`;
- receive or store the Supabase service-role/secret key;
- receive access to `outbox_events` or its payloads.

## Required request flow for a future API route

1. Require an Authorization: Bearer access token.
2. Verify signature using the configured Supabase JWKS, allowed signing
   algorithms, issuer, audience `authenticated`, and expiry. Reject malformed,
   oversized, expired, wrong-issuer, wrong-audience, or unverifiable tokens.
3. Resolve the identity only from the verified JWT `sub` claim. Parse it as a
   canonical UUID; reject missing, malformed, or non-canonical subjects.
4. Construct `p_user_id` exclusively from that verified subject. Never read
   `user_id` from request JSON, query parameters, headers other than the
   Authorization credential, project settings, or client metadata.
5. Treat the project ID, job type, provider, model, idempotency key, and
   canonical request snapshot as untrusted input. Validate each against a
   strict allowlist/size limit. If a project ID is supplied, the composite
   foreign key remains the final cross-owner guard.
6. Compute the request hash on the server from a deterministic canonical
   representation of all semantically relevant inputs. Do not trust a
   client-provided hash. The stored snapshot comparison is a second
   idempotency guard, not a replacement for server-side hashing.
7. Call the RPC using server-side credentials over a trusted backend path.
   Do not forward the user's bearer token alongside the service key; do not
   return credentials, SQL details, or internal outbox payloads.
8. Return only a minimal owner-scoped job receipt (job ID, status, created /
   replayed indicator). A separate authenticated status route must filter by
   both job ID and the verified owner ID.
9. Apply rate limits, request-size limits, suspension/moderation checks, and
   abuse controls before admitting jobs. No provider call, credit debit,
   payment, or worker dispatch is part of this proposal.

## Required negative and positive tests before enabling a route

- Missing bearer, malformed bearer, oversized token, expired token, bad
  signature, wrong issuer, wrong audience, and missing `sub` all fail closed.
- A valid token for user A creates a job owned by A.
- A body containing user B's `user_id` is rejected or ignored; it must never
  change the owner from A.
- User A cannot read user B's job through the status route, even with B's job
  UUID.
- `anon` and `authenticated` cannot execute the admission RPC or read the
  outbox; service-role credentials remain server-only.
- Repeating an identical canonical request with the same owner/key returns
  the same job and event; changing any semantic input with the same key fails.
- Concurrent identical retries create exactly one job and one outbox event.
- Cross-owner project IDs fail at the database constraint.
- Error responses do not disclose whether another user's job exists.

## Current repository observations

The current `main` branch has `backend/app/services/auth.py`, whose
`get_current_user` verifies the Supabase JWT signature through JWKS and checks
issuer, audience, expiry, and `sub`. It returns a `StudioUser` carrying the
verified subject. This is the correct identity source for a future route.

However, the current `main` implementation does not yet enforce a token byte
limit or canonical UUID form for `sub`. A separate authentication-hardening
proposal exists; its status must be reviewed before relying on those additional
checks. The generation-jobs proposal does not silently modify or bypass the
existing auth dependency.

## Release gate

This remains a proposal. Do not move its SQL into `supabase/migrations`, apply
it to production, add a live generation endpoint, or enable provider/credit
execution until:
- the backend auth hardening is merged and verified;
- the route and tests above are implemented on a branch;
- database grants, RLS, RPC EXECUTE privileges, and outbox isolation are tested;
- clean-install and upgrade paths are reconciled with the live project schema;
- queue recovery, worker leases, provider idempotency, quotas, moderation, and
  credit reservation/settlement are separately designed and reviewed.
