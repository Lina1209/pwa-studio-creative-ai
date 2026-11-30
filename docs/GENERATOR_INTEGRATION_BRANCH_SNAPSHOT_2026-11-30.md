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
