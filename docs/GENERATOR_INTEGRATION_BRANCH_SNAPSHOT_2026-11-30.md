# Generator integration branch — live reconciliation snapshot
Date: 2026-11-30

## Branch purpose

Branch: `integration/generators-current-main-2026-11-30`
Base: current `main` at observed commit `32a74906dcf02e7ee58c132481148c416cc8018c`.
This is a clean integration workspace, not a production branch. It is intentionally created from current main rather than from the older generator or finance branches.

No application code, migrations, production settings, secrets, Storage, database, provider accounts, payments, media or deployment were changed in creating this branch.

## Fresh comparison results

GitHub compare was run against `main` for each candidate ref. These are live comparison results at the time of this snapshot; exact candidate tip SHAs are not exposed by the compare response, so the named branch refs and merge-base SHAs are recorded rather than inventing tip hashes.

| Candidate ref | Compare status | Ahead | Behind | Merge base | Files changed | Decision |
|---|---:|---:|---:|---|---:|---|
| `feature/studio-generators-foundation` | diverged | 207 | 2 | `aeb7c4047ab6b9cf1d1f1a67b3222069ab304333` | 42 | Selective port only |
| `feature/private-image-reference-proxy` | diverged | 277 | 2 | `aeb7c4047ab6b9cf1d1f1a67b3222069ab304333` | 49 | Selective port only; includes later gallery/character work |
| `integration/clean-review` | diverged | 717 | 163 | `6bb6eb91152ff14045e4d82d928cf073dfe0ad97` | 273 | Do not merge wholesale; reference for durable worker/finance primitives |
| `docs/finance-credit-source-of-truth-2026-11-30` | diverged | 16 | 1 | `073afe01ae20c8e3c17f847de18ed514f63400c0` | 9 | Documentation source only; do not use as code base |

The generator branches are two commits behind current main and diverged from the same older merge base. Their broad edits are concentrated in the same integration hotspots:
- `app.js`: generator branch +766/-7; proxy branch +1538/-8.
- `index.html`: generator branch +183/-18; proxy branch +218/-18.
- `backend/app/main.py`: generator branch +165/-9; proxy branch +297/-10.
- `backend/app/schemas.py`: generator branch +68; proxy branch +70.
- `backend/app/services/generation_service.py`: new in both.
- `backend/app/services/image_service.py`: 209 added in generator branch; 501 added in proxy branch.
- `supabase/migrations/0014_guest_chat_rate_limits.sql`: appears in generator branches.
- `supabase/migrations/0022_character_library.sql`: appears in proxy branch.

These stats explain why merging both PRs as complete branches is unsafe: they both modify the same large files and the proxy branch includes the generator foundation plus later changes. Treat the proxy branch as a later composite snapshot, not as a separate independent feature to merge on top of the generator branch.

## High-risk schema/history findings

1. Generator candidate renames `0005_moderation_admin.sql` to `0012_moderation_admin.sql`. Current main has two distinct files with numeric prefix `0005`; rewriting or renaming any migration that may already have been applied is prohibited.
2. Generator candidate adds `0013_generation_jobs_and_assets.sql`, `0014_guest_chat_rate_limits.sql`, and quote-idempotency migrations. The separate earlier candidate PR #24 uses `0014_kati_realtime_voice_quotas.sql`. These are incompatible uses of the same version number.
3. Candidate character migration `0022_character_library.sql` expects `owner_id` on `studio_characters`; current main's initial schema already defines `studio_characters` with `user_id`. `CREATE TABLE IF NOT EXISTS` will not transform the existing table. This is a migration blocker until the exact live schema and applied history are inventoried and a forward-only additive repair is designed.
4. The finance integration branch has 163 commits behind current main and 717 commits ahead. It contains a large alternative history and incompatible community schema variants. It is architecture/test reference material, not a merge candidate.
5. The PR #51 docs branch is also behind current main by one commit. Its docs can be ported, but it is not a valid current-main integration base.

