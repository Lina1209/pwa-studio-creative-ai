# Finance, Credits and Provider-Cost Source of Truth — 2026-11-30

**Status:** repository-source architecture audit and design only. No live Supabase schema, provider billing dashboard, payment provider, or production financial records were accessed. No migrations, payments, credits, refunds, deployments, or secrets were changed.

## Executive decision

1. **Current `main` remains the preservation baseline.** The inspected current-main migration set contains platform/auth/community/usage foundations but does not contain the candidate customer wallet, credit ledger, payment-order, purchase-fulfillment, subscription-entitlement, or refund schema described in PRs #2/#3. Therefore those PRs are not ready to merge into production as-is.
2. Treat PR #2 (`integration/clean-review`) as a substantial candidate architecture, not a production-ready merge. It introduces a coherent collection of wallet, holds, lots, pricing snapshots, jobs, payment orders, purchase fulfillment, plans and provider-cost controls, but is based on a stale divergent main and has migration numbering/schema conflicts with current main.
3. PR #3 (`audit/finance-integrity-foundation`) is a **read-only audit/refund evidence layer** based on PR #2's branch, not an independently deployable finance system. Its snapshot RPC assumes the candidate PR #2 schema.
4. PR #10 is a separate synchronous AI provider-budget admission mechanism. It must be reconciled with PR #2's provider-budget and AI-request admission logic before any combined implementation; otherwise the same request may be reserved twice or reconciled through two ledgers.
5. No pricing, credit grants, checkout, subscription activation, refund, or provider-budget policy should be enabled until the canonical schema, exact migrations, tests, real provider costs, and staging proof are accepted.

## Source evidence and branch relationships

| Source | Observed purpose | Current interpretation |
|---|---|---|
| Current `main` | Existing deployed application baseline; migrations through 0011 include projects/storage, notifications, messaging, moderation, profiles and related constraints | Preserve existing data and APIs. The inspected migration set does not establish a customer credit wallet or checkout ledger. |
| PR #2, `integration/clean-review` | Broad security/reliability/finance/generation candidate; migrations 0001–0098 and service/test code | Candidate source only. Divergent/stale base; do not wholesale merge. |
| PR #3, `audit/finance-integrity-foundation` | Migrations 0099–0103, read-only one-user financial integrity snapshot and refund-intent evidence | Depends on PR #2 tables and exact schema. Draft, not deployed. |
| PR #10, `fix/supabase-key-compat-2026-11-23` (PR description/previous audit) | Atomic synchronous AI budget admission | Separate candidate ledger/policy; reconcile with PR #2 before porting. |
| PR #23 | Generation/billing lifecycle documentation | Design reference, not an additional implementation or schema to layer over PR #2. |

PR #2's migration inventory includes duplicate version-prefix conflicts with current-main migration history and does not include all current-main community/moderation migrations. The current-main and candidate histories are not a safe linear migration chain. The earlier integration review also found incompatible `direct_messages`, `user_notifications`, profile and block models. Financial migration ordering must be treated with the same caution.

## Finance domain map — proposed canonical ownership

