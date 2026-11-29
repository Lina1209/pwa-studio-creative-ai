-- Extend single-use quote protection to asynchronous video generation.
DROP INDEX IF EXISTS public.generation_jobs_owner_quote_id_unique;
CREATE UNIQUE INDEX IF NOT EXISTS generation_jobs_owner_quote_id_unique
ON public.generation_jobs (owner_id, (settings ->> 'quote_id'))
WHERE kind IN ('speech', 'music', 'image', 'video')
  AND settings ? 'quote_id';
