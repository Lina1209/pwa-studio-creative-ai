# Storage quota ledger foundation

This change adds a private, server-owned accounting ledger and atomic RPCs. It
does not expose an upload API or change the Storage bucket policies.

## Accounting model

- Each upload attempt first reserves a declared byte count against the user's
  quota. A per-user PostgreSQL advisory lock makes the admission check atomic
  across concurrent attempts and across both media buckets.
- The server must generate the object path and verify it belongs to the
  authenticated user's UUID before asking for a reservation.
- After upload, the server must read the actual object size from trusted
  Supabase Storage metadata. Never pass a browser-reported size to
  `finalize_storage_quota`.
- Finalization accepts only a positive actual size no larger than the
  reservation. An oversized object is marked rejected; its reserved bytes remain
  charged until the server confirms deletion and marks the ledger row deleted.
- A completed object's quota is released only after the server confirms the
  Storage deletion succeeded and then calls `mark_storage_object_deleted`.
- A reservation may be released only after the server has confirmed that no
  object was created. Do not auto-release stale reservations based only on
  age; reconcile against Storage first.

## Security

The ledger has RLS enabled and no anon/authenticated table grants. All four
RPCs are executable only by `service_role`. Functions are SECURITY DEFINER
with an empty search_path and validate user-owned path prefixes. Client
applications cannot read or mutate the ledger directly.

## Not yet implemented

- No signed upload URL or direct client upload is enabled.
- No byte streaming, full media parsing, malware scan, moderation, or
  Storage-object metadata reconciliation endpoint is included.
- No private download-link or deletion API is included.
- The existing source migrations contain conflicting bucket size limits
  (100 MiB and 250 MiB for studio-media) and duplicate numeric migration
  prefixes. Do not apply this migration until the live migration ledger,
  bucket settings, and effective object limits have been inspected.
- The per-user quota is passed by the future server caller; a production
  configuration/default and separate export quota still need an explicit
  product decision.

## Rollout gate

This is a schema/service foundation only. Before production use, inspect the
live Supabase schema and migration history, settle bucket limits, choose the
quota policy, add an upload endpoint that enforces this reserve -> upload ->
trusted metadata verify -> finalize -> cleanup sequence, and test cross-user
isolation and concurrent reservations. No live database, bucket, secret,
Render setting, or deployment was changed by this PR.