| Domain | Candidate source-of-truth object | Meaning | Must not be confused with |
|---|---|---|---|
| User balance projection | `credit_wallets` | Fast available/reserved credit totals for one user | Cash, provider balance, profit |
| Credit history | `credit_ledger` | Append-only grants/reserves/captures/releases/refunds/adjustments/expiry | Provider invoices or bank transactions |
| Reservation | `credit_holds` | Quote-backed temporary reservation attached to a generation job | Final spend |
| Credit origin and expiry | `credit_lots` | Free/subscription/purchased/bonus/legacy lots, expiry and remaining amounts | Wallet cash value |
| Hold allocation | `credit_hold_allocations` | Which lots funded a particular hold | Additional user charge |
| Generation job | `generation_jobs` + outbox | Durable work lifecycle, request identity, quote snapshot, result | Provider bill by itself |
| User price quote | Versioned pricing catalog + immutable job `pricing_snapshot` | Price/max debit shown and confirmed before work | Provider's final invoice |
| Provider cost evidence | `generation_provider_cost_events` | Reported/estimated/unknown USD cost by job/provider operation | User credit debit |
| Provider budget | `provider_budget_policy` + `generation_provider_cost_reservations` | Internal ceiling and outstanding exposure protection | Provider's actual prepaid balance |
| Checkout/order | `payment_orders` | User payment intent, amount/currency, idempotency, status | Confirmed cash receipt until verified provider event |
| Provider payment evidence | `payment_provider_events` + order event timeline | Signature-verified, deduplicated settlement evidence | User credit grant alone |
| Purchased item snapshot | Approved pack/plan version + `payment_order_purchase_items` | Immutable SKU, amount, currency and quantity accepted at purchase | Mutable current catalogue |
| Fulfillment | `payment_fulfillment_outbox` | Durable exactly-once grant/assignment handoff | Payment confirmation by itself |
| Subscription | Approved plan version + plan assignment/events + quota reservations/events | Purchased entitlement and period/usage lifecycle | Cash revenue or purchased credit lot |
| Refund | Refund intent/provider events/refund timeline/reconciliation queue | Money returned and separate entitlement review | Automatic credit clawback |
| Provider cash account | External provider billing portal / official API if available | Actual prepaid balance, accrued charges, invoice/payment status | Internal cost reservation |
| Owner accounting | Reconciled journal and reports | Cash, revenue, costs, liabilities, fees, tax/FX, reserves | User credit balance |

The proposed candidate is a set of related bounded ledgers, not one universal balance table. Preserve the separation and link records by stable IDs (job ID, hold ID, order ID, provider event ID, fulfillment ID, purchase snapshot ID, entitlement reference).

## Important findings

### FIN-01 — Main has no verified customer wallet/checkout implementation
The candidate wallet and payment schema lives in PR #2's migration chain, not the inspected current-main migrations. Therefore UI concepts, admin summaries, or draft schema files must not be described as live balances or live billing. First obtain the actual applied migration history from the intended Supabase project using read-only access.

### FIN-02 — Aggregate wallet alone cannot preserve credit origin
PR #2 migration 0031 introduces `credit_lots` and `credit_hold_allocations`, backfills legacy aggregate wallet balances, and checks that existing holds reconcile. This is important for the user's rule that purchased credits do not vanish when a subscription ends. Lots distinguish `free`, `subscription`, `purchased`, `bonus`, `adjustment`, and `legacy` origins. Expiry policy must be per lot and explicit; purchased lots should have no subscription-driven expiry unless the approved purchase terms say otherwise. A wallet total without lot provenance cannot implement or audit that policy reliably.

### FIN-03 — Legacy hold RPCs are not the final lot-aware lifecycle
Migration 0031 explicitly pauses the aggregate-only grant/reserve/release RPCs while the lot-aware lifecycle lands. Migration 0032 adds lot allocation, expiry, capture/release and wallet projection reconciliation. Any integration must select one active lifecycle and verify all older function privileges are revoked. Do not run both legacy and lot-aware mutation paths.

### FIN-04 — Job creation and credit reservation must be one transaction
PR #2's design and atomic RPC migrations aim to create job, hold and outbox together. Verify the final migration version actually used by every endpoint; early helper functions (e.g. separate reserve after job creation) are not sufficient. If the job is committed but the hold/outbox fails, or the hold is created without a job, user balance and work state can diverge. A retry must replay the same job/quote and never create a second charge.

### FIN-05 — Provider cost is not the customer wallet
`generation_provider_cost_events` records reported/estimated/unknown provider costs in USD and associates them with a job/operation. A customer hold is denominated in internal credits. A provider exposure reservation protects the studio's spend ceiling. These are three different quantities:
- user credit amount reserved/captured;
- known/estimated provider cost in USD;
- studio-wide outstanding provider exposure ceiling in USD.

