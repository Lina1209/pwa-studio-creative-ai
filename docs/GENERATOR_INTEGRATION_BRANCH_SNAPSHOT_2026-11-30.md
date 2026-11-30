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
