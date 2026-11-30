# Migration provenance and profile privilege follow-up — 2026-11-30

## Additional read-only findings

### Current main-branch migration inventory

The recursive Git tree for `main` (commit `32a74906dcf02e7ee58c132481148c416cc8018c`) contains these Supabase migrations:

- 0001_initial_schema.sql
- 0002_storage_and_moderation.sql
- 0003_ai_usage_metering.sql
- 0004_assistant_chat_history.sql
- 0005_cloud_projects_and_storage.sql
- 0005_moderation_admin.sql
- 0006_notifications.sql
- 0007_direct_messages.sql
- 0008_user_blocks.sql
- 0009_user_profiles.sql
- 0010_unique_profile_display_names.sql
- 0011_allow_direct_message_notifications.sql

There are **two different files with the same migration prefix 0005**. This is a migration ordering/provenance defect that must be resolved in repository history before any clean replay. Do not rename or reorder these files on the production branch without determining whether either was applied and how the deployed environment was provisioned.

The live database has 19 public tables, including `characters`, `voice_profiles`, `studio_prompts`, `admin_audit_log`, `user_reports`, and `user_suspensions`. These are not all explained by the current main-branch migration list. The discrepancy confirms that main's migration directory is not a complete, reliable record of the live schema's creation history.

### Profile column privileges — positive security finding

The live column-level grants for `authenticated` show:

- SELECT is granted for profile columns including `role`.
- UPDATE is granted only for `avatar_url` and `display_name`.
- UPDATE is **not** granted for `role`, `email`, `id`, `created_at`, or `updated_at`.

Together with the self-row RLS policy, this is a positive safeguard against a normal authenticated client promoting itself by directly updating `profiles.role`. Admin/service-side role changes remain privileged operations and must continue to be audited.

### RLS posture clarification

All 19 public tables have RLS enabled. Four tables had no client policies in the live policy catalog: `admin_audit_log`, `ai_usage`, `kati_realtime_voice_usage`, and `user_suspensions`. This is fail-closed for ordinary client roles and is consistent with a backend-only design, subject to verifying backend service-role routes and grants.

## Required migration-recovery approach

1. Treat the current main migration directory as incomplete and containing duplicate numbering.
2. Reconcile the live schema object-by-object with all relevant historical branches/commits, not only main.
3. Identify whether the extra live tables were created by dashboard SQL, a historical unmerged branch, manual SQL, or a migration file no longer on main.
4. Build a new, explicit baseline snapshot only for a disposable clone after a full schema dump and review. Do not manufacture a production migration ledger entry.
5. Resolve duplicate 0005 naming in a reviewed repository-only change, preserving historical ordering and recording the rationale.
6. Validate the profile column grants remain least-privilege in all future migrations.

## Decision

The live database is ahead of and structurally different from the current main migration directory. Production migration replay is unsafe until provenance is reconstructed. The current client privilege boundary on `profiles.role` is correctly restricted and should be preserved.
