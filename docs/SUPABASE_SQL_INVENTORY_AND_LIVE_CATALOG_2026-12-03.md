# SQL Inventory and Live Catalog Snapshot — 2026-12-03

**Scope:** repository tree at `integration/canonical-studio-assembly` commit `657e82e0ede716e172b0de4266e2d9aee00588d2`, plus read-only catalog inspection of canonical Supabase project `kpfhliahuhdwskldilrl`. No mirror project was accessed.

## 1. Complete SQL file inventory at the inspected commit

### Migration scripts (12 files; 11 distinct numeric prefixes)

| Prefix | File | Purpose / observed risk |
|---|---|---|
| 0001 | `supabase/migrations/0001_initial_schema.sql` | Legacy schema draft: `studio_projects`, `studio_characters`, `studio_scenes`, `studio_media`; not the current canonical model. |
| 0002 | `supabase/migrations/0002_storage_and_moderation.sql` | Legacy Storage policies allow authenticated direct operations on both buckets, including `studio-exports`; sets media limit 250 MiB and PDF MIME. Unsafe to replay. |
| 0003 | `supabase/migrations/0003_ai_usage_metering.sql` | Creates `ai_usage`; source says manual SQL Editor. Its provider/model NOT NULL contract matches the live catalog observed in this snapshot. |
| 0004 | `supabase/migrations/0004_assistant_chat_history.sql` | Assistant conversation/message tables, authenticated grants and owner policies; manual SQL Editor. |
| 0005 | `supabase/migrations/0005_cloud_projects_and_storage.sql` | Canonical `projects` and private `studio-media` bucket at 100 MiB; manual incremental script. |
| 0005 | `supabase/migrations/0005_moderation_admin.sql` | Moderation reports, suspensions, audit log. **Duplicate prefix** with the cloud projects script; ordering is ambiguous. |
| 0006 | `supabase/migrations/0006_notifications.sql` | Private user notifications, server-managed writes. |
| 0007 | `supabase/migrations/0007_direct_messages.sql` | Private threads/messages; server-managed writes and participant read policies. |
| 0008 | `supabase/migrations/0008_user_blocks.sql` | User block list; service-role writes. |
| 0009 | `supabase/migrations/0009_user_profiles.sql` | Public/community profile projection; service-role writes. |
| 0010 | `supabase/migrations/0010_unique_profile_display_names.sql` | SECURITY DEFINER trigger enforcing normalized unique display names. |
| 0011 | `supabase/migrations/0011_allow_direct_message_notifications.sql` | Adds `direct_message` to notification type constraint. |

### Diagnostics and test fixtures (not deployable migrations)

- `supabase/diagnostics/inspect_cloud_storage.sql`
- `supabase/diagnostics/inspect_full_security_reconciliation.sql`
- `tests/creative_core_pg17_contract.sql`
- `tests/creative_core_pg17_fixture.sql`
- `tests/creative_core_pg17_stage2_contract.sql`
- `tests/creative_core_pg17_stage2_fixture.sql`
- `tests/creative_core_pg17_storage_contract.sql`
- `tests/creative_core_pg17_storage_fixture.sql`
- `tests/creative_core_pg17_trigger_contract.sql`
- `tests/creative_core_pg17_trigger_fixture.sql`

The fixtures are disposable PostgreSQL test assets. They are not production migrations and must not be copied into the live schema.

## 2. Live catalog counts (read-only query)

| Catalog object | Count |
|---|---:|
| Public base tables | 19 |
| Public columns | 151 |
| Public table constraints | 200 |
| Public indexes | 48 |
| Public RLS policies | 19 |
| Public table triggers | 3 |
| Public routines | 6 |

All 19 public base tables had RLS enabled. None had FORCE ROW LEVEL SECURITY enabled at the time of inspection.

### Live public table inventory

1. `admin_audit_log`
2. `ai_usage`
3. `assistant_conversations`
4. `assistant_messages`
5. `characters`
6. `conversation_threads`
7. `direct_messages`
8. `kati_realtime_voice_usage`
9. `media_assets`
10. `profiles`
11. `projects`
12. `scenes`
13. `studio_prompts`
14. `user_blocks`
15. `user_notifications`
16. `user_profiles`
17. `user_reports`
18. `user_suspensions`
19. `voice_profiles`

