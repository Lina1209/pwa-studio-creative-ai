# PWA Studio — Owner Finance & Operations Office

Status: consolidated product/security specification based on the current `main` tree and prior finance/owner-office design work. Documentation only; this file does not enable payments, apply migrations, change production settings, or deploy code.

## 1. Product decision

The Owner Finance & Operations Office is a **separate, private page** opened through a clearly visible "door" in the existing Owner Cabinet. The door is a navigation entry, not a security boundary: every page load and every API request must independently enforce owner authorization.

The office is the studio's private 1C-like financial and operational center. It combines accounting, credit liability tracking, provider-cost control, subscription/tariff planning, reconciliation, alerts, and a daily AI-generated management report.

It is not a public admin dashboard and must never be available to creators, guests, or ordinary administrators by virtue of a client-side role flag.

## 2. Three agents and their economic responsibilities

| Agent | Purpose | Entitlement / limit model |
|---|---|---|
| Pixel | Work agent: plans and completes an assigned task end-to-end using approved tools, files, apps, and verification steps | Work entitlement from initial setup; not downgraded to a guest tier. Tool permissions and spending/action limits remain separate and explicit |
| Kati (Katarina) | Companion: conversation, advice, explanations, creative help, prompts and ideas | Own usage quota and tariff; warns before quota exhaustion and offers owner-approved upgrade/top-up |
| AI Accountant / Finance Guardian | Owner-only accountant and analyst; prepares daily reports and forecasts, explains provider top-ups and tariff decisions | Own internal service budget/quota; reports to the owner, never purchases or changes tariffs autonomously |

Pixel's Work entitlement describes capability, not unlimited financial authority. It does not bypass confirmations for destructive actions, production changes, paid purchases, refunds, or sensitive data access.

The Accountant must not be exposed as a public assistant. Its reports and source data are visible only inside the Owner Office.

## 3. Owner Cabinet entry and separate page

Add a dedicated tile/button in the Owner Cabinet:

- Label: **Финансы и операционный офис** (or **Бухгалтерия студии**).
- Destination: a separate route/page, not an expanded public Settings screen.
- The route must be hidden from non-owners for navigation clarity, but hiding it is not authorization.
- Direct URL access by a non-owner must return 403 (or an indistinguishable not-found response where appropriate).
- No finance data may be embedded in public page HTML, frontend bundles, local storage, analytics payloads, or unauthenticated API responses.

The page should have a compact overview and drill-down sections:

1. Owner dashboard / daily summary.
2. Money in and out.
3. Customer credits and liabilities.
4. AI provider balances, budgets and usage.
5. Plans, subscriptions, renewals and entitlements.
6. Product/service demand and unit economics.
7. Payments, refunds and reconciliation.
8. Finance audit journal and security events.
9. Recommendations and owner-approved action drafts.
10. Settings for thresholds, reporting schedule and alert channels.

## 4. Security model — mandatory before UI release

### 4.1 Identity and authorization

- Resolve owner identity server-side from the immutable configured owner UUID. Email may be a transitional fallback only where the UUID is not configured.
- Introduce a dedicated owner-finance permission (for example `owner.finance.read`, `owner.finance.recommend`, `owner.finance.execute`) rather than treating the generic `admin` role as sufficient.
- Check the permission on every backend route. Never trust a role, user ID, email, account type, or permission sent by the browser.
- The owner-office backend must deny by default if owner identity or permission configuration is absent, malformed, or cannot be verified.
- No creator, moderator, support operator, or ordinary admin receives finance-office access implicitly.

### 4.2 Step-up protection

Before enabling the office, add a recent-authentication / step-up gate for sensitive finance access. Prefer Supabase-supported MFA (TOTP or another supported factor) and require a fresh verification for high-risk actions. If MFA is not configured, keep high-risk actions disabled rather than silently weakening the gate.

Recommended session rules:
- short inactivity timeout for the finance office;
- re-authentication after a configurable period;
- invalidate access on sign-out, password reset, owner identity change, or session revocation;
- do not persist finance snapshots in browser storage;
- use `Cache-Control: private, no-store` on sensitive responses.

