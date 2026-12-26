# Katarina conversation history sync

Migration `0049_katarina_conversation_sync.sql` adds an opt-in, owner-isolated history namespace for the separate Katarina PWA.

## What changes

- Extends `assistant_conversations.assistant_id` to allow `katarina`, without changing existing `kati` or `pixel` rows.
- Adds `assistant_conversation_sync_settings`, keyed by authenticated user and the fixed `katarina` namespace.
- Enables RLS and grants authenticated users access only to their own settings.
- Reuses the existing owner-scoped RLS policies on `assistant_conversations` and `assistant_messages`.

## Consent and data scope

History sync is disabled unless the user explicitly enables it in Katarina's memory panel. When enabled, only text prompts and assistant replies are stored. Uploaded files, extracted attachment contents, local memory, and guest conversations are not uploaded by this feature. Turning sync off stops future writes but does not delete previous history.

## Deployment order

1. Review migration 0049 and the assertion script.
2. Confirm migrations 0004, 0044, 0045 and 0048 are already applied.
3. Apply migration 0049 manually in the intended Supabase project.
4. Deploy the corresponding Katarina app branch.
5. Test sign-in, consent on/off, history save, history restore, and account isolation on two devices.

This branch does not apply migrations or change a live database.


## Applied status (2026-12-26)

Migration 0049 was applied to the connected Lina1209 Supabase project. The recorded migration version is `20261226154013`. Post-apply checks confirmed:
- `assistant_conversations.assistant_id` accepts `kati`, `pixel`, and `katarina`; the existing Kati conversation rows remain untouched.
- `assistant_conversation_sync_settings` exists with RLS enabled.
- Authenticated users have SELECT, INSERT, UPDATE and DELETE table grants.
- The sync-settings policy uses `auth.uid() = user_id` for both USING and WITH CHECK.
- Existing conversation and message policies continue to scope rows to the authenticated owner.

The app feature still requires deployment and end-to-end testing before sync is considered live.
