# Branch consolidation ledger

Baseline: main and integration/consolidation were identical at 05de3d6064411fde6bec18fc406f292d8c1fd3a6 when this ledger was created.
Policy: do not merge divergent historical snapshots wholesale; preserve main until the inventory and selective integration are complete.
Inventory status: complete; 411 unique non-main branches classified (numbered 1–411). Current-main reconciliation confirms the highest-priority Kati, Pixel, memory, auth, media and Supabase fixes are already present on main; do not cherry-pick duplicates. Selective application change on integration/consolidation: Kati browser speech lifecycle diagnostics, 12-second no-result watchdog, watchdog cleanup on stop/cancel/result/error/end, script cache-busting, and four focused tests. GitHub Actions run 52570698886 (run 2317, “Проверка Кати”) passed all steps including authorization tests, JS syntax, Kati speech tests, Python syntax, and Kati UI checks. Real Android microphone behavior remains unverified. Render production service remains configured to deploy main; production code and schema remain unchanged.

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

| 25 | docs/agent-memory-architecture-2026-12-04 | 298 ahead / 246 behind, 56 files; historical Mem0/Graphiti implementation snapshot. | Reject wholesale; memory remains opt-in and assistant-isolated |
| 26 | docs/ai-content-presenter-studio-2026-12-01 | 2 ahead / 244 behind, two architecture/library docs. | Documentation reference only |
| 27 | docs/ai-provider-memory-alignment | 1 ahead / 24 behind, one Graphiti/Mem0 plan doc. | Reference only; no implementation merge |
| 28 | docs/canonical-community-data-contract-2026-11-30 | 1 ahead / 245 behind, one data contract doc. | Historical reference; revalidate against current community API |
| 29 | docs/character-media-canonical-model-2026-12-04 | 1 ahead / 236 behind, one canonical model doc. | Useful design reference; do not treat as deployed schema |
| 30 | docs/finance-credit-source-of-truth-2026-11-30 | 16 ahead / 245 behind, nine docs-only audit/contract files. | Reference only; financial truth must be checked against live schema |
| 31 | docs/generation-jobs-lifecycle-2026-11-29 | 56 ahead / 246 behind, 38 files including backend services; latest commit adds lifecycle doc. | Reject wholesale; old stacked feature set |
| 32 | docs/generation-jobs-schema-compatibility-2026-12-05 | 401 ahead / 246 behind, 74 files; latest commit is schema compatibility review. | Reject wholesale; high migration/worker risk |
| 33 | docs/generation-reconciliation-evidence-resolution-design-2026-12-05 | 401 ahead / 246 behind, 74 files; same large historical implementation family. | Reject wholesale; design can inform later isolated recovery work |
| 34 | docs/generator-studios-architecture-2026-11-29 | 55 ahead / 246 behind, 37 files with backend services and workflows. | Reject wholesale; inspect individual features only if needed |
| 35 | docs/integration-audit-status-update-2026-12-18 | 1 ahead / 55 behind, one audit document. | Historical checkpoint; compare against current main |
| 36 | docs/integration-branch-audit-2026-12-18 | 2 ahead / 58 behind, one audit document. | Historical checkpoint; no merge |
| 37 | docs/integration-branch-audit-update-2026-12-18 | 1 ahead / 56 behind, one audit document. | Historical checkpoint; no merge |
| 38 | docs/isolated-staging-readiness-2026-12-08 | 418 ahead / 246 behind, 95 files, broad historical staging snapshot. | Reject wholesale; no deployment/migration reuse |
| 39 | docs/kati-microphone-speech-input-design-2026-12-05 | 504 ahead / 246 behind, 95 files; design states browser STT is opt-in, user-reviewed and no raw audio persistence. | Reference only; current real-device recognition still fails and needs runtime diagnosis |
| 40 | docs/kati-reply-audio-status-2026-12-05 | 291 ahead / 246 behind, 45 files. | Reject wholesale; compare only needed audio playback behavior |
| 41 | docs/kati-reply-voice-integration-design-2026-12-05 | 502 ahead / 246 behind, 95 files. | Reject wholesale; historical stack |
| 42 | docs/kati-server-stt-fallback-architecture-2026-12-06 | 1 ahead / 234 behind, one design document. | Reference only; STT paid fallback requires separate approval and budget |
| 43 | docs/kati-voice-and-presence-roadmap | 1 ahead / 245 behind, one roadmap doc. | Reference only |
| 44 | docs/media-upload-api-contract-2026-11-29 | 46 ahead / 246 behind, 31 files including backend upload/privacy services. | Reject wholesale; compare narrow changes to canonical media API |
| 45 | docs/mini-cinema-scene-character-relationship-audit-2026-12-05 | 419 ahead / 246 behind, 79 files. | Reject wholesale; large historical feature snapshot |
| 46 | docs/owner-cabinet-finance-office-architecture-2026-12-12 | 1 ahead / 227 behind, one architecture document. | Reference only; AL stays disabled until authorization/MFA/audit gates pass |
| 47 | docs/owner-finance-office-consolidated-2026-12-11 | 7 ahead / 227 behind, one operations document. | Reference only; no finance activation |
| 48 | docs/owner-operations-office | 16 ahead / 245 behind, three specification/plan docs. | Reference only; not evidence of working owner cabinet |
| 49 | docs/persistence-status-audit-2026-12-23 | 4 ahead / 27 behind, four docs/README files. | Recent and close to main; inspect as useful status reference, not automatic implementation |
| 50 | docs/pixel-work-agent-spec | 2 ahead / 243 behind, two specification docs. | Reference only; explicitly says Pixel Work is not implemented |
| 51 | docs/pixel-work-budget-architecture | 7 ahead / 243 behind, 7 files including dispatcher/policy and tests. | Strong narrow candidate for Pixel planning logic; inspect against current API and ensure no execution/charge capability |
| 52 | docs/pixel-work-durable-admission | 8 ahead / 243 behind, 8 files; durable admission remains design/test plan, no migration/worker/provider execution. | Do not merge wholesale; preserve as future safety requirements |

### Verified design notes from selected branches
- Kati browser speech recognition is intentionally push-to-talk, consented, preview-first, and should not auto-submit. A separate server STT fallback is only a proposal and must not send audio or incur provider cost without approval.
- Pixel Work specification is explicit that the agent is a controlled technical executor, not an autonomous account; its budget and task execution are separate from Kati and customer credits. The dispatcher/policy branch is only a candidate for a safe plan-only stage.

| 53 | docs/pixel-work-isolated-test-plan | 11 ahead / 243 behind, 11 files; same dispatcher/policy/test family plus isolated Postgres and schema docs. | Candidate test/design source only; do not activate execution or merge historical schema |
| 54 | docs/pixel-work-live-schema-mapping | 10 ahead / 243 behind, 10 files; same Pixel Work dispatcher/policy/tests and live schema docs. | Candidate test/design source only; reconcile with current live schema before any migration |

| 55 | docs/pixel-work-live-schema-snapshot | 18 ahead / 243 behind, 14 files including Pixel dispatcher/policy/tests and workflow. | Historical Pixel implementation family; no wholesale merge |
| 56 | docs/pixel-work-migration-baseline-audit | 18 ahead / 243 behind, 13 files, same implementation family. | Reference only; schema baseline must be verified |
| 57 | docs/pixel-work-schema-snapshot | 19 ahead / 243 behind, 14 files, same implementation family. | Reference only; avoid duplicate parallel schema designs |
| 58 | docs/pixel-work-supabase-reconciliation | 9 ahead / 243 behind, 9 files including Pixel services/tests. | Reference only; compare schema mapping before any extraction |
| 59 | docs/premium-media-library-audio-workspace-2026-12-10 | 1 ahead / 232 behind, one architecture doc. | Product design reference only |
| 60 | docs/pwa-studio-block-status-register-2026-12-05 | 283 ahead / 246 behind, 45 files. | Reject wholesale; historical implementation snapshot |
| 61 | docs/render-media-recovery-runbook | 1 ahead / 25 behind, one Render recovery doc. | Potential ops reference; verify current service behavior before use |
| 62 | docs/storage-rollout-readonly-audit-2026-11-29 | 48 ahead / 246 behind, 32 files including backend services. | Reject wholesale; historical stack |
| 63 | docs/studio-integration-authorship-gallery-2026-12-04 | 7 ahead / 236 behind, two docs on integration/creator rights. | Reference only; verify current creator data boundaries |
| 64 | docs/tech-library-gamedev-agent-skills | 2 ahead / 244 behind, two docs. | Optional knowledge-base docs; no runtime merge |
| 65 | docs/tts-provider-strategy-2026-12-01 | 2 ahead / 244 behind, one TTS strategy doc. | Reference only; no provider activation |
| 66 | experiment/graphify-readonly-audit | 6 ahead / 236 behind, one workflow. | Candidate CI workflow; inspect permissions and current workflow status before selective adoption |
| 67 | feat/ai-control-center-readonly-foundation | 5 ahead / 29 behind, 5 files including provider control API/service/tests. | Interesting narrow candidate; verify owner authorization and read-only guarantees before extraction |
| 68 | feat/atomic-ai-budget-admission-2026-11-29 | 26 ahead / 246 behind, 15 files; AI budget admission and tests. | Reject wholesale; valuable design candidate but DB/RPC migration contract must be reconciled |
| 69 | feat/atomic-direct-message-rate-limit-2026-11-29 | 15 ahead / 246 behind, 11 backend files. | Potential narrow security improvement; compare against current rate limits and Supabase client |
| 70 | feat/audio-cleanup-backoff-observability-2026-12-05 | 300 ahead / 246 behind, 57 files. | Reject wholesale; part of stacked audio cleanup worker family |
| 71 | feat/audio-cleanup-lease-wiring-2026-12-05 | 289 ahead / 246 behind, 57 files. | Reject wholesale; lease logic requires canonical worker and schema |
| 72 | feat/audio-cleanup-operator-controls-2026-12-05 | 319 ahead / 246 behind, 65 files. | Reject wholesale; operator controls cannot be detached from full authorization model |
| 73 | feat/audio-cleanup-reconciler-2026-12-05 | 280 ahead / 246 behind, 54 files. | Reject wholesale; stacked worker snapshot |
| 74 | feat/audio-cleanup-worker-entrypoint-2026-12-05 | 310 ahead / 246 behind, 61 files. | Reject wholesale; no worker activation without end-to-end lifecycle tests |

| 75 | feat/character-library-api-ui-2026-12-05 | 437 ahead / 246 behind, 83 files; large stacked implementation with migrations 0012–0027 and generation/audio workers. | Reject wholesale; inspect reusable character library changes separately after current schema review |
| 76 | feat/character-library-generator-context-2026-12-05 | 477 ahead / 246 behind, 89 files; same broad stacked implementation. | Reject wholesale |
| 77 | feat/character-library-version-history-2026-12-05 | 443 ahead / 246 behind, 85 files; same broad stack. | Reject wholesale |
| 78 | feat/character-voice-profile-tts-2026-12-05-v2 | 475 ahead / 246 behind, 89 files. | Reject wholesale; compare isolated character voice changes only |
| 79 | feat/character-voice-profile-tts-2026-12-05 | 477 ahead / 246 behind, same broad stack as v2 family. | Reject wholesale; avoid duplicate voice implementation |
| 80 | feat/community-action-rate-limits-2026-11-29 | 22 ahead / 246 behind, 15 files; includes rate-limit services/tests and migrations 0008/0009. | Security candidate, but migrations are historical and need live schema reconciliation before any selective adoption |
| 81 | feat/editor-storyboard-workspaces | 10 ahead / 71 behind, six files. Branch version of workspace-studio.js is older than main (main contains additional preview behavior); its service worker and index are also behind. | Do not merge; current main supersedes this branch |
| 82 | feat/financial-emergency-controls | 82 ahead / 231 behind, 24 files; modifies credit/provider/token budgets and migrations 0028–0032. | Reject wholesale; high financial integrity risk and migration divergence |
| 83 | feat/gemini-image-usage-cost-accounting-2026-12-05 | 344 ahead / 246 behind, 65 files; large generation/worker stack. | Reject wholesale; inspect only if cost-accounting gap is confirmed in current code |
| 84 | feat/gemini-tts-usage-cost-accounting-2026-12-05 | 343 ahead / 246 behind, 65 files; same stacked generation implementation family. | Reject wholesale |

