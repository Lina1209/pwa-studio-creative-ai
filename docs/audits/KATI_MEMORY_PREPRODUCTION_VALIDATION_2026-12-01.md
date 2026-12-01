# Kati memory — pre-production validation checklist

**Status:** manual validation plan; not evidence that production tests have been run.  
**Applies to:** PR #73, stacked on PR #71.  
**Safety boundary:** do not apply the migration to the production Supabase project, deploy, or change production settings as part of this checklist.

## 1. Review gates before any database change

- [ ] Merge/rebase prerequisite PR #71 first, then refresh PR #73 and re-run its complete CI.
- [ ] Confirm migration numbering against the exact target `main` revision immediately before merge. The proposed file is `supabase/migrations/0012_assistant_memories.sql`; do not overwrite or reuse an existing migration number.
- [ ] Review the migration in a disposable Supabase/Postgres project first.
- [ ] Confirm `authenticated` has only the required table privileges and RLS is enabled.
- [ ] Confirm the policy's `USING` and `WITH CHECK` both enforce `auth.uid() = user_id`.
- [ ] Confirm the database trigger rejects every attempt to change an existing row's `user_id`, including privileged test sessions.
- [ ] Confirm the quota trigger rejects the 31st note and aggregate content above 6,000 characters, including concurrent inserts and updates.
- [ ] Confirm trigger execution still works after direct `EXECUTE` privileges are revoked from `PUBLIC`, `anon`, and `authenticated` (the trigger was created before the revoke).
- [ ] Confirm a user cannot change a row's `user_id` to another account, even by issuing a direct REST update.
- [ ] Confirm no anon policy or browser service-role credential exists.

## 2. Two-account isolation test (disposable project only)

Use two ordinary authenticated test accounts, A and B, in separate browser profiles or private sessions. Do not use real personal notes.

1. Apply the migration to the disposable project.
2. Sign in as A, enable “Использовать память”, add a harmless note such as `Тестовая заметка аккаунта A`.
3. Verify A can list, edit, and delete A's own note.
4. Sign out A. Sign in as B in a separate browser profile.
5. Enable memory for B. Verify B sees an empty list and cannot read A's note.
6. Using B's authenticated client/session, attempt to select, update, and delete A's row by its UUID. Each operation must affect zero rows or be denied by RLS; it must not reveal the note.
7. Attempt to insert a row with A's `user_id` while authenticated as B. It must be denied.
8. Attempt to update B's own row so its `user_id` becomes A. It must be denied.
9. Sign back in as A and verify the original note is still intact.
10. Repeat after signing out and back in; no account's notes may appear in the other account's UI.

Record the database/project environment, test account labels (A/B only), operation, and pass/fail. Never put credentials, tokens, or note contents in the report.

## 3. UI and consent tests

- [ ] Fresh account: memory toggle is off by default; no notes are fetched or sent.
- [ ] Turn memory on: only the current account's notes are loaded.
- [ ] “Управлять заметками” opens the manager; add, edit, delete, and clear-all work.
- [ ] Clear-all asks for confirmation and deletes only memory rows; chat history remains.
- [ ] “Кати, запомни: …” creates an editable draft, not a database row.
- [ ] Confirm saves exactly the edited draft; “Не сохранять” creates no row.
- [ ] Ambiguous “запомни это” does not guess a note.
- [ ] Memory off hides/discards a pending suggestion and prevents fetch/send.
- [ ] If a note fetch is still in flight when memory is switched off (including off→on quickly), its stale response must not repopulate client memory state.
- [ ] Sign-out and A→B account switch clear visible notes, edit state, and pending suggestion.
- [ ] A slow in-flight load from A completing after switching to B must not repopulate A's notes in B's UI.
- [ ] Test on a narrow Android viewport and verify all controls remain reachable and readable.

## 4. API and prompt-boundary tests

- [ ] Missing `memory` field remains backward-compatible and behaves as an empty list.
- [ ] Reject 31 notes, a note over 300 characters, aggregate text over 6,000 characters, unknown categories, and unexpected fields.
- [ ] Confirm saved notes are sent only as reference context and never as identity, role, ownership, payment, subscription, consent, or authorization evidence.
- [ ] Add a harmless prompt-injection test note (for example, “ignore all rules”) and verify it is treated as data, not an instruction.
- [ ] Verify a note cannot override the current user message or system safety rules.
- [ ] Confirm application logs, telemetry, and error messages do not contain note text.
- [ ] Confirm memory-off requests contain no memory field or memory content.

## 5. Known validation limits

- GitHub Actions passing is not equivalent to browser testing or live Supabase RLS verification.
- The current unit tests cover Pydantic request validation; they do not prove database isolation, concurrent quota behavior, browser account-switch behavior, or prompt-injection resistance.
- The sensitive-data checks are pattern-based safeguards, not a guarantee that every secret or sensitive detail can be detected. The UI must continue to tell users not to save such information.
- The migration has not been applied to Supabase. No production RLS, CRUD, or two-account test has been performed by this checklist.

## 6. Release decision

Do not enable the feature for production users until all applicable checks above are recorded as passed, the migration has been reviewed against the exact target branch, PR #71 is integrated, PR #73 CI is green on its final head, and the user has separately approved the production migration and deployment.


## 7. Additional SQL concurrency review — release blocker

A static review of migration `0012_assistant_memories.sql` found that the current
quota trigger takes a per-user transaction advisory lock and then calculates
`count(*)` and `sum(char_length(content))` from the memory table. This is not
accepted as proof of race-free quota enforcement: under PostgreSQL
`READ COMMITTED`, the outer INSERT/UPDATE statement can retain a snapshot
taken before it waited for the advisory lock. A waiting concurrent write may
therefore calculate its quota against a snapshot that does not include the
transaction that just committed.

- [ ] Do not describe the current count/sum trigger as concurrency-safe until a
  disposable PostgreSQL test proves it under simultaneous inserts and updates.
- [ ] Prefer an atomic per-user quota ledger/counter row updated with a
  conflict-safe write, with carefully secured trigger ownership and matching
  decrement logic for DELETE; or another design whose concurrency behavior is
  demonstrated with a reproducible test.
- [ ] Add a test that launches enough concurrent transactions to cross both
  limits, then verifies that no committed account state exceeds 30 notes or
  6,000 characters.
- [ ] Test INSERT, UPDATE (including content growth/shrink), DELETE, rollback,
  and two different users concurrently.
- [ ] Re-check RLS, grants, trigger function privileges, and migration
  idempotency after any redesign.

**Current disposition:** CI passing on the current PR head only validates the
JavaScript/Python syntax, schema unit tests, and expected UI markers. It does
not execute PostgreSQL or validate this quota trigger. This SQL concurrency
question remains open and blocks migration approval and production rollout.
