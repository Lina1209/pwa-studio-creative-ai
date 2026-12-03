# Supabase Migration Baseline Reconciliation

**Status:** read-only reconciliation report; no database or Storage changes were made.  
**Target:** canonical Supabase project `PWA Studio Cr AI` (`kpfhliahuhdwskldilrl`) only.  
**Repository baseline:** `integration/canonical-studio-assembly` at `657e82e0ede716e172b0de4266e2d9aee00588d2`.

## Executive decision

**Do not replay the repository migration directory against the live project, and do not create the next numbered production migration yet.**

The repository's SQL files are a mixture of an early legacy schema draft, manually applied incremental changes, and later canonical schema work. The live project has no confirmed Supabase migration ledger: the prior read-only inspection found neither `supabase_migrations.schema_migrations` nor rows returned by the Supabase migration-list operation. The repository inventory contains 12 SQL files but only 11 distinct numeric prefixes because a prefix is duplicated. Therefore file order is not a reliable record of what has run.

The safe next step is to construct a verified baseline from the live catalog and source-control history, then establish a single migration lineage. This report does not attempt to repair the ledger by guessing.

## Evidence from repository SQL

The following source files were inspected:

- `supabase/migrations/0001_initial_schema.sql`
- `supabase/migrations/0002_storage_and_moderation.sql`
- `supabase/migrations/0003_ai_usage_metering.sql`
- `supabase/migrations/0004_assistant_chat_history.sql`
- `supabase/migrations/0005_cloud_projects_and_storage.sql`

### 1. 0001 is a legacy schema, not the live baseline

The initial draft creates `studio_projects`, `studio_characters`, `studio_scenes`, and `studio_media`. The current live application schema instead uses canonical tables such as `projects`, `scenes`, `characters`, and `media_assets`.

The old tables and column names must not be recreated or treated as aliases for the canonical tables. In particular, the old `user_id` ownership model and the current `owner_id` model are not interchangeable without an explicit data and policy mapping.

### 2. 0002 conflicts with the current Storage boundary

The old migration gives authenticated users direct object policies for both `studio-media` and `studio-exports`. The current verified configuration keeps both buckets private, but `studio-exports` has no direct user Storage policies and is intended to remain server-only.

The old migration also sets `studio-media` to 250 MiB and includes PDF, whereas the live bucket is 100 MiB with a different MIME allowlist. Replaying 0002 could widen direct access and overwrite bucket configuration. It must never be replayed as a repair.

### 3. 0003 does not fully describe the live AI usage contract

The SQL draft defines `provider` and `model` as NOT NULL. The inspected live `public.ai_usage` schema allows both to be NULL and contains the established request/user/endpoint/token/cost fields, unique request ID, nonnegative checks, and backend-only service-role insertion.

The live table currently has no `cached_input_tokens` column. PR #106 documents a proposed nullable field with a check constraint; it is not an applied migration. Do not add a default of zero: NULL means unknown and zero means verified zero.

### 4. 0004 is a manual incremental script, not evidence of a tracked migration

The script creates assistant conversation/message tables, grants authenticated CRUD, and adds owner policies and a trigger. Its header says to apply it in SQL Editor. Its presence in Git does not prove that it was applied through Supabase's migration mechanism or that the current live definitions match it exactly.

### 5. 0005 is another manual/incremental script

The script creates canonical `public.projects`, sets up the private `studio-media` bucket at 100 MiB, and creates owner-folder policies for that bucket. It does not create the full current `media_assets` model. The project table and bucket were previously verified live, but that is not equivalent to a complete, tracked migration history.

## Live schema facts already verified read-only

- 19 public tables were observed with RLS enabled.
- Canonical application tables include `projects`, `scenes`, `characters`, and `media_assets`; the old `studio_projects`, `studio_scenes`, and `studio_media` tables are not the canonical application model.
- `public.ai_usage` has 12 columns and backend-only write access; the exact observed schema is recorded in PR #106.
- `studio-media` is private with a 100 MiB limit and an image/audio/video MIME allowlist.
- `studio-exports` is private with a 1 GiB limit and no direct authenticated Storage policies.
- The live schema has evolved beyond the five inspected scripts. Some live columns and relationships are not represented by the early scripts.
- No reliable migration ledger was found in the target project.

These are catalog/configuration observations, not a claim that every application workflow has been production-tested.

## Why no automatic baseline stamp

Inserting guessed rows into a migration ledger, fabricating a baseline migration, or marking old scripts as applied would create false provenance. It could cause future deploys to skip required changes or replay destructive/incompatible SQL.

