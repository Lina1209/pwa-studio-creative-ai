# Encrypted generation payload loader checkpoint — 2026-12-03

## Implemented on `integration/canonical-studio-assembly`

- Added `backend/app/services/encrypted_generation_payload_loader.py`.
- Added `backend/tests/test_encrypted_generation_payload_loader.py`.
- The loader accepts an injected trusted record fetcher and a server-side base64 AES-256-GCM key.
- It validates job identity, provider/model/modality metadata, encryption version, nonce and ciphertext.
- It decrypts only after reconstructing the authenticated identity (job ID, owner ID, provider, model and modality) used as AES-GCM additional authenticated data.
- It constructs the existing provider-neutral `GenerationJobEnvelope` and `ProviderRequest`.
- It rejects missing ciphertext, malformed key material, mismatched job identity, altered owner identity, unsupported modality, and malformed payload fields.
- Error messages are normalized; decrypted prompts and provider payloads are not logged.

## Deliberate limitations

This is loader groundwork only. It is not yet wired to the Supabase repository or worker.

Not implemented:
- encrypted payload columns on `customer_generation_jobs`;
- atomic encrypted-payload persistence as part of `admit_generation_atomically`;
- a service-role-only RPC to fetch encrypted payload rows;
- server-side key configuration or key rotation;
- a runnable worker process, scheduler, or production feature flag.

The current repository still requires an injected `job_loader`. Do not inject a plaintext database reader. The next database step must add ciphertext metadata and persist it in the same transaction that reserves credits, inserts the generation job, and inserts the outbox event. A separate post-admission payload write is not an acceptable substitute for that atomicity requirement.

## Security and release boundary

- The encryption key must remain in server-side secret storage; never expose it to the browser, logs, or repository.
- The proposed SQL files remain proposals and have not been applied to Supabase.
- No live Supabase, Render, provider, wallet, or payment changes were made.
- No provider adapter is enabled and no customer credits are charged.
- This checkpoint does not claim end-to-end worker readiness.

## Validation status

- The backend unit-test workflow run `47136663267` completed successfully before this loader was added.
- The PostgreSQL 17 workflow exposed a test failure in retry-exhaustion hold lookup. A diagnostic assertion was added to `tests/generation_outbox_worker_pg17.py`; a fresh run was queued as run `47137490118`.
- The loader tests are newly added and must be verified by the next backend CI run before this checkpoint can be considered validated.
