# Branch consolidation ledger

Baseline: main and integration/consolidation were identical at 05de3d6064411fde6bec18fc406f292d8c1fd3a6 when this ledger was created.
Policy: do not merge divergent historical snapshots wholesale; preserve main until the inventory and selective integration are complete.

| # | Branch | Finding | Decision |
|---:|---|---|---|
| 1 | audit/ai-cost-settlement-recovery | Large stale divergence; latest change is design-only settlement/recovery document; migration baseline unresolved. | Reference only; no merge |
| 2 | audit/ai-pricing-contract | Large stale divergence; latest change is dated DeepSeek rate-card snapshot. Prices require fresh official verification. | Reference only; no merge |
| 3 | audit/ai-usage-cache-schema-contract | Large stale divergence; latest change proposes cached token schema field; production migration baseline unresolved. | Reference only; no merge |
| 4 | audit/current-project-review-2026-12-01 | Docs-only historical audit based on old main SHA. | Reference only; no merge |
| 5 | audit/finance-integrity-foundation | 798 commits ahead / 407 behind, 283 files changed; massive divergent snapshot. | Reject wholesale; later inspect individual features |
| 6 | audit/full-project-review | 1037 ahead / 409 behind, 162 files changed; latest commit adds WAF rollout preparation only. | Reject wholesale; WAF doc is conditional guidance requiring owner domain/zone |
| 7 | audit/full-repository-branch-map-2026-12-20 | 7 ahead / 54 behind, one documentation file; inventory records 346 branches and old main SHA. | Historical reference only; inventory stale |
| 8 | audit/mainline-followup-2026-11-29 | 5 ahead / 246 behind, five docs-only security reviews; latest documents key-format compatibility and test-harness gaps. | Reference only; revalidate findings against current source |
| 9 | audit/media-library-hardening-2026-12-04 | 4 ahead / 236 behind, one docs-only audit; media library was a placeholder in that historical snapshot; deletion and storage risks need current recheck. | Reference only; no merge |
| 10 | audit/modality-cost-accounting-contract | 52 ahead / 243 behind, 59 files changed; latest commit adds design-only modality cost accounting contract. | Reject wholesale; contract may inform later narrowly scoped design |
| 11 | audit/private-media-deletion-readiness | 49 ahead / 243 behind, 58 files changed; latest audit says deletion worker lacks durable request route, transactional repository/RPC, executable migration and worker. | Reject wholesale; keep deletion feature disabled pending canonical implementation |
| 12 | audit/production-schema-reconciliation-2026-11-30 | 4 ahead / 244 behind, four docs-only files; documents old incompatibility between generator candidate schema and observed live media_assets/generation_jobs. | Historical reference only; verify live schema before any migration |
| 13 | audit/shared-quota-rate-limit-design | 69 ahead / 243 behind, 65 files changed; latest comparison describes historical admission/cost controls whose RPC/migration dependencies are absent from canonical branch. | Reject wholesale; potential future extraction only after schema/test review |
| 14 | audit/studio-inventory-and-safe-roadmap | 20 ahead / 239 behind, one docs-only inventory based on old main SHA. | Historical reference only |
| 15 | audit/supabase-migration-baseline-reconciliation | 54 ahead / 243 behind, 61 files changed; latest document is read-only Supabase grants/storage/routine snapshot from Dec 3. | Reject wholesale; do not copy migrations or change production privileges from this branch |

No production database, secrets, storage objects, provider calls, or deployment settings were changed by this inventory. Old branches are intentionally not deleted.

| 16 | automation/security-scans-and-memory-architecture-2026-12-09 | 4 ahead / 232 behind, 3 files: Dependabot, CodeQL workflow and Graphiti/Mem0 design. | Inspect workflow delta against current CI; do not import memory architecture wholesale |
| 17 | chore/ai-project-memory-coderabbit-2026-12-05 | 4 ahead / 236 behind, 3 files: CodeRabbit config, AGENTS.md and agent-memory guidance. | Small config/docs candidate; defer until current repo instructions and review policy are compared |
| 18 | chore/backend-dependency-minimums-mainline | 1 ahead / 78 behind, requirements.txt only. | Candidate for narrow dependency diff review; no merge until versions/security/tests verified |
| 19 | chore/checkout-v7-current-main | 7 ahead / 79 behind, 7 CI workflow files. | Candidate CI changes, but stale base; compare each workflow to current main before selective transfer |
| 20 | chore/cli-anything-tooling | 5 ahead / 24 behind, 2 docs/skill files. | Optional tooling docs only; no runtime feature, defer |
| 21 | chore/dependency-automation-python-quality-2026-12-05 | 3 ahead / 236 behind, Dependabot, Python quality workflow and Ruff config. | Candidate quality automation; compare with current workflows and run CI before transfer |
| 22 | chore/media-library-isolated-integration-plan-2026-12-04 | 218 ahead / 236 behind, 31 files including media API/services/tests; latest commit is plan doc. | Significant candidate, but stale and stacked; inspect PR/commit-level history and canonical API/schema before selective extraction |
| 23 | chore/rea-web-design-workflow | 6 ahead / 29 behind, 5 files including frontend/index/service worker and CI. | Defer; inspect exact functional changes and origin/ownership before transfer |
| 24 | chore/restore-github-actions-ci-2026-12-08 | 1 ahead / 234 behind, backend-tests workflow only. | Compare workflow against current main; likely superseded CI snapshot, no merge yet |
