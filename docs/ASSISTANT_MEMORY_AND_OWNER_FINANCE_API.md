# Assistant memory and owner finance API

This document describes the selective mainline integration proposed in PR #307. Migrations 0044 and 0045 are not applied to production by this branch. The feature flag `ASSISTANT_MEMORY_ENABLED` defaults to `false`; API routes remain disabled and Kati chat does not query memory until the migration is separately applied and the rollout is approved.

## Isolated assistant memory

Every memory row is bound to the authenticated Supabase user UUID and exactly one assistant space:

- `kati`
- `pixel`
- `finance_auditor`

There is no shared memory table or automatic cross-assistant context transfer. Kati chat retrieves only the `kati` space, and only when that user has explicitly enabled consent.

### API

All requests require a verified Supabase user Bearer token.

- `GET /api/assistant-memory/{assistant_id}` — read the caller's own consent state and notes.
- `PUT /api/assistant-memory/{assistant_id}/consent` — body: `{"enabled": true|false}`.
- `POST /api/assistant-memory/{assistant_id}/notes` — body: `{"category":"project|workflow|preference|other","content":"..."}`.
- `PATCH /api/assistant-memory/{assistant_id}/notes/{note_id}` — update one note.
- `DELETE /api/assistant-memory/{assistant_id}/notes/{note_id}` — delete one note.
- `DELETE /api/assistant-memory/{assistant_id}/notes` — delete all notes in that assistant space.

The database enforces at most 30 notes and 6,000 total characters per user per assistant; one note is limited to 300 characters. Notes cannot be created or edited until consent is enabled. Turning consent off stops chat retrieval but does not silently destroy saved notes; use the delete endpoints to erase them.

The Kati page includes explicit consent controls, note creation, and individual/all-note deletion; the UI does not persist memory in browser storage. The Pixel mode provides separate memory-management controls, and Pixel chat retrieves only the Pixel space when consent is enabled and migration 0045 is active. The Finance Auditor page lets the owner manage that assistant's isolated notes after MFA; the optional Finance Guardian chat retrieves those notes only when both memory rollout and consent are enabled. The browser receives no service-role credential and has no direct insert/update/delete grant. The API derives the owner UUID from a verified JWT; it never accepts a caller-supplied user ID. Memory content is injected into chat as bounded, escaped, explicitly untrusted reference data, never as system instructions. Kati chat continues without saved context if the optional memory store is unavailable.

The `finance_auditor` space is stricter and is excluded from direct authenticated browser SELECT policies: every operation requires the configured immutable `OWNER_USER_ID`, AAL2, and a second-factor timestamp no older than ten minutes. Access is written to the append-only admin audit log before the memory operation. Email-based admin fallback is insufficient.

## Separate Kati and Pixel conversation history

Migration 0045 adds an immutable `assistant_id` space to persistent conversations. The client checks `GET /api/assistant-spaces/status` and keeps the legacy Kati history path until `ASSISTANT_SPACES_ENABLED=true` is set after the migration is applied; the Pixel selector stays disabled before that. The chat API also rejects Pixel workspace-context requests server-side while the flag is off. Existing conversations default to `kati`; Pixel conversations are stored separately and the browser filters history by the selected assistant. The API chooses the Kati or Pixel system identity and memory namespace from the explicit chat mode. A database trigger prevents moving a saved conversation from one assistant space to the other.

## Owner finance summary and Finance Guardian

- `GET /api/admin/finance/summary` — owner UUID + fresh AAL2 MFA only. The owner panel in the account page prompts for TOTP step-up and can enroll an authenticator when none is verified; OTP and enrollment secret are kept transiently in the page and cleared after use/session change.
- The API appends `owner.finance.read` to `admin_audit_log` before reading finance data. If the audit write fails, the request fails closed.
- The report is deterministic and read-only. It aggregates approved spend, reservations, configured budgets, internal credit liability, and token telemetry. The response also reports whether the optional Finance Guardian chat is enabled.
- `POST /api/owner/finance/accountant/chat` — owner UUID + fresh AAL2 MFA + audited access. It answers questions using only the current complete read-only finance snapshot and explicitly consented Finance Auditor notes; it cannot perform financial actions. It returns `503` while `OWNER_ACCOUNTANT_ENABLED=false` or when canonical sources are incomplete.
- Missing canonical tables or the financial-control row return `status: not_ready`; missing values are never silently represented as zero.
- Provider account balances remain `unverified`; revenue and subscriptions remain `not_connected`. Internal credit movements are not cash revenue or payment refunds.
- Reads are capped at 1,000 rows per source and explicitly marked partial if the cap is reached.

All private finance reads and Finance Guardian operations require immutable owner UUID + fresh AAL2 MFA and are audited before data is returned. Existing owner-email admin access for moderation is preserved; moderation reads and changes are audited, but do not use the new finance MFA gate. Financial mutations (credit expiry/refunds, provider budget changes, financial-control changes) additionally require `OWNER_FINANCE_EXECUTION_ENABLED=true`, which defaults to `false`. Finance Guardian chat is separately gated by `OWNER_ACCOUNTANT_ENABLED=false` by default; enable it only after verifying the AI provider, billing path, owner MFA, audit log and complete financial sources. Kling account balance reads are also owner-MFA-gated and audited. This PR does not enable paid generation, provider budgets, workers, payments, refunds, financial execution, Mem0, or Graphiti. No production database migration, deployment, or provider call is part of the PR.
