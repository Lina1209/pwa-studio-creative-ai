# PWA Studio — provider integration, unified audit and staged launch plan

**Status:** preparation plan; no provider credentials, paid calls, production schema, balances, or deployments changed.  
**Baseline:** `integration/canonical-studio-assembly`, reviewed 2026-12-03.  
**Related records:** `AI_ADMISSION_AND_GENERATION_BILLING_AUDIT_2026-12-03.md`, `AI_PROVIDER_COST_SETTLEMENT_AND_RECOVERY_DESIGN_2026-12-03.md`, `GENERATION_JOBS_LIFECYCLE.md`.

## 1. Executive launch position

PWA Studio is not ready for a public paid launch. The repository has useful foundations and several working account/community flows, but a unified generation, provider, storage, billing and recovery path is not yet present.

Keep the existing production service and canonical Supabase project unchanged while preparation continues. Keep paid generation, customer credit debits, checkout, automated refunds, provider spend expansion, and the AI admission enforcement flag disabled until the release gates in this document are met.

## 2. Provider integration inventory

The provider registry must be capability-driven, not a list of API keys. Each adapter must declare supported modalities, model identifiers, regions, input/output limits, synchronous or asynchronous behavior, cancellation support, usage reporting, idempotency support, status reconciliation, output retrieval, and pricing-source/version.

| Provider / integration | Evidence currently available | Intended role | Missing before launch |
|---|---|---|---|
| DeepSeek | Existing text AI service and usage/cost telemetry are present; provider usage rows have been observed | Text assistant and text-based prompt help | Verify current model/rate card; normalize cached-input usage; connect usage to durable admission/settlement; benchmark real workloads |
| OpenAI Realtime | Experimental Kati branch has WebRTC session route; logs previously showed 200 capabilities and 401 unauthenticated session/chat attempts | Optional live speech interaction for Kati | Authenticated Android microphone test; verify enabled capability payload; select approved Russian voice; provider usage/cost limits; TTS fallback and transcript persistence |
| HeyGen | User connected the ChatGPT HeyGen plugin on Free plan; this is not proof of a backend PWA Studio integration | Avatar/video provider candidate | Verify backend API availability, free-tier limits, terms, pricing, async job/status/output APIs, secret handling and test budget |
| Image generation | No production-ready unified adapter verified in canonical route path | Image studio | Select provider(s), verify current pricing and usage units, implement adapter and output ingestion |
| Video generation | No production-ready unified adapter verified in canonical route path | Mini Cinema and marketing/social videos | Select provider(s), verify duration/resolution pricing, async status/cancel, output retention and cost caps |
| Speech / TTS / STT | Kati experimental speech route returns 503; no server TTS adapter verified | Voice and music studio; Kati voice | Select providers and Russian voices; separate STT/TTS usage; consent, transcript, deletion and fallback tests |
| Music generation | No production-ready adapter verified in canonical route path | Music and soundtrack studio | Provider selection, licensing/rights review, pricing, job lifecycle and output metadata |
| 2D/3D generation | No production-ready adapter verified in canonical route path | Character and asset creation | Provider selection, file validation, formats, storage and pricing |

**Important:** ChatGPT-connected plugins are not automatically available to the PWA Studio backend. A provider is not considered integrated until its server-side adapter, credentials, contracts, quotas, error handling and output persistence are implemented and tested in the repository.

## 3. Canonical architecture to converge on

All modalities must use one durable generation lifecycle, with modality-specific provider adapters:

