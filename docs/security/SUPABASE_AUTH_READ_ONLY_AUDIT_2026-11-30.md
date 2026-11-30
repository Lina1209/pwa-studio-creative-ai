# Supabase Auth and security read-only audit

Date: 2026-11-30  
Project: PWA Studio — `kpfhliahuhdwskldilrl`  
Region: `eu-central-1` (Frankfurt)  
Project status at inspection: `ACTIVE_HEALTHY`

## Scope and method

Read-only inspection only. Queried the connected Supabase project list, project metadata, Supabase Security Advisor, PostgreSQL catalog metadata/function definitions, and trigger registrations. No settings, users, sessions, database objects, grants, policies, secrets, or production data were changed.

The connected Supabase tools do not expose the project's live Auth configuration endpoint (Management API `GET /v1/projects/{ref}/config/auth`). Therefore current dashboard values for rate limits, CAPTCHA, email confirmation, password policy, MFA verification policy, OTP expiry, and session limits could not be verified from this connector. Do not infer that any of these are enabled or disabled unless a live setting or advisor finding explicitly says so.

## Confirmed findings

### A. Leaked-password protection is disabled — actionable

Supabase Security Advisor returned `auth_leaked_password_protection` as WARN, observed 2026-11-30. The finding states that Auth is not checking new passwords against the HaveIBeenPwned Pwned Passwords dataset.

Supabase documentation says this protection is available on Pro plan and above. The project's plan/feature entitlement must be checked before planning activation; do not assume it can be enabled on the current plan.

Recommendation:
1. Check current plan entitlement and the dashboard password-security setting.
2. If available, enable leaked-password protection after confirming the signup/password-change UX.
3. If unavailable on the current plan, retain a strong minimum password length and complexity policy, and record the plan limitation. Do not purchase an upgrade automatically.

Official guide: https://supabase.com/docs/guides/auth/password-security

### B. Auth rate limits exist at the Supabase Auth boundary, but live project values are unknown

Supabase documents configurable rate limits in Authentication → Rate Limits and describes token-bucket behavior. Published defaults include IP-based signup/signin/recovery request limits and separate per-user cooldowns for OTP, signup confirmation and password reset. The documented email sender default is 2 emails/hour with the built-in provider; custom SMTP changes that capacity.

This audit did not retrieve the project's actual configured values. Do not label the defaults as the live PWA Studio settings.

Recommendation: inspect Authentication → Rate Limits and compare every displayed value with the current official docs. Preserve reasonable capacity for legitimate users behind mobile carrier NAT; avoid overly aggressive IP-only limits.

Official guide: https://supabase.com/docs/guides/auth/rate-limits

### C. CAPTCHA is supported, but current enablement is unverified

Supabase supports hCaptcha and Cloudflare Turnstile for sign-in, sign-up and password-reset forms. Enabling it requires a provider secret in Supabase and a corresponding client-side challenge/token in the frontend. Turning on the dashboard toggle alone without a compatible frontend flow can break sign-in/sign-up.

No live CAPTCHA setting was available through the connected read-only project tools, and no CAPTCHA activation is claimed.

Recommendation: inspect Authentication → Bot and Abuse Protection. Before enabling, verify the frontend has a challenge component and passes the CAPTCHA token to the Auth SDK for the relevant operations. If no integration exists, implement and test the frontend first.

Official guide: https://supabase.com/docs/guides/auth/auth-captcha

### D. MFA and session controls require a product-aware rollout

Supabase supports TOTP and phone factors for project users. Adding enrollment UI alone does not enforce MFA: server-side/database access rules must check the assurance level (AAL) for protected actions.

Supabase documents session lifetime, inactivity timeout and single-session controls as Pro-plan-and-up features. Current live values and plan entitlement were not exposed by the connector.

Recommendation:
- Consider optional TOTP enrollment first, with recovery and lost-device handling.
- Enforce AAL2 only for sensitive operations after backend/frontend flow and recovery are tested.
- Do not force one-session-only or short session timeouts globally without a UX decision; these can unexpectedly sign users out across devices.
- Do not change settings during this audit.

Official guides:
- https://supabase.com/docs/guides/auth/auth-mfa
- https://supabase.com/docs/guides/auth/sessions

## Additional Security Advisor findings (not Auth configuration)

The Security Advisor also returned:

1. Four RLS-enabled tables with no policies: `public.admin_audit_log`, `public.ai_usage`, `public.kati_realtime_voice_usage`, `public.user_suspensions`. These may be intentionally service-role-only. Do not add broad policies merely to silence the advisor; verify grants and backend access paths first.
2. `public.handle_new_user()` and `public.rls_auto_enable()` were flagged because their SECURITY DEFINER functions have broad EXECUTE grants. Read-only catalog inspection confirmed:
   - `handle_new_user()` is registered as an AFTER INSERT trigger on `auth.users`.
   - `rls_auto_enable()` is registered as the `ddl_command_end` event trigger named `ensure_rls`.
   - Both functions return trigger/event_trigger, respectively; they are not ordinary user-callable business RPC functions. The generic advisor warning should be reviewed in that trigger context. Do not blindly revoke grants or rewrite these functions without a tested migration.
3. `public.is_admin()` is SECURITY DEFINER and executable by authenticated users, but its inspected definition only checks whether `auth.uid()` maps to a profile with role `admin`. This appears consistent with its intended role-check use; still verify callers and keep admin decisions server-side.

These are findings for a separate database-security review, not proof of account compromise.

## What could not be verified from connected tooling

The following live Auth settings remain unknown until checked in the Supabase Dashboard or via an authorized read-only Management API session:
- CAPTCHA enabled/disabled and provider;
- actual Auth rate-limit values;
- email confirmation requirement;
- OTP expiry and length;
- password minimum length/character requirements;
- leaked-password protection live toggle (the advisor confirms disabled);
- MFA enrollment/verification policy;
- JWT expiry, maximum session lifetime, inactivity timeout, single-session policy;
- custom SMTP status and sender configuration.

Do not ask the user to paste Management API access tokens, service-role keys, CAPTCHA secrets, OTPs, passwords, or recovery codes into chat.

## Exact dashboard review path

Open the PWA Studio project in Supabase Dashboard, then inspect without saving changes:

1. Authentication → Sign In / Providers: email confirmation and enabled sign-in methods.
2. Authentication → Bot and Abuse Protection: CAPTCHA toggle/provider.
3. Authentication → Rate Limits: every configured bucket.
4. Authentication → Password Security: minimum length, complexity, leaked-password protection.
5. Authentication → Sessions: JWT expiry and session controls.
6. Authentication → Multi-Factor Authentication: allowed factors and verification requirements.
7. Project Settings → Auth / SMTP (label may vary): email provider and delivery settings.

If the current settings are not visible to the connected tools, the user can share screenshots with secret values hidden. Screenshots must not contain API keys, passwords, SMTP credentials, recovery codes, or CAPTCHA secret keys.

## Release and safety status

- No Supabase Auth settings changed.
- No SQL, migration, grant, policy, or trigger changed.
- No user sessions were revoked.
- No password reset, email, OTP, or CAPTCHA challenge was sent.
- No Render, GitHub production branch, billing, or paid resource changed.
- CAPTCHA, MFA and leaked-password protection are not claimed active.