| 85 | feat/kling-4-omni-adapter | 70 ahead / 219 behind, 30 files including provider, quote, worker and financial controls. | Reject wholesale; paid provider execution and financial schema need explicit approval |
| 86 | feat/kling-owner-account-balance | 11 ahead / 218 behind, 8 files including owner balance API/UI. | Defer; sensitive financial surface and old base |
| 87 | feat/local-audio-analysis | 2 ahead / 35 behind, two files (audio-lab.js and media project-link test). | Small candidate; inspect exact behavior and tests after broader inventory |
| 88 | feat/lockdown-direct-storage-writes-2026-11-29 | 46 ahead / 246 behind, 30 files including storage/security services. | Reject wholesale; selectively inspect storage hardening against current RLS and upload path |
| 89 | feat/lyria-success-cost-accounting-2026-12-05 | 346 ahead / 246 behind, 65 files. | Reject wholesale; large generation stack |
| 90 | feat/media-byte-signature-validation-2026-11-29 | 33 ahead / 246 behind, 24 files including signature validation and upload policy. | Security candidate; verify current upload validation before extraction |
| 91 | feat/media-library-upload-ui-2026-12-07 | 407 ahead / 246 behind, 94 files. | Reject wholesale; stacked media/generation implementation |
| 92 | feat/media-upload-idempotency-2026-12-07 | 402 ahead / 246 behind, 93 files. | Reject wholesale; inspect idempotency logic only if current upload path lacks it |
| 93 | feat/media-upload-validation-foundation-2026-11-29 | 29 ahead / 246 behind, 21 files including upload policy/services and tests. | Security candidate; inspect in combination with branch 90, avoid duplicate implementations |
| 94 | feat/mini-cinema-structured-scenes-characters-2026-12-05 | 429 ahead / 246 behind, 81 files. | Reject wholesale; large stacked feature set |
| 95 | feat/mini-cinema-structured-ui-sync-2026-12-05 | 430 ahead / 246 behind, 81 files. | Reject wholesale; duplicate/parallel mini-cinema stack |
| 96 | feat/owner-generation-reconciliation-2026-12-05 | 400 ahead / 246 behind, 73 files. | Reject wholesale; reconciliation worker and financial risk |
| 97 | feat/owner-generation-reconciliation-ui-2026-12-05 | 395 ahead / 246 behind, 71 files. | Reject wholesale; same reconciliation family |
| 98 | feat/owner-generation-reconciliation-ui-sync-2026-12-05 | 403 ahead / 246 behind, 73 files. | Reject wholesale; same reconciliation family |
| 99 | feat/owner-office-memory-schema-mainline | 69 ahead / 217 behind, 23 files including memory service and schema changes. | Reject wholesale; verify independent assistant memory model in current production before extracting anything |

| 100 | feat/pixel-workspace-context-contract | 0 ahead / 86 behind, no diff; branch fully behind main. | Superseded; no merge |
| 101 | feat/private-media-api-mainline-2026-12-04 | 25 ahead / 237 behind, 17 files including private media API, middleware and workflows. | Candidate security work; review endpoints/RLS/download authorization before selective extraction |
| 102 | feat/private-media-library-ui-mainline-2026-12-04 | 20 ahead / 237 behind, 20 files; backend private media plus UI. | Candidate, but duplicate family with branch 101; compare before any extraction |
| 103 | feat/private-media-preview-download-2026-12-07 | 412 ahead / 246 behind, 94 files. | Reject wholesale; broad historical stack |
| 104 | feat/report-duplicate-cooldown-2026-11-29 | 26 ahead / 246 behind, 18 files; community moderation/report rate limits. | Potential abuse-prevention candidate; inspect current implementation and migration dependencies |
| 105 | feat/reusable-character-library-2026-12-05 | 436 ahead / 246 behind, 83 files. | Reject wholesale; duplicate of character library/generation stack |
| 106 | feat/showfactory-character-library-link | 5 ahead / 221 behind, 3 files. | Candidate integration; check whether current main already links character library into Showfactory |
| 107 | feat/showfactory-character-library-link-verified | 5 ahead / 221 behind, same three files as branch 106. | Duplicate of branch 106; inspect once only |
| 108 | feat/storage-quota-ledger-foundation-2026-11-29 | 43 ahead / 246 behind, 28 files; storage/quota accounting and upload services. | Reject wholesale; financial/storage schema dependencies |
| 109 | feat/verified-gemini-claude-text-pricing | 9 ahead / 30 behind, 7 files including AI provider pricing and tests. | Candidate for narrow pricing review; verify current official rates and provider request path before adoption |
| 110 | feat/video-editor-clip-duration-controls | 5 ahead / 69 behind, 3 files including workspace-studio and test. | Candidate UI feature; compare with current main editor capabilities before extraction |
| 111 | feat/video-editor-interface-shell | 5 ahead / 70 behind, 5 files including editor shell and UX doc. | Candidate UI; current main may already have video-editor-interface, inspect overlap |
| 112 | feat/video-editor-local-trim-preview | 4 ahead / 68 behind, 3 files including local trim preview. | Candidate enhancement; compare with current main and run frontend tests |
| 113 | feat/video-generation-foundation | 47 ahead / 220 behind, 13 files including video generation API/provider. | Reject wholesale; paid generation and schema dependencies |
| 114 | feature/ai-writers-room-integration-2026-12-13 | 9 ahead / 224 behind, 8 files including Writers Room service and tests. | Candidate creative feature; inspect auth, model routing and current Showfactory integration |

| 115 | feature/assistant-memory-clean-mainline-2026-12-11 | 22 ahead / 227 behind, 12 files; memory service and boundary tests. | Candidate only after comparing with migration 0051 and current consent/RLS behavior; no memory auto-enable |
| 116 | feature/assistant-memory-graphify-integration-2026-12-09 | 67 ahead / 232 behind, 21 files including external graph memory/outbox. | Reject wholesale; external memory system requires separate privacy/security review and explicit opt-in |
| 117 | feature/audio-project-link-2026-12-20 | 4 ahead / 48 behind, 3 frontend files. | Small candidate; compare current media project linking and tests |
| 118 | feature/canonical-media-asset-adapter-2026-12-04 | 1 ahead / 236 behind, two files (adapter + tests). | Narrow candidate; verify adapter contract against live media_assets schema |
| 119 | feature/character-library-foundation | 1657 ahead / 246 behind, 253 files. | Reject wholesale; massive historical snapshot |
| 120 | feature/character-library-v1 | 261 ahead / 246 behind, 49 files. | Reject wholesale; superseded by later stacked character library work |
| 121 | feature/character-prompt-continuity | 263 ahead / 246 behind, 49 files. | Reject wholesale; stacked historical snapshot |
| 122 | feature/character-reference-to-image-video | 262 ahead / 246 behind, 49 files. | Reject wholesale; stacked historical snapshot |
| 123 | feature/creative-job-financial-binding | 210 ahead / 231 behind, 67 files. | Reject wholesale; financial binding and generation lifecycle require canonical schema review |
| 124 | feature/generation-history-ui-2026-11-30 | 57 ahead / 244 behind, 27 files. | Reject wholesale; old generation job API/UI stack |
| 125 | feature/generation-job-history-api-2026-11-30 | 47 ahead / 244 behind, 24 files. | Reject wholesale; duplicate generation history family |
| 126 | feature/generation-job-owner-status-api-2026-11-30 | 41 ahead / 244 behind, 21 files. | Reject wholesale; duplicate generation job status family |
| 127 | feature/generation-media-atomic-repository-2026-11-30 | 176 ahead / 244 behind, 61 files. | Reject wholesale; media repository/deletion migrations and worker dependencies |
| 128 | feature/generation-media-cleanup-worker-cycle-2026-11-30 | 139 ahead / 244 behind, 59 files. | Reject wholesale; duplicate worker family, requires full lifecycle verification |
| 129 | feature/generation-media-cleanup-worker-cycle-v2-2026-11-30 | 150 ahead / 244 behind, 57 files. | Reject wholesale; v2 duplicate of branch 128 family |

| 130 | feature/generation-private-ingestion-adapter-2026-11-30 | 145 ahead / 244 behind, 53 files; ingestion adapter + private media/deletion stack. | Reject wholesale; worker/schema dependencies |
| 131 | feature/image-collection-browser | 241 ahead / 246 behind, 45 files. | Reject wholesale; historical image library stack |
| 132 | feature/image-favorites | 231 ahead / 246 behind, 44 files. | Reject wholesale; historical image library stack |
| 133 | feature/image-generation-history-link | 254 ahead / 246 behind, 46 files. | Reject wholesale; historical generation UI stack |
| 134 | feature/image-version-history | 251 ahead / 246 behind, 46 files. | Reject wholesale; historical generation UI stack |
| 135 | feature/kati-bounded-context-2026-12-01 | 27 ahead / 244 behind, 15 files; context service, tests and stacked docs. | Reject wholesale; inspect current Kati context boundaries before extracting |
| 136 | feature/kati-bounded-context-clean-2026-12-01 | 7 ahead / 244 behind, 5 files; smaller context-service variant. | Candidate duplicate of branch 135; inspect once, no merge yet |
| 137 | feature/kati-browser-voice-mvp-2026-12-09 | 53 ahead / 232 behind, 14 files including memory/context changes. | Reject wholesale; browser voice must remain consented and local-first |
| 138 | feature/kati-browser-voice-test | 14 ahead / 255 behind, 3 frontend files. | Historical test branch; compare with merged PR #393 before considering |
| 139 | feature/kati-explicit-memory-stacked-2026-12-01 | 84 ahead / 244 behind, 18 files including prompt-injection tests and memory. | Reject wholesale; preserve explicit consent and isolation |
| 140 | feature/kati-guest-chat-foundation | 49 ahead / 246 behind, 15 files; guest auth/generation/usage changes. | Reject wholesale; inspect only if guest flow currently broken |
| 141 | feature/kati-memory-port-main-2026-12-09 | 42 ahead / 232 behind, 12 files including context/memory. | Reject wholesale; compare with current assistant RLS |
| 142 | feature/kati-russian-live-assistant | 36 ahead / 246 behind, 19 files. | Reject wholesale; historical assistant implementation |
| 143 | feature/kati-test-cors | 192 ahead / 245 behind, 27 files. | Reject wholesale; old CORS/security test stack |
| 144 | feature/kati-user-controlled-memory-2026-12-01 | 9 ahead / 244 behind, 8 files including consent UI and schema tests. | Candidate for review only; current consent UI must be checked against live behavior, never auto-enable |

