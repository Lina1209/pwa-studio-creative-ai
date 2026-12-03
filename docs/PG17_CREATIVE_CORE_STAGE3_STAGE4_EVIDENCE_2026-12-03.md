# Creative-core PostgreSQL 17 — stages 3–4 evidence (2026-12-03)

## Verified CI contour

Latest successful run: https://github.com/Lina1209/pwa-studio-creative-ai/actions/runs/47057606425

Head commit: `977a357db290a33d2d544ee98ac15e519019fe03`

All four synthetic stages completed successfully on PostgreSQL 17:

1. Seven creative-core tables: owner isolation and RLS.
2. Twelve assistant/moderation/community/DM/Kati tables: ownership, participant visibility, private profiles, selected role grants, and RLS across all 19 tables.
3. Storage contract: both buckets private; `studio-media` owner-folder SELECT/INSERT/UPDATE/DELETE; no direct user policy for `studio-exports`; cross-owner and direct-export writes denied.
4. Trigger/quota contract: assistant message insert advances conversation `updated_at`; display-name uniqueness is case-insensitive and whitespace-normalized; Kati realtime quota admits two sessions and rejects the third under a synthetic hourly limit of two; quota RPC execution is denied to anon/authenticated and granted to service_role.

## Read-only live catalog evidence

The target Supabase project was queried read-only. Live Storage metadata:
- `studio-media`: private, 100 MiB, image/audio/video allowlist.
- `studio-exports`: private, 1 GiB, MP4/QuickTime/MP3/WAV/SRT allowlist.
- Four authenticated object policies exist only for `studio-media`; each scopes the first object path segment to `auth.uid()`.

Live public triggers:
- `assistant_messages` AFTER INSERT → `touch_assistant_conversation_updated_at()`.
- `user_profiles` BEFORE INSERT/UPDATE → `enforce_unique_user_profile_display_name()`.

Live public functions include `consume_kati_realtime_session(uuid,integer,integer)`, `enforce_unique_user_profile_display_name()`, `handle_new_user()`, `is_admin()`, `rls_auto_enable()`, and `touch_assistant_conversation_updated_at()`.

Function privilege snapshot:
- Kati quota function: EXECUTE only for service_role and postgres; not anon/authenticated.
- Display-name trigger function: EXECUTE only service_role and postgres; trigger execution is tested via its table trigger.
- `is_admin()`: authenticated and service_role; not anon.
- `handle_new_user()` and `rls_auto_enable()`: PUBLIC EXECUTE is present in live catalog. They are trigger/event-trigger functions, not ordinary application RPC endpoints; this finding remains a separate hardening review item. Do not revoke privileges blindly without confirming trigger/event-trigger behavior and owner semantics.
- `touch_assistant_conversation_updated_at()`: PUBLIC EXECUTE appears in live catalog; this is a trigger function and should be reviewed in the same controlled function-privilege hardening pass.

## Limitations

This is a synthetic PostgreSQL contract, not a byte-for-byte clone of Supabase. It does not exercise the Supabase Storage HTTP API, signed URLs, actual object upload/download, production JWT verification, live Auth signup triggers, PostgreSQL event-trigger DDL execution, all constraints/indexes, or provider integrations. Synthetic policies/columns are intentionally bounded to the tested contracts and must not be replayed against production.

## Safety

No production SQL/DDL/DML, migration application, Storage mutation, secrets change, Render deployment, or provider credits were used. PR #90 remains draft and unmerged.
