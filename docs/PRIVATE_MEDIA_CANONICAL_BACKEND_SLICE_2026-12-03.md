# Private media backend integration slice

Date: 2026-12-03
Branch: `integration/private-media-api-backend-slice`
Base: `integration/canonical-studio-assembly`

## Included

- Authenticated owner-scoped media list and detail routes.
- Backend-proxied upload to the existing private `studio-media` bucket.
- Backend-proxied download; no signed Storage URL is exposed to the browser.
- Owner-folder path validation, file signature checks, 50 MiB file limit, 51 MiB bounded multipart request guard.
- Metadata redaction and the existing deletion-visibility predicate.
- Optional project association validated against the authenticated owner.
- Focused route, service, streaming, and ASGI upload-limit tests.
- Reuse of canonical `service_role_headers()` for JWT and opaque Supabase server keys.

## Deliberately excluded

- The large, divergent frontend `app.js`, `index.html`, and `styles.css` changes from PR #57. These must be reconciled separately against current canonical UI to avoid overwriting newer Kati, navigation, and studio work.
- Media deletion lifecycle/outbox worker, schema migrations, quota/rate limiter, malware scanning, moderation approval/publishing, and any direct client-write cutover.
- No schema, RLS, grants, bucket policy, or production data changes.

## Compatibility evidence and limits

The target live schema has a `media_assets` table with the legacy columns used by these routes, and the existing `studio-media` bucket is private with a 100 MiB per-file bucket limit and an allowlist matching the accepted MIME types. The API's 50 MiB limit is lower than the bucket ceiling. Object paths use the verified owner UUID folder.

CI uses mocked HTTPX for Supabase REST/Storage interactions and a disposable ASGI app for request-body enforcement. It does **not** prove a real Supabase upload/download roundtrip, signed URL behavior, or live JWT authorization.

## Release gates

1. Run an authenticated upload/list/download roundtrip in isolated staging, with two distinct users and a cross-owner denial check.
2. Verify failed metadata insert compensation and detect/report any orphaned object.
3. Complete the frontend integration separately, then verify account switching clears previews and stale requests.
4. Choose and implement a shared atomic rate limiter and per-user quota before enabling public uploads at scale.
5. Add moderation/inspection and explicit publishing controls before public exposure.
6. Audit all remaining browser-side direct writes to `media_assets` and Storage before any permission cutover.

No production Supabase writes, migrations, grants, RLS changes, Storage mutation, Render changes, secrets access, provider spend, merge to `main`, or deployment were performed.
