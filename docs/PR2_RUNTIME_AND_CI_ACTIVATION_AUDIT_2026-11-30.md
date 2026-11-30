# PR #2: runtime, migration and CI activation audit — 2026-11-30

## Scope and safety

Read-only review of the live PWA Studio Supabase project and the GitHub candidate branch `integration/clean-review` (PR #2). No production database, Storage, RLS, secrets, Render deployment, payment provider, or AI provider was changed or called.

## Live database facts

Observed in the selected PWA Studio Supabase project:

- PostgreSQL server version: **17.12**.
- `public.projects` exists; `id` and `owner_id` are UUID, and the table includes the expected owner and project fields.
- `supabase_migrations.schema_migrations` is absent.
- None of these candidate finance/generation tables exists in `public`: `generation_jobs`, `outbox_events`, `credit_wallets`, `credit_holds`, `credit_ledger`, `generation_pricing_quotes`, `payment_orders`, `payment_fulfillments`, `pricing_catalog_drafts`, `plan_catalog_drafts`.
- No public functions matching generation, credit, quote, outbox, or payment were found.

PostgreSQL 17 satisfies the PostgreSQL 15 minimum explicitly required by candidate migration 0009. This is only one prerequisite; it does **not** establish that the full migration chain is safe to apply.

## Candidate PR #2 facts

- PR #2 is open, draft, and not mergeable at the time of review.
- Current GitHub PR metadata and the paginated changed-file listing report **273 changed files**. The PR description says 161; this discrepancy must be corrected before review/merge.
- The branch contains migrations through `0098`, including durable jobs/outbox, provider journal, credit ledger/holds, signed pricing quote persistence, payment orders/fulfillment, plan quotas, finance authorization, support, privacy, and creator/community features.
- Candidate migration 0009 checks that `projects` exists with UUID identifiers and PostgreSQL >=15; the live project passes these specific checks.
- Candidate migration 0018 creates wallets, holds, and an append-only ledger with client mutation revoked; subsequent RPC migrations implement lifecycle operations.
- Candidate migration 0020 creates job + outbox + hold + reserve ledger in one transaction. This is candidate code only, not live functionality.
- Candidate PR description says an earlier quality workflow passed, but workflow run 45081015951 is associated with **PR #1**, not PR #2. The current PR #2 head SHA has no reported combined status checks in the inspected status endpoint. PR #2 therefore needs its own fresh CI run and must not be described as having passed based on that older run.

## Runtime readiness gaps

- The candidate FastAPI app has a signed pricing-quote preview route. The catalog is intentionally empty by default and quote creation fails closed unless a server-owned catalog and signing secret are configured.
- The app's health metadata explicitly reports image generation unavailable when no provider is registered.
- Image generation routes fail closed unless generation flags, worker readiness, provider/model configuration, and a valid server-issued quote are present.
- The durable worker contract currently handles **image jobs only**. No real image provider is registered by default; real provider idempotency, lookup, billing evidence, and result-retention guarantees remain unproven.
- Video/audio/speech job API contracts exist in the candidate, but they are not proof of real provider worker implementations for those modalities.
- Payment provider registry is assembled from trusted server code, but no concrete provider adapter is registered by default. Payment fulfillment worker code is explicitly dormant and is not registered as a FastAPI startup task or public route. Browser redirects are not payment evidence.
- The payment order service itself says no public route calls it yet. Therefore no user-facing payment/checkout capability is activated by this candidate.

## Integration and migration recommendation

1. Do not merge PR #2 as one 273-file change and do not apply its migration chain to production.
2. Reconstruct the live schema's migration provenance from repository history, Supabase project metadata, and object-by-object schema comparison. Do not invent a baseline migration number when the migration ledger is absent.
3. Build a disposable PostgreSQL 17 database from the exact current live schema snapshot (sanitized; no user data), then replay the proposed migrations in order and run every SQL migration/concurrency test.
4. Split PR #2 into reviewable, independently testable slices. Keep privacy/security and schema prerequisites separate from runtime activation.
5. Before enabling image generation, finish a real provider adapter, provider idempotency/lookup recovery contract, private Storage verification, cost-evidence contract, durable dispatcher/worker deployment, health checks, and two-account authorization tests.
6. Keep video, music, speech, payment collection, paid generation, credit mutation, and plan activation disabled until each has its own complete worker/provider/fulfillment and recovery tests.
7. Only after the migration chain is validated against the disposable clone should a production migration plan be proposed. Production application requires a separate explicit approval.

## Decision

**PR #2 is a valuable candidate foundation, not a production-ready release.** The live project has the right PostgreSQL major version and the prerequisite projects table shape, but none of the candidate finance/generation schema is present. The absence of migration history, the 273-file scope, missing PR #2 CI evidence, and dormant provider/payment runtimes are release blockers.
