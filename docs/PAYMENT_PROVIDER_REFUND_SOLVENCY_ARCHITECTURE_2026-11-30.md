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


## Global reach and unified currency model — international customers

### Core decision: one accounting model, not one forced charge currency

PWA Studio should be multi-currency from day one. Do not force every customer to pay in USD, and do not assume that the currency shown in the studio is the currency their bank will debit.

Use four separate layers:

1. **Internal credit unit:** a platform-defined integer unit (for example, Studio Credits). It is not USD, KZT, RUB or cash, has no cash redemption value unless legally approved, and is never silently converted into money. Every operation has a versioned credit price.
2. **Reference pricing currency:** USD may be used initially as a stable reference for comparing international AI-provider costs and calculating a draft price catalogue. This is an internal pricing benchmark, not necessarily the customer's charge currency and not the studio's statutory accounting currency.
3. **Customer display/charge currency:** show a localized price in the customer's selected or reliably detected currency (KZT, RUB, EUR, USD, etc.) only where the merchant contract and processor support charging in that currency. Customer must see and confirm the exact amount and currency before redirecting to checkout.
4. **Settlement and statutory accounting currencies:** record what the processor actually settles and what the business bank receives. Keep the legal entity's required bookkeeping/tax currency as its statutory accounting currency, confirmed by a Kazakhstan accountant. Never replace this with an arbitrary USD-only ledger.

### Recommended currency mechanics

- Keep all monetary amounts as integer minor units (tiyn/cents/rubles cents) plus ISO currency code; never use floating-point money.
- Preserve the original customer order amount/currency, processor transaction amount/currency, settlement gross/fees/net/currency, bank deposit amount/currency, provider invoice amount/currency, and FX conversion as separate immutable facts.
- Every FX conversion record must store source amount/currency, target amount/currency, rate, source (processor/bank/approved FX feed), timestamp, spread/fee and whether the rate is indicative or final.
- The checkout quote is locked for a short explicit period. If expired, recalculate and ask for confirmation again. Never change an already-confirmed order price because the exchange rate moved.
- Maintain a versioned price book by product, customer market, currency, provider costs and tax treatment. USD reference cost can inform the price, but customer prices should use deliberate market price points rather than volatile minute-by-minute FX.
- For an early release, choose a small approved set of currencies (for example KZT, USD, EUR; add RUB only if a compliant acquiring and settlement route is actually contracted). Do not advertise every currency before it can be charged and refunded.
- If the provider only accepts a transaction in USD, say clearly “You will be charged in USD; your bank may convert this to your account currency and may apply its own exchange rate/fee.” Do not pretend the KZT/RUB estimate is the final bank debit.
- Avoid dynamic currency conversion at checkout unless its rate, markup and customer consent are explicit. Prefer the processor's merchant-presentment currency where supported and compare the total cost to the customer.
- Refund the original transaction in its original charge currency and follow the provider's FX/refund rules. The cardholder's eventual local-currency refund can differ because issuer FX rates and fees may change; disclose this possibility without promising an exact local-currency amount.
- For reporting, show original transaction currency and a consolidated management view. If a USD management view is used, label it as converted reporting, retain the actual statutory ledger, and show FX source/time. It must never overwrite original records.

### Why DeepSeek/Gemini charges can be in USD while the owner's card is in KZT or RUB

This is normal cross-border card processing. A provider may invoice the business in USD. The owner's bank or card network converts the USD amount into the card account currency at authorization/settlement, possibly with a foreign-transaction fee and a rate that changes between authorization and final posting. The amount temporarily blocked can differ from the final posted amount. PWA Studio should therefore record the supplier invoice in its original USD currency and separately record the bank debit and conversion evidence. Never infer the exact KZT/RUB cost from a displayed USD balance alone.

### Global payment-method strategy

A payment method is not a single global switch. Availability depends on:
- customer's country and card issuing bank;
- merchant's legal entity and acquiring country;
- provider/processor and its enabled acquiring route;
- charge and settlement currencies;
- product category and risk approval;
- device/browser and wallet eligibility;
- local scheme and cross-border restrictions.