A job must link them, but never sum them as though they were the same currency or liability.

### FIN-06 — Two provider-budget layers may overlap
PR #2 migrations 0025/0026 create per-job and global provider-cost budget admission/reservations. PR #2 migration 0050 creates a separate synchronous AI budget policy and `ai_provider_cost_reservations` for providers `deepseek` and `gemini`. PR #10 separately proposes atomic AI budget admission. The PR #2 SQL also evolves the `authorize_generation_provider_operation` function across migrations 0025 and 0026. Before integration, build an endpoint matrix (chat, prompts, movie script/director/storyboard, image, speech, video) showing exactly one admission/reservation/settlement path per provider call. Do not reserve the same request in both the generic provider budget and synchronous AI budget unless there is a documented parent/child accounting design with explicit non-duplicated totals.

### FIN-07 — Payment order is not proof of payment
PR #2 payment order foundation has immutable identity/amount/currency fields and unique user idempotency plus provider payment identity. Verified provider events require signature evidence and are deduplicated by provider/event ID. The fulfillment outbox is created from verified success evidence; the fulfillment worker then checks order amount/currency and immutable purchase snapshot before creating a credit lot or subscription assignment. This is the correct safety shape. Do not grant credits from a browser redirect, client-supplied "success" flag, unverified webhook, or a payment order still in created/pending state.

### FIN-08 — Price must come from approved immutable catalog snapshots
PR #2 draft catalog versions include approved credit-pack and plan snapshots. Payment-order creation accepts an approved version ID; the database supplies authoritative price and currency. The purchase item snapshots SKU/version/name/price/currency/credit quantity. Do not trust amount, credits, discount, or currency sent by the browser. Price changes must create a new approved version; past orders must retain their original snapshot.

### FIN-09 — Refund groundwork is not an operational refund system
PR #3 migrations 0102–0103 add bounded idempotent refund intents, provider refund event evidence and a pending entitlement-compensation review queue. PR #3 explicitly says there is no provider refund adapter/API route/live refund execution and no automatic credit clawback or subscription revocation. Refunds must remain disabled until a provider-specific raw-body signature verifier, refund API, reconciliation workflow, and source-aware entitlement compensation are implemented and tested. A partial refund must never silently remove already-spent credits or revoke a plan without a separately approved policy.

### FIN-10 — Finance integrity audit is read-only and one user at a time
PR #3's snapshot RPC is service-role-only, read-only, bounded by per-source row caps, and designed as a single PostgreSQL statement snapshot. It returns an incomplete/warning state when source caps are exceeded. The admin endpoint requires a finance read permission and writes a mandatory admin read-audit event before disclosure. It is not a full platform-wide accounting report, not an automatic repair tool, and not proof of actual cash or provider account balances.

### FIN-11 — AI usage telemetry is not a wallet or complete provider invoice
The existing `ai_usage` telemetry described in the repository audit is best-effort usage/cost observability. It can fail independently after the provider responds and is not an authoritative debit ledger. Use it for diagnostics and trend estimates only; reconcile against durable provider cost events and official provider billing records when available. Unknown cost must remain explicitly unknown, not zero.

### FIN-12 — Current candidate does not prove provider cash-balance visibility
No verified provider API/dashboard integration was found in the inspected finance design that can reliably return every provider's prepaid balance, accrued pay-as-you-go liability, invoice, free quota remaining/reset, and rate-limit status. Model these as separate fields with source, last-checked timestamp and confidence. If no official API exists, display “not available / manual check required” with an official billing destination; never infer a balance from internal spend reservations or usage totals.

## Reconciliation and operating rules

