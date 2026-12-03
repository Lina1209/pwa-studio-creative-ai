# Studio credit wallet — implementation checkpoint (2026-12-03)

## Delivered on the canonical integration branch

This is a preparation slice, not an activated customer billing system.

- `backend/app/services/studio_credit_wallet.py` is a provider-free wallet domain contract.
- Wallet arithmetic uses integer microcredits only: 1 studio credit = 1,000,000 microcredits.
- A versioned price snapshot separates customer-facing studio-credit rates from provider USD cost.
- Cached and uncached token use are priced separately. If cached-token usage exists but the cached rate is missing, quote calculation fails closed.
- Actual credit charge is rounded upward to the smallest wallet unit so fractional microcredits cannot create a free undercharge.
- Reserving credits moves available → held. Successful settlement moves held → spent and returns the unused remainder to available.
- A confirmed pre-provider no-charge failure releases the full hold.
- An ambiguous provider outcome retains the hold for reconciliation; it is never automatically refunded.
- A charge greater than the hold is rejected. A repeated exact settlement is idempotent.
- The proposed SQL uses a private wallet balance, immutable price snapshots, immutable append-only ledger evidence, and service-role-only RPCs. Direct table grants are revoked, including from service_role.
- Provider USD cost remains a separate accounting field from customer studio credits.

## Proposed SQL and test boundary

- `supabase/proposed/20261203_studio_credit_wallet.sql` depends on the proposed AI admission table/RPC in `supabase/proposed/20261203_ai_admission_reservations.sql`.
- Both SQL files are proposals only. Neither has been applied to the canonical Supabase project.
- A disposable PostgreSQL 17 workflow applies both proposals to a synthetic database and tests concurrent holds, exact replay, partial settlement/remainder release, overcharge rejection, full release after confirmed no-charge failure, insufficient balance, unknown-outcome hold retention, immutable records, ledger invariants and RPC-only table access.
- The test fixture contains synthetic balances and sample rates only. These are not real customer tariffs and must not be copied into production.

## Important integration gaps

The API is deliberately not wired to debit customer credits. The existing AI admission route still uses the reservation/usage path and does not call the wallet RPCs. The enforcement flag remains disabled by default.

Before wiring a paid route, implement and verify all of the following:

1. Owner-controlled creation/versioning of studio-credit price snapshots. No tariff has been invented or published.
2. A maximum-credit quote before provider submission, with a clear user-visible price.
3. Atomic AI admission + credit hold semantics, including cleanup if wallet reservation fails.
4. A combined success settlement call using measured provider usage and the exact immutable snapshot ID.
5. Confirmed pre-provider failure release; ambiguous timeout holds remain locked until provider reconciliation.
6. Owner-only grants/top-ups and a separate append-only grant/refund ledger flow.
7. User-visible balance/history and owner finance reconciliation.
8. Integration tests for two users, process restart, provider timeout, storage failure, price-version changes, and worker recovery.

## Explicit safety boundary

No payment processor, card, Google Pay, refund API, production wallet balance, real price snapshot, provider credit, Supabase schema, Render environment, or deployment was changed. Do not enable paid generation until the migration baseline is reconciled, SQL security-reviewed, price policy approved, rollback prepared, and a real staging end-to-end test passes.


## Additional hardening

The proposed settlement RPC now independently recomputes the customer credit charge inside PostgreSQL using the exact immutable price snapshot attached to the hold. It verifies provider/model/operation match, requires complete input/output/cache usage, uses numeric intermediate arithmetic and ceiling to microcredits, and rejects a caller-supplied amount that differs from the database calculation. A missing cache price or unknown usage does not silently become zero. An insufficient wallet balance marks the admission as a confirmed no-charge failure before any provider call.

A first CI attempt caught a malformed dollar-quote delimiter in the append-only trigger function. That delimiter was corrected. The latest wallet PostgreSQL 17 workflow is queued, not yet confirmed successful; therefore the SQL proposal must still be treated as unverified until the rerun completes. Backend unit/adapter tests are also queued for the latest changes.
