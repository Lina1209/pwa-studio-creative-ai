# Live Supabase migration provenance — evidence update (2026-11-30)

## Scope and confidence

Read-only comparison of the selected PWA Studio Supabase project's live public tables and triggers against the SQL migrations present on GitHub `main`. This is not a claim that the live database was created by replaying the current migration directory. The project has no discoverable canonical migration ledger in the inspected schema, and the repository contains a duplicate `0005` prefix. Therefore provenance below is classified as **strong schema match**, **partial/ambiguous match**, or **unattributed**.

No production SQL, policies, grants, Storage objects, secrets, or deployments were changed.

## Confirmed strong schema matches

| Live object | Main migration | Evidence |
|---|---|---|
| `ai_usage` | `0003_ai_usage_metering.sql` | Identity PK, unique request_id, user FK, endpoint/provider/model/token/cost fields and indexes align. RLS is enabled and no client policy was found, matching the intended backend-only telemetry design. |
| `assistant_conversations`, `assistant_messages` | `0004_assistant_chat_history.sql` | Both tables and their ownership/message relationships align. Live trigger `assistant_message_updates_conversation` invokes `touch_assistant_conversation_updated_at()`, exactly as defined in the migration. |
| `projects` | `0005_cloud_projects_and_storage.sql` | UUID id/owner_id and core project fields align. Live database has two permissive owner-scoped ALL policies with equivalent ownership intent; the migration file defines one named policy. This indicates drift/reapplication/history ambiguity, not an observed public-access bypass. |
| `user_reports`, `user_suspensions`, `admin_audit_log` | `0005_moderation_admin.sql` | Table structure and server-managed/append-only intent align; comments on live suspension and audit tables match migration comments. |
| `user_notifications` | `0006_notifications.sql` + `0011_allow_direct_message_notifications.sql` | Notification table is present; live type constraint includes `direct_message`, which is the explicit extension in 0011. |
| `conversation_threads`, `direct_messages` | `0007_direct_messages.sql` | Names, participant/message structure, constraints and server-managed writes align; live comments match migration intent. |
| `user_blocks` | `0008_user_blocks.sql` | Table and creator-scoped read / server-managed write design align. |
| `user_profiles` | `0009_user_profiles.sql` + `0010_unique_profile_display_names.sql` | Community profile structure aligns; live trigger `user_profiles_unique_display_name` calls `enforce_unique_user_profile_display_name()`, matching migration 0010. |

## Unattributed live tables

The following live tables were not defined by the inspected `main` migration set (0001–0011):

- `characters`
- `kati_realtime_voice_usage`
- `media_assets`
- `scenes`
- `studio_prompts`
- `voice_profiles`

These may have been introduced by earlier dashboard SQL, a previous branch/PR, or manual project setup. The current evidence does **not** establish which. Do not invent migration history or create fake rows in a migration ledger. Before any schema migration is applied, locate the original SQL/PR or reconstruct a reviewed baseline from live constraints, indexes, grants, policies and column definitions.

## Important naming/history discrepancy

Main contains both `0005_cloud_projects_and_storage.sql` and `0005_moderation_admin.sql`. This makes a simple ordered replay ambiguous and may break tools that assume unique version numbers. Do not rename or renumber already-applied files casually: first establish the live deployment history and the migration runner's actual version records. The inspected database did not expose the expected `supabase_migrations.schema_migrations` relation, so the migration ledger location/state remains unverified.

Migration `0001_initial_schema.sql` defines legacy tables `studio_projects`, `studio_characters`, `studio_scenes`, and `studio_media`; these names do not appear in the current live public-table inventory. The live canonical equivalents appear to be `projects`, `characters`, `scenes`, and `media_assets`. This is a material schema lineage break: do not replay 0001 against production or assume the legacy tables are still the active data contract.

## Security and compatibility observations retained

- All 19 inspected live public tables have RLS enabled.
- Four tables without client policies are `admin_audit_log`, `ai_usage`, `kati_realtime_voice_usage`, and `user_suspensions`; treat them as backend-only until grants and every backend route are verified.
- The live `profiles` table grants authenticated UPDATE only on `avatar_url` and `display_name`; authenticated users cannot directly update `role`. Preserve this column-level privilege boundary.
- Live `media_assets.file_name` is NOT NULL and has no default. Candidate generator services that omit it will fail against the current live schema. PR #54 adds legacy field mapping for candidate generator inserts, but it remains unmerged and does not itself establish production readiness.
- Private Storage export access remains server-mediated; do not widen client access to `studio-exports` as a shortcut.

## Required next steps before schema rollout

1. Obtain a sanitized schema-only dump from the selected project (no user rows, secrets, signed URLs, or object contents).
2. Collect all live table columns, defaults, constraints, indexes, triggers, functions, grants and RLS policies into a versioned baseline.
3. Search historical PR branches and deployment notes for the six unattributed tables; attach exact source commits when proven.
4. Resolve the duplicate `0005` migration numbering through a documented baseline/adoption plan, not a blind rename or replay.
5. Create an isolated PostgreSQL 17.12/Supabase-compatible test project; replay the proposed sequence there and compare resulting schema against the sanitized live baseline.
6. Only after the diff is reviewed, produce a staged, reversible production migration plan with backups and explicit approval.

## Decision

**No production migration is safe to apply yet.** The current evidence is sufficient to map eight core table groups to main migrations, but not to establish complete schema provenance or a trustworthy migration ledger. Keep generator rollout and billing activation gated until this is resolved.
