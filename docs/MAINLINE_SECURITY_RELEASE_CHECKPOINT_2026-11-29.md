# Main-branch security and release checkpoint — 2026-11-29

## Scope and evidence

This checkpoint was prepared from the current `main` branch, not from the older `audit/full-project-review` branch. The inspected main-branch files were `README.md`, `render.yaml`, `backend/app/core/config.py`, and `backend/app/services/auth.py`.

Current main HEAD at review time: `aeb7c4047ab6b9cf1d1f1a67b3222069ab304333`.

No production service, DNS record, Supabase project, provider account, secret, or database was changed. No deployment or migration was triggered.

## Main-branch findings

### 1. Administrator identity has a transitional email fallback

The current authentication service prefers the immutable `OWNER_USER_ID` UUID. If it is not configured, it falls back to comparing the JWT email claim with `OWNER_EMAIL`.

Risk: email-based administrator identity is weaker than an immutable Supabase Auth user UUID and depends on the trust/verification properties of the token email claim. Do not remove the fallback blindly because the existing Render service may still rely on `OWNER_EMAIL`.

Recommended safe sequence:
1. In Supabase Auth, identify the intended administrator account by its immutable user UUID.
2. Confirm the UUID out of band against the account owner.
3. Add `OWNER_USER_ID` to the Render service environment using that UUID.
4. Redeploy in a planned window and verify `/api/admin/me` for the owner and a normal account.
5. Only after the UUID path is confirmed should the legacy email fallback be retired in a separate reviewed change.

### 2. Render Blueprint naming differs from the documented live service

The current main-branch `render.yaml` declares `pwa-studio-creative-ai-api`, while the known deployed service name in project records is `pwa-studio-creative-ai`. Do not apply the Blueprint blindly: it may propose a second service instead of updating the existing one.

The earlier audit branch changes the Blueprint name, but that branch is stale relative to main and is not safe to merge wholesale. Resolve this through a separate minimal deployment configuration change after checking the actual Render service identity.

### 3. Provider configuration is broader in source than the intended production default

The main-branch backend settings include OpenAI, DeepSeek, Anthropic, and Ollama configuration. The Render Blueprint currently selects DeepSeek. The production default and configured secrets should remain DeepSeek-only unless another provider is deliberately approved. Merely supporting an adapter in source does not mean it is enabled in production.

### 4. Main-branch documentation describes a less mature state than the prior audit branch

The current README describes AI authentication and text safety but does not document the later request-admission, cost-reservation, finance authorization, durable generation-job, and operational safeguards present in the separate audit branch.

This checkpoint intentionally does not claim those later changes are deployed or production-verified. A code change on a non-main branch is not an active production control.

### 5. Latest main CI evidence was not available through the inspected status endpoints

The commit workflow lookup and combined status lookup returned no workflow runs or status entries for the reviewed main HEAD. This is not proof that CI failed or passed. CI must be verified in the GitHub Actions UI before any release decision.

## Pull request #1: do not merge as-is

The existing `audit/full-project-review` branch is 1,037 commits ahead and 163 commits behind the current mainline according to GitHub's compare endpoint. GitHub reports the PR as not mergeable. It contains 162 changed files and a large migration history.

This is a substantial divergence, not a small conflict to auto-resolve. Do not merge PR #1 or update production from it until its intended changes are reconciled against current main. In particular:
- inspect migration ordering against the live Supabase migration history;
- preserve all new mainline work;
- rebase or selectively port only reviewed changes;
- rerun the complete CI suite against the resulting head;
- obtain a fresh mergeability result before merging.

## Next safe work sequence

1. Verify the actual Render service name, current environment variable names, and deployment history without changing values.
2. Verify whether `OWNER_USER_ID` is configured; if not, prepare a controlled UUID-based migration from email fallback.
3. Inspect current main's CI workflow files and trigger/verify tests on a dedicated branch.
4. Audit mainline RLS and migration history before applying any schema changes.
5. Port security/reliability improvements selectively from the old audit branch only after checking each dependency and migration against current main.
6. Keep media generation, payments, subscriptions, provider budgets, and public community posting disabled until their end-to-end controls and live tests pass.

## Release gate

A production release is not approved by this document. Required evidence includes passing CI on the exact release commit, verified account isolation, reviewed live RLS, verified owner UUID authorization, confirmed Render service identity, and a documented rollback path.