**Cards:** prioritize Visa and Mastercard issued by banks in supported markets, with 3-D Secure and clear issuer decline handling. Add American Express, UnionPay and local schemes only where the selected acquirer confirms them in the merchant contract and sandbox.

**Google Pay / Apple Pay:** these are wallet checkout options, not substitutes for acquiring. The acquirer/gateway must enable them for the merchant, country, currency and browser/device. The wallet supplies a tokenized payment credential; the processor still performs authorization, settlement and refund. Google lists Kazakhstan among countries where online/app Google Pay purchases are supported, but that does not guarantee that a particular PWA Studio merchant account or gateway is enabled. Russia's Google Pay help page says payments are not working there at this time. Do not promise Google Pay globally or in Russia.

**Local methods:** for Kazakhstan, investigate Kaspi and local bank/QR methods in addition to international cards. For other countries, add local schemes/wallets only after provider-by-provider reach, refund support, KYC and settlement checks. Do not assume that “Visa/Mastercard accepted” means all domestic cards in a country are covered.

**Russia:** treat as a separate legal/compliance market, not as an ordinary extension of global Visa/Mastercard/Google Pay. International Visa and Mastercard networks suspended Russian operations; Google says Google Pay payments are not working in Russia. Any Russia-facing option must be reviewed against current sanctions, export controls, bank/provider restrictions, merchant eligibility, local law, payout path and refund capability. Do not route around restrictions, use nominee entities, or accept payment methods where the processor cannot legally settle and refund. If no compliant route is verified, clearly mark payments unavailable in that market while allowing free/public content access where lawful.

### Provider shortlist must be global, not just Kazakhstan

Keep the Kazakhstan candidates already identified (Halyk ePay, Freedom Pay KZ, Airba Pay, CloudPayments KZ) as local acquiring candidates. Add international candidates for written eligibility checks, not assumptions:
- **Adyen:** global acquiring/tokenization benchmark; confirm whether it will onboard the actual legal entity and product.
- **Checkout.com:** international card acquiring candidate; country, industry and settlement eligibility require direct confirmation.
- **Worldpay / FIS:** broad acquiring benchmark; confirm merchant country and cross-border terms.
- **PayPal:** wallet option only if a valid business account and receiving/withdrawal path are available for the merchant's country and business type.
- **Payture:** its public site describes multi-currency forms, routing and local payment methods across several markets, including Russia and neighboring countries. It may be worth a formal conversation for a separately approved Russian/CIS route, but its exact acquiring entity, sanctions controls, eligible merchant countries, fees, currencies and settlement destination must be confirmed in writing.
- **A regional orchestration layer** may later connect multiple PSPs, but only after meaningful traffic. Orchestration does not remove the need for legal merchant eligibility, KYC, settlement reconciliation and refund ownership.

Do not choose a provider solely because its marketing page lists a country or wallet. Ask for a signed capability matrix for our exact legal entity, product, customer markets and settlement bank account.

### Country/currency checkout rules

- Determine market from a user-selected country first; IP geolocation is only a suggestion and must not override the user's choice.
- Offer a visible currency selector. Persist preference, but revalidate availability at checkout.
- Never infer the issuing country or currency from IP alone. The PSP/card BIN response is authoritative only to the extent its contract and privacy rules permit.
- If the selected method/currency is unsupported, explain this before the customer enters details and offer only lawful supported alternatives.
- Do not retry a declined card through another acquirer automatically if the decline indicates insufficient funds, suspected fraud, restricted card or issuer refusal. Cascading may be considered only for technical/acquirer availability failures and only under the processor/card-network rules, with no duplicate capture.
- Track approval/decline rates by country, issuer region, payment method, currency and provider using minimized/aggregated data.
- Make refunds possible through the same provider/payment route whenever required; if a method cannot refund, do not enable it for a product where refunds may be due.

### Additional global acceptance tests

