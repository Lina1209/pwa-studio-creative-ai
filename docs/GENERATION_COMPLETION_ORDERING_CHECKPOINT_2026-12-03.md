# Generation completion ordering checkpoint — 2026-12-03

## Added
- A pure completion state contract spanning provider confirmation, output validation, private object storage, media metadata, wallet settlement, and job success.
- Every operation receives a stable job-scoped idempotency key.
- Job success is explicitly last: it cannot be planned before durable media metadata and confirmed wallet settlement.
- Unknown outcomes route to reconciliation and cannot settle or complete.
- Private object requirement and owner/job storage-key scoping are validated.

## Recovery model
- Storage upload succeeds but metadata insert fails: retry exact object and metadata operation; do not eagerly delete the object.
- Metadata succeeds but settlement is unavailable: retain job in collecting/settlement-pending state; do not mark succeeded.
- Wallet settlement succeeds but job status update fails: replay exact settlement key and then retry final job transition; settlement must be immutable and idempotent.
- Any mismatch in replay identity, output digest, tariff snapshot, provider usage, or settlement key is a conflict requiring reconciliation, not a second charge.
- Provider outcome unknown: keep hold and do not publish output as completed.

## Boundaries
This is a pure domain contract and test set. No live Supabase SQL, Storage, media_assets, wallet RPC, provider, worker process, Render setting, or deployment was changed. The storage and settlement adapters still need implementation and isolated PostgreSQL tests before any live integration.
