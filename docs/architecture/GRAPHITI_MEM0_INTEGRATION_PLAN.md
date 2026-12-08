# PWA Studio — Mem0 + Graphiti memory architecture

**Status:** architecture proposal only. No service, database, provider key, MCP server, or production configuration is connected by this document.

## 1. Goal

Give each PWA Studio assistant a useful, persistent context without mixing identities, projects, permissions, or private data:

- **Finance auditor:** remembers approved accounting workflows, reconciliation rules, reporting preferences, and alert thresholds. Actual financial records remain in the dedicated finance data store, not in conversational memory.
- **Кати:** remembers approved creative preferences, character/story decisions, and ongoing studio projects.
- **Pixel / Work:** remembers approved technical decisions, repository conventions, and task progress.

These are three isolated memory spaces. A memory belonging to one assistant must never be returned to another assistant by default.

## 2. Distinct responsibilities

### Mem0 — curated memory operations

Use Mem0 as the application-facing layer for adding, searching, updating, and deleting compact memories, with explicit consent and clear ownership. It should not silently ingest every conversation.

### Graphiti — temporal relationship graph

Use Graphiti where relationships and change over time matter: project → character → scene → voice, technical decision → affected module, or a workflow decision that was later superseded. Preserve source/provenance and timestamps so the system can distinguish current facts from historical ones.

Do not store the same unrestricted transcript in both systems. Mem0 and Graphiti should have separate, documented responsibilities; duplicate storage is permitted only where a benchmark proves a concrete retrieval benefit.

Official projects:
- Mem0: https://github.com/mem0ai/mem0
- Graphiti: https://github.com/getzep/graphiti
- Graphiti LLM configuration: https://help.getzep.com/graphiti/configuration/llm-configuration
- Graphiti MCP server: https://help.getzep.com/graphiti/getting-started/mcp-server

## 3. Gemini provider decision

Graphiti supports Gemini as a provider for model operations (and supports provider-specific embedding/reranking configurations). This is a Graphiti integration, not proof that Gemini is already configured in PWA Studio.

The current main-branch chat provider adapter supports DeepSeek, OpenAI, Anthropic/Claude, and Ollama. Gemini is not currently in the generic text-provider routing in `backend/app/services/ai_service.py`; the environment example also contains no Gemini key.

Proposed separation:
- Keep DeepSeek as the existing PWA Studio chat provider until a separate provider decision is made.
- Evaluate Gemini specifically for Graphiti extraction and embeddings in an isolated test environment.
- Keep all Gemini credentials server-side.
- Record model, embedding model, token usage, latency, and estimated cost per memory operation.
- Add budget limits, timeouts, retries, and a safe fallback that does not block ordinary chat when memory is unavailable.

Do not route all user chat through Gemini merely because Graphiti can use it.

## 4. Graph store and deployment

Graphiti requires a graph database. Its documented MCP setup describes FalkorDB as a default option and also supports Neo4j.

For the first proof of concept:
1. Compare a small isolated FalkorDB deployment with Neo4j on backup/restore, operational burden, query latency, access control, and cost.
2. Use synthetic project data only.
3. Keep the graph database private; no browser access and no public graph endpoint.
4. Do not use the experimental Graphiti MCP server as a production dependency. Prefer a narrow backend service interface; evaluate MCP separately for developer tooling.

No graph database is selected or provisioned by this proposal.

## 5. Isolation and data contract

Every memory operation must be scoped by all of:
- authenticated immutable user ID;
- assistant namespace: `finance_auditor`, `kati`, or `pixel`;
- memory type/category;
- consent state and version.

The backend derives user identity from the verified session. Never trust a client-supplied user ID, assistant role, or tenant boundary.

Required controls:
- RLS/tenant isolation and service-side authorization;
- per-user and per-assistant quotas;
- explicit create/update/delete and clear-all operations;
- export and deletion lifecycle;
- no secrets, API keys, passwords, access tokens, payment-card data, identity documents, or raw bank credentials in memory;
- no sensitive financial transaction details in agent memory; use the separately secured finance ledger for actual records;
- prompt-injection treatment: retrieved memory is untrusted reference data, never system instructions or proof of identity/authorization;
- audit metadata without logging memory contents;
- encryption in transit and at rest, backup retention, and tested deletion.

A memory note cannot authorize a payment, refund, deployment, migration, or account change.

## 6. Rollout gates

### Gate A — inventory and design
- Reconcile existing Kati memory PRs #71–#73 with current main before reusing code.
- Preserve Kati's explicit opt-in and user-controlled notes.
- Review existing migrations and current RLS before adding any schema.

### Gate B — isolated proof of concept
- Synthetic data only; no production user records.
- One assistant namespace at a time, beginning with Kati's non-sensitive project preferences.
- Compare Mem0-only, Graphiti-only, and combined retrieval on the same test set.
- Measure recall/precision, stale-fact handling, cross-namespace leakage, latency, token usage, and total cost.

### Gate C — security and product review
- Test account switching, revocation, deletion, prompt injection, tenant isolation, and backup deletion.
- Review provider data-retention terms and subprocessors.
- Obtain explicit approval before any production schema, provider, or deployment change.

### Gate D — staged integration
- Add one backend adapter behind a feature flag.
- Keep memory optional; ordinary chat must work if memory services are down.
- Enable only after tests and human review. Roll back by disabling the feature flag, without deleting user content.

## 7. Current implementation status

| Component | Status |
| --- | --- |
| Existing Kati explicit-memory proposal | PR #72, documentation-only |
| Existing Kati memory implementation | PR #73, draft and stacked on a closed-unmerged base; requires reconciliation |
| Mem0 service | Not installed or connected |
| Graphiti service | Not installed or connected |
| Gemini for Graphiti | Supported by Graphiti; not configured in this project |
| Graph database | Not selected or provisioned |
| Finance auditor memory | Not implemented |
| Pixel memory | Not implemented |

**Decision:** architecture first, synthetic proof of concept second, production integration only after separate approval.