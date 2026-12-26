# Owner Operations Office — architecture and security specification

**Status:** design proposal only; not implemented or enabled in production.  
**UI name:** «Операционный офис».  
**Private assistant:** PWA Operations Guardian — отдельный помощник владельца, не Кати.  
**Suggested route:** /owner/office.

## 1. Purpose

The Operations Office is the owner's private control room for bookkeeping, purchases and subscriptions, provider balances and free quotas, technical health, logs, security incidents, usage analytics, and expansion planning.

It must answer with evidence and timestamps:
- How much money was received, refunded, reserved, and paid?
- How many internal credits were granted, purchased, spent, reserved, expired, or refunded?
- What verified balance and free quota remain with each provider, and when were they last checked?
- Which provider/model consumes budget, what is its forecast runway, and when should the owner consider a top-up?
- What failed or degraded across frontend, API, database, storage, queues, workers, and generation providers?
- Which creative services are most demanded and which investments are justified by demand and unit economics?

The assistant is an analyst and controlled operator, not an autonomous holder of payment credentials or money.

## 2. Separate owner-only page

Add a single «Операционный офис» button to the owner cabinet. It opens a separate page, not a public studio tab.

Requirements:
- The entry is absent from guest and ordinary-user navigation.
- Guessing the URL never grants access.
- Every page load and API request is authorized server-side.
- Use a dedicated owner allowlist/role with deny-by-default policy.
- General admin, moderator, and support roles do not automatically receive finance access.
- Require recent re-authentication and MFA where available for sensitive views/actions.
- Record access to sensitive finance data, exports, configuration changes, approvals, and actions.
- Never expose sensitive data in page source, public API responses, client bundles, or error messages.
- Do not rely on a frontend role flag; enforce permissions on every endpoint and object query.

## 3. Broad visibility, narrow authority

The assistant needs broad **read-only operational visibility**, not unrestricted system access.

### Allowed by default
- Read aggregated health, uptime, latency, error rates, queue depth, generation-job states, retries, and deployment metadata.
- Read sanitized logs, audit events, security alerts, and incident timelines.
- Read provider usage/quota telemetry available through official APIs.
- Read accounting ledger entries, payment status metadata, subscription state, invoice metadata, provider costs, and reconciliation results.
- Read aggregated demand analytics by studio, provider, model, resolution, duration, and outcome.
- Produce reports, forecasts, recommendations, and draft payment/top-up instructions.
- Open official provider billing/usage pages from a reviewed provider registry.

### Explicitly excluded
- API keys, service-role keys, OAuth refresh tokens, passwords, recovery codes, signing secrets, private keys, database connection strings, and payment gateway secrets.
- Full card numbers, CVV, bank login details, and payment credentials.
- Passwords, authentication tokens, private user content, or unrelated personal data.
- Arbitrary SQL, shell/terminal access, unrestricted database writes, changing RLS/security policies, editing environment variables, or deploying code.
- Initiating transfers, purchasing provider credit, subscribing to paid plans, issuing payouts, or changing payment methods without separate explicit owner confirmation through the official provider/payment interface.

Secrets stay in a secrets manager/environment vault and are never returned to the assistant. A narrow backend adapter may use a provider credential and return only normalized telemetry (balance, quota, usage, reset time, status, timestamp). The assistant never receives the credential itself.

## 4. Owner Office sections

