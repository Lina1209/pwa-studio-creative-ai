# Production admin authorization smoke test — 2026-12-03

## Purpose

This runbook describes a read-only production check for the owner/admin identity boundary. It does not require changing Render, Supabase, profiles, JWT signing settings, secrets, or database grants.

## What has been verified

- The target Supabase project is the intended `PWA Studio Cr AI` project (ref `kpfhliahuhdwskldilrl`); no mirror project was queried.
- A read-only query found the known owner account's profile row has role `admin`. The query result was reduced to a boolean/count and no user UUID was copied into this document.
- The backend auth implementation derives the API role from `OWNER_USER_ID` when that setting is present. In that case it takes precedence over `OWNER_EMAIL`.
- If `OWNER_USER_ID` is absent, the backend falls back to the email claim and `OWNER_EMAIL`. The database profile role is not consulted by this backend dependency.
- The database `public.is_admin()` function independently checks `profiles.id = auth.uid()` and `profiles.role = 'admin'`. Therefore the backend env-based role and database role can drift unless the immutable owner UUID is aligned.

## Important limitation

The Render environment value for `OWNER_USER_ID` was deliberately not read. It is a production configuration secret/value and must remain private. Consequently, the backend UUID and the Supabase admin-profile UUID have **not** been proven equal.

Do not paste access tokens, refresh tokens, service-role keys, JWT signing secrets, or user UUIDs into GitHub issues, pull requests, or ChatGPT.

## Read-only verification procedure

Run this while signed in to the PWA Studio as the owner:

1. Open the API documentation page: `https://pwa-studio-creative-ai.onrender.com/docs`.
2. Use the API's **Authorize** control with the current owner's ordinary Supabase access token only. Never use the service-role key.
3. Call `GET /api/auth/me`.
   - Expected: HTTP 200 and role `admin`.
   - The returned identity should be the currently signed-in owner.
4. Call `GET /api/admin/me`.
   - Expected: HTTP 200 and `access: "owner"`.
5. Sign out and repeat with an ordinary creator account, if available.
   - Expected: `GET /api/auth/me` returns HTTP 200 with role `creator`.
   - Expected: `GET /api/admin/me` returns HTTP 403.

These are GET requests only. They do not create, update, or delete records.

## Interpreting failures

- `401`: token absent, expired, invalid, or rejected by the configured JWT/JWKS issuer/audience/algorithm checks. Do not weaken JWT verification to make it pass.
- `403` for the owner: likely backend owner UUID/email configuration mismatch, or the account is not recognized as admin by the backend. Compare the owner UUID privately in the Render Environment page against the Supabase Auth user ID/profile ID. Do not disclose either value.
- `503`: backend authentication configuration or JWKS lookup is unavailable. Investigate configuration/network status without exposing secrets.
- Creator gets `200` on `/api/admin/me`: stop; treat as a security incident and do not proceed with admin operations.

## Safe remediation rule

If the private UUID comparison fails, do not change the database role, grants, RLS, or JWT signing configuration as a workaround. Correct only the intended Render `OWNER_USER_ID` value after the owner confirms the exact target UUID, then perform the read-only smoke test again. Any Render environment change and resulting deploy require separate explicit approval.

## Evidence boundary

The automated tests in PR #91 use dependency overrides and mocked moderation services. They prove the route/dependency contract in CI, not production JWT verification. The smoke test above is the remaining runtime gate.
