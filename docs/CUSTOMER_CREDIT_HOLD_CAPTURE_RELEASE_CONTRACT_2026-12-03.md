# Customer credit hold/capture/release contract — 2026-12-03

## What was added

The existing generation-admission domain contract now also models customer credits. This reuses the current admission lifecycle rather than creating a parallel wallet subsystem.

- Provider spend remains a separate micro-USD ledger; customer charges are integer CREDIT units.
- Every quote binds the owner, request fingerprint, quote ID, and immutable tariff snapshot ID/version/policy digest.
- Admission moves quoted credits from available to held.
- Success captures measured customer credits up to the hold and returns the unused amount to available.
- A proven preflight failure releases the full hold.
- An ambiguous provider outcome remains HELD until reconciliation; it is not automatically refunded.
- Exact replay is idempotent. A changed quote, tariff snapshot, request, or capture amount is rejected.
- Integer arithmetic only; booleans and floats are rejected as credit amounts.

## Required production transaction

The production adapter must atomically lock the customer account and idempotency row, validate the quote, create the hold, and move available to held. Capture/release must lock the same account and hold and append immutable ledger entries. Enforce unique `(owner_id, idempotency_key)` and `(hold_id, event_type)` constraints and non-negative balances. Only reconciliation may resolve an UNKNOWN provider outcome.

## Not enabled / launch gates

- No tariff rates or credit conversion values are invented or configured.
- No balance seeding, grants, purchase checkout, refunds, wallet endpoints, or route wiring.
- Provider pricing is not reused as a customer tariff.
- No SQL was applied to Supabase; no migration was added while the live migration baseline is unresolved.
- AI admission enforcement remains disabled; no Render deployment or provider calls.

This is a pure domain contract, not a production wallet and not authorization to charge customers.