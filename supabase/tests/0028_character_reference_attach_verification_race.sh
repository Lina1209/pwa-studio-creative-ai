#!/usr/bin/env bash
set -euo pipefail
shopt -s inherit_errexit

: "\${DISPOSABLE_DATABASE_URL:?DISPOSABLE_DATABASE_URL is required}"
: "\${PWA_TEST_OWNER_ID:?PWA_TEST_OWNER_ID is required}"

tmp="$(mktemp -d)"
created_characters=()
cleanup() {
  psql "$DISPOSABLE_DATABASE_URL" -X -v ON_ERROR_STOP=1 \
    -c "drop trigger if exists pwa_test_pause_verification_0028 on public.media_assets; drop function if exists public.pwa_test_pause_verification_0028();" >/dev/null 2>&1 || true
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
    -v claim_token="$claim_token" <<'SQL'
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

lock_asset briefly() {
  :
}