| 145 | feature/local-mp4-clip-export-2026-12-18 | 31 ahead / 66 behind, 11 files; local MP4 export pipeline, capability checks, renderer, storage and timeline composition tests. | Strong feature candidate; inspect browser codec support, memory/storage bounds, cancellation and real-device export before selective adoption |
| 146 | feature/media-audio-mixer-handoff-2026-12-20 | 2 ahead / 45 behind, 2 frontend files. | Small candidate; inspect exact handoff semantics and preserve existing media selection |
| 147 | feature/media-library-api-foundation-2026-12-04 | 238 ahead / 236 behind, 37 files; backend media API and migrations. | Reject wholesale; historical API/schema stack |
| 148 | feature/media-library-live-video-workspace-2026-12-10 | 126 ahead / 232 behind, 65 files. | Reject wholesale; stacked media and worker implementation |
| 149 | feature/media-library-trash-lifecycle-2026-12-20 | 0 ahead / 43 behind, no diff. | Superseded; no merge |
| 150 | feature/media-trash-safe-2026-12-20 | 14 ahead / 43 behind, 9 files; soft-delete/trash metadata, API, UI and tests. | Security/data-retention candidate; inspect restore/delete authorization and retention before adoption |
| 151 | feature/mem0-adapter-clean-mainline-2026-12-11 | 34 ahead / 227 behind, 17 files; external memory adapter and context service. | Reject wholesale; external memory is not enabled without explicit consent |
| 152 | feature/mem0-assistant-retrieval-graphify-routing-2026-12-10 | 105 ahead / 232 behind, 34 files. | Reject wholesale; graph memory stack and external provider routing require privacy review |
| 153 | feature/mem0-consent-fencing-2026-12-09 | 78 ahead / 232 behind, 24 files. | Reference candidate only; compare consent fencing to current explicit consent/RLS |
| 154 | feature/mem0-kati-oss-adapter-2026-12-09 | 51 ahead / 232 behind, 17 files. | Reject wholesale; external OSS adapter not approved |
| 155 | feature/mem0-outbox-clean-mainline-2026-12-11 | 38 ahead / 227 behind, 20 files. | Reject wholesale; background memory outbox requires explicit consent and worker audit |
| 156 | feature/mem0-outbox-worker-2026-12-09 | 98 ahead / 232 behind, 30 files. | Reject wholesale; background memory worker |
| 157 | feature/mem0-private-gateway-boundary-2026-12-12 | 149 ahead / 227 behind, 43 files. | Reject wholesale; external private gateway/memory integration |
| 158 | feature/mem0-private-worker-clean-mainline-2026-12-12 | 58 ahead / 227 behind, 28 files. | Reject wholesale; external private worker family |
| 159 | feature/mini-cinema-scene-character-links | 268 ahead / 246 behind, 49 files. | Reject wholesale; historical mini-cinema/character stack |

| 160 | feature/owner-finance-legacy-route-gates-2026-12-12 | 43 ahead / 227 behind, 16 files; owner auth and route gating tests. | Security candidate; compare current owner-only finance gates before extraction |
| 161 | feature/owner-finance-mfa-ui-2026-12-12 | 149 ahead / 227 behind, 41 files; MFA UI and owner-finance stack. | Reject wholesale; keep AL disabled until fresh MFA and owner audit are verified |
| 162 | feature/owner-mfa-freshness-2026-12-12 | 8 ahead / 227 behind, 5 files; auth freshness and audit tests. | High-value security candidate; inspect carefully against current auth contract |
| 163 | feature/owner-moderation-access-2026-12-12 | 10 ahead / 227 behind, 7 files; owner moderation gates/audit. | Candidate security patch; inspect owner role validation and audit logging |
| 164 | feature/owner-user-directory-2026-12-12 | 14 ahead / 227 behind, 9 files; owner user directory and audit. | Candidate only after verifying PII access restrictions |
| 165 | feature/owner-workspace-health-snapshot-2026-12-12 | 32 ahead / 227 behind, 16 files. | Reject wholesale; compare API with current health/diagnostics endpoints |
| 166 | feature/owner-workspace-summary-api-2026-12-12 | 7 ahead / 227 behind, 6 files; owner workspace summary. | Candidate; verify owner access and avoid exposing user-private content |
| 167 | feature/owner-workspace-ui-2026-12-12 | 16 ahead / 227 behind, 11 files. | Candidate UI; dependent on secure owner APIs, inspect after backend gates |
| 168 | feature/persistent-image-gallery | 220 ahead / 246 behind, 43 files. | Reject wholesale; historical image gallery stack |
| 169 | feature/personal-image-collections | 237 ahead / 246 behind, 45 files. | Reject wholesale; duplicate image collection stack |
| 170 | feature/pixel-persistent-history-2026-12-09 | 57 ahead / 232 behind, 15 files including conversation/context/memory services. | Candidate only after strict Pixel/Kati separation and current RLS verification |
| 171 | feature/private-image-reference-proxy | 277 ahead / 246 behind, 49 files. | Reject wholesale; historical private media proxy stack |
| 172 | feature/private-media-library-ui-final-2026-12-04 | 29 ahead / 237 behind, 21 files. | Duplicate family of branches 101/102/114; inspect one canonical implementation only |
| 173 | feature/private-media-library-ui-mainline-2026-12-04 | 25 ahead / 237 behind, 20 files. | Duplicate family; do not merge separately |
| 174 | feature/private-media-library-ui-rebased-2026-12-04 | 28 ahead / 237 behind, 21 files. | Duplicate/rebased variant; compare with canonical branch 101 before any extraction |
| 175 | feature/private-media-library-ui-safe-2026-12-04 | 29 ahead / 237 behind, 20 files. | Duplicate private-media UI/API family; no separate merge |
| 176 | feature/private-media-read-api-2026-11-30 | 145 ahead / 244 behind, 50 files. | Reject wholesale; older private-media API/deletion stack |
| 177 | feature/reuse-saved-image-as-reference | 255 ahead / 246 behind, 46 files. | Reject wholesale; historical image-reference stack |
| 178 | feature/showfactory-browser-tests-2026-12-12 | 3 ahead / 226 behind, 2 files; workflow and browser test. | Candidate test-only improvement; compare against current Showfactory tests |
| 179 | feature/showfactory-integrated-workbench-2026-12-12 | 10 ahead / 227 behind, 7 files. | Reject wholesale; current main Showfactory implementation is substantially newer |
| 180 | feature/studio-generators-foundation | 207 ahead / 246 behind, 42 files. | Reject wholesale; historical generation stack |
| 181 | feature/text-credit-billing-2026-12-12 | 16 ahead / 225 behind, 8 files including financial settlement migration 0038. | Reject wholesale; do not alter credits or billing without schema reconciliation and owner approval |
| 182 | feature/unified-generation-foundation | 175 ahead / 245 behind, 24 files. | Reject wholesale; historical generation foundation |
| 183 | feature/video-export-capability-preflight-2026-12-18 | 17 ahead / 66 behind, 7 files; capability preflight/storage and tests. | Candidate reusable tests, but export code should be reviewed as a coherent set with branch 145 |
| 184 | feature/video-export-preflight-and-route-map-2026-12-18 | 1 ahead / 66 behind, one documentation file. | Reference only; no runtime change |
| 185 | feature/video-project-media-link-2026-12-20 | 4 ahead / 51 behind, 4 backend files. | Candidate only if current project media linking is missing; verify auth and generation service |
| 186 | feature/video-result-project-link-2026-12-20 | 5 ahead / 49 behind, 4 backend files; Kling result/worker linkage. | Defer; provider-specific paid generation worker |
| 187 | feature/video-ui-project-handoff-2026-12-20 | 1 ahead / 50 behind, one frontend file. | Small UI candidate; check current handoff behavior |
| 188 | fix/assistant-frontend-cache-bust | 1 ahead / 17 behind, one index.html file. | No merge: main already contains the literal backslash-n script separator defect and current cache versions; inspect only if a distinct cache version delta exists |
| 189 | fix/assistant-memory-panel-selector | 4 ahead / 18 behind, app.js plus workflow. | Potentially relevant to memory-panel/assistant selector bug; inspect exact focused diff against main before adoption |
| 190 | fix/assistant-rls-isolation-0051 | 4 ahead / 2 behind, 3 files; migration 0051 and assertions. | Already applied to the correct Supabase project and included in mainline; do not reapply or merge duplicate migration |
| 191 | fix/atomic-generation-quota-reservations-2026-12-04 | 226 ahead / 246 behind, 48 files. | Reject wholesale; broad historical quota/generation stack |
| 192 | fix/atomic-media-trash-transition | 3 ahead / 42 behind, 2 backend files. | Candidate narrow fix; inspect transactional soft-delete semantics and tests |
| 193 | fix/atomic-message-self-delete-authorization-2026-11-29 | 50 ahead / 246 behind, 33 files. | Reject wholesale; inspect only message self-delete authorization if current defect exists |
| 194 | fix/atomic-moderation-audit-2026-11-29 | 54 ahead / 246 behind, 36 files. | Reject wholesale; large shared moderation/rate-limit stack |
| 195 | fix/audio-cleanup-finalize-fencing-2026-12-05 | 307 ahead / 246 behind, 58 files. | Reject wholesale; worker lifecycle changes require canonical schema and integration tests |
| 196 | fix/audio-generation-processing-failure-recovery-2026-12-05 | 273 ahead / 246 behind, 51 files. | Reject wholesale; generation worker stack |
| 197 | fix/audio-story-auth-guard | 2 ahead / 36 behind, 2 files. | Candidate small auth guard; compare with current project ownership rules |
| 198 | fix/blocked-users-account-switch-isolation | 2 ahead / 72 behind, 2 files. | Candidate security fix; inspect account-switch isolation tests against current auth implementation |
| 199 | fix/character-library-canonical-schema-2026-12-04 | 294 ahead / 246 behind, 55 files. | Reject wholesale; historical schema stack |
| 200 | fix/character-library-grants-ci | 2 ahead / 223 behind, 2 files including migration 0039. | Do not merge duplicate migration; verify current service-role grants already present |
| 201 | fix/character-library-inline-reference-upload | 3 ahead / 222 behind, 2 frontend files. | Candidate small UX improvement; inspect upload authorization and file size/type checks |
| 202 | fix/character-library-service-role-grants | 2 ahead / 223 behind, same migration 0039 family as branch 200. | Duplicate of branch 200; no separate merge |
| 203 | fix/character-library-session-isolation-2026-12-18 | 3 ahead / 62 behind, 3 files including frontend auth test. | Security candidate; inspect account/session switching behavior |
| 204 | fix/character-private-reference-preview-2026-12-06 | 343 ahead / 246 behind, 71 files. | Reject wholesale; large historical character/media stack |

| 205 | feature/owner-user-directory-2026-12-12 | 14 ahead / 227 behind, 9 files; owner directory/auth/audit service. | Defer; owner-only access and fresh MFA need current-route verification |
| 206 | feature/owner-workspace-health-snapshot-2026-12-12 | 32 ahead / 227 behind, 16 files; broad owner UI/auth/workflow. | Reject wholesale; mixed financial and owner controls, stale base |
| 207 | feature/owner-workspace-summary-api-2026-12-12 | 7 ahead / 227 behind, 6 backend files. | Defer; duplicate owner access/auth foundation |
| 208 | feature/owner-workspace-ui-2026-12-12 | 16 ahead / 227 behind, 11 files; UI plus auth. | Reject wholesale; stale auth implementation |
| 209 | feature/persistent-image-gallery | 220 ahead / 246 behind, 43 files. | Reject wholesale; historical generation/migration stack |
| 210 | feature/personal-image-collections | 237 ahead / 246 behind, 45 files. | Reject wholesale; stacked historical image/generation migrations |
| 211 | feature/pixel-persistent-history-2026-12-09 | 57 ahead / 232 behind, 15 files; old memory schema and service changes. | Reject wholesale; superseded by current assistant isolation/RLS 0051 |
| 212 | feature/private-image-reference-proxy | 277 ahead / 246 behind, 49 files. | Reject wholesale; historical character/generation stack |
| 213 | feature/private-media-library-ui-final-2026-12-04 | 29 ahead / 237 behind, 21 files. | Defer; duplicate family with branches 214–216, stale base |
| 214 | feature/private-media-library-ui-mainline-2026-12-04 | 25 ahead / 237 behind, 20 files. | Defer; duplicate family with branches 213, 215, 216 |
| 215 | feature/private-media-library-ui-rebased-2026-12-04 | 28 ahead / 237 behind, 21 files. | Defer; duplicate family; inspect only after current media API/schema audit |
| 216 | feature/private-media-library-ui-safe-2026-12-04 | 29 ahead / 237 behind, 20 files. | Defer; duplicate family; compare against 213/215 before any extraction |
| 217 | feature/private-media-read-api-2026-11-30 | 145 ahead / 244 behind, 50 files incl deletion workers/migrations. | Reject wholesale; historical private-media stack and schema dependencies |
| 218 | feature/reuse-saved-image-as-reference | 255 ahead / 246 behind, 46 files. | Reject wholesale; broad historical image-generation stack |
| 219 | feature/showfactory-browser-tests-2026-12-12 | 3 ahead / 226 behind, 2 files. | Candidate test only; verify against current Showfactory UI before adoption |
| 220 | feature/showfactory-integrated-workbench-2026-12-12 | 10 ahead / 227 behind, 7 files. | Defer; inspect current Showfactory implementation and route availability |
| 221 | feature/studio-generators-foundation | 207 ahead / 246 behind, 42 files. | Reject wholesale; historical provider and migration stack |
| 222 | feature/text-credit-billing-2026-12-12 | 16 ahead / 225 behind, 8 files incl migration 0038. | Reject pending financial-control/schema audit; never apply billing migration from stale branch |
| 223 | feature/unified-generation-foundation | 175 ahead / 245 behind, 24 files incl migrations. | Reject wholesale; historical generation foundation |
| 224 | feature/video-export-capability-preflight-2026-12-18 | 17 ahead / 66 behind, 7 files; export capability tests/modules. | Candidate narrow UI capability checks; compare with current export path |
| 225 | feature/video-export-preflight-and-route-map-2026-12-18 | 1 ahead / 66 behind, one docs file. | Documentation reference only |
| 226 | feature/video-project-media-link-2026-12-20 | 4 ahead / 51 behind, 4 backend files. | Defer; provider-specific video generation and project linkage |
| 227 | feature/video-result-project-link-2026-12-20 | 5 ahead / 49 behind, 4 backend files. | Defer; Kling worker/result changes involve paid provider path |
| 228 | feature/video-ui-project-handoff-2026-12-20 | 1 ahead / 50 behind, one frontend file. | Candidate small UI handoff; verify route and current workflow |
| 229 | fix/assistant-frontend-cache-bust | 1 ahead / 17 behind, one index.html file. | No merge unless cache version differs; current main already has cache versioning |
| 230 | fix/assistant-memory-panel-selector | 4 ahead / 18 behind, app.js plus workflow. | No merge as-is; branch is stale and does not establish the live memory-status/auth issue is fixed |

