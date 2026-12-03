# Tariff-to-wallet bridge contract — 2026-12-03

The versioned customer tariff quote is now composed with the existing customer-credit hold/capture/release domain contract.

- Provider spend remains USD micro-units.
- Customer credits are converted to integer wallet microcredits (1 studio credit = 1,000,000 microcredits).
- The quote binds owner, request fingerprint, quote ID, tariff snapshot ID/version, and a SHA-256 digest of the complete tariff policy.
- Exact replay returns the existing hold without reserving twice.
- Reusing an idempotency key with a changed tariff version, quote, or held amount is rejected.
- Capture records actual customer credits and releases the unused part.
- Release is a separate operation and must only follow trusted evidence that the provider incurred no charge.
- Ambiguous provider outcomes must keep the hold reserved until reconciliation.

## Production transaction requirement

The bridge is pure. A production repository must perform idempotency lookup, wallet row lock, hold insert, balance update, generation-job insert, and outbox insert in one database transaction. Unique constraints must protect owner/idempotency and quote/job identities. Provider submission occurs only after commit through a fenced worker.

These Python functions do not themselves provide database concurrency guarantees.

## Not activated

No route/provider is wired to this bridge. No wallet SQL proposal has been applied to Supabase. No real prices, payment methods, FX, taxes, subscriptions or refunds have been configured. No Render settings or deployment changed.

CI must pass before this contract is accepted.
