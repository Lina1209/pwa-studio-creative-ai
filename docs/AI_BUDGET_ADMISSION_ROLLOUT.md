# AI budget admission rollout

Status: implementation prepared for review; **not deployed and not applied to Supabase**.

## What the change does

- Reserves a fixed per-request USD allowance before calling the AI provider.
- Uses PostgreSQL advisory transaction locks so simultaneous requests cannot all pass the same daily-budget check.
- Enforces per-user daily spend, global daily spend, and per-user in-flight request limits.
- Settles the reservation using trusted provider cost metadata. If the provider omits cost metadata, the full reservation is charged conservatively.
- Releases a reservation only for a known pre-provider configuration failure.
- Retains the reservation when a provider call has an ambiguous outcome or settlement fails, so a potentially billed request is not silently treated as free; an operator must reconcile it.
- Bounds total user/history input to 32,000 characters and provider output to 2,048 tokens.

Initial configurable defaults are $0.05 reserved per request, $0.50 per user/day, $5.00 platform-wide/day, and 2 concurrent requests per user. These are conservative starting controls, not final pricing. Tune them after observing real DeepSeek costs and expected traffic.

## Required rollout order

1. Review supabase/migrations/20261129000300_ai_budget_admission.sql against the live Supabase project and its migration ledger. Do not assume the repository migration history matches production.
2. Confirm the configured server-side Supabase key type. The shared header helper supports legacy JWT service_role and opaque sb_secret_* keys.
3. Apply the timestamped AI budget migration in a controlled maintenance window only after reviewing its SQL and confirming the functions, table, indexes, RLS, grants, and service-role RPC access.
4. Verify with a non-production account that reserve, reject, settle, and release work; run simultaneous reservation tests for one user and across multiple users.
5. Deploy backend code only after the RPC migration is verified. The backend defaults to fail-closed budget enforcement; if the migration is absent or unavailable, AI requests return 503 rather than bypassing the budget gate.
6. Verify /api/health, a successful AI request, a provider failure/release, a denied daily budget, and the reservation ledger. Confirm no key or prompt is logged.
7. Reconcile old reserved rows after process crashes and ambiguous provider errors. Do not automatically release them until an operator confirms whether the provider request was actually billed. Known preflight configuration failures are released automatically because the provider call was never started.

## Important limitations

- The SQL and backend integration have not been executed against the live Supabase project. No migration has been applied.
- Daily limits are evaluated on UTC calendar days.
- The fixed reservation is a conservative admission amount, not a mathematically exact token-price estimate. A provider charge may exceed the reservation; settlement records the actual cost so subsequent admissions account for it. Keep the output-token and input-character caps in place and monitor actual DeepSeek costs.
- This first version protects only the existing /api/chat and /api/prompts provider routes. Future image/video/audio generation endpoints must use the same admission contract before being opened.
- ai_usage remains best-effort telemetry; the reservation table is the admission ledger and must not be treated as a replacement for reconciliation or provider invoices.

## No production action taken

This branch changes source and adds a migration file only. It does not change Render environment variables, rotate secrets, run SQL, merge a PR, or trigger a production deployment.