- Customer in Kazakhstan selects KZT, pays with a KZT card, and sees the exact final KZT order.
- Customer in Europe selects EUR; processor supports EUR presentment and settlement path is reconciled.
- Customer with a KZT/RUB card is quoted in USD: clear FX disclosure appears before consent; actual bank debit is not falsely predicted.
- FX rate changes after quote: old order remains locked; expired quote is recalculated only after customer reconfirms.
- Google Pay appears only on eligible device/browser/country/merchant configuration; tokenized credential never enters app logs.
- Google Pay unavailable in Russia; unsupported cards are not falsely advertised.
- Local method (e.g. Kaspi) is shown only when contracted and available for the customer's country and merchant entity.
- Partial/full refund returns through original provider route; original and refund currency/FX are both reconciled.
- Settlement report in one currency and bank deposit in another creates a transparent FX journal entry, not an unexplained discrepancy.
- Provider outage does not trigger unsafe duplicate payment attempts or multiple credit grants.

## Official references for international availability and currency

- Google Pay country/function availability: https://support.google.com/googlepay/answer/12429287?hl=ru
- Google Pay Russia payment status: https://support.google.com/pay/answer/7397640?hl=en-GB
- Adyen settlement and payout currency mechanics: https://docs.adyen.com/account/supported-currencies
- Payture public international and multi-currency capabilities: https://payture.com/en
- Mastercard payment facilitator directory (useful for checking listed entities, not proof of our onboarding eligibility): https://www.mastercard.com/global/en/business/support/payment-facilitators.html
- Visa tokenization overview: https://www.visa.com/en-us/products/visa-token-service


## Creator appreciation, tips and voluntary financial support

### Product decision

Add creator support to the community/gallery, but keep it separate from Studio Credits, generation payments and subscriptions. A supporter is thanking a creator for work they liked; they are not buying AI credits, copyright, a commission, a guaranteed response or exclusive access.

Use clear product language:
- **Like / favourite** — free appreciation and discovery signal.
- **Thank the creator** — a one-time voluntary tip with suggested amounts and an optional custom amount.
- **Support this creator monthly** — a later, optional recurring membership only after creator payouts, mandates, cancellation and refund operations are proven.
- **Paid work / exclusive content** — a separate purchase with an explicit deliverable and terms, never disguised as a donation.

Prefer “чаевые автору”, “поддержать автора” or “поблагодарить автора”. Avoid calling it a charitable donation or tax-free gift by default: legal classification depends on the merchant/creator relationship, country, platform role and applicable tax law. LitRes describes its feature as a voluntary gratuitous donation and sets age and amount limits in its own terms; that is one platform's legal design, not a rule PWA Studio can copy without counsel.

### User experience

On each public creator profile and eligible published work:
1. Keep Like and Save/Favourite as free actions.
2. Show a discreet **“Поддержать автора”** button only if the creator has completed payout onboarding and enabled support.
3. Explain before payment: “Это добровольная разовая поддержка автора. Она не покупает доступ, права на произведение или обязательство автора ответить.”
4. Offer a few owner-configurable suggested amounts plus “Другая сумма”; minimum/maximum depend on market, PSP and legal review. Display exact currency, any platform fee charged to the supporter, and creator's estimated net amount where known.
5. Optional short thank-you note, with anti-spam controls and creator ability to hide/disable notes.
6. Explicit confirmation, hosted checkout, verified provider event, receipt and a clear “processing / paid / failed / refunded” state.
7. After confirmed success, show an optional cosmetic “Поддержал автора” badge/thank-you animation. Donor identity and amount are private by default; supporter may explicitly opt into public display. Never reveal donor names or amounts merely because the creator sees a support notification.
8. Creator receives a notification and private earnings entry. Show gross tip, platform fee, payment fee, taxes/withholding if applicable, net payable, payout status and expected payout timing. Do not label pending amounts as withdrawable cash.

### Money model — do not use Studio Credits as tips

Tips must be real-money transactions in the original payment currency. Do not allow purchased, subscription, promotional or free Studio Credits to be converted into cash or tipped to another user. This prevents credit arbitrage, confusing user-credit liabilities with creator cash, and accidental promises of cash redemption.

Keep separate immutable records:
- creator support orders: supporter, creator, work/profile target, amount/currency, purpose, terms/version, idempotency key and status.
- creator support payments: PSP, payment attempt/provider transaction, captured amount/currency and verified events.
- creator earnings entries: creator gross earning, platform commission, PSP fee, taxes/withholding, net payable, original currency, linked payment and reversal references.
- creator payout accounts: provider-managed connected-account reference and onboarding/KYC state; never raw bank/card credentials.
- creator payouts: payout request/batch, amount/currency, provider reference, status, fees, settlement evidence and reconciliation.
- creator support refunds/disputes: full/partial refunds, chargebacks, reversals and related creator balance adjustments.
- creator support preferences: enabled state, allowed markets/currencies, amount limits, public display consent and note settings.
- append-only creator finance audit log for privileged actions.

