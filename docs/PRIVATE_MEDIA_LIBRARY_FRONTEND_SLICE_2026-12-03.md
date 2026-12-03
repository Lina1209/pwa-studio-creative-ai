# Private Media Library frontend slice

Date: 2026-12-03
Branch: `integration/private-media-library-frontend`
Base: current `integration/canonical-studio-assembly`

## Included

- Replaces the Media Library placeholder with an authenticated personal library UI.
- Lists owner-scoped assets through `GET /api/media` with bounded pagination.
- Uploads through `POST /api/media/upload`; no browser-side direct Storage write or signed upload URL.
- Previews and downloads via the authenticated backend download proxy.
- Filters by media type and project, searches by filename, and sorts by date/name/size.
- Clears preview object URLs, aborts stale list requests, and invalidates old account requests on account switching.
- Uses existing local/cloud project list for project association; backend validates project ownership independently.

## Security and privacy

- Every request carries the current Supabase access token in the Authorization header.
- UI does not accept a caller-supplied owner identifier.
- Files remain private; upload metadata is marked pending moderation by the backend.
- No public publishing, deletion, or direct Storage URL exposure is added.

## Validation boundaries

The frontend workflow checks JavaScript syntax and existing Kati UI contracts. Backend API/service tests are in PR #96 and passed on its exact head. Browser-level end-to-end testing and a real staging Supabase Storage roundtrip are still required. This does not claim upload/download has been exercised against the live project.

## Remaining work

- Attach library assets to Mini Cinema scene/stage records with durable project save/load semantics.
- Test login/logout/account-switch behavior in browser.
- Verify upload/download in isolated staging with two users and cross-owner denial.
- Implement shared atomic quota/rate limiting, inspection/moderation and publishing gates before broad upload availability.
- Reconcile and remove any legacy browser-side direct writes only after a separately reviewed permission cutover.

The canonical backend requirements now declare `python-multipart`, required by FastAPI's multipart `UploadFile` route at application import/runtime. The private media backend workflow installs it explicitly; the full backend and admin-auth CI now run against the updated canonical dependency set.
