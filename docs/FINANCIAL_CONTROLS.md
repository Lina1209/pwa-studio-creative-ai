# Owner financial emergency controls

Migration: `0028_studio_financial_controls.sql`

This first operational slice adds an owner-only emergency stop for external paid AI operations.

## API

- `GET /api/admin/financial-controls` — read the global and provider switches. Requires the existing owner/admin authorization.
- `PATCH /api/admin/financial-controls` — change one or both controls. Example body:

```json
{"paid_generation_enabled": false}
```

Disable one provider without changing others:

```json
{"provider_enabled": {"gemini": false}}
```

Re-enable the global switch:

```json
{"paid_generation_enabled": true}
```

Supported provider keys: `deepseek`, `openai`, `anthropic`, `gemini`. Local `ollama` is not subject to external provider spend switches.

Every change is written to `studio_financial_control_events` by a service-role-only database function. Both the global and provider switches are checked server-side before chat, prompt generation, image estimates, and image generation. If the controls table is missing or cannot be read, paid operations fail closed with HTTP 503. Existing projects and non-AI editing remain available.

## Important scope

This is an emergency kill switch, **not yet the full credit wallet or spend-budget system**. It does not yet implement daily/monthly dollar caps, cost reservations, settlement/refunds, subscriptions, payments, or owner revenue reporting. The existing `ai_usage` telemetry is not a billing ledger. Those require a separate tested implementation before paid public launch.

## Activation sequence

1. Review and merge this pull request.
2. Apply migration 0028 to the primary PWA Studio Supabase project only.
3. Deploy the backend.
4. Verify `GET /api/admin/financial-controls` with the owner account.
5. Test disabling/re-enabling a provider in a controlled test, then inspect the audit events.
