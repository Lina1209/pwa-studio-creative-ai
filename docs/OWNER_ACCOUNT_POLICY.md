# Owner account policy — global exemption from user and guest restrictions

Status: **approved product and authorization rule; implementation must be enforced server-side**  
Scope: the configured PWA Studio owner account only.

## Canonical rule

The verified owner account is not subject to the same customer/guest restrictions, internal credit charges, or user-tier feature gates as ordinary registered users and guests. Owner privileges are a separate authorization class, not a higher customer subscription tier.

This rule applies across the entire product: all AI models, assistants, tools, modules, and generation modalities, including text/chat, image, video, voice, speech, audio, music, and future AI capabilities.

## Owner identity and authorization

- Grant owner treatment only when the authenticated user ID exactly matches the canonical UUID configured in the backend owner setting (`OWNER_USER_ID` / canonical owner setting).
- Derive identity from the verified server-side authentication context. Never trust email, display name, role text supplied by the client, frontend flags, request parameters, or a user-provided UUID.
- If owner configuration is absent, malformed, non-canonical, or does not match the authenticated UUID, fail closed: apply ordinary user rules.
- Never grant owner privileges to guests or another account.

## What is exempt for the owner

- Internal PWA Studio customer credits: no reservation, deduction, settlement, or insufficient-credit blocking for owner AI operations.
- Customer subscription/tier checks and guest restrictions that exist solely to limit ordinary customer access.
- Owner use of product features and AI modalities must not be blocked by customer credit balance or customer subscription status.

## What is NOT exempt

Owner exemption does not waive:
- External AI provider tariffs, actual provider costs, model pricing, token/usage estimation, or provider-spend reservation and settlement/reconciliation.
- Provider budgets, hard spending limits, financial gates, kill switches, quotas, rate limits, concurrency controls, or fail-closed behavior.
- Authentication, authorization, account security, safety policies, content restrictions, validation, abuse prevention, or operational safeguards.
- Explicitly configured service availability restrictions or a provider's own account/API limits.

If provider spend cannot be safely estimated/reserved, the provider budget is exhausted, a required financial gate is closed, or the provider rejects the request, stop before or safely reconcile the operation. Never bypass a provider tariff, fabricate spend, silently incur charges, or auto-top-up.

## Other users and guests

- Registered non-owner users continue to follow their applicable subscription, internal credit, quota, and feature-access rules.
- Guests continue to follow guest restrictions and must not inherit owner privileges.
- The owner exemption must not change balances, credit lots, plans, budgets, or limits for any other account.

## Engineering requirements

1. Enforce the rule in shared backend admission/financial services, not only in UI code. Every current and future modality must use the same owner-policy decision.
2. Audit every internal credit reservation, balance sufficiency check, paid-operation gate, and frontend preflight that could block an owner operation.
3. UI may display owner status, but it is never an authorization source. A stale or low customer credit balance must not disable owner actions.
4. Keep provider-spend reservation and financial controls mandatory for paid external providers. Local/self-hosted models may follow their own verified cost and safety policy.
5. Preserve atomicity, idempotency, settlement, failure handling, and reconciliation. Do not create credit ledger entries for owner operations that are explicitly exempt.
6. Add tests for owner and non-owner behavior across text, image, video, voice/audio/music, plus provider-reservation failures and closed financial gates.
7. Record any uncovered modality or incomplete implementation as a blocker. Documentation alone does not mean the feature is implemented or production-verified.

## Implementation status — 2026-12-30

- Hosted text/chat owner credit exemption was implemented in the shared text admission path; external provider-spend reservation and financial controls remain mandatory.
- Image-generation owner exemption is being implemented on branch `fix/owner-image-credit-exemption`: canonical server-side owner UUID check, owner-safe estimate/preflight, no internal credit reservation or settlement, and mandatory Gemini provider-spend reservation/settlement. Migration `0053_owner_creative_credit_exemption.sql` and isolated-database assertions are included for CI review.
- The image change is not yet merged, applied to production Supabase, or deployed to Render. It must pass backend, browser, and full migration-chain CI first.
- Video, voice, speech, audio, music, and other creative routes remain under audit; do not claim global runtime enforcement until each is implemented and tested.

## Change control

This policy does not authorize changing provider budgets, tariffs, API keys, balances, payment settings, auto-top-up, or production database schema. Such changes require separate explicit approval. AL remains disabled pending its separate security audit.

## Acceptance criteria

The policy is complete only when a verified owner can use every supported AI modality without internal customer-credit or customer-tier blocking, while provider spend and all security/financial gates remain enforced; non-owner and guest behavior remains unchanged; and automated plus live integration checks pass.
