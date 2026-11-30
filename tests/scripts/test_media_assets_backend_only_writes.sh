#!/usr/bin/env bash
set -euo pipefail
: "${DATABASE_URL:?DATABASE_URL must point to a disposable PostgreSQL CI database}"
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -f "$ROOT/tests/postgres/live_media_assets_fixture.sql"
psql "$DATABASE_URL" -v ON_ERROR_STOP=1 <<'SQL'
insert into auth.users(id) values
 ('11111111-1111-4111-8111-111111111111'),
 ('22222222-2222-4222-8222-222222222222');
insert into public.media_assets(owner_id,file_name,file_type,storage_path,metadata)
values ('11111111-1111-4111-8111-111111111111','owner.png','image/png','owner/owner.png','{}');
SQL
psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -f "$ROOT/supabase/drafts/20261130_media_assets_backend_only_writes.sql"
psql "$DATABASE_URL" -v ON_ERROR_STOP=1 <<'SQL'
do $$
declare n integer;
begin
 if has_table_privilege('authenticated','public.media_assets','INSERT')
 or has_table_privilege('authenticated','public.media_assets','UPDATE')
 or has_table_privilege('authenticated','public.media_assets','DELETE')
 then raise exception 'authenticated retains media_assets write privilege'; end if;
 if not has_table_privilege('authenticated','public.media_assets','SELECT')
 then raise exception 'authenticated cannot read media_assets'; end if;
 if not has_table_privilege('service_role','public.media_assets','INSERT')
 or not has_table_privilege('service_role','public.media_assets','UPDATE')
 or not has_table_privilege('service_role','public.media_assets','DELETE')
 then raise exception 'service_role write privileges missing'; end if;
 select count(*) into n from pg_policies
 where schemaname='public' and tablename='media_assets'
 and cmd <> 'SELECT' and 'authenticated'=any(roles);
 if n <> 0 then raise exception 'Authenticated write policies remain on media_assets'; end if;
 select count(*) into n from pg_policies
 where schemaname='public' and tablename='media_assets';
 if n <> 1 then raise exception 'Expected exactly one owner-scoped media_assets policy after cutover'; end if;
end $$;
SQL

OWN_COUNT="$(psql "$DATABASE_URL" -At -v ON_ERROR_STOP=1 -c "SET ROLE authenticated; SELECT set_config('request.jwt.claim.sub','11111111-1111-4111-8111-111111111111',false); SELECT count(*) FROM public.media_assets; RESET ROLE;" | grep -E '^[0-9]+"
OTHER_COUNT="$(psql "$DATABASE_URL" -At -v ON_ERROR_STOP=1 -c "SET ROLE authenticated; SELECT set_config('request.jwt.claim.sub','22222222-2222-4222-8222-222222222222',false); SELECT count(*) FROM public.media_assets; RESET ROLE;" | grep -E '^[0-9]+"
[[ "$OWN_COUNT" == "1" ]] || { echo "Owner should read one row, got $OWN_COUNT"; exit 1; }
[[ "$OTHER_COUNT" == "0" ]] || { echo "Other user should read zero rows, got $OTHER_COUNT"; exit 1; }

if psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -c "SET ROLE authenticated; INSERT INTO public.media_assets(owner_id,file_name) VALUES ('11111111-1111-4111-8111-111111111111','forbidden.png');" >/dev/null 2>&1; then
  echo "ERROR: authenticated direct INSERT unexpectedly succeeded"; exit 1
fi
if psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -c "SET ROLE authenticated; UPDATE public.media_assets SET file_name='tampered.png';" >/dev/null 2>&1; then
  echo "ERROR: authenticated direct UPDATE unexpectedly succeeded"; exit 1
fi
if psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -c "SET ROLE authenticated; DELETE FROM public.media_assets;" >/dev/null 2>&1; then
  echo "ERROR: authenticated direct DELETE unexpectedly succeeded"; exit 1
fi
psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -c "SET ROLE service_role; INSERT INTO public.media_assets(owner_id,file_name) VALUES ('11111111-1111-4111-8111-111111111111','server.png'); RESET ROLE;" >/dev/null

echo "PASS: owner-only authenticated reads; no direct authenticated writes; backend service_role can write."
echo "BLOCKER: apply only after all supported clients have migrated to the trusted media API."
 | tail -n 1)"
OTHER_COUNT="$(psql "$DATABASE_URL" -At -v ON_ERROR_STOP=1 -c "SET ROLE authenticated; SELECT set_config('request.jwt.claim.sub','22222222-2222-4222-8222-222222222222',false); SELECT count(*) FROM public.media_assets; RESET ROLE;" | tail -n 2 | head -n 1)"
[[ "$OWN_COUNT" == "1" ]] || { echo "Owner should read one row, got $OWN_COUNT"; exit 1; }
[[ "$OTHER_COUNT" == "0" ]] || { echo "Other user should read zero rows, got $OTHER_COUNT"; exit 1; }

if psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -c "SET ROLE authenticated; INSERT INTO public.media_assets(owner_id,file_name) VALUES ('11111111-1111-4111-8111-111111111111','forbidden.png');" >/dev/null 2>&1; then
  echo "ERROR: authenticated direct INSERT unexpectedly succeeded"; exit 1
fi
if psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -c "SET ROLE authenticated; UPDATE public.media_assets SET file_name='tampered.png';" >/dev/null 2>&1; then
  echo "ERROR: authenticated direct UPDATE unexpectedly succeeded"; exit 1
fi
if psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -c "SET ROLE authenticated; DELETE FROM public.media_assets;" >/dev/null 2>&1; then
  echo "ERROR: authenticated direct DELETE unexpectedly succeeded"; exit 1
fi
psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -c "SET ROLE service_role; INSERT INTO public.media_assets(owner_id,file_name) VALUES ('11111111-1111-4111-8111-111111111111','server.png'); RESET ROLE;" >/dev/null

echo "PASS: owner-only authenticated reads; no direct authenticated writes; backend service_role can write."
echo "BLOCKER: apply only after all supported clients have migrated to the trusted media API."
 | tail -n 1)"
[[ "$OWN_COUNT" == "1" ]] || { echo "Owner should read one row, got $OWN_COUNT"; exit 1; }
[[ "$OTHER_COUNT" == "0" ]] || { echo "Other user should read zero rows, got $OTHER_COUNT"; exit 1; }

if psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -c "SET ROLE authenticated; INSERT INTO public.media_assets(owner_id,file_name) VALUES ('11111111-1111-4111-8111-111111111111','forbidden.png');" >/dev/null 2>&1; then
  echo "ERROR: authenticated direct INSERT unexpectedly succeeded"; exit 1
fi
if psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -c "SET ROLE authenticated; UPDATE public.media_assets SET file_name='tampered.png';" >/dev/null 2>&1; then
  echo "ERROR: authenticated direct UPDATE unexpectedly succeeded"; exit 1
fi
if psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -c "SET ROLE authenticated; DELETE FROM public.media_assets;" >/dev/null 2>&1; then
  echo "ERROR: authenticated direct DELETE unexpectedly succeeded"; exit 1
fi
psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -c "SET ROLE service_role; INSERT INTO public.media_assets(owner_id,file_name) VALUES ('11111111-1111-4111-8111-111111111111','server.png'); RESET ROLE;" >/dev/null

echo "PASS: owner-only authenticated reads; no direct authenticated writes; backend service_role can write."
echo "BLOCKER: apply only after all supported clients have migrated to the trusted media API."
 | tail -n 1)"
OTHER_COUNT="$(psql "$DATABASE_URL" -At -v ON_ERROR_STOP=1 -c "SET ROLE authenticated; SELECT set_config('request.jwt.claim.sub','22222222-2222-4222-8222-222222222222',false); SELECT count(*) FROM public.media_assets; RESET ROLE;" | tail -n 2 | head -n 1)"
[[ "$OWN_COUNT" == "1" ]] || { echo "Owner should read one row, got $OWN_COUNT"; exit 1; }
[[ "$OTHER_COUNT" == "0" ]] || { echo "Other user should read zero rows, got $OTHER_COUNT"; exit 1; }

if psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -c "SET ROLE authenticated; INSERT INTO public.media_assets(owner_id,file_name) VALUES ('11111111-1111-4111-8111-111111111111','forbidden.png');" >/dev/null 2>&1; then
  echo "ERROR: authenticated direct INSERT unexpectedly succeeded"; exit 1
fi
if psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -c "SET ROLE authenticated; UPDATE public.media_assets SET file_name='tampered.png';" >/dev/null 2>&1; then
  echo "ERROR: authenticated direct UPDATE unexpectedly succeeded"; exit 1
fi
if psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -c "SET ROLE authenticated; DELETE FROM public.media_assets;" >/dev/null 2>&1; then
  echo "ERROR: authenticated direct DELETE unexpectedly succeeded"; exit 1
fi
psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -c "SET ROLE service_role; INSERT INTO public.media_assets(owner_id,file_name) VALUES ('11111111-1111-4111-8111-111111111111','server.png'); RESET ROLE;" >/dev/null

echo "PASS: owner-only authenticated reads; no direct authenticated writes; backend service_role can write."
echo "BLOCKER: apply only after all supported clients have migrated to the trusted media API."
