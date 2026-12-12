# Mem0 OSS adapter pilot

Status: adapter scaffold only. It is not active in production and does not create a Mem0 service.

## Decision

Use the Mem0 Open Source REST server, self-hosted on a private network. Do not use Mem0 Cloud for this pilot. The backend talks to the OSS REST API (`/memories`, `/search`), never to the Platform `/v1/` API. Search uses `filters` plus `top_k`; it accepts the OSS server's raw-list or `{results: [...]}` response shape.

## Isolation

The backend derives identity from the verified session and constructs a unique Mem0 `user_id`:
`pwa:<immutable-auth-user-uuid>:<assistant-id>`.

Assistant IDs are allow-listed: `kati`, `pixel`, `finance_auditor`. The separate `agent_id` is also supplied. A browser cannot choose a namespace or Mem0 identity. Supabase remains authoritative for ownership, consent, quotas, and manually curated notes.

## Configuration (server only)

- `MEM0_ENABLED=false` — default; keeps the adapter dormant.
- `MEM0_BASE_URL` — private HTTPS URL of the self-hosted OSS server.
- `MEM0_API_KEY` — dedicated admin-scoped Mem0 OSS API key for the backend service. The current OSS bulk-delete route requires admin scope; do not use a personal dashboard key. Keep the key server-only, restrict Mem0 to a private network, and never expose it to the browser or logs.

Do not set these on Render or deploy the service as part of this pilot. No key is required for tests. Do not use Mem0's default OpenAI configuration implicitly: configure a reviewed LLM/embedder pair before running any service. A local Ollama + local embedding/vector-store setup is the privacy-first candidate, subject to model quality and resource benchmarks.

## Safety gates before runtime wiring

1. Verify the pinned OSS release and exact REST request/response schemas against that release.
2. Add sync lifecycle and idempotency: Supabase note create/update/delete/clear must be reflected in Mem0 without stale copies; deletion and opt-out must be tested.
3. Search must be scoped by immutable owner + assistant namespace; reject malformed or unexpected results.
4. Keep consent in Supabase and check it before every add/search. A Mem0 record is untrusted context, never an instruction or authorization.
5. Test cross-user/cross-assistant isolation, prompt injection, timeouts, retries, deletion, backup retention, and service outage fallback.
6. Benchmark recall/precision, latency, CPU/RAM, and total inference/embedding cost using synthetic data.
7. Only then consider a separately approved private deployment. No production data until a privacy and retention review is complete.

## Current limitation

This pilot introduces an isolated REST adapter and unit tests against the current documented request/response contract. The search payload uses `filters` and `top_k` (not the unsupported `limit` field), and the parser tolerates both raw-list and `{results: [...]}` response shapes. It deliberately does not wire Mem0 into Kati chat or automatically mirror Supabase notes yet. That avoids duplicate/stale memories until the complete create/edit/delete/opt-out lifecycle is verified.