| 231 | fix/assistant-rls-isolation-0051 | 4 commits, 3 files; migration 0051 and SQL tests. | Already merged/applied as PR #395; do not replay migration |
| 232 | fix/atomic-generation-quota-reservations-2026-12-04 | Comparison API failed; branch is from old generation/quota series. | Hold; no merge without fresh diff and live schema check |
| 233 | fix/atomic-media-trash-transition | 3 commits, 2 files; conditional trash transition tests. | Reject current patch: removes active-state guard from metadata update path |
| 234 | fix/atomic-message-self-delete-authorization-2026-11-29 | 50 ahead / 246 behind, 33 files; broad security stack with migrations 0008–0010 and storage controls. | Reject wholesale; extract only after focused current-code review |
| 235 | fix/atomic-moderation-audit-2026-11-29 | 54 ahead / 246 behind, 36 files; includes prior broad security stack plus migration 0004 audit. | Reject wholesale; stale, migration-heavy |
| 236 | fix/audio-cleanup-finalize-fencing-2026-12-05 | 307 ahead / 246 behind, 58 files; broad generation/audio stack. | Reject wholesale; stale and provider/schema coupled |
| 237 | fix/audio-generation-processing-failure-recovery-2026-12-05 | 273 ahead / 246 behind, 51 files; generation providers/workers/migrations. | Reject wholesale |
| 238 | fix/audio-story-auth-guard | 2 ahead / 36 behind, 2 files; frontend and project-link test. | Already present on current main: guest Audio-to-Story requests are blocked before API calls; no extraction needed |
| 239 | fix/blocked-users-account-switch-isolation | 2 ahead / 72 behind, 2 files; app.js and regression tests. | Already present on current main: blocked-user UI is cleared and async actions are fenced by auth context; no extraction needed |
| 240 | fix/character-library-canonical-schema-2026-12-04 | 294 ahead / 246 behind, 55 files incl migrations 0012–0024. | Reject wholesale; canonical schema family is historical |
| 241 | fix/character-library-grants-ci | 2 ahead / 223 behind, 2 files incl migration 0039 grants. | Hold; duplicate of 243 and migration may already be superseded/applied |
| 242 | fix/character-library-inline-reference-upload | 3 ahead / 222 behind, 2 frontend files. | Candidate UI only; verify current upload endpoint and owner authorization |
| 243 | fix/character-library-service-role-grants | 2 ahead / 223 behind, same migration/workflow as 241. | Duplicate of 241; no separate merge |
| 244 | fix/character-library-session-isolation-2026-12-18 | 3 ahead / 62 behind, 3 files; UI plus auth regression test. | Already present on current main: character library uses session/render generations and abortable requests; no extraction needed |
| 245 | fix/character-private-reference-preview-2026-12-06 | 343 ahead / 246 behind, 71 files; broad private-media/generation stack. | Reject wholesale |
| 246 | fix/character-reference-owner-path-validation-2026-12-18 | 2 ahead / 59 behind, 2 backend files; validates owner-prefixed storage paths. | Already present on current main: character reference storage paths are owner-confined and image-type checked; no extraction needed |
| 247 | fix/cors-browser-preflight-main-2026-12-04 | 1 ahead / 239 behind, one backend main file. | Hold; old CORS change, current middleware/order needs review |
| 248 | fix/cors-preflight-after-auth-2026-12-04 | 1 ahead / 237 behind, same backend main file. | Duplicate CORS family; compare 247 and current middleware, no blind merge |
| 249 | fix/credit-refund-idempotency | 132 ahead / 231 behind, 32 files incl finance migrations 0028–0033. | Reject wholesale; financial ledger/idempotency changes require dedicated audit |
| 250 | fix/durable-audio-storage-cleanup-markers-2026-12-05 | 278 ahead / 246 behind, 52 files; broad generation/audio stack. | Reject wholesale |
| 251 | fix/explicit-assistant-chat-routing | 1 ahead / 6 behind, one app.js change. | Already present on current main: chat payload includes active assistant_id; no extraction needed |
| 252 | fix/financial-job-binding-audit-0035 | 235 ahead / 231 behind, 67 files incl financial migrations 0028–0035. | Reject wholesale; high-risk finance and schema stack |
| 253 | fix/gemini-omni-1-2-pricing-2026-12-05 | 329 ahead / 246 behind, 65 files; stale generation stack plus provider pricing. | Reject wholesale; provider pricing must be current/official |
| 254 | fix/gemini-omni-full-usage-cost-2026-12-05 | 340 ahead / 246 behind, 65 files; same broad stack as 253. | Reject wholesale; duplicate/stale |
| 255 | fix/gemini-tts-2027-pricing-schedule-2026-12-05 | 332 ahead / 246 behind, 65 files. | Reject wholesale; stale provider pricing |
| 256 | fix/gemini-tts-interactions-api | 224 ahead / 246 behind, 42 files; broad generation API/providers. | Reject wholesale |
| 257 | fix/gemini-tts-interactions-contract-2026-12-05 | 321 ahead / 246 behind, 65 files. | Reject wholesale; duplicate stale provider stack |
| 258 | fix/generation-job-route-paths-2026-12-18 | 321 ahead / 246 behind, 69 files; media/generation stack and migrations. | Reject wholesale; route fix buried in stale broad stack |
| 259 | fix/generation-owner-consistent-fks-2026-12-05 | 418 ahead / 246 behind, 78 files incl migration 0025 and integration workflows. | Reject wholesale; migration/schema divergence |
| 260 | fix/generation-quote-replay-conflict-2026-12-04 | 209 ahead / 246 behind, 43 files; generation API and migrations 0012–0017. | Reject wholesale |

| 261 | fix/generation-route-idempotency-video-recovery-2026-12-05 | 253 ahead / 246 behind, 49 files incl generation migrations. | Reject wholesale; stale generation stack |
| 262 | fix/generator-media-legacy-compat-2026-11-30 | 224 ahead / 246 behind, 46 files incl draft migration. | Reject wholesale; legacy adapter is superseded by current media adapter |
| 263 | fix/generator-supabase-secret-headers-2026-12-04 | 214 ahead / 246 behind, 44 files incl Supabase header helper. | Reject wholesale; header normalization already included in PR #396 |
| 264 | fix/guard-media-metadata-lifecycle-race | 2 ahead / 41 behind, 2 backend files. | Already present on current main: metadata updates condition on active deletion status and return conflict on race; no extraction needed |
| 265 | fix/image-quote-and-atomic-limits | 215 ahead / 246 behind, 43 files incl quota migration. | Reject wholesale; stale generation and financial reservation stack |
| 266 | fix/image-speech-ambiguous-submit-2026-12-05 | 386 ahead / 246 behind, 69 files incl provider submission and migrations. | Reject wholesale; broad provider/worker changes |
| 267 | fix/katarina-chat-switcher-recovery | 2 ahead / 19 behind, 2 frontend files. | Do not merge; belongs to separate Katarina project context |
| 268 | fix/katarina-memory-consent-cors | 1 ahead / 21 behind, backend CORS change. | Do not merge; Katarina-specific branch |
| 269 | fix/katarina-memory-service-role-guard | 3 ahead / 20 behind, migration 0050 and SQL tests. | Do not merge; Katarina-specific memory guard, preserve project separation |
| 270 | fix/kati-canonical-name | 4 ahead / 245 behind, backend and identity doc. | Defer; stale and not needed to address current voice/selector defects |
| 271 | fix/kati-card-cache-refresh-2026-12-29 | 2 ahead / 10 behind, index.html and sw.js. | Superseded by current main: app.js cache version is newer and shell cache is v48; no merge |
| 272 | fix/kati-card-stays-visible-2026-12-29 | 2 ahead / 11 behind, app.js and Pixel handoff test. | Already present on current main: assistant message rendering preserves the companion card; no extraction needed |
| 273 | fix/kati-companion-visibility-2026-12-29 | 3 ahead / 12 behind, app.js/index.html/sw.js. | Already present on current main: Kati/Pixel context and preview tools are correctly scoped to Pixel; no extraction needed |
| 274 | fix/kati-guest-chat-rebased | 183 ahead / 245 behind, 28 files incl guest chat migration. | Reject wholesale; old guest-chat and schema stack |
| 275 | fix/kati-history-account-race-current-main | 2 ahead / 74 behind, app.js and regression test. | Already present on current main: history requests are fenced by user, auth generation and assistant-space generation; no extraction needed |
| 276 | fix/kati-memory-status-refresh-2026-12-29 | 3 ahead / 9 behind, app.js/index.html/sw.js. | Already present on current main: initial authenticated session refresh invokes Kati memory status without enabling consent; no extraction needed |
| 277 | fix/kati-realtime-cancel-state | 179 ahead / 245 behind, 25 files incl paid realtime voice quota migration. | Reject wholesale; no paid voice activation without approval |
| 278 | fix/keep-estimates-out-of-actual-provider-cost-2026-12-05 | 255 ahead / 246 behind, 49 files incl quota/generation stack. | Reject wholesale |
| 279 | fix/lyria-stateless-ambiguous-submit-2026-12-05 | 377 ahead / 246 behind, 65 files; provider/worker stack. | Reject wholesale |
| 280 | fix/media-download-byte-cap-2026-12-01 | 144 ahead / 244 behind, 50 files; private media deletion and worker architecture. | Reject wholesale; deletion worker schema not proven live |


