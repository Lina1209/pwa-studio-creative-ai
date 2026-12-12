# Mem0 private gateway: implementation boundary and migration checklist

Status: design/implementation branch only. This document does not enable Mem0 or authorize deployment.

## Security decision

The PWA worker must not call Mem0 OSS REST endpoints and must not possess a Mem0 administrator API key. A tenant namespace encoded in a Mem0 `user_id` is not an authorization boundary: the upstream OSS item GET/PUT/DELETE handlers do not independently enforce tenant ownership. The private gateway is therefore the authorization boundary, not a transparent HTTP proxy.

## Current worker behavior that must change

The current `Mem0OutboxWorker`:
- reads canonical `assistant_memories.content` from Supabase;
- passes note text to `Mem0OssAdapter.upsert_note_idempotent`;
- directly lists, updates and deletes Mem0 records;
- owns the Mem0 REST credential through `mem0_api_key`.

This means the current worker is not yet compatible with the gateway contract. Do not provision a Mem0 key or turn on `MEM0_ENABLED` until all direct REST paths are removed.

## Required worker-to-gateway protocol

Only these fixed operations are allowed:

| Operation | Worker sends | Gateway independently verifies |
|---|---|---|
| `POST /internal/v1/memory-notes:upsert` | event ID, claim token, owner UUID, assistant ID, note UUID, consent generation | active queue claim and lease; owner/assistant match; current consent generation; canonical note exists and is eligible; mapping generation |
| `POST /internal/v1/memory-namespaces:reconcile` | event ID, claim token, owner UUID, assistant ID, generation, bounded cursor | claim/lease/consent; canonical note page and remote namespace scope |
| `POST /internal/v1/memory-notes:delete` | event ID, claim token, owner UUID, assistant ID, note UUID, generation | claim/lease; mapping and immutable source-note ID belong to this exact tenant generation |
| `POST /internal/v1/memory-namespaces:delete-generation` | event ID, claim token, owner UUID, assistant ID, target generation, event generation | event is a valid opt-out generation transition; only the target old generation can be deleted |
| `POST /internal/v1/memory-search` | authenticated user identity, assistant ID, bounded query, generation | verified caller-to-owner binding, assistant entitlement, current consent, result filtering |

Note text must never be accepted from the worker for upsert. The gateway retrieves it from the canonical database after validating the queue event. The worker must not be allowed to select an arbitrary Mem0 memory ID for update/delete.

## Authentication and network boundary

- Worker-to-gateway authentication: mutual TLS or platform workload identity with auditable identity binding. No shared static bearer token as the default.
- Gateway-to-Mem0: only the gateway holds the Mem0 administrator key.
- Mem0 listens only on a private network and accepts traffic only from the gateway identity/network policy.
- Gateway validates a fixed route/method allowlist. No generic `/proxy`, arbitrary upstream URL, arbitrary Mem0 path, or caller-supplied headers.
- Gateway egress is restricted to the pinned Mem0 service and required canonical database endpoints.
- No public gateway route; no browser access; no credentials in logs.

## Required gateway-side database checks

Every mutating request must atomically validate, as applicable:
1. queue event exists and is currently claimed by the supplied claim token;
2. lease is live and event type/payload match the requested operation;
3. event owner, assistant, source-note ID and consent generation match canonical rows;
4. consent is still enabled and generation-current (except an explicitly validated old-generation deletion);
5. canonical note belongs to the same owner and assistant and is not deleted/blocked;
6. mapping is read/written under the exact owner/assistant/generation tuple;
7. audit event is recorded before remote data access or mutation; failures fail closed.

A read-then-write ownership check against Mem0 is insufficient because it is subject to TOCTOU.

## Acceptance tests (synthetic tenants only)

- missing gateway URL, client certificate, private key or trusted CA => adapter not ready / no network call;
- direct Mem0 URL/key settings alone => no Mem0 request is possible;
- unknown route, method, assistant, event type or extra arbitrary upstream path => rejected;
- worker cannot submit note content or a Mem0 memory ID;
- forged owner UUID, cross-owner event, cross-assistant note, stale claim token, expired lease and stale consent generation => rejected;
- opt-out deletes only the specified previous generation, never the new generation;
- retries are idempotent across gateway crash after remote mutation but before mapping update;
- no note text, keys, certificates, raw provider response or query text in logs;
- gateway/Mem0 unavailable => event retry; never silently mark a partial sync complete;
- search results are filtered again at the gateway and bounded.

## Safe rollout sequence

1. Implement and test the private gateway against a pinned Mem0 OSS build in an isolated network.
2. Replace worker direct Mem0 calls with the narrow gateway client; remove `mem0_base_url` and `mem0_api_key` from worker configuration.
3. Run synthetic cross-tenant, stale-consent, lease-expiry, crash-window and opt-out/delete tests.
4. Verify logs, egress policy, certificate rotation and fail-closed behavior.
5. Only then request a separate production-readiness review and explicit approval. Keep `MEM0_ENABLED=false` until then.

## Current status

This is a release contract, not evidence that the gateway exists or has passed integration tests. The existing Mem0 adapter/worker still call Mem0 directly and must be refactored before activation. No production credentials, user data, migrations, deployments or paid services are used by this work.