The creator earnings ledger is not the studio's available cash. Until the PSP confirms settlement and payout eligibility, amounts remain pending. Maintain reserves for refunds, disputes, negative balances and processor rolling reserves. Never pay out funds that have not settled or are under dispute. Never use one creator's earnings to cover another creator's refund.

### Platform business and payout model

The preferred long-term architecture is a marketplace-capable PSP with connected/managed creator accounts, KYC/AML onboarding, split settlement or controlled payouts, and clear refund/chargeback responsibility. Confirm support for our exact merchant legal entity, creator countries, currencies, business category, cross-border payouts, minimum payout thresholds and creator tax reporting.

Do not assume an ordinary checkout gateway can legally collect money for the platform and then distribute it to thousands of creators. Kazakhstan counsel and an accountant must determine whether PWA Studio is seller, agent, marketplace operator or payment intermediary; who is the legal payee; whose income the tip is; how platform commission and tax are treated; and whether creator verification or payment-service licensing obligations arise.

If the selected provider cannot support compliant creator payouts, launch only free appreciation (like/favourite) and keep tips disabled. Do not manually collect money into the owner's personal card and redistribute it.

### Fees, commission and creator trust

- Publish platform commission and all applicable payment/payout fees before confirmation.
- Never advertise “100% goes to the creator” unless contractually and operationally true after all fees and taxes.
- Show creator gross, each deduction and net amount separately.
- Do not set a commission until provider quotes, tax treatment, support cost and creator-market economics are known.
- Preserve supporter's charged currency, PSP settlement currency, creator payout currency and FX details as separate records.
- If a creator cannot receive payout in their country/currency, do not accept a tip for them.
- Set minimum payout threshold, payout cadence, identity checks, unclaimed-funds policy and account-closure process only after legal/provider confirmation.

### Refunds, disputes and abuse

- Tips are voluntary, but do not promise “non-refundable” as a blanket rule; statutory rights, duplicate/fraudulent charges, technical errors and PSP/card-network rules still apply.
- A refund request creates a case; it does not instantly debit the creator. Verify payment, amount, remaining refundable balance, prior refunds and dispute state.
- If the creator has not yet been paid, place the linked earning on hold and refund through the original PSP route after approval.
- If the creator has already been paid, use a documented negative earnings adjustment/creator reserve and lawful recovery process; never silently create an arbitrary negative cash balance.
- Duplicate webhooks, retries and repeated taps must create one tip and one creator earning only.
- Rate-limit support actions; detect self-tipping, circular tipping, stolen-card patterns, refund abuse, harassment via notes and coordinated manipulation.
- Blocked users cannot send tips or notes to the blocked creator. A creator can disable support, block a supporter, hide a note and report abuse without losing unrelated earned funds.
- Keep support notes plain text with moderation, length limits and no links/attachments in the first release.
- No tipping in private messages initially; this reduces coercion, scams and moderation burden.
- Apply age gates and guardian/consumer safeguards based on counsel and PSP rules; do not copy another platform's age threshold without review.
- Keep creator financial data private from other creators and ordinary moderators; only specifically authorized finance staff can access minimum necessary records, with audit.

### Phased rollout

**Phase 0 — free appreciation:** likes, favourites, creator attribution, notifications, transparent counters and anti-manipulation. No financial flows.

**Phase 1 — one-time tips in one approved market:** one marketplace-capable PSP, verified creator onboarding, fixed approved amount bands, hosted checkout, immutable ledger, refund/dispute process, payout reconciliation and support playbook. Pilot with a small opt-in creator cohort.

**Phase 2 — additional markets/currencies:** only after country-by-country legal, KYC, payout, FX and refund matrix is signed off. Add Google Pay/Apple Pay only if the PSP enables them for both supporter checkout and the relevant merchant route.