| 281 | fix/media-library-auth-race-current-main | 5 ahead / 76 behind; 3 files: media-library.js, auth regression test, backend-tests workflow. | Already present on current main: media list requests and stale previews are session/generation fenced; no extraction needed |
| 282 | fix/media-library-detail-session-guard-2026-12-18 | 3 ahead / 63 behind; media-library.js + auth test. | Already present on current main: detail preview generation is invalidated on close/account change; no extraction needed |
| 283 | fix/media-library-schema-auth-compat-2026-12-06 | 306 ahead / 246 behind, 54 files incl historical migrations 0012–0024. | Reject wholesale; stale broad schema/generation stack |
| 284 | fix/media-library-size-metadata-2026-12-07 | 414 ahead / 246 behind, 90+ files incl migrations 0012–0026. | Reject wholesale; broad historical media/generation stack |
| 285 | fix/media-links-sql-dollar-quote-2026-12-04 | 224 ahead / 236 behind, 32 files incl proposed schema migrations. | Reject wholesale; SQL quoting fix buried in stale media schema stack |
| 286 | fix/media-metadata-private-state-preservation-2026-12-18 | 5 ahead / 57 behind; service + focused test only. | Candidate narrow privacy-state preservation fix; verify semantics against current metadata service |
| 287 | fix/media-preview-http-range-2026-12-08 | 419 ahead / 246 behind, broad historical stack incl migrations. | Reject wholesale; preview change buried in stale broad stack |
| 288 | fix/media-preview-range-hardening-current-main | 2 ahead / 77 behind; preview service + focused test only. | Already present on current main: oversized ranges are bounded and upstream must honor range requests; no extraction needed |
| 289 | fix/media-upload-ambiguous-failure-cleanup-2026-12-01 | 143 ahead / 244 behind, 40+ files incl deletion worker/outbox architecture. | Reject wholesale; do not introduce unverified deletion worker/schema |
| 290 | fix/media-upload-auth-switch-guard-2026-12-18 | 3 ahead / 65 behind; media-library.js + auth regression test. | Already present on current main: uploads are pinned to originating session and aborted on account change; no extraction needed |
| 291 | fix/media-upload-reliability-2026-12-07 | 398 ahead / 246 behind, broad backend/media/migration stack. | Reject wholesale; stale broad reliability snapshot |
| 292 | fix/mem0-retrieval-post-consent-check-2026-12-11 | 111 ahead / 232 behind; memory worker, migrations, workflows, docs. | Reject wholesale; preserve current consent/RLS baseline; re-implement only if current-code audit proves gap |
| 293 | fix/memory-consent-read-isolation | 2 ahead / 5 behind; memory service + focused test. | Already present on current main: disabled memory consent prevents notes from being fetched; no extraction needed |
| 294 | fix/message-profile-cache-account-isolation | 2 ahead / 73 behind; app.js + regression test. | Already present on current main: message profile cache is viewer-scoped and invalidated on identity change; no extraction needed |
| 295 | fix/migration-0022-legacy-character-compat-2026-12-07 | 367 ahead / 246 behind, 60+ files incl historical migration chain. | Reject wholesale; migration 0022 legacy compatibility not replayed |
| 296 | fix/mini-cinema-character-handoff-asset-ids-2026-12-06 | 345 ahead / 246 behind, 50+ files incl historical generation migrations. | Reject wholesale; stale broad mini-cinema/generation stack |
| 297 | fix/movie-archived-character-continuity-2026-12-07 | 349 ahead / 246 behind, 50+ files incl historical generation stack. | Reject wholesale; continuity fix buried in stale broad snapshot |
| 298 | fix/movie-cloud-account-race-current-main | 2 ahead / 75 behind; app.js + focused backend contract test. | Candidate narrow account-switch race fix; compare with 299/300 before extraction |
| 299 | fix/movie-cloud-account-switch-guard-2026-12-06 | 3 ahead / 234 behind; app.js + focused backend contract test. | Candidate but stale duplicate family; compare against 298/300, no wholesale merge |
| 300 | fix/movie-cloud-post-await-account-guard-2026-12-07 | 347 ahead / 246 behind, 50+ files incl historical generation migrations. | Reject wholesale; account guard buried in stale broad stack |


| 301 | fix/movie-history-deep-snapshot-2026-12-07 | 418 ahead / 246 behind, 70+ files incl historical migrations. | Reject wholesale; snapshot fix buried in stale broad media/generation stack |
| 302 | fix/movie-history-deep-snapshot-2026-12-18 | 2 ahead / 61 behind; app.js + focused backend contract test. | Candidate narrow history snapshot fix; compare current implementation before extraction |
| 303 | fix/movie-sync-account-guards | 2 ahead / 255 behind; app.js only. | Defer; stale account-guard snapshot, superseded candidate family 298/299 |
| 304 | fix/owner-finance-gate-test-dependency-2026-12-18 | 43 ahead / 227 behind, 16 files incl owner auth and finance APIs. | Reject wholesale; owner/finance security changes require isolated current-main audit |
| 305 | fix/owner-safe-quota-attachment-2026-12-05 | 256 ahead / 246 behind, broad quota/provider stack and migrations. | Reject wholesale; no financial/quota migration replay |
| 306 | fix/pg17-workflow-paths-2026-12-04 | 8 ahead / 239 behind; one PostgreSQL workflow. | Defer; verify current CI path and runtime image before adopting |
| 307 | fix/pixel-moderation-storage-retry-2026-12-29 | 2 ahead / 7 behind; moderation service + focused retry test. | Already present on current main: GET-only retries with writes never replayed and failures fail closed; no extraction needed |
| 308 | fix/private-media-preview-route-2026-12-08 | 415 ahead / 246 behind, broad backend/media/migration stack. | Reject wholesale; preview route buried in stale stack |
| 309 | fix/private-media-protected-preview-2026-12-06 | 340 ahead / 246 behind, broad backend/media stack. | Reject wholesale; protected preview requires current route/RLS audit |
| 310 | fix/provider-cost-persistence-failures-2026-12-05 | 367 ahead / 246 behind, broad provider/audio cleanup/quota stack. | Reject wholesale; no worker or financial changes from historical snapshot |
| 311 | fix/pwa-history-katarina-filter | 1 ahead / 3 behind; app.js only. | Already superseded by merged PR #394; do not reapply |
| 312 | fix/quote-replay-job-fallback-2026-12-05 | 259 ahead / 246 behind, broad generation quota migrations. | Reject wholesale; financial replay behavior not adopted |
| 313 | fix/restore-assistant-chat-voice-pixel-2026-12-29 | 10 ahead / 1 behind; app.js, Supabase REST helper, Kati speech module + tests. | Already present on current main: all five changed files match the main snapshot; no extraction needed. Android speech recognition still requires real-device verification |
| 314 | fix/separate-kati-from-katarina | 17 ahead / 15 behind; broad assistant/memory/finance stack. | Reject wholesale; project separation already enforced by PR #394/#395; do not import finance changes |
| 315 | fix/shared-supabase-service-headers-2026-12-04 | 9 ahead / 236 behind; 8 files incl Supabase REST helper and tests. | Superseded by merged PR #396 header normalization; no merge |
| 316 | fix/short-lived-quota-reservations-2026-12-05 | 264 ahead / 246 behind, broad quota/provider migrations. | Reject wholesale; financial schema not verified for production |
| 317 | fix/storage-exports-owner-rls | 7 ahead / 24 behind; migration 0048 + assertions + workflow. | Defer pending live schema/RLS audit; never apply migration based on branch alone |
| 318 | fix/supabase-key-compat-2026-11-23 | 441 ahead / 334 behind, 100+ files and historical schema. | Reject wholesale; key compatibility fix superseded by PR #396 |
| 319 | fix/supabase-migration-version-order-2026-12-18 | 2 ahead / 63 behind; one migration file rename/change. | Defer; inspect migration history and production ledger before any filename/order change |
| 320 | fix/supabase-secret-key-headers-2026-11-29 | 9 ahead / 246 behind; shared Supabase helper family. | Superseded by PR #396; no merge |


| 321 | fix/supabase-service-key-headers-2026-12-07 | 396 ahead / 246 behind, broad historical backend/migration stack. | Superseded by PR #396; no merge |
| 322 | fix/unique-community-identities | 4 ahead / 333 behind; app/profile service/UI + migration 0010. | Defer; identity uniqueness requires current production constraint audit; do not replay migration |
| 323 | fix/validate-gemini-tts-audio-container-2026-12-05 | 263 ahead / 246 behind, broad quota/provider stack. | Reject wholesale; audio validation must be rechecked against current provider contract |
| 324 | fix/video-ambiguous-submit-reconciliation-2026-12-05 | 371 ahead / 246 behind, broad worker/quota stack. | Reject wholesale; no worker or financial migration adoption |
| 325 | fix/video-export-single-flight-2026-12-18 | 33 ahead / 66 behind; video export modules, UI and tests. | Candidate feature family but substantially behind; compare module-by-module with current workspace and run export tests before extraction |
| 326 | fix/video-generation-recovery-guard-2026-12-04 | 223 ahead / 246 behind, broad quota/provider stack. | Reject wholesale; recovery guard buried in stale snapshot |
| 327 | fix/video-recovery-ui-visibility-2026-12-04 | 232 ahead / 246 behind, broad UI/quota stack. | Reject wholesale; stale generation recovery architecture |
| 328 | fix/video-timeline-ci-coverage-2026-12-18 | 32 ahead / 66 behind; same export/timeline files as 325. | Duplicate candidate family with 325; compare tests only, no duplicate merge |
| 329 | integration/ai-admission-contract | 68 ahead / 243 behind, broad admission/media/security changes and PG17 fixtures. | Reference only; stale integration bundle, no wholesale merge |
| 330 | integration/canonical-studio-assembly | 472 ahead / 243 behind, 200+ files incl extensive proposed financial/generation migrations. | Reject wholesale; broad unverified product/financial architecture |
| 331 | integration/clean-review | 719 ahead / 407 behind, 200+ files and migration history through 0098. | Reject wholesale; unrelated historical platform snapshot |
| 332 | integration/consolidated-auth-hardening-2026-12-04 | 3 ahead / 239 behind; auth service + tests + workflow. | Defer; compare security behavior to current auth before any narrow extraction |
| 333 | integration/consolidation | 19 ahead / 0 behind; ledger only. | Active consolidation branch; retain as sole integration branch |
| 334 | integration/creative-core-pg17-contracts | 43 ahead / 243 behind; CI contracts, audit docs and PG17 fixtures. | Reference only; no production code/migration changes |
| 335 | integration/creative-studio-financial-authorship | 230 ahead / 231 behind, broad media and financial migrations 0028–0035. | Reject wholesale; financial/ownership changes require separate audited design |
| 336 | integration/deepseek-cache-usage-normalization | 64 ahead / 243 behind; broad AI pricing, media, Supabase and PG17 contracts. | Reference only; provider metering must be verified against live contract |
| 337 | integration/dependency-refresh-2026-12-18 | 1 ahead / 66 behind; backend requirements only. | Candidate dependency diff; inspect lock/dependency compatibility and run full backend suite |
| 338 | integration/docs-strategy-bundle | 40 ahead / 243 behind; audit docs, workflows, Supabase helper family. | Reference only; helper changes superseded by PR #396 |
| 339 | integration/financial-creative-foundation | 133 ahead / 231 behind; broad creative ownership, wallet, finance and migrations 0028–0035. | Reject wholesale; no financial schema or paid workflow changes |


