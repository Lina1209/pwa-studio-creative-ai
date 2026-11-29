#!/usr/bin/env bash
set -euo pipefail
shopt -s inherit_errexit

: "\${DISPOSABLE_DATABASE_URL:?DISPOSABLE_DATABASE_URL is required}"
: "\${PWA_TEST_OWNER_ID:?PWA_TEST_OWNER_ID is required}"

tmp="$(mktemp -d)"
created_characters=()
cleanup() {
  psql "$DISPOSABLE_DATABASE_URL" -X -v ON_ERROR_STOP=1 \
    -c "drop trigger if exists pwa_test_pause_attach_cleanup_0028 on public.characters; drop function if exists public.pwa_test_pause_attach_cleanup_0028();" >/dev/null 2>&1 || true
  for character_id in "\${created_characters[@]}"; do
    psql "$DISPOSABLE_DATABASE_URL" -X -q -v ON_ERROR_STOP=1 \
      -v owner_id="$PWA_TEST_OWNER_ID" -v character_id="$character_id" <<'SQL' >/dev/null 2>&1 || true
delete from public.media_asset_outbox
where owner_id=:'owner_id' and asset_id in (
  select id from public.media_assets where owner_id=:'owner_id' and character_id=:'character_id'
);
delete from public.character_reference_attach_receipts
where owner_id=:'owner_id' and character_id=:'character_id';
delete from public.media_assets
where owner_id=:'owner_id' and character_id=:'character_id';
delete from public.characters
where owner_id=:'owner_id' and id=:'character_id';
SQL
  done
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
  :'owner_id', :'source_id', 'Attach cleanup race fixture', null,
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
  :'asset_id',:'owner_id',:'character_id',:'local_id','cleanup-race.png',
  'image/png','studio-media','ready',
  :'owner_id' || '/characters/' || :'character_id' || '/' || :'object_id' || '.png',
  '{}'::jsonb,1,:'upload_op',128,repeat('d',64),8,8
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
  repeat('d',64),128,'image/png','Cleanup race reference'
);
SQL
}

cleanup_call() {
  local character_id="$1" operation_id="$2"
  psql "$DISPOSABLE_DATABASE_URL" -X -qAt -v ON_ERROR_STOP=1 \
    -v owner_id="$PWA_TEST_OWNER_ID" -v character_id="$character_id" \
    -v operation_id="$operation_id" <<'SQL' | tail -n 1
begin;
select set_config('request.jwt.claim.role','service_role',true);
select public.pwa_request_character_media_cleanup(
  :'owner_id'::uuid, :'character_id'::uuid, :'operation_id'::uuid
);
commit;
SQL
}

assert_attach_then_cleanup() {
  local character_id="$1" asset_id="$2"
  local state asset outbox
  state="$(psql "$DISPOSABLE_DATABASE_URL" -X -qAt -v ON_ERROR_STOP=1 -v character_id="$character_id" <<'SQL'
select version::text || ':' || jsonb_array_length(reference_data->'referenceImages')::text
  || ':' || (cleanup_operation_id is not null)::text
from public.characters where id=:'character_id'::uuid;
SQL
)"
  asset="$(psql "$DISPOSABLE_DATABASE_URL" -X -qAt -v ON_ERROR_STOP=1 -v asset_id="$asset_id" <<'SQL'
select status || ':' || attachment_status || ':' || version::text
from public.media_assets where id=:'asset_id'::uuid;
SQL
)"
  outbox="$(psql "$DISPOSABLE_DATABASE_URL" -X -qAt -v ON_ERROR_STOP=1 -v asset_id="$asset_id" <<'SQL'
select count(*)::text from public.media_asset_outbox
where asset_id=:'asset_id'::uuid and event_type='media_cleanup_requested';
SQL
)"
  [[ "$state" == "2:1:true" ]]
  [[ "$asset" == "cleanup_pending:attached:3" ]]
  [[ "$outbox" == "1" ]]
}

assert_cleanup_then_attach() {
  local character_id="$1" asset_id="$2"
  local state asset receipt_count outbox
  state="$(psql "$DISPOSABLE_DATABASE_URL" -X -qAt -v ON_ERROR_STOP=1 -v character_id="$character_id" <<'SQL'
select version::text || ':' || jsonb_array_length(reference_data->'referenceImages')::text
  || ':' || (cleanup_operation_id is not null)::text
from public.characters where id=:'character_id'::uuid;
SQL
)"
  asset="$(psql "$DISPOSABLE_DATABASE_URL" -X -qAt -v ON_ERROR_STOP=1 -v asset_id="$asset_id" <<'SQL'
