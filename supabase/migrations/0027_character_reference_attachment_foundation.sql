-- PWA Studio: staged-vs-attached character reference foundation.
-- FEATURE-BRANCH DRAFT ONLY. CI must apply this to disposable PostgreSQL.
-- NEVER apply to production or live Supabase without separate approval.
--
-- This migration intentionally does NOT attach/backfill legacy assets and does
-- NOT create the attach RPC. Existing rows are quarantined for reconciliation;
-- newly reserved uploads default to staged. A later reviewed migration adds
-- the atomic attach function after trigger/lock-order integration tests exist.

begin;

alter table public.media_assets
  add column if not exists attachment_status text;

-- Existing rows may already be represented in passports, but the database
-- cannot prove a one-to-one mapping safely from metadata alone. Do not guess.
update public.media_assets
set attachment_status = 'reconciliation_required'
where attachment_status is null;

alter table public.media_assets
  alter column attachment_status set default 'staged',
  alter column attachment_status set not null;

alter table public.media_assets
  drop constraint if exists media_assets_attachment_status_check;

alter table public.media_assets
  add constraint media_assets_attachment_status_check
  check (attachment_status in ('staged','attached','reconciliation_required'));

alter table public.media_assets
  add column if not exists attached_at timestamptz,
  add column if not exists attachment_operation_id uuid;

-- A row cannot claim an attachment timestamp/operation while staged or
-- quarantined. Attached rows must carry both values.
alter table public.media_assets
  drop constraint if exists media_assets_attachment_metadata_shape;

alter table public.media_assets
  add constraint media_assets_attachment_metadata_shape
  check (
    (attachment_status = 'attached'
      and attached_at is not null
      and attachment_operation_id is not null)
    or
    (attachment_status in ('staged','reconciliation_required')
      and attached_at is null
      and attachment_operation_id is null)
  );

create index if not exists media_assets_attached_character_catalog_idx
  on public.media_assets(owner_id, character_id, created_at, id)
  where attachment_status = 'attached' and status = 'ready';

create index if not exists media_assets_staged_reconciliation_idx
  on public.media_assets(owner_id, character_id, created_at, id)
  where attachment_status in ('staged','reconciliation_required');

-- Immutable idempotency receipt for the future atomic attach RPC. No browser
-- role receives access. The response is stored so a retry after a lost HTTP
-- response can return the original committed result without a second version
-- increment.
create table if not exists public.character_reference_attach_receipts (
  id uuid primary key,
  owner_id uuid not null references auth.users(id) on delete cascade,
  character_id uuid not null,
  asset_id uuid not null,
  operation_id uuid not null,
  request_sha256 text not null
    check (request_sha256 ~ '^[0-9a-f]{64}$'),
  expected_character_version bigint not null
    check (expected_character_version > 0),
  resulting_character_version bigint not null
    check (resulting_character_version > expected_character_version),
  slot_id text not null
    check (length(slot_id) between 1 and 160),
  local_reference_id text not null
    check (local_reference_id ~ '^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}(-[a-z0-9_-]{8,80})?$'),
  content_sha256 text not null
    check (content_sha256 ~ '^[0-9a-f]{64}$'),
  size_bytes bigint not null
    check (size_bytes between 1 and 8388608),
  file_type text not null
    check (file_type in ('image/png','image/jpeg','image/webp')),
  response jsonb not null
    check (jsonb_typeof(response) = 'object'),
  created_at timestamptz not null default clock_timestamp(),
  constraint character_reference_attach_receipts_owner_operation_unique
    unique(owner_id, operation_id),
  constraint character_reference_attach_receipts_owner_character_asset_operation_unique
    unique(owner_id, character_id, asset_id, operation_id),
  constraint character_reference_attach_receipts_character_owner_fkey
    foreign key(character_id, owner_id)
    references public.characters(id, owner_id)
    on delete cascade
);

alter table public.character_reference_attach_receipts enable row level security;
revoke all on public.character_reference_attach_receipts from public, anon, authenticated;
grant select, insert, update, delete on public.character_reference_attach_receipts to service_role;

comment on column public.media_assets.attachment_status is
  'Independent passport-attachment lifecycle. staged is not part of the canonical character restore manifest.';
comment on table public.character_reference_attach_receipts is
  'Server-only immutable idempotency receipts for atomic character-reference attachment; no browser role may access this table.';

commit;
