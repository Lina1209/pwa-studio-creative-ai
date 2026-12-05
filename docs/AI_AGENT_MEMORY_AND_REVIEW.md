# AI coding-agent memory and PR review setup

## Repository memory is now versioned
The root `AGENTS.md` is the portable project brief for coding agents that read repository instructions. It records product goals, safety boundaries, architecture direction, and audit facts that must be revalidated. Keep it concise and update it when a decision or verified project state changes.

## Mem0
Mem0 is an optional cross-session semantic memory service for supported coding agents. It is not required to use this repository's checked-in `AGENTS.md`.

Official integrations currently document Claude Code, Cursor, Codex, and other supported clients. Setup requires the user's own Mem0 Platform account/API key or a self-hosted OpenMemory deployment. Do not put a Mem0 API key in this repository, GitHub Actions logs, browser code, or committed config.

Before enabling hosted Mem0:
1. The repository owner creates a Mem0 account and API key.
2. The owner reviews Mem0's data handling, retention, pricing, and access permissions.
3. Configure the key locally in the chosen agent's secret/environment store.
4. Scope memories to this project and avoid storing secrets, personal data, or raw production records.
5. Verify recall and deletion behavior before using it for team-wide memory.

Official setup references:
- https://docs.mem0.ai/integrations/claude-code
- https://docs.mem0.ai/integrations/cursor
- https://docs.mem0.ai/integrations/codex
- https://docs.mem0.ai/platform/mem0-mcp

## CodeRabbit
A conservative `.coderabbit.yaml` is included at repository root. It defines Russian-language, assertive PR reviews and project-specific review instructions. The CodeRabbit GitHub App must still be installed and authorized by the repository owner from CodeRabbit's website/GitHub; a config file alone does not activate the service.

Install only for this repository (least privilege), then verify the first PR review. CodeRabbit may request read/write access to code, statuses, issues, and pull requests. Review those permissions before authorizing.

## Avoid redundant reviewers at first
Do not install CodeRabbit, Sourcery, and Qodo simultaneously at the outset. They overlap in PR review and may create duplicate comments, checks, cost, and noise. Start with one reviewer, measure finding quality and false positives on a few PRs, then compare another if needed.

- CodeRabbit: chosen first candidate because its repository-level instructions can encode PWA Studio's architecture and security review rules.
- Sourcery: alternative for PR review plus security scanning.
- Qodo Code Review: alternative focused on PR analysis, logic bugs, edge cases, and security.

No third-party review app is authorized merely by committing this file. The repository owner must explicitly install and approve the app.