**Phase 3 — recurring creator memberships:** separate mandate, renewal reminders, cancellation, failed-card retry/grace, benefits, tax and refund rules. Do not bundle this into one-time tips.

### Acceptance tests

- Like/favourite remains free and never triggers a payment sheet.
- A creator without approved payout onboarding never sees an enabled support button.
- Supporter sees purpose, exact amount/currency, fees, estimated creator net and refund terms before confirmation.
- Browser redirect without a verified webhook never credits creator earnings.
- Duplicate/out-of-order webhook and repeated taps produce exactly one tip.
- Cross-currency support preserves charge, settlement, FX and payout records.
- Creator cannot view supporter card data, another creator's earnings or private donor identity.
- Supporter identity/amount remain private unless explicit opt-in is recorded.
- Pending settlement, reserve and disputed amounts cannot be withdrawn.
- Full/partial refund, chargeback and creator-already-paid cases reconcile without double debit or unexplained negative balance.
- Account deletion, creator suspension, blocked-user rules and moderation preserve legally required financial evidence while limiting access.
- Purchased/free Studio Credits cannot be transferred, tipped or redeemed for cash.
- If payout route, KYC, webhook verification or refund path is unavailable, financial support is disabled and free likes/favourites continue.

### Research examples reviewed 2026-11-30

- VK Donut in VK Video describes recurring creator support levels and support for specific videos/channels: https://vk-video.production.vklanding.ru/
- VK creator materials describe one-time tips and recurring support as distinct patterns: https://vk.com/donut
- LitRes public offer includes a dedicated donor rules appendix, describing voluntary support, sender-selected amount, age requirement and platform-specific limits: https://www.litres.ru/pages/litres_oferta/
- Patreon distinguishes one-time purchases from recurring memberships: https://support.patreon.com/hc/en-gb/articles/204606215-Can-I-make-a-one-time-payment
- Boosty documents creator tips and subscriptions as separate monetization options: https://boosty.to/boosty

These examples demonstrate product patterns only. Their legal terms, fees, payout countries, tax treatment and provider contracts are not transferable to PWA Studio.


## Fair, accessible creator economy — small value, repeat support, steady opportunity

### Product principle

PWA Studio should not push creators toward luxury pricing or make popularity depend on charging large sums. The goal is an accessible creative economy: a creator may earn a modest amount from many people who genuinely value the work, with the possibility of repeat support over time. A low price must remain a real choice, not a signal that the work is low quality.

Do not promise guaranteed or stable income. Design for the possibility of more predictable small earnings while making clear that audience demand, fees, refunds, taxes and payout eligibility affect the result.

### Three distinct ways to participate

1. **Free sharing and appreciation:** publish free works, receive likes, favourites, follows and comments. No payment is required to be discovered or respected.
2. **Small one-time purchases and tips:** creators may choose accessible prices for a digital work, preset, prompt pack, sound, template or other clearly described deliverable; supporters may send a modest voluntary tip. The price and what the buyer receives must be explicit.
3. **Optional recurring support:** later, supporters may choose a low-cost monthly creator membership. It must be opt-in, cancellable, transparent about renewal and separate from a one-time tip or purchase.

A creator may use any one path, combine them, or keep everything free.

### Affordable pricing without a race to the bottom

- Offer suggested low, standard and premium price bands, with creator freedom inside legally and operationally approved limits. Do not force every creator into premium pricing.
- Allow free samples/previews and clear descriptions so a buyer knows what is included before paying.
- For digital sales, show the creator's chosen price, currency, platform fee, payment fee where applicable, taxes where applicable and estimated net proceeds before publication and purchase.
- Avoid fixed minimums that make small purchases impossible, but do not accept a micro-payment if processor fees, FX, fraud risk or payout costs consume most of it. Use market-specific minimums based on real provider quotes.
- Where per-transaction fees make tiny payments uneconomic, aggregate a supporter's recurring contribution or creator's pending earnings for settlement where the PSP contract and law allow it. Never combine separate customer charges without clear consent or misrepresent a pending balance as paid.
- Let creators offer occasional discounts or bundles, with the original price and final price clear. No fake countdowns, fabricated scarcity or pressure tactics.
- Do not rank creators only by revenue, sale price or paid promotion. Keep meaningful discovery routes for new, free and low-priced creators.

