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