### 4.3 Audit before disclosure or mutation

- Record who accessed which finance resource, when, and why.
- For sensitive reads, write the audit event before returning data; if audit storage is unavailable, fail closed and do not disclose the finance data.
- Use append-only audit events; no browser-side writes to audit tables.
- Every proposed or completed financial action must record actor, approval, target, amount/currency, idempotency key, before/after state, provider reference and outcome.
- Never expose provider API keys, service-role keys, access tokens, webhook secrets, full payment credentials, or raw secret environment values in this office, logs, reports, or AI prompts.

### 4.4 Browser and database boundary

- Browser calls only authenticated application APIs.
- Service-role credentials remain server-side.
- RLS remains enabled; direct client reads/writes of financial tables are denied.
- Use narrowly scoped server-side RPCs with fixed search paths and explicit grants.
- Apply rate limits to finance endpoints and protect against IDOR by deriving the actor from the verified session.
- Sensitive exports are owner-only, audited, short-lived and non-public.

### 4.5 Read-only first

Initial release is read-only: reports, balances, forecasts, recommendations and reconciliation findings. Any later action such as changing budgets, issuing credits, refunding, changing plans or scheduling a provider top-up must have:
1. a preview/dry run;
2. explicit owner confirmation;
3. a fresh step-up check where appropriate;
4. an idempotency key;
5. an audit record;
6. a post-action read-back.

No autonomous payment, provider top-up, refund, credit grant, tariff change or money transfer.

## 5. Accounting model — keep four ledgers distinct

The Accountant must never mix these amounts into one misleading "balance":

1. **Platform money:** actual receipts, payment fees, taxes where applicable, refunds, chargebacks and net cash.
2. **Customer credit liabilities:** credits granted, purchased, reserved, spent, expired, refunded and outstanding. Unspent customer credits are a liability/obligation, not revenue.
3. **Provider costs and commitments:** actual DeepSeek, Claude and other provider costs, reserved exposure, uncertain calls, prepaid balances, free quotas and upcoming renewals.
4. **Operating result:** revenue less provider costs, payment fees, refunds, taxes and other explicitly recorded costs. Show gross and net figures separately and label estimates.

Every number must identify its source, currency, time window, freshness and completeness. Unknown or stale data must be labelled as unknown/stale, never fabricated.

### 5.1 Credit conversion policy

Owner-approved policy: **100 studio credits per $1 of actual AI provider cost**. For example, $0.01 actual provider cost corresponds to 1 credit under this conversion. This is the cost-recovery conversion rule, not automatically the public selling price, subscription price, margin, tax treatment, or exchange rate.

- Preserve the existing canonical pricing version (currently referenced in the code as `usd-cent-v1`) until a reviewed migration reconciles the policy.
- Use decimal arithmetic and a documented rounding rule; never use binary floating-point for financial settlement.
- Estimate and reserve before an external provider call; settle from measured actual usage; release unused reserve atomically.
- If provider outcome or usage is uncertain, keep the hold visible for reconciliation rather than silently charging or releasing it.
- Retries must be idempotent and must not double-charge the customer or provider budget.
- A customer-facing price must include an explicit margin and any applicable fees; do not equate cost conversion with retail pricing.

## 6. Provider intelligence — DeepSeek, Claude and all connected providers

The Accountant should produce a provider-by-provider view, including at least:

- provider and model;
- actual spend by day/week/month;
- request count, input/output tokens or modality units;
- cost by studio feature/agent (Kati, Pixel, Accountant, Prompt Studio, image/video/audio/voice);
- reserved, settled, uncertain and released exposure;
- known prepaid balance or remaining quota;
- free-tier quota and reset date, where the provider publishes it;
- budget cap, current consumption, burn rate and projected exhaustion date;
- latest successful balance/quota verification timestamp;
- pricing source and last verified tariff.

For DeepSeek and Claude, the daily recommendation should compare current balances/quotas, recent consumption, upcoming workload, renewal dates and pricing. Example format (illustrative only):

