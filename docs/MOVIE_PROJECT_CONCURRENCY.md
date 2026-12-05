# Mini Cinema: защита от конфликтов между устройствами

Status: implementation proposal on the Draft PR branch. The SQL has **not** been applied to any Supabase project.

## Problem

A browser-side timestamp comparison cannot prevent a stale device from overwriting a newer cloud row between its read and write. Direct `upsert` is last-writer-wins.

## Proposed save protocol

1. A project loaded from Supabase stores the server `updated_at` as `cloudUpdatedAt`.
2. A new project has no cloud token and is insert-only.
3. The browser calls `public.save_movie_project(p_project, p_expected_updated_at)` for each changed project.
4. PostgreSQL locks the row, verifies `auth.uid() = owner_id`, and compares the expected timestamp to the current server timestamp.
5. A matching token updates the row and returns `status=saved` with a new server timestamp.
6. A missing/mismatched token returns `status=conflict`; no update is made.
7. The browser preserves the local draft, marks it conflicted, and excludes it from automatic cloud writes. The normal cloud merge also preserves conflicted local drafts.
8. Legacy local projects acquire their server version token during the initial cloud read. Pending writes wait until that read completes, preventing false conflicts during upgrade.
8. The user can explicitly download a JSON backup and load the current cloud version. The local conflict backup is downloaded before replacement.

The function ignores any owner ID in the client payload and derives ownership only from `auth.uid()`. It uses a fixed search path, is SECURITY DEFINER, and execution is granted only to authenticated users. Foreign-owner ID collisions return a generic conflict without exposing the row.

## Manual verification after approved staging migration

Before the two-device tests, verify an existing account with pre-existing local projects: initial cloud read must attach the cloud token to a newer local draft without replacing its content, and a queued save must wait until this bootstrap finishes.

Use two authenticated browser sessions for the same owner and one movie project.

- **Insert:** first device saves a new UUID with a null expected timestamp; expect `saved`.
- **Same-version update:** second save with the returned `updated_at`; expect `saved` and a new timestamp.
- **Stale update:** send the previous timestamp; expect `conflict`; verify title, settings and `updated_at` remain unchanged.
- **Parallel update:** pause two clients after reading the same timestamp, then save both; exactly one should return `saved`, the other `conflict`.
- **Cross-owner:** call with another user's project UUID; expect generic `conflict` and no row data.
- **Wrong project type:** call with a non-movie row; expect generic `conflict`.
- **Unauthenticated:** expect authentication failure.
- **Client conflict UX:** confirm the local draft remains visible and is not automatically sent; use the explicit cloud-load action and verify a JSON backup is downloaded first.

## Important limitations / rollout gates

- This is optimistic concurrency, not automatic text merging. A conflict requires a deliberate human choice.
- Every writer of movie rows must use this RPC. Any older app build or other integration that still performs direct `upsert` can bypass the compare-and-save rule. Before rollout, audit all write paths and coordinate client rollout.
- The SQL function depends on the current `public.projects` columns: `id, owner_id, title, description, project_type, status, settings, created_at, updated_at`. Verify these against the staging schema before applying.
- The SQL proposal is additive and has not been run. Do not apply it to the live project or the Mirror project without separate explicit approval.
- CI can validate JavaScript syntax and repository tests, but cannot prove row-lock behavior. The staging concurrency tests above are required before production use.