1. **Обзор** — cash position, recognized revenue, committed provider costs, operating reserve, available development allocation, critical alerts.
2. **Бухгалтерия** — append-only journal, income/expense categories, fees, tax placeholders, reconciliation, exports.
3. **Покупки и подписки** — credit-pack orders, subscription invoices, renewals, cancellations, refunds, settlement status.
4. **Кредиты пользователей** — grants, purchases, reservations, debits, refunds, expirations, adjustments, outstanding credit liability.
5. **Провайдеры и лимиты** — provider/model catalogue, verified monetary balance, free quota, rate limits, reset dates, usage, runway, billing links.
6. **Расходы и себестоимость** — actual provider cost per successful/failed job, storage, egress, hosting, payment fees.
7. **Прибыль и фонды** — receipts, refunds, fees, operating costs, provider costs, tax liabilities, reserve, owner compensation, development fund. Never label gross receipts as profit.
8. **Техническое здоровье** — API, frontend, database/storage, queue/worker, provider availability, latency and error budgets.
9. **Журналы и безопасность** — sanitized logs, auth anomalies, rate-limit events, permission denials, suspicious activity, admin actions, incidents.
10. **Спрос и аналитика** — generation counts, active creators, repeat usage, success/failure, average cost, revenue contribution and trends by studio/model.
11. **Планы и рекомендации** — forecasts, provider top-up recommendations, capacity planning, cost optimization, expansion proposals.
12. **Отчёты и экспорт** — daily/weekly/monthly/annual reports with currency, timezone, period, source coverage, generated-at time.
13. **Журнал помощника** — each observation, source, confidence, recommendation, action draft, owner approval, and result.

## 5. Provider balances, free quotas and top-up alerts

Maintain a provider registry with one record per provider account and model/service:
- provider/service name and verified official billing/usage URL;
- supported telemetry capabilities;
- currency and billing unit;
- last verified monetary balance and source;
- free-tier quota, used and remaining amount, reset window and source;
- rate limits (RPM/TPM/concurrency), separately from money and free quota;
- recent spend, usage, forecast runway, alert thresholds;
- whether each value is live API data, imported invoice data, or manually confirmed.

Never combine these into one ambiguous “balance”. Display separately:
1. prepaid monetary balance;
2. accrued pay-as-you-go charges and unpaid invoices;
3. free quota remaining and reset time;
4. rate limits and throttling;
5. model/service availability.

Some providers do not expose prepaid balance or free quota through a public API. Then show «Нет автоматического доступа к остатку», last verified date, a manual confirmation workflow, and the official billing-console link. Never guess an exact balance from usage alone or scrape private dashboards.

### Alert levels
- **Critical:** balance/quota below critical threshold, billing failure, model disabled, or forecast exhaustion before the next review.
- **Warning:** below warning threshold or runway below owner-defined days.
- **Info:** unusual usage growth, price change, quota reset, provider incident, or model deprecation.

Each alert includes provider/model, metric, value, threshold, source, last checked time, trend, forecast assumptions, estimated runway, recommended action, and verified official billing link where available.

The assistant may calculate a suggested top-up amount. It must not purchase or add funds itself. The owner opens the official provider page, checks amount and currency, and completes payment independently. The owner can then attach a receipt or confirm payment; the system records evidence and reconciliation status.

## 6. Accounting and money flows

Keep cash, provider obligations, internal user credits, and profit as separate concepts. User credits are not cash.

Track:
- payment orders and provider payment references;
- confirmed receipts and settlement batches;
- subscription entitlements;
- purchased and promotional credit issuance;
- credit reservations, consumption, refunds, expiration, and adjustments;
- provider cost accruals and invoices;
- platform operating expenses;
- payment fees, taxes and FX differences;
- reserve funds, development allocation, and owner compensation;
- refunds, chargebacks, disputes, and reconciliation differences.

Every journal entry is append-only. Correct errors with compensating entries and a reason/actor; never silently edit or delete posted financial records.

Use integer minor currency units and explicit ISO currency codes. Preserve original transaction currency and amount; store exchange rate, source, and conversion timestamp for reporting currency. Never silently mix USD, KZT, EUR, RUB, or other currencies.

Do not hard-code arbitrary allocation percentages as final policy. Calculate in stages: gross receipts; refunds/chargebacks; payment fees and applicable tax liabilities; actual provider costs; infrastructure/operating costs; required reserve; then the remaining distributable result. Only then show suggested allocations to owner compensation, development, marketing, and retained reserve. Allocation rules are owner-configurable, versioned, effective-dated, and marked as planning rules until approved by a qualified accountant. Provider invoice reserves must not appear as available profit.

Management accounting is not a substitute for statutory accounting, tax, or legal advice. Local accounting treatment requires qualified review.

## 7. Operations Guardian assistant

