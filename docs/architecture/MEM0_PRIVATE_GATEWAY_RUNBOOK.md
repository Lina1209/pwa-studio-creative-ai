# Private Mem0 Gateway — pre-production runbook

Status: preparation only. This runbook does not authorize production changes, certificate issuance, migration application, service deployment, or Mem0 activation.

## 0. Current release stop

Keep both switches off:
- API worker: `MEM0_ENABLED=false`
- Gateway: `MEM0_GATEWAY_ENABLED=false`

The production Supabase migration ledger previously inspected for PWA Studio is incomplete: migrations 0028–0035 and 0037 were not present, while 0036 was present. Do not apply 0038–0042 as an isolated batch or assume the repository's full migration-chain CI means production is migrated. First refresh the live migration ledger for the exact project `kpfhliahuhdwskldilrl`, reconcile every prerequisite and prepare a separately reviewed, ordered maintenance plan. No production migration has been run by this branch.

## 1. Network topology

Required topology:
- Worker/API runtime → gateway: private service-to-service network only.
- Gateway → Supabase: outbound HTTPS to the exact configured Supabase project authority.
- Gateway → Mem0 OSS: private network only; no public Mem0 endpoint.
- Browser/public internet → gateway: no route.
- Browser/public internet → Mem0 OSS: no route.

Firewall/egress policy must allow only the worker-to-gateway listener and gateway-to-Supabase/Mem0 destinations required by the service. Do not expose gateway port 8443 publicly. Do not use a generic outbound proxy. The application also pins authorities and disables ambient proxy variables, but network policy remains a separate required control.

## 2. mTLS certificate lifecycle

Provision a dedicated worker-client CA. Do not reuse a broad organization CA.
- Gateway server certificate: SAN must match the exact private DNS name used by the worker.
- Worker client certificate: clientAuth EKU, unique identity, short operational lifetime.
- Gateway trusts only the dedicated worker-client CA bundle.
- Worker trusts only the gateway server CA bundle.
- Private keys are mounted from the platform secret manager at runtime; never bake them into the image, Git, build args, logs, or frontend.
- Alert before expiry and document the certificate owner and rotation contact.

Rotation with overlap:
1. Add the new client CA to the gateway trust bundle while retaining the old CA.
2. Issue and deploy a new worker client certificate/key.
3. Verify a batch request using the new certificate and verify the old certificate is rejected after the overlap window.
4. Remove the old CA from the gateway trust bundle and redeploy.
5. Verify no old client identity can connect. Keep the rollback bundle secured and time-bounded.

Rotate the gateway server certificate separately, keeping the worker CA bundle updated and validating hostname/SAN checks. A certificate failure must fail closed; do not disable TLS verification to restore service.

## 3. Credential placement

Worker runtime may receive only:
- `MEM0_ENABLED`
- `MEM0_GATEWAY_URL`
- `MEM0_GATEWAY_ALLOWED_AUTHORITY` (exact URL authority, including port if non-default)
- `MEM0_GATEWAY_CLIENT_CERT`
- `MEM0_GATEWAY_CLIENT_KEY`
- `MEM0_GATEWAY_CA_BUNDLE`

Worker runtime must not receive `SUPABASE_SERVICE_ROLE_KEY` or `MEM0_API_KEY`.

Gateway runtime alone receives:
- `MEM0_GATEWAY_ENABLED`
- `MEM0_GATEWAY_TLS_CERT`, `MEM0_GATEWAY_TLS_KEY`, `MEM0_GATEWAY_CLIENT_CA`
- `SUPABASE_URL`, `SUPABASE_ALLOWED_AUTHORITY`, `SUPABASE_SERVICE_ROLE_KEY`
- `MEM0_BASE_URL`, `MEM0_ALLOWED_AUTHORITY`, `MEM0_API_KEY`

Use secret-manager references, not plaintext deployment manifests. Never print environment values during diagnostics. Confirm runtime identity and network isolation without echoing secrets.

## 4. Database migration gate

Before any migration:
1. Verify the selected Supabase project ID/URL independently; do not select the mirror project.
2. Read the live migration ledger and compare it with the repository's ordered migration chain.
3. Resolve the known missing prerequisite range 0028–0035 and 0037 under a separate finance/wallet release plan; migration 0036 was previously reported present.
4. Re-run the complete migration chain and assertions against a disposable database.
5. Review locking, data backfill, RLS, grants, function ownership, rollback/forward-recovery and maintenance impact.
6. Obtain explicit approval for the exact ordered migration list and maintenance window.

Migrations 0038–0042 are proposal-only in this feature branch. Do not cherry-pick or apply them piecemeal. Do not run them against production merely because CI passes.

## 5. Deployment and smoke-test order

After network, certificate, credential and database gates have separately passed:
1. Deploy the private Mem0 OSS service and its isolated database; verify it is not publicly reachable.
2. Deploy the gateway with `MEM0_GATEWAY_ENABLED=false`; confirm mTLS health endpoint is private and no-cert/untrusted-CA requests fail.
3. Deploy the worker/API with `MEM0_ENABLED=false`; verify no direct Mem0 credential or Supabase service-role key exists in its runtime.
4. Run synthetic-only gateway CRUD, two-tenant isolation, stale-consent, opt-out deletion, retry, lease-expiry and certificate rejection tests.
5. Verify audit rows are recorded without note text or secrets, and logs contain no request bodies or provider payloads.
6. Test explicit opt-in/opt-out with dedicated synthetic accounts. Do not start with real user notes.
7. Review queue age, retry/dead-letter counts, Mem0 error rate, audit volume, certificate expiry and resource limits.
8. Only after a separate production-readiness review and explicit owner approval may the switches be considered for activation.

## 6. Emergency stop and recovery

If authorization, tenant isolation, consent, certificate validation, audit persistence or queue ordering behaves unexpectedly:
1. Disable the worker switch first (`MEM0_ENABLED=false`) and then the gateway switch.
2. Revoke/rotate the affected client certificate or Mem0 admin key if compromise is suspected.
3. Preserve canonical Supabase notes and queue/audit evidence; do not bulk-delete memories or queue rows as an emergency shortcut.
4. Keep user-facing memory retrieval disabled until the incident is understood.
5. Reconcile each affected owner/assistant namespace from canonical Supabase state only after consent and authorization are re-verified.
6. Record the incident, affected generations and recovery outcome in the private audit trail.

Do not automatically roll back or drop migration tables. Use reviewed forward-fixes and a separately approved recovery plan.

## 7. Explicit non-goals

This runbook does not:
- enable Mem0 or memory retrieval;
- authorize production migrations or Render deployment;
- provision or rotate real certificates/secrets;
- synchronize real user notes;
- activate Mem0 billing or paid provider calls.
