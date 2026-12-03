# Supabase migration and RLS source review — 2026-11-29

## Scope and limits

Repository-only review of the files currently present on `main`. This is not a live Supabase inspection. No SQL was executed, no migration was applied, and no live table, policy, grant, storage bucket, or migration ledger was changed or queried.

Reviewed source files include migrations `0001` through `0011` that are present in the repository, the backend authentication/configuration modules, and the existing Supabase function security audit document.

## Findings

### High priority — duplicate migration version `0005`

The repository contains both:
- `supabase/migrations/0005_cloud_projects_and_storage.sql`
- `supabase/migrations/0005_moderation_admin.sql`

Both use the same numeric migration version. Supabase CLI migration workflows require a unique version per migration; duplicate versions can make migration listing/push fail or become ambiguous.

**Do not simply rename either file yet.** The project may have applied one or both scripts manually in the Supabase SQL Editor, or may have a live migration ledger with a particular history. First inspect the actual target project's migration ledger and confirm whether these scripts were applied manually, via CLI, or both. Then prepare a forward-only reconciliation plan. Never rewrite or renumber an already-applied migration in a way that causes it to run twice.

### High priority — stale function audit references migrations absent from current main

`docs/SUPABASE_FUNCTION_SECURITY_SOURCE_AUDIT.md` describes migrations `0012`, `0013`, and `0014`, including AI/message rate-limit RPCs, a credit wallet, and admin analytics RPCs. In the current mainline source review, the migration files `0012`–`0014` were not found; code search finds those function names only in that documentation file. The only later migration file found in the inspected sequence is `0011_allow_direct_message_notifications.sql`.

Therefore, the documented rate-limit, wallet, and analytics SQL must **not** be treated as present, applied, or active in production based on this repository snapshot. This may be stale documentation or a partial cherry-pick. Reconcile the Git history and live schema before relying on those controls or enabling paid generation.

### High priority — owner identity is not fully confirmed

Backend auth correctly verifies Supabase JWT signatures through the project's JWKS, issuer, audience, and required claims. It prefers `OWNER_USER_ID` when configured, but falls back to comparing the token email claim with `OWNER_EMAIL` when the UUID setting is absent.

The current `render.yaml` declares `OWNER_EMAIL` but does not declare `OWNER_USER_ID`. This does not prove the live Render service lacks the variable: the service may have a manually configured value. The available Render service metadata does not expose environment values, and this review did not read secrets.

**Safe next step:** confirm the intended owner's immutable Supabase Auth UUID in the Supabase dashboard, verify it with the owner, then set `OWNER_USER_ID` in Render as a separate controlled change. Verify both owner and ordinary-user access before considering removal of the email fallback. Do not guess or invent the UUID.

### Medium priority — child-row ownership consistency

The initial schema has RLS policies that constrain `studio_characters`, `studio_scenes`, and `studio_media` by each row's `user_id`. The foreign keys link child rows to projects, but the source policies do not additionally prove that the referenced project belongs to the same user.

Likewise, assistant messages are keyed to a conversation and carry their own `user_id`. A simple per-row owner check is not the same as a cross-table parent-owner check.

This is a data-integrity hardening opportunity. Before changing policies, inspect actual schema and data, then test cross-user insert attempts in a disposable Supabase project. Do not deploy a new policy migration without checking existing records and the app's save flow.

### Positive controls observed in source

- Initial user-owned tables enable RLS and use `auth.uid()` ownership predicates.
- The private `studio-media` bucket uses a first-folder UUID ownership check and is configured as non-public.
- Reports, suspensions, audit logs, notifications, direct messages, blocks, and community profile tables have explicit RLS/grant controls in their respective migrations.
- Server-side service-role credentials are documented as backend-only; the browser must never receive them.
- JWT verification uses Supabase JWKS and validates issuer, audience, expiry, subject, and signature algorithm.

These are source-level observations only; they do not prove that the same objects or ACLs exist in the live project.

## Required live reconciliation before any schema or release change

1. Confirm the Supabase project by non-secret project metadata.
2. Read the actual migration ledger and determine how each `0005` script was applied.
3. Compare live tables, RLS flags, policies, grants, triggers, storage bucket settings, and function ACLs against the source.
4. Confirm whether migration versions `0012`–`0014` or equivalent objects exist in the live database.
5. Test cross-account read/write denial with two disposable test accounts.
6. Record each object as applied, absent, partially applied, or drifted.
7. Only then create a forward-only corrective migration and test it in a disposable project.

## Release decision

No production migration, paid-credit feature, public posting feature, or billing flow is approved by this review. The duplicate migration version and stale function-audit references must be reconciled before treating the migration chain as release-ready.

## Change record

- Documentation only.
- No production deployment triggered by this document.
- No Supabase SQL executed.
- No credentials or secret values read or committed.
