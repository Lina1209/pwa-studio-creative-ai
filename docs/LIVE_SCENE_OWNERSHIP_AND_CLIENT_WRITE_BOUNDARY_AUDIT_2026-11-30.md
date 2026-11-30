# Additional live ownership integrity findings — scenes and direct table grants (2026-11-30)

## Project/scene ownership relationship

Live `public.scenes` has two independent foreign keys:

- `owner_id -> auth.users(id) ON DELETE CASCADE`
- `project_id -> projects(id) ON DELETE CASCADE`

There is no composite foreign key binding `(project_id, owner_id)` to a unique pair on `projects`. Its RLS policy requires only `scenes.owner_id = auth.uid()`.

This protects scene row visibility by owner, but the database constraint alone does not guarantee that a scene's `project_id` belongs to the same owner. A malicious authenticated user could attempt to create a scene row with their own owner_id and another user's project_id. The project itself remains protected by its own RLS, but the relationship can become inconsistent and can affect downstream trusted server code that assumes project ownership from the scene link.

**Recommendation:** before any scene generator or project-scene API relies on this relation, validate project ownership in the trusted backend on every create/update and consider a reviewed composite unique key + composite FK. Do not patch production until existing rows are checked and a staged migration is approved.

## Direct authenticated write privileges

The inspected live grants show `authenticated` has SELECT, INSERT, UPDATE and DELETE on:
- `characters`
- `media_assets`
- `scenes`
- `studio_prompts`
- `voice_profiles`

RLS owner policies still restrict rows to `auth.uid()`; this is not an observed cross-account read/write bypass. However, direct client write access means browser clients can bypass application-level validation, moderation, versioning, audit logging, and any future lifecycle rules unless those controls are independently enforced by database constraints/RPCs.

This differs from the later PR #7 character-library direction, which revokes authenticated INSERT/UPDATE/DELETE on `characters` and routes writes through a trusted server/service-role RPC. The live project has not adopted that later write-boundary model.

`kati_realtime_voice_usage` has no client policy and no authenticated table grants in the inspected output; treat it as backend-only. Do not grant authenticated access as a convenience.

## Prioritized risk treatment

1. **High priority before project-linked generation:** enforce same-owner project/scene relationship in trusted backend and add DB-level composite integrity after a data preflight.
2. **High priority before creator publishing or asset lifecycle automation:** decide which tables remain direct owner-writable and which become server-managed. Enforce moderation, audit, quotas, and safe media validation at the database/API boundary rather than relying on UI restrictions.
3. **Preserve current RLS:** do not remove owner predicates while tightening write grants.
4. **No blind revocation:** changing authenticated write grants can break existing frontend workflows. Inventory every client call path and test with two separate accounts before any privilege migration.

## Safety

Read-only SQL inspection only. No constraints, grants, policies, rows, Storage, secrets, provider calls, payments or deployments were changed.
