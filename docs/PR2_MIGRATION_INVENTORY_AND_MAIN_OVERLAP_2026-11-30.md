# PR #2 migration inventory and overlap with current main
Date: 2026-11-30

## Executive finding

PR #2 must NOT be rebased or cherry-picked as a whole. The migration numbering collides directly with migrations already present on current `main`, and the branch is substantially behind current main.

The most important collision is not theoretical:
- PR #2 uses `0009_generation_jobs_and_outbox.sql`.
- Current main uses `0009_user_profiles.sql`.
- PR #2 uses `0010_create_generation_job_rpc.sql`.
- Current main uses `0010_unique_profile_display_names.sql`.
- PR #2 uses `0011_link_generation_jobs_to_movie_scenes.sql`.
- Current main uses `0011_allow_direct_message_notifications.sql`.

The same issue begins earlier:
- PR #2 modifies `0005_cloud_projects_and_storage.sql`; current main has a different `0005_moderation_admin.sql`.
- PR #2 modifies `0002_storage_and_moderation.sql`; this needs a three-way review against current main, not blind replacement.

## Branch comparison

GitHub compare of `main` against `integration/clean-review` reports:
- status: `diverged`
- PR #2 branch: 719 commits ahead of the merge base
- current main: 163 commits ahead of the same merge base
- merge base: `6bb6eb91152ff14045e4d82d928cf073dfe0ad97`
- PR #2 head: `5fed507113b953574bab7e2d53c39dacc8791c4c`
- current main comparison base: `32a74906dcf02e7ee58c132481148c416cc8018c`

GitHub PR metadata reports PR #2 as open/draft and `mergeable=false` / dirty. This is consistent with the divergence and migration conflicts.

## Current main files changed since the common base

The 163-commit mainline added or changed, among other things:
- `app.js`, `index.html`, `styles.css`, `sw.js`
- `backend/app/main.py`, `backend/app/core/config.py`, `backend/app/schemas.py`, `backend/app/services/auth.py`
- new backend services for messaging, moderation, notifications and profiles
- new Kati workflow
- new Supabase migrations `0005` through `0011` with the current meanings listed below.

These are overlap-sensitive files. PR #2's large edits to app.js, main.py, schemas.py, auth.py and other shared files must be ported as focused changes against current main, never copied wholesale.

## Migration inventory: PR #2 branch

The PR #2 changed-file list contains the following migration files (95 paths total, including the modified 0002 and 0005 files):

