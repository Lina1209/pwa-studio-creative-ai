# Payment Provider, Refund and Solvency Architecture — 2026-11-30

**Status:** Research-backed design proposal only. No merchant account was opened, no card was stored, no payment/refund was initiated, and no production setting or financial record was changed.

## Executive recommendation

PWA Studio must not build its own card processor or collect card numbers. Integrate a licensed/acquiring provider through hosted checkout or provider-hosted secure fields. Store only provider-issued opaque tokens and masked display metadata.

For a Kazakhstan-based merchant, shortlist:
1. **Halyk ePay — first local-bank candidate.** Public product information lists saved cards/one-click payments, subscriptions, payment reservation, card transfers and split payments. Merchant onboarding requires a Halyk business account and application. Confirm eligibility, recurring mandates, foreign cards/currencies, refunds, chargebacks, payout timing, fees and reserve terms in writing.
2. **Freedom Pay Kazakhstan — first specialist-gateway candidate.** Official docs cover hosted Merchant API, saved cards, recurring profiles, status checks and full/partial refunds. Recurring payments require merchant enablement; refunds may be asynchronous and require final-status reconciliation. Confirm merchant eligibility, settlement currencies, fees, reserves, disputes and token portability.
3. **Airba Pay — strong technical alternative.** Official docs list hosted payment page, adding cards, saved-card charges, recurring payments, returns and status/webhook APIs. Card entry occurs on Airba Pay's PCI DSS side. Confirm commercial terms, currencies, dispute handling and support.
4. **CloudPayments Kazakhstan — additional alternative.** Public docs describe recurring payments, saved-card tokens and refunds. Documentation notes a restriction on refunds for transactions older than one year; confirm current contractual terms and Kazakhstan-specific availability.
5. **Stripe — not a direct Kazakhstan merchant assumption.** Kazakhstan is not on Stripe's current supported-country list. Do not use a borrowed address, nominee account or someone else's company. Reconsider only if the owner later establishes a genuine eligible legal entity and banking/tax footprint in a supported country with professional advice.
6. **Adyen — enterprise benchmark, not presumed available.** Its tokenization model is a useful design reference, but merchant and country eligibility must be confirmed directly.

**Selection path:** request written proposals and sandbox access from Halyk ePay, Freedom Pay and Airba Pay; get a fourth quote from CloudPayments. Select one primary provider only after merchant onboarding and complete sandbox proof. Keep an adapter boundary so a second processor can be added later, but do not split live traffic until settlement reconciliation and support operations are proven.

## Payment journey

### One-time customer payment
1. Customer selects an approved credit pack or subscription and sees exact price/currency, included credits/period, renewal, cancellation, refund summary and merchant identity.
2. Server creates an immutable order from the approved catalogue snapshot. Browser-supplied price or credit quantity is never authoritative.
3. Server requests a hosted checkout session from the provider.
4. Customer enters card details on the provider-hosted page and completes issuer authentication such as 3-D Secure where required.
5. Provider sends a signed server-to-server webhook. Verify signature against raw request body, merchant identity, order, amount, currency and final status.
6. Browser return page may say “processing”; it is never proof of payment. Only verified provider evidence can fulfill an order.
7. Exactly-once fulfillment grants a purchased credit lot or activates the purchased plan. Send receipt and show Billing History.

### Optional saved customer card
- Separate unchecked consent: “Save this card for faster future payments”. Recurring billing requires a separate explicit mandate describing amount or variable-amount rule, currency, interval, start date and cancellation.
- Card entry stays on provider-hosted page. Store only opaque provider token, brand, masked last four digits, expiry metadata, provider, token status and consent version/time.
- Encrypt tokens server-side and scope them to the user and merchant account. Never store PAN, CVV/CVC, PIN, track data, OTP, 3DS answers or raw payment-page payloads. Never place tokens in browser localStorage, URLs, analytics, logs, support tickets or Git.
- Billing Settings should show masked cards, default selection, add/remove card and “use for next payment”. Removal must detach/revoke the provider token when supported and prevent future merchant-initiated charges.
- Tokens are provider-specific; switching processors may require customers to re-enter cards. Never promise portability.
- A customer-initiated one-click payment is not the same as an automatic recurring charge. Recurring charges require a separate mandate and provider support.

## Owner's card: keep it outside PWA Studio

