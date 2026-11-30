# PR #2 vs live Supabase schema — reconciliation checkpoint

Date: 2026-11-30  
Repository: `Lina1209/pwa-studio-creative-ai`  
Live target inspected: Supabase project `kpfhliahuhdwskldilrl` (PWA Studio; Frankfurt)  
Candidate reviewed: PR #2, branch `integration/clean-review`, head `11abb23ae53fcd70c3e039d43c7e213453125b58`  
Status: read-only inspection. No production writes.

## Executive decision

PR #2 contains a substantial proposed generation, credit and payment foundation, but the inspected production database does **not** contain that foundation. It is therefore a candidate implementation, not a live capability. Do not merge/deploy it as a single release and do not apply its migrations to production as a batch.

The production schema is the source of truth. The next safe step is to reconstruct and validate a forward-only migration plan against a disposable clone of the current live schema, then split the candidate into small reviewable increments.

## Live database facts observed

Read-only SQL inspection returned:

- PostgreSQL version: `17.12`.
- `supabase_migrations.schema_migrations`: absent (`to_regclass` returned NULL).
- `public.generation_jobs`: absent.
- `public.generation_pricing_quotes`: absent.
- `public.credit_wallets`, `credit_holds`, `credit_ledger`: absent.
- `public.outbox_events`: absent.
- `public.payment_orders` and `payment_provider_events`: absent.
- The inspected production `media_assets` table is the legacy schema: `id`, `owner_id`, `project_id`, `file_name`, `file_type`, `storage_path`, `metadata`, `created_at`. It does not have the normalized generator columns proposed by the generator candidate.

A catalog query for candidate generation/credit/pricing/payment/provider routines found no matching public routines in the live project. This is consistent with the absence of the candidate finance and job tables.

These results do not prove that no migration was ever run; they prove only that the expected history table and the named candidate objects were not present at inspection time. Do not infer migration state from repository filenames.

## Candidate source review

PR #2 proposes a large migration chain, including:

- Durable generation jobs and transactional outbox.
- Append-only credit ledger, wallets and credit holds.
- Atomic job + outbox + credit reservation.
- Persisted signed pricing quotes.
- Provider operation journal, worker leases, retry/recovery and provider cost budgets.
- Plan-aware quota reservations.
- Payment order and payment fulfillment foundations.

Important limitations visible in the candidate source:

1. PR #2 is still an open draft PR with 273 changed files and approximately 53.6k additions; GitHub currently reports it as not mergeable.
2. The candidate commit had no associated pull-request workflow runs returned by the inspected GitHub Actions lookup. No passing CI claim is made here.
3. The payment service source explicitly states that no public route calls the payment-order module yet; provider adapters must verify raw webhook signatures before recording verified events. This is not a ready-to-sell checkout.
4. The worker source describes a provider-neutral image worker contract, but no real image provider is registered by default. Candidate video, music and speech provider services are not yet integrated into the same durable worker lifecycle.
5. The separate generator feature branch uses a different `generation_jobs` contract and synchronous provider calls. It must not be merged directly into PR #2.

## Migration and release blockers

- Establish the actual production migration baseline without relying on the missing `supabase_migrations.schema_migrations` table. Review the Supabase migration metadata available in the dashboard/CLI and compare every existing object to a fresh schema dump.
- Reconcile duplicate migration prefixes already present in repository history before preparing a clean, ordered migration chain.
- Test all candidate migrations, from the correct baseline, against a disposable clone of the current live schema. The candidate CI migration tests against an empty PostgreSQL service are useful but are not a substitute for this compatibility test.
- Inspect every SECURITY DEFINER function, EXECUTE grant, table grant, RLS policy and service-role permission as one coherent trust boundary.
- Confirm the generation worker is deployed, supervised, observable and recoverable before enabling job admission. A database outbox by itself does not execute jobs.
- Register and contract-test providers individually. Keep image/video/music/speech generation unavailable until each adapter is connected to the durable worker and its timeout, retry, cancellation and ambiguous-outcome recovery tests pass.
- Keep checkout disabled until a real payment adapter, signed webhook verification, idempotent fulfillment and refund/reconciliation workflows are implemented and tested.
- Keep customer credits disabled until quote issuance, explicit confirmation, atomic hold, settlement/release and owner-scoped wallet reads work end-to-end.

## Recommended implementation sequence

1. Export and review the current live schema, grants, RLS and Storage policies; establish a trustworthy migration baseline.
2. Build a disposable database from that exact baseline and replay a cleaned, ordered candidate migration chain there.
3. Resolve migration conflicts and schema compatibility before any production change.
4. Split PR #2 into small slices: core generation job/outbox; worker lifecycle; quote and credit ledger; plan quotas; provider cost controls; payment orders/fulfillment; admin finance.
5. For each slice, add migration-upgrade tests from the live baseline, rollback/recovery notes, RLS/grant tests and concurrency/idempotency tests.
6. Integrate image generation first through the canonical signed quote → atomic reserve → outbox → durable worker → private asset → settlement flow. Then add video, music and speech as separate provider adapters.
7. Only after all tests and explicit release approval, plan a staged production rollout with backups and post-deploy verification.

## Safety boundary

This checkpoint used repository reads and read-only SQL inspection only. No table, function, policy, grant, Storage object, secret, wallet, payment, deployment or provider was changed or invoked. No PR was merged. This document is an audit artifact, not a migration instruction.
