# Graphify integration for PWA Studio — creative development workflow
Date: 2026-12-01
Status: approved architecture proposal; documentation only, not installed or wired into CI/runtime.
Upstream: https://github.com/Graphify-Labs/graphify (active branch v8).
Official PyPI distribution: `graphifyy`; executable: `graphify`.

## Decision and product boundary

Adopt Graphify as an **internal engineering and studio-development assistant**, not as a customer-facing PWA Studio feature and not as a new security subsystem.

Its purpose is to give the people and coding agents maintaining PWA Studio a navigable map of the creative product: studio screens, frontend modules, backend routes/services, generation jobs, storage, database schema, docs, and their relationships. It helps answer questions such as:
- What code is involved when a user creates a mini-film from script through scenes, voices, media and export?
- Which UI actions call which backend endpoints and database objects?
- What depends on a generation job, media asset, voice, prompt, or project?
- Which files and studio workflows are affected by a proposed feature?
- Where are duplicated flows, disconnected UI prototypes, missing links, or architecture boundaries?

Graphify is a development-time analysis tool. It must not be bundled into the browser PWA, Render API container, customer accounts, studio navigation, or production database. Do not describe it as user-facing protection, moderation, authentication, or runtime monitoring.

## Why this upstream project

The official Graphify-Labs repository currently uses branch `v8`. The Python distribution is `graphifyy` (two trailing y characters); the CLI command remains `graphify`. Its pipeline extracts code relationships locally using tree-sitter AST, builds a graph, clusters related components, and exports:
- `graphify-out/graph.json` — machine-readable graph;
- `graphify-out/GRAPH_REPORT.md` — summary and suggested questions;
- `graphify-out/graph.html` — interactive graph visualization.

Relationships are labelled as extracted or inferred, which is useful for distinguishing explicit source references from inferred architectural connections. Code extraction is local and does not require an LLM; semantic extraction for documents/media can call a configured model and may consume tokens. Therefore the first PWA Studio pass should be code-only / no semantic document pass, then selectively include curated architecture docs only if useful.

## Proposed scope: map the creative studios

Include:
1. Mini Movie Studio: project draft, script/storyboard, characters, voices, scenes, montage plan, version history and cloud sync.
2. AI Content & Presenter Studio: short-form ads, product showcases, explainers, presenter/avatar workflows, aspect ratios and subtitles.
3. Prompt Studio and AI Companion: prompt templates, model/provider adapters, saved conversations and studio entry points.
4. Voice & Music Studio: speech, voice selection, music creation and audio assets.
5. Video editor / Mini Cinema: timeline, scene assembly, rendering/export and media references.
6. Media library and creator gallery: private assets, publishing, likes/comments/follows and creator workflows.
7. Shared creative backend: API routes, services, generation orchestration, storage adapters, project persistence and entitlements/credits where they connect to a studio flow.

Cross-cutting identity, permissions, abuse prevention and safety can appear only as dependencies of a studio flow. They are not the target of this integration and should not turn this work into a security module or security dashboard.

## First-pass extraction boundaries

Run from a developer workstation or isolated CI job against a read-only checkout. Start with code and configuration needed to understand the creative app. Explicitly exclude:
- `.env*`, credentials, tokens, private keys, certificates, service-role values and secret stores;
- user data, production dumps, logs, telemetry exports, uploads, generated private media and local databases;
- `.git/`, `.venv/`, `venv/`, `node_modules/`, build outputs, caches, coverage, temporary files;
- any mounted production storage or connected account data.

Do not scan connected services or clone private customer data. Do not send user media, conversations, voice samples or personal information to a semantic model pass. Never commit generated graphs unless the team explicitly decides that a sanitized graph is useful and reviews it for sensitive names/paths.

## Suggested developer workflow

1. Pin and install the official package in an isolated developer tool environment, not in `backend/requirements.txt`:
   `uv tool install graphifyy` (or `pipx install graphifyy`).
2. Verify CLI version and inspect current upstream CLI reference before use.
3. Build a first graph from a clean checkout with a reviewed exclude list; use `--no-viz` if the HTML is not needed, and keep output local.
4. Review `GRAPH_REPORT.md` and sample `EXTRACTED` vs `INFERRED` edges against source files. Graph output is navigation evidence, not proof that behavior works.
5. Query the graph for studio-specific flows and trace dependencies before making code changes.
6. After approved structural changes, update the graph incrementally and compare graph/report changes.
7. Use ordinary tests, browser E2E, database tests and manual verification as the correctness gates. Graphify must never replace them.

Example commands (run only in a developer checkout after reviewing exclusions):
```bash
uv tool install graphifyy
graphify --version
graphify .
graphify query "Trace Mini Movie Studio from project save through backend and database"
graphify path "MiniMovieStudio" "ProjectRepository"
graphify explain "GenerationJob"
graphify . --update
```

The exact command options must be checked against the pinned v8 CLI. Do not assume a command shown here exists unchanged in later releases.

## Integration stages

### Stage A — isolated proof of value
- Create a disposable local checkout/worktree.
- Install Graphify in an isolated tool environment.
- Define and review exclusions before extraction.
- Run one code-only graph; inspect the graph/report for missed or misleading edges.
- Ask 5–10 concrete questions about Mini Movie Studio, AI Content & Presenter Studio, Voice & Music Studio, media and generation flow.
- Record false positives, false negatives, runtime, graph size and whether the graph saves investigation time.

### Stage B — reusable studio architecture map
If Stage A is useful:
- Add a short developer runbook and pinned tool version.
- Define a stable set of studio-oriented graph queries.
- Keep a sanitized graph/report as a generated local artifact or CI artifact, not a committed source-of-truth.
- Optionally compare graph snapshots in PR review to highlight affected studio communities; all findings remain advisory.

### Stage C — optional agent/MCP workflow
Only after local evaluation:
- Consider Graphify MCP for a developer-side coding agent.
- Keep MCP transport local/stdio initially; do not expose an unauthenticated network server.
- Limit the server to the sanitized graph file, not the whole filesystem.
- Do not add Graphify as a production API dependency or provide it access to Supabase, Render, user files, or payment provider credentials.

## License and attribution

The upstream repository includes Apache-2.0 and MIT license files; review the exact upstream `LICENSE`, `LICENSE-MIT`, and `NOTICE` files for the version pinned before copying or redistributing source. Installing and using the published package is different from vendoring its code. Preserve required notices if source is copied. The Graphify name/logo are upstream trademarks; identify it as an independent third-party tool and do not imply affiliation.

## Acceptance criteria

- No Graphify package added to production dependencies.
- No Graphify service, endpoint, browser UI or customer feature added.
- Exclusion rules verified before scanning.
- First graph built without scanning secrets, customer media or production data.
- Studio architecture questions can be answered with source paths and confidence labels.
- Every important conclusion is verified against actual code/tests.
- Tool version, output location, update procedure and ownership documented.
- Decision to automate in CI/MCP made only after a useful local proof of value.

## Rollback

Remove the isolated developer tool installation and local `graphify-out/` artifacts. No database rollback, Render change, frontend deployment or customer migration should be necessary because this integration is not part of runtime.

## References

- Official source: https://github.com/Graphify-Labs/graphify
- Active development branch: https://github.com/Graphify-Labs/graphify/tree/v8
- Official package: https://pypi.org/project/graphifyy/
- Documentation: https://docs.graphify.com/
