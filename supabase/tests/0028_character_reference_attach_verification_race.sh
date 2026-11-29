#!/usr/bin/env bash
set -euo pipefail
shopt -s inherit_errexit

: "${DISPOSABLE_DATABASE_URL:?DISPOSABLE_DATABASE_URL is required}"
: "${PWA_TEST_OWNER_ID:?PWA_TEST_OWNER_ID is required}"

tmp="$(mktemp -d)"
created_characters=()
cleanup() {
  psql "$DISPOSABLE_DATABASE_URL" -X -v ON_ERROR_STOP=1 \
    -c "drop trigger if exists pwa_test_pause_verification_0028 on public.media_assets; drop function if exists public.pwa_test_pause_verification_0028();" >/dev/null 2>&1 || true
  for character_id in "${created_characters[@]}"; do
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

create_pending_fixture() {
  local source_id local_id asset_id object_id upload_operation claim_token character_id
  source_id="$(new_uuid)"
  local_id="$(new_uuid)"
  asset_id="$(new_uuid)"
  object_id="$(new_uuid)"
  upload_operation="$(new_uuid)"
  claim_token="$(new_uuid)"
  character_id="$(
    psql "$DISPOSABLE_DATABASE_URL" -X -qAt -v ON_ERROR_STOP=1 \
      -v owner_id="$PWA_TEST_OWNER_ID" -v source_id="$source_id" <<'SQL'
select (public.pwa_create_character_idempotent(
  :'owner_id', :'source_id', 'Attach verification race fixture', null,
  jsonb_build_object('kind','character','referenceImages','[]'::jsonb)
))->>'id';
SQL
  )"
  psql "$DISPOSABLE_DATABASE_URL" -X -q -v ON_ERROR_STOP=1 \
    -v owner_id="$PWA_TEST_OWNER_ID" -v character_id="$character_id" \
    -v local_id="$local_id" -v asset_id="$asset_id" \
    -v object_id="$object_id" -v upload_operation="$upload_operation" \
    -v claim_token="$claim_token" <<'SQL' >/dev/null
select public.pwa_reserve_character_reference_upload_v2(
  :'owner_id'::uuid, :'character_id'::uuid, :'local_id',
  :'asset_id'::uuid, :'upload_operation'::uuid, :'upload_operation'::uuid,
  'verify-race-' || :'upload_operation',
  'verify-race.png','image/png','studio-media',
  :'owner_id' || '/characters/' || :'character_id' || '/' || :'object_id' || '.png',
  128,repeat('f',64),8,8
);
select public.pwa_mark_character_reference_object_uploaded(
  :'owner_id'::uuid, :'asset_id'::uuid, :'upload_operation'::uuid
);
select public.pwa_claim_media_upload_verification(:'claim_token'::uuid,120);
SQL
  printf '%s\n' "$character_id" "$local_id" "$asset_id" "$upload_operation" "$claim_token"
}

attach_call() {
  local character_id="$1" local_id="$2" operation_id="$3"
  psql "$DISPOSABLE_DATABASE_URL" -X -qAt -v ON_ERROR_STOP=1 \
    -v owner_id="$PWA_TEST_OWNER_ID" -v character_id="$character_id" \
    -v local_id="$local_id" -v operation_id="$operation_id" <<'SQL'
select public.pwa_attach_character_reference_v1(
  :'owner_id'::uuid, :'character_id'::uuid, 1,
  :'local_id', :'local_id', :'operation_id'::uuid,
  repeat('f',64),128,'image/png','Verification race reference'
);
SQL
}

verify_call() {
  local asset_id="$1" upload_operation="$2" claim_token="$3"
  psql "$DISPOSABLE_DATABASE_URL" -X -qAt -v ON_ERROR_STOP=1 \
    -v owner_id="$PWA_TEST_OWNER_ID" -v asset_id="$asset_id" \
    -v upload_operation="$upload_operation" -v claim_token="$claim_token" <<'SQL'
select public.pwa_complete_media_upload_verification(
  :'owner_id'::uuid, :'asset_id'::uuid, :'upload_operation'::uuid,
  :'claim_token'::uuid, repeat('f',64),128,'image/png',8,8
);
SQL
}