- `0002_storage_and_moderation.sql` — modified
- `0005_cloud_projects_and_storage.sql` — modified
- `0006_assistant_conversation_updated_at.sql`
- `0007_enforce_project_owner_integrity.sql`
- `0008_enforce_child_owner_integrity.sql`
- `0009_generation_jobs_and_outbox.sql`
- `0010_create_generation_job_rpc.sql`
- `0011_link_generation_jobs_to_movie_scenes.sql`
- `0012_create_scene_generation_job_rpc.sql`
- `0013_generation_job_worker_lifecycle.sql`
- `0014_outbox_delivery_lifecycle.sql`
- `0015_generation_job_terminal_failure.sql`
- `0016_harden_generation_job_idempotency.sql`
- `0017_generation_provider_operation_journal.sql`
- `0018_credit_ledger_schema.sql`
- `0019_credit_hold_lifecycle.sql`
- `0020_atomic_credited_generation.sql`
- `0021_persist_pricing_quotes.sql`
- `0022_generation_provider_cost_events.sql`
- `0023_release_credits_on_terminal_worker_states.sql`
- `0024_generation_result_sha256.sql`
- `0025_provider_cost_budget_admission.sql`
- `0026_global_provider_budget_reservations.sql`
- `0027_site_visit_analytics.sql`
- `0028_site_visit_admin_analytics.sql`
- `0029_ai_request_admission.sql`
- `0030_credit_wallet_snapshot.sql`
- `0031_credit_lots_and_allocations.sql`
- `0032_lot_aware_credit_lifecycle.sql`
- `0033_entitlement_policy_and_wallet_reconciliation.sql`
- `0034_paginated_wallet_reconciliation.sql`
- `0035_admin_audit_journal.sql`
- `0036_admin_audit_keyset_pagination.sql`
- `0037_finance_authorization_registry.sql`
- `0038_finance_role_registry_rpcs.sql`
- `0039_finance_role_self_assignment_guard.sql`
- `0040_finance_role_duplicate_grant_guard.sql`
- `0041_require_scoped_expiring_finance_roles.sql`
- `0042_finance_operation_request_storage.sql`
- `0043_finance_operation_request_rpcs.sql`
- `0044_finance_operation_request_queue.sql`
- `0045_finance_operation_request_event_read.sql`
- `0046_admin_credit_ledger_read.sql`
- `0047_movie_ai_endpoint_admission.sql`
- `0048_align_ai_admission_rpc_endpoints.sql`
- `0049_ai_daily_admission_limits.sql`
- `0050_sync_ai_provider_cost_reservations.sql`
- `0051_admin_ai_budget_controls.sql`
- `0052_payment_order_foundation.sql`
- `0053_payment_order_rpcs.sql`
- `0054_admin_audit_stable_cursor.sql`
- `0055_private_support_inbox.sql`
- `0056_pricing_catalog_drafts.sql`
- `0057_plan_catalog_drafts.sql`
- `0058_seed_inactive_free_entitlement.sql`
- `0059_ai_monthly_admission_limits.sql`
- `0060_plan_approval_and_assignment_foundation.sql`
- `0061_plan_approval_assignment_rpcs.sql`
- `0062_plan_approval_audit_atomicity.sql`
- `0063_pending_assignment_audit_and_idempotency.sql`
- `0064_atomic_plan_quota_reservations.sql`
- `0065_plan_quota_window_semantics.sql`
- `0066_plan_quota_rpc_only_privileges.sql`
- `0067_atomic_plan_credited_generation.sql`
- `0068_resolve_plan_quotas_with_job_lifecycle.sql`
- `0069_enforce_generation_job_and_video_plan_limits.sql`
- `0070_private_character_reference_storage.sql`
- `0071_character_visual_asset_metadata.sql`
- `0072_payment_fulfillment_outbox.sql`
- `0073_payment_order_merchant_reference_idempotency.sql`
- `0074_payment_fulfillment_execution_state.sql`
- `0075_payment_fulfillment_worker_leases.sql`
- `0076_payment_fulfillment_lease_hardening.sql`
- `0077_payment_purchase_snapshots.sql`
- `0078_atomic_payment_fulfillment.sql`
- `0079_payment_provider_event_replay_hardening.sql`
- `0080_admin_audit_resource_allowlist_alignment.sql`
- `0081_admin_support_mutation_audit_actions.sql`
- `0082_admin_finance_role_audit_actions.sql`
- `0083_finance_and_catalog_admin_audit_actions.sql`
- `0084_plan_approval_assignment_audit_intents.sql`
- `0085_generation_job_cancellation_requests.sql`
- `0086_generation_worker_cancellation_handshake.sql`
- `0087_generation_cancellation_backend_bridge.sql`
- `0088_ai_provider_cost_request_modality.sql`
- `0089_vision_ai_admission_endpoint.sql`
- `0090_privacy_governance_foundation.sql`
- `0091_support_inbox_atomic_mutations_and_categories.sql`
- `0092_support_in_app_notifications.sql`
- `0093_private_direct_messaging.sql`
- `0094_direct_message_notifications.sql`
- `0095_direct_messaging_safety_controls.sql`
- `0096_direct_messaging_moderation_console.sql`
- `0097_creator_profiles_and_discovery.sql`
- `0098_direct_message_edit_delete.sql`

## Current main migration meanings

Current main has these files at the colliding early sequence:
- `0005_moderation_admin.sql`
- `0006_notifications.sql`
- `0007_direct_messages.sql`
- `0008_user_blocks.sql`
- `0009_user_profiles.sql`
- `0010_unique_profile_display_names.sql`
- `0011_allow_direct_message_notifications.sql`

Therefore PR #2's early migration IDs cannot be copied into the current migration directory under their existing names. Renumbering them is also unsafe until the complete dependency chain, function references, deployment state and schema drift are reconciled.

## First candidate tranche: recommendation

Do not create a candidate migration PR yet. The minimum safe next step is a migration-baseline/reconciliation PR containing documentation and disposable-database tests only.

After that, create a backend-only generation-job proposal with a newly allocated migration sequence, after verifying:
1. current main's complete migration files and actual production schema;
2. all prerequisite project table columns and constraints;
3. RLS and grants for jobs/outbox;
4. every RPC signature and service-role permission;
5. clean PostgreSQL 17 install and upgrade path from current main;
6. concurrency tests for idempotency, outbox atomicity and worker leases.

The first generation tranche must exclude credits, pricing, quotas, provider calls, payments, frontend changes and production configuration. Keep generation admission disabled until the later financial controls have passed their own gates.

## No production actions

This inventory and comparison are source-control analysis only. No migration was applied, no production table or Storage object was changed, no Render setting or secret was changed, no provider call or payment was made, and no PR was merged.
