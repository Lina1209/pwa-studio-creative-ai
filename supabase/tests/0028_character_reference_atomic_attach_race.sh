#!/usr/bin/env bash
set -euo pipefail
shopt -s inherit_errexit

: "${DISPOSABLE_DATABASE_URL:?DISPOSABLE_DATABASE_URL is required}"
: "${PWA_TEST_OWNER_ID:?PWA_TEST_OWNER_ID is required}"

tmp="$(mktemp -d)"
cleanup() {
  psql "$DISPOSABLE_DATABASE_URL" -X -v ON_ERROR_STOP=1 \
    -c "drop trigger if exists pwa_test_pause_attach_race_0028 on public.characters; drop function if exists public.pwa_test_pause_attach_race_0028();" >/dev/null 2>&1 || true
  rm -rf "$tmp"
}
trap cleanup EXIT

new_uuid() {
  psql "$DISPOSABLE_DATABASE_URL" -X -qAt -v ON_ERROR_STOP=1 -c "select gen_random_uuid()"
}

create_fixture() {
  local source_id local_id asset_id object_id upload_op character_id
  source_id="$(new_uuid)"
  local_id="$(new_uuid)"
  asset_id="$(new_uuid)"
  object_id="$(new_uuid)"
  upload_op="$(new_uuid)"
  character_id="$(
    psql "$DISPOSABLE_DATABASE_URL" -X -qAt -v ON_ERROR_STOP=1 \
      -v owner_id="$PWA_TEST_OWNER_ID" -v source_id="$source_id" <<'SQL'
select (public.pwa_create_character_idempotent(
  :'owner_id', :'source_id', 'Atomic attach race fixture', null,
  jsonb_build_object('kind','character','referenceImages','[]'::jsonb)
))->>'id';
SQL
  )"
  psql "$DISPOSABLE_DATABASE_URL" -X -q -v ON_ERROR_STOP=1 \
    -v owner_id="$PWA_TEST_OWNER_ID" -v character_id="$character_id" \
    -v local_id="$local_id" -v asset_id="$asset_id" \
    -v object_id="$object_id" -v upload_op="$upload_op" <<'SQL'
insert into public.media_assets(
  id,owner_id,character_id,local_reference_id,file_name,file_type,bucket,status,
  storage_path,metadata,version,operation_id,size_bytes,content_sha256,width,height
) values (
  :'asset_id',:'owner_id',:'character_id',:'local_id','race-reference.png',
  'image/png','studio-media','ready',
  :'owner_id' || '/characters/' || :'character_id' || '/' || :'object_id' || '.png',
  '{}'::jsonb,1,:'upload_op',128,repeat('c',64),8,8
);
SQL
  printf '%s\n' "$character_id" "$local_id" "$asset_id"
}

attach_call() {
  local character_id="$1" local_id="$2" operation_id="$3"
  psql "$DISPOSABLE_DATABASE_URL" -X -qAt -v ON_ERROR_STOP=1 \
    -v owner_id="$PWA_TEST_OWNER_ID" -v character_id="$character_id" \
    -v local_id="$local_id" -v operation_id="$operation_id" <<'SQL'
select public.pwa_attach_character_reference_v1(
  :'owner_id'::uuid, :'character_id'::uuid, 1,
  :'local_id', :'local_id', :'operation_id'::uuid,
  repeat('c',64),128,'image/png','Concurrent reference'
);
SQL
}

assert_state() {
  local character_id="$1" asset_id="$2" expected_receipts="$3"
  local character_state asset_state receipt_count
  character_state="$(
    psql "$DISPOSABLE_DATABASE_URL" -X -qAt -v ON_ERROR_STOP=1 \
      -v character_id="$character_id" <<'SQL'
select version::text || ':' || jsonb_array_length(reference_data->'referenceImages')::text
from public.characters where id=:'character_id'::uuid;
SQL
  )"
  asset_state="$(
    psql "$DISPOSABLE_DATABASE_URL" -X -qAt -v ON_ERROR_STOP=1 \
      -v asset_id="$asset_id" <<'SQL'
select attachment_status || ':' || version::text
from public.media_assets where id=:'asset_id'::uuid;
SQL
  )"
  receipt_count="$(
    psql "$DISPOSABLE_DATABASE_URL" -X -qAt -v ON_ERROR_STOP=1 \
      -v character_id="$character_id" <<'SQL'
select count(*)::text from public.character_reference_attach_receipts
where character_id=:'character_id'::uuid;
SQL
  )"
  [[ "$character_state" == "2:1" ]]
  [[ "$asset_state" == "attached:2" ]]
  [[ "$receipt_count" == "$expected_receipts" ]]
}

# Hold the character row lock briefly inside the successful UPDATE so the
# second psql process is guaranteed to overlap the first transaction.
psql "$DISPOSABLE_DATABASE_URL" -X -v ON_ERROR_STOP=1 <<'SQL'
create or replace function public.pwa_test_pause_attach_race_0028()
returns trigger
language plpgsql
as $race$
begin
  perform pg_sleep(0.4);
  return new;
end;
$race$;

drop trigger if exists pwa_test_pause_attach_race_0028 on public.characters;
create trigger pwa_test_pause_attach_race_0028
before update of reference_data on public.characters
for each row execute function public.pwa_test_pause_attach_race_0028();
SQL

# Scenario 1: concurrent exact retries share one receipt and one version bump.
same_fixture_output="$(create_fixture)"
mapfile -t same_fixture <<< "$same_fixture_output"
same_character="${same_fixture[0]}"
same_local="${same_fixture[1]}"
same_asset="${same_fixture[2]}"
same_operation="$(new_uuid)"
attach_call "$same_character" "$same_local" "$same_operation" >"$tmp/same-a.json" &
pid_a=$!
sleep 0.05
attach_call "$same_character" "$same_local" "$same_operation" >"$tmp/same-b.json" &
pid_b=$!
wait "$pid_a"
wait "$pid_b"
cmp "$tmp/same-a.json" "$tmp/same-b.json"
assert_state "$same_character" "$same_asset" "1"

# Scenario 2: two distinct operations from the same expected version yield
# exactly one attachment and one optimistic-version conflict.
different_fixture_output="$(create_fixture)"
mapfile -t different_fixture <<< "$different_fixture_output"
different_character="${different_fixture[0]}"
different_local="${different_fixture[1]}"
different_asset="${different_fixture[2]}"
operation_a="$(new_uuid)"
operation_b="$(new_uuid)"
attach_call "$different_character" "$different_local" "$operation_a" >"$tmp/different-a.json" &
pid_a=$!
sleep 0.05
attach_call "$different_character" "$different_local" "$operation_b" >"$tmp/different-b.json" &
pid_b=$!
wait "$pid_a"
wait "$pid_b"
python - "$tmp/different-a.json" "$tmp/different-b.json" <<'PY'
import json
import sys
results = [json.load(open(path, encoding="utf-8")) for path in sys.argv[1:]]
successes = [item for item in results if item.get("attachment_status") == "attached"]
conflicts = [item for item in results if item.get("conflict") is True]
assert len(successes) == 1, results
assert len(conflicts) == 1, results
assert conflicts[0].get("version") == 2, results
PY
assert_state "$different_character" "$different_asset" "1"

echo "PASS 0028 atomic attach two-session race: identical retries share one receipt; competing versions produce one winner."
