#!/usr/bin/env bash
set -euo pipefail

: "${DATABASE_URL:?DATABASE_URL must point to the disposable PostgreSQL CI service}"
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
FIXTURE="$ROOT/tests/postgres/live_media_assets_fixture.sql"
MIGRATION="$ROOT/supabase/migrations/0013_generation_jobs_and_assets.sql"
LOG="$(mktemp)"
trap 'rm -f "$LOG"' EXIT

psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -f "$FIXTURE"

if psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -f "$MIGRATION" >"$LOG" 2>&1; then
  echo "ERROR: candidate migration unexpectedly succeeded against legacy live-schema fixture."
  cat "$LOG"
  exit 1
fi

if ! grep -Eiq 'column "(bucket_id|object_path)" does not exist' "$LOG"; then
  echo "ERROR: migration failed, but not for the expected missing normalized media column."
  cat "$LOG"
  exit 1
fi

psql "$DATABASE_URL" -v ON_ERROR_STOP=1 <<'SQL'
do $$
begin
  if to_regclass('public.generation_jobs') is null then
    raise exception 'Expected partial-application sentinel: generation_jobs should exist because migration is not transaction-wrapped';
  end if;

  if has_table_privilege('authenticated', 'public.generation_jobs', 'INSERT') is not true
     or has_table_privilege('authenticated', 'public.generation_jobs', 'UPDATE') is not true
     or has_table_privilege('authenticated', 'public.generation_jobs', 'DELETE') is not true then
    raise exception 'Expected test to expose unsafe authenticated CRUD grants on generation_jobs';
  end if;

  if exists (
    select 1 from information_schema.columns
    where table_schema='public' and table_name='media_assets'
      and column_name in ('bucket_id','object_path')
  ) then
    raise exception 'Legacy fixture unexpectedly gained normalized media columns';
  end if;
end $$;
SQL

echo "PASS: candidate migration failure and partial-application/security regression reproduced on disposable PostgreSQL."
