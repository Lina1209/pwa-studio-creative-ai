# Canonical Community Data Contract (2026-11-30)

Status: design and repository-source audit only. This document does not assert that the live Supabase schema matches Git, and it does not authorize or perform a database migration.

## Decision summary

**Preserve the current `main` community schema as the compatibility baseline.** Do not wholesale-import the older `integration/clean-review` messaging/profile/notification migrations. They describe a different data model and cannot safely be layered over the current tables with `CREATE TABLE IF NOT EXISTS`.

The reconciliation branch should add compatibility only after a live schema inventory and a populated-database rehearsal. No destructive rename/drop, table replacement, or migration-history rewrite is approved by this design.

## Evidence reviewed

Current `main` migration sources:
- `0005_moderation_admin.sql`: `user_reports`, `user_suspensions`, `admin_audit_log`.
- `0006_notifications.sql` plus `0011_allow_direct_message_notifications.sql`: `user_notifications`.
- `0007_direct_messages.sql`: `conversation_threads`, `direct_messages`.
- `0008_user_blocks.sql`: `user_blocks`.
- `0009_user_profiles.sql` plus `0010_unique_profile_display_names.sql`: `user_profiles` and unique normalized display-name enforcement.

Candidate older `integration/clean-review` sources reviewed:
- `0093_private_direct_messaging.sql`: `direct_conversations`, `direct_conversation_participants`, a different `direct_messages` shape, and RPCs.
- `0094_direct_message_notifications.sql`: a different `user_notifications` shape and a message-notification RPC.

These are Git repository definitions only. The production Supabase migration history, actual columns, indexes, policies, triggers, functions, and row counts were not queried as part of this review.

## Canonical ownership and data contract

| Domain | Canonical current-main object | Ownership / purpose | Compatibility rule |
|---|---|---|---|
| Conversation index | `public.conversation_threads` | One private 1:1 thread; canonical ordered pair `user_a_id < user_b_id`; unique pair | Keep current IDs and pair semantics. Do not replace with `direct_conversations` without a separately rehearsed mapping. |
| Messages | `public.direct_messages` | Thread, sender, recipient, body, JSON attachment metadata, read/edit/delete timestamps | Preserve message IDs, thread links, both participants, attachments, read state, edit state, and per-side deletion state. |
| Notifications | `public.user_notifications` | Server-managed user inbox; recipient is `user_id`; typed title/body/data; read timestamp | Keep one recipient contract. Add DM metadata through `data` and the existing `direct_message` type; do not create a parallel table. |
| User blocks | `public.user_blocks` | User-controlled directional block relation: blocker → blocked | Keep as the sole block source. Do not introduce parallel `direct_user_blocks` without a verified one-time reconciliation. |
| Community profile | `public.user_profiles` | Minimal public profile keyed by `user_id`; username/display name/bio/visibility/directory/avatar path | Keep public identity separate from Auth email/private metadata. Do not create a second public identity store. |
| Platform reports | `public.user_reports` | User-submitted reports and moderator review state | Keep as the platform-wide report record. A message report must not bypass the report workflow. |
| Restrictions | `public.user_suspensions` | Server-managed platform/assistant/community restrictions | This is the canonical enforcement record; message-specific flags do not replace it. |
| Admin audit | `public.admin_audit_log` | Append-only record of administrative actions | Preserve append-only semantics and actor/target/entity linkage. |

### Message contract (current main)

Current-main `direct_messages` fields include:
- `id`, `thread_id`, `sender_id`, `recipient_id`
- `body`, `attachments` (JSON array, at most 10 entries)
- `read_at`, `edited_at`
- `deleted_for_sender_at`, `deleted_for_recipient_at`
- `created_at`

The table is server-write-managed; authenticated users have participant-scoped read policies. Attachments are metadata/storage keys, not public URLs. A future idempotency addition should be additive (for example, a nullable client request key with a unique constraint scoped to sender) and must not collapse the current attachment/edit/delete model into a text-only record.