| 340 | integration/generators-current-main-2026-11-30 | 20 ahead / 244 behind; limited admission/provider contract tests and historical inventory docs. | Reference only; stale baseline, no merge |
| 341 | integration/graphify-refresh-mcp-2026-12-09 | 6 ahead / 232 behind; read-only audit workflow and docs. | Optional tooling reference; no product-code merge |
| 342 | integration/image-generator-ui-2026-12-08 | 53 ahead / 232 behind; image UI plus extensive media services and migrations 0013–0027. | Reject wholesale; UI changes entangled with stale media schema stack |
| 343 | integration/image-quote-media-link-2026-12-08 | 27 ahead / 232 behind; media services and historical migrations 0013–0027. | Reject wholesale; quote/media migration chain not replayed |
| 344 | integration/kati-context-and-identity | 41 ahead / 243 behind; context service, Kati identity docs, PG17 fixtures. | Reference only; stale identity/context bundle |
| 345 | integration/kati-pixel-finance-2026-12-17 | 83 ahead / 68 behind; memory, auth, owner accountant, finance APIs and migrations 0044–0045. | Reject wholesale; preserve AL owner-only gate and consent; memory baseline now differs |
| 346 | integration/media-library-clean-2026-12-08 | 2 ahead / 233 behind; Supabase REST/service helper family. | Superseded by PR #396; no merge |
| 347 | integration/media-schema-foundation-2026-12-08 | 1 ahead / 232 behind; historical migrations 0013–0025. | Reject; migration-only stale baseline |
| 348 | integration/memory-migration-chain-tests-2026-12-09 | 62 ahead / 232 behind; media/generation migrations plus old memory migration 0012 and namespace migration. | Reject wholesale; do not replay historical memory/schema chain |
| 349 | integration/music-studio-workspace-2026-12-09 | 100 ahead / 232 behind; broad media, character, image and music workspace stack with migrations. | Reject wholesale; broad stale feature bundle |
| 350 | integration/private-media-api-backend-slice | 60 ahead / 243 behind; backend media APIs, shared services, PG17 audit docs. | Reference only; backend slice predates current auth/header fixes |
| 351 | integration/private-media-character-library-2026-12-06 | 321 ahead / 246 behind; broad character/media/provider stack and historical migrations. | Reject wholesale; no migration replay |
| 352 | integration/private-media-library-frontend | 50 ahead / 243 behind; shared backend service family, frontend, audit docs. | Reference only; overlapping stale backend slice |
| 353 | integration/private-media-library-frontend-v2 | 53 ahead / 243 behind; same backend/media family plus UI contract. | Duplicate of 352 family; no wholesale merge |
| 354 | integration/private-media-upload-recovery-2026-12-08 | 6 ahead / 232 behind; media recovery services and migrations 0013–0026. | Reject wholesale; worker/reconciliation schema not proven live |
| 355 | integration/pwa-studio-media-final-2026-12-10 | 127 ahead / 232 behind; media/character UI, services and migrations 0013–0027. | Reject wholesale; stale media release snapshot |
| 356 | integration/pwa-studio-media-final-check-2026-12-10 | 146 ahead / 232 behind; same broad media stack plus additional tests/docs. | Duplicate release family; reject wholesale |
| 357 | integration/pwa-studio-media-release-2026-12-10 | 143 ahead / 232 behind; same broad media release family. | Duplicate release family; reject wholesale |
| 358 | integration/pwa-studio-media-verified-2026-12-10 | 138 ahead / 232 behind; same broad media release family. | Duplicate release family; reject wholesale |
| 359 | integration/reconciliation-2026-11-30 | 9 ahead / 245 behind; Supabase helper family and tests. | Superseded by PR #396; no merge |


| 360 | integration/studio-launch-workbench-2026-12-04 | 0 ahead / 236 behind; identical to ancestor of main. | No changes to adopt |
| 361 | integration/supabase-rest-header-slice | 22 ahead / 243 behind; shared Supabase REST helper/service family. | Superseded by PR #396; no merge |
| 362 | integration/supabase-rest-header-slice-v2 | 41 ahead / 243 behind; same helper family plus stale admin audit/PG17 docs. | Superseded by PR #396; no merge |
| 363 | integration/video-timeline-composition-2026-12-18 | 34 ahead / 66 behind; same video export/timeline modules as branches 325/328. | Duplicate candidate family; compare against current modules, no duplicate merge |
| 364 | katarina/assistant-ui-routing | 14 ahead / 23 behind; Katarina routing and migration 0049. | Never merge; separate Katarina project boundary |
| 365 | katarina/isolated-pixel-rollout | 6 ahead / 22 behind; assistant routing backend changes. | Never merge; branch is under Katarina namespace and conflicts with PWA assistant ownership boundary |
| 366 | katarina/sync-history-20261226 | 6 ahead / 23 behind; Katarina history docs and migration 0049. | Never merge; separate Katarina history/data |
| 367 | pixel-work-live-compatibility-plan | 1 ahead / 243 behind; readiness document only. | Reference only; Pixel execution remains gated |
| 368 | pixel-work-policy-prototype | 6 ahead / 243 behind; dispatcher/policy prototype and tests. | Defer; no autonomous Pixel execution until live compatibility and owner safety gates pass |
| 369 | planning/ai-studio-launch-readiness | 3 ahead / 15 behind; launch plan document only. | Reference only |
| 370 | preview/kati-mic-isolated-2026-12-06 | 539 ahead / 246 behind; huge historical stack incl speech, quota, workers and migrations. | Reject wholesale; microphone feature must be extracted from current-main focused branch only |
| 371 | proposal/generation-jobs-outbox-postgres17-2026-11-30 | 30 ahead / 244 behind; proposed worker/outbox schema and PG17 tests. | Reference only; proposals are not production migrations |
| 372 | proposal/generation-media-asset-commit-2026-11-30 | 66 ahead / 244 behind; proposed media commit/cleanup migrations. | Reference only; do not apply proposal migrations |
| 373 | proposal/kati-explicit-memory-2026-12-01 | 1 ahead / 244 behind; memory design document only. | Reference only; current consent/RLS baseline takes precedence |
| 374 | research/doitong-provider-evaluation | 6 ahead / 231 behind; provider evaluation docs and prototype. | Research only; no provider activation |
| 375 | security/atomic-community-rate-limits | 8 ahead / 229 behind; rate-limit service, tests and migration 0036. | Defer pending live schema/traffic behavior audit; do not apply migration from branch |
| 376 | security/auth-hardening-review-2026-11-30 | 6 ahead / 244 behind; auth service + tests. | Defer; compare with current auth implementation before selective extraction |
| 377 | security/community-access-regression-tests | 1 ahead / 230 behind; focused regression test only. | Candidate test-only addition after confirming current route contract |
| 378 | security/finance-safe-defaults | 7 ahead / 228 behind; financial defaults migration 0037 and assertions. | Defer; finance schema is protected and migration not proven applied/live |


| 379 | security/owner-admin-uuid-only | 6 ahead / 24 behind; auth/config/messaging + focused tests. | Candidate security hardening; compare against current auth and admin identity contract before extraction |
| 380 | security/shared-abuse-controls-design-2026-11-30 | 2 ahead / 244 behind; design docs only. | Reference only |
| 381 | test/admin-audit-append-only-postgres-2026-12-05 | 406 ahead / 246 behind; broad audio cleanup/quota/provider stack plus audit test. | Reject wholesale; audit test can be re-authored against current schema if needed |
| 382 | test/admin-route-authorization-contract | 35 ahead / 243 behind; authorization test workflow and historical audit docs. | Reference only; test contract stale |
| 383 | test/ai-admission-pg17-reservation-lifecycle | 73 ahead / 243 behind; broad admission, pricing, media, security and PG17 fixture bundle. | Reference only; no wholesale merge |
| 384 | test/ai-generation-api-contracts | Focused API tests are already present on current main; branch snapshot is stale. | Superseded by main; no merge |
| 385 | test/audio-cleanup-idempotent-retries-2026-12-05 | 282 ahead / 246 behind; broad quota/provider/audio worker stack. | Reject wholesale; no worker/schema adoption |
| 386 | test/audio-cleanup-lease-contract-main-2026-12-05 | 4 ahead / 236 behind; lease test plus historical worker migration. | Defer; migration 0020 must not be replayed without live-schema proof |
| 387 | test/audio-cleanup-postgres-lease-contract-2026-12-05 | 288 ahead / 246 behind; broad audio worker/quota stack. | Reject wholesale |
| 388 | test/audio-cleanup-postgrest-contract-2026-12-05 | 11 ahead / 236 behind; audio cleanup tests plus migration 0020. | Defer; old worker contract and schema not proven current |
| 389 | test/audio-library-roundtrip-browser | 4 ahead / 40 behind; two test files changed, but the media-library-auth file is byte-identical to current main. The audio project-link file is stale: it omits two tests already on main and uses the obsolete audio preview visibility assertion (main checks the Blob URL). | Do not merge; no unique tests to transfer, and importing the branch would regress the current audio preview assertion. Current main already contains the stronger suite. |
| 390 | test/audio-media-project-link-contract-2026-12-20 | 1 ahead / 50 behind; branch adds only an older 4-test version of tests/frontend/audio-media-project-link.spec.js. Current main has 7 tests, including imported Blob save, guest API guard, and private in-browser audio analysis. Branch file is a strict subset and would regress coverage. | Do not merge; current main already contains the stronger suite and CI wiring from PR #399. |
| 391 | test/audio-storage-service-roundtrip-2026-12-05 | 269 ahead / 251 behind; 50 changed files across app.js, backend routes/providers/services, workflows, tests and migrations 0012–0019. Music/speech storage roundtrip tests depend on generation_quota.py, music_service.py and speech_service.py, none of which exist on current main; migration 0018 and its reservation RPCs are also absent from current main. Branch uses a paid Gemini tier setting and legacy quota/quote-claim path. | Reject wholesale and do not transplant tests/migrations independently. Requires a separately scoped product/provider decision and fresh schema/security design; no production changes. |
| 392 | test/audio-upload-signature-coverage-2026-12-20 | 1 ahead / 54 behind; compare reports one modified file, backend/tests/test_media_upload_service.py. Branch and main blob SHA are both 2a1cef37bcb92c4c4cbb20790bce27bd09b5fa00; byte-identical, including storage failure, ambiguous timeout recovery and empty metadata response tests. | Already present on main; no merge or code changes. |
| 393 | test/creative-core-pg17-fixture | 51 ahead / 250 behind; adds a standalone PostgreSQL 17 CI workflow, synthetic schema fixtures/contracts for studio, assistant, community, Storage and trigger/quota boundaries, plus read-only live-schema provenance reports. Fixtures explicitly use disposable synthetic data and local PostgreSQL only. Provenance reports document material drift and unknown origins in live Supabase schema, and explicitly prohibit migration replay; their snapshot is dated 2026-12-03 and is historical. | Keep as audit/reference evidence only; do not merge the branch or wire its stale synthetic schema into production CI. Re-run/reconcile against current main and fresh read-only catalog evidence before using tests to validate live contracts. No Supabase or production changes. |
| 394 | test/full-historical-migration-replay-2026-12-05 | 419 ahead / 254 behind; 70+ files spanning legacy frontend/backend generator services, audio-cleanup workers/reconciliation, quota/quote claims, CI workflows, tests and migrations 0012–0025. Workflow replays a historical chain only into disposable local PostgreSQL 16, not production; however the chain depends on `generation_jobs`, which the dated compatibility review explicitly found absent from the designated live Supabase project. Several service paths/migrations are absent from current main and use the older provider/quota design. | Reject wholesale. Preserve compatibility review as warning/reference; do not replay or apply migrations, and do not transfer worker/admin retry RPCs without a new schema contract, actor authorization review, fresh disposable integration tests and explicit approval. No production changes. |
| 395 | test/full-migration-chain-2026-12-07 | 379 ahead / 255 behind; 70+ files across legacy frontend/backend media and generation services, 4 CI workflows, tests, and migrations 0012–0025. Full-chain workflow replays 25 historical migrations only into disposable PostgreSQL 16; separate 0022 compatibility workflow also uses disposable PostgreSQL. Includes upload-body middleware/tests and character/media canonicalization, but depends on legacy `generation_jobs`/media schema and historical migration order; dated audit records material drift from live Supabase and unknown migration provenance. | Reject wholesale. Preserve migration/character compatibility reports as historical reference only; do not replay/apply migrations or transplant services/middleware without fresh main-based review, current schema contract, and focused tests. No production changes. |
| 396 | test/generation-jobs-schema-compatibility-2026-12-05 | 406 ahead / 256 behind; broad generator/provider/audio-cleanup stack, 7 CI workflows, tests, and migrations 0012–0024. The branch's own compatibility review records that `public.generation_jobs` was absent from the designated production Supabase project; its clean-install tests use disposable fixtures. Worker lease/finalize RPCs depend on that absent table. Operator retry RPC accepts caller-supplied `p_actor_user_id`; service-role-only execution does not itself prove actor identity. | Reject wholesale; retain compatibility and relationship audits as warnings/reference. Do not apply migrations or transfer generator/worker/admin retry code until a current canonical schema is approved, actor authorization is enforced server-side, and fresh disposable integration/security tests pass. No production changes. |
| 397 | test/image-wallet-browser | 84 ahead / 242 behind; image UI/browser workflow, credit and financial-control services, tests, and migrations 0028–0032. Migrations 0028–0032 are byte-identical to main (including provider budgets and credit ledger/expiry/idempotency). Core credit, provider-budget, and token-budget services already exist on main with later changes; branch variants are stale relative to current owner text-credit exemption and provider-spend reservation hardening. Financial-controls branch variant also has an older provider allow-list than main. | Reject wholesale; no migration transfer needed. Keep current main financial services and safeguards as canonical. Do not revive stale image/credit UI or branch workflows without a fresh focused UI review and browser tests against current main. No production settings, credit balances, budget values, or Supabase data changed. |
| 398 | test/kati-deepgram-stt-isolated-2026-12-06 | 73 ahead / 246 behind; adds server-side Deepgram live transcription, Redis shared quota/concurrency/idempotency, FFprobe duration validation, browser recording UI, tests and Docker/dependency changes. Its own safety design says live STT is test-only, disabled by default, requires shared Redis, provider spend caps, explicit per-recording consent and separate production privacy/security review. Endpoint rejects non-test environments and a fake sentinel key; however it introduces a paid external STT provider and a new server-side audio path contrary to the chosen browser-native voice approach. Branch workflow also predates current main CI. | Reject wholesale. Keep browser-native speech input on main as the selected approach. Do not add Deepgram, Redis, FFmpeg, STT quotas, credentials, or paid provider traffic; no server-side audio upload path without a separate explicit product and cost approval. Safety design may be retained as historical reference only. No production configuration, provider spend, audio data, or Supabase state changed. |