There are two distinct concepts:
- **Customer saved card:** pays PWA Studio. The app stores only a provider token and masked metadata with consent.
- **Owner vendor-billing card:** pays AI, hosting, storage and other vendors. It belongs in each vendor's official billing portal. Owner should be able to add a primary and backup card, replace expired/blocked cards and receive low-balance/payment-failure alerts. PWA Studio may show read-only status (“configured”, “action required”, “last checked”), but must never ask for or store the owner's full card, CVV, bank password or OTP.

Customer receipts settle to a business bank account under the acquiring contract; that is not the owner's personal card. Settlement-account changes must be done in the provider's strongly authenticated business portal, with dual review if available. Operations Guardian may prepare a checklist, but must not independently change cards, initiate payouts or issue refunds.

## Refunds, reversals, chargebacks and support

Use separate states: requested, under_review, approved, rejected, submitted_to_provider, provider_processing, succeeded, failed, partially_refunded, reversed/voided, disputed, chargeback_open, chargeback_won and chargeback_lost. A reversal releases an uncaptured authorization hold; it is not a refund.

### Refund rules
1. Support full and partial refunds where the processor supports them. Successful refunds plus reversals must never exceed captured amount. Every refund has a unique ID and idempotency key.
2. Customer can request a refund; only an authenticated, permission-checked admin/support workflow can submit it. Do not tell the customer money is returned until final provider confirmation.
3. Verify original payment, merchant account, amount, currency, captured status, remaining refundable amount, age limit, provider policy and any open chargeback.
4. Reconcile asynchronous results through provider webhooks/status checks. HTTP success alone does not prove final refund.
5. Keep original order and payment immutable. Store linked refund transaction, reason, actor, amount, currency, provider refund ID, evidence and full status timeline.
6. If authorization is held but not captured, use provider cancel/reversal, not refund.
7. If refund times out or is rejected, reconcile by provider transaction ID before retrying; never duplicate an ambiguous refund.
8. For chargebacks, preserve authentic evidence: checkout consent/terms, receipts, delivery/use records, cancellation history and support communications. Never fabricate evidence.
9. Publish clear refund/cancellation terms before taking money. Separate unused pack, partially used pack, subscription renewal, duplicate charge, failed generation, fraud and provider outage cases. Have Kazakhstan counsel/accountant review statutory consumer rights; terms cannot override applicable law.

### What happens to credits after a refund?
Never claw back all credits just because a refund was requested.
- Duplicate payment with no fulfillment: refund duplicate only; preserve original purchase.
- Failed generation after charge: release unused holds; compensate/refund for undelivered work under the approved policy.
- Unused purchased pack: reverse the remaining purchased lot only after approval and legal/policy check; preserve ledger history.
- Partly used pack: calculate unused amount from lot allocations and published terms; do not remove unrelated subscription/free credits.
- Subscription cancellation: stop future renewals and preserve access through the paid period as promised. Purchased credit lots remain separate.
- Chargeback: place related order/entitlement into review; avoid negative wallet balances. Any final debit or restriction requires a separately approved compensating entry and appeal path.

Refund policy and automated credit compensation must be versioned and tested before launch.

## Subscription resilience and failed cards
- Show next renewal date, amount, currency, period, masked selected card and cancellation control.
- Send renewal reminder where appropriate and receipt after success.
- On decline, use a small bounded retry schedule; never repeatedly hammer a card.
- States: active, renewal_due, payment_retry, past_due, grace_period, cancel_at_period_end, cancelled, expired, suspended_for_review.
- Grace period and retry schedule must be explicit. Avoid destructive actions during grace; define which paid features remain available.
- Let customer update card and retry. Never silently switch cards without prior consent.
- Allow immediate in-app cancellation of future renewals and record timestamp/confirmation.
- Card expiry updater and replacement behavior are processor-dependent; do not assume a token survives card reissue.
- Notify on failed renewal, successful retry, expiring card, card removal and cancellation.

## Proposed payment data model

