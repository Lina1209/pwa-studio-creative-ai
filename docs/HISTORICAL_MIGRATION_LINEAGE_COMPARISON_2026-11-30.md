# Historical migration lineage comparison — 2026-11-30

## Scope and safety

Read-only comparison of migration directory contents on `main`, `integration/clean-review` (PR #2), and `feature/studio-generators-foundation`, plus the live PWA Studio Supabase schema. No production SQL, data, Storage, RLS, secrets, or deployment changes were made.

## Confirmed branch divergence

The three branches do not share one consistent migration history.

### main

The current main branch has 12 migration files:

- 0001–0004 initial/profile, storage, usage, assistant history
- two separate files both numbered 0005: cloud projects/storage and moderation/admin
- 0006 notifications
- 0007 direct messages
- 0008 user blocks
- 0009 user profiles
- 0010 unique display names
- 0011 direct-message notification support

### integration/clean-review (PR #2)

The PR #2 branch has **98 migration files**, numbered 0001 through 0098. Its early history diverges from main:

- 0001 creates legacy `studio_projects`, `studio_characters`, `studio_scenes`, and `studio_media`.
- 0002 is a private-storage foundation and explicitly says it does not create moderation tables.
- 0005 creates `public.projects` and storage policies.
- 0006–0008 are assistant timestamp, project-owner integrity, and child-owner integrity changes.
- 0009 introduces durable generation jobs and transactional outbox.
- 0018 introduces credit wallet/holds/append-only ledger schema.
- 0020 adds atomic credited generation admission.
- Later migrations extend pricing quotes, provider cost/budget reservations, plan quotas, payment orders/fulfillment, cancellation, privacy, support, and creator/community features.

Importantly, migration 0008 explicitly says it is a manual migration and has not been applied to production. The branch is therefore not a single automatically replayable sequence even on its own terms.

### feature/studio-generators-foundation

This branch has 17 migration files. It follows the main-style early lineage, but numbers moderation/admin as 0012 and adds generator-specific schema from 0013 onward. It is not compatible with PR #2's generation-job contract without deliberate adaptation.

## Direct incompatibility: same prefix, different schema meaning

The file `0001_initial_schema.sql` in PR #2 creates a legacy schema centered on `studio_projects`, `studio_characters`, `studio_scenes`, and `studio_media`. Main and the generator branch have a different 0001 lineage, and the live database currently has the newer `projects`, `characters`, `scenes`, and `media_assets` family.

Therefore, migration numbers are not globally unique identifiers across branches. A migration number from PR #2 must never be interpreted as proof that the same-numbered main migration was applied.

## Live compatibility checkpoints

The live database has:

- `public.projects` with UUID `id` and UUID `owner_id`, satisfying two explicit PR #2 migration 0009 preconditions.
- Existing `assistant_conversations` and `assistant_messages`, but their exact composite constraints must be checked before migration 0008 can be considered.
- Existing `media_assets` with a legacy required `file_name` column; the generator branch's media schema cannot simply replace it.
- No `generation_jobs`, `outbox_events`, `credit_wallets`, `credit_holds`, `credit_ledger`, `generation_pricing_quotes`, `payment_orders`, or `payment_fulfillments`.

The fact that PR #2 migration 0009 checks only the project table shape is not sufficient to prove the full migration sequence safe. Migration 0008 has cross-owner preflight checks and adds composite foreign keys; every later migration has additional dependencies and assumptions.

## Safe integration decision

1. Treat PR #2 and generator branch as two distinct historical schema lineages.
2. Do not apply either branch's entire migration directory to the live database.
3. Do not infer applied migrations from numeric prefixes or current table names.
4. Preserve PR #2's stronger canonical generation/finance design as the preferred architecture, but port it through a new, explicitly reconciled migration plan.
5. Keep generator-specific `generation_jobs` schema and synchronous provider routes out of the canonical PR #2 integration.
6. Build a disposable PostgreSQL 17 clone from a full structural dump of the live database, including extensions, tables, constraints, indexes, triggers, functions, grants, RLS policies, and Storage policies.
7. Establish a reviewed baseline for the clone and replay only the proposed incremental migration set there. Validate all SQL and concurrency/security tests before proposing any production change.

## Next audit actions

- Capture full live constraints, indexes, triggers, functions, grants, and Storage policies.
- Compare the PR #2 migrations 0008–0025 against those live objects and test their order/dependencies.
- Review the remaining finance/payment/plan migrations for assumptions and security-definer execution grants.
- Prepare a disposable-clone validation manifest; do not manufacture or backfill a production migration ledger.

## Decision

The migration history is **branch-divergent**, not merely missing a ledger. PR #2's migration 0001–0008 lineage differs from main, while the generator branch has a third numbering/schema variant. A new reconciled migration path is required; production replay remains blocked.