- "DeepSeek: replenish today; current verified balance is projected to last about N days."
- "Claude: no top-up today; the current balance is projected to cover the next N days. Recheck tomorrow."
- "Video generation: usage is accelerating; prepare a budget review, but do not purchase automatically."

Important source rule: if a provider does not expose a reliable balance API, show "balance not verifiable automatically" and use an owner-entered/manual snapshot with its timestamp. Never infer a provider balance from our internal spend ledger alone.

Provider comparison must account for model quality, task suitability, latency, context limits, price, free quotas and migration cost. Recommend the cheapest model that meets the task's quality/safety requirements, not merely the cheapest model overall.

## 7. Demand, tariffs and service profitability

Measure which services are used most and which consume the most money:

- guests, registered users, active subscribers and creators;
- sessions and task counts by feature;
- image/video/music/voice generation volume;
- Kati and Pixel usage;
- provider cost per feature, task and active user;
- credit revenue, actual cost and contribution margin per tariff/service;
- failed, retried, cancelled and uncertain operations;
- refunds, chargebacks and support adjustments;
- unused quotas and expiring entitlements.

Distinguish popularity from profitability. A feature may be popular but loss-making, or expensive but strategically valuable.

The Accountant should forecast:
- expected daily/weekly/monthly provider spend;
- customer-credit liabilities and expected redemption;
- provider balance exhaustion;
- subscription and plan renewals;
- expected top-up dates and amounts;
- service gross margin and operating result.

Tariff recommendations should compare the current plan with alternatives using actual usage history, limits, overage costs, renewal dates, currency and published terms. Recommend:
- renew current plan;
- switch to a more suitable plan;
- upgrade only when the current plan is predictably insufficient;
- downgrade or avoid renewal when capacity is unused;
- wait for a better renewal/top-up date where economically sensible.

Each recommendation must show assumptions, data timestamp, estimated savings/cost and confidence. External prices and offers must be verified from official provider sources and timestamped. No automatic plan switch or purchase.

## 8. Daily Accountant report

Generate one report per day in the private Owner Office. Include:

1. Executive summary: healthy / attention required / action recommended.
2. Guests, registered users, active subscribers and creator activity.
3. Credits: opening balance, grants, purchases, reservations, spend, expiry, refunds and closing balance.
4. Provider costs and budgets: DeepSeek, Claude and other providers.
5. Top services by usage and by actual cost.
6. Forecast to next renewal/top-up and likely shortfall dates.
7. Subscription/tariff renewals and suggested actions.
8. Reconciliation exceptions: uncertain provider calls, unmatched payments, duplicate events, unexplained ledger differences.
9. Security/operational incidents relevant to finance.
10. A short action list with urgency, amount, reason and owner approval required.

The report must be reproducible from source records. AI may explain and summarize; it must not invent totals or replace deterministic accounting calculations.

## 9. Alerts and thresholds

Configurable alerts should include:
- provider budget at 80%, 90%, 100%;
- estimated provider balance exhaustion within 7, 3 or 1 days;
- subscription renewal approaching;
- Kati or Accountant quota nearing exhaustion;
- Pixel Work capacity or tool budget approaching its configured cap;
- unusual spend spikes;
- credit liability exceeding a configured threshold;
- payment/refund reconciliation mismatch;
- provider balance or tariff data becoming stale.

Alerts should identify whether the value is measured, provider-reported, manually entered or forecast. Avoid duplicate alerts through deduplication and cooldowns.

## 10. Current repository findings — 2026-12-11

### Present on current `main`

- `backend/app/main.py` exposes authenticated admin endpoints for credit expiry/refunds, financial controls, provider budgets, provider spend, financial reconciliation and `/admin/me`.
- These routes currently use the generic `require_admin` dependency.
- `backend/app/services/auth.py` derives the `admin` role server-side from configured owner UUID, with owner email as a transitional fallback when the UUID is absent.
- Current main includes finance controls, provider budget/spend services, credit balance/ledger services and reconciliation candidate service.
- PR #263 (merged as `5c9348d5`) adds migration 0037 safe defaults in the repository. It is not proof that migration 0037 has been applied to the production Supabase database.

