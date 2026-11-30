# Empty-table preflight for private studio schema (2026-11-30)

Read-only aggregate counts in the selected PWA Studio Supabase project returned zero rows in each of these tables at inspection time:

| Table | Rows |
|---|---:|
| characters | 0 |
| media_assets | 0 |
| scenes | 0 |
| studio_prompts | 0 |
| voice_profiles | 0 |
| kati_realtime_voice_usage | 0 |

A separate integrity count for `scenes` returned:
- total scenes: 0
- scenes with missing project rows: 0
- scenes linked to a project owned by another user: 0

This means no existing rows were found to conflict with a future schema adoption for these tables at the time of this read-only check. It does **not** make a migration automatically safe: existing application code, table grants, RLS, Storage policies, foreign keys, and future users still need compatibility tests.

Important: zero row counts are not authorization to truncate, drop, recreate, or replace tables. Preserve these tables and their policies. Any future migration should be additive, tested in a disposable clone, and reviewed before production approval.

No rows or schema objects were changed.
