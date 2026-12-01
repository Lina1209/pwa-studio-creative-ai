# Payment orders, webhook intake and fulfillment review
Date: 2026-12-01
Reviewed source: PR #2 branch `integration/clean-review` @ `5fed507113b953574bab7e2d53c39dacc8791c4c`
Scope: migrations 0052–0053, 0072–0079; payment order/provider/fulfillment services; payment tests.
Status: source review only. No production migration, payment provider, checkout, webhook route, worker, or live payment was enabled.

## Executive decision

The legacy branch contains a thoughtful provider-neutral payment foundation with strong exactly-once fulfillment patterns. It is **not a live payment system and is not launch-ready**. Do not merge PR #2 wholesale or apply these migrations directly: the branch remains a large divergent draft with known migration identity collisions.

The reviewed design can be selectively reused after reconciliation with current main and fresh PostgreSQL 17 + disposable Supabase validation.

## Positive controls confirmed in source

1. **Server-calculated pricing:** catalog-backed order RPCs derive amount/currency/quantity from immutable approved credit-pack or plan versions; browser-supplied price is not authoritative.
2. **Order idempotency:** unique (user_id, idempotency_key), transaction advisory lock, and exact replay comparison including merchant reference, provider, amount, currency, description and metadata.
3. **Webhook trust boundary:** the database RPC is service-role-only; the Python contract requires a concrete server-registered provider adapter to verify the exact raw body and normalize authenticated fields. The default registry is empty/disabled. A caller boolean is not accepted as proof.
4. **Webhook replay controls:** unique (provider_code, provider_event_id), raw-body SHA-256, normalized order amount/currency/provider-payment-ID checks, and revalidation on replay in migration 0079.
5. **Atomic success handoff:** a verified succeeded event and its one-per-order fulfillment outbox row are inserted in the same transaction. Duplicate event delivery reuses the same outbox row.
6. **Immutable purchase intent:** each order is bound to one approved catalog version snapshot; later catalog changes cannot silently alter the purchased quantity, price, currency or period.
7. **Fenced fulfillment:** bounded SKIP LOCKED claims, expiring random lease tokens, hard attempt ceiling, stale-worker rejection, and manual-review parking.
8. **Exactly-once entitlement boundary:** migration 0078 creates a purchased credit lot or paid plan assignment and marks the outbox completed in one database transaction. A timeout after commit is reconciled by replay; no second entitlement should be created.
9. **Subscription stacking:** a per-user transaction advisory lock serializes separately paid orders so concurrent purchases do not calculate the same period end.
10. **Privilege separation:** payment tables have RLS enabled and client roles revoked; privileged RPCs are SECURITY DEFINER with fixed search_path and explicit service_role grants. The immutable purchase and payment journals are protected by triggers.

## Confirmed launch blockers / missing capabilities

### P0 — no concrete provider integration
- `payment_provider_contracts.py` defines a protocol, not an actual payment provider adapter.
- No production-ready raw-body signature verifier, timestamp/replay-window implementation, provider account/environment binding, or provider-specific reconciliation API was found in the reviewed service.
- No public webhook route or checkout route is registered by the reviewed module; comments explicitly say the service is not called by a public route.
- The registry defaults disabled and requires concrete server-registered adapters when enabled.
- Therefore the code does not currently accept real payments. Keep it disabled until a provider is selected and its official verification rules are implemented and tested.

### P0 — refunds, chargebacks and disputes are not implemented
- Payment-order states include `partially_refunded` and `refunded`, but the normalized event allowlist accepts only pending/succeeded/failed/cancelled.
- No verified refund/dispute webhook event, cash-refund command, provider refund API, refund journal, credit-lot reversal/compensation, or paid-plan cancellation/adjustment flow was found in this payment module.
- Do not infer that a database status value means the refund lifecycle exists.
- Before real-money launch, define separate cash refund vs internal credit compensation, partial refund allocation, chargeback/dispute handling, already-spent purchased credits, plan period revocation/adjustment, fees, and audit/reconciliation rules. Never silently make a cash refund by editing a credit balance.

### P0 — recurring subscription lifecycle is incomplete
- The code creates a fixed-duration paid plan assignment and stacks later paid periods.
- No recurring mandate/token lifecycle, automatic renewal charge orchestration, retry/dunning, cancellation-at-period-end, renewal notification, or provider subscription reconciliation was identified.
- The current implementation should be described as a one-time purchase of a fixed plan period, not an automatically renewing subscription, unless a separate renewal system is designed and validated.