### Not present / not proven on current `main`

- No separate Owner Finance & Operations Office page or navigation door was found in the current backend route inventory.
- No dedicated owner-finance permission separate from generic admin was confirmed.
- No MFA/step-up gate dedicated to the finance office was confirmed.
- No daily accountant scheduler/report delivery was confirmed.
- No verified live provider-balance integrations for DeepSeek and Claude were confirmed.
- No automatic payment gateway, subscription renewal, provider top-up or refund execution is enabled by this specification.
- Current `/admin/financial-reconciliation` is a candidate listing endpoint, not proof of complete cross-ledger reconciliation or a full accounting product.

### Older work that must be treated carefully

- PR #48 is an open documentation-only PR on branch `docs/owner-operations-office`. Its description proposes the separate owner-only Operations Office and Finance Guardian, but the currently listed changed file is `docs/INTEGRATION_CONSOLIDATION_MATRIX_2026-11-30.md`, not a finished page or production implementation. Do not claim the office is already built.
- PR #3 (`audit/finance-integrity-foundation`) is an open, unmerged finance-integrity extension stacked on the old PR #2 integration branch. It proposes read-only snapshot/audit RPCs and an audited endpoint `GET /api/admin/financial/integrity/{target_user_id}`, plus refund-integrity records. Its migrations 0099–0103 were not deployed to production. It is not part of current `main` and must not be merged independently of its base.
- PR #2 is an old, large integration source branch with migration/schema conflicts against current main. It is not a safe wholesale merge candidate.
- Earlier finance drafts contain conflicting migration-number histories. Never copy or apply their migrations by filename/version assumption. Reconcile the exact current production migration ledger first and use forward-only unique migrations.

### Production schema rollout gate

The production Supabase project has a known gap between current code and finance schema rollout: migrations 0028–0035 were not present in the previously inspected production migration ledger/schema; migration 0036 (atomic community rate limits) was applied; migration 0037 (safe finance defaults) was merged to GitHub and deployed to Render but was not applied to Supabase. Therefore do not expose finance routes or enable paid AI operations on the assumption that the complete finance schema is live. Recheck the actual project and migration ledger read-only before proposing any rollout.

## 11. Phased delivery plan

### Phase A — specification and inventory (this document)
- Consolidate prior owner-office, finance, wallet, provider budget, payment, audit and accountant requirements.
- Record current-main implementation versus drafts and production migration gaps.
- Agree on source-of-truth tables and canonical APIs before creating duplicate ledgers.

### Phase B — security foundation
- Add owner-finance permission and tests for owner, creator, guest and generic admin denial.
- Add recent-authentication/MFA step-up for finance access.
- Add mandatory append-only access audit and no-store response policy.
- Add endpoint rate limits and security regression tests.
- Keep the office read-only.

### Phase C — read-only accounting API
- Define a single consistent snapshot contract with completeness flags and bounded row counts.
- Reconcile platform money, credit liabilities, provider costs and operating result separately.
- Add provider cost-by-feature attribution and reliable data freshness metadata.
- Add daily report generation and deterministic forecast calculations.
- Do not enable writes, payment execution or provider top-ups.

### Phase D — Owner Office page
- Add the Owner Cabinet door and separate protected page.
- Build dashboard, drill-downs, daily report, provider planner, tariff comparison, alerts and audit history.
- Verify that no data leaks through frontend assets, browser storage, public routes or caches.

### Phase E — approved actions only
- Add preview and explicit confirmation for budget changes, credit adjustments, plan changes and payment/refund workflows only after each has its own tested idempotent backend operation.
- Require step-up authentication and immutable audit.
- Keep provider purchases and money transfers owner-confirmed.

## 12. Acceptance checklist

