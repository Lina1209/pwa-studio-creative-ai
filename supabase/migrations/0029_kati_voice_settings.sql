-- Owner-only persistent voice identity for the in-app assistant Kati.
create table if not exists public.kati_voice_settings (
  owner_id uuid primary key references auth.users(id) on delete cascade,
  voice_id text not null default 'Kore'
    check (voice_id in (
      'Achernar','Achird','Algenib','Algieba','Alnilam','Aoede','Autonoe',
      'Callirrhoe','Charon','Despina','Enceladus','Erinome','Fenrir','Gacrux',
      'Iapetus','Kore','Laomedeia','Leda','Orus','Puck','Pulcherrima',
      'Rasalgethi','Sadachbia','Sadaltager','Schedar','Sulafat','Umbriel',
      'Vindemiatrix','Zephyr','Zubenelgenubi'
    )),
  language_code text not null default 'ru-RU'
    check (language_code ~ '^[a-z]{2,3}(-[A-Z]{2})?$'),
  style text not null default 'warm, friendly, clear Russian female conversational voice'
    check (char_length(style) between 1 and 300),
  updated_at timestamptz not null default now()
);

alter table public.kati_voice_settings enable row level security;
grant select on public.kati_voice_settings to authenticated;
drop policy if exists "Owners read own Kati voice settings" on public.kati_voice_settings;
create policy "Owners read own Kati voice settings"
  on public.kati_voice_settings for select to authenticated
  using (auth.uid() = owner_id);

revoke insert, update, delete, truncate on public.kati_voice_settings from anon, authenticated;
grant select, insert, update on public.kati_voice_settings to service_role;
comment on table public.kati_voice_settings is
  'Private owner-controlled default voice profile for the in-app assistant Kati; provider credentials are never stored here.';