## Proposed selective-port order

### A. Keep current main unchanged as preservation baseline
No direct changes to main. Keep current working branch isolated.

### B. Port one narrow, testable slice at a time
1. Reconcile the shared API contracts and service boundaries first.
2. Port the smallest server-side image provider adapter and validated image service only after durable job and atomic admission design is selected.
3. Port the authenticated private-image reference proxy separately after owner checks and real Storage tests.
4. Port the owner-only gallery and asset history only after the canonical media schema and serializers are agreed.
5. Port favorites and collections as simple owner-scoped relations after schema inventory.
6. Port character library only after resolving the `user_id` versus `owner_id` collision.
7. Port scene cards and generator handoff last; keep handoff as a prompt-preparation action, not an automatic provider call.

### C. Avoid importing broad candidate files
Do not copy the candidate `app.js`, `index.html`, `backend/app/main.py`, `schemas.py`, `render.yaml`, or the entire migration directory. Extract isolated routers/services and UI modules with explicit dependency maps. Preserve existing IDs, routes, local project storage, account-switch guards, Kati and current community endpoints.

### D. Test each port on this branch
- Backend unit tests plus static/type/syntax checks.
- Disposable PostgreSQL migration tests with current-main schema.
- Two-account owner isolation and guest behavior.
- Real isolated staging Supabase Storage round-trip.
- Fake provider tests for job idempotency, timeout, worker restart and orphan recovery.
- Provider sandbox only after the owner approves a spend ceiling and credentials are isolated.
- Android browser journey, including account switching and network interruption.

## Exact next blockers before any application-code port

1. Obtain exact current PR head SHAs and fresh CI status for PRs #26, #29–#47; do not rely on historical SHAs in older audit notes.
2. Inspect the complete migration inventory and duplicate numeric prefixes across current main and candidate branches.
3. Confirm the intended Supabase project identity and inspect its applied migration history read-only. Do not run SQL to discover compatibility.
4. Define one canonical durable job/admission/billing lifecycle. Do not combine duplicate budget reservations.
5. Define private owner serializer and public preview allowlist before any public gallery.
6. Resolve character schema collision.
7. Then port image-only code into this current-main-based branch and run tests.

## Current status

- New integration branch created from current main.
- No app code or migrations ported yet.
- No CI run has been initiated on this empty documentation/integration branch.
- No live Supabase, Storage or provider test performed.
- No merge, deployment, billing activation or production mutation.


## Fresh PR head and CI reconciliation (2026-11-30)

The following PR metadata and workflow runs were fetched again from GitHub after creating the clean integration branch. All listed feature PRs remain open and draft; none was merged by this work.

