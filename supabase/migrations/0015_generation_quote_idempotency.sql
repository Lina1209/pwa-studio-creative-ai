-- Prevent a confirmed paid generation quote from being replayed for duplicate charges.
-- The quote ID is stored in generation_jobs.settings by the speech and music services.
CREATE UNIQUE INDEX IF NOT EXISTS generation_jobs_owner_quote_id_unique
ON public.generation_jobs (owner_id, (settings ->> 'quote_id'))
WHERE kind IN ('speech', 'music')
  AND settings ? 'quote_id';
