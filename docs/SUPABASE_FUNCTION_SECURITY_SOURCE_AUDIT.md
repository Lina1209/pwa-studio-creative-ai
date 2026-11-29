# Supabase function security source audit — superseded pending reconciliation

**Status as of 2026-11-29: this document's earlier findings are not verified against the current main branch or live Supabase project. Do not use it as evidence that rate-limit RPCs, credit-wallet RPCs, or admin analytics RPCs are deployed or active.**

The previous version of this document described migrations `0012`, `0013`, and `0014`, including:
- `consume_message_rate_limit` and `consume_ai_rate_limit`;
- credit-wallet reservation and settlement functions;
- `admin_analytics_summary`.

In the current repository mainline review, those migration files were not found, and code search found the named functions only in the previous version of this documentation. The currently inspected migration sequence ends at `0011_allow_direct_message_notifications.sql`.

This mismatch may indicate stale documentation, a partial commit/cherry-pick, or live database changes that are not represented in the current repository. It must be reconciled before anyone relies on those controls or enables paid generation.

## Required reconciliation

1. Inspect the complete current Git tree and history for the missing migration files.
2. Confirm the target Supabase project identity.
3. Inspect the live migration ledger and determine whether migrations `0012`–`0014` were applied manually or through the CLI.
4. Inspect actual function definitions, owners, SECURITY DEFINER settings, search paths, effective EXECUTE grants, table ACLs, RLS policies, and backing tables using the SELECT-only diagnostic at `supabase/diagnostics/inspect_full_security_reconciliation.sql`.
5. Compare source and live state; mark each object as applied, absent, partially applied, or drifted.
6. Test all future changes in a disposable Supabase project before preparing a forward-only production migration.

## Additional migration-chain blocker

The current repository contains two files with the same migration version prefix `0005`:
- `0005_cloud_projects_and_storage.sql`
- `0005_moderation_admin.sql`

Do not rename either migration until the live migration ledger and application history are reconciled. See `docs/SUPABASE_MIGRATION_RLS_REVIEW_2026-11-29.md`.

## Boundaries

- Repository/source review only.
- No live database query was performed by this document update.
- No SQL was executed and no migration was applied.
- No production schema, policy, grant, bucket, wallet, or account data was changed.
- The presence of a documentation reference is not evidence that a SQL object exists.
