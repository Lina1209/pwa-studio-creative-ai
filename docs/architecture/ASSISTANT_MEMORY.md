# Isolated assistant memory spaces

This foundation provides three independent memory namespaces:

- `kati` — creative projects, workflows and user preferences.
- `pixel` — technical work, repository decisions and development workflows.
- `finance_auditor` — non-sensitive audit preferences and process context only.

Each namespace has its own explicit opt-in flag and independent quota (30 notes / 6,000 characters per account and assistant). Missing consent rows mean memory is disabled. Turning memory off stops retrieval but preserves saved notes until the user explicitly deletes them.

## API

All routes require a verified Supabase bearer session. The owner is always taken from the verified token; clients cannot submit or override `user_id`.

- `GET /api/memory/{assistant_id}` — returns consent state and the owner's notes for management. When consent is off, notes remain visible in this control panel for editing/deletion but are excluded from chat context.
- `PUT /api/memory/{assistant_id}/consent` with `{"enabled": true|false}` — explicit opt-in / opt-out.
- `POST /api/memory/{assistant_id}/notes` — create a note; requires consent.
- `PATCH /api/memory/{assistant_id}/notes/{note_id}` — edit an owned note.
- `DELETE /api/memory/{assistant_id}/notes/{note_id}` — delete one owned note.
- `DELETE /api/memory/{assistant_id}` — delete all notes in only that assistant's namespace.

The chat request rejects client-supplied `memory` data. Kati's chat route loads only Kati notes from the server when Kati memory is enabled. Pixel and finance-auditor notes are never included in Kati's context. `POST /api/assistants/pixel/chat` loads only Pixel notes when Pixel memory is enabled. The same isolated route supports `finance_auditor` for the studio owner only; backend authorization is derived from the verified owner role. Ordinary creator accounts receive 403 and cannot read, change consent for, or chat with the private finance auditor. Its notes never enter Kati or Pixel context. The Pixel UI keeps the current conversation in page memory only; it is not yet persisted as a separate cloud conversation history.

## Security boundaries

- No implicit memory saving: this release adds explicit CRUD only; chat does not automatically write memories.
- Assistant namespaces are fixed allowlisted values and cannot be changed on a saved note.
- User identity is derived from verified authentication, not request JSON.
- Browser roles receive read-only table grants; writes go through authenticated backend routes.
- RLS is enabled. Direct browser reads are owner-scoped and available only while that assistant's consent is enabled. The backend-only service role powers the authenticated management API so the owner can still inspect/delete their notes after opting out; it never returns another owner's rows.
- A private database quota ledger serializes per-user, per-assistant limits.
- The insert trigger locks the existing consent row and re-checks `enabled` before creating a note, closing the check-then-insert race with concurrent opt-out. Editing/deleting already-saved notes remains possible after opt-out; adding new notes does not.
- Notes are untrusted reference data, serialized as JSON in a user-role context, never promoted to system instructions.
- Never store passwords, API keys, payment credentials, card data, private keys, or the finance ledger in assistant memory. Financial records and transactions belong in a separate protected ledger.

## Release gate

Migration `0012_assistant_memories.sql` is repository-only. Do not apply it to the live Supabase project until a disposable migration-chain test, production schema preflight, RLS probes and explicit release approval have passed. No Render deployment or provider calls are part of this change. The current PR ports the UI controls and Pixel workspace into the current mainline, but it does not activate Mem0 OSS or create the separate Owner Finance Office.
