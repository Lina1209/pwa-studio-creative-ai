# Graphiti and Graphify — separate knowledge layers for PWA Studio

## Purpose and separation

These are three different systems and must not be conflated:

- **Mem0 OSS** — semantic memory for explicitly consented, non-sensitive preferences and working conventions. Supabase remains the consent and canonical-note source.
- **Graphiti** — temporal knowledge graph for approved owner decisions, project events, incidents and recommendation outcomes. It is not a financial ledger and must not ingest transaction or balance records.
- **Graphify** — static code graph of repository structure, imports, symbols and dependencies. It is a technical navigation/audit artifact, not persistent conversational memory and not a live MCP server.

## Finance Guardian retrieval order

1. Authenticate the owner by immutable Supabase user UUID and require fresh AAL2 MFA.
2. Write the append-only owner access audit before reading protected context.
3. Compile financial values deterministically from canonical finance tables. Unknown/missing sources remain unknown.
4. Load Finance Guardian preferences only when the owner explicitly enabled that namespace.
5. If separately configured and enabled, search Mem0 with the immutable owner/assistant namespace.
6. If separately configured and enabled, search Graphiti with a per-owner/per-assistant group_id.
7. If a trusted Graphify JSON index path is configured, query only bounded node summaries and source paths.
8. Pass a redacted, bounded JSON snapshot to the model as untrusted reference data. The model explains and recommends; it never calculates canonical totals or executes actions.

## Namespace boundaries

- Mem0 user namespace: pwa:<auth-user-uuid>:<assistant-id>.
- Graphiti group: pwa:<auth-user-uuid>:<assistant-id>.
- Allowed assistant IDs: kati, pixel, finance_auditor.
- Browser requests never supply the user UUID used for these namespaces.
- Finance Guardian memory requires owner UUID + fresh MFA and is audited.
- Memory content is never promoted to system instructions and never authorizes a tool call.

## Data policy

Allowed after explicit consent: reporting preferences, preferred explanation detail, approved workflow conventions, non-sensitive decision summaries and project milestones.

Never ingest: API keys, passwords, provider credentials, card/payment data, raw ledger rows, user-level financial balances, private customer content or secrets.

Graphiti episodes should contain a redacted summary and source reference, not a copy of raw records. Graphify artifacts must contain code structure only and must not include environment files, credentials, private user data or runtime logs.

## Current implementation state in PR #275

- Mem0 OSS REST adapter: code and unit tests are present; disabled by default. Current search contract uses top-level user_id and agent_id.
- Supabase memory foundation: migration 0012 is included in the PR and full-chain CI; it has not been applied to production.
- Mem0 outbox/worker: not yet implemented in this PR. Therefore the adapter is not yet safe to activate for automatic note synchronization.
- Graphiti MCP adapter: experimental client and owner/assistant group scoping are present; disabled by default and not connected to a deployed private server.
- Graphify reader: bounded reader supports native Graphify graph.json schema. The latest CI audit built 1,405 nodes and 3,763 edges across 94 communities; 92% of relations were extracted, 8% inferred, 0% ambiguous, with 0 LLM tokens. The bundled compact owner index contains 46 key nodes and 81 relations, built from merge commit 66fa7435e1b3832e7ce88860901fbd172703a99b. It is loaded read-only by Finance Guardian; refresh it from the Graphify CI artifact when relevant code changes.
- Accountant: briefing/chat routes and UI are present but gated by OWNER_ACCOUNTANT_ENABLED=false; the financial snapshot compiler remains blocked until production finance schema is verified.

## Activation gates

No external memory service may be enabled until the service is private/authenticated, versions and schemas are pinned, consent is enforced on every operation, deletion/opt-out is synchronized, retries are idempotent, cross-user and cross-assistant isolation tests pass, and backup/retention behavior is documented. No production migration, secret, service provisioning or deployment is part of PR #275.