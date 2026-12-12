# PWA Studio — Owner Cabinet, Work Area & Finance Office Architecture

**Status:** architecture and implementation contract; partial implementation in PR #275 draft branch (not merged or deployed).
**Baseline inspected:** `main` at `5c9348d5ab0835dff066a36811143863682db432`.
**Scope:** owner experience comparable in completeness to a subscriber's personal workspace, a distinct owner work area, a separate private accounting office, and the owner-only AI Accountant.

This document does not enable finance APIs, apply database migrations, configure MFA, schedule jobs, enable payments, provision provider credentials, deploy services, or change production.

## 1. Product shape: one identity, three workspaces

The owner should not have to use an inferior or unrelated admin screen. The owner account is a first-class PWA Studio workspace with the same basic comfort and self-service capabilities as a subscriber account, plus owner-only operational tools.

The product has three clearly separated layers:

1. **My account (shared account experience):** profile, avatar, personal projects, characters, media, voices, notifications, community identity, security and sign-out. Owner keeps these capabilities exactly as a subscriber/creator does.
2. **Owner work area:** studio overview, operational activity, people and roles, content moderation, product/service health, releases, alerts, usage summaries and links into specialist tools.
3. **Finance & Operations Office:** separate, private page for accounting, liabilities, provider costs, tariffs, reconciliation, financial reports and AI Accountant. This is not merely another tab in the generic admin panel.

The Owner Cabinet is not a public administrator dashboard. The owner is still a user/creator with personal assets and projects; administrative visibility must not silently expose private user content.

## 2. Current UI baseline and gap

The current `index.html` has one `Личный кабинет` view. It contains:
- profile identity and login/logout;
- tiles for films, characters and voice/materials;
- notifications, community profile/search and direct messages;
- user reporting;
- an owner-only moderation panel for reports and access restrictions.

The current account is a useful base, but it is not yet a full subscriber dashboard or an Owner Work Area. The existing owner moderation panel should be retained as a module, not mistaken for the complete owner experience.

Current backend has authenticated admin routes for moderation and finance-related controls. Finance access currently relies on the generic admin dependency in existing code. That is insufficient for the private finance office: dedicated owner-finance authorization, step-up verification and audit-before-disclosure must be implemented first.

## 3. Navigation and information architecture

### 3.1 Shared account area

Visible to the signed-in user according to entitlements:
- **Обзор аккаунта** — profile, membership state, credits/usage summary and quick actions.
- **Мои проекты** — films, scripts, scenes and saved work.
- **Мои персонажи** — character library and reusable identity assets.
- **Моя медиатека** — personal images, video, audio and exports.
- **Голос и музыка** — voice profiles, music projects and permissions.
- **Сообщество** — public creator card, followers, comments and direct messages.
- **Уведомления** — studio notices, moderation replies, quota warnings.
- **Подписка и лимиты** — current plan, renewal date, included entitlements, credit balance and usage history (only when those values are backed by canonical data).
- **Безопасность** — sessions, sign-in methods, MFA setup, privacy and data export/deletion.
- **Помощь** — guide, rules, support/report issue.

The owner receives the same personal-account modules; owner status must not remove or replace them.

### 3.2 Owner Work Area

A separate **Рабочая зона владельца** entry appears only after server-confirmed owner identity. Its overview has cards and drill-down modules:

1. **Состояние студии** — platform health, backend status, queues, provider switches, incidents and last successful checks. Never show secrets.
2. **Люди и доступ** — guests, registered users, subscribers, creators, moderators and owner; counts and account-state summaries. Personal data is minimized and role-scoped.
3. **Активность студии** — feature usage by time window, task volume, failed jobs, moderation volume and service adoption.
4. **Продукты и сервисы** — Mini Cinema, social-video/marketing studio, image/video/audio/voice, Prompt Studio, Kati Companion and Pixel Work.
5. **Сообщество и безопасность** — existing moderation panel, reports, blocks, suspensions, abuse/rate-limit signals and audit summaries.
6. **Задания и очереди** — generation jobs, worker health, retries and dead-letter counts; no private prompt or note payloads in operational lists.
7. **Релизы и техническое состояние** — deployed version, latest successful CI, health checks, migration inventory and known rollout gaps.
8. **Финансы и операционный офис** — a separate protected entry into the Finance Office; the card is navigation only, not authorization.
9. **Настройки владельца** — operational thresholds, alert preferences and owner-level preferences, separated from public product settings.

