# Pixel Work budget architecture decision

**Status:** design-only proposal; no runtime implementation or database migration is included.  
**Related work:** PR #75 (Pixel Work specification), PR #76 (policy/plan-only prototype), PR #2 (candidate generation jobs and credit-ledger foundation), PR #55 (finance/generator reconciliation).

## Decision

Pixel Work needs its own budget namespace. It must not spend:
- creator/customer generation credits;
- Kati's separate assistant budget;
- another user's funds or another agent's allowance.

Do not create a second copy of the customer wallet, quote store, credit-hold lifecycle, or append-only ledger merely to support Pixel.

However, the current candidate customer-credit schema in PR #2 is not automatically reusable as a Pixel budget account. Its wallet and lifecycle are user-credit concepts, with user ownership and credit amounts. Pixel Work accounting is provider-cost accounting (for example, USD), tied to agent identity, task identity, provider/model, and a maximum cost ceiling. Reusing the tables without an explicit account-scope boundary could mix unrelated balances.

Therefore:
1. Reuse proven **ledger engineering patterns** where appropriate: append-only entries, atomic reservations, idempotency keys, row locking, immutable pricing/budget snapshots, and explicit capture/release.
2. Reuse the same physical ledger tables only if a reviewed schema change introduces an explicit account namespace (for example, `account_scope` + `account_id`) and database constraints/RLS/RPCs prove strict isolation. Do not assume the current `user_id` wallet supports this.
3. If safely generalizing the existing tables is too invasive, create a narrowly scoped Pixel Work budget account/ledger subsystem. This is not a second customer wallet: it must be limited to internal agent operating budgets and must not expose customer credit operations.
4. Keep the Work budget separate from the customer's credit balance and from `ai_usage` telemetry. `ai_usage` remains observational telemetry, not an authorization or balance source.

## What the candidate branch currently provides

The inspected `integration/clean-review` branch (PR #2) contains candidate migrations for:
- durable generation jobs and transactional outbox;
- customer credit wallets, holds, and append-only ledger;
- atomic job admission and credit reservation;
- idempotent completion/capture and release lifecycle;
- provider-cost ceiling checks for generation jobs;
- later credit-lot allocation and lot-aware lifecycle.

These are candidate branch artifacts only. PR #2 is open, draft, and merge-conflicted. The migrations have not been verified as applied to the intended production Supabase project. They must not be treated as live capabilities.

The current generation worker contract is image-job oriented and adapter-driven. It is not a general Pixel Work task runner. Pixel requires its own task kinds, worker contract, and tool authorization.

## Proposed Pixel Work accounting model

A future implementation should represent:

- `agent_id`: fixed server-side identity `pixel_work`;
- `budget_scope`: internal Work operating budget, distinct from customer credits;
- `budget_account_id`: server-owned account identifier;
- `task_id`: durable Pixel task identifier;
- `reservation_id`: idempotent reservation for a task attempt or bounded task;
- `provider` and `model`: actual provider/model used;
- `estimated_cost_usd`: conservative preflight estimate;
- `maximum_cost_usd`: server-authored hard ceiling;
- `actual_cost_usd`: reconciled provider-reported cost where available;
- `status`: reserved, captured, released, or reconciliation_required;
- immutable policy/budget snapshot and audit timestamps.

The account owner, agent identity, budget scope, permitted task kinds, and cost ceiling must be derived or validated server-side. Never trust these fields from request JSON.

## Reservation and settlement lifecycle

1. Authenticate the owner using the existing verified Supabase JWT path.
2. Authorize the requested Pixel task kind and tool capability using a server-side allowlist.
3. Estimate cost conservatively. If price or cost is unknown, fail closed before a provider call.
4. Atomically reserve against the Pixel Work budget account using a unique idempotency key. A duplicate request must return the existing reservation/task, not reserve twice.
5. Persist a durable task and outbox event in the same transaction as the reservation.
6. A worker claims the task with a lease and heartbeat. It may invoke only explicitly authorized tools.
7. Record provider/model, request identifiers, and actual cost. Do not assume a provider timeout means no charge; mark ambiguous outcomes for reconciliation and block further spending if the ceiling cannot be established.
8. Capture actual cost and release unused reservation atomically. Retries must not double-capture or double-release.
9. Append an immutable audit/ledger entry for every reservation, capture, release, adjustment, and reconciliation.
10. Enforce per-task and aggregate daily/monthly ceilings, concurrency limits, maximum duration, and cancellation.

## Separation invariants

These must be database-enforced and tested, not merely documented:

- Pixel reservations can debit only the `pixel_work` operating-budget account.
- Customer generation jobs can reserve only customer credit accounts.
- Kati's budget is a different account namespace and is never a fallback for Pixel.
- No cross-scope transfer is allowed by ordinary task RPCs.
- A task cannot change its agent identity, account, cost ceiling, or owner after admission.
- The client cannot write balances, reservations, ledger entries, provider costs, or task ownership.
- Unknown cost, missing price, expired reservation, invalid lease, or inconsistent balance blocks provider execution.
- Provider-reported cost and customer-facing credit debit remain distinct measurements.

## Integration path

### Stage A — design and tests only
- Keep PR #76 plan-only; do not add a provider call or database write.
- Define account-scope semantics and threat model.
- Add tests proving Pixel, Kati, and customer-credit isolation.
- Decide whether a generalized ledger schema is safe after reviewing the complete candidate migration chain and the intended production schema baseline.

### Stage B — durable, no-provider task admission
- Add a Pixel-specific durable task type and persistence contract.
- Add atomic budget reservation and outbox admission.
- Use a mock worker and zero external provider spend.
- Test duplicate requests, concurrent reservations, exhausted budgets, cancellation, lease expiry, and recovery.

### Stage C — restricted read-only execution
- Enable only repository read, web search, and file analysis.
- Enforce per-tool authorization at execution time, not only at planning time.
- Add provider cost reconciliation, hard ceilings, audit logs, and kill switch.
- Verify Kati remains available when Pixel's budget is exhausted.

### Stage D — narrowly scoped repository changes
- Only after explicit approval, allow Pixel to prepare changes on a dedicated branch and open a draft PR.
- No shell or arbitrary code execution, production DB writes, secrets access, deployment, merge, payments, or destructive actions.

## Explicit non-goals

This proposal does not:
- activate paid generation or payments;
- change customer credit balances or pricing;
- create or fund Pixel's real budget;
- call an AI provider or incur provider charges;
- create a worker service, API route, database migration, or production configuration;
- change Kati's prompt, route, identity, or budget;
- merge PR #2, #55, #75, or #76;
- deploy to Render or apply migrations to Supabase.

## Readiness gate

No live Pixel Work execution should be enabled until the intended Supabase project's actual schema has been inventoried, the canonical migration baseline is reconciled, the account-scope isolation is database-enforced, concurrency and recovery tests pass, and the owner has explicitly approved the budget ceiling and enabled capabilities.
