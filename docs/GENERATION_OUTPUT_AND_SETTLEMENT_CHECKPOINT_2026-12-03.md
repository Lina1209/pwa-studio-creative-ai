# Generation output validation and settlement checkpoint — 2026-12-03

## Implemented in this slice

### Provider output validation
- Validates file signatures rather than trusting provider MIME declarations or filenames.
- Checks signature, declared MIME, requested modality, and modality-specific byte caps.
- Supports PNG/JPEG/GIF/WebP, MPEG/WAV/OGG/FLAC, MP4/WebM, and binary glTF.
- Generates deterministic owner/job-scoped object keys from SHA-256; provider filenames never become storage paths.
- Does not create public URLs or write to Storage.

### Exact-usage settlement calculation
- Requires a provider-confirmed terminal state and non-estimated usage.
- Uses the immutable tariff snapshot and provider-reported usage.
- Separately records provider cost in micro-USD and customer charge in credits.
- Captures only the measured customer credits when within the reserved hold.
- Rejects usage above the hold; it does not overdraw, silently charge extra, or invent a top-up.
- Releases only confirmed failed/cancelled jobs with zero billable usage.
- A failed job with billable usage requires reconciliation; unknown outcomes never settle.
- Exact settlement replay is accepted; changed replay data is rejected.

## Deliberately not connected

- No concrete provider adapter or output downloader.
- No Storage upload, bucket policy, signed URL, media_assets insert, or public access.
- No Supabase settlement repository/RPC or transactional DB implementation.
- No wallet mutation, payment, refund, tariff activation, or customer price selection.
- No worker runner, FastAPI route, Render deploy, or provider invocation.

The contracts and tests are code preparation only. Live Supabase and Render are unchanged. Proposed SQL remains unapplied. A real settlement implementation must transactionally persist immutable usage/price evidence and invoke the wallet capture/release RPC exactly once under a unique settlement key. Private media writes must complete before the generation job is marked succeeded; failed persistence must retain a recoverable state without charging twice.