The assistant has its own identity, system prompt, tools, permissions, and audit log, separate from Kati.

Duties:
- scheduled read-only health and finance checks;
- correlate incidents across frontend, API, database, storage, queue, and providers;
- detect cost spikes, failed/stuck jobs, duplicate events, payment-credit mismatches, and quota exhaustion;
- compare provider spend with demand and successful outcomes;
- forecast runway and likely top-up date with assumptions/confidence;
- produce direct official billing links, suggested amount/currency, and reasons;
- deliver daily digests and urgent alerts;
- explain every figure and link to its source record.

It must never claim it paid, topped up, refunded, changed a subscription, fixed production, or verified a balance unless a tool result proves that exact outcome.

Reports:
- Daily: critical alerts, failed jobs, payment mismatches, spend, provider runway.
- Weekly: usage by studio/model, cost per successful generation, failures, provider balance/quota changes, forecast.
- Monthly: income/expense report, settlement reconciliation, subscriptions, credit liability, provider invoices, owner/development allocations, demand and expansion proposals.

## 8. Technical monitoring and incident management

Collect privacy-filtered telemetry from frontend errors/performance; API errors/latency; database health/query failures; storage failures and access denials; generation jobs, queue age, retries and provider polling; payment webhooks/idempotency/settlement; authentication, rate limiting and suspicious access; deployments/builds/releases.

Each incident has severity, first/last seen, affected component, impact, evidence, correlation IDs, owner, mitigation, status, and post-incident notes. Redact logs before indexing: no secrets, tokens, passwords, payment credentials, or unnecessary user content. Retention is configurable and privacy-reviewed.

The assistant may recommend remediation and prepare a change plan. Production changes, deployments, database writes, policy changes, and secret changes require explicit owner approval and normal review/release gates.

## 9. Alerts

- In-app notifications in the Operations Office.
- Optional owner-configured email/push.
- Deduplicate critical alerts and escalate if unacknowledged.
- Quiet hours may suppress informational alerts, never hide critical incidents.
- Support acknowledge, snooze, assign, and resolve states.
- Include a direct link to the exact office record and a safe official provider billing page when relevant.

## 10. Security architecture

- Dedicated owner authorization policy on every server endpoint and data query.
- Separate owner role from general admin/moderator/support.
- Server-side owner allowlist; no self-service role escalation.
- MFA/re-authentication for high-risk actions and sensitive exports.
- Read-only service identities for telemetry and accounting views.
- Narrow provider adapters with allowlisted operations and response schemas.
- Separate write service for approved financial actions; require explicit confirmation, idempotency key, amount, currency, destination, and final read-back.
- No assistant-generated arbitrary payment URLs; use verified official URLs in the provider registry.
- CSRF protection, secure sessions, rate limits, audit logs, and alerts for denied access.
- No credentials/secrets in prompts, logs, client code, reports, or assistant memory.
- Aggregate user demand by default; reveal user-level details only when strictly necessary and authorized.

## 11. Implementation phases

**Phase 0 — inventory/design:** reconcile existing credit, payment lifecycle, provider budget, finance audit, and generation-job drafts; inventory roles, endpoints, tables, logs, provider adapters, and official billing URLs. No production changes.

**Phase 1 — read-only Owner Office:** secure route and server authorization; read-only dashboard for health, sanitized logs, finance records, provider telemetry, and demand analytics. Every metric shows source and freshness.

**Phase 2 — accounting and reconciliation:** append-only journals, credit liability, payment settlement, provider invoices/cost accruals, FX, refunds, reconciliation. Schema/migrations only after review, backup/rollback plan, and explicit approval.

**Phase 3 — Operations Guardian:** scheduled checks, anomaly detection, forecasts, reports, source-linked explanations and alerts. Assistant remains read-only.

**Phase 4 — owner-approved action drafts:** prepare provider top-up instructions; owner verifies destination, amount, currency, purpose, and pays through provider/payment system. Record confirmation and reconcile. No unattended payments.

**Phase 5 — demand planning:** model-level unit economics, capacity forecasts, provider comparisons, budget recommendations, versioned allocation policy.