Owner Work Area must distinguish measured live state, cached state, stale state, estimates and unavailable telemetry. Every operational metric carries a source and last-updated time.

### 3.3 Separate Finance Office

Route proposal: `/owner/finance` (or a dedicated SPA view with an equivalent server-enforced route guard). It has its own header, breadcrumbs, short idle timeout and clear return path to Owner Work Area.

Sections:
- **Финансовый обзор** — daily close, cash position where verified, gross/net operating result and exceptions.
- **Деньги платформы** — payments received, fees, taxes, refunds, chargebacks and net cash.
- **Кредиты пользователей** — grants, purchased credits, reserved, consumed, expired, refunded and outstanding liability.
- **Расходы AI-провайдеров** — actual provider spend, reservations, uncertain usage, budgets, known prepaid balance/free quota and freshness.
- **Тарифы и подписки** — current plan catalog, active plans, renewals, entitlement allocation and usage.
- **Услуги и unit economics** — demand, cost per task/feature/agent, contribution margin and loss leaders.
- **Сверка** — ledger-to-provider, payment-to-credit, credit reservation-to-settlement and unmatched items.
- **Отчёты бухгалтера** — daily/weekly/monthly reports, forecasts and plan-vs-actual history.
- **Рекомендации** — prioritized suggestions with evidence, amount/currency, assumptions, confidence and approval requirement.
- **Журнал финансовой безопасности** — access, approvals, action outcomes and reconciliation events.
- **Параметры контроля** — alert thresholds and reporting schedule; changes are audited.

Initial Finance Office release is read-only. It must not pretend that payment processing, subscription automation, revenue collection or provider balance APIs exist before those integrations are implemented and verified.

## 4. Experience parity with a subscriber

The owner dashboard should use the same visual language and responsive layout as the subscriber account:
- consistent account hero, avatar, profile identity and quick actions;
- cards with clear titles, concise descriptions and status labels;
- the same notifications, accessibility, mobile behavior and theme support;
- visible plan/entitlement and credit/usage summaries;
- recent activity and links back to personal projects;
- no special desktop-only workflow; the owner can read reports and triage alerts on mobile.

Owner-only additions are progressive disclosures, not a separate confusing product. The subscriber experience is the baseline; owner capabilities extend it.

Do not show fake subscriber plan or paid status to the owner. If owner Work entitlement is granted internally, show it as **Рабочий доступ Pixel** with its actual permissions and limits, not as a paid subscription or unlimited budget.

## 5. Identity, role and authorization model

### 5.1 Separate capabilities

Use explicit server-side permissions, not frontend role strings:
- `owner.workspace.read`
- `owner.workspace.manage`
- `owner.moderation.read`
- `owner.moderation.execute`
- `owner.finance.read`
- `owner.finance.recommend`
- `owner.finance.execute`
- `owner.security.manage`

A generic `admin`, `moderator`, creator or support role does not imply `owner.finance.*`. Finance permissions are bound to the immutable configured owner Auth UUID and server policy. An email fallback is transitional only and must fail closed when ambiguous.

Pixel's Work entitlement is an agent capability, not a role and not a financial permission. It does not authorize purchases, refunds, credit grants, production deploys, secrets access or destructive operations.

### 5.2 Request enforcement

Every route independently:
1. verifies the Supabase JWT;
2. derives actor UUID from verified claims;
3. loads owner identity and required permission from server configuration/policy;
4. verifies step-up state for the requested sensitivity;
5. writes the required access audit event before returning sensitive data;
6. returns `Cache-Control: private, no-store` and bounded data.

Never trust a browser-supplied user ID, email, role, account type or permission. Hide owner navigation for non-owners for usability, but rely on server checks for security. Deny by default if identity, permission, audit store or step-up verification cannot be established.

### 5.3 Step-up authentication

