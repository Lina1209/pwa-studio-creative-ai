# Supabase reconciliation repository adapter — 2026-12-03

Added a service-role RPC adapter for the proposed reconciliation persistence functions.

- Claims are hard-filtered to `generation.reconcile`.
- Lease owner and fencing token are carried through observation, retry, and acknowledgement calls.
- Provider job identity is loaded through an injected trusted loader; it is not accepted from event payload text.
- RPC and transport failures are normalized without exposing credentials or raw provider data.
- Adapter has no direct table access and does not collect outputs or settle wallet holds.

The adapter is not wired into a running worker process. Its RPC methods depend on the proposed reconciliation SQL, which is tested only in disposable PostgreSQL. No live Supabase changes were made.
