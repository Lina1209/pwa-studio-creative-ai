# Mem0 private gateway — API contract and implementation boundary

Status: architecture contract for the next implementation stage. This is not a deployed service and does not authorize production activation.

## Decision

The existing `Mem0OssAdapter` currently calls the Mem0 OSS REST API directly with an admin-capable `X-API-Key`. Its read-before-update/delete scope check is vulnerable to a time-of-check/time-of-use race because the inspected upstream server does not enforce tenant ownership on those individual-ID routes.

The worker must not use that direct adapter against a multi-tenant Mem0 service. The replacement boundary is a PWA Studio-owned private gateway. The gateway is the only component allowed to possess the Mem0 API key or network access to Mem0.

## Network and identity contract

- Gateway and Mem0 are private services on a dedicated private network. Mem0 has no public ingress and accepts traffic only from the gateway identity.
- Worker-to-gateway uses mutual TLS or an equivalent workload identity with audience and expiry validation. A static shared token alone is not the preferred production identity mechanism.
- Gateway-to-Mem0 uses the dedicated Mem0 API key, held only by the gateway.
- The gateway never accepts a caller-selected upstream URL, path, method, API key, arbitrary filter, or raw Mem0 namespace.
- The gateway derives tenant scope from a trusted, authenticated worker event and verifies that event against canonical Supabase records. Client-supplied owner IDs are never trusted.
- Gateway and Mem0 network egress is allow-listed. CI must block all external model-provider egress.

## Narrow worker API

The worker-facing API is PWA-specific. It is not a generic Mem0 proxy.

### Upsert canonical note

`POST /internal/v1/memory-notes:upsert`

Request:
```json
{
  "event_id": 123,
  "claim_token": "opaque-lease-claim",
  "owner_id": "verified-auth-user-uuid",
  "assistant_id": "kati",
  "source_note_id": "canonical-note-uuid",
  "consent_version": 4
}
```

The gateway:
1. Validates workload identity and bounded request schema.
2. Re-reads the queue event, current lease and consent state from canonical Supabase RPCs.
3. Requires exact event/owner/assistant/note/generation match and enabled consent.
4. Reads note text and category from canonical Supabase itself; the worker does not send note content.
5. Derives an opaque remote namespace server-side.
6. Calls Mem0 and writes/repairs the mapping through service-role-only RPCs.
7. Returns only `{"status":"synced"}` and a bounded correlation ID; never returns note text or raw Mem0 data.

### Reconcile namespace

`POST /internal/v1/memory-namespaces:reconcile`

Request contains only event_id, claim_token, owner_id, assistant_id and consent_version. The gateway performs bounded canonical-note pagination and remote reconciliation itself. It refuses to mark completion when either canonical or remote result limits could truncate the namespace.

### Delete canonical note

`POST /internal/v1/memory-notes:delete`

Request contains event_id, claim_token, owner_id, assistant_id, source_note_id and consent_version. The gateway validates the active event and mapping, then deletes only the exact mapped remote record. It rechecks the lease and consent immediately before the remote operation.

### Delete old consent generation

`POST /internal/v1/memory-namespaces:delete-generation`

Request contains event_id, claim_token, owner_id, assistant_id and the event's old consent_version. The gateway independently verifies that the event is a valid cleanup for that generation and that it cannot affect the current generation. Arbitrary namespace deletion is not exposed.

### Search for an assistant turn

`POST /internal/v1/memory-search`

Request contains verified owner context, assistant_id, consent_version and a bounded query. The gateway requires enabled consent, derives the namespace and fixed filters itself, caps result count, and returns only allow-listed fields. It verifies every result belongs to the derived namespace before returning it.

## Mandatory server-side invariants

- Every operation has a fixed route and schema; no catch-all proxy.
- Owner UUID must match the authenticated queue event and canonical note owner.
- Assistant ID must be one of `kati`, `pixel`, `finance_auditor`.
- Consent generation must match both event and current state for writes/search. Old-generation deletion is allowed only through the dedicated cleanup route and only for the event's old generation.
- Every source note must be loaded by owner + assistant + note ID in one canonical query.
- Every remote mapping lookup/write/delete is scoped by owner + assistant + source note + consent generation.
- Remote Mem0 user/agent namespace is opaque and deterministic; never derived from email, display name or other PII.
- A remote memory ID alone is never authorization. It must resolve to an active canonical mapping in the same tenant and generation.
- Any mismatch, missing audit/lease/consent state, stale mapping, timeout or ambiguous result fails closed.
- No note content, raw Mem0 response, credential, SQL, or internal host is logged or returned.
- Request/response bodies, query length, result count, concurrency, retries and execution time are bounded.
- All operations are audited with metadata only, before sensitive reads and after outcome.

## Required database primitives

Before gateway code is activated, verify the existing migration chain provides atomic RPCs for:
- queue event + claim token + lease verification;
- current consent + generation lookup;
- canonical note fetch by owner/assistant/note;
- mapping lookup, upsert and delete scoped to owner/assistant/note/generation;
- atomic audit-before-read and outcome recording.

If any primitive is absent or does not enforce the complete scope, add a reviewed migration and tests. Do not compensate with a sequence of loosely related REST reads and writes.

## Gateway test acceptance criteria

The synthetic integration suite in `MEM0_TENANT_GATEWAY_TEST_PLAN.md` is required. In particular, demonstrate that:
- Tenant A cannot search or mutate Tenant B's data, even with a valid Tenant A worker identity and a guessed Tenant B remote UUID.
- A caller cannot substitute owner, assistant, source-note, consent generation, event ID or claim token.
- Mem0 cannot be reached from the worker network identity.
- The gateway cannot perform arbitrary namespace deletion.
- Opt-out/re-consent races, duplicate events, lease loss and worker crashes fail closed or recover idempotently.
- All tests run against a pinned immutable Mem0 image with external egress blocked and synthetic notes only.

## Rollout sequence

1. Keep `MEM0_ENABLED=false`; do not configure a production Mem0 API key in the PWA backend.
2. Implement the gateway in a separate private service/package with no public route.
3. Add a gateway-only client to the worker and remove direct Mem0 REST access from the worker adapter.
4. Run unit, contract, concurrency and tenant-isolation integration tests on synthetic fixtures.
5. Verify private network policy and key isolation.
6. Review export, deletion, backup-retention, audit and operational visibility.
7. Only after a separate explicit approval: provision private infrastructure, approve migrations, configure secrets, and conduct a limited synthetic production smoke test.
8. Real user-data synchronization requires a further explicit approval after the synthetic smoke test.

Until the full sequence is complete, the canonical Supabase memory store remains authoritative and Mem0 remains disabled.