## 12. Acceptance criteria

Not ready until:
- non-owner receives server-side 403 for page and every office API;
- owner sees cash, credit liability, provider balances, free quotas, rate limits, and service health separately;
- every metric includes source and last-updated time;
- unavailable provider balances are explicitly unavailable, never guessed;
- top-up alerts show thresholds, forecast assumptions, and verified official links;
- financial entries are append-only and reconcile to payment/provider evidence;
- all assistant recommendations/actions are auditable;
- no secret, password, token, card credential, or unrestricted money-transfer capability is accessible to the assistant;
- tests cover unauthorized access, IDOR, stale telemetry, duplicate payment events, ledger idempotency, redaction, alert deduplication, and approval gates;
- staging validation precedes any production release.

## 13. Relationship to existing work

Reconcile this design with existing drafts for credit system, generation quote/reserve/settle lifecycle, provider budget admission, finance/integrity audit, payment idempotency, generation jobs/outbox, and security/storage policies. Do not create duplicate or conflicting ledgers.

This is a design proposal only. It does not create a working office, payment integration, provider balance API, database schema, or production permission. No migrations, deployments, purchases, refunds, transfers, or production changes are authorized by this document.


## 14. Integration inventory and no-duplicate-ledger rule

Known existing project work that must be reconciled before implementation (these are separate drafts/designs, not evidence of production readiness):

| Existing work | Responsibility | Operations Office integration rule |
|---|---|---|
| PR #3 — Finance & Integrity Audit | Read-only financial/integrity snapshot | Reuse its verified read models where suitable; do not create a competing totals calculator. |
| PR #10 — provider AI budget admission | Admission/control for AI provider spend | Treat as provider-side budget guard, not as the user's credit wallet or complete accounting ledger. |
| PR #23 — durable generation jobs and billing lifecycle | Quote, explicit confirmation, reservation, durable job, settlement/reconciliation contract | Use this as the generation transaction lifecycle; expose its states and evidence in the office. It is a design contract, not a deployed workflow. |
| PR #2 — broad security/reliability/finance integration foundation | Draft integration tests and proposed payment/job/security infrastructure | Review for reusable invariants and test cases; do not assume its large draft diff is merged or fully passing. |
| PR #17 — storage write lockdown | Security gate for private media writes | Include its review status in release readiness; do not bypass it for the office. |
| PR #29 — atomic image quota reservation | Image-specific concurrency improvement | Do not mistake image-only quota atomicity for a universal wallet or cross-provider budget ledger. |
| PR #26 and related generator PRs | Provider adapters, generation UI and jobs | Read actual provider/model usage and cost evidence from the job lifecycle; do not infer costs from UI selections alone. |
| PR #47 — Kati canonical identity | Kati naming and assistant identity | Keep owner Operations Guardian separate from Kati and do not mix their permissions or conversation history. |

Before schema work, create a field-by-field mapping for: payment order, settlement, subscription entitlement, credit ledger entry, generation quote, reservation, job, provider usage/cost, provider invoice, refund, and accounting journal entry. Each business event must have one canonical writer and stable idempotency key. Read models may be duplicated for dashboards only if they are derived and traceable to canonical records.

### Required reconciliation checks
1. Identify the actual current branch and migration state for every draft; verify what is merged to main versus merely proposed.
2. Check existing Supabase tables, RLS policies, RPCs, and migration history read-only before designing migrations. Confirm the target project identity first.
3. Reconcile migration numbering and dependencies; known historical duplicate prefixes mean migration order cannot be guessed.
4. Trace one test purchase from payment provider webhook through order, entitlement, credit ledger, and accounting journal.
5. Trace one generation from quote through confirmation, reservation, provider submission, media persistence, actual-cost settlement, and refund/reconciliation.
6. Verify that provider account balance, provider usage cost, user's internal credit balance, and platform cash are never conflated.
7. Define a source-of-truth and freshness contract for every Owner Office dashboard metric.

No schema migration, payment integration, role change, or production operation is authorized by this inventory.
