# Authentication, community privacy and backend key compatibility review — 2026-11-29

## Scope

Read-only source review of the current `main` branch. Reviewed `backend/app/services/auth.py`, `backend/app/core/config.py`, `backend/app/main.py`, `backend/app/services/profile_service.py`, `backend/app/services/messaging_service.py`, `backend/app/services/notification_service.py`, `backend/app/services/moderation_service.py`, and `backend/app/services/usage_service.py`.

No production environment values or secrets were read. No code or database changes were made.

## Findings

### High priority — Supabase secret API key compatibility is inconsistent across services

The usage telemetry service explicitly supports both legacy JWT-shaped `service_role` keys and newer `sb_secret_*` API keys: for the newer key format it sends the key in the `apikey` header only, and adds `Authorization: Bearer` only for a legacy JWT-shaped key.

However, the inspected moderation, messaging, profile, and notification services unconditionally send the configured key in both `apikey` and `Authorization: Bearer` headers.

Supabase's newer `sb_secret_*` keys are API keys, not JWT access tokens. Treating one as a Bearer JWT can cause those service calls to fail authorization, even though telemetry succeeds. This may be invisible if production still uses a legacy JWT service-role key.

**Required action:** before changing production configuration, identify the key type without revealing or copying its value into chat/logs. Then standardize a shared server-side Supabase REST client that always sends `apikey` and adds `Authorization: Bearer` only for legacy JWT service-role keys. Add tests for both key formats and verify profile, messaging, moderation, notifications and telemetry against a non-production project.

Do not rotate or replace the live key as part of this audit.

### Positive control — JWT authentication

The auth service verifies signed Supabase JWTs using the project's JWKS, restricts algorithms to ES256/RS256, checks audience and issuer, and requires expiry, subject, issuer and audience claims. The administrator role is derived server-side from `OWNER_USER_ID` when configured; otherwise it falls back to `OWNER_EMAIL`.

The UUID-based owner setting is preferable because email addresses are mutable. The live Render value remains unverified. No owner UUID was guessed or changed.

### Positive control — community profile privacy filters

The public profile search and public profile retrieval queries explicitly require both `visibility=public` and `show_in_directory=true`, and return a limited public field set. The current user's own profile uses a separate owner-scoped query. This is a useful privacy boundary in the backend source.

### Medium priority — no automated backend test suite found in expected paths

The inspected mainline does not contain the expected `backend/tests`, `backend/pytest.ini`, or `backend/pyproject.toml` paths, and the backend requirements do not include pytest. GitHub code search also returned no matches for common auth-test markers. This is not proof that no tests exist anywhere in the repository, but there is no discoverable backend test harness in the expected locations.

Before adding spend controls or changing authentication, establish a backend test harness and CI workflow. Minimum coverage should include:
- valid, expired, malformed and wrong-issuer JWTs;
- owner UUID and ordinary-user role separation;
- admin endpoints reject creator tokens;
- public/private profile visibility and directory opt-out;
- both legacy JWT and new Supabase secret API key header behavior;
- cross-user access denial for messages, notifications, projects and files;
- provider timeout, telemetry failure, quota exhaustion and concurrent reservation behavior.

## Release gates

1. Confirm the production Supabase key type without exposing its value.
2. Implement and test a shared Supabase REST authentication helper before switching key formats.
3. Confirm `OWNER_USER_ID` in Render through a controlled owner verification; do not infer it from email.
4. Add a reproducible backend test harness and CI before implementing financial admission controls.
5. Keep live provider credentials and Supabase service credentials backend-only.

## Change record

- Documentation only.
- No secrets read, printed, or committed.
- No production configuration changed.
- No Supabase SQL executed.
- No deployment triggered.