### User credits
- Free and subscription grants are policy/version based, event-key idempotent, and explicitly expire at the configured time.
- Purchased credits are separate lots and survive subscription cancellation/expiry, subject to the exact published purchase terms.
- Bonus/compensation/adjustment credits have distinct source references and approved expiry semantics.
- Spend order must be deterministic and disclosed (e.g. earliest-expiring eligible lot first); the UI should show source categories and expiry dates.
- Never edit ledger rows. Corrections are compensating entries with actor, reason, source reference and idempotency key.

### Quote → reserve → execute → settle
1. Server authenticates owner and validates entitlement, safety, parameters and provider availability.
2. Server computes an expiring quote from approved pricing version, including provider/model, settings, output count, maximum debit, currency/credit unit, expiry and quote ID.
3. User explicitly confirms the quote.
4. One DB transaction binds idempotency key + request hash + quote snapshot, creates job/outbox and reserves the maximum authorized user credits.
5. One selected provider-budget mechanism reserves studio exposure before the external call.
6. Worker calls provider outside DB transaction using stable idempotency identity where supported.
7. Result is validated and stored privately before success settlement.
8. Actual provider cost is recorded with source (reported/estimated/unknown), provider usage ID and evidence metadata.
9. User hold is captured only up to the confirmed maximum; unused amount is released. Never silently debit beyond quote.
10. Unknown timeout/provider outcome remains reserved until reconciled; do not blindly retry a non-idempotent provider call or automatically refund a possibly charged request.

### Payments and subscriptions
- Payment provider webhook signature must be checked against the raw request body before accepting settlement evidence.
- Enforce uniqueness on provider + event ID, order + idempotency key, provider payment ID, and purchase fulfillment identity.
- Verify amount, currency, merchant reference, order owner, approved product version and settlement state.
- Credit pack fulfillment creates one purchased lot tied to the order. Subscription fulfillment creates one plan assignment tied to the order and immutable plan version.
- Renewal is a new payment/order/assignment event or a provider-verified renewal lifecycle; do not infer recurring cash payment from plan expiry dates.
- Cancellation prevents future renewals/entitlement periods according to terms but does not erase purchased credit lots.
- Failed/duplicate/out-of-order webhook handling must be tested with replay and altered-payload cases.

### Owner accounting
Keep separate reports for:
1. Cash receipts/refunds by currency and settlement date.
2. Provider expenses paid, accrued invoices, prepaid balances and credits/free quota.
3. User credit liability by source lot and remaining balance.
4. Subscription entitlement liability and unused quota.
5. Generation costs by provider/model/modality/job.
6. Payment processor fees, FX, taxes, refunds/chargebacks and reserves.
7. Net operating result and development reserve, only after reconciliation.

Never call internal credits cash or profit. Preserve original transaction currency and amount; store FX rate, source and timestamp for conversions. Percentage-based owner compensation is planning-only until tax, fees, liabilities and cash reserve are reconciled and reviewed.

## Required audit/test matrix

| Test area | Required proof |
|---|---|
| Wallet arithmetic | Ledger replay exactly matches wallet projection; no negative available/reserved values; concurrent spends serialize. |
| Lot provenance | Sum of lot balances equals wallet; each hold allocation equals hold; purchased lots remain after subscription ends. |
| Expiry | Only eligible unreserved lots expire; exact boundary/timezone tested; expiration ledger entry is idempotent. |
| Quote | Server price, version, expiry and maximum debit are immutable; stale/altered quote rejected. |
| Job admission | Same idempotency key + same hash replays same job/hold; different payload conflicts; job+hold+outbox atomic. |
| Provider cost | Reported/estimated/unknown cost source retained; duplicate usage ID and operation key rejected/replayed safely; unknown outcomes retain exposure. |
| Budget | One admission path per endpoint; concurrent requests cannot exceed daily/outstanding cap; no double reservation between PR #2 and PR #10. |
| Payment | Unverified signature, wrong amount/currency/owner/reference, duplicate event and out-of-order events rejected or safely quarantined. |
| Fulfillment | A verified successful order creates exactly one purchased lot or plan assignment; pending/failed orders grant nothing. |
| Subscription | Period boundaries, renewal, cancellation, expiry, quota reservation, quota consumption and unused quota are reconciled. |
| Refund | Partial/full amount caps, replay, duplicate/altered provider events, order status, pending entitlement review; no automatic clawback. |
| Finance audit | Single-statement snapshot, complete counts, hard caps, incomplete status on truncation, read permission, mandatory audit event, no mutation. |
| Accounting | Cash, provider cost, credit liability, entitlement liability, fees, FX and tax are separate and reconciled by source IDs. |

