# Isolated staging environment readiness (2026-12-08)

## Status: not provisioned

This is a safe staging plan only. It does not provision services, create a Supabase project, add secrets, run migrations, or change production.

## Verified repository configuration

- `render.yaml` defines one Render web service: `pwa-studio-creative-ai-api`.
- That service sets `APP_ENV=production`; no separate staging service is defined.
- Browser config `supabase-config.js` points to production Supabase project `kpfhliahuhdwskldilrl`.
- Backend settings accept `APP_ENV=development|production|test`; Supabase URL and service-role credential are backend environment variables.
- Code documents the service-role credential as server-only.
- The cloud-storage setup guide is stale: it describes browser-only drafts and says private media storage is not connected, which no longer matches the media upload/preview work in the open PR chain. Do not execute its old migration instructions against production.

## Required isolation before end-to-end media tests

### 1. Provision a dedicated staging Supabase project

Create a new, separate Supabase project explicitly for staging. Do not use the production project `kpfhliahuhdwskldilrl` or the unrelated mirror project. Keep staging credentials separate; never copy production service-role/secret keys into staging.

### 2. Provision a separate Render staging service

Create a second Render web service from the repository, using the backend Dockerfile. It must have a distinct service name and its own environment variables.

Required staging values:
- `APP_ENV=test` (or a dedicated non-production value if validation is later extended);
- `SUPABASE_URL` = staging project URL only;
- `SUPABASE_SERVICE_ROLE_KEY` = staging-only server credential;
- `OWNER_EMAIL` / `OWNER_USER_ID` = staging test owner only;
- `CORS_ORIGINS` = staging frontend origin only;
- AI provider keys only if a test requires them; prefer mocked providers and spending limits.

Do not reuse the production service, production environment group, or production credentials.

### 3. Create a separate staging frontend configuration

The current `supabase-config.js` is production-bound. Do not use it for staging tests. Use a distinct staging frontend configuration with only the staging Supabase URL and publishable key. A publishable key may be client-side; a service-role/secret key must never be placed in browser files, HTML, JavaScript, source maps, or frontend build variables.

The staging frontend must call the staging API and staging Supabase project only. Add a visible non-production banner.

### 4. Apply schema only to staging

After independently verifying the staging project reference:
1. Inspect the staging database and storage configuration.
2. Apply the reviewed migration chain to staging only.
3. Verify RLS, private buckets, object-size limits, and service-role-only RPC grants.
4. Seed two disposable test users and test ownership boundaries.
5. Never run migration SQL from this plan against production.

### 5. End-to-end test matrix

- Upload valid image, audio, and video files.
- Reject unsupported MIME, mismatched file signatures, and files over the configured limit.
- Interrupt an upload; retry with the same idempotency key.
- Repeat a completed upload; verify no duplicate Storage object or metadata row.
- Retry the same key with different file contents; verify conflict.
- Exercise stale-operation recovery and transient Storage failures.
- Preview image/audio/video, including byte-range playback.
- Download the original file and filename.
- Confirm user A cannot list, preview, or download user B's assets.
- Switch accounts while uploads are pending; verify the prior account's queue cannot be replayed.
- Confirm no public object URLs and no service-role key in browser requests or assets.

## Release gates

Do not merge the media PR chain or deploy to production until:
- latest PR commits have green required CI checks;
- the migration chain passes in disposable PostgreSQL and the dedicated staging Supabase project;
- manual two-account isolation and upload recovery tests pass;
- production migration and deployment steps are separately reviewed and explicitly approved.

## Outstanding prerequisites

- A new staging Supabase project has not been confirmed.
- A separate Render staging service has not been confirmed.
- No staging secrets have been configured.
- No staging migrations or end-to-end tests have been run.