| 399 | test/kati-redis-guard-ui-2026-12-06 | 61 ahead / 247 behind; repeats the isolated Deepgram/Redis/FFprobe server-STT stack from branch 398 and adds `preview-site/redis-guard-test.html`, a standalone Supabase-login page that calls a separate Render test backend for Redis reservation, limit, fail-closed and sentinel diagnostics. No browser-native voice improvement; backend still sends recordings through the server STT route and depends on Deepgram/Redis. | Reject wholesale. The preview is a disposable diagnostic for an unapproved server-STT pilot, not part of the chosen browser-native speech flow. Do not merge its auth/test page, backend, Redis/FFmpeg dependencies, Deepgram integration or workflow. Retain branch 398/399 design only as historical reference. No production configuration, provider spend, user audio, Supabase schema/data, or Render production service changed. |
| 400 | test/kati-stt-isolated-backend-2026-12-06 | 14 ahead / 248 behind; adds a `/api/speech/transcriptions` upload endpoint that is strictly a test-only mock (no transcription), audio-recording UI, config flags and mock-route tests. The route rejects outside `app_env=test` or unless `stt_mock_enabled`; bounds content type, byte size and duration hint, and does not persist/return audio. Main already has browser-native Kati speech diagnostics and a broader current CI suite. | Reject wholesale. The mock does not transcribe and the UI would upload user audio to the backend only to receive `transcript: null`; this is not an improvement over browser-native speech and introduces an unnecessary audio-upload path. Do not transfer endpoint, recorder UI, config flags, or workflow changes. Retain as test-design reference only. No production config, provider spend, audio data, Supabase state, or Render service changed. |
| 401 | test/media-library-archive-restore-2026-12-20 | 2 ahead / 59 behind; changes only `tests/frontend/media-library-auth.spec.js`. Its archive/restore scenario is already present in main; main additionally tests trash/restore endpoints, session-bound requests, aborting in-flight uploads/actions on account switch, and audio Blob handoff. Branch test file is a narrower/older variant. | Superseded by main; no merge. No application code or production state changed. |
| 402 | test/media-library-auth-e2e-2026-12-18 | 2 ahead / 80 behind; changes only `tests/frontend/media-library-auth.spec.js`, repeating the session-bound media list/load/preview/upload and account-switch upload tests. Current main already contains these tests plus additional trash/restore, metadata/download cancellation, archive restore, and audio Blob handoff coverage. | Superseded by current main and duplicate of branch 401 test family; no merge. No application code or production state changed. |
| 403 | test/media-library-postgres-contract-2026-12-04 | 242 ahead / 253 behind; broad frontend/backend media-library rewrite (app.js, backend routes/schemas/services), new unit tests, two isolated CI workflows, synthetic PostgreSQL/Supabase fixtures, and five proposed SQL files. Branch documentation explicitly labels the canonical media model and migrations as proposals, not deployed. SQL review says the legacy `media_assets` contract and RLS/grants are not proven; no production SQL or Storage test was run. The proposed `save_movie_project` SECURITY DEFINER RPC also needs separate caller/owner/grant/concurrency review. | Reject wholesale. Do not merge the large stale app/backend rewrite, proposed migrations/grants, movie RPC, or workflows into current main. Preserve design docs as historical reference only; any future media capability must be reimplemented narrowly against current main and verified live schema, with disposable DB/Auth/Storage integration tests and separate approval before production SQL. No production Supabase SQL/Storage, Mirror project, Render deployment, user media, or financial settings changed. |
| 404 | test/media-recovery-transient-failures | 1 ahead / 44 behind; only modifies `backend/tests/test_media_upload_reconciliation.py`. Branch and current main blob SHA are identical: `dc1ee269a6ab3e00fda0d7b87da44c3ca8494f39`; transient Storage timeout is already tested on main and deferred without marking the upload failed. | Superseded by current main; no merge. No code or production state changed. |
| 405 | test/media-trash-account-switch | 1 ahead / 57 behind; modifies only `tests/frontend/media-library-auth.spec.js`. It contains 12 browser tests, all represented in current main; main adds a 13th test for audio Blob handoff into the audio studio. | Superseded by current main; no merge. No application code or production state changed. |
| 406 | test/media-trash-direct-access-guards | 2 ahead / 60 behind; changes only `backend/tests/test_media_preview_service.py` and `backend/tests/test_media_service.py`. Both branch blob SHAs exactly match current main (`a985ffa0d7074c54c7284ee1cdd3ffa75010c345` and `96ea11f7f9fcc99342246aca01b804794b715e0a`); owner-scoped direct access, trashed-asset denial, private metadata sanitization and path validation are already present. | Superseded by current main; no merge. No code or production state changed. |
| 407 | test/pixel-work-policy-ci | 16 ahead / 264 behind; adds standalone `work_policy.py` and `work_dispatcher.py` planning primitives, standard-library tests, read-only CI, and Pixel architecture/budget/schema design docs. The policy permits only read-only capability labels and explicitly has no FastAPI/Supabase/provider/GitHub-write/tool execution; `WorkBudget` is synthetic in-memory input, and dispatcher itself does not authenticate the supplied owner ID. Docs correctly warn that `ai_usage` is telemetry, live migration history is incomplete, `generation_jobs`/customer wallets are absent, and Pixel needs separate durable accounting. | Defer runtime integration; Pixel remains advisory. The isolated no-provider policy is a useful reference, but do not expose an API or treat the synthetic budget/owner string as authorization or accounting. Any future activation requires verified JWT-derived owner, independent durable budget/admission ledger, isolated PostgreSQL 17 tests, narrow tool allowlist and explicit approval. No production code/config, Supabase schema/data, Kati budget, provider spend, or deployment changed. |
| 408 | test/pixel-work-postgres17-fixture | 36 ahead / 265 behind; repeats branch 407's no-provider Pixel policy/dispatcher and adds a PostgreSQL 17 CI service, synthetic auth/project/media fixture, proposed Pixel budget/task/reservation/ledger/outbox tables and SECURITY DEFINER admission RPC inside the disposable fixture, plus idempotency, rollback, owner-isolation, append-only and concurrency tests. It also adds live-schema/migration-baseline audit docs. Fixture is explicitly synthetic and test-only; migration baseline audit says checked-in migrations cannot faithfully reconstruct production and live migration registry is unavailable. | Defer; do not merge the fixture SQL/RPC into `supabase/migrations` or production. The test harness is useful reference for a future separately approved Pixel database milestone, but it does not prove a faithful live-schema baseline or production-ready authorization/accounting. Pixel remains advisory; no production DDL/DML, Supabase changes, Kati/provider budget changes, external provider calls, Render deployment, or funding occurred. |
| 409 | test/pwa-shell-asset-regression | 3 ahead / 51 behind; adds `tests/frontend/pwa-shell-assets.test.cjs` and modifies backend-tests workflow. Test file blob is identical to current main (`46e58f842666fd2e366568dc22b2649cf237b84b`); main already runs it and has broader current path filters/browser coverage, including audio media project-link tests. Branch workflow is an older/narrower variant. | Superseded by current main; no merge. No app code or production state changed. |
| 410 | test/supabase-access-baseline-pg17 | 62 ahead / 267 behind; broad frontend/backend changes (including `app.js`, backend routes/services, upload-body middleware, media upload/download, Supabase REST helper), five CI workflows, admin/auth and media tests, and a synthetic PostgreSQL 17 access-baseline fixture. Read-only provenance/migration docs explicitly report that live schema differs from checked-in migrations, several tables/functions remain unattributed, the application migration registry is unavailable, and the fixture is only a minimal model—not a production dump or faithful baseline. Proposed workflow/test stack spans unrelated admin, media, creative-core and Kati checks. | Reject wholesale; retain provenance reports as historical warning/reference only. Do not merge broad runtime/workflow changes or treat the synthetic fixture as proof of production schema. Any reusable upload hardening or focused tests must be rechecked against current main and independently tested before narrow adoption. Do not replay/repair migrations or change Auth, Storage, grants, policies, secrets, or Render. No production DDL/DML, user data, provider spend, or deployment changed. |
| 411 | test/supabase-trigger-contract-pg17 | 82 ahead / 268 behind; extends branch 410's broad frontend/backend/media/auth stack with AI admission/pricing/cache accounting prototypes, shared-quota concurrency tests, 11 CI workflows, synthetic PostgreSQL 17 fixtures and a trigger-contract suite. The trigger tests copy selected live function bodies into synthetic schemas and validate PostgreSQL semantics only; they do not exercise managed Supabase Auth/Storage internals. AI pricing/admission and quota code is an older independent contract and is not the current canonical provider-reservation implementation on main. Branch docs themselves require schema provenance reconciliation and explicitly prohibit production migration/provider activation. | Reject wholesale; retain read-only security/migration and pricing design documents as historical reference only. Do not import the broad runtime, AI adapter/cache changes, quota fixtures, or workflows over current main; any isolated trigger test must be freshly compared to current live definitions and rerun against a verified disposable baseline. No production SQL, grants, RLS/Auth/Storage settings, provider spend, Kati budget, Mirror project, or Render deployment changed. |


## Progress update — 2026-12-29 (financial gate and memory auth)

- Production Supabase project `kpfhliahuhdwskldilrl`: diagnosed the chat 503 from Postgres logs. `reserve_studio_provider_spend` failed with SQLSTATE 42501 because migration 0035 intentionally revoked direct UPDATE on `studio_provider_budgets` from `service_role`, while the reservation RPC remained SECURITY INVOKER and attempted `SELECT ... FOR UPDATE`.
- Applied migration `provider_spend_reservation_security_definer` (recorded as version `20261229171222`) to recreate the narrowly scoped reservation RPC as SECURITY DEFINER with empty search_path. Execution remains granted only to `service_role`; PUBLIC, anon, and authenticated cannot execute it. Verified owner=postgres, SECURITY DEFINER=true, service_role EXECUTE=true, authenticated/anon EXECUTE=false. No budgets, provider switches, spending limits, balances, or user records were changed.
- Added matching migration file `supabase/migrations/0052_provider_spend_reservation_security_definer.sql` to this integration branch.
- Fixed Kati memory status refresh: initial session loading now checks `data.session.user` (rather than an undefined/stale `session` reference), and auth-state changes trigger a fresh Kati memory status request. Consent remains unchecked and memory remains disabled unless the owner explicitly enables it. Bumped app.js cache key to `20261229-4`.
- Not yet verified: a real authenticated Kati chat after the database fix; browser memory status after refresh; Pixel assistant selector and real-device Kati speech. Do not merge to main or claim production UI fixes until integration CI and live user verification pass.

