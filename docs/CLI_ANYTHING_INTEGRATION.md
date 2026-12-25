# CLI-Anything integration plan

## Decision

Integrate **CLI-Anything as an optional development/worker-side automation layer**, not as a dependency of the PWA Studio browser app or its public FastAPI request path.

Upstream: https://github.com/HKUDS/CLI-Anything

CLI-Anything provides agent-oriented command-line harnesses for real desktop/server applications. Its CLI-Hub can discover and install available harnesses. A harness still requires its upstream application and system dependencies; installing a Python package alone does not install LibreOffice, ComfyUI, Ollama, Blender, etc.

## Claude Code integration

A project-scoped Claude Code skill is included at `.claude/skills/cli-hub-meta-skill/SKILL.md`. Claude Code loads project skills from this location when the repository is opened. It gives Claude the upstream CLI-Hub discovery workflow, including search, inspection, capability matrices, preflight, and scoped installation guidance. This is an agent instruction layer; it does not install CLIs or desktop applications by itself.

For a separate Claude Code installation outside this repository, the upstream global installer is:
```bash
npx skills add HKUDS/CLI-Anything --skill cli-hub-meta-skill -a claude-code -g
```
Important distinction: the project-local meta-skill teaches Claude how to discover and use existing CLI-Hub tools. The upstream Claude Code plugin is a separate developer tool for BUILDING new CLI harnesses for GUI applications; it is not required just to use CLI-Hub.

To install that official upstream plugin in Claude Code, run these commands in Claude Code:
```text
/plugin marketplace add HKUDS/CLI-Anything
/plugin install cli-anything@cli-anything
/reload-plugins
```
Then verify with `/help cli-anything`. This installation happens in the user's Claude Code environment, not on GitHub or Render. Do not run the plugin's build commands against the production PWA Studio service. Use a separate working directory/branch and review generated files before committing.

## Safe first phase

1. Keep the existing Vanilla JS frontend, FastAPI backend, Supabase Auth/Postgres/Storage and Render deployment unchanged.
2. Install CLI-Hub only in a dedicated local development environment or isolated worker image:
   ```bash
   python -m venv .venv-cli-anything
   # activate the environment first
   python -m pip install --upgrade pip
   python -m pip install cli-anything-hub
   cli-hub list
   cli-hub search office
   cli-hub search image
   cli-hub search ollama
   ```
3. Inspect each result with `cli-hub info <name>` before installing. Install only the harnesses needed for a concrete workflow; confirm the corresponding upstream application and OS dependencies are present.
4. Candidate harnesses confirmed in the upstream CLI-Hub registry (registry snapshot inspected for this plan):
   - `libreoffice`: create/manipulate ODF and export PDF/DOCX/XLSX/PPTX; requires LibreOffice.
   - `comfyui`: manage image-generation workflows through the ComfyUI REST API; requires a running ComfyUI service.
   - `ollama`: local LLM inference and model management; requires Ollama running at `http://localhost:11434`.
   - `blender`: 3D modeling/animation/rendering; requires Blender >= 4.2.
   - `gimp`, `inkscape`, `krita`: raster/vector/painting workflows; require the corresponding application.
   - `kdenlive` and `shotcut`: video editing/rendering; require the relevant MLT/FFmpeg and application dependencies.

   CLI-Hub's documented commands are `cli-hub list`, `cli-hub search <query>`, `cli-hub info <name>`, `cli-hub install <name>`, `cli-hub launch <name> [args...]`. Prefer `search` and `info` before installing. The harness package alone does not install the required desktop/server application.
5. For agent discovery, the upstream project documents this optional global skill installation:
   ```bash
   npx skills add HKUDS/CLI-Anything --skill cli-hub-meta-skill -g -y
   ```
   This installs tooling for a compatible coding agent; it does not add features to the deployed PWA Studio app.

## Security boundary required before any app integration

- Never expose a general-purpose shell/CLI endpoint to browser users.
- Never pass user-supplied command strings, paths, flags, or environment variables directly to a shell.
- Backend integration, if later justified, must use a fixed server-side allowlist of harness names and subcommands, typed/validated arguments, per-user authorization, job timeouts, resource limits, isolated temporary workspaces, and audit logs.
- Run workers with least privilege and no access to Supabase service-role credentials or AI provider secrets unless a narrowly scoped task explicitly requires them.
- Treat generated files as untrusted: validate MIME/type, size, paths, and output location before storing them in private Storage.
- Do not execute downloaded project files or generated scripts.
- Do not add CLI-Anything, desktop applications, or CLI-Hub to the public frontend bundle or the normal Render web service merely to make them available to agents.

## Phase 2: prove one useful workflow

Choose one concrete internal workflow after reviewing `cli-hub list` and `cli-hub info`, then:
1. install it in an isolated worker/dev environment;
2. run its documented `--help` and a harmless sample operation;
3. add an adapter with fixed commands and validated arguments;
4. add unit tests and an end-to-end test using a temporary output directory;
5. verify tenant isolation, timeouts, cleanup, logging, and private-file handling;
6. only then decide whether to deploy a dedicated worker.

## Phase 3: custom PWA Studio harness (optional)

CLI-Anything can generate a new harness from a software repository. Do **not** point its generator at the live PWA Studio repository and accept broad automatic changes. If a custom harness is needed, prototype against a clean, isolated checkout or a minimal fixture, review every generated file, and keep the harness in a separate package. It must call documented PWA Studio APIs or safe internal adapters; it must not bypass authentication, authorization, moderation, quotas, or ownership checks.

## Acceptance criteria

- Existing frontend, backend, Supabase schema/data, secrets, and production deployment remain unchanged by this tooling-only phase.
- No new public shell endpoint exists.
- One selected harness completes a reproducible sample job in isolation.
- Tests prove invalid commands/arguments are rejected, timeouts are enforced, temporary files are cleaned, and one user's job cannot access another user's files.
- Any future runtime integration is proposed in a separate PR after the proof-of-concept passes.

## Current status

This document records the integration design only. CLI-Hub/harnesses have not been installed on the user's machine or Render, and no runtime feature is claimed as implemented.
