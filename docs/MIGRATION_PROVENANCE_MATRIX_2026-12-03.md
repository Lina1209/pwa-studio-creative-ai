# Migration Provenance Matrix — Historical Branch vs Canonical Studio — 2026-12-03

## Purpose

This is a source-to-live reconciliation worksheet, not a migration plan. It compares selected high-value modules from historical PR #2 branch `integration/clean-review` with the current canonical integration branch and previously recorded read-only catalog observations for the target Supabase project `kpfhliahuhdwskldilrl`.

No production SQL was run. No schema, grants, RLS, Storage, or data were changed.

## Evidence levels

- **Historical source confirmed**: migration file exists in PR #2's tree and its SQL was inspected.
- **Canonical source confirmed**: the corresponding migration/function/table is present in the current canonical branch.
- **Live catalog confirmed**: object presence/absence was previously checked read-only against the target project.
- **Unknown**: no live evidence in the available read-only snapshot. Never infer absence from lack of a search result unless the catalog query explicitly checked it.

## Module matrix

| Module | Historical source inspected | Historical objects / behavior | Canonical branch evidence | Target live evidence from prior catalog audit | Compatibility / decision |
|---|---|---|---|---|---|
| AI request admission | 0029, 0047–0049, 0059 | Per-user minute/day/month ceilings; active reservations; idempotent request IDs; SECURITY DEFINER reserve/finish RPCs; service-role-only access | No matching admission migration found in current 11-file canonical migration directory | No `consume_message_rate_limit` / `consume_ai_rate_limit` RPCs; no public rate/quota tables. Historical `reserve_ai_request` family not yet separately confirmed by exact function-name catalog query | **Do not transplant.** Reconcile function names, live objects, and backend call contract first. |
| Provider cost reservations | 0050, 0088 | Provider/day budget policy; per-user cost reservations; reserve/settle/resolve RPCs; request modality added with immutable trigger | No matching migration in current canonical migration directory | Live `ai_usage` and `kati_realtime_voice_usage` exist; provider reservation tables/functions not established by current evidence | **High-value candidate, not integrated.** Must compare to current usage accounting and owner finance controls. |
| Plan quota reservations | 0060–0069, especially 0064, 0065, 0066, 0067, 0068, 0069 | Plan assignments, atomic quota reservations/events, RPC-only privileges, credited generation job/outbox coupling, terminal job settlement | No matching migration chain in current canonical migration directory | Live plan/entitlement object inventory not fully reconciled in this audit; do not infer existence or absence | **Do not transplant.** Needs full dependency graph and backend worker contract audit. |
| Payment foundation and fulfillment | 0052–0053, 0072–0079; especially 0078 | Payment orders, provider event handling, idempotent fulfillment, worker outbox/leases, atomic plan activation | No matching payment migration chain in current canonical migration directory | No complete live payment-object catalog snapshot recorded here | **Do not transplant.** Financial correctness and idempotency require dedicated end-to-end fixture and manual review. |
| Private direct messaging | 0093–0095, 0098 | Conversation/participant/message tables; participant FK; idempotent send RPC; directional blocks; rate-limit trigger; edit/delete RPC | Current canonical backend uses a different service/table contract; direct message count limit is read-then-insert in application code | Live `direct_messages`, blocks and related schema exist in current project according to prior catalog snapshot, but exact object lineage is unknown | **Do not replay.** Reconcile current live schema and backend contracts; design atomic rate gate as a forward-only change later. |
| DM moderation | 0096 | Moderation state/events/appeals; report review; admin audit integration; safety trigger | Current app has moderation routes/services but no matching migration in canonical migration directory | Exact live moderation tables/functions not established in this evidence set | **Candidate for source extraction only.** Compare with current moderation API and admin audit contract. |
| Creator discovery | 0097 | Username, bio, visibility, discoverability, DM preference; unique/discovery indexes; privacy check in conversation creation | Current canonical app already has profile/search API; no matching migration in current canonical directory | Live profiles exist; current schema includes owner/admin/creator roles, but historical username/visibility columns and policies need exact live-column verification | **Do not replay.** Compare every column, constraint, index, trigger, and policy before considering selective adoption. |
| Privacy governance | 0090 | Immutable consent events, privacy requests, AI transfer events; service-only RPCs | No matching migration in current canonical migration directory | Exact live tables/functions not established in this evidence set | **Potential compliance feature; not integrated.** Legal/product requirements and live data model must be reviewed first. |
| Generation jobs and storage | 0069–0089 plus 0070–0071 | Generation job lifecycle, worker/outbox, quota coupling, private character reference storage, cancellation handshake, provider cost modality | Current canonical branch contains selected generation functionality from newer integration work; historical DB migrations are not the canonical schema source | Live tables include `characters`, `projects`, `scenes`, `media_assets`; live `studio-media` and `studio-exports` have different policy/configuration history from old migrations | **Selective code reuse only after API/schema contract review.** Never replay historical Storage policies. |

