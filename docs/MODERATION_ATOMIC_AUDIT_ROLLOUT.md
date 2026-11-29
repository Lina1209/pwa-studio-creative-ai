# Atomic moderation audit rollout

Status: prepared in a draft pull request; **not deployed and not applied to Supabase**.

## What changes

The report-review, suspension-create, and suspension-revoke operations now call dedicated PostgreSQL RPC functions. Each RPC performs the moderation mutation and inserts its `admin_audit_log` row in the same database transaction. If the audit insert fails, PostgreSQL rolls back the moderation mutation too.

The RPCs:
- validate required identifiers and allowed moderation values;
- return no row for a missing report or inactive/missing suspension;
- write actor, action, target, entity and concise metadata;
- use `SECURITY DEFINER` with an empty search path;
- revoke execution from `public`, `anon`, and `authenticated`, granting it only to `service_role`.

The existing report submission and read-only list paths are unchanged.

## Required rollout

1. Verify this migration against the actual PWA Studio Supabase schema and migration ledger.
2. Apply `supabase/migrations/20261129000400_atomic_moderation_audit.sql` in a controlled non-production environment first.
3. Test report review, suspension create, suspension revoke, missing IDs, invalid values, and a forced audit insert failure. Confirm the last case rolls back the moderation mutation.
4. Deploy backend code only after the RPCs are present and verified.
5. Confirm audit rows are visible only to the server-side admin tooling and are not writable by client roles.

## Safety boundary

No live SQL, production database, Render settings, secrets, merge, or deployment was changed. The service now expects these RPCs; therefore backend deployment must wait until the migration is verified and applied in the intended environment.
