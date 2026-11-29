# Supabase Storage — Read-only rollout audit

This is a **read-only inspection guide**. Run it only in the confirmed PWA Studio
Supabase project's SQL Editor. Do not run migrations, DDL, policy changes, or
bucket updates as part of this audit.

## 0. Confirm the project before running SQL

In the Supabase dashboard, verify the project name and project reference shown
in the project URL. It must be the PWA Studio project, not Mirror AI Studio.
Record the project reference in the private deployment notes; do not paste
service keys or access tokens into issues or chat.

## 1. Inspect the migration ledger

Supabase CLI-managed projects commonly record applied migrations in
`supabase_migrations.schema_migrations`. If this relation is absent, stop and
inspect the project's actual migration history through the dashboard/CLI;
do not create the ledger or infer applied state from repository filenames.

```sql
select version, name
from supabase_migrations.schema_migrations
order by version, name;
```

Check specifically for the historical storage migrations with prefixes
`0002`, `0005`, and the timestamped quota/lockdown migrations. The repository
contains two different files with the `0005` prefix, so compare the exact
migration names and contents rather than prefix alone.

## 2. Inspect actual bucket settings

```sql
select id, name, public, file_size_limit, allowed_mime_types
from storage.buckets
where id in ('studio-media', 'studio-exports')
order by id;
```

Expected baseline for the proposed first upload route: `studio-media` is
private and its actual byte limit is at least the configured application
single-file limit. Do not assume the historical 100 MiB or 250 MiB value is
currently active. Do not enable uploads if the bucket and application limits
differ.

## 3. Inspect every effective Storage policy

```sql
select schemaname, tablename, policyname, permissive, roles, cmd, qual, with_check
from pg_policies
where schemaname = 'storage'
  and tablename = 'objects'
order by policyname, cmd;
```

Review all policies, not just the three legacy policy names. Check whether any
authenticated or public policy grants INSERT, UPDATE, or DELETE, including
policies with broad predicates or roles. Confirm owner-scoped SELECT behavior
for both buckets before considering the write-lockdown migration.

## 4. Inspect object inventory (metadata only)

```sql
select bucket_id, count(*) as object_count,
       coalesce(sum((metadata->>'size')::bigint), 0) as reported_bytes
from storage.objects
where bucket_id in ('studio-media', 'studio-exports')
group by bucket_id
order by bucket_id;
```

If metadata contains non-numeric size values and this query errors, use a
carefully reviewed safe-cast query instead. This inventory is diagnostic only;
do not use client-provided metadata as a billing/quota source.

## 5. Application dependency review

Before removing client write policies, search the current frontend and backend
for Storage upload, update, remove, createSignedUploadUrl, and uploadToSignedUrl
calls. Record each route/component and whether it is currently used. Verify
that no feature depends on browser-side object creation, overwrite, or deletion.
Also verify how existing exports are read; the historical read policy may not
cover `studio-exports` in every migration state.

## 6. Go/no-go checklist

Do not apply any migration or enable uploads until all are true:

- [ ] Correct PWA Studio project reference positively confirmed.
- [ ] Exact applied migration ledger exported and reviewed.
- [ ] All effective Storage policies reviewed, including non-repository policies.
- [ ] Both bucket privacy flags, size limits, and MIME allowlists recorded.
- [ ] Existing object inventory and active client upload/delete dependencies reviewed.
- [ ] Current read behavior for media and exports tested with an ordinary user.
- [ ] Quota values approved for guest/free/paid plans and represented in trusted server config.
- [ ] Rollback and reconciliation plan approved.

This audit does not change data, buckets, policies, migrations, or production
configuration. If any query is unavailable or ambiguous, stop and escalate
rather than guessing.

## 7. Existing repository diagnostics and documentation drift

The repository already contains `supabase/diagnostics/inspect_cloud_storage.sql`.
It is read-only and checks expected public tables, selected columns, bucket
privacy/limits, and the presence of `public.is_admin()`. Run and preserve its
output as part of this audit; it complements, but does not replace, the
migration-ledger and full-policy queries above.

The repository's status documents are inconsistent and have different review
dates:

- `docs/IMPLEMENTATION_ROADMAP.md` (last reviewed 2026-11-21) says
  `0005_cloud_projects_and_storage.sql` was applied and that the private
  `studio-media` bucket was verified.
- `docs/SUPABASE_CLOUD_STORAGE_SETUP.md` describes cloud project sync and
  private media storage as not yet connected and suggests running the older
  `0002_storage_and_moderation.sql` setup migration.

Do not resolve this conflict by running either migration. The roadmap's
historical verification is useful evidence, but not a substitute for a fresh
read-only check of the current project, migration ledger, bucket metadata,
and effective policies. The setup guide should be treated as potentially stale
until reconciled with live state.

A repository-wide code search of the default branch found no matches for
common browser upload APIs such as `createSignedUploadUrl`,
`uploadToSignedUrl`, `supabaseClient.storage`, or `.storage.upload`.
This is only a search-index result, not proof that no upload path exists:
review all frontend source, dynamic imports, generated bundles, and backend
routes on the exact release commit before removing any policy.
