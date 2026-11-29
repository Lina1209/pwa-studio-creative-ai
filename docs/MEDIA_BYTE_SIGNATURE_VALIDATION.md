# Media byte-signature validation

This change adds a conservative magic-byte check for the media types already
allowlisted by the metadata policy. It compares a bounded prefix (12 bytes to
64 KiB) with the expected container signature for JPEG, PNG, GIF, WebP, MP3,
WAV, Ogg, WebM, MP4-family and QuickTime files.

## Security boundary

- The caller must obtain the prefix from the actual byte stream, not from a
  client-supplied MIME label or filename.
- The helper does not decode or fully parse media, establish that a file is
  well-formed, scan for malware, moderate content, or prove that a video/audio
  payload is safe.
- A matching signature is only one admission check. Uploads still require
  authenticated ownership, server-issued object paths, size enforcement while
  streaming, quota reservation and reconciliation against actual stored object
  metadata, private bucket policies, short-lived download links, deletion and
  abandoned-upload cleanup.
- Do not expose signed upload URLs or enable direct-to-bucket client uploads
  based only on these helpers.

## Rollout

This is a backend library and unit-test change only. It adds no API route,
database migration, storage policy, environment variable, deployment or live
Supabase operation. It is safe to merge only after the dependency PRs are
reviewed in order and CI passes.
