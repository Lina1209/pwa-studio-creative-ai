# Direct Storage Write Lockdown

## Purpose

The legacy storage migrations granted authenticated clients direct INSERT,
UPDATE, and DELETE access to their own objects in `studio-media` and
`studio-exports`. Owner-path RLS protects object ownership, but it does not
enforce the server-owned quota ledger: a client can upload without reserving
quota or updating the ledger.

This migration removes the three known legacy write policies while preserving
the existing owner-scoped SELECT policy. It does not create an upload endpoint
and does not enable any new client capability.

## Rollout dependency

This migration is based on the storage quota ledger foundation (PR #16) and
must be reviewed/applied only after the actual Supabase migration history and
effective Storage policies have been inspected. The repository contains
multiple historical migrations with repeated numeric prefixes, so filenames
must not be treated as proof of application order.

## Expected behavior after application

- Authenticated users can continue reading objects allowed by the existing
  owner-scoped SELECT policy.
- Authenticated clients cannot create, overwrite, or delete objects through
  the three named legacy policies.
- Backend service-role operations remain possible, subject to server-side
  authorization and the service implementation.
- No upload or delete API is enabled by this migration.

## Required before rollout

1. Inspect the live Supabase migration history.
2. Inspect all effective policies on `storage.objects`, including policies
   not created by the named legacy migrations.
3. Confirm the actual bucket IDs, privacy flags, size limits, and MIME allowlists.
4. Confirm there are no currently relied-upon browser upload/delete flows.
5. Apply the quota ledger and this lockdown only in the reviewed migration
   order, with a rollback plan.

## Required before client uploads return

A server-mediated route must authenticate the user, generate the object path,
reserve quota atomically, enforce streaming byte limits, validate file signature,
upload to a private bucket, read trusted Storage metadata, finalize the ledger,
and clean up the object on failed finalization. Deletion must remove the object
server-side and mark the ledger entry deleted only after Storage confirms
deletion. Failed cleanup must retain the quota charge for reconciliation.

This migration intentionally fails closed. Do not restore client write
policies merely to make an upload UI work.
