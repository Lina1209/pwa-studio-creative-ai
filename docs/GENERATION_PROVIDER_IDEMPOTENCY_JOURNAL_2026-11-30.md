# Provider idempotency and attempt journal

Proposal only. No provider calls or live generation endpoint are enabled.

A database cannot guarantee exactly-once execution across an external provider. This journal creates one durable row per (job, logical job attempt), with a stable provider idempotency key and request hash. Repeating prepare with the same identity returns the same row/key; a changed hash or key fails closed.

State flow: prepared → submitted → succeeded | failed | unknown.
- prepared: durable attempt identity exists.
- submitted: provider request initiated.
- unknown: timeout or lost response; outcome is ambiguous and must be reconciled before another logical operation.
- succeeded/failed: terminal provider outcome.

Every mutation is fenced by the current unexpired job lease token. A stale worker cannot update the journal after lease reclaim. The journal stores only provider request ID, a safe result reference and sanitized error code—never API keys, raw prompts, or raw response bodies.

Before live use, each provider adapter must verify idempotency support, key retention and status lookup. Retry the same provider operation with the same key; do not create a new key on timeout. Providers without idempotency support require an explicit duplicate-risk/reconciliation policy. Output validation, moderation, private Storage ingestion and credit settlement remain separate gates.

Disposable PostgreSQL 17 tests cover stable-key replay, identity mismatch, unknown outcome and stale-worker fencing. SQL remains in supabase/proposals/.