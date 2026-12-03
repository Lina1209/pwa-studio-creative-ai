# Generation reconciliation worker checkpoint — 2026-12-03

## Implemented contract

- Claims only `generation.reconcile` events.
- Loads the saved provider job ID and calls status lookup only.
- Accepted/running observations are persisted and requeued with bounded delay.
- Unknown observations are persisted and requeued; the customer credit hold remains untouched.
- Terminal observations are persisted and acknowledged for a separate settlement policy.
- No submit, cancel, collect, wallet capture, wallet release, or automatic refund is performed.
- Batch size, lease duration, retry delay, worker identity, and expired-lease reclaim are validated/bounded.
- Unit tests cover terminal, running, unknown, event filtering, and invalid bounds.

## Not yet implemented

No concrete provider adapter, database repository method for reconciliation, worker runner wiring, output collection, media storage, usage settlement, or provider-confirmed no-charge/refund policy is connected. The existing proposed outbox SQL creates reconciliation events but its reconciliation claim/persistence operations still need their own proposed SQL and disposable PostgreSQL tests before an executable deployment.

This is a pure orchestration contract. It is not started by FastAPI and does not contact providers unless explicitly invoked with injected adapters. No live Supabase, Render, provider, payment, or deployment settings were changed.