### Small earnings and payout design

- Show a creator a transparent running statement: gross sales/tips, platform commission, processor fees, taxes/withholding, refunds/disputes, pending amount, available-to-payout amount and paid-out amount.
- Distinguish **pending**, **available**, and **paid**. A small balance below the provider's minimum payout threshold remains pending; explain the threshold and cadence clearly.
- Use scheduled payout batches (for example, monthly) only if supported by the contracted PSP and local law. A predictable schedule can reduce per-transfer fees, but must never delay funds beyond the published and lawful terms.
- Do not charge creators hidden withdrawal fees or silently convert currencies. Show payout currency, FX rate/source/time, conversion fee and estimated net before confirmation where applicable.
- Do not promise that a creator will earn a fixed amount or receive a payout every month. If no payout route is available in the creator's country, disable paid support/sales for that creator while preserving free publishing.
- Keep an auditable reserve for refunds and chargebacks; do not use one creator's balance to cover another creator's obligations.

### Studio Credits as a separate, optional creator reward

A future reward programme may grant Studio Credits for eligible creator activity, community challenges or platform-funded recognition. These credits can help a creator make more images, audio or video inside PWA Studio, but they are not money, cannot be transferred, tipped, sold or cashed out, and must be shown separately from financial earnings.

Never convert customer-purchased credits into creator cash or present a credit reward as a monetary payout. Clearly label who funded a reward, why it was granted, its expiry (if any), and what products it can be used for. Avoid rewarding spam, copied content or engagement manipulation.

### Fairness and sustainability guardrails

- No pay-to-win discovery: paid creators do not automatically outrank free creators.
- Explain recommendation signals and provide meaningful organic discovery for new authors.
- Make creator attribution, licence/usage terms and ownership visible on every sale and repost.
- Protect creators from forced discounts, harassment, fake engagement, self-tipping rings and pressure to publish paid work.
- Give buyers a clear receipt, delivery record, refund route and support contact.
- Measure creator success using more than gross sales: repeat supporters, saves, completion/engagement quality, audience retention and creator satisfaction, with privacy-conscious aggregation.
- Review whether fees leave a meaningful net amount at low price points. If they do not, change the provider, bundle/settlement design or market availability rather than hiding the deductions.
- Pilot with a small group of creators and real, consented transactions in one approved market before expanding.

### Acceptance tests for the accessible creator economy

- A creator can publish and be discovered without setting a price or enabling tips.
- A creator can set a modest price and see the estimated net before publishing.
- A supporter can make a small one-time contribution with clear purpose and no forced subscription.
- A recurring membership is opt-in, separately consented and easy to cancel.
- Payout minimums, timing, fees and FX are visible before the creator enables monetization.
- Small pending earnings are not presented as cash already available.
- Creator rewards in Studio Credits are visibly separate from cash earnings and cannot be transferred or redeemed.
- Organic discovery does not rank creators solely by revenue or price.
- If fees or payout restrictions make a transaction uneconomic or unavailable, the system explains this and leaves free publishing intact.


## Creator authorship, output rights and proof of origin

### Non-negotiable product promise

PWA Studio must not quietly claim ownership of a creator's work merely because it was generated or stored on our platform. Our default contract direction is:

- The user keeps ownership of material they uploaded and of any copyright or other rights they actually hold in their human-created contributions.
- PWA Studio does not take ownership of user inputs or outputs.
- The user receives the broadest use rights that the underlying model/provider contract and applicable law actually permit for that specific generation.
- The platform receives only a limited, non-exclusive licence needed to store, process, secure, display and deliver the work according to the user's settings. Public-gallery publication additionally permits the display and distribution necessary for that publication. No blanket right to sell the creator's work, train unrelated models on it, or sublicense it for unrelated marketing.
- A user may choose a public credit/name, pseudonym or anonymous publication. Attribution preference is separate from legal identity and payout/KYC identity.
- A subscription is access to generation capacity and features; it is not a transfer of authorship to PWA Studio and must not be used to confiscate rights already validly granted for completed eligible works.

This is a proposed product policy, not a claim that every AI output automatically qualifies for copyright. Copyright, authorship and commercial-use permission are different questions.