wait_for_verification_pause() {
  for attempt in $(seq 1 100); do
    local count
    count="$(psql "$DISPOSABLE_DATABASE_URL" -X -qAt -v ON_ERROR_STOP=1 \
      -c "select count(*) from pg_stat_activity where query like '%pwa_complete_media_upload_verification%' and wait_event='PgSleep'")"
    if [[ "$count" -ge 1 ]]; then return 0; fi
    sleep 0.02
  done
  echo "ERROR: verification worker did not enter the controlled pause." >&2
  return 1
}

wait_for_attach_media_lock() {
  for attempt in $(seq 1 100); do
    local count
    count="$(psql "$DISPOSABLE_DATABASE_URL" -X -qAt -v ON_ERROR_STOP=1 \
      -c "select count(*) from pg_stat_activity where query like '%pwa_attach_character_reference_v1%' and wait_event_type='Lock'")"
    if [[ "$count" -ge 1 ]]; then return 0; fi
    sleep 0.02
  done
  echo "ERROR: attach did not acquire the character lock and wait on its media row." >&2
  return 1
}

assert_attached() {
  local character_id="$1" asset_id="$2" upload_operation="$3"
  local character_state asset_state receipt_count verify_state
  character_state="$(psql "$DISPOSABLE_DATABASE_URL" -X -qAt -v ON_ERROR_STOP=1 -v character_id="$character_id" <<'SQL'
select version::text || ':' || jsonb_array_length(reference_data->'referenceImages')::text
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
  verify_state="$(psql "$DISPOSABLE_DATABASE_URL" -X -qAt -v ON_ERROR_STOP=1 -v asset_id="$asset_id" -v upload_operation="$upload_operation" <<'SQL'
select status from public.media_asset_outbox
where asset_id=:'asset_id'::uuid and id=:'upload_operation'::uuid
  and event_type='media_upload_verify_requested';
SQL
)"
  [[ "$character_state" == "2:1" ]]
  [[ "$asset_state" == "ready:attached:4" ]]
  [[ "$receipt_count" == "1" ]]
  [[ "$verify_state" == "delivered" ]]
}

assert_ready_staged() {
  local character_id="$1" asset_id="$2" upload_operation="$3"
  local character_state asset_state receipt_count verify_state
  character_state="$(psql "$DISPOSABLE_DATABASE_URL" -X -qAt -v ON_ERROR_STOP=1 -v character_id="$character_id" <<'SQL'
select version::text || ':' || jsonb_array_length(reference_data->'referenceImages')::text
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
  verify_state="$(psql "$DISPOSABLE_DATABASE_URL" -X -qAt -v ON_ERROR_STOP=1 -v asset_id="$asset_id" -v upload_operation="$upload_operation" <<'SQL'
select status from public.media_asset_outbox
where asset_id=:'asset_id'::uuid and id=:'upload_operation'::uuid
  and event_type='media_upload_verify_requested';
SQL
)"
  [[ "$character_state" == "1:0" ]]
  [[ "$asset_state" == "ready:staged:3" ]]
  [[ "$receipt_count" == "0" ]]
  [[ "$verify_state" == "delivered" ]]
}

psql "$DISPOSABLE_DATABASE_URL" -X -v ON_ERROR_STOP=1 <<'SQL'
create or replace function public.pwa_test_pause_verification_0028()
returns trigger
language plpgsql
as $verify$
begin
  perform pg_sleep(0.8);
  return new;
end;
$verify$;

drop trigger if exists pwa_test_pause_verification_0028 on public.media_assets;
create trigger pwa_test_pause_verification_0028
before update of status on public.media_assets
for each row when (new.status='ready')
execute function public.pwa_test_pause_verification_0028();
SQL