1. **Capability registry** — only expose provider/model combinations that are configured, tested, region-eligible and currently enabled.
2. **Quote service** — validate input and return an expiring quote with immutable pricing version, estimated provider cost, user credit amount, limits and uncertainty.
3. **Admission transaction** — bind owner + idempotency key + canonical request fingerprint; atomically reserve customer credits, provider exposure budget and concurrency capacity; persist job and outbox event.
4. **Worker and provider adapter** — submit only after transaction commit; store provider request ID; use provider idempotency where supported; never expose credentials to clients.
5. **Progress and collection** — normalize status, validate file signature/MIME/size, fetch output server-side and store to private storage.
6. **Settlement** — record actual provider-reported usage, immutable rate snapshot, actual cost and studio-credit debit; release unused hold exactly once.
7. **Reconciliation** — recover expired leases with fencing, query provider status, handle ambiguous outcomes as unknown/reconciliation-required, and prevent duplicate submits or stale settlements.
8. **Audit and notifications** — append-only state/accounting events, safe operator actions, and user notifications that cannot roll back a completed job.

Provider cost, customer credits, platform fees, creator revenue and taxes remain separate ledger dimensions. Never use text-token counts as a universal measure for image, audio, video or 3D work.

## 4. Required adapter contract

Every adapter must implement (or explicitly declare unsupported):

- `capabilities()`: safe public capability metadata, no secrets or account identifiers;
- `quote(request, pricing_snapshot)`: modality-specific unit estimate and hard limits;
- `submit(request, provider_idempotency_key)`: provider job/reference and normalized initial state;
- `get_status(provider_job_id)`: authoritative status and usage evidence where available;
- `cancel(provider_job_id)`: explicit supported/unsupported/accepted/confirmed result;
- `collect(provider_job_id)`: output bytes or a short-lived private retrieval reference;
- `normalize_usage(response)`: typed billable units, source and confidence;
- `classify_error(error)`: retryable, permanent, rate-limited, ambiguous, or policy-blocked.

Adapters must be isolated by provider and modality. Do not create a generic “tokens” field for all usage. Do not treat an HTTP timeout as proof that provider work did not start.

## 5. Unified security and privacy requirements

- All provider secrets stay server-side in the deployment secret store; never return them in capability responses, logs, client bundles or admin UI.
- Authenticate every job operation and enforce owner/project/asset authorization server-side.
- Keep `studio-media` private and owner-folder scoped. Keep `studio-exports` server-only unless a separately reviewed access design is approved.
- Validate downloaded output by signature as well as MIME, size and allowed format; do not trust provider URLs or filenames.
- Apply per-user, per-IP and studio-wide rate limits, concurrency caps, provider spend caps and abuse controls.
- Never allow a client to set owner ID, provider price, model cost, wallet balance, credit amount, role or settlement result.
- Audit state changes and finance operations without recording JWTs, API keys, raw authorization headers or unnecessary personal data.
- Require explicit user consent before microphone capture; stop media tracks on stop, navigation and page hide; offer a visible recording/session state.
- Keep moderation, owner-protection and block/suspension enforcement ahead of any paid provider call.

## 6. Test ladder before any provider is enabled

### A. Offline contract tests
- canonical request fingerprint stability and change sensitivity;
- same idempotency key + same payload replays; changed payload rejects;
- quote ownership, expiry, currency, price-version and unit validation;
- integer-only money math and documented rounding;
- valid/invalid job state transitions;
- duplicate and conflicting settlement;
- unknown provider outcome retains hold;
- overrun policy and provider-reported usage normalization.

### B. Disposable PostgreSQL concurrency tests
- concurrent quota/budget reservation;
- owner isolation and duplicate key races;
- transaction rollback at every write boundary;
- outbox uniqueness and worker claiming;
- lease expiry, heartbeat and fencing;
- stale worker cannot settle after lease takeover;
- recovery after process restart;
- idempotent settlement and ledger reconciliation.

These tests must use disposable fixtures only. They do not certify the live Supabase project.

### C. Isolated provider sandbox tests
For each provider, with explicit small test budget:
- valid request, invalid request, rate limit, timeout before submit and timeout after submit;
- duplicate submit and provider idempotency behavior;
- provider status polling and cancellation;
- output collection, file validation and private storage;
- actual usage reconciliation and pricing snapshot;
- provider outage and retry/backoff;
- secrets absent from browser, logs and error responses.

