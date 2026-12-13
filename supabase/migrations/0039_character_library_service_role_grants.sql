-- Restore the server-side access contract for the canonical character library.
-- Backend routes authenticate the caller and scope every operation by owner_id.
-- Keep RLS enabled; do not grant these privileges to anon or authenticated.

grant select, insert, update, delete on table public.characters to service_role;
grant select, insert, delete on table public.character_media_references to service_role;
grant select, insert, update, delete on table public.media_assets to service_role;
