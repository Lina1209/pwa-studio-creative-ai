# Media library SQL review — isolated preparation

Date: 2026-12-04  
Status: read-only source review plus one syntax correction. No database was connected or changed. No SQL was executed.

## Confirmed correction

In `supabase/proposed/20261204_media_asset_links.sql`, the duplicate-detection anonymous block used malformed delimiters:

```sql
do $
...
$;
```

It now uses the valid PostgreSQL dollar-quoted form:

```sql
do $$
begin
  ...
end;
$$;
```

This corrects a definite parse error. It is not a claim that the migration has passed execution.

## Additional hardening completed in this branch

The canonical-assets proposal now performs a preflight check before altering the legacy table. It aborts with an explicit message unless the required legacy columns exist with expected types: UUID `id`, `owner_id`, `project_id`; text `storage_path`; JSONB `metadata`; and timestamptz `created_at`. It also verifies `public.projects.owner_id` is UUID. Constraint-existence checks are now scoped to the `public.media_assets` relation, avoiding false matches from an unrelated table with the same constraint name.

This is defensive source hardening only; it has not been executed against PostgreSQL.

## Findings that block integration execution

1. **Legacy table contract is not yet proven.** The canonical-assets proposal now checks for `id`, `owner_id`, `storage_path`, `project_id`, `created_at`, and JSONB `metadata` before changing anything. The repository migrations inspected here do not establish that complete legacy table definition. A clean, explicit test fixture and a read-only schema export are still required before running the proposal anywhere.
2. **Existing access controls are a prerequisite.** The canonical-assets proposal adds columns, indexes and a trigger but does not enable RLS or define policies/grants for `media_assets`. It must not be treated as a complete security migration. The isolated fixture must include and test the intended owner-only policies and Data API grants.
3. **Constraint idempotence should be hardened.** The canonical migration checks `pg_constraint.conname` without also matching the target relation/schema. Use a relation-scoped check (for example, `conrelid = 'public.media_assets'::regclass`) so an unrelated constraint with the same name cannot cause a false skip.
4. **Owner/hash metadata index assumes JSONB.** The expression index on `metadata ->> 'sha256'` and predicate `metadata ? 'sha256'` will fail if the legacy metadata column is absent or not JSONB. This must be validated by the fixture.
5. **Link-table SQL is dependent on both referenced tables.** It assumes `auth.users`, `public.media_assets`, `public.projects`, `gen_random_uuid()`, and Storage-related schema state where relevant. The local fixture must build dependencies in a deterministic order.
6. **The movie save RPC is privileged code.** `save_movie_project` uses `SECURITY DEFINER` and disables row security. Its body does explicitly require `auth.uid()`, locks by project ID, checks ownership and restricts writes to movie projects; EXECUTE is revoked from PUBLIC/anon/service_role and granted to authenticated. Keep it out of the media-library test path until its caller identity, function owner, grants, RLS interaction and two-session conflict behavior are tested. Do not broaden its grants.
7. **Do not equate syntax review with integration proof.** No Postgres execution, Supabase Storage round-trip, Auth JWT/RLS test, cross-owner test, or browser test has been performed yet.

## Safe test sequence

1. Build a disposable local schema fixture from the actual migration history and a reviewed legacy `media_assets` definition. Do not copy production rows or credentials.
2. Run the proposed SQL against a brand-new disposable database and record the exact PostgreSQL version/output.
3. Repeat the migration to verify idempotence.
4. Add two test users and test same-owner success plus cross-owner denial for assets, projects and links.
5. Exercise the real local Storage API: upload, list/detail, signed download, archive, restore, and confirm the object remains present.
6. Test duplicate requests, archive/link race behavior, project deletion unlink semantics, and cleanup.
7. Only after all checks pass, report evidence and prepare a separate review PR. Do not merge or deploy automatically.

## Explicit non-actions

- No production Supabase SQL or Storage writes.
- No use of the Mirror project.
- No Render service creation or deployment.
- No PR #133 merge; it remains Draft.
- No deletion or alteration of existing media or sample images.