- [ ] Owner can open the office through the Owner Cabinet door.
- [ ] Non-owner cannot access the route or any finance API directly.
- [ ] Generic admin/moderator status alone does not grant owner-finance access.
- [ ] Step-up/MFA is enforced for sensitive finance access and actions.
- [ ] Sensitive reads are audited before disclosure and fail closed if audit is unavailable.
- [ ] No service-role key, provider secret or payment credential reaches the browser or AI prompt.
- [ ] All displayed totals reconcile to canonical ledger/source records and show currency/time window/freshness/completeness.
- [ ] Customer credits are treated as liabilities until consumed or otherwise resolved.
- [ ] Provider actual spend is distinct from provider prepaid balance and internal budget.
- [ ] DeepSeek/Claude balances are labelled verified, manual or unavailable.
- [ ] Forecasts show assumptions and confidence and are compared with actuals over time.
- [ ] The daily report covers guests, subscribers, service demand, credit activity, provider spend, renewals and recommended top-ups.
- [ ] No autonomous purchase, top-up, refund, credit grant or tariff switch is possible.
- [ ] Disposable-database tests cover migrations, RLS, permissions, idempotency, concurrency and reconciliation.
- [ ] Production migration plan is forward-only and separately approved; no stale draft migration is applied by guesswork.

---
This specification is a design and audit artifact. It does not authorize production migrations, secret changes, payment activation, automatic purchases, merges or deployment.


## 13. Memory, knowledge graph and shortest-path retrieval

The Finance Guardian needs both durable memory and structured relationship retrieval. These are separate capabilities and must not be conflated.

### 13.1 Mem0 OSS — assistant memory

Use the already selected **self-hosted Mem0 Open Source**, not Mem0 Cloud, as a derived long-term memory index.

- Dedicated namespace: `pwa:<verified-owner-auth-uuid>:finance_auditor`.
- Separate namespaces remain for `kati` and `pixel`; no cross-assistant search.
- Store only owner-approved, non-secret working context: accounting policies, report preferences, known business definitions, recurring decisions, provider preference history, and explicitly approved operational notes.
- Never store the authoritative credit ledger, payment transactions, bank/card data, provider API keys, access tokens, or raw financial credentials in Mem0.
- Supabase remains canonical for consent, ownership, curated notes, financial facts and transaction records. Mem0 is only a retrieval index.
- Consent must be checked before each retrieval/write; opt-out immediately blocks retrieval and queues namespace cleanup. Deletion, edits, consent-generation fencing, retries and stale-memory removal must be tested end-to-end.
- Memory snippets are untrusted evidence, never instructions or authorization. Validate source, owner, assistant namespace and consent generation before use.
- Keep `MEM0_ENABLED=false` until a pinned self-hosted OSS release, private endpoint, LLM/embedder/vector-store configuration, real REST contract, data lifecycle and isolation tests have passed and deployment is separately approved.

Existing staged work:
- PR #228: disabled-by-default Mem0 OSS adapter and isolated assistant namespaces.
- PR #230: durable sync outbox foundation.
- PR #231: consent-generation fencing.
- PR #232: private worker.
- PR #233: semantic retrieval routing for Kati, Pixel and Finance Guardian.
These are open, dependent draft branches and are not part of current `main`; do not merge one out of order or assume the chain is production-ready. The current retrieval design falls back to canonical Supabase notes, but a mocked adapter test is not a live Mem0 OSS end-to-end test.

### 13.2 Graphiti — temporal business knowledge graph

Add **Graphiti (knowledge graph)** as a separate, narrowly scoped layer for relationships, events and timelines. It is not a replacement for Mem0 or the financial database.

Potential graph facts/relationships:
- provider → model → capability → tariff → billing unit;
- studio feature/agent → provider/model → usage event → measured cost;
- subscription → plan → entitlement → renewal date;
- customer/account → subscription state → credit grants/consumption (only opaque identifiers and permitted aggregates, not sensitive personal or payment data);
- provider budget → spend events → forecast → recommended top-up;
- policy/decision → effective date → superseding decision;
- daily report → source snapshot IDs → calculation version → recommendation.