### P1 — workers and activation scheduler are dormant
- `payment_fulfillment_worker.py` explicitly says it is not registered as a FastAPI startup task, route or scheduler.
- The SQL `activate_due_payment_plan_assignments` is service-role-only, but no scheduled runtime invocation was found in this reviewed payment path.
- This is safe while disabled, but after future activation it requires a durable scheduler, monitoring, retries, alerting, dead-letter/manual-review operations and a tested runbook. Do not enable by merely setting a feature flag.

### P1 — operational/manual review path is not a product feature
- The queue can park an item in `manual_review`; the reviewed worker reports counters, but no authorized finance/admin review workflow, dual-control approval, immutable human decision journal, or reconciliation dashboard was established here.
- Build a narrow permissioned operations flow before live payments. A generic admin credit grant or direct DB edit is not an acceptable repair path.

### P1 — payment event and order reconciliation is incomplete
- The database records verified provider events and order transitions, but the reviewed path does not establish a scheduled provider-vs-local settlement reconciliation, orphan payment discovery, unmatched provider transaction queue, or bank/provider statement reconciliation.
- Define how to handle a provider payment received for an unknown order, mismatched account, late success after timeout, duplicated charge with distinct event IDs, and provider-side reversal.

## Detailed implementation observations

- Migration 0052 constrains payment order identity and amount as immutable and uses append-only order transition events. Provider event rows can transition only once from received to a terminal processing outcome.
- Migration 0053 creates an order and records a normalized verified event. Migration 0072 wraps success-event ingestion to create the fulfillment outbox atomically. Migration 0079 strengthens replay validation for normalized amount, currency and provider payment ID.
- Migration 0073 closes a replay gap by requiring the merchant reference to match the original order.
- Migrations 0074–0076 separate immutable purchase facts from mutable queue state, add bounded leases/batches and fence stale claims.
- Migration 0077 binds each order to an immutable approved catalog snapshot.
- Migration 0078 is the critical exactly-once boundary: entitlement and outbox completion commit or roll back together.
- The Python worker correctly treats unexpected/timeout fulfillment outcomes as unknown and does not blindly fail/retry them; the next lease can replay the atomic RPC.
- The service-role payment API is a privileged internal boundary. Any future HTTP route must derive user_id from a verified JWT, select only approved catalog IDs, enforce ownership and rate limits, and never accept arbitrary amount/currency/credit quantity from the browser.

## Tests and evidence limits

Reviewed test assets include:
- `backend/tests/test_payment_orders.py`
- `backend/tests/test_payment_fulfillment_worker.py`
- `supabase/tests/payment_order_migration_test.sql`
- `supabase/tests/payment_fulfillment_integration_test.sql`

PR #2 metadata reports a successful PostgreSQL 17 integration run (run `46392447491`) that included payment and concurrency checks. This is historical evidence for the exact PR #2 head at that time, not a fresh run performed during this audit and not proof of compatibility with current main or live Supabase.

Required fresh tests before integration:
1. Replay same order idempotency key concurrently; reject changed user/provider/merchant reference/catalog version/amount/currency.
2. Replay same provider event ID with same and changed raw payload digest and changed normalized payment ID/amount/currency.
3. Deliver distinct success event IDs for the same order concurrently; assert one outbox and one entitlement.
4. Race success against failure/cancel/late events; assert terminal transition policy and no entitlement on failed/cancelled orders.
5. Crash before/after fulfillment commit; reclaim expired lease; prove exactly one credit lot or plan assignment.
6. Stale worker completes/fails after lease reclaim; assert fenced rejection.
7. Two separate paid plan orders for one user fulfill concurrently; assert non-overlapping sequential periods.
8. Refund/chargeback and partial refund lifecycle tests, including credits already consumed and plan already used.
9. RLS/grant/security-definer tests under anon, authenticated and service_role; verify no client can invoke privileged RPCs or read other users' orders.
10. Real provider sandbox tests for signature rotation, timestamp tolerance, raw body fidelity, replay, account/environment binding, and provider lookup/reconciliation.

## Reuse decision

Reuse as candidate design, not as production-ready code:
- payment order and event journal model;
- approved immutable purchase snapshots;
- verified-webhook adapter contract;
- success-to-outbox atomic handoff;
- lease-fenced fulfillment worker;
- atomic purchase entitlement fulfillment.

Do not enable until:
- one provider adapter is concretely implemented and sandbox-verified;
- refund/dispute policy and workflow are designed;
- recurring-vs-one-time subscription semantics are explicitly chosen;
- finance/admin reconciliation and audit controls exist;
- the schema is reconciled to current main's actual migration ledger and rerun cleanly on PostgreSQL 17 and disposable Supabase;
- integration tests and a rollback/incident runbook pass.

## Safety boundary

This review changed documentation on the audit branch only. No payment provider was configured, no checkout/webhook/worker was enabled, no migration was applied, no production data or secrets were touched, no payment was made/refunded, and no deployment was triggered.
