# Pixel Work staging isolation gate — 2026-12-03

**Decision: NO-GO for staging identity-handoff tests on the currently discovered Supabase development-branch record.**

This is a read-only environment check. No database query, migration, SQL write, branch reset/rebase/merge, project creation, or configuration change was performed.

## What was checked

Canonical project:
- Name: PWA Studio Cr AI
- Project ref: `kpfhliahuhdwskldilrl`
- Region: `eu-central-1`
- Status: `ACTIVE_HEALTHY`
- PostgreSQL: 17.12

Development branch listing returned one record:
- Branch name: `main`
- Branch ID: `eb70903e-0096-4a75-9f15-fa8eab07a410`
- `is_default: true`
- `persistent: false`
- `with_data: false`
- `parent_project_ref: kpfhliahuhdwskldilrl`
- **`project_ref: kpfhliahuhdwskldilrl`**
- Preview status: `ACTIVE_HEALTHY`

The project listing returned only the canonical project. A project-detail lookup accepts the canonical 20-character project ref, but rejects the branch UUID as a project ref. No distinct preview project ref, database host, or separately addressable database identity was exposed by the available branch metadata.

## Safety conclusion

The branch record is **not proven to be an isolated database endpoint**. Its `project_ref` is identical to the canonical production project ref, and its parent ref is also the canonical project. The `with_data: false` flag and healthy preview status are not sufficient evidence of isolation.

Therefore:
- Do not run identity-handoff SQL against this branch record.
- Do not use the canonical project ref as a substitute for staging.
- Do not create or mutate a new Supabase project/branch without explicit cost and environment approval.
- Do not reset, rebase, merge, or delete the branch.
- Keep Pixel Work disabled and its RPCs uninstalled.

## Identity-handoff test plan once a distinct staging ref exists

The staging environment must have its own independently addressable project ref and database host, verified by project details before any test.

Run only synthetic identities and data:

1. Sign in two synthetic users A and B through staging Supabase Auth.
2. Send each access token to the backend. Confirm the backend's verified `StudioUser.user_id` equals the JWT `sub`.
3. Submit a Pixel task as A. Confirm the server derives requester A from the verified dependency; the request body cannot set requester, budget account, agent, price, model, tools, or approval.
4. Repeat as B. Confirm requester B is stored separately from the single fixed studio Pixel operating-account ID.
5. Attempt A-to-B requester spoofing in JSON, query, and header fields. Each attempt must be rejected or ignored; no task, reservation, ledger, or outbox mutation may occur.
6. Call the status RPC as B for A's task. It must return the same not-found result as a nonexistent task.
7. Call the service-only RPC using an authenticated user token. It must be denied.
8. Call with a service-role credential but a missing, malformed, unknown, or substituted requester ID. The backend must never derive requester identity from untrusted input; the RPC must reject invalid values.
9. Verify that all rejected cases leave the shared budget, reservations, ledger, tasks, and outbox unchanged.
10. Verify logs contain no JWT, service-role key, plaintext prompt, or encrypted payload.

## Important trust-boundary note

A service-role RPC receiving `p_verified_requester_id` cannot independently prove that the UUID came from a verified end-user JWT. That proof belongs to the backend authentication boundary. The backend must derive it from the verified `StudioUser` object created by JWT signature, issuer, audience, expiry, and subject validation; never from request input.

The existing Python unit tests and disposable PostgreSQL 17 fixtures provide synthetic contract coverage only. They do not replace the above staging integration test.

## Release gate

No production RPC/migration should be authored for application until:
- a distinct staging project ref and host are verified;
- the exact backend JWT verification configuration is aligned with the canonical Supabase signing setup;
- the two-user spoofing and status-isolation tests pass in staging;
- service-role RPC permissions and key management are reviewed.

No production changes were made as part of this check.