Likewise, using `CREATE TABLE IF NOT EXISTS` is not a reconciliation strategy: it does not align columns, constraints, indexes, grants, policies, triggers, or ownership semantics on an existing table.

## Recommended reconciliation procedure

### Phase A — freeze and inventory

1. Keep production schema changes paused.
2. Record the exact canonical project ref and current repository commit.
3. Inventory every SQL file by full path, numeric prefix, SHA-256, and referenced object names.
4. Identify duplicate prefixes and determine whether any files are superseded, manually applied, or historical.
5. Preserve the original scripts unchanged for audit history.

### Phase B — capture the live baseline

Using read-only catalog queries against the canonical project, export definitions for:

- tables, columns, defaults, generated/identity properties;
- primary, unique, foreign-key, and check constraints;
- indexes and index predicates;
- RLS enablement, policies, and table privileges;
- functions, owners, SECURITY DEFINER/INVOKER, search paths, and EXECUTE grants;
- triggers and event triggers;
- Storage buckets, limits, MIME allowlists, and object policies;
- extensions and relevant schema-level privileges.

Do not export row contents or secrets. Compare normalized catalog definitions with the repository scripts and later application migrations.

### Phase C — create a disposable baseline

1. Build a disposable PostgreSQL/Supabase-compatible test environment from the captured schema, not from the legacy 0001 script.
2. Re-run the existing focused tests for owner isolation, assistant history, private media, admin authorization, AI usage, and quota contracts.
3. Add schema-diff assertions for the objects that matter to the application.
4. Verify that the old 0002 policy set cannot accidentally be reintroduced.
5. Keep synthetic PostgreSQL evidence clearly separated from real Supabase Auth/Storage evidence.

### Phase D — establish a forward-only migration lineage

Only after review:

1. Choose and document one migration source of truth.
2. Preserve legacy scripts as historical artifacts; do not renumber them in place.
3. Create a baseline/reconciliation migration through the supported Supabase CLI workflow once the local baseline and CLI version are known.
4. Make subsequent migrations additive and forward-only, with explicit object ownership, constraints, indexes, RLS, grants, and rollback/forward-recovery notes.
5. For each new table in `public`, explicitly decide whether it should be exposed through the Data API. New public tables are no longer automatically exposed by default; do not grant `anon` or `authenticated` unless a client-facing API is intended.
6. Keep internal accounting, reservations, price snapshots, and worker/outbox tables service-only or in a non-exposed schema unless a documented use case requires otherwise.
7. Apply to production only after a separate explicit approval and a tested backup/recovery plan.

## Proposed next migrations — not yet authorized or numbered

The following are candidates only, and must wait for baseline reconciliation:

1. `ai_usage.cached_input_tokens` — nullable integer, NULL for unknown, nonnegative, no default; require `input_tokens` known and cached count not greater than input.
2. Provider/modality usage ledger — normalized usage components and immutable price snapshots, as designed in PR #107. Avoid duplicating the existing `ai_usage` table until a compatibility/retention plan is approved.
3. Atomic quota reservation and settlement — only after the contract in PR #101/#102 is connected to a real, permission-scoped Supabase persistence adapter and recovery process.
4. Media deletion lifecycle — do not activate the prototype rejected by PR #99; its source-of-truth and storage adapter gaps remain unresolved.

## Supabase platform compatibility note

Supabase's official changelog says new tables in `public` are no longer automatically exposed through the Data and GraphQL APIs; this became enforced across existing projects on 2026-10-30. Table exposure is distinct from RLS. Internal service-only tables should not receive client grants merely to make them visible. See the official changelog entry:
https://supabase.com/changelog/45329-breaking-change-tables-not-exposed-to-data-and-graphql-api-automatically

The current December 2026 changelog also notes that Supabase CLI v3 is local-first and confirms hosted changes, and that new `supabase init` projects use `config.jsonc`. Before creating a migration, inspect the installed CLI version and its `--help`; do not assume v2 command behavior on v3.

## Explicit non-actions

This reconciliation work did **not**:

- execute SQL against Supabase;
- create or modify tables, columns, constraints, indexes, grants, policies, functions, or triggers;
- alter Storage buckets or object policies;
- create or stamp migration-ledger rows;
- change secrets, provider configuration, Render, or production deployment;
- enable AI admission, quotas, token billing, or media deletion.

**Decision:** baseline reconciliation is the blocker before the next financial-ledger migration. The safest immediate deliverable is a verified, reviewable schema snapshot and diff in a disposable environment; only then should a numbered migration be created.