### D. Authenticated staging acceptance
- owner and creator roles, two-user isolation, guest restrictions;
- project/character/media ownership and unauthorized asset access;
- Kati microphone consent, STT, assistant response, Russian TTS, stop/navigation cleanup and transcript behavior;
- mobile Android Chrome and desktop browsers;
- moderation, abuse limits and owner protection;
- recovery worker and operator review queue.

## 7. Unified release gates

A launch gate is passed only with evidence linked to a commit and a named environment.

| Gate | Required evidence | Current state |
|---|---|---|
| Repository and migration baseline | Reconciled canonical schema/migration provenance; no blind replay | Open |
| Auth and authorization | Production owner/creator smoke test with ordinary user JWT; no service-role token in client | Runbook prepared; live smoke test pending |
| Provider adapters | Contract + sandbox tests for every enabled modality | Open |
| Durable jobs | Persistent queue, outbox, worker lease/fencing and recovery | Design only |
| Customer wallet/ledger | Atomic holds, immutable entries, replay safety and reconciliation | Not implemented/verified |
| Pricing | Current official provider rates, effective dates and workload benchmarks | Open |
| Storage and delivery | Private storage, output validation, ownership and retention tests | Partial baseline; generation ingestion open |
| Abuse and moderation | Rate-limit, bot/spam, owner protection and abuse regression tests | Partial; end-to-end release evidence open |
| Kati voice | Authenticated mic/STT/assistant/TTS test with approved Russian voice and cost ceiling | Not verified end-to-end |
| CI | All required checks green on exact release commit | Latest integration doc commit checks pending |
| Rollback | Feature flags, worker pause, provider disable, reconciliation and operator runbook | Open |
| Owner approval | Explicit approval for migrations, secrets, paid tests, enabling flags and deployment | Required |

## 8. Safe implementation order

1. Finish source-level audit and document all current routes, tables, policies and provider call sites.
2. Build offline pricing, usage-normalization, fingerprint and settlement contracts with unit tests.
3. Extend disposable PG17 fixtures for outbox, worker leases, fencing, unknown outcomes, recovery and overrun.
4. Prepare provider adapter interfaces and fake adapters; no live provider calls.
5. Reconcile canonical Supabase migration history before proposing any production migration.
6. Implement frontend request IDs only alongside a reviewed backend contract; preserve IDs across retries.
7. Implement one provider + one low-risk modality in isolated staging, behind a disabled flag and strict spend ceiling.
8. Complete owner/creator acceptance, mobile tests and recovery drills.
9. Review evidence and obtain explicit approval before any production schema change, secret configuration, paid provider call, feature enablement or deployment.
10. Expand modality-by-modality; do not turn on all providers at once.

## 9. Explicit no-go conditions

Do not launch paid customer generation if any of these is true:
- no durable reservation/settlement adapter;
- no same-key/different-payload protection;
- no outbox or recoverable worker lifecycle;
- no reconciliation for timeout after provider submission;
- no immutable provider price snapshot or actual usage evidence;
- no verified owner/creator authorization;
- no private output ingestion and ownership test;
- no kill switch, budget cap or rollback runbook;
- unresolved migration provenance;
- any required CI check is failing or missing;
- any provider capability is inferred from a connected ChatGPT plugin rather than verified backend integration.

## 10. Definition of “ready to launch”

The first launch should be a limited, monitored beta, not an all-provider switch. Enable one low-risk task at a time, start with a strict per-user and studio-wide budget, keep customer-facing prices transparent, and pause automatically when accounting or reconciliation becomes uncertain.

This plan does not claim an 80% token-cost reduction or a fixed subscription-to-generation equivalence. Those claims require repeatable workload benchmarks against verified provider rate cards and actual cached-token behavior.