# Verification wins: it holds KEY SHARE on the character while its ready
# transition is paused. Attach waits, then sees ready and commits.
verification_first_output="$(create_pending_fixture)"
mapfile -t verification_first <<< "$verification_first_output"
verification_first_character="${verification_first[0]}"
verification_first_local="${verification_first[1]}"
verification_first_asset="${verification_first[2]}"
verification_first_upload="${verification_first[3]}"
verification_first_claim="${verification_first[4]}"
created_characters+=("$verification_first_character")
verification_first_attach="$(new_uuid)"
verify_call "$verification_first_asset" "$verification_first_upload" "$verification_first_claim" >"$tmp/verify-wins.json" &
verify_pid=$!
wait_for_verification_pause
attach_call "$verification_first_character" "$verification_first_local" "$verification_first_attach" >"$tmp/attach-after-verify.json" &
attach_pid=$!
wait "$verify_pid"
wait "$attach_pid"
python - "$tmp/verify-wins.json" "$tmp/attach-after-verify.json" <<'PY'
import json
import sys
verified, attached = [json.load(open(path, encoding="utf-8")) for path in sys.argv[1:]]
assert verified.get("status") == "ready", verified
assert attached.get("attachment_status") == "attached", attached
PY
assert_attached "$verification_first_character" "$verification_first_asset" "$verification_first_upload"

# Attach gets the character lock first but blocks on a media row held by this
# test. Verification then waits for KEY SHARE. Once the row lock is released,
# attach sees object_uploaded and aborts; verification proceeds, and a retry
# can attach the now-ready staged asset without losing either transaction.
attach_first_output="$(create_pending_fixture)"
mapfile -t attach_first <<< "$attach_first_output"
attach_first_character="${attach_first[0]}"
attach_first_local="${attach_first[1]}"
attach_first_asset="${attach_first[2]}"
attach_first_upload="${attach_first[3]}"
attach_first_claim="${attach_first[4]}"
created_characters+=("$attach_first_character")
attach_first_operation="$(new_uuid)"
psql "$DISPOSABLE_DATABASE_URL" -X -q -v ON_ERROR_STOP=1 \
  -v asset_id="$attach_first_asset" <<'SQL' >"$tmp/media-lock.log" 2>&1 &
begin;
select id from public.media_assets where id=:'asset_id'::uuid for update;
select pg_sleep(1.5);
commit;
SQL
media_lock_pid=$!
sleep 0.1
attach_call "$attach_first_character" "$attach_first_local" "$attach_first_operation" >"$tmp/attach-before-verify.json" 2>"$tmp/attach-before-verify.err" &
attach_pid=$!
wait_for_attach_media_lock
verify_call "$attach_first_asset" "$attach_first_upload" "$attach_first_claim" >"$tmp/verify-after-attach.json" &
verify_pid=$!
wait "$media_lock_pid"
if wait "$attach_pid"; then
  echo "ERROR: attach succeeded before upload verification completed." >&2
  exit 1
fi
grep -q "referenced media asset is not a valid verified private image" "$tmp/attach-before-verify.err"
wait "$verify_pid"
assert_ready_staged "$attach_first_character" "$attach_first_asset" "$attach_first_upload"

retry_operation="$(new_uuid)"
attach_call "$attach_first_character" "$attach_first_local" "$retry_operation" >"$tmp/attach-retry.json"
python - "$tmp/attach-retry.json" <<'PY'
import json
import sys
result = json.load(open(sys.argv[1], encoding="utf-8"))
assert result.get("attachment_status") == "attached", result
assert result.get("character_version") == 2, result
PY
assert_attached "$attach_first_character" "$attach_first_asset" "$attach_first_upload"

echo "PASS 0028 attach-vs-verification race: verification-first attaches after ready; attach-first aborts safely and succeeds on retry."
