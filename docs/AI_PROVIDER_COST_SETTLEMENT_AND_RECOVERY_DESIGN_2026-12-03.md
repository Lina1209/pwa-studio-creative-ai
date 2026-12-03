# AI provider-cost settlement and abandoned-reservation recovery design

Status: design-only proposal. No production schema, Supabase function, provider integration, or deployment is changed by this document.

## 1. Current verified boundary

- PR #101 introduces a provider-independent admission contract and a fail-closed route gate. Its default adapter is deliberately unavailable; enforcement defaults off.
- PR #102 proves a synthetic PostgreSQL 17 reservation/replay/settlement lifecycle under concurrent requests.
- Neither PR supplies a production Supabase adapter, a canonical migration, provider price data, a scheduler, or recovery for reservations left open after a timeout or process crash.
- The production migration baseline is unresolved. The synthetic fixture must never be applied to the live Supabase project.

## 2. Required accounting model

Do not treat one request as one universal quota unit. Store separate dimensions:

| Dimension | Examples | Accounting rule |
| --- | --- | --- |
| Provider identity | deepseek, openai, anthropic, image/video vendor | Stable provider key, never an API secret |
| Model / version | exact provider model identifier | Capture at request time; do not infer later from current settings |
| Modality | text, image, audio, speech, video, 3D | Separate policy and price dimensions |
| Input usage | input tokens, cached input tokens, image input units, audio seconds | Record provider-reported values where available |
| Output usage | output tokens, generated images, audio/video seconds | Record provider-reported values where available |
| Money | integer micro-units in a defined currency | Avoid floating-point arithmetic |
| Internal credits | integer studio credits | Apply a versioned conversion policy, separate from provider cost |

Every usage record must preserve the pricing-policy version and the provider/model identity used for its estimate. Price tables must be effective-dated. Never silently reprice historical usage when a provider changes rates.

## 3. Reservation → provider → settlement state machine

Recommended states:

1. `created`: validated request metadata exists; no provider call is allowed.
2. `reserved`: atomic quota and estimated-cost reservation committed; provider call may begin.
3. `settling`: provider outcome is known and settlement is being committed.
4. `settled`: actual usage and cost are immutable; unused reservation has been released.
5. `failed_no_charge`: provider definitively did not execute; reservation released.
6. `unknown_outcome`: timeout/crash means provider execution cannot be determined; reservation remains protected pending reconciliation.
7. `reconciled`: an operator or provider reconciliation established the final outcome.

Transitions must be conditional compare-and-set operations. Duplicate settlement with the same provider usage payload is idempotent; a conflicting replay must fail and raise an audit signal.

### Important unknown-outcome rule

A timeout is not proof that the provider did no work. Do not automatically release the full reservation merely because a worker lease expired. First query the provider using its request/job ID or idempotency key where supported. If the provider cannot establish the outcome, retain a bounded pending liability and surface it for reconciliation rather than granting the same quota twice.

## 4. Abandoned reservation recovery

Each reservation should include:
- `created_at`, `lease_expires_at`, and `last_heartbeat_at`;
- a monotonically increasing lease/fencing generation;
- a non-secret provider request/job reference when available;
- a bounded retry count and next reconciliation time;
- terminal state and settlement event reference.

Recovery worker behavior:
1. Claim expired candidates with `FOR UPDATE SKIP LOCKED` and increment the fencing generation.
2. Verify the reservation is still in a recoverable state and that no newer worker owns it.
3. Check provider status using provider-specific reconciliation adapters; never expose API credentials to clients.
4. If confirmed not executed, atomically release the reservation and mark `failed_no_charge`.
5. If completed, settle from authoritative provider usage.
6. If still running, renew the lease and retry with backoff.
7. If outcome remains unknown after the policy deadline, mark for operator review; do not silently refund or charge an estimate as actual usage.

A stale worker must be unable to settle after a newer fencing generation has taken ownership. All state changes and quota-counter changes must occur in one database transaction.

## 5. Cost estimation and settlement rules

- Estimate the maximum plausible request cost before provider invocation using a versioned pricing snapshot and explicit request limits.
- Reserve both user-facing credits and any provider-cost budget that has a hard cap.
- Use integer arithmetic (for example, micro-USD) and documented rounding rules.
- For text, distinguish input, cached input, and output tokens when the provider reports them.
- For image/audio/video, use the provider's billable unit (images, seconds, resolution/tier, characters, or other documented unit); do not convert these into token counts by guesswork.
- On success, settle against provider-reported usage. On providers without usage reporting, use a conservative, documented metering rule and label the result as estimated.
- If actual usage exceeds the reservation, record the overrun and apply a defined policy: bounded emergency overrun allowance, suspend further paid work pending reconciliation, or provider-specific hard output caps. Never discard the actual cost to make counters balance.
- Keep provider cost, studio credit debit, taxes/fees, and creator revenue share as separate ledger entries.

## 6. Minimum persistence invariants

Before a real adapter is approved, disposable database tests must prove:
- one active reservation per subject + idempotency key;
- same-key/same-payload replay returns the same reservation;
- same-key/different-payload replay is rejected;
- concurrent reservations cannot exceed any applicable quota or budget;
- settlement releases only the unused reservation and books actual usage once;
- settlement replay is idempotent; conflicting replay is rejected;
- expired lease recovery is safe under concurrent workers;
- fencing prevents a stale worker from settling;
- provider timeout enters `unknown_outcome`, not automatic refund;
- provider usage greater than estimate follows the explicit overrun policy;
- ledger totals reconcile to reservation, actual usage, and credit movements.

## 7. Operational controls

- Server-side feature flag remains off until a production adapter and client idempotency support are reviewed.
- Recovery worker needs a kill switch, bounded batch size, retry backoff, metrics, and alerts for oldest pending reservation, unknown outcomes, settlement failures, and budget overruns.
- Audit records must contain request/reservation IDs and state transitions, not API keys, JWTs, raw lease secrets, or unnecessary personal data.
- Operator actions require authorization, reason codes, and immutable audit events.
- Add a dry-run mode that reports candidates and proposed actions without changing balances.

## 8. Safe implementation sequence

1. Reconcile the live schema and migration provenance; do not replay historical migration files blindly.
2. Agree provider-specific pricing sources and the studio-credit conversion policy. Populate rates only from verified current provider documentation.
3. Implement pure Python pricing/usage normalization contracts with unit tests and integer arithmetic.
4. Extend the disposable PostgreSQL 17 fixture with lease, fencing, unknown-outcome, recovery, and overrun cases.
5. Implement a Supabase adapter only after the canonical schema, grants, RLS, and transaction boundary are reviewed.
6. Wire one low-risk text route behind a disabled server-side flag and stable client idempotency key.
7. Run authenticated owner/creator smoke tests and provider sandbox tests with explicit budget limits.
8. Enable gradually only after approval; monitor and retain a kill switch.

## 9. Explicit non-goals

This design does not claim an 80% token-cost reduction or any fixed dollar-to-usage equivalence. Those claims require workload benchmarks and verified provider pricing. It does not authorize production SQL, migrations, provider calls, credits, or deployment.