### Subscription-time entitlement: how we should model it

Do not copy Suno's exact policy blindly. Adopt a clear, auditable PWA rule, subject to each provider's actual licence:

1. At generation time, save the user's plan and entitlement snapshot, generation timestamp, model/provider and model version, provider terms/licence version, output ID and whether commercial use was permitted.
2. If the user had an eligible paid plan when the work was generated, the commercial-use permission for that eligible work should continue after subscription expiry, where the provider contract allows us to grant that continuing permission. Do not require the user to keep paying monthly just to retain the rights already earned for that output.
3. If a work was generated under a free tier or a provider licence that permits only personal/non-commercial use, upgrading later must not silently rewrite its history or grant commercial rights retroactively. The user may regenerate under an eligible plan or obtain a separately documented licence if the provider supports it.
4. Subscription cancellation ends future paid generation entitlements and paid-only features according to the published plan. It does not delete the user's existing works, erase their provenance records, revoke previously granted perpetual rights, or remove their ability to use/download works they are still contractually entitled to keep.
5. If a provider's terms change, preserve the licence version and rights applicable when that output was generated. A new provider or new terms apply prospectively unless the old contract lawfully says otherwise.
6. Never show a generic “commercial rights included” badge unless the provider/model/plan combination has been reviewed and the exact output qualifies.

### Provider rights registry — mandatory before enabling a generator

Every image, music, speech, video, avatar and 3D provider/model needs a reviewed capability record:

- input ownership and permitted input types;
- output ownership/assignment language, if any;
- personal-use and commercial-use permission;
- whether rights depend on subscription tier, annual vs monthly plan, download/export, or generation date;
- whether rights survive cancellation, downgrade, account closure or provider termination;
- public sharing/remix/derivative-work rules;
- provider's licence to use inputs/outputs for service delivery, marketing, model training or improvement, including opt-out controls;
- exclusivity/uniqueness disclaimers and similar-output risk;
- watermark/fingerprint/metadata requirements;
- prohibited content and territory restrictions;
- third-party music, voice, likeness, stock, font and dataset restrictions;
- complaint/takedown route and required evidence;
- provider contract version, source URL, legal reviewer, review date and next review date.

If any essential right is unknown, contradictory or unavailable, mark the model **“personal use only / commercial rights not verified”** or disable monetized export. Do not infer rights from an API being technically accessible.

### Human authorship and AI-assisted work

The interface must distinguish:
- human-created inputs (original lyrics, script, drawings, recordings, photography, performances, editing and creative arrangement);
- AI-generated material;
- human-edited or arranged final work;
- third-party material with a separate licence.

For each project, offer an optional private creative-process record: original drafts, prompt iterations, selected variants, arrangement/edit history, stems/layers where available, timestamps and user-confirmed contribution notes. This helps document genuine human creative contribution, but it does not guarantee copyright or prove every legal claim.

For Kazakhstan, the AI Law's Article 23 states that AI-assisted works receive copyright protection only where there is creative human contribution; human creative text prompts may themselves be protected when they meet the law's standard. The exact application to a particular image/song/video requires legal assessment. Do not tell a user that merely entering a short prompt automatically makes them the copyright author.

### Provenance and evidence package for every saved/exported work

Create a private, tamper-evident work record with:
- immutable work ID and creator account ID;
- created/updated/published/exported timestamps (UTC plus display timezone);
- SHA-256 hash of each original output and each platform-produced export;
- provider/model/version and generation job ID;
- plan/rights snapshot and provider terms version;
- user inputs and prompt history stored privately with retention controls;
- human edits, arrangement, uploaded source assets and licence declarations;
- original files, variants, stems and project history where available;
- public attribution choice and publication history;
- download/export receipts and any licence certificate actually supported by the provider;
- signed platform provenance statement, with key rotation and verification endpoint.

For supported media types, investigate C2PA Content Credentials to attach verifiable creation/edit history. Keep a server-side evidence record as well: metadata can be stripped by social platforms or editing tools, and C2PA itself warns provenance can be incomplete or removed. A watermark or metadata record is evidence of origin, not conclusive proof of copyright ownership.

### Public sharing and creator choice