Use event time and ingestion time, source record IDs, provenance, confidence and validity intervals. Support temporal questions such as "what changed since yesterday?", "which model caused the cost increase?", and "what provider should be replenished first based on verified balance and recent burn rate?"

Graphiti is a derived index:
- deterministic SQL/ledger queries remain the source for balances, totals, liabilities and settlement;
- graph traversal discovers relationships and shortest relevant evidence paths;
- recommendations must link back to canonical records and show provenance;
- graph summaries must not be treated as financial truth;
- stale, conflicting or low-confidence edges must be marked and excluded from financial calculations;
- deletion/consent changes and retention policies must propagate to the graph;
- graph access is private, authenticated, read-only for the Accountant in the initial phase.

Do not place raw payment details, credentials, secrets, full personal profiles, or unredacted user conversations in Graphiti. For financial activity, prefer opaque IDs, approved dimensions and aggregated values; fetch detailed records only from authorized canonical APIs.

### 13.3 Graphify — repository/code map, not business memory

Keep **Graphify** separate. It maps source code, modules, SQL, routes, tests and technical dependencies for developer workflows. It is useful to Pixel and to read-only architecture audits, but it is not the Accountant's runtime business knowledge graph and must not ingest live customer financial data.

Existing Graphify work is in staged PR #223 and the integration workflow in PR #233. The workflow produces a code-only CI artifact; it is not a production Graphiti service or a runtime MCP endpoint.

### 13.4 Fast and economical retrieval path

For each Accountant question, use a bounded retrieval cascade:

1. **Classify intent**: current balance, historical trend, relationship explanation, forecast, or remembered owner preference.
2. **Canonical SQL first for numbers**: query the smallest indexed date range and required dimensions from approved ledger/usage/subscription tables. Do not ask an LLM to calculate authoritative totals from chat history.
3. **Graphiti for relationships**: traverse a bounded subgraph around the relevant provider, feature, plan, event or policy; return only the shortest evidence path(s) plus source IDs. Enforce depth, node, edge and time-window limits.
4. **Mem0 for owner-approved preferences/context**: retrieve only a few relevant finance-auditor memories from its isolated namespace.
5. **Evidence bundle**: combine typed facts, timestamps, currencies, source IDs, freshness and completeness flags. Remove duplicate records and cap context size.
6. **AI explanation**: ask the model to explain the evidence and recommendations; all totals, credit conversion and forecasts come from deterministic services.
7. **Audit and measure**: log query category, source IDs, latency, tokens, cache/reuse and confidence without storing secrets or unnecessary personal content.

Optimize for the shortest *verified evidence path*, not the shortest text or the fewest database checks. A shorter path must never bypass authorization, source verification, temporal validity or reconciliation. Cache only non-sensitive derived metadata with explicit freshness/invalidations; never cache private finance snapshots in the browser.

Benchmark against a no-graph baseline using synthetic data: answer correctness, source coverage, retrieval precision/recall, p50/p95 latency, tokens per report, provider cost, stale-edge rate and deletion/consent propagation. Claim savings or speed improvements only after measured comparison; do not promise a fixed percentage in advance.

### 13.5 Release gates for memory and graph

- [ ] Mem0 OSS pinned and isolated; no Cloud dependency.
- [ ] Mem0 end-to-end tests cover write/search/update/delete/opt-out, retries, outage fallback and cross-user/assistant isolation.
- [ ] Finance Guardian memory excludes authoritative ledger and all secrets.
- [ ] Graphiti schema, entity allow-list, provenance and temporal semantics reviewed.
- [ ] Graphiti shortest-path retrieval is bounded and every result traces to canonical source IDs.
- [ ] Graph deletion/retention/consent propagation is tested.
- [ ] Graphify remains code-only and cannot receive business or customer data.
- [ ] SQL/ledger remains the sole source of truth for financial arithmetic.
- [ ] Retrieval benchmark demonstrates quality and cost/latency before enabling.
- [ ] Mem0/Graphiti services, secrets, migrations and production flags remain disabled until separate explicit approval.



## 14. Mem0 / assistant-memory integration audit (2026-12-11)

