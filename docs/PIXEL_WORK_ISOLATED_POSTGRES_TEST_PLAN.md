# Pixel Work: isolated PostgreSQL 17 test plan

**Status:** test design only; no database was created or modified.  
**Parent:** `docs/PIXEL_WORK_LIVE_SCHEMA_MAPPING.md`.  
**Purpose:** define a reproducible, disposable test environment before any Pixel Work SQL or runtime implementation.

## 1. Non-negotiable environment boundary

Tests must run against a newly created ephemeral PostgreSQL 17 instance or disposable CI service container. They must never point at the live Supabase project `kpfhliahuhdwskldilrl`, the mirror project, or any production connection string.

Required safeguards:
- CI receives only an ephemeral database URL created for that job.
- No production Supabase URL, service-role key, provider key, payment secret, or production backup is available to the test process.
- No real customer data is copied. Use synthetic users, projects, and rows only.
- The test job fails closed if its database host/name does not match the explicit disposable-test allowlist.
- Destroy the database and volumes after the job, including on failure.
- No external provider calls; all provider pricing/cost inputs are deterministic local fixtures.
- No network egress is needed by the database test itself.

Do not run a test migration against any Supabase project as a shortcut.

## 2. Build a trustworthy fixture

The test fixture must be derived from the reviewed, sanitized live-schema baseline—not guessed from table names and not assembled from PR #2 alone.

Before implementation, collect and review:
- exact PostgreSQL column types, nullability, defaults, constraints, indexes, and FK definitions for referenced live tables;
- RLS enablement and policies;
- grants for `anon`, `authenticated`, and service-role execution;
- relevant auth schema/functions required to simulate Supabase JWT claims;
- the repository's migration history and deployment records, because the live migration registry was not available in the audit.

The fixture should contain only the minimum existing objects needed to prove compatibility:
- synthetic `auth.users` identities for two different owners;
- the actual minimal `public.projects` shape if optional project context is implemented;
- synthetic roles and JWT claim setup required for RLS tests;
- Pixel tables/functions only after a separate reviewed migration proposal exists.

Do not fabricate `studio_projects`, `studio_scenes`, or `studio_media` to make PR #2 migrations pass. Do not include migration 0050 or alter Kati's synchronous AI provider controls.

## 3. Test layers

### Layer A — pure policy tests (no database)

Test the application-level admission policy independently:
- allowed task-kind allowlist;
- unsupported task kind rejected;
- caller cannot select another agent identity or capability;
- oversized/invalid payload rejected;
- missing or malformed idempotency key rejected;
- unknown cost ceiling rejected;
- zero/disabled Pixel budget rejected;
- no provider call or tool execution occurs during planning/admission.

These tests must use mocked pricing and fake users. They do not prove database atomicity or RLS.

### Layer B — PostgreSQL contract tests

Use PostgreSQL 17 with the reviewed fixture. Execute transactions and RPCs using the same roles and claim settings expected in Supabase.

Test at minimum:

| ID | Scenario | Expected result |
|---|---|---|
| DB-01 | Valid owner admits an allowed task with sufficient Pixel budget | Task, reservation, ledger entry, and outbox row commit together |
| DB-02 | Owner A attempts to read Owner B's task | No row is visible |
| DB-03 | Owner A attempts to cancel/read Owner B's task by guessed UUID | Denied or indistinguishable not-found response |
| DB-04 | Client role attempts direct INSERT/UPDATE/DELETE on ledger/reservations | Denied |
| DB-05 | Authenticated role attempts to execute service-only admission RPC | Denied |
| DB-06 | Same owner repeats same idempotency key and same fingerprint | Existing task returned; no second reservation/ledger/outbox |
| DB-07 | Same owner reuses key with different fingerprint | Conflict; no additional writes |
| DB-08 | Two concurrent admissions compete for insufficient shared budget | At most one succeeds; balance never goes negative |
| DB-09 | Admission fails after reservation insert but before outbox insert | Entire transaction rolls back |
| DB-10 | Cost ceiling is missing/unknown | Rejected; no task, reservation, ledger, or outbox |
| DB-11 | Budget is zero, disabled, or below the required reserve | Rejected; no billable action |
| DB-12 | Per-task, daily, and outstanding-reservation caps would be exceeded | Rejected atomically |
| DB-13 | Caller supplies forged owner ID, agent key, price, provider, or account ID | Ignored/rejected; server-authored identity and policy prevail |
| DB-14 | Attempt to UPDATE/DELETE a committed ledger entry | Denied by grants and database invariant |
| DB-15 | Compensating ledger entry is recorded | Original ledger row remains unchanged |
| DB-16 | Cancellation races with a hypothetical worker claim | Cancellation only succeeds before claim; no double terminal transition |
| DB-17 | Repeated outbox event delivery is simulated | Consumer contract requires deduplication; first milestone has no consumer |
| DB-18 | Payload contains provider key, auth header, or secret-like field | Rejected or redacted before persistence/logging |
| DB-19 | Optional project context references a project owned by another user | Rejected; no cross-owner reference |
| DB-20 | Database transaction is retried after serialization/deadlock error | Idempotent result; no duplicate accounting |
| DB-21 | Pixel task admission executes | No writes to customer credit tables, Kati budget tables, or Kati chat data |

