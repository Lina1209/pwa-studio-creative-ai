# Live Supabase schema and RLS reconciliation — 2026-11-30

## Scope

Read-only inventory of the selected PWA Studio Supabase project. No DDL, data writes, policy changes, Storage changes, credentials, or deployment actions were performed.

## Live public schema inventory

The project currently exposes 19 public tables:

- `admin_audit_log`
- `ai_usage`
- `assistant_conversations`
- `assistant_messages`
- `characters`
- `conversation_threads`
- `direct_messages`
- `kati_realtime_voice_usage`
- `media_assets`
- `profiles`
- `projects`
- `scenes`
- `studio_prompts`
- `user_blocks`
- `user_notifications`
- `user_profiles`
- `user_reports`
- `user_suspensions`
- `voice_profiles`

All 19 tables have row-level security enabled. None of the inspected tables has FORCE ROW LEVEL SECURITY enabled. This is not automatically a defect: trusted service-role/backend access may intentionally bypass RLS. It does mean backend credentials and server routes remain critical trust boundaries.

The live database is PostgreSQL 17.12. The expected `supabase_migrations.schema_migrations` relation was not found. A scan of `supabase_migrations` and `_supabase` for migration/version relations did not establish an alternate migration ledger.

## RLS findings

### Owner-scoped policies observed

- `projects`: two permissive ALL policies both restrict access to `auth.uid() = owner_id`. They are logically redundant and should be consolidated only after confirming migration provenance and testing.
- `media_assets`: owner-scoped ALL policy.
- `characters`, `scenes`, `studio_prompts`, `voice_profiles`: owner-scoped policies exist.
- `assistant_conversations`: authenticated user can manage rows where `user_id = auth.uid()`.
- `assistant_messages`: owner check plus parent conversation ownership check.
- `profiles`: self/admin SELECT; self UPDATE; admin ALL.
- `user_profiles`: SELECT only for public directory-visible profiles or own profile.
- `user_reports`: authenticated users may insert reports for themselves and read their own reports.
- `user_notifications`: authenticated users may read their own notifications.
- `conversation_threads` and `direct_messages`: participant-scoped SELECT.
- `user_blocks`: creator-scoped SELECT.

### RLS enabled, but no policies returned

The following tables had RLS enabled but no policies in `pg_policies`:

- `admin_audit_log`
- `ai_usage`
- `kati_realtime_voice_usage`
- `user_suspensions`

This currently behaves as deny-by-default for ordinary authenticated/anon clients. It may be intentional if access is exclusively through trusted backend/service-role operations. Verify every required server route and least-privilege grant before changing anything. Do not add broad client policies to make a UI work.

### Important profile update boundary

The current `profiles_update` policy allows an authenticated user to UPDATE their own profile row. The policy predicate checks row identity but does not by itself restrict which columns can be changed. Confirm table grants and backend/API validation prevent self-promotion of `role` or modification of privileged fields. Do not infer that RLS alone prevents role escalation.

### Duplicate project policies

The two project ALL policies are both permissive and have equivalent owner predicates. Because permissive policies are OR-combined, they currently grant no more than either policy individually, but duplicate policy definitions create migration drift and maintenance risk. Reconcile the source migrations first; do not drop one directly in production.

## Migration-history and release implications

- The live schema has 19 public tables and a number of application-specific structures that do not match a clean assumption that all migrations from PR #2 are absent or present as a simple contiguous sequence.
- No reliable migration ledger was found in the expected Supabase migration schema.
- Therefore the repository migration filenames cannot be used as proof of what was applied to this live database.
- Reconstruct provenance using repository history, schema snapshots, constraints/indexes/functions/policies, Supabase project migration metadata if available, and a disposable PostgreSQL 17 clone.
- Do not insert fabricated rows into a migration ledger. Do not replay all migrations against production. Do not manually remove apparently duplicate policies before proving their origin and dependencies.

## Next safe work

1. Compare every live table's columns, constraints, indexes, triggers, functions and policies against migration definitions on the selected candidate branch.
2. Identify the exact migration files that explain each live object, including legacy/renamed schemas and branch divergence.
3. Build a sanitized disposable PostgreSQL 17 clone of the live schema and data-free structural objects.
4. Replay only a reconstructed, reviewed migration path in that clone; run all migration SQL and adversarial RLS tests.
5. Review profile column-level grants and admin role derivation before any candidate finance or community features are enabled.

## Decision

The current RLS posture is broadly owner-scoped for user-facing data, but there are specific audit items: no-policy service-only tables, duplicate project policies, and the need to verify column-level protection of `profiles.role`. The absence of migration provenance remains the primary blocker to safe production schema evolution.