| PR | Head SHA (short) | Base branch | Latest reported CI on head | Integration note |
|---:|---|---|---|---|
| #26 | `bd608e01040a` | `feature/kati-guest-chat-foundation` | Backend unit tests: pass; frontend syntax: pass | Generator foundation; stacked, not based on main |
| #29 | `6a0b21373bd5` | `feature/studio-generators-foundation` | Backend + frontend: pass | Atomic image quota/quote; stacked on #26 |
| #30 | `ad6c03764cea` | `fix/image-quote-and-atomic-limits` | Backend + frontend: pass | Private image gallery |
| #31 | `c132da43c021` | `feature/studio-generators-foundation` | Backend + frontend: pass | Gemini TTS API fix; provider still needs isolated live validation |
| #32 | `824a2233213d` | `feature/unified-generation-foundation` | No PR-triggered run returned for this head | Guest chat recovery; separate branch chain |
| #33 | `9f19e92cb635` | `feature/persistent-image-gallery` | Backend + frontend: pass | Favorites |
| #34 | `36d3eb7e63bc` | `feature/image-favorites` | Backend + frontend: pass | Collections |
| #35 | `6065ddb53c7c` | `feature/personal-image-collections` | Backend + frontend: pass | Collection browser |
| #36 | `290944ccc9b4` | `feature/image-collection-browser` | Backend + frontend: pass | Image version history |
| #37 | `37afe376dd6f` | `feature/image-version-history` | Backend + frontend: pass | Generation-to-history link |
| #38 | `6f4fcef0aa93` | `feature/image-generation-history-link` | Frontend syntax: pass | Saved image as reference |
| #39 | `e4184c6025e9` | `feature/reuse-saved-image-as-reference` | Backend + frontend: pass | Character schema migration remains blocked by existing `user_id` shape |
| #40 | `73d4452c2a06` | `feature/character-library-v1` | Frontend syntax: pass | Character references |
| #41 | `ccec145ef4ce` | `feature/character-reference-to-image-video` | Frontend syntax: pass | Character prompt continuity |
| #42 | `f99a991eed52` | `feature/character-prompt-continuity` | Frontend syntax: pass | Mini Cinema casting |
| #43 | `a24774fef033` | `feature/movie-scene-character-casting` | Frontend syntax: pass | Scene production cards, not rendered video |
| #44 | `5483aae32347` | `feature/mini-cinema-scene-production-cards` | Frontend syntax: pass | Scene-character links |
| #45 | `81fd34e20013` | `feature/mini-cinema-scene-character-links` | Frontend syntax: pass | Generator handoff, not automatic generation |
| #46 | `4f0dfe8e04a2` | `feature/mini-cinema-scene-generator-handoff` | Backend + frontend: pass | Private image reference proxy; real Storage round-trip still unverified |
| #47 | `d0f093f0ef63` | `main` (base SHA is older than current main) | Kati checks: pass | Naming/docs change only; keep separate from generator integration |

A passing unit/syntax workflow is not proof of live provider, live Supabase, Storage, queue, browser/mobile, billing or migration success. PR #32 had no PR-triggered run returned by the workflow-runs query; this is recorded as unknown, not as a failure or pass.

## New clean-branch test baseline

The current-main integration branch now contains:
- `backend/tests/test_existing_api_contracts.py`: provider-free unit tests for existing Pydantic request contracts, field limits, CORS origin normalization, and the admin guard.
- `.github/workflows/backend-contract-tests.yml`: Python 3.12 compile and unittest workflow for integration branches and PRs to main.

The test baseline is deliberately limited to existing main-branch behavior. It does not test generation yet and makes no network, provider, database or Storage calls.

Draft PR #52: https://github.com/Lina1209/pwa-studio-creative-ai/pull/52
Latest branch head after a documentation-only refresh: `57782c71a55605d02c34339c6bddc3ae47b2be0c`.
Latest observed base: current main `32a74906dcf02e7ee58c132481148c416cc8018c`.
Latest compare after documentation refresh: 6 commits ahead, 0 behind, exactly 3 files changed. PR remains draft and GitHub currently reports it mergeable. GitHub Actions completed successfully on the immediately preceding code head `fa9a03253bb3d16d2fbc47e5bcab0b5559c57761`; the subsequent `57782c71a55605d02c34339c6bddc3ae47b2be0c` commit changed only this documentation file. Passing runs: `Backend contract tests` `46374160954` and `Проверка Кати` `46374160986`. Backend job completed dependency installation, `compileall`, and all `unittest` contract tests successfully. This verifies only the added baseline tests and current backend syntax; it does not verify any generation provider, live database, Storage, billing or migrations.

## Updated current status

- The clean integration branch remains based on current main.
- Only the baseline contract tests, their CI workflow and this documentation have been added.
- No generator/provider code or migrations have been ported.
- No production database, Storage, secrets, provider accounts, payments, user media or deployment were changed.
- Next implementation gate remains migration inventory + canonical durable job/admission design; after that, begin a narrow image-only port with fake-provider tests.


## Image-provider adapter review — do not port the full service yet

