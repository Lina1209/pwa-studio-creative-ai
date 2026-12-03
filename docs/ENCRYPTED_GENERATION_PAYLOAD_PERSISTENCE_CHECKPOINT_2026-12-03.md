# Encrypted generation payload persistence — checkpoint (2026-12-03)

## Status
Proposed-only implementation on `integration/canonical-studio-assembly`. Nothing was applied to live Supabase, Render, provider accounts, or customer balances.

## What was added
- `supabase/proposed/20261203_encrypted_generation_payload_persistence.sql`
  - Private `generation_job_payloads` table stores AES-256-GCM ciphertext, 12-byte nonce, version, and provider/model/modality identity.
  - `admit_generation_with_encrypted_payload(...)` calls the existing atomic wallet/job/outbox admission RPC and stores ciphertext in the same PostgreSQL transaction.
  - Exact idempotent replay reuses the already stored encrypted payload; a duplicate admission without its payload fails closed.
  - Provider/model/modality mismatch on replay returns `payload_conflict`.
  - `fetch_generation_job_encrypted_payload(uuid)` is a service-role-only RPC returning ciphertext and nonce as base64. It never returns plaintext.
  - Direct table grants are revoked from public, anon, authenticated and service_role; trusted access is through the narrow RPC.
- `tests/encrypted_generation_payload_pg17.py`
  - Covers atomic persistence, exact replay, metadata mismatch, trusted fetch, privilege boundary, and invalid-encoding rollback.
- `.github/workflows/customer-wallet-pg17.yml`
  - Applies this proposed SQL and runs the test only in disposable PostgreSQL 17.

## Security / correctness boundaries
- The Python AES-256-GCM encryptor and trusted loader remain responsible for encryption/decryption and AAD identity binding.
- The backend must compute the immutable request fingerprint from the canonical request payload before encryption. Replays must retain the same fingerprint.
- Encryption key configuration, rotation, KMS integration, production key custody, and the actual trusted RPC fetcher wiring are not implemented here.
- No plaintext prompt is stored in the database by this proposed SQL.
- The RPC accepts owner identity as an argument and is service-role-only. The future backend must derive owner_id from the verified access token; never expose this RPC to clients.
- The worker still has no scheduler/runner, no live provider adapter, and no reconciliation poller/settlement integration.

## Next gates
1. Wait for PostgreSQL 17 and all relevant CI checks to pass.
2. Wire the service-role fetch RPC into the encrypted payload loader with strict response validation.
3. Add a worker runtime/configuration layer with key rotation and health checks, still disabled by default.
4. Implement reconciliation separately; unknown provider outcomes must keep customer credits held.
5. Only after migration-history reconciliation and explicit owner approval may a reviewed migration be considered for live Supabase.

## Explicitly not done
No live database migration, no production environment variable changes, no Render deployment, no provider call, no payment, no customer charge, no PR merge.