### Notification contract (current main)

Current-main `user_notifications` fields include:
- `id`, `user_id`, `type`, `title`, `body`, `data`, `read_at`, `created_at`
- Allowed types include `report_update`, `account_notice`, `system`, and (after migration 0011) `direct_message`.

For a DM notice, use `type='direct_message'` and put stable references such as `thread_id`, `message_id`, and `actor_user_id` in `data`. The backend must validate that the recipient is the other thread participant and that the referenced message belongs to that thread. A dedupe key may be introduced additively only after confirming existing writers and duplicate behavior; it must be server-generated or validated, not trusted from arbitrary clients.

### Profiles and privacy

`user_profiles` is the public-facing community profile, not the account/authentication table. Keep email, provider metadata, role/authorization claims, billing identifiers, and private account data out of public profile responses. Directory visibility must honor both `visibility` and `show_in_directory`; a private profile may still be visible to its owner under the existing policy. Display-name uniqueness is case/trim normalized by the current-main trigger and must be retained.

### Blocks and moderation

- A block is directional and private to its creator. Message send, conversation creation, search, and notification delivery must consistently check both directions before delivery.
- Platform reports, message reports, suspensions, and admin audit are related but not interchangeable.
- Preserve report categories/statuses, moderator notes, reviewer identity/timestamps, suspension scope/expiry/revocation, and audit actor/entity metadata.
- User-facing APIs must not allow a client to set moderation status, reviewer, suspension state, or audit records.
- Any moderation change must write the append-only admin audit event in the same transaction or via a durable outbox with a reconciliation path.

## Older candidate schema: incompatibilities

| Concern | Current main | Older integration candidate | Risk |
|---|---|---|---|
| Conversation | `conversation_threads(user_a_id,user_b_id)` | `direct_conversations(pair_key)` + participant join table | Different IDs, participant representation, read tracking and indexes. |
| Message parent/sender | `thread_id`, `sender_id`, `recipient_id` | `conversation_id`, `sender_user_id` | Same table name but incompatible columns; existing API queries may fail. |
| Message content | Body + attachment array + read/edit/per-side delete | Text body only + idempotency key | Candidate would lose attachments and message lifecycle semantics if used as replacement. |
| Notifications | `user_id`, `type`, `data`, `read_at` | `recipient_user_id`, `actor_user_id`, `conversation_id`, `message_id`, `kind`, `dedupe_key` | Same table name, incompatible required columns/check constraints. |
| Blocks | `user_blocks(blocker_id,blocked_id)` | Parallel `direct_user_blocks` in candidate branch | Two sources of truth can disagree and permit blocked delivery. |
| Profiles | `user_profiles` | Separate `profiles` extension/store in candidate feature set | Duplicate identity/privacy rules and ambiguous directory ownership. |
| Moderation | Platform reports, suspensions and admin audit | Message-specific report/support flow | Message reports cannot replace platform enforcement/audit. |

**Do not use `CREATE TABLE IF NOT EXISTS` as a compatibility strategy for these collisions.** It will not transform an existing table into the other shape. A later index, constraint, function, or query may then fail at runtime or silently target the wrong semantics.

## API compatibility requirements

Before any schema transition, enumerate every reader/writer and freeze the request/response contracts for:
1. Create/list/open a thread.
2. Send a message, including retry after timeout and duplicate client submission.
3. Read/unread state and unread counts.
4. Attachments: upload authorization, private object path, MIME/size validation, download authorization, and per-side deletion.
5. Edit and delete-for-self / delete-for-recipient semantics.
6. Block/unblock and both-direction delivery suppression.
7. Notification creation, listing, read-one, read-all, and deduplication.
8. Profile read/update/directory search and privacy visibility.
9. Report submit, user report history, moderator review, suspension/revocation, appeal path, and immutable audit.

