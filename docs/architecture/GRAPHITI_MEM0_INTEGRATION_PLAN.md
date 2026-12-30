# PWA Studio — Mem0 + Graphiti memory architecture

**Status:** architecture proposal with existing application-side memory groundwork. Mem0, Graphiti, a graph database, and an MCP server are not installed or connected by this document. No production provider or database configuration is changed here.

## 1. Goal

Give each PWA Studio assistant useful persistent context without mixing identities, projects, permissions, or private data:

- **Finance auditor:** remembers approved accounting workflows, reconciliation rules, reporting preferences, and alert thresholds. Actual financial records remain in the dedicated finance data store, not conversational memory.
- **Кати:** remembers approved creative preferences, character/story decisions, and ongoing studio projects.
- **Pixel / Work:** remembers approved technical decisions, repository conventions, and task progress.

These are isolated memory spaces. A memory belonging to one assistant must never be returned to another assistant by default.

## 2. Distinct responsibilities

### Mem0 — curated memory operations

Evaluate Mem0 as an application-facing layer for adding, searching, updating, and deleting compact memories, with explicit consent and clear ownership. It must not silently ingest every conversation.

### Graphiti — temporal relationship graph

Evaluate Graphiti where relationships and change over time matter: project → character → scene → voice, technical decision → affected module, or a workflow decision later superseded. Preserve source/provenance and timestamps so the system can distinguish current facts from historical ones.

Do not store the same unrestricted transcript in both systems. Mem0 and Graphiti should have separate documented responsibilities; duplicate storage is permitted only where a benchmark proves a concrete retrieval benefit.

Official projects:
- Mem0: https://github.com/mem0ai/mem0
- Graphiti: https://github.com/getzep/graphiti
- Graphiti LLM configuration: https://help.getzep.com/graphiti/configuration/llm-configuration
- Graphiti MCP server: https://help.getzep.com/graphiti/getting-started/mcp-server

## 3. Current AI provider routing

The current `backend/app/services/ai_service.py` provider adapter contains routing branches for **DeepSeek, OpenAI, Anthropic/Claude, Gemini, and Ollama**. Gemini is therefore supported by the generic text-provider adapter in code; the earlier statement that it was absent from this adapter was incorrect.

This code-level support does **not** prove that a provider key is configured in the live Render environment, that the account has available credit, or that a particular model's price schedule is approved.

Relevant safeguards in the current code/configuration:
- Hosted providers require a server-side API key; Ollama uses its configured server base URL.
- Provider calls pass through the central paid-operation check and text-spend reservation/settlement flow.
- Gemini and Anthropic text requests remain fail-closed until exact model prices are configured.
- Gemini and Anthropic credentials are represented as server-only settings; never expose them to frontend responses.
- Keep DeepSeek as the existing default unless the owner separately approves a provider change.

Before enabling or changing a live provider, verify its key, model, account balance, exact pricing, spending controls, and health in the deployed environment. Do not infer live configuration from source code.

## 4. Graph store and deployment

Graphiti requires a graph database. Its documented MCP setup describes FalkorDB as a default option and also supports Neo4j.

For the first proof of concept:
1. Compare isolated FalkorDB and Neo4j deployments on backup/restore, operational burden, query latency, access control, and cost.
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
- retrieved memory is untrusted reference data, never system instructions or proof of identity/authorization;
- audit metadata without logging memory contents;
- encryption in transit and at rest, backup retention, and tested deletion.

A memory note cannot authorize a payment, refund, deployment, migration, or account change.

## 6. Rollout gates

### Gate A — inventory and design
- Reconcile existing Kati memory PRs #71–#73 with current main before reusing code.
- Preserve Kati's explicit opt-in and user-controlled notes.
- Review existing migrations and current RLS before adding any schema.
- Audit all assistant tool routes and services for server-derived identity, assistant namespace enforcement, and read/write permission boundaries before connecting tools.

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
| Generic text-provider routing | Code supports DeepSeek, OpenAI, Anthropic/Claude, Gemini, and Ollama |
| Live provider credentials and balances | Must be verified in the deployment; not inferred from source |
| Assistant memory groundwork | Backend routes/service and feature flags exist in the repository |
| Assistant memory rollout | Disabled by default; migration and rollout approval are separate gates |
| Mem0 service | Not installed or connected |
| Graphiti service | Not installed or connected |
| Graph database | Not selected or provisioned |
| Finance auditor memory | Not connected as a separate memory service |
| Pixel memory | Not connected as a separate memory service |
| Assistant MCP tools | No production MCP server connected by this proposal |

**Decision:** correct the architecture record first, audit existing assistant routes and permission boundaries second, run a synthetic isolated proof of concept third, and consider production integration only after separate approval.
