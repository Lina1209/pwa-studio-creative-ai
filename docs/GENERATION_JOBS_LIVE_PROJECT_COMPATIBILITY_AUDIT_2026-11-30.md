# Generation Jobs: live Supabase project compatibility audit

Date: 2026-11-30  
Project: \`kpfhliahuhdwskldilrl\` (PWA Studio; PostgreSQL 17.12)  
Scope: read-only inspection of the live project plus disposable PostgreSQL 17 proposal tests.

## Safety boundary

This audit used read-only project metadata, table introspection, and SELECT-only catalog queries. No production DDL, DML, migration, Storage operation, secret change, deploy, or merge was performed. The generation-job schema remains under \`supabase/proposals/\`; it is not an executable production migration.

## Live \`public.projects\` schema observed

The connected project is \`ACTIVE_HEALTHY\`, PostgreSQL \`17.12.0.000\`.

Observed columns relevant to the proposal:

- \`id uuid NOT NULL\`, primary key, default \`gen_random_uuid()\`.
- \`owner_id uuid NOT NULL\`, FK to \`auth.users(id)\`, \`ON DELETE CASCADE\`.
- \`title text NOT NULL\` (no database default observed).
- \`description text NULL\`.
- \`project_type text\`, default \`'video'\`.
- \`status text\`, default \`'draft'\`.
- \`settings jsonb NOT NULL\`, default \`{}\`.
- \`created_at\` and \`updated_at\` are \`timestamptz NOT NULL\`, default \`now()\`.

Observed constraints and indexes:

- Primary key on \`id\`.
- FK \`owner_id -> auth.users(id) ON DELETE CASCADE\`.
- No existing unique constraint on \`(id, owner_id)\`.
- Existing indexes include the primary-key index, \`idx_projects_owner(owner_id)\`, and \`projects_owner_type_updated_idx(owner_id, project_type, updated_at DESC)\`.

The proposal depends only on \`id uuid PRIMARY KEY\` and \`owner_id uuid NOT NULL\`; it does not assume a title default, non-null description, or a particular \`project_type\` default. The disposable workflow fixture has been aligned with the observed live column nullability/defaults so the test is not accidentally validating a different projects shape.

## Ownership and RLS findings

- \`public.projects\` has RLS enabled.
- Two permissive ALL policies are currently present: \`Users manage own studio projects\` and \`projects_owner\`. Both use the same owner equality predicate for USING and WITH CHECK. They are redundant, not a discovered cross-owner bypass, but should be reconciled separately rather than silently changed as part of generation jobs.
- Authenticated has SELECT/INSERT/UPDATE/DELETE on \`projects\`; service_role has REFERENCES permission needed for foreign-key checks.
- The live project has 7 project rows at audit time.

The proposal's composite FK \`(project_id, user_id) -> projects(id, owner_id)\` is necessary because the existing projects primary key alone cannot enforce that a job owner matches the referenced project's owner. The proposal adds a unique constraint on \`projects(id, owner_id)\` to provide the referenced key. This is a schema change and would take a production lock; it is not authorized or scheduled by this audit.

The proposal uses \`ON DELETE SET NULL (project_id)\`: deleting a project detaches the optional project reference while preserving the generation job and its owner. A disposable SQL invariant was added for this behavior.

## Compatibility issues found and addressed

1. **Preflight nullability check was checking the wrong column.** The initial proposal accidentally compared the \`id\` column's nullability to the owner nullability variable. The preflight now checks both \`id uuid NOT NULL PRIMARY KEY\` and \`owner_id uuid NOT NULL\` explicitly.
2. **Disposable fixture drift.** The test fixture had a non-null description and a \`movie\` default, unlike the live project. It now matches the observed nullable/default behavior.
3. **Project deletion semantics lacked a direct invariant.** Added a test that deleting a referenced project sets only \`generation_jobs.project_id\` to NULL and leaves the job owned by the same user.

## Data API exposure and access pattern

Supabase announced that public tables are no longer automatically exposed to the Data API by default, with enforcement across projects from 2026-10-30. Therefore, adding grants and an RLS policy does not by itself prove that a browser can reach a new table through PostgREST. Do not expose the internal outbox. Prefer an authenticated backend read endpoint for job status; only explicitly expose \`generation_jobs\` if a separate reviewed design requires direct client reads, and retain owner-scoped RLS.

Reference: https://supabase.com/changelog/2026-04-28-data-api-no-auto-expose

## Current proposal behavior and limits

The proposal creates one owner-bound generation job and one outbox event atomically, idempotent by owner + idempotency key. It deliberately has no credit debit, pricing, provider execution, worker lease, generated asset write, payment, or user-facing generation route.

The RPC is \`SECURITY DEFINER\` and executable only by \`service_role\`; its caller must be a trusted backend that derives the owner UUID from a verified access token and never accepts an arbitrary owner UUID from the browser. The function does not authenticate an end-user itself. This trust boundary must be made explicit in the backend route before enabling it.

## Remaining release gates

- Re-run all four PR checks against the latest branch head after these edits.
- Verify clean install and upgrade paths using a disposable schema that reproduces the live \`projects\` shape and the current main migration set.
- Review the new composite unique constraint's lock/operational impact and migration rollback strategy.
- Confirm how job status is read (prefer backend API; keep outbox private).
- Add backend authorization tests proving the browser cannot choose \`p_user_id\`, and the backend binds it to the verified JWT subject.
- Only then prepare a separate, reviewed migration proposal. Do not move this SQL into \`supabase/migrations\` or apply it to the live project yet.
