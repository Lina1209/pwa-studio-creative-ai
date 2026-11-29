# Media upload security foundation

## Current scope

This change adds a reusable backend metadata-validation policy for future
private media uploads. It does **not** add an upload endpoint, create signed
URLs, or change the live storage bucket.

The current repository has a private `studio-media` bucket definition with a
100 MiB object limit and per-user UUID path policies. No production upload UI
or backend upload API is connected yet.

## Validation policy

- Allow only explicitly listed JPEG, PNG, WebP, GIF, MP3, M4A/MP4 audio,
  WAV, OGG, WebM and MP4/MOV video MIME/extension pairs.
- Reject SVG, HTML, scripts, archives, documents and unknown media types.
- Reject empty, negative, boolean and over-100-MiB sizes.
- Require a valid authenticated Supabase user UUID.
- Generate the object key on the server as
  `<authenticated-user-uuid>/<random-id>.<validated-extension>`.
- Never use a client-supplied filename or path as a storage object key.

## Important limitation

Filename, extension and Content-Type are request metadata and can be forged.
This helper does not inspect file signatures, decode media, scan malware, or
moderate content. It must be followed by byte-level format validation and
appropriate malware/content scanning before uploaded media is made available
for reuse or publication.

Do not expose a direct-to-storage signed upload flow solely on the strength of
this helper. A future upload implementation must also enforce per-user quota
against trusted storage object metadata, ownership of any referenced project,
private bucket access, safe signed download URLs, cleanup of abandoned uploads,
and moderation before public sharing.

## Rollout

No migration is required for this foundation. No live Supabase, Render,
production secrets, bucket settings or deployment were changed.
