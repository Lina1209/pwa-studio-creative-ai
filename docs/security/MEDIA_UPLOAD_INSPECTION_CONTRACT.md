# Media upload inspection contract

Status: design-only. This document does not enable a scanner, change production upload behavior, or add dependencies.

## Current boundary

The upload API currently enforces authentication, owner scoping, a 50 MiB byte limit, an allowlist of declared media types, basic magic-byte checks, and an immutable bounded snapshot. These checks establish that the uploaded bytes begin with a supported signature; they do **not** prove that the complete file is well-formed, safe to decode, free of malware, or safe to publish.

## Required inspection pipeline before production activation

1. **Receive into quarantine** — write only to a private, non-public quarantine prefix/bucket. Never expose a preview, download, signed URL, or gallery entry while inspection is pending.
2. **Bounded structural parsing** — run parsers in a separate process/container with no network, read-only filesystem except a size-limited scratch directory, CPU/memory/time limits, and a hard output limit. The API process must not decode untrusted media.
3. **Format-specific limits**
   - Images: dimensions, total pixels, frame count, aggregate decoded pixels, metadata size, color/profile complexity; reject malformed/truncated images and decompression bombs.
   - Audio: duration, sample rate, channels, codec/container consistency, metadata size; reject malformed streams and excessive duration.
   - Video: duration, dimensions, frame rate, stream count, codec/container consistency, metadata size; reject malformed containers and pathological decode complexity.
4. **Malware inspection** — scan quarantined bytes with a maintained scanner where available. A missing, unavailable, timed-out, or indeterminate scanner result must fail closed for publication.
5. **Moderation** — apply the platform's content-safety policy after structural validation; keep scanner and moderation outcomes distinct.
6. **Promotion** — only a fully inspected and approved object may be copied/promoted into the canonical private media namespace and receive a normal media_assets record.
7. **Cleanup** — quarantine objects that fail, expire, or lose their owning request must enter a retryable, fenced cleanup queue. Never delete a canonical object based only on client-supplied paths.

## State model

`received -> quarantined -> structurally_validated -> malware_clear -> moderation_approved -> promoted`

Any failed or indeterminate stage transitions to `rejected` or `inspection_unavailable`; neither state is downloadable or publishable. Retryable infrastructure failures retain the object in quarantine with bounded retry policy. The UI should show a neutral pending/rejected status and never expose internal scanner details.

## Non-negotiable implementation constraints

- Do not install a parser/scanner in the web API process and do not execute FFmpeg/ImageMagick on the request thread.
- Do not fetch remote URLs from media metadata or parser output.
- Do not trust filename extensions, browser MIME, EXIF, embedded thumbnails, or client-supplied moderation labels.
- Do not return quarantine paths, scanner signatures, raw parser errors, or internal object keys to clients.
- Use server-generated object identifiers and immutable snapshots; preserve owner/project binding.
- Enforce per-user quotas, concurrent inspection limits, and global backpressure before accepting large workloads.
- Keep an auditable, privacy-minimizing event trail with no raw media bytes, secrets, signed URLs, or bearer tokens in logs.

## Required tests and release gates

- Malformed/truncated files for every accepted format.
- Image pixel/frame bombs; audio/video duration and stream-count limits.
- Parser timeout, crash, memory exhaustion, scanner unavailable, scanner timeout, and indeterminate result.
- Quarantine isolation: no list, preview, download, gallery, or public URL before promotion.
- Cross-owner/project binding, retry idempotency, duplicate submission, and cleanup races.
- Disposable Supabase project plus private test bucket round-trip; never use production for parser experiments.
- Security review of sandbox/container isolation, dependency pinning, patch cadence, and operational kill switch.

## Current release status

This contract is not an implementation. The current upload endpoint still performs signature checks only. Full parser isolation, malware scanning, quarantine promotion, moderation integration, quotas, and disposable Supabase end-to-end validation remain release blockers.