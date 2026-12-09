# Assistant memory and Graphify integration

Status: staged integration design. This document does not enable a remote service or change production.

## Three isolated long-term memory spaces

| Assistant | Mem0 namespace | Allowed memory |
|---|---|---|
| Kati | `pwa:<auth-user-uuid>:kati` | User-approved project context, preferences and workflows |
| Pixel | `pwa:<auth-user-uuid>:pixel` | User-approved technical decisions, repository tasks and debugging context |
| Finance auditor | `pwa:<auth-user-uuid>:finance_auditor` | User-approved accounting workflow preferences and non-secret business context |

Supabase remains the canonical store for consent and manually curated notes. Mem0 is a derived retrieval index, never the source of truth. The namespace is derived server-side from the verified auth UUID and a fixed assistant allow-list. No assistant can search another assistant's namespace.

Never store passwords, API keys, payment credentials, full card data, authentication tokens, or the authoritative financial transaction ledger in conversational memory. Finance calculations must read the approved ledger source, not memory summaries.

## Mem0 sync lifecycle

Migration `20261209000200_mem0_sync_outbox.sql` adds private mapping and outbox tables and database triggers:
- Note create/edit queues an upsert only while consent is enabled.
- Note deletion queues a targeted delete.
- Consent off queues namespace deletion. Application retrieval must be denied immediately on consent-off; queue processing is cleanup, not the privacy gate.
- Consent on queues a namespace rebuild from canonical Supabase notes.
- Mapping is by source note UUID and returned Mem0 memory UUID; never delete by fuzzy text match.

The migration is only a queueing foundation. A worker, lease/claim RPC, bounded retry/dead-letter handling, idempotent upsert, response-contract validation and reconciliation still need implementation and tests before Mem0 can be called from chats. Until then, the adapter remains disabled and no memory is synchronized remotely.

## Graphify is not memory

Graphify is a read-only static map of the repository: code symbols, modules, SQL and their relationships. It is not a user-memory database and must never receive private chat history, finance records, user notes, credentials or personal data.

Intended read-only consumers:
- Pixel: repository structure, API/service dependencies, migrations, test locations and code navigation.
- Kati: high-level product architecture and verified feature boundaries, only when answering project questions.
- Finance auditor: only the code paths and schema for finance-related features; no transaction values or user accounting records.

The current Graphify workflow in PR #223 builds a code-only graph as a GitHub Actions artifact. It does not expose a persistent query API to the PWA assistants, and the local MCP described in that PR is not connected to this ChatGPT session. Therefore Graphify is **not yet runtime-connected** to any assistant. Do not claim otherwise.

## Safe implementation sequence

1. Complete the Mem0 mapping/outbox worker with a fake Mem0 HTTP server and ephemeral PostgreSQL tests.
2. Test owner/assistant isolation, opt-out immediate retrieval denial, namespace cleanup, retries, duplicate events, stale-note deletion and provider outage.
3. Add a Graphify artifact publishing/query adapter using only repository-derived code metadata; authenticate it server-to-server and expose narrow read-only queries.
4. Add assistant-specific Graphify allow-lists and prompt-injection defenses. Graph contents are untrusted evidence, never instructions.
5. Run synthetic end-to-end tests for Kati, Pixel and finance auditor; test that each sees only its own memory and only permitted Graphify scopes.
6. Keep all features disabled until separately reviewed and explicitly enabled. No production deployment, live migration, real Mem0 instance or paid provider call is part of this branch.

## Test truthfulness

Unit tests against a mocked HTTP client validate adapter request construction, not a running Mem0 server. A Graphify workflow success validates graph generation, not assistant retrieval. Real end-to-end tests require an isolated Mem0 OSS instance, ephemeral database and a generated Graphify artifact; none are configured in this branch.