Run tests against both an empty disposable PostgreSQL database and a populated synthetic clone of the chosen canonical schema. Include concurrent transactions, duplicate webhooks, timeouts after provider acceptance, worker lease expiry, process restart, and partial failure at each boundary.

## Safe integration sequence

1. **Read-only production inventory (not yet performed):** confirm exact Supabase project/environment; inspect applied migration history, actual tables, constraints, functions, grants, RLS, and redacted row counts. No message bodies, prompts, credentials, or payment PII should be exported.
2. Reconcile PR #2 migrations against current-main migrations. Build one ordered forward-only migration plan with unique unused version numbers; do not rename applied migrations or run the stale chain wholesale.
3. Choose exactly one canonical wallet/lot/hold/ledger lifecycle and exactly one provider-budget admission path per endpoint.
4. Rebase selectively by porting small units to a new branch based on current main; do not transplant stale full backend/frontend files.
5. Re-run full backend and PostgreSQL integration tests on the exact candidate head. Add explicit tests for current-main schema compatibility and migration history.
6. Deploy only to an isolated staging Supabase project with non-production provider credentials and payment test mode.
7. Prove two-account isolation, provider call, private asset storage, quote/reserve/settle/refund simulation, finance snapshot and restore rehearsal.
8. Obtain separate owner approval before any production migration, payment activation, price publication, credit grant policy activation, provider-budget policy change, refund enablement, or deployment.

## Items still unknown

- Actual production Supabase migration history and live schema.
- Whether any wallet/payment/plan tables were manually or partially applied outside current-main Git history.
- Actual provider billing balances, unpaid invoices, free quotas and reset dates for DeepSeek/Gemini/other vendors.
- Payment provider chosen, merchant account status, webhook signature scheme and fee schedule.
- Legal/tax treatment and consumer terms for KZT/USD/EUR/RUB, subscriptions, unused purchased credits and refunds.
- Exact production data volume and backup/restore RPO/RTO.

**Bottom line:** the candidate architecture contains many of the right safeguards, especially lot-aware credits, idempotent payment fulfillment and read-only integrity checks. But it is not yet a production finance system. The safe next step is schema reconciliation and isolated testing, not enabling billing.


### FIN-13 — PR #10 is a narrower, separate synchronous admission branch

The exact PR #10 metadata shows it is based on `fix/supabase-secret-key-headers-2026-11-29` (PR #9), with head `feat/atomic-ai-budget-admission-2026-11-29`. It gates only `/api/chat` and `/api/prompts`, uses a timestamped migration to avoid the older numeric migration prefix, and its PR description explicitly states that the reservation is **not a guaranteed hard spend cap**: actual provider charge may exceed the reserved amount. It retains ambiguous outcomes and failed settlements for operator reconciliation and fails closed if the budget store is unavailable.

This is materially different from the broader candidate PR #2 provider-cost admission chain. Do not treat PR #10 as the universal budget controller for image/video/audio/speech jobs. Before selecting one implementation, compare exact endpoint coverage, request IDs/idempotency, per-user/global daily limits, in-flight limits, provider identity, reservation size, settlement evidence, and reconciliation authority. If PR #10 is selected for synchronous chat/prompts, its timestamped migration still requires an applied-history check and a staged cost-overrun test. Its passing unit workflow does not establish live SQL execution or provider billing accuracy.
