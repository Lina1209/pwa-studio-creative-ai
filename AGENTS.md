# PWA Studio — persistent agent context

## Product
PWA Studio is an all-in-one creative studio, not only a film generator. It is intended to support image/video/audio/voice/avatars/2D/3D, Mini Cinema, editing, short marketing/social videos, education, coaching, product promotion, and creator community workflows.

The in-app assistant is officially named **Кати (Катарина)**. Recognize Катя, Катюша, Екатерина, Рина, and Катерина as references to the same assistant.

## Safety boundaries — mandatory
- Never expose, print, commit, or copy secrets, API keys, tokens, passwords, service-role credentials, or private user data.
- Never modify production Render, production Supabase, or production data without explicit user approval.
- Never apply SQL migrations to production as part of an audit or routine fix.
- The production Supabase project is the one named **PWA Studio Cr AI** (ref `kpfhliahuhdwskldilrl`). Do not touch the separate Mirror project.
- Prefer isolated tests, disposable databases, local mocks, and dedicated feature branches.
- Do not merge or deploy without explicit user approval.
- Preserve generated sample images and examples unless the user explicitly asks to delete them.
- Keep provider keys on the backend; do not expose them in browser code or user-facing settings.

## Engineering workflow
1. Read the current implementation and tests before proposing changes; do not assume PR descriptions reflect the actual code.
2. Make the smallest coherent change on a dedicated branch.
3. Add or update tests for behavior and security boundaries.
4. Run relevant CI/tests and report exact commit SHA and results.
5. Treat a green syntax/unit test as limited evidence, not proof of full end-to-end or production readiness.
6. For database changes, validate the complete migration chain against an isolated PostgreSQL/Supabase-compatible environment before proposing rollout.
7. Avoid broad merges of large stacked PRs. Compare changed files, dependencies, and contracts; decompose when needed.
8. Clearly label findings as confirmed by code/test, inferred, claimed in PR description, or not yet verified.

## Canonical architecture direction
- Use one canonical private media-asset contract across image, video, music, and speech generators.
- Canonical media records should use the existing `media_assets` model and private `studio-media` bucket, with owner-scoped access and short-lived signed URLs.
- Media linking is not the same as AI understanding file contents. Verify whether bytes are actually passed to a model/provider before claiming image/audio/video interpretation.
- Generation jobs, provider submissions, retries, uncertain outcomes, quota reservation/settlement, and media persistence must have explicit consistent contracts.
- Quotas should use atomic reservation/admission where possible; do not rely on race-prone read-then-create checks.
- Keep Mini Cinema, Editor, Prompt Studio, Voice & Music, and generators connected through stable IDs/contracts rather than filename-only context.

## Current audit notes (2026-12-05; revalidate before acting)
- Media Library PR #133/#134 are isolated candidates; the latest known checks on PR #133 SHA `f144e8b1650e11eceeea147e36cb11c733ebcf13` passed the reported API, Kati, and isolated browser workflows. This does not establish production readiness.
- Older media PRs #118/#122 are alternatives to compare, not automatically merge with #133.
- PR #129 is a large character/media canonicalization proposal; inspect actual code, migrations, and full isolated migration chain before adopting.
- Quota/recovery chain #126 → #127 → #128 needs real PostgreSQL concurrency and uncertain-provider-outcome validation.
- PRs #123/#124 contain shared service-role header handling; verify all call sites and never expose credentials.
- Kati realtime PRs #112/#113 still require actual microphone/browser E2E validation. A connected HeyGen account does not prove the in-app Kati voice pipeline is connected.
- Graphify has only been inspected in limited branch scopes; do not claim a complete graph of all repository branches or a verified 80% token saving without a controlled benchmark.
- Prompt Studio media selection has previously been observed to pass filename/MIME context only; verify file-byte delivery separately.

## Working style
- Communicate with the user in clear, concise Russian and give exact actionable steps.
- Do not claim background work or successful installation unless verified.
- Preserve existing architecture and avoid unrelated refactors.