A fresh source review of the current PR #46 image adapter/service found that the small provider adapter is separable, but the surrounding service is not ready to port as a complete production flow.

### Provider contract
- The candidate adapter uses the Gemini Developer API models/{model}:generateContent endpoint and model id gemini-3.1-flash-image. Google's current pricing page lists that model and documents Standard paid image-output prices of $0.067 (1K), $0.101 (2K), and $0.151 (4K), plus separate input and text/thinking token prices.
- The candidate quote currently includes only a fixed image-size price plus a small reference-image estimate. It does not reconcile actual usage metadata, prompt/input token charges, or text/thinking tokens. It must not label the quote as the actual provider invoice.
- The candidate service writes actual_cost_usd equal to the estimate. That is not an actual-cost measurement. The future design must store estimate, provider-reported usage, and invoice reconciliation separately.
- The candidate request asks for both TEXT and IMAGE although the service only consumes image bytes. Keep response modalities minimal and verify supported settings on the exact model/API before release.
- Adapter tests mock the HTTP client; they do not validate model availability, account tier, quota, output dimensions, or actual billable usage.

### Job and quota lifecycle blockers
- Candidate image execution is synchronous in the API request path, not a durable worker. A Render restart, request timeout, or client disconnect can leave uncertain provider outcomes.
- The current flow checks whether a quote was used, then reserves a daily quota, then creates a job in separate REST calls. This is not one atomic admission transaction. If job creation fails after quota reservation, the quota slot may remain consumed. Concurrent calls require a database-enforced idempotency/admission transaction, not a read-then-write check.
- A provider timeout is an ambiguous outcome. Do not blindly retry a paid request unless the provider supports a stable idempotency mechanism and the exact request identity is persisted.
- Failure cleanup attempts to delete uploaded objects and metadata. This is not a durable compensation journal and must not be allowed to erase the only record of a provider charge or an unresolved outcome.

### Media and privacy blockers
- Candidate storage accepts provider MIME claims and byte limits but does not establish file-signature validation or safe image decoding.
- Private reference proxy checks ownership, object-path prefix, MIME and byte size, but still needs a real isolated Storage round-trip test and file-signature validation.
- Candidate gallery returns owner-only prompt metadata and a one-hour signed URL. This is acceptable only for the private owner view; it must never be reused for a public serializer. Signed URLs are bearer-like until expiry.
- The proxy avoids browser Storage CORS, but does not itself provide permission revocation, a public preview pipeline, or creator-controlled sharing.

### Decision
1. Do not port candidate image_service.py, generation routes, or migrations as a single unit.
2. First define atomic job + quota/credit hold + provider exposure reservation + outbox admission.
3. Build a durable worker/reconciliation path, and keep actual provider cost distinct from quote estimates.
4. Port/test the provider adapter as an isolated component only after model/endpoint settings are confirmed; fake-provider tests first, paid sandbox only after an explicit spend ceiling.
5. Port private Storage and image reference proxy only after disposable-schema tests and real isolated Storage round-trip.

Official pricing reference: https://ai.google.dev/gemini-api/docs/pricing
Official Gemini API getting-started reference (model id and Interactions example): https://ai.google.dev/gemini-api/docs/get-started


## Gemini adapter and generation-admission contract (2026-11-30)

The isolated branch now also contains:
- `backend/app/core/config.py`: server-only Gemini image key/model settings. No key value was configured or read.
- `backend/app/services/image_provider.py`: isolated Gemini Developer API adapter. It makes one HTTP request only when called by a future caller; it is not connected to any route, job, storage, wallet, or UI.
- `backend/tests/test_image_provider.py`: mocked HTTP tests for image extraction, signature/MIME matching, reference input, request configuration and missing key.
- `backend/app/services/generation_admission_contract.py`: provider-free domain contract for canonical request fingerprints, owner-bound fresh quotes, idempotency replay, separate Studio Credit and provider-budget reservations, job-state transitions, and hold settlement rules.
- `backend/tests/test_generation_admission_contract.py`: tests for stable fingerprints, duplicate request replay without double reservation, idempotency-key payload conflicts, cross-owner/stale quote rejection, negative/naive input rejection, unknown-outcome holds, and safe state transitions.