Extend the finance source-of-truth architecture only where actual canonical schema is missing:
- payment_providers: provider/merchant reference, test/live environment, capability flags, settlement currencies, status; no readable secrets.
- payment_orders: immutable owner, SKU/version, amount/currency, tax/fee snapshot, idempotency key, provider and status.
- payment_attempts: each checkout/charge attempt and provider payment ID.
- payment_provider_events: provider event ID/type, raw-body hash, signature result and processing timestamps; no unnecessary card data.
- payment_methods: owner, provider, encrypted opaque token reference, brand, last4, expiry, default flag, consent/mandate reference and token status.
- payment_mandates: exact consent text/version, amount/rule, currency, interval, start/cancel dates and provider mandate reference.
- refunds: immutable intent, provider refund IDs, requested/approved/submitted/final amount, reason, status and evidence.
- disputes: chargeback case, amount/currency, deadlines, evidence checklist and result.
- settlements: gross, fees, net, currency, payout reference/date and reconciliation status.
- payment_fulfillment_outbox: exactly-once credit lot/plan activation after verified success.
- owner_vendor_payment_status: read-only vendor billing status and last-checked time; never owner card credentials.
- finance_audit_log: append-only privileged read/write audit.

Provider adapter capabilities: create_checkout, verify_webhook, get_payment_status, capture, void, refund, create/update/detach_token, create/cancel_recurring_mandate, get_settlement_report and get_dispute_status. Unsupported capabilities must be explicitly marked unsupported, not simulated.

## Solvency: can PWA Studio afford to operate?

Do not infer affordability from gross revenue or a provider's prepaid balance alone. Build a weekly cash/liability forecast and daily operating guardrails.

Keep separate:
1. Available settled bank cash.
2. Pending processor settlements (not yet available cash).
3. Refund/chargeback reserve and processor rolling reserve.
4. Provider prepaid balances.
5. Provider accrued/unpaid invoices and next expected bill.
6. User purchased-credit liability (unused purchased lots).
7. Subscription/unused-entitlement liability.
8. Taxes, processor fees, FX and bank fees payable.
9. Hosting, storage, egress, monitoring and contractor obligations.
10. Owner/development reserve, planning-only until liabilities and taxes are covered.

### Solvency controls
- **Per-generation margin:** net customer receipt after fees/tax/FX must cover measured provider cost, storage/egress, retries and refund/support allowance plus a conservative margin. Measure p50/p95 cost by modality/model/resolution/duration; do not invent markups.
- **Liquidity runway:** available cash after reserved liabilities divided by conservative average daily cash outflow. Show days and confidence.
- **Provider headroom:** prepaid balance, accrued invoice, free quota/reset and spend cap are separate. If no official API exists, show “manual check required” and last-checked time.
- **No money, no costly new jobs:** if vendor billing is blocked, quota exhausted, invoice near limit or cash headroom below approved floor, pause affected paid generation gracefully; preserve drafts and paid assets.
- **Do not count** pending settlements, unused customer credits, promo credits or unverified webhook amounts as free cash.
- **Refund reserve:** derive from actual dispute/refund history and processor contract; before history exists, use a conservative owner-approved reserve, not an invented percentage.
- **Stress test:** provider price increase, FX movement, card decline, payout delay, refund wave, chargeback, low sales, usage spike, provider outage and storage growth.
- **Stop-loss:** hard daily/monthly spend cap per provider and overall studio cap, with owner alert before threshold. Fail closed for high-cost work if budget status is unknown.
- **Customer fairness:** if studio pauses generation after taking payment, offer clear refund/credit remedy under published policy.

### Owner Operations Office dashboard
Read-only by default; every metric carries source and last-updated time:
- cash available / pending settlement / refund reserve;
- provider prepaid balance / accrued invoice / free quota / next invoice date;
- purchased-credit and subscription-entitlement liabilities;
- gross receipts / refunds / chargebacks / processor fees / net settlement;
- cost per model/modality, actual vs estimated, unknown-cost count;
- margin by product/cohort and failed-generation compensation;
- daily/monthly spend cap and remaining headroom;
- runway days and confidence;
- alerts for declined owner billing card, vendor action required, delayed settlement, webhook backlog, stuck refund, chargeback deadline, low reserve and spend cap.
Every metric states currency, unit, source, timestamp and actual/estimated/manual classification.

