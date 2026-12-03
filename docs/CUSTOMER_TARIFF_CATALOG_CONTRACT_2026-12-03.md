# Versioned customer tariff catalog — 2026-12-03

## Purpose

This is a provider-neutral, pure calculation contract for quoting image, video, audio, speech, music, avatar and 2D/3D generation usage. It does not activate billing or contain real prices.

## Two independent ledgers of value

- Provider spend is measured in USD and stored as exact Decimal/micro-USD economics.
- Customer charges are integer studio-credit units set explicitly by the business tariff.
- Customer credit rates are never inferred from provider rates, FX, or an assumed markup.
- A deliberately free trial can use an explicit zero-credit rate while provider spend remains non-zero.

## Snapshot and quote invariants

Each immutable snapshot has a tariff ID, positive version, effective-from marker, and unique rate per usage unit. A quote binds:
- quote ID;
- SHA-256 request fingerprint;
- tariff ID and version;
- provider spend estimate in USD and integer micro-USD;
- customer credit amount;
- whether usage is estimated or measured.

Missing unit rates fail closed; they are never treated as free. Negative/non-finite rates, floating-point credit values, booleans, duplicate units and malformed fingerprints are rejected.

## Current units

The contract reuses the shared provider usage units: input/cached/output tokens, images, audio seconds, video seconds, characters and jobs. More granular provider-specific units can be added only through a reviewed extension of the shared contract.

## Pricing policy deliberately not decided

No live provider rates, customer credit prices, margin, tax, currency conversion or subscription/guest allowance are invented here. Before publishing tariffs, the owner must approve:
1. verified provider rate source and effective date per provider/model;
2. customer-credit rate per operation/unit and free-trial policy;
3. margin, rounding and minimum-charge policy;
4. FX display/conversion rules for KZT/RUB while keeping USD as the accounting base;
5. treatment of provider retries, failed jobs, unknown outcomes and refunds.

## Integration boundary

The quote's tariff ID/version and request fingerprint are designed to be stored in the existing wallet hold and generation-job quote binding. This module does not persist quotes, reserve wallet credits, submit jobs, charge customers, or contact providers. Production wiring remains disabled pending migrations, adapter, reconciliation, legal/payment review and owner approval.

## Validation

Unit tests cover independent provider/customer amounts, missing-rate fail-closed behavior, explicit free-trial rates, estimated usage marker, duplicate/invalid rates and fingerprint validation. CI must pass before this contract is accepted.
