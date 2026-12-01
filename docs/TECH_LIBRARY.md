# PWA Studio — technical library

Curated third-party tools and references considered for the creative platform and its engineering workflow. Inclusion means evaluated/recommended for a scoped use, not automatically installed or production-approved.

## 004 — Graphify (codebase knowledge graph for studio engineering)

- **Official project:** https://github.com/Graphify-Labs/graphify
- **Active development line:** `v8`
- **PyPI package:** `graphifyy` (double y); **CLI:** `graphify`
- **License files:** Apache-2.0 and MIT are present upstream; inspect the exact pinned release's notices before vendoring.
- **Purpose in PWA Studio:** internal developer/agent tool to map relationships across creative studios, frontend components, FastAPI routes/services, generation jobs, storage, schema and architecture docs.
- **Target areas:** Mini Movie Studio, AI Content & Presenter Studio, Prompt Studio, AI Companion, Voice & Music Studio, Video Editor/Mini Cinema, Media Library and creator gallery.
- **Not for:** customer-facing studio UI, production runtime, security subsystem, moderation/auth replacement, or live monitoring.
- **Safety boundary:** local code-only extraction first; exclude secrets, env files, user data/media, logs, production dumps, build/cache/dependency folders. Keep graph output local or as a reviewed sanitized CI artifact.
- **Decision:** adopt for a developer-side proof of value; do not add to production dependencies or Render. Optional MCP/CI integration only after local evaluation.
- **Implementation note:** see [Graphify Studio Integration](architecture/GRAPHIFY_STUDIO_INTEGRATION.md).

## 005 — Token Economy Engine (internal PWA Studio architecture)

- **Type:** first-party application architecture, not an external package.
- **Purpose:** reduce avoidable AI/provider spend inside creative workflows through minimal context, prompt reuse, measured model routing, safe caching, bounded retries, cost estimates and reconciled credits.
- **Scope:** AI Companion, Prompt Studio, scripts/scenes, Mini Movie Studio, AI Content & Presenter, Voice & Music, Video Editor/Mini Cinema and media workflows.
- **Not a promise:** no guaranteed 80% saving and no assumption that text-token savings reduce image/audio/video charges. Measure each modality and provider separately.
- **Safety boundary:** account-scoped context/cache, no secrets or private media in telemetry, no blind resubmission after ambiguous paid calls, no downgrade of user-selected quality to save money.
- **Decision:** adopt as a staged design; begin with a read-only call-site and telemetry baseline. Do not change production billing, tariffs, provider routing or migrations until separate validation and approval.
- **Implementation note:** see [Token Economy Engine](architecture/TOKEN_ECONOMY_ENGINE.md).