- Require a recent Supabase MFA assurance level (or equivalent verified step-up) to open Finance Office.
- Require fresh step-up again for any future high-risk write.
- If MFA is not configured, allow safe owner workspace modules but keep sensitive finance access/actions disabled with a clear setup instruction.
- Short idle timeout; sign-out/session revocation invalidates the office.
- No finance snapshots in localStorage, IndexedDB, service-worker cache, public HTML, analytics or client-side error reports.

### 5.4 Financial execution kill switch

All financial mutations remain disabled by default through the server-side `OWNER_FINANCE_EXECUTION_ENABLED` setting (`owner_finance_execution_enabled`, default `false`). Read-only finance access and financial execution use separate dependencies. Enabling this flag is a separate release decision; it does not by itself satisfy the required preview, explicit confirmation, fresh MFA, idempotency, append-only audit and post-action read-back controls. Do not enable it until those controls and the production migration state have been reviewed and explicitly approved.

## 6. AI Accountant / Finance Guardian

The Accountant is a private owner-only assistant embedded inside Finance Office, not a public chat tab.

### 6.1 Responsibilities
- prepare daily, weekly and monthly reports;
- explain actual spend and credit liability;
- compare provider tariffs/models using verified official pricing and task suitability;
- forecast provider spend and exhaustion from observed burn rate;
- recommend when to replenish DeepSeek or Claude and when not to;
- compare plan renewal/upgrade/downgrade choices using measured usage;
- identify unusual cost spikes, stale balance data and reconciliation differences;
- explain unit economics by feature and agent;
- maintain plan-vs-actual and forecast-accuracy history.

### 6.2 Deterministic accounting boundary
The Accountant never calculates canonical totals by free-form language generation. Backend services compute totals, balances, liabilities, FX conversions, margins and forecasts using decimal arithmetic and versioned deterministic formulas. AI receives a bounded, redacted, timestamped snapshot and explains it in natural language.

Every report must show:
- reporting period and generated timestamp;
- source systems and source freshness;
- currency and conversion source/date where applicable;
- measured vs provider-reported vs manually entered vs estimated values;
- completeness flags and confidence;
- assumptions, forecast range and previous forecast accuracy.

If provider balance cannot be verified through an official API, display **Не подтверждён автоматически** and optionally accept an owner-entered snapshot with timestamp. Never derive prepaid balance from spend history.

### 6.3 Accountant permissions and memory
- Accountant may read only the finance snapshot API after owner authorization.
- It may draft recommendations but cannot execute purchases, top-ups, refunds, payment capture, tariff changes or credit grants.
- No payment credentials, API keys, raw secrets, card data or full transaction PII enter the model prompt.
- Mem0 is optional semantic memory for non-sensitive owner preferences and reporting conventions. Graphiti is a separate temporal graph for approved decisions, incidents and recommendation outcomes. Graphify is a static code-structure index produced by CI, not temporal memory or a live MCP server. None is a financial ledger. Never place transactions, provider balances, payment records, secrets or sensitive customer data in assistant memory.
- Accountant chat, memory and reports are all owner-only and separately audited.

## 7. Canonical accounting model

Maintain four separate domains:
1. **Platform money:** receipts, fees, taxes, refunds, chargebacks and net cash.
2. **Customer credit liability:** purchased/granted, reserved, consumed, expired, refunded and outstanding credits.
3. **Provider costs and commitments:** actual spend, reserved/uncertain exposure, prepaid balance, free quota, budgets and renewals.
4. **Operating result:** gross and net result with each cost class explicitly identified.

Existing policy confirmed by owner: 100 studio credits per $1 of actual AI provider cost. This is a cost conversion rule only; it is not retail pricing, profit margin, FX rate or tax policy. Preserve the current pricing version until a reviewed migration reconciles all legacy data. Use Decimal, explicit rounding, idempotency and reserve/settle/release semantics.

Do not create a second credit ledger, duplicate payment table or shadow subscription system. Reuse the canonical finance services and tables after verifying their schema and production migration state. Do not expose the finance office while production migrations 0028–0035 and safe-default migration 0037 remain unverified/missing.

