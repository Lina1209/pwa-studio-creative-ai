# Stage 1 PostgreSQL 17 CI result and remaining schema coverage — 2026-12-03

## Stage 1 CI result

The dedicated creative-core workflow completed successfully on PostgreSQL 17.

- PR: #90
- Run: 47055698010
- Commit: `107a7e0a0399dba1674fcdb9409ef504c009003d`
- Result: `completed / success`
- Completed steps: PostgreSQL service initialization, client install, schema fixture creation, owner-isolation/RLS contract checks.
- Run URL: https://github.com/Lina1209/pwa-studio-creative-ai/actions/runs/47055698010

This proves only that the seven-table synthetic stage-1 fixture and its current contract checks pass on disposable PostgreSQL 17. It does not prove full production-schema parity, Supabase Auth/JWT integration, Storage behavior, or production readiness.

## Additional read-only catalog detail captured

A second metadata-only read of the target Supabase project captured all 151 public columns and their data types, nullability and defaults, plus all 89 constraints, 19 policies and table grants. No row contents were queried.

The other 12 live tables beyond the seven-table stage-1 fixture are:

- `ai_usage`
- `assistant_conversations`
- `assistant_messages`
- `admin_audit_log`
- `user_reports`
- `user_suspensions`
- `user_notifications`
- `conversation_threads`
- `direct_messages`
- `user_blocks`
- `user_profiles`
- `kati_realtime_voice_usage`

## Important security details for stage 2

- `admin_audit_log` has service_role INSERT and SELECT grants; authenticated users have no table grant.
- `ai_usage` has service_role INSERT grant; authenticated users have no table grant.
- `user_suspensions` and `kati_realtime_voice_usage` have no authenticated table grants; treat them as backend/service-managed.
- `user_reports` permits authenticated users to submit a report with reporter identity constrained by RLS and read only their own submitted reports; moderation writes remain backend/admin territory.
- `user_notifications` exposes authenticated SELECT only for the matching `user_id`; notification writes are backend-managed.
- `conversation_threads` and `direct_messages` expose authenticated SELECT only; the current live grant set does not grant authenticated INSERT/UPDATE/DELETE on these tables. Preserve the backend-mediated message write path.
- `user_blocks` exposes authenticated SELECT only; block mutations are backend-mediated.
- `user_profiles` has a public-directory/self visibility rule, so stage-2 tests must include both public visibility and private/self-only visibility.
- Direct Storage policies must be tested separately. `studio-media` is owner-folder scoped; `studio-exports` remains private with no direct user Storage policies observed.

## Stage-2 implementation sequence

1. Add the assistant history pair and test conversation/message ownership plus role/content checks and update trigger behavior.
2. Add community profile, block, thread and DM relations; test private profile visibility, participant-only reads, pair canonicalization, attachment cap, body/content checks, and server-mediated writes.
3. Add reports, suspensions, notifications, AI usage, audit and Kati voice quota as backend/service-only tables; assert authenticated role cannot read or mutate them while service_role has only the captured grants.
4. Add Storage contract tests using local metadata/policy stubs only; never access the live Storage objects from CI.
5. Add a generated catalog comparison step for columns, constraints, indexes, policies and grants. Require explicit allowlisted drift; do not auto-generate or execute production migrations.

## Scope guardrails

- Keep PR #90 draft until stage-2 coverage and review are complete.
- Keep PR #86 independent.
- No merge, deployment, production SQL, Supabase writes, Render changes, or secrets changes were made.