Each work should have an explicit rights/visibility panel before publication:
- Private — visible only to the creator and authorized collaborators.
- Public, attribution requested — may be viewed/shared under the selected platform display licence; credit the creator and link back to the original work where the destination allows.
- Public, no public name — creator may use a pseudonym or remain anonymous while platform retains private account-level evidence.
- Download/share permission — state whether viewers may stream, download, remix or reuse. Default remix/reuse OFF.
- Commercial licence for buyers — only if the creator has authority to grant it and the provider licence allows it; show exact permitted uses, territory, duration, exclusivity and price. Never sell “exclusive copyright” in an output that cannot legally be made exclusive.

A public post is not the same as transferring copyright to the public. However, once a file is downloaded or copied to another platform, PWA Studio cannot technically prevent all copying. Explain that honestly.

### If a work becomes popular and someone claims it

Build a creator protection and dispute workflow:
1. Creator can open the work's **Proof of Origin** page and download an evidence pack containing original file/hash, timestamps, generation record, human-contribution record, licence snapshot and export receipt.
2. Provide a simple report form for suspected copying, impersonation, false attribution or unauthorized commercial use. Ask for the original work, disputed URL/platform, dates and supporting evidence.
3. Preserve evidence and access logs under a documented retention policy; do not expose private prompts, account identity or payment/KYC details publicly.
4. A trained human reviewer checks the claim and applicable jurisdiction/platform policy. The system may help prepare a notice, but must not automatically accuse, threaten or issue legal conclusions.
5. Give the other party a response/counter-notice path and handle repeat abuse. Do not remove a disputed work solely because someone makes an unsupported claim.
6. Where appropriate, help the creator prepare a platform takedown/copyright notice and point to the receiving platform's official process. PWA Studio cannot force another social network to remove content or decide a court-level ownership dispute.
7. Keep an immutable case timeline and provide appeal/escalation to qualified counsel for high-value disputes.

### Rights and licence labels in plain language

Use separate labels, never one ambiguous “owned” badge:
- **Creator's original contribution** — human-authored material the creator says they made.
- **AI-assisted output** — generated using the named model/provider.
- **Commercial use permitted** — contractually allowed for this output under its saved provider/plan licence; does not guarantee copyright protection.
- **Copyright protection uncertain** — legal protection depends on human contribution and jurisdiction.
- **Remix/reuse allowed** — only the specific uses the creator has enabled and is authorized to permit.
- **Licence certificate** — platform/provider evidence of a licence, not a government copyright registration or court ruling.

### Legal and operational release gates

Before launch, counsel in Kazakhstan and target markets must review:
- user terms and platform licence scope;
- provider pass-through licences and any AI training/marketing rights;
- author moral rights, attribution, pseudonyms and assignment rules;
- human contribution and AI disclosure requirements;
- copyright registration/evidence options and collective rights implications for music;
- voice/likeness/publicity and consent, especially cloned voices and real-person avatars;
- third-party source material, samples, lyrics, fonts, stock assets and derivative works;
- marketplace buyer licences, resale and exclusive-rights claims;
- takedown/counter-notice and cross-border dispute procedures.

**Launch blocker:** no monetized sale or “commercial rights included” promise for a modality/provider until its rights registry entry, customer-facing licence wording, evidence export and complaint workflow pass legal and technical review.

### Acceptance tests

- A user's work remains available under the saved eligible licence after subscription expiry; cancellation does not erase or silently downgrade that work's historic rights.
- A free-tier output is not retroactively promoted to commercial use merely because the user later subscribes.
- Provider/model/plan combinations without verified commercial rights are visibly restricted from monetized export.
- PWA Studio never claims ownership of a user's work by default and never grants rights the provider did not authorize.
- Private prompts and account identity are not exposed in public metadata or proof pages.
- Every export can be matched to a saved output hash, timestamp, provider/plan rights snapshot and creator account.
- A creator can choose public credit, pseudonym or anonymous publication without losing private proof records.
- Remix/download/commercial reuse are off unless explicitly enabled and legally permitted.
- A complaint preserves evidence, supports counter-notice and human review, and does not promise guaranteed takedown.
- A licence certificate is never described as copyright registration or a guarantee of enforceable copyright.
