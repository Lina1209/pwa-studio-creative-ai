# Mem0 tenant-isolation gateway and contract-test plan

Status: design gate only. This document does not activate Mem0, provision infrastructure, or authorize production data transfer.

## Security decision

The inspected Mem0 OSS server implementation does not enforce tenant ownership on individual memory read/update/delete-by-ID routes. Its general API-key authentication is not an owner boundary. A caller that can reach those routes with the service key may operate on another tenant's memory if it knows the remote ID.

Therefore the PWA Studio worker must never call an exposed Mem0 OSS API directly for multi-user data. Before real user data is allowed, place a private authorization gateway between the worker and Mem0. The gateway is the only network principal allowed to reach Mem0.

## Required deployment boundary

- Mem0 must have no public ingress. Firewall/network policy allows ingress only from the gateway.
- The Mem0 API key is stored only in the gateway secret store. It is never passed to browsers, user-facing API responses, worker logs, or model prompts.
- The worker authenticates to the gateway with workload identity or mTLS. Do not accept a user-supplied owner ID as proof of identity.
- The gateway verifies the workload identity and accepts only the narrow operations required by the worker. No generic proxy, arbitrary path, arbitrary HTTP method, or caller-selected Mem0 host.
- The gateway derives tenant identity from trusted Supabase service-side records and the authenticated job context. It does not trust owner_id, user_id, agent_id, namespace, or remote memory IDs supplied without a matching canonical mapping.
- Remote Mem0 user/agent identifiers are generated server-side from an opaque tenant/assistant namespace. Never use email, display name, or other directly identifying values.
- Search is always constrained to the server-derived tenant + assistant namespace. The gateway rejects attempts to widen or replace filters.
- Read/update/delete by remote memory ID first resolve an active canonical mapping scoped to owner + assistant + consent generation. Missing, stale, cross-tenant, or mismatched mappings fail closed. The mapping and its generation are checked again immediately before the remote operation.
- Namespace deletion is a privileged internal operation. It is permitted only for a consent-fenced cleanup job whose owner, assistant and old generation match the queue event; it must not accept arbitrary namespace values from a caller.
- Gateway responses are allow-listed and bounded. Do not return raw upstream errors, credentials, internal hostnames, or another tenant's metadata.
- Rate-limit by workload and tenant; cap page sizes, request sizes, retries, and execution time. Emit metadata-only audit events.

A gateway reduces exposure only if network policy makes it the sole path to Mem0. Merely adding a proxy while leaving Mem0 reachable with the same key does not solve the issue.

## Required synthetic integration test matrix

Run only in CI against an immutable pinned Mem0 OSS image digest and a disposable isolated database. Use synthetic notes and fake identities. Disable outbound internet/model-provider egress; inject a deterministic local embedding/LLM test double or precomputed fixtures. The test must fail if it attempts to contact an external provider.

### Authentication and tenant isolation
1. Missing, invalid, expired, or wrong-audience workload identity is rejected.
2. A user/worker cannot choose or override the owner derived from trusted context.
3. Tenant A cannot search, fetch, update, or delete Tenant B's remote memory ID.
4. Tenant A cannot widen search filters to another tenant or assistant namespace.
5. A remote ID with no canonical mapping, a stale mapping, or a different consent generation is rejected.
6. Guessing a UUID or changing owner/assistant/generation fields does not grant access.
7. Direct network access to Mem0 from the worker/test client is denied; only gateway-to-Mem0 traffic succeeds.
8. The gateway rejects arbitrary upstream URL, path, method, and namespace inputs.

### Consent, deletion and recovery
9. Opt-out prevents new writes immediately, even while old jobs are queued.
10. A delayed generation-N cleanup cannot delete generation N+1 after re-consent.
11. Delete-by-ID is scoped to the active canonical mapping.
12. Namespace deletion is accepted only for a matching, authorized cleanup event.
13. Retry, lease expiry, duplicate delivery and worker crash windows remain idempotent.
14. A failed remote delete remains visible as pending/retry/dead-letter; it is never reported as complete.
15. Export and deletion tests prove which local and remote copies are covered, including backup-retention disclosures.

### API contract and resource limits
16. Pin and record the exact image digest, API schema and server commit.
17. Verify create/search/list/get/update/delete request and response shapes against that image.
18. Test empty, malformed, oversized, duplicate and maximum-size payloads.
19. Test list/search truncation at 999, 1,000 and 1,001 records. Never infer completeness from a capped page.
20. Test remote timeouts, 4xx/5xx, malformed JSON and rate limiting without leaking response bodies.
21. Confirm no upstream model-provider or telemetry egress occurs during the integration suite.

### Secrets and observability
22. Assert the Mem0 key never appears in logs, traces, errors, test artifacts or client responses.
23. Assert note text and raw upstream response bodies are not logged.
24. Audit events contain tenant/assistant/generation identifiers and operation outcome, but no note content.
25. Alert on repeated cross-tenant denials, stale consent, queue age and dead-letter growth.

## CI implementation requirements

- Pin Mem0 by immutable container digest, not `latest` or a floating tag.
- Run the gateway, Mem0 and disposable Postgres on an isolated CI network with no public ports.
- Use fake credentials and synthetic records only.
- Explicitly deny outbound internet from the Mem0 container and fail tests on attempted external calls.
- Destroy the test network, database and containers after the job; retain only sanitized test results.
- Make this suite a required check for any change to the Mem0 adapter, gateway, worker, consent model or mapping schema.

## Activation gates

Do not enable `MEM0_ENABLED`, provision a production Mem0 key, apply migration 0040, deploy the worker, or synchronize real notes until all of the following are separately reviewed and approved:

1. Gateway implementation and negative tenant-isolation tests pass.
2. Pinned-image contract suite passes with external egress blocked.
3. Network policy proves Mem0 is reachable only through the gateway.
4. Consent, export, deletion, backup-retention and recovery behavior are documented and tested.
5. Owner-only operational visibility and alerting are ready.
6. Production migration sequence, rollback and data-retention plan receive explicit approval.

Until then, keep Mem0 disabled and use the existing canonical Supabase memory path. A source-level review or isolated CI pass is not evidence of production tenant isolation.