select status || ':' || attachment_status || ':' || version::text
from public.media_assets where id=:'asset_id'::uuid;
SQL
)"
  receipt_count="$(psql "$DISPOSABLE_DATABASE_URL" -X -qAt -v ON_ERROR_STOP=1 -v asset_id="$asset_id" <<'SQL'
select count(*)::text from public.character_reference_attach_receipts
where asset_id=:'asset_id'::uuid;
SQL
)"
  outbox="$(psql "$DISPOSABLE_DATABASE_URL" -X -qAt -v ON_ERROR_STOP=1 -v asset_id="$asset_id" <<'SQL'
select count(*)::text from public.media_asset_outbox
where asset_id=:'asset_id'::uuid and event_type='media_cleanup_requested';
SQL
)"
  [[ "$state" == "1:0:true" ]]
  [[ "$asset" == "cleanup_pending:staged:2" ]]
  [[ "$receipt_count" == "0" ]]
  [[ "$outbox" == "1" ]]
}

# Pause the successful passport update while it holds the character row lock.
psql "$DISPOSABLE_DATABASE_URL" -X -v ON_ERROR_STOP=1 <<'SQL'
create or replace function public.pwa_test_pause_attach_cleanup_0028()
returns trigger
language plpgsql
as $race$
begin
  perform pg_sleep(0.8);
  return new;
end;
$race$;

drop trigger if exists pwa_test_pause_attach_cleanup_0028 on public.characters;
create trigger pwa_test_pause_attach_cleanup_0028
before update of reference_data on public.characters
for each row execute function public.pwa_test_pause_attach_cleanup_0028();
SQL

# Attach acquires the character lock first; cleanup waits, then safely fences
# and queues the now-attached asset. No dangling passport pointer is created.
attach_first_output="$(create_fixture)"
mapfile -t attach_first <<< "$attach_first_output"
attach_first_character="\${attach_first[0]}"
attach_first_local="\${attach_first[1]}"
attach_first_asset="\${attach_first[2]}"
created_characters+=("$attach_first_character")
attach_first_operation="$(new_uuid)"
cleanup_first_operation="$(new_uuid)"
attach_call "$attach_first_character" "$attach_first_local" "$attach_first_operation" >"$tmp/attach-first.json" &
attach_pid=$!
sleep 0.1
cleanup_call "$attach_first_character" "$cleanup_first_operation" >"$tmp/cleanup-after-attach.json" &
cleanup_pid=$!
wait "$attach_pid"
wait "$cleanup_pid"
python - "$tmp/attach-first.json" "$tmp/cleanup-after-attach.json" <<'PY'
import json
import sys
attached, cleanup = [json.load(open(path, encoding="utf-8")) for path in sys.argv[1:]]
assert attached.get("attachment_status") == "attached", attached
assert cleanup.get("status") == "cleanup_pending", cleanup
assert cleanup.get("assets_enqueued") == 1, cleanup
PY
assert_attach_then_cleanup "$attach_first_character" "$attach_first_asset"

# Cleanup acquires the character lock first; a later attach must fail closed
# without a passport entry, attachment receipt, or staged -> attached change.
cleanup_first_output="$(create_fixture)"
mapfile -t cleanup_first <<< "$cleanup_first_output"
cleanup_first_character="\${cleanup_first[0]}"
cleanup_first_local="\${cleanup_first[1]}"
cleanup_first_asset="\${cleanup_first[2]}"
created_characters+=("$cleanup_first_character")
cleanup_first_operation="$(new_uuid)"
attach_after_cleanup_operation="$(new_uuid)"
cleanup_call "$cleanup_first_character" "$cleanup_first_operation" >"$tmp/cleanup-first.json"
if attach_call "$cleanup_first_character" "$cleanup_first_local" "$attach_after_cleanup_operation" >"$tmp/attach-after-cleanup.json" 2>"$tmp/attach-after-cleanup.err"; then
  echo "ERROR: attach succeeded after cleanup intent committed." >&2
  exit 1
fi
grep -q "character cleanup is already in progress" "$tmp/attach-after-cleanup.err"
assert_cleanup_then_attach "$cleanup_first_character" "$cleanup_first_asset"

echo "PASS 0028 attach-vs-cleanup race: attach-first is fenced into cleanup; cleanup-first blocks attachment."