For DB-08, use separate database sessions synchronized at a barrier so both transactions attempt admission at the same time. Assert the invariant after both complete, not merely that one request returned an error.

For DB-09, inject a deliberate test-only failure between writes inside the transaction. The injection must not exist in production code.

### Layer C — backend integration tests

Once API code exists, test:
- JWT signature/issuer/audience/expiry validation;
- owner ID derived only from verified JWT subject;
- request JSON cannot override owner, agent, budget, provider, or pricing;
- API returns stable conflict/denial responses without leaking task existence across owners;
- cancellation is owner-scoped and pre-start only;
- telemetry failures do not corrupt durable accounting;
- no call reaches LiteLLM, DeepSeek, Gemini, or another provider during the no-execution milestone;
- existing `/api/chat` contract and Kati behavior are unchanged.

## 4. Accounting invariants

All tests must assert these invariants after each success and failure path:

1. Available Pixel budget never becomes negative.
2. Every admitted task has exactly one matching active reservation and one corresponding outbox admission event.
3. A rejected task has no reservation, ledger debit/reserve, or outbox event.
4. An idempotent replay never creates duplicate accounting entries.
5. Ledger history is append-only; correction uses a compensating entry.
6. All monetary values are integer USD micros; no floating-point arithmetic.
7. Pixel accounting cannot read, reserve, or debit customer credits.
8. Pixel accounting cannot alter Kati's synchronous AI budget or customer generation limits.
9. Unknown provider cost cannot pass admission for a future billable task.
10. In the first milestone, no provider execution is possible even if a test fixture has a positive synthetic balance.

## 5. CI execution and evidence

A future CI workflow should:
1. Start a pinned PostgreSQL 17 service container.
2. Create isolated roles/auth fixtures and apply the reviewed baseline fixture.
3. Apply only the minimal Pixel migration set proposed for review.
4. Run pure policy tests, SQL/RLS contract tests, and backend integration tests.
5. Run concurrency tests repeatedly to catch race conditions.
6. Export test logs and migration diff without secrets or personal data.
7. Destroy the database service and temporary volumes.

Evidence required before a production migration is even proposed:
- successful clean database bootstrap from scratch;
- successful complete test suite and repeatable concurrency results;
- negative cross-owner/RLS tests;
- grants review showing clients cannot mutate accounting;
- SQL review confirming no references to customer wallet or Kati budget;
- schema diff against the sanitized live baseline;
- explicit rollback/recovery plan;
- human review of the exact migration and deployment plan.

A green unit-test suite alone is not sufficient evidence for production safety.

## 6. Rollout gates

**Gate 0 — design:** current stage. Document schema and test contracts only.

**Gate 1 — local/CI prototype:** may add isolated fixture and no-provider policy tests after the baseline has been reconciled. No production connection or spend.

**Gate 2 — database implementation review:** propose minimal SQL and RPCs against the disposable PostgreSQL 17 environment. Require security and concurrency review.

**Gate 3 — owner approval:** present exact production migration diff, expected objects/policies, backup/rollback plan, and impact assessment. No implicit approval from prior “continue” messages.

**Gate 4 — separate runtime approval:** worker, provider access, funding, GitHub write capability, or deployment each require explicit approval and their own scope.

## 7. Current verification status

This file is a test plan, not a test report:
- No PostgreSQL instance was started.
- No SQL migration was applied.
- No automated tests were run by this document change.
- No provider calls, funding, production DB writes, secrets changes, merge, or deployment occurred.
- Kati's route, prompt, and provider budget remain outside scope.

The next safe engineering task is to reconstruct the sanitized PostgreSQL 17 fixture and migration baseline from repository/deployment evidence, then add pure no-cost policy tests. Do not write production migrations until that evidence is complete.
