#!/usr/bin/env bash
set -euo pipefail
shopt -s inherit_errexit

: "\${DISPOSABLE_DATABASE_URL:?DISPOSABLE_DATABASE_URL is required}"
: "\${PWA_TEST_OWNER_ID:?PWA_TEST_OWNER_ID is required}"

tmp="$(mktemp -d)"
created_characters=()
cleanup() {
  psql "$DISPOSABLE_DATABASE_URL" -X -v ON_ERROR_STOP=1 \
    -c "drop trigger if exists pwa_test_pause_character_write_0028 on public.characters; drop function if exists public.pwa_test_pause_character_write_0028();" >/dev/null 2>&1 || true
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
  :'owner_id', :'source_id', 'Attach version race fixture', null,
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
  :'asset_id',:'owner_id',:'character_id',:'local_id','version-race.png',
  'image/png','studio-media','ready',
  :'owner_id' || '/characters/' || :'character_id' || '/' || :'object_id' || '.png',
  '{}'::jsonb,1,:'upload_op',128,repeat('e',64),8,8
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
  repeat('e',64),128,'image/png','Version race reference'
);
SQL
}

metadata_update_call() {
  local character_id="$1"
  psql "$DISPOSABLE_DATABASE_URL" -X -qAt -v ON_ERROR_STOP=1 \
    -v owner_id="$PWA_TEST_OWNER_ID" -v character_id="$character_id" <<'SQL'
select public.pwa_update_character_versioned(
  :'owner_id'::uuid, :'character_id'::uuid, 1,
  jsonb_build_object('name','Metadata race winner')
);
SQL
}

assert_attach_wins() {
  local character_id="$1" asset_id="$2"
  local character_state asset_state receipt_count
  character_state="$(psql "$DISPOSABLE_DATABASE_URL" -X -qAt -v ON_ERROR_STOP=1 -v character_id="$character_id" <<'SQL'
select version::text || ':' || name || ':' || jsonb_array_length(reference_data->'referenceImages')::text
from public.characters where id=:'character_id'::uuid;
SQL
)"
  asset_state="$(psql "$DISPOSABLE_DATABASE_URL" -X -qAt -v ON_ERROR_STOP=1 -v asset_id="$asset_id" <<'SQL'
select status || ':' || attachment_status || ':' || version::text
from public.media_assets where id=:'asset_id'::uuid;
SQL
)"
  receipt_count="$(psql "$DISPOSABLE_DATABASE_URL" -X -qAt -v ON_ERROR_STOP=1 -v asset_id="$asset_id" <<'SQL'
select count(*)::text from public.character_reference_attach_receipts where asset_id=:'asset_id'::uuid;
SQL
)"
  [[ "$character_state" == "2:Attach version race fixture:1" ]]
  [[ "$asset_state" == "ready:attached:2" ]]
  [[ "$receipt_count" == "1" ]]
}

assert_metadata_wins() {
  local character_id="$1" asset_id="$2"
  local character_state asset_state receipt_count
  character_state="$(psql "$DISPOSABLE_DATABASE_URL" -X -qAt -v ON_ERROR_STOP=1 -v character_id="$character_id" <<'SQL'
select version::text || ':' || name || ':' || jsonb_array_length(reference_data->'referenceImages')::text
from public.characters where id=:'character_id'::uuid;
SQL
)"
  asset_state="$(psql "$DISPOSABLE_DATABASE_URL" -X -qAt -v ON_ERROR_STOP=1 -v asset_id="$asset_id" <<'SQL'
select status || ':' || attachment_status || ':' || version::text
from public.media_assets where id=:'asset_id'::uuid;
SQL
)"
  receipt_count="$(psql "$DISPOSABLE_DATABASE_URL" -X -qAt -v ON_ERROR_STOP=1 -v asset_id="$asset_id" <<'SQL'
select count(*)::text from public.character_reference_attach_receipts where asset_id=:'asset_id'::uuid;
SQL
)"
  [[ "$character_state" == "2:Metadata race winner:0" ]]
  [[ "$asset_state" == "ready:staged:1" ]]
  [[ "$receipt_count" == "0" ]]
}

# Pause a successful character update while it owns the row lock. Both attach
# and versioned metadata update include reference_data in their UPDATE target.
psql "$DISPOSABLE_DATABASE_URL" -X -v ON_ERROR_STOP=1 <<'SQL'
create or replace function public.pwa_test_pause_character_write_0028()
returns trigger
language plpgsql
as $race$
begin
  perform pg_sleep(0.8);
  return new;
end;
$race$;

drop trigger if exists pwa_test_pause_character_write_0028 on public.characters;
create trigger pwa_test_pause_character_write_0028
before update of reference_data on public.characters
for each row execute function public.pwa_test_pause_character_write_0028();
SQL

# Attach wins: the metadata edit waits and then returns a stale-version conflict.
attach_first_output="$(create_fixture)"
mapfile -t attach_first <<< "$attach_first_output"
attach_first_character="\${attach_first[0]}"
attach_first_local="\${attach_first[1]}"
attach_first_asset="\${attach_first[2]}"
created_characters+=("$attach_first_character")
attach_operation="$(new_uuid)"
attach_call "$attach_first_character" "$attach_first_local" "$attach_operation" >"$tmp/attach-wins.json" &
attach_pid=$!
sleep 0.1
metadata_update_call "$attach_first_character" >"$tmp/metadata-loses.json" &
metadata_pid=$!
wait "$attach_pid"
wait "$metadata_pid"
python - "$tmp/attach-wins.json" "$tmp/metadata-loses.json" <<'PY'
import json
import sys
attached, metadata = [json.load(open(path, encoding="utf-8")) for path in sys.argv[1:]]
assert attached.get("attachment_status") == "attached", attached
assert metadata.get("conflict") is True and metadata.get("version") == 2, metadata
PY
assert_attach_wins "$attach_first_character" "$attach_first_asset"

# Metadata wins: attachment waits, sees the new version, and leaves the staged
# verified asset untouched rather than overwriting the metadata edit.
metadata_first_output="$(create_fixture)"
mapfile -t metadata_first <<< "$metadata_first_output"
metadata_first_character="\${metadata_first[0]}"
metadata_first_local="\${metadata_first[1]}"
metadata_first_asset="\${metadata_first[2]}"
created_characters+=("$metadata_first_character")
attach_after_metadata_operation="$(new_uuid)"
metadata_update_call "$metadata_first_character" >"$tmp/metadata-wins.json" &
metadata_pid=$!
sleep 0.1
attach_call "$metadata_first_character" "$metadata_first_local" "$attach_after_metadata_operation" >"$tmp/attach-loses.json" &
attach_pid=$!
wait "$metadata_pid"
wait "$attach_pid"
python - "$tmp/metadata-wins.json" "$tmp/attach-loses.json" <<'PY'
import json
import sys
metadata, attached = [json.load(open(path, encoding="utf-8")) for path in sys.argv[1:]]
assert metadata.get("version") == 2 and metadata.get("name") == "Metadata race winner", metadata
assert attached.get("conflict") is True and attached.get("version") == 2, attached
PY
assert_metadata_wins "$metadata_first_character" "$metadata_first_asset"

echo "PASS 0028 attach-vs-versioned-edit race: either winner advances once; the loser receives a version conflict."
