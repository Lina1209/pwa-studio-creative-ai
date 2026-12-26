-- Migration 0048: add a dedicated, isolated memory namespace for Katarina.
-- This migration is repository-only until separately reviewed and approved for deployment.
-- It does not enable memory, alter existing records, or merge Katarina with Kati.

alter table public.assistant_memory_settings
  drop constraint if exists assistant_memory_settings_assistant_id_check;
alter table public.assistant_memory_settings
  add constraint assistant_memory_settings_assistant_id_check
  check (assistant_id in ('kati', 'pixel', 'finance_auditor', 'katarina'));

alter table public.assistant_memories
  drop constraint if exists assistant_memories_assistant_id_check;
alter table public.assistant_memories
  add constraint assistant_memories_assistant_id_check
  check (assistant_id in ('kati', 'pixel', 'finance_auditor', 'katarina'));

alter table private.assistant_memory_quotas
  drop constraint if exists assistant_memory_quotas_assistant_id_check;
alter table private.assistant_memory_quotas
  add constraint assistant_memory_quotas_assistant_id_check
  check (assistant_id in ('kati', 'pixel', 'finance_auditor', 'katarina'));
