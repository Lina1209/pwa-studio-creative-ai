# Encrypted generation worker composition checkpoint — 2026-12-03

## Implemented

- Added `build_supabase_generation_worker_composition.py` composition factory.
- The factory builds the encrypted AES-256-GCM payload loader from server-side settings and injects it into `SupabaseGenerationOutboxRepository`.
- The repository's `load_job(job_id)` path therefore fetches only the service-role encrypted payload RPC record, verifies job identity and metadata, decrypts in memory, and creates the typed provider request.
- The factory does not instantiate or run `GenerationOutboxWorker`, start a scheduler, or contact a generation provider.
- Missing encryption key fails during composition. Missing Supabase service configuration fails when the real RPC transport is used. Injected RPC transport remains available for deterministic tests.
- Added tests for missing-key fail-closed behavior, encrypted RPC → decrypt → typed request composition, and missing service configuration.

## CI verification

For branch head commit `90b4bfd467af3e2c4262da927da334ba2f7e9f95`, the following GitHub Actions workflows completed successfully:

- Backend unit tests
- Backend contract tests
- Admin authorization contract
- Kati checks
- Private media canonical backend slice

The preceding composition-test commit exposed one incorrect test assumption: a deliberately injected RPC transport bypasses network credential configuration. The test was corrected to use the real transport path when asserting missing service configuration. The subsequent branch-head CI run is green.

## Safety boundary

- No live Supabase SQL was applied.
- No Render service, environment variable, deployment, or secret was changed or read.
- No provider adapter was enabled or called; no paid credits consumed.
- No worker or scheduler was started.
- No PR was merged.

## Remaining before any controlled worker pilot

1. Configure a dedicated 32-byte AES-256-GCM key in an approved server-side secret store, with a documented rotation/version strategy. The key remains unset by default.
2. Apply and review the proposed SQL only through a separately approved migration process; reconcile it against the live schema migration baseline first.
3. Implement a provider-specific adapter with idempotent submit and reliable status lookup, plus reconciliation/collection/settlement workers.
4. Add a deliberately gated worker runner with bounded concurrency, observability that excludes prompts/secrets, shutdown handling, and operational kill switch.
5. Test end-to-end in an isolated environment with synthetic credits and a non-billing provider stub before requesting approval for any live pilot.

This checkpoint documents code composition and CI only. It is not evidence of live Supabase compatibility or production readiness.