## 8. Proposed API boundaries

All endpoints are authenticated, owner-gated, rate-limited and no-store.

### Owner workspace
- `GET /api/owner/workspace/summary`
- `GET /api/owner/workspace/activity`
- `GET /api/owner/workspace/services`
- `GET /api/owner/workspace/health`
- `GET /api/owner/workspace/queues`
- `GET /api/owner/workspace/releases`

### Finance read-only API
- `GET /api/owner/finance/summary`
- `GET /api/owner/finance/platform-money`
- `GET /api/owner/finance/credit-liabilities`
- `GET /api/owner/finance/provider-costs`
- `GET /api/owner/finance/provider-balances`
- `GET /api/owner/finance/tariffs`
- `GET /api/owner/finance/unit-economics`
- `GET /api/owner/finance/reconciliation`
- `GET /api/owner/finance/reports`
- `GET /api/owner/finance/recommendations`
- `GET /api/owner/finance/audit`
- `POST /api/owner/finance/accountant/chat` (owner-only; read-only snapshot tools)

The route names are proposals, not claims that the endpoints already exist. Future write APIs must be separately designed and require preview, explicit confirmation, fresh step-up, idempotency, append-only audit and read-back.

## 9. Data and freshness contracts

Every summary object should include:
```json
{
  "as_of": "ISO-8601 timestamp",
  "period": {"from": "ISO-8601", "to": "ISO-8601"},
  "currency": "USD",
  "source": "canonical-ledger-or-provider-api",
  "freshness": "fresh | stale | unknown",
  "completeness": "complete | partial | unavailable",
  "value_kind": "measured | provider_reported | manual | estimated",
  "confidence": 0.0
}
```

The sample is a contract illustration only; no live values are implied. Avoid null-to-zero coercion. Unknown is not zero. Forecasts must be visually and semantically distinct from actuals.

## 10. Delivery plan

### Stage 1 — Finish assistant foundation
- Port isolated Supabase memory foundation, Kati/Pixel/Finance Guardian namespaces, dormant Mem0 OSS adapter, optional Graphiti MCP adapter and Graphify index reader. Finish Mem0 outbox, consent fencing, private worker and end-to-end sync lifecycle before enabling external memory services.
- Pin and test the exact private Mem0 OSS version with synthetic data.
- Keep Mem0 disabled until separate production approvals and privacy review.

### Stage 2 — Owner identity/security foundation
- Implement immutable owner UUID resolution and dedicated permission dependencies.
- Add owner workspace read APIs and permission regression tests for owner, creator, guest and generic admin.
- Add MFA step-up, audit-before-disclosure, no-store, rate limits and fail-closed behavior.
- Keep Finance Office unavailable until production migration gaps are resolved.

### Stage 3 — Owner Work Area
- Add owner-only navigation entry and dashboard page.
- Reuse shared account/profile components and subscriber-level responsive patterns.
- Add read-only activity, service health, queues, moderation and release summaries.
- Ensure owner still sees personal projects, media, community and subscription/entitlement information.

### Stage 4 — Finance Office read-only
- Reconcile actual production migration ledger and canonical finance schema.
- Add deterministic read-only finance snapshot APIs and reconciliation contracts.
- Add Finance Office page, drill-downs, reports, provider planner and alerts.
- Run isolated database, API authorization, UI privacy, no-store and two-account tests.

### Stage 5 — AI Accountant
- Build report compiler from canonical deterministic snapshots.
- Add owner-only chat with read-only tools and redacted context.
- Add daily schedule only after a private scheduler, verified delivery preferences and report retention controls are approved.
- Track report completeness, recommendation outcomes and forecast accuracy.

### Stage 6 — separately approved actions
- Only after each action type has tested idempotent backend support, add owner-confirmed credit adjustments, refunds, tariff changes or provider top-ups.
- Require dry-run preview, fresh MFA, explicit confirmation, audit and post-action read-back.
- Never give the Accountant autonomous payment authority.

## 11. Acceptance tests

### Account parity
- Owner sees and can use the same personal workspace features as a subscriber.
- Owner's own projects/media/voices remain private and available.
- Subscriber and creator cannot see owner-only tiles or finance navigation.

