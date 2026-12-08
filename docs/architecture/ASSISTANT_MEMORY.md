# Isolated assistant memory spaces

This foundation provides three independent memory namespaces:

- `kati` — creative projects, workflows and user preferences.
- `pixel` — technical work, repository decisions and development workflows.
- `finance_auditor` — non-sensitive audit preferences and process context only.

Each namespace has its own explicit opt-in flag and independent quota (30 notes / 6,000 characters per account and assistant). Missing consent rows mean memory is disabled. Turning memory off stops retrieval but preserves saved notes until the user explicitly deletes them.

## API

All routes require a verified Supabase bearer session. The owner is always taken from the verified token; clients cannot submit or override `user_id`.

- `GET /api/memory/{assistant_id}` — returns consent state and notes only when enabled.
- `PUT /api/memory/{assistant_id}/consent` with `{"enabled": true|false}` — explicit opt-in / opt-out.
- `POST /api/memory/{assistant_id}/notes` — create a note; requires consent.
- `PATCH /api/memory/{assistant_id}/notes/{note_id}` — edit an owned note.
- `DELETE /api/memory/{assistant_id}/notes/{note_id}` — delete one owned note.
- `DELETE /api/memory/{assistant_id}` — delete all notes in only that assistant's namespace.

The chat request rejects client-supplied `memory` data. Kati's chat route loads only Kati notes from the server when Kati memory is enabled. Pixel and finance-auditor notes are never included in Kati's context. Pixel integration will load only the Pixel namespace when its own chat/work route is implemented.

## Security boundaries

- No implicit memory saving: this release adds explicit CRUD only; chat does not automatically write memories.
- Assistant namespaces are fixed allowlisted values and cannot be changed on a saved note.
- User identity is derived from verified authentication, not request JSON.
- Browser roles receive read-only table grants; writes go through authenticated backend routes.
- RLS is enabled. Direct reads are owner-scoped and memory rows are visible only while that assistant's consent is enabled.
- A private database quota ledger serializes per-user, per-assistant limits.
- Notes are untrusted reference data, serialized as JSON in a user-role context, never promoted to system instructions.
- Never store passwords, API keys, payment credentials, card data, private keys, or the finance ledger in assistant memory. Financial records and transactions belong in a separate protected ledger.

## Release gate

Migration `0012_assistant_memories.sql` is repository-only. Do not apply it to the live Supabase project until a disposable migration-chain test, production schema preflight, RLS probes and explicit release approval have passed. No Render deployment or provider calls are part of this change.