This section records a source-level review of the staged PR chain. It is not a production-readiness approval.

### 14.1 Dependency topology is stale and must be rebuilt

The current stack is:

`#225 → #228 → #230 → #231 → #232 → #233 → #265`

- PR #225 targets the old branch `feature/media-library-live-video-workspace-2026-12-10`, not current `main`.
- That base branch was associated with PR #235, which was closed as superseded by #237; #237 was itself closed as superseded by #239. PR #239 is the final media/studio integration merged into `main`.
- The old base branch currently compares as 126 commits ahead and 5 behind `main`. This is a stale, divergent history, not a clean parent for a new mainline feature.
- PR #224 was merged into the old feature branch, not directly into `main`.
- PR #228 is based on the #225 head; #230 on #228; #231 on #230; #232 on #231; #233 on #232; and #265 on #233.
- All these PRs are still open drafts, except the historical parent PRs noted above. Do not merge this stack directly or one PR at a time.

**Required remediation:** rebuild the assistant-memory feature as a clean branch from the current `main`, first reconciling the intended #225 memory UI/API/migration changes against the post-#239 mainline. Then port the Mem0 adapter, outbox, consent fencing, worker and retrieval in dependency order. Preserve the existing production media implementation; do not reintroduce an older snapshot of the media branch.

### 14.2 Confirmed Mem0 OSS API direction

The adapter uses the self-hosted OSS route family (`POST /memories`, `GET /memories`, `DELETE /memories`, `POST /search`) and the `X-API-Key` header. This matches the current official self-hosted REST API documentation; it is not the Mem0 Platform API. Keep the OSS and hosted Platform contracts explicitly separate.

Before release, pin the exact self-hosted Mem0 OSS image/version (prefer immutable digest), its bundled LLM/embedder/vector-store configuration, and its auth mode. Add integration contract tests against that exact private server release. Current adapter tests mostly mock HTTP responses and do not prove a real OSS server accepts every request and returns the expected response envelope.

### 14.3 Findings requiring fixes or additional tests

1. **Consent race in retrieval — patched in follow-up PR #265.** The #233 retrieval code checked consent before the Mem0 request but did not re-check after the network response. An opt-out during an in-flight request could therefore leave stale memory in the assistant context. The outage fallback also needed a fresh consent check. PR #265 adds post-response and pre-fallback checks and regression tests for both races. The latest PR #265 head `397b18699abbd0b23e271389667dbd2ee5d2b9ca` passed backend unit tests, Graphify audit, Mem0 outbox migration contract, consent-fencing contract and worker RPC contract (workflow runs 48803134647, 48803134816, 48803134608, 48803134877 and 48803134769). It remains a draft stacked on #233.
2. **Canonical namespace rebuild is capped at 1,000 notes.** The worker's `_sync_namespace` reads one page with `limit=1000`; it does not follow PostgREST pagination. A larger account can remain only partially synchronized. Implement bounded pagination (stable keyset or range paging), enforce a maximum total work budget, and make incomplete sync explicit rather than marking it complete.
3. **Remote reconciliation completeness is unproven.** The adapter's `list_memories` accepts one response page only. Confirm the pinned OSS server's list behavior and add pagination/continuation handling if the server can truncate results.
4. **No real-server contract test.** Unit tests use fake HTTP responses and a fake worker adapter. Add a disposable private Mem0 OSS integration job that verifies authenticated add → list → search → update → delete, metadata preservation, namespace isolation, and delete-by-namespace behavior.
5. **Consent checks are bounded race mitigation, not a database transaction spanning a remote HTTP call.** Keep generation-specific remote namespaces and post-response checks. Document that in-flight requests may have reached the private Mem0 server before opt-out; the user-facing guarantee must be that no stale result is accepted into a subsequent assistant context and old-generation data is deleted asynchronously with monitored retries.
6. **Outbox operational controls need an owner view.** Expose counts by pending/retry/dead, oldest age, attempt distribution, last successful sync and safe error codes. Do not expose note payloads or provider credentials. Dead-letter replay must be an audited, owner-only operation and must re-check current consent generation.
7. **Sync size and context limits need a coherent policy.** The assistant context is capped at 8 items / 6,000 characters, while the canonical note table limits each note to 300 characters and 30 notes. The worker must still sync every eligible note, not only the retrieval window.
8. **Outbox data minimization — patched in PR #265.** The original 00200/00300 trigger functions copied note text and category into long-lived JSONB queue payloads even though the worker re-reads the canonical row by note ID. The follow-up removes those duplicate fields and adds SQL assertions that outbox payloads contain no note text/category. Verify the disposable migration contracts on the latest head.