## Historical dependency observations

1. `0029_ai_request_admission` depends on `auth.users` and `ai_usage`; later revisions change the accepted endpoint set and add daily/monthly limits.
2. `0050_sync_ai_provider_cost_reservations` adds a separate provider-cost reservation ledger. Migration `0088` changes reservation modality and replaces RPC signatures. It must be treated as a versioned pair, not copied in isolation.
3. `0064_atomic_plan_quota_reservations` depends on `user_plan_assignments`; later migrations `0067`–`0069` couple quota reservations to generation job creation and terminal-state settlement. Copying only the table/function foundation would create an incomplete quota lifecycle.
4. `0078_atomic_payment_fulfillment` depends on earlier payment order, fulfillment outbox, worker state, plan assignment and audit objects. It is not standalone.
5. `0093`–`0096` form a sequence: messaging base → notifications → safety/reporting → moderation/appeals. Current backend service contracts differ, so a direct SQL merge risks split-brain behavior.
6. `0097` changes profile structure and conversation creation. It can conflict with current profile role/auth assumptions if transplanted without a complete column/grant/policy review.
7. `0090` creates privacy records with intentionally restrictive grants. These functions require review of actor identity derivation: service_role RPCs accepting arbitrary user IDs must only be called after backend authentication and authorization.

## Current canonical/live facts that remain authoritative

- Canonical branch migration directory was previously inventoried as 11 SQL files with a duplicate `0005` prefix; latest file is `0011_allow_direct_message_notifications.sql`.
- No application `supabase_migrations.schema_migrations` ledger was found in the previous read-only audit; Supabase migration listing was empty.
- Target public schema has 19 tables with RLS enabled according to prior catalog inspection.
- Canonical core objects are `projects`, `scenes`, `characters`, and `media_assets`, not the historical `studio_projects`, `studio_scenes`, and `studio_media` family.
- Live `studio-media` is private, 100 MiB, allowlisted MIME types; `studio-exports` is private, 1 GiB, with no direct user Storage policies.
- Historical migration `0002_storage_and_moderation.sql` was previously found to grant owner-folder access to both buckets and set a different media size/MIME configuration. It is unsafe to replay.
- Current direct messaging application code performs a count read followed by insert, so its rate check is not atomic under concurrency.
- Current AI chat/prompt routes call the provider before best-effort usage telemetry is recorded. A future admission gate must run before provider spend.

## Required work before any production migration

1. Run a fresh, complete read-only catalog export for the target project: tables/columns/types/defaults, PK/FK/unique/check constraints, indexes, triggers, functions/signatures/owners/search_path/security-definer flags, grants, RLS policies, bucket configuration, and Storage policies.
2. Fetch and inventory all 12 current canonical SQL files, including both `0005` files, and compare their exact blob SHAs with historical PR #2 files.
3. Reconstruct historical commit ancestry and determine whether PR #2 was ever merged, partially cherry-picked, or merely used as a source branch. PR state alone does not establish production application.
4. Map every live object to a source migration, an explicit manual operation, or an unresolved origin.
5. Reconcile backend services/routes with candidate RPC signatures, including actor identity, idempotency, retries, timeout/release behavior, and error semantics.
6. Build a disposable baseline fixture from the *observed live schema*, not from the old branch's assumptions; then test only forward migrations against it.
7. Obtain a reviewed backup/restore plan and a separate explicit approval before any live migration.

## Recommendation

Continue merging tested application slices into `integration/canonical-studio-assembly`, but keep schema-dependent historical modules isolated. The highest-value next engineering slice is a **backend-only admission contract** that can be tested against the synthetic PostgreSQL fixture without changing live Supabase. Production activation waits for baseline provenance and exact live-schema reconciliation.