## Security and compliance
- Use hosted checkout/hosted fields so card data bypasses PWA servers. Confirm PCI DSS scope with acquirer; do not claim compliance merely because hosted checkout is used.
- Keep API and webhook secrets server-side; verify signatures on raw body, replay/timestamp protections where supported, rate-limit endpoints and log only redacted metadata.
- Enforce TLS, strict CSP, CSRF protection, authorization on every billing action, user-scoped RLS and admin least privilege.
- Require recent re-authentication/MFA for owner billing configuration and refund approvals. High-value refunds or settlement-account changes should require second approval where possible.
- Never expose payment tokens, bank details, provider credentials or raw sensitive webhook payloads to Kati or the general owner assistant.
- Define retention/deletion for receipts, tax and dispute evidence with counsel.
- Confirm merchant licensing/onboarding, fiscal receipts, tax/VAT, cross-border settlement, currency controls, consumer cancellation/refund rights and personal-data rules with Kazakhstan professionals.

## Provider comparison and sandbox bake-off

| Capability | Halyk ePay | Freedom Pay KZ | Airba Pay | CloudPayments KZ |
|---|---|---|---|---|
| Kazakhstan merchant eligibility/legal form | Confirm | Confirm | Confirm | Confirm |
| KZT acquiring and settlement | Confirm | Confirm | Confirm | Confirm |
| USD/EUR/RUB acceptance and settlement | Confirm | Confirm | Confirm | Confirm |
| Visa/Mastercard and 3DS | Confirm | Confirm | Confirm | Confirm |
| Apple Pay / Google Pay | Confirm | Confirm | Confirm | Confirm |
| Hosted checkout / PCI scope | Confirm | Documented hosted Merchant API | Documented hosted page | Confirm |
| Saved-card tokenization | Publicly listed | Documented | Documented | Documented |
| Recurring subscriptions | Publicly listed | Documented; merchant enablement | Documented | Documented |
| Full/partial refunds and final status | Confirm | Documented async flow | Documented | Documented |
| Chargeback workflow and fees | Confirm | Confirm | Confirm | Confirm |
| Webhook signing/retries | Confirm | Confirm | Confirm | Confirm |
| Settlement schedule/reserves/payout fees | Confirm | Confirm | Confirm | Confirm |
| Refund age limits and fees | Confirm | Confirm | Confirm | Public docs note age limit; reconfirm |
| Sandbox/support/reconciliation reports | Confirm | Confirm | Confirm | Confirm |

Sandbox acceptance:
- Hosted checkout success/decline, 3DS, closed browser before redirect, delayed/duplicate/out-of-order webhook.
- Tampered signature, wrong amount/currency/order, event replay and wrong merchant account rejected.
- Save-card opt-in/out, masked card, token detach, card replacement and account deletion.
- Subscription mandate, renewal success/decline/retry, card update, cancellation and no post-cancel charge.
- Full/partial/multiple partial refunds, pending/failed/retry, void-before-capture and chargeback lifecycle.
- Duplicate checkout/webhook creates one fulfillment only.
- Settlement report reconciles gross/fees/net to bank deposit and finance journal.
- Two accounts cannot see each other's orders, cards, receipts, refunds or disputes.
- No PAN/CVV/token/secret appears in browser storage, logs, analytics, traces or Git.
- Refund after partial credit consumption does not create negative wallet or remove unrelated credits.

## Official sources reviewed 2026-11-30
- Halyk ePay product and merchant onboarding: https://res.halykbank.kz/business/payment/epay
- Freedom Pay Kazakhstan docs and refunds: https://docs.freedompay.kz/ ; https://docs.freedompay.kz/9587003e0
- Airba Pay docs and recurring payments: https://doc.airbapay.kz/ ; https://doc.airbapay.kz/acquiring/payments/recurring-payments/
- CloudPayments docs: https://developers.cloudpayments.ru/
- Stripe supported countries: https://stripe.com/global
- Adyen tokenization: https://docs.adyen.com/online-payments/tokenization
- Visa Token Service: https://www.visa.com/en-us/products/visa-token-service
- Kazakhstan Law “On Payments and Payment Systems”: https://adilet.zan.kz/eng/docs/Z1600000011

## Open decisions — do not guess
- Owner's legal entity, tax status and business bank account.
- Which providers will accept the merchant and their actual fee/settlement/reserve terms.
- Whether recurring charges are allowed for this product and terms.
- Refund policy and statutory consumer rights for each product/use case.
- Charge and settlement currencies, FX and chargeback fee exposure.
- Actual provider spend, cash runway and user-credit liability.
- Whether a second processor is justified by volume and operational cost.

**Release gate:** payments stay disabled until merchant eligibility and contract are confirmed, selected provider sandbox passes, legal/tax terms are reviewed, live schema/migrations reconciled, and owner explicitly approves activation.
