# Media asset write-boundary hardening plan — 2026-11-30

## Status
Design/audit only. No production schema, grants, policies, storage objects, or deployed services changed.

## Verified current state
- Live `public.media_assets` uses the legacy columns `id, owner_id, project_id, file_name, file_type, storage_path, metadata, created_at`.
- Authenticated has table-level SELECT/INSERT/UPDATE/DELETE grants.
- An owner-scoped authenticated ALL policy checks `owner_id = auth.uid()` for both USING and WITH CHECK.
- The current main FastAPI route registration does not expose dedicated CRUD/upload endpoints for `media_assets`.
- The current main frontend does not show direct Supabase `.from('media_assets')` calls. The existing media/project flows use project snapshots/local storage; this is not evidence of a completed private media-asset API.
- The proposed generator compatibility draft adds normalized columns but deliberately leaves the existing client write grant and owner ALL policy in place. It therefore does not harden the media write boundary.

## Risk
Owner RLS prevents a user from modifying another user's rows, but it does not enforce application-level file validation, storage-path ownership, MIME signature checks, moderation, quota/credit admission, generation provenance, or audit/versioning. A client with direct INSERT/UPDATE/DELETE rights can bypass those application controls if it can write a row and/or corresponding object through another permitted path.

## Safe target boundary
1. Browser requests a media operation from authenticated backend API; it never writes the media row directly.
2. Backend derives owner UUID from verified Supabase JWT, not request body.
3. Backend validates operation, project ownership, object key prefix, allowed bucket, MIME allowlist and file signature, byte limit, and moderation outcome.
4. Upload uses a short-lived signed upload capability or a server-controlled Storage path. Never accept arbitrary bucket/path from browser.
5. Backend inserts/updates/deletes `media_assets` using service role, with audit metadata and idempotency where appropriate.
6. Browser reads only its own media rows via SELECT policy, or through a narrowly scoped API. Public sharing is a separate explicit per-asset capability, not a public table policy.
7. Storage remains private by default. Downloads use short-lived signed URLs; URLs are treated as bearer secrets and are not persisted in logs, analytics, public metadata, or long-lived browser storage.

## Migration sequence — not yet approved or executable
**Phase A — inventory and compatibility**
- Search every frontend route, service, background task, test, and external integration for direct `media_assets` writes and Storage mutations.
- Verify current Storage policies for every bucket and whether any app version depends on client-side writes.
- Add backend read/write endpoints and tests before changing grants.
- Add observability for legacy client writes without logging signed URLs or private prompt contents.

**Phase B — backend write path**
- Implement owner-bound API methods with strict validation and private Storage semantics.
- Add tests for cross-owner project IDs, path traversal, MIME spoofing, oversized files, duplicate/idempotent uploads, deletion, and signed URL expiry.
- Test the API against a disposable clone of the verified live schema and Storage policy model.

**Phase C — cutover**
- Deploy backend API first, but do not enable generation or change grants until compatibility checks pass.
- Confirm supported client versions use the API.
- In a separately reviewed transactional migration: replace authenticated ALL policy with authenticated SELECT-only owner policy; revoke authenticated INSERT/UPDATE/DELETE table privileges; retain service-role/backend access; verify service_role bypass-RLS behavior and grants.
- Test old and new clients, private reads, upload, deletion, and signed downloads. Have a rollback plan before applying to production.

## Acceptance tests required before production
- Authenticated user A cannot SELECT/INSERT/UPDATE/DELETE user B's media.
- Authenticated user cannot INSERT/UPDATE/DELETE any media row directly after cutover.
- Backend service role can create/update/delete only after validating the authenticated owner and resource relationships.
- User cannot attach media to another owner's project.
- Storage object paths cannot escape the owner's namespace or switch buckets.
- Private objects are not publicly retrievable; signed URL expiry is enforced.
- Existing project/media records and object paths remain intact after migration and rollback rehearsal.
- No provider call or credit debit occurs until a signed quote is validated and an atomic reservation is accepted.

## Explicit blockers
- No dedicated media-assets API currently exists on main.
- No complete client/version inventory has been proven.
- No live-schema clone including Storage policies has been tested.
- No migration-history baseline has been reconciled.
- Therefore **do not revoke authenticated media writes in production yet**; doing so before the API cutover could break any client or integration still depending on direct writes.