All server handlers must derive the actor from the validated access token. A user ID supplied in request JSON is not proof of identity. Every lookup by ID must include participant/owner authorization to prevent BOLA/IDOR. The service-role key remains server-only.

## Safe transition plan (not yet executed)

### Gate 0 — live inventory (read-only)
- Confirm the exact Supabase project ref/environment before connecting.
- Read migration history and compare with Git migration files; record duplicate version prefixes without rewriting history.
- Inspect actual table columns/types/nullability/defaults, constraints, indexes, RLS flags/policies, grants, triggers, functions and dependencies.
- Count rows and sample only redacted structural metadata; do not export message bodies, emails, tokens, or private media.
- Verify whether any candidate tables (`direct_conversations`, `direct_conversation_participants`, `direct_user_blocks`, `profiles`) already exist.
- Verify that current-main API code is the deployed reader/writer set.

### Gate 1 — choose one canonical model
- Retain current-main table names and semantics unless a documented product requirement proves a migration is necessary.
- If adopting a useful candidate feature (e.g. idempotent send), port only that behavior into an additive migration against the canonical current-main shape.
- Never dual-write indefinitely. If temporary dual-write is unavoidable, define one authoritative writer, an outbox/reconciliation process, drift metrics, and a removal date.

### Gate 2 — migration design
- Use a forward-only migration with preflight assertions that abort if assumptions do not hold.
- Add nullable fields/indexes first; backfill in bounded batches; validate counts and uniqueness; then add constraints only after data passes.
- Preserve primary keys and foreign-key relationships wherever possible.
- For any unavoidable mapping, create an explicit old-ID → canonical-ID mapping and verify one-to-one coverage before switching readers.
- Keep rollback as a forward repair plan. Do not promise a destructive down migration after user data is written.
- Do not rename or reorder already-applied migration files; resolve the duplicate 0005 prefix by comparing actual migration history and choosing a new unused forward version.

### Gate 3 — tests required before staging cutover
Run against both (a) an empty disposable Postgres database and (b) a populated clone of the current-main schema with representative synthetic records:
- Two-account isolation: A cannot read B's thread, message, notification, report, profile-private fields, or block list.
- Conversation pair uniqueness under concurrent create.
- Message send idempotency under concurrent duplicate requests and retry-after-timeout.
- Attachment references remain private and survive edit/delete/read transitions.
- Both-direction blocks suppress send and notification; unblock restores allowed behavior.
- Notification dedupe, recipient correctness, read-one/read-all and no cross-user access.
- Profile visibility, directory opt-out, normalized display-name race and private owner read.
- Report submission cannot forge status/reviewer; suspension expiry/revocation; append-only admin audit.
- Migration rerun safety, interrupted backfill recovery, row-count reconciliation, index/constraint validation.
- API contract tests against old and new app versions during any transition.

### Gate 4 — staging proof
- Use a dedicated staging Supabase project and non-production credentials/data.
- Perform a full Storage attachment roundtrip and two-account browser/mobile test.
- Capture sanitized SQL/API errors with request correlation IDs.
- Verify backup/restore rehearsal before any production rollout.

### Gate 5 — production rollout (separate approval required)
No production migration, data backfill, table rewrite, role/policy change, or deployment is authorized by this document. Require a reviewed migration, green exact-head CI, staging evidence, backup/restore proof, owner approval, and a rollback/forward-repair runbook.

## Open questions / evidence still needed

- What is the actual applied migration history in the intended Supabase project?
- Does production already contain any candidate branch tables or partially applied candidate migrations?
- What are the exact deployed backend route/service paths and all SQL callers for each table?
- Are there existing message/notification rows, and what is their volume/retention requirement?
- Are attachments already stored in a private bucket, and are any legacy public URLs present?
- Is there an existing appeal table/flow beyond the currently inspected report/suspension records?

Until those are answered, the correct action is **preserve, inspect, document, and test in isolation — not migrate production**.