No legacy `studio_projects`, `studio_characters`, `studio_scenes`, or `studio_media` tables appeared in the live public catalog.

## 3. Important correction: live ai_usage provider/model nullability

The fresh live catalog query shows `public.ai_usage.provider` and `public.ai_usage.model` are both **NOT NULL**. This agrees with repository migration `0003_ai_usage_metering.sql`.

An earlier PR #106 note described these two live columns as nullable. That statement is superseded by this fresh catalog evidence and must be corrected before PR #106 is used as a basis for any migration. The remaining previously observed schema facts still require individual revalidation before DDL.

The current live `ai_usage` has no `cached_input_tokens` column. This snapshot does not authorize adding it.

## 4. Policy distribution observed

The 19 policies are not uniformly distributed:

- `profiles`: 3 policies (admin all, self/admin select, self update).
- `projects`: 2 policies, both permissive owner-scoped ALL policies with equivalent owner predicates.
- `assistant_conversations`, `assistant_messages`, `characters`, `conversation_threads`, `direct_messages`, `media_assets`, `scenes`, `studio_prompts`, `user_blocks`, `user_notifications`, `user_profiles`, and `user_reports`: 1 policy each.
- `admin_audit_log`, `ai_usage`, `kati_realtime_voice_usage`, `user_suspensions`, and `voice_profiles`: no policy was returned in the catalog snapshot.

RLS enabled with no policy means ordinary client roles are denied by default, subject to grants and any privileged server path. It does not mean the table is inaccessible to service_role or table owner. The two equivalent `projects` policies are redundant and should be reviewed, not automatically removed.

## 5. Live trigger and routine inventory

Public table triggers:
- `assistant_messages.assistant_message_updates_conversation` — AFTER INSERT.
- `user_profiles.user_profiles_unique_display_name` — BEFORE INSERT.
- `user_profiles.user_profiles_unique_display_name` — BEFORE UPDATE.

Public routines observed:
- `consume_kati_realtime_session` — SECURITY DEFINER.
- `enforce_unique_user_profile_display_name` — SECURITY DEFINER.
- `handle_new_user` — SECURITY DEFINER.
- `is_admin` — SECURITY DEFINER.
- `rls_auto_enable` — SECURITY DEFINER event-trigger routine.
- `touch_assistant_conversation_updated_at` — SECURITY INVOKER.

The catalog query did not inspect routine bodies, owner roles, full EXECUTE grants, event-trigger bindings, or Storage catalog in this run. Those remain separate verification tasks; do not infer safety from routine names alone.

## 6. Migration history decision

The repository contains 12 numbered migration files but only 11 unique prefixes, and at least two early scripts explicitly describe manual SQL Editor application. Live catalog state includes later canonical objects not represented by the early migration set. The Supabase migration ledger was previously not found through the project's migration-list interface or the inspected `supabase_migrations.schema_migrations` relation.

Therefore:
- Do not replay any existing SQL file against production.
- Do not create a guessed migration ledger or stamp old files as applied.
- Do not renumber or rewrite historical scripts in place.
- Do not assume the repository's 0005 duplicate can be resolved by filename ordering.
- Do not apply a new financial ledger migration yet.

## 7. Next exact work items

1. Correct PR #106's provider/model nullability statement using this fresh live evidence.
2. Capture the missing grant details, Storage bucket/object policies, routine definitions and EXECUTE grants with bounded read-only catalog queries.
3. Compare each live object against all 12 numbered SQL scripts and document objects absent from source migration history.
4. Build a disposable PG17 baseline fixture from the verified live catalog (not from 0001), with assertions for RLS, grants, policies, constraints, indexes and triggers.
5. Only after review, select a forward-only migration lineage and add a new versioned migration. Production execution remains separately gated.

## Safety record

This work used SELECT/catalog inspection only against the canonical Supabase project. No row contents, secrets, JWTs, or provider credentials were requested. No SQL migration, grant, RLS policy, Storage setting, trigger, function, environment variable, deployment, or production data was changed.