- Post-migration verification: executed the reservation RPC under `SET LOCAL ROLE service_role` inside a transaction using a minimal $0.000001 test reservation; it returned `reserved`. Rolled the transaction back and confirmed zero test reservations remained. This validates the production privilege path without changing budget settings or leaving a financial reservation. A real authenticated chat request is still required to validate the complete Render → Supabase → provider path.

## Progress update — 2026-12-29 (assistant UI verification)

- Rechecked the authenticated assistant-space route and frontend selector implementation on `integration/consolidation`.
- The HTML contains both selector options (`kati` and `pixel`). The frontend enables Pixel only when the authenticated `/api/assistant-spaces/status` response includes `pixel`; the status banner shown in the user's screenshot says separate Kati/Pixel chats are enabled. A collapsed selector displaying “Помощник Кати” is therefore not proof that Pixel is missing. The next UI verification is to open the selector and check whether “Пиксель” is selectable. Do not change flags or weaken server-side routing based on the collapsed state alone.
- Render confirms both environment-variable names `ASSISTANT_SPACES_ENABLED` and `PIXEL_ASSISTANT_ENABLED` are present; values are intentionally not exposed by the connector. No matching endpoint request logs were available in the inspected Render log window, so the exact authenticated response was not independently captured.
- `pixel-context.js` intentionally creates the floating “✦ Pixel” advisory button and the local-only helper panel. It explicitly says it does not launch models, send data, or change projects; it only prepares context for Kati after the user reviews and sends it. This is distinct from the real Pixel chat option. The suspected literal footer artifact was not found in the source; the visible “✦ Pixel” text is the helper launch button, so it must not be removed.
- Kati memory reload fix is present on this branch: the auth-state listener invokes `loadKatiMemory()` after a signed-in session is established. The consent checkbox remains controlled by the stored consent response and is not auto-enabled. Main still lacks this auth-state reload call.
- GitHub Actions run 52570698886 (run 2317) completed successfully. All jobs and steps passed: backend authorization tests, JS syntax, Kati speech tests, Python compilation, and assistant UI presence checks. This does not substitute for real Android microphone testing or an authenticated browser check of Pixel selection and memory status.
- Current branch comparison: `integration/consolidation` is 39 commits ahead of `main`, 0 behind; main remains unchanged. No production code merge or deploy was performed in this verification step.


## 2026-12-29 — owner internal-credit exemption (integration only)

User explicitly approved an internal-credit exemption for the configured owner account when using Kati and Pixel. The change is isolated to `backend/app/services/token_budget_service.py` and its tests:
- Owner match uses only the exact canonical UUID in `OWNER_USER_ID`; email, role labels, frontend state, and user-supplied flags cannot grant the exemption.
- The configured owner skips internal customer-credit reservation and settlement.
- Every hosted provider request still requires a verified model price schedule, token estimate, provider-spend reservation, and provider-spend settlement/reconciliation. Provider budgets and the global paid-generation/provider switches remain enforced.
- If the provider spend reservation fails, the owner request still fails closed; no provider call is made.
- Non-owner users continue to reserve and settle internal credits unchanged.
- No balances, credit lots, provider limits, tariffs, keys, or account settings were modified. No automatic top-up or payment behavior was added.
- If `OWNER_USER_ID` is missing or non-canonical, the exemption fails closed and normal internal-credit rules remain in force.
- This is backend-only on `integration/consolidation`; `main` and production deployment remain unchanged pending CI and review.


## 2026-12-29 — owner identity and provider-reservation verification

- The owner confirmed locally that Render `OWNER_USER_ID` matches the UUID of the owner account in the main PWA Studio Supabase project. No UUID or secret value is recorded in this ledger.
- Read-only production SQL verification on project `kpfhliahuhdwskldilrl`: `service_role` has SELECT and UPDATE on `public.studio_provider_budgets`; it can EXECUTE `public.reserve_studio_provider_spend(text,uuid,uuid,numeric)`. The live reservation RPC is marked `SECURITY DEFINER`.
- Supabase migration history confirms `20261229171222 / provider_spend_reservation_security_definer` is already applied. The matching migration file `0052_provider_spend_reservation_security_definer.sql` is present on this integration branch; do not re-apply it manually or create a duplicate migration.
- Shared chat path verification: Kati and Pixel chat requests call the common `ask_ai` service, which calls `reserve_text_request`; the owner exemption therefore applies to the shared hosted text-chat path, while provider spend reservation and the financial-control gate remain mandatory.
- Unit coverage on the integration branch explicitly checks: exact canonical owner UUID matching, owner internal-credit exemption, non-owner credit reservation unchanged, provider reservation still required for owner, fail-closed behavior when provider reservation fails, and provider-cost settlement without owner credit settlement.
- GitHub Actions run 52576506848 (run 2327) completed successfully for commit `28fe8d2603201df0994bd1695e3b4617573f3622`. This is automated test evidence, not a live owner-authenticated Kati/Pixel integration test.
- Current comparison at this checkpoint: `integration/consolidation` is 43 commits ahead of `main`, 0 behind; `main` remains unchanged. Do not merge/deploy the owner exemption until a real authenticated owner test and a non-owner regression test are completed. AL remains separate and unchanged.


### Security correction — provider budget table ACL

- A previous troubleshooting step had temporarily granted direct UPDATE on `studio_provider_budgets` to `service_role`. Review of migration `0035_financial_audit_and_job_binding.sql` showed that this direct grant contradicts the intended audited-RPC-only design.
- Confirmed in production that migration `20261229171222` is applied and `reserve_studio_provider_spend(text,uuid,uuid,numeric)` is owned by `postgres`, marked `SECURITY DEFINER`, and executable by `service_role`.
- Removed the unnecessary direct UPDATE grant from `service_role`. Re-verified: SELECT=true, direct UPDATE=false, EXECUTE on reservation RPC=true, RPC SECURITY DEFINER=true.
- This restores the original least-privilege design: backend may read budget rows and reserve spend only through the audited RPC; no budget values or enablement flags were changed. This correction does not disable provider reservations.


## Progress update — 2026-12-29 (post-merge branch sync and audio project-link CI)

- Merged ancestry-only synchronization PR #398 from `main` into `integration/consolidation`. Before merge, Git tree SHA on both refs was identical (`79a7d2a858a2e2b8e0486cfd452f90b444debfc4`); the merge changed branch ancestry only. After merge, `integration/consolidation` is 51 commits ahead and 0 behind `main`, with an empty file diff against main.
- Re-audited test-only candidates: branches 384, 392, 401, 404, 405, 406 and 409 are superseded by test files already present on current main. No duplicate tests were copied.
- Branch 390's expanded `tests/frontend/audio-media-project-link.spec.js` already exists on current main and integration with the same blob SHA. It covers audio recording → active project association, UUID validation, project-scoped idempotency, account-switch guards, local Blob handoff, guest AI guard, and private in-browser audio analysis. Current `audio-lab.js` and `media-library.js` satisfy its source-level assertions; this step only wires the existing suite into CI.
- Updated `.github/workflows/backend-tests.yml` on integration commit `8b5bc186b41c8230c2744209260a0d644ef07f09`: added the audio project-link test to PR/push path filters and included the spec in the Playwright command. A follow-up commit `df4108fac1c495e1c4fdc7e76199e5a02e3e44e0` added `integration/consolidation` to push branches after checking the workflow trigger. The resulting backend/browser CI run is in progress; do not treat the added tests as verified until it passes.
- No runtime application code, Supabase schema/data, provider settings, finance controls, Katarina project, or deployment settings were changed in this step.


## 2026-12-30 — canonical owner account policy (documentation)

- Added `docs/OWNER_ACCOUNT_POLICY.md` on branch `docs/owner-account-global-policy` as the canonical product/authorization rule.
- The configured, server-verified owner is a distinct authorization class and is not subject to ordinary registered-user or guest restrictions, internal PWA Studio credit charges, or customer-tier gates. Scope includes every current and future AI model, assistant, module, and modality (text, image, video, voice, speech, audio, music).
- Owner identity must come only from the verified authenticated UUID matching the canonical backend owner UUID. Email, display name, client role/flags, and request-supplied IDs never grant owner status. Invalid/missing configuration fails closed.
- The exemption is limited to internal customer credits and customer/guest tier restrictions. External provider tariffs and actual costs, provider-spend reservation/settlement/reconciliation, budgets, financial gates, kill switches, quotas, rate limits, security, safety, validation, and provider limits remain mandatory. No bypass, hidden charges, or auto-top-up.
- Registered non-owner users and guests retain their existing restrictions. No balances, credit lots, budgets, tariffs, keys, payment settings, or production schema were changed.
- Important implementation status: current verified code coverage previously confirmed only the hosted text path; image/video/voice/audio paths and UI preflight checks still require audit and implementation. This document records the approved rule; it does not claim global runtime enforcement or production verification.


## 2026-12-30 — owner image-generation exemption (implementation in review)

- Merged documentation PR #403 after CodeQL and Kati checks both passed; merge commit `43d8f326f3082db25b7c39b294f0813a8e973612`.
- Started implementation branch `fix/owner-image-credit-exemption` from that main commit.
- Image estimates now derive owner exemption from the verified authenticated user UUID and canonical backend owner UUID. Owner estimates do not query or depend on the internal credit balance; the server returns an explicit informational exemption flag.
- The image admission path passes the exemption only after server-side owner matching. Migration 0053 records the exemption on the creative financial link, skips only internal credit reservation/finalization, and keeps provider-spend reservation, budget checks, settlement, and reconciliation mandatory. The server-created generation-job snapshot and financial snapshot must agree; malformed or mismatched flags fail closed.
- Updated the image UI so an owner is not blocked by a low internal balance and is told that Gemini provider costs still apply. Non-owner credit checks remain unchanged.
- Added backend unit coverage, a browser test, and a full-migration-chain SQL assertion for no owner credit ledger entry plus mandatory provider-spend reservation/settlement.
- These changes are staged for CI review only. Migration 0053 has not been applied to production Supabase; no provider budgets, tariffs, keys, balances, payment settings, or production data were changed.
- Remaining modalities (video, voice, speech, audio, music) still require separate audit and implementation. No global runtime completion or production deployment is claimed.

## 2026-12-30 — owner video exemption and Google Speech financial admission

- PR #405 merged as `3d6c3fea9893789b6f53e226dee3a35dc4781de2`; all 8 checks passed. Render deploy `dep-dcq0id49v7es73cu6n5g` is live on this commit.
- Kling admission now derives the owner exemption only from the canonical server-side owner UUID, binds it to the durable job/financial snapshot, skips only internal customer credits, and continues to require the shared provider-spend reservation. Kling remains disabled unless its existing provider and financial switches are enabled.
- Migration 0054 is committed but has NOT been applied to production Supabase. It requires separate explicit approval. Do not enable Kling or claim its owner video flow is production-ready until the migration is applied and the provider path is separately verified.
- PR #406 adds a mandatory Google Speech provider-spend reserve before the external request, validates WAV and billing metadata first, and marks failed calls uncertain for reconciliation. It requires an explicitly configured verified rate/version and remains fail-closed while those settings are empty. No Google Speech flags were enabled and no paid provider request was sent.
- Main contains a consent-gated Google Speech-to-Text V1 transcription endpoint, but before PR #406 it did not reserve external provider spend. This is distinct from speech synthesis/TTS, which has no verified backend route on main.
- Audio Studio voice recording, preview, voice catalog, TTS, music library and mixer are UI/local workflow elements only. There is no verified server-side Gemini TTS or Lyria music generation route on main. Do not copy old candidate branches wholesale or present these UI elements as connected provider features.
- Provider pricing reference for Google Speech V1 standard without data logging: official published pricing is $0.024/minute after the account's free monthly allowance, rounded to one-second increments and billed per audio channel. The implementation deliberately reserves as though no free quota remains; actual billing must still be reconciled against the Google account invoice.
- No provider keys, tariffs, balances, budgets, provider switches, auto-top-up, payment settings, or production Google calls were changed.
