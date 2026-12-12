# Mem0 private gateway: implementation boundary and migration checklist

Status: feature branch only. This work does not enable Mem0 or authorize deployment.

## Security decision

The worker must not call Mem0 OSS REST endpoints, hold a Mem0 administrator API key, or possess a Supabase service-role credential. A tenant namespace encoded in a Mem0 user_id is not an authorization boundary: upstream OSS item GET/PUT/DELETE handlers do not independently enforce tenant ownership. The private gateway is the authorization and queue-processing boundary, not a transparent HTTP proxy.

## Worker-to-gateway protocol

The worker exposes one fixed client operation:

| Route | Worker sends | Gateway does |
|---|---|---|
| POST /internal/v1/worker/process-batch | bounded limit (1–50) and lease_seconds (10–600) only | claims outbox events itself; validates claim/lease/owner/assistant/event/consent; reads canonical notes; updates Mem0; records mappings; settles or retries each event |

The worker does not send event IDs, claim tokens, owner UUIDs, note UUIDs, note text, Mem0 IDs, arbitrary paths, or caller-supplied headers. The gateway obtains all event data directly from Supabase using its own service-role credential. The gateway independently checks the active claim token and lease before each remote operation. Note text never crosses the worker boundary.

## Credential and network boundary

- Worker holds only its dedicated mTLS client certificate/key, gateway CA bundle and exact `MEM0_GATEWAY_ALLOWED_AUTHORITY` pin. Missing/mismatched pins fail closed.
- Worker runtime must not receive SUPABASE_SERVICE_ROLE_KEY or MEM0_API_KEY.
- Gateway alone holds Supabase service-role access and the Mem0 administrator key.
- Uvicorn requires client certificates signed by a dedicated worker-only CA; the container command enforces CERT_REQUIRED. The app also rejects non-HTTPS requests.
- Gateway egress is pinned to an exact Supabase authority and exact Mem0 authority. No arbitrary host, userinfo, query, fragment, Mem0 base path, redirect, generic proxy or caller-supplied upstream URL is accepted. Both worker and gateway clients disable ambient proxy variables; worker redirects are disabled and its bounded request timeout is 120 seconds.
- Mem0 listens only on a private network; ingress is restricted to the gateway.
- No public gateway route, browser access, request-body logging, note-text logging, or credential logging.

## Atomic database authorization

Migration 0041 adds a service-role-only authorization RPC and a private append-only gateway audit table. For each operation it validates:
1. queue event exists and is currently claimed by the supplied claim token;
2. lease is live and event type/payload match the requested operation;
3. event owner, assistant, source-note ID and consent generation match;
4. consent remains enabled and generation-current, except a validated old-generation deletion;
5. canonical note belongs to the same owner and assistant;
6. memory mapping is scoped to the exact owner/assistant/generation tuple;
7. audit is recorded before Mem0 network access or mutation.

Stale upsert/reconcile/delete-note generations are acknowledged as safely stale so an old event cannot block a later opt-out deletion. The worker has no direct permission to execute the authorization RPC because it has no Supabase credential.

## Idempotency and bounded work

- Remote item IDs are discovered from a namespace-scoped listing and then independently re-read and checked for owner namespace, assistant, source-note ID and consent generation before update/delete.
- Remote 404s are treated as already-absent during delete and as a recoverable create path during upsert.
- Reconciliation is bounded to 5,000 canonical notes and refuses a remote namespace at the 1,000-item API boundary; it scans the remote namespace once for the upsert pass, not once per note.
- Each reconciliation page and each remote mutation rechecks claim, lease and consent.
- Queue completion occurs only after the gateway operation and mapping write succeed. Failures are returned to the outbox retry path.

## Synthetic acceptance tests

- missing gateway URL, client certificate, private key or trusted CA => no worker network call;
- legacy Mem0 URL/key settings do not make the worker ready;
- worker batch trigger rejects out-of-range controls and has no event/content/remote-ID fields;
- gateway rejects plain HTTP, wrong upstream host, extra payload fields and invalid tenant/event claims;
- cross-owner, cross-assistant, stale claim, expired lease and stale consent checks fail closed or are safely skipped only when stale;
- an expired processing lease is reclaimed with a new fencing token; the abandoned worker's old token cannot complete the event;
- retry after remote upsert/create but before mapping update is idempotent and does not duplicate the remote item;
- retry after remote item deletion but before mapping cleanup is idempotent;
- retry after namespace deletion but before mapping cleanup is idempotent;
- remote 404 after delete does not leave a permanently stuck outbox event;
- no note text, keys, certificates or raw provider response in logs.

## Safe rollout sequence

1. Complete synthetic CI and inspect the private gateway code.
2. Pin and run the exact Mem0 OSS image in an isolated private network; exercise real CRUD, response formats, retry and remote-side-effect crash windows. (This synthetic CI gate is now passing.)
3. Provision a dedicated worker mTLS CA/certificate, gateway TLS certificate, private network and exact egress allowlists; validate certificate rotation and revocation.
4. Review/apply migrations 0038–0042 only in a separately approved production maintenance window, with the exact intended Supabase project and a rollback plan.
5. Deploy the gateway separately and keep it disabled; deploy the thin worker with only mTLS material, never service-role or Mem0 admin credentials.
6. Run synthetic two-tenant tests and explicit opt-in/opt-out/delete verification before any user data is synchronized.
7. Keep MEM0_ENABLED=false until a separate production-readiness review and explicit approval.

## Current implementation status

The feature branch now contains the thin mTLS worker trigger, gateway-owned outbox claim/process/settlement, a separate FastAPI gateway service, mTLS-only container entrypoint, exact upstream authority pins, generation-fenced authorization/audit migration 0041, outbox content minimization migration 0042, and synthetic tests. The legacy direct Mem0 adapter is a hard-disabled import guard.

Exact functional CI head `b63d950d121cc79970c3c2c9a9f59306642050a4` passed: pinned Mem0 OSS REST integration, including injected failures after remote upsert, item deletion and namespace deletion but before mapping writes; mTLS listener rejects clients without a certificate; worker RPC contract; full isolated migration chain; backend unit/browser tests; and Graphify audit. The Mem0 integration uses synthetic tenants/notes, isolated pgvector and a local deterministic embeddings stub; no paid model is called. Production process-kill tests against the live Supabase queue, certificate provisioning/rotation, private deployment, production migration, Render deployment, user-data sync and paid service calls remain unperformed. Synthetic SQL contract now verifies expired-lease reclaim and fencing against an isolated PostgreSQL chain. Mem0 remains disabled.