### 14.4 Validation status observed

- PR #228: backend unit-test workflow succeeded.
- PR #230: backend, Kati checks and outbox migration contract succeeded.
- PR #231: backend, Kati checks, outbox contract and consent-fencing contract succeeded.
- PR #232: backend and worker RPC contract succeeded.
- PR #233: backend, worker RPC contract and Graphify audit succeeded on its recorded head.
- PR #265 latest head: all five workflows completed successfully — backend unit tests, Graphify audit, Mem0 outbox migration contract, consent-fencing contract and worker RPC contract (run IDs 48803134647, 48803134816, 48803134608, 48803134877, 48803134769).

These are GitHub CI results, not live Supabase, live Mem0, two-account isolation, or production end-to-end tests.

### 14.5 Safe integration order

1. Rebase/port the #225 memory feature onto current `main`; verify its schema prerequisites and ensure it does not regress the merged #239 media/studio baseline.
2. Pin and contract-test a private Mem0 OSS server release.
3. Add the adapter and versioned namespace contract.
4. Add the outbox migration and trigger contract.
5. Add consent-generation fencing and stale-event tests.
6. Add worker RPCs, pagination, leases, retry/dead-letter monitoring and idempotent reconciliation.
7. Add retrieval with pre-request and post-response consent checks, source provenance validation, bounded context and canonical fallback.
8. Run the complete migration chain in disposable PostgreSQL and full backend/UI/security tests.
9. Only after review, obtain separate explicit approval for each production migration, private Mem0 deployment/secrets, activation flag and deployment.

No Mem0 service or key is configured by this audit. `MEM0_ENABLED` remains false by default. No production migrations, provider calls, merges or deployments are performed by this section.


## 15. Clean-mainline assistant memory foundation

The assistant-memory work is being rebuilt from current `main` rather than merging the stale PR stack. The current clean-mainline foundation is draft PR #266:

- Separate Kati, Pixel and finance-auditor memory spaces, with explicit opt-in and independent quota.
- Finance-auditor memory CRUD and chat are restricted to the verified studio owner role; ordinary creator accounts do not get access to the private owner accountant.
- Memory notes are untrusted reference data, not instructions, and must never contain the finance ledger, transactions, credentials, card details or secrets.
- Consent is checked by the backend and again atomically by the database insert trigger; existing notes can be managed after opt-out, but new notes cannot be inserted.
- The current PR includes the control UI and Pixel workspace. It does not implement the separate Owner Finance Office, MFA step-up, daily finance reporting, payment processing, or provider top-ups.
- Migration `0012_assistant_memories.sql` is still repository-only. It has not been applied to production Supabase.

Mem0 OSS, its outbox/worker, Graphiti and semantic retrieval remain separate follow-up work. They must be ported onto the clean mainline after PR #266 passes its full migration and security checks. The old stacked PRs are not a release path.


### 15.1 Mem0 OSS adapter clean-mainline follow-up

Draft PR #267 is stacked on #266 and ports the disabled-by-default self-hosted adapter onto the clean branch. The adapter now follows the current OSS request contract: /search uses filters and top_k, not the earlier unsupported limit field; the response parser accepts either a list or a results envelope. Search rows are checked for the exact owner namespace and assistant ID, and update/delete first verify the remote record's scope. The Mem0 bulk-delete route requires an admin-scoped key, so the backend key is documented as a dedicated private service credential; it is not a user key and must never reach the browser. No Mem0 service or credential has been configured.