### Owner work area
- Guest, creator, subscriber and generic admin direct requests receive 403/404 for owner routes.
- Browser role tampering does not grant access.
- Owner dashboard shows measured data only, with freshness and completeness.

### Finance office
- Finance data is not present in unauthenticated responses, HTML, bundles, browser storage, cache or analytics.
- Owner finance permission is separate from generic admin.
- Step-up is required; audit failure blocks disclosure.
- Every metric reconciles to canonical sources and preserves unknown/stale status.
- AI Accountant can explain but cannot execute a financial action.

### Release readiness
- Production migration inventory and schema are read-only verified before rollout.
- Isolated PostgreSQL CI is clearly distinguished from live production validation.
- Two-account tests prove owner/non-owner separation.
- No PR is merged, no production migration applied, no Render deployment and no payment/provider action without a separate explicit approval.

## 12. Known current gaps

As of the PR #275 draft branch (not merged or deployed):

Implemented in this draft:
- Immutable configured owner UUID authorization, separate from generic admin access; legacy /api/admin/me uses the same owner gate.
- Audited owner workspace summary endpoint and owner overview UI.
- Owner-only moderation API routes, with access audit before moderation service calls.
- Fresh MFA step-up for Finance Office: AAL2 plus a recent TOTP/phone AMR timestamp.
- Finance readiness endpoint; it does not disclose financial values before the release gate.
- Existing finance read endpoints are owner-MFA gated, audited before access and marked private/no-store. Financial mutation endpoints additionally require OWNER_FINANCE_EXECUTION_ENABLED=false by default.
- Bounded public-profile directory API and UI; private profiles, private bios and email addresses are excluded.
- Deterministic read-only accountant snapshot compiler for provider spend, budgets, open holds, credit liabilities and AI token telemetry. It keeps revenue, subscriptions and provider balances explicitly unverified/not connected.
- Owner-only AI Accountant briefing and chat routes, gated by OWNER_ACCOUNTANT_ENABLED=false by default, fresh MFA, audit-before-read, provider spend controls and redacted bounded context.
- Separate memory namespaces for Kati, Pixel and Finance Guardian; explicit consent, server-derived user identity and private quota foundation.
- Dormant self-hosted Mem0 OSS REST adapter, optional Graphiti MCP adapter, and a bundled compressed Graphify owner-architecture index (46 nodes / 81 relations) loaded read-only. Mem0 and Graphiti remain disabled by default.
- Kati chat reads only Kati memory when consent is enabled; Pixel chat reads only Pixel memory; Finance Guardian memory and chat require owner UUID + fresh MFA.
- Owner Finance UI includes accountant panel, recommendations, briefing status, explicit memory consent/notes and read-only chat.
- Regression tests cover access gates, memory isolation, untrusted context, deterministic totals, unknown sources, optional knowledge adapters and safe DOM output.

Still incomplete:
- Production migrations 0012 and 0028–0035/0037 have not been applied; schema-dependent financial and memory features remain dormant in production.
- Mem0 sync outbox, consent-generation fencing and a private worker are not yet merged into this PR; Mem0 is not actively synchronizing Supabase notes.
- Graphiti MCP server is not provisioned or connected; its adapter is disabled by default.
- Graphify runtime index is bundled and queryable; automatic refresh and stale-index detection remain to be added.
- Daily accountant scheduler, report delivery preferences and forecast-accuracy history.
- Full subscriber-style membership/usage dashboard and authoritative subscription/guest/creator entitlements.
- Operational metrics for activity, queues, releases, incidents and live provider health.
- Verified DeepSeek/Claude provider-balance APIs, payment gateway, subscriptions, automated renewals, revenue dashboard, payment refunds and provider top-ups.
- Live two-account authorization testing and live verification of owner audit paths.

The production finance migration gap documented in `docs/OWNER_FINANCE_OPERATIONS_OFFICE.md` remains a hard release gate. CI is isolated validation and does not prove live production state.

**Never describe proposed pages, endpoints or reports as live until implementation is merged, deployed and verified against the correct production systems.**