**Important boundary:** the admission module is a pure validation contract, not a production repository, SQL transaction, queue or worker. It deliberately does not persist or reserve anything. Production implementation still requires one atomic database transaction with unique constraints/row locking to create the job, reserve the customer credit hold, reserve provider exposure, and insert an outbox event. The worker/reconciler must preserve UNKNOWN outcomes and must not blindly retry paid provider requests.

GitHub Actions:
- Previously verified on code head `332c0e27bed130220de31a4f1149a1d744c0f891`: `Backend contract tests` run `46374418235` passed; `Проверка Кати` run `46374418136` passed.
- New run `46374724790` was triggered for head `ea4574c013559e5cf21fba526583c13d6b09ed1c` and completed successfully. Checkout, Python setup, dependency installation, backend `compileall`, and the full `unittest` discovery suite all passed. This verifies the provider-free admission tests and mocked Gemini adapter tests on that exact code head. The subsequent commit `1a77ed5761277c8c427b2f38d9c32cdb9dbeb002` only updated this snapshot documentation. This still does not verify live Gemini, database atomicity, PostgreSQL concurrency, Storage, billing, or real generator execution.

No Gemini API call, provider spend, key configuration, Supabase query/migration, Storage write, payment, production deployment, or user-media change was made.


## Current-main migration source audit

A focused read-only source inspection was completed for these exact current-main files:
- `supabase/migrations/0001_initial_schema.sql` — blob `b6af66802c1d`
- `supabase/migrations/0002_storage_and_moderation.sql` — blob `c863ca86d98c`
- `supabase/migrations/0003_ai_usage_metering.sql` — blob `c987c72a220b`
- `supabase/migrations/0004_assistant_chat_history.sql` — blob `8e80b754bafe`
- `supabase/migrations/0005_cloud_projects_and_storage.sql` — blob `5e627c595aaf`
- `supabase/migrations/0005_moderation_admin.sql` — blob `7ad38332c188`

Confirmed source findings:
1. The two distinct `0005_*.sql` files collide on a numeric migration prefix.
2. `0001` defines `studio_projects` and `studio_characters` with `user_id`; `0005_cloud_projects_and_storage` creates a separate `projects` table with `owner_id`.
3. `0002` creates owner-folder Storage policies for both `studio-media` and `studio-exports`. `0005_cloud_projects_and_storage` drops/recreates the same policy names but limits them to `studio-media`; if applied after `0002`, those policy definitions no longer cover `studio-exports`.
4. `0002` configures `studio-media` at 250 MiB, while `0005_cloud_projects_and_storage` upserts it at 100 MiB with a different MIME allowlist. This is a source-level conflict; live settings are unknown.
5. `0003_ai_usage` is provider usage telemetry, not a customer credit ledger.

Added:
- `docs/CURRENT_MAIN_MIGRATION_INVENTORY_2026-11-30.md`
- `backend/tests/test_migration_inventory_guard.py`, which asserts that the known duplicate prefix is exactly the two `0005` files and flags any additional numbered-prefix collision.

The inventory is intentionally labelled partial: it is not a full directory listing and does not establish which migrations were applied. The exact target Supabase project and applied migration history remain unconfirmed. No SQL, live database, Storage, or production setting was touched.

Latest CI after adding the migration guard:
- Backend contract run `46375547533` on head `6898cd4f88ef2986be350478b7dfc492d0d849f0` completed successfully: dependency installation, `compileall`, and all `unittest` tests passed, including the migration inventory guard.
- Kati checks run `46375547538` on the same head completed successfully.
- The subsequent commit `4d1ef590b93395cd680ab09a2a0bf72c7c053beb` only updated this snapshot documentation.
