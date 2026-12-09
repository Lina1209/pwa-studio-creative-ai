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

The chat request rejects client-supplied `memory` data. Kati's chat route loads only Kati notes from the server when Kati memory is enabled. Pixel and finance-auditor notes are never included in Kati's context. `POST /api/assistants/pixel/chat` loads only Pixel notes when Pixel memory is enabled. The same isolated route supports `finance_auditor`; its notes never enter Kati or Pixel context. Pixel now has a separate owner-scoped cloud conversation history. Its conversation list, messages, rename and delete routes are isolated by `assistant_id='pixel'`; the chat route reloads prior turns from the server and ignores client-supplied history when a Pixel conversation ID is supplied. The browser cannot directly read or write Pixel/finance conversation rows: the RLS policy for browser access is limited to Kati, while Pixel history uses verified backend authentication and server-only service-role access. Existing conversations default to `kati`, preserving Kati history.

## Security boundaries

- No implicit memory saving: this release adds explicit CRUD only; chat does not automatically write memories.
- Assistant namespaces are fixed allowlisted values and cannot be changed on a saved note.
- User identity is derived from verified authentication, not request JSON.
- Browser roles receive read-only table grants; writes go through authenticated backend routes.
- RLS is enabled. Direct browser reads are owner-scoped and available only while that assistant's consent is enabled. The backend-only service role powers the authenticated management API so the owner can still inspect/delete their notes after opting out; it never returns another owner's rows.
- A private database quota ledger serializes per-user, per-assistant limits.
- Notes are untrusted reference data, serialized as JSON in a user-role context, never promoted to system instructions.
- Never store passwords, API keys, payment credentials, card data, private keys, or the finance ledger in assistant memory. Financial records and transactions belong in a separate protected ledger.

## Release gate

Migration `0012_assistant_memories.sql` is repository-only. Do not apply it to the live Supabase project until a disposable migration-chain test, production schema preflight, RLS probes and explicit release approval have passed. No Render deployment or provider calls are part of this change.


## Pixel persistent conversation history

Migration `20261209000100_assistant_conversation_spaces.sql` adds an assistant namespace to existing conversations, defaulting all historical rows to `kati`. It restricts direct authenticated browser table access to Kati conversations only. Pixel conversations are managed through authenticated backend routes:

- `GET/POST /api/assistants/pixel/conversations`
- `GET /api/assistants/pixel/conversations/{id}/messages`
- `PATCH/DELETE /api/assistants/pixel/conversations/{id}`
- `POST /api/assistants/pixel/chat` accepts an optional `conversation_id`; history is loaded server-side and exchanges are persisted after a successful model response.

Conversation IDs are checked against both the verified owner ID and the Pixel namespace before reading, updating or deleting. No live migration has been applied.