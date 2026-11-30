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

## DDoS and abusive-traffic protection

DDoS means **Distributed Denial of Service**: many devices or networks send traffic to overwhelm a site or one of its dependencies. Application rate limits help with abuse, but they cannot by themselves absorb a large network-layer flood. Protection must be layered.

### Edge / network layer (before Render receives traffic)

- Put a reputable CDN/WAF in front of the application and enable managed DDoS mitigation, bot challenges, reputation/risk rules, and request-size limits.
- Ensure the origin cannot be reached around the edge: restrict origin ingress where the hosting platform supports it, or use authenticated origin access / a private origin. A DNS-only proxy is not enough if the public Render hostname remains directly reachable.
- Keep static assets and public read-only pages cacheable at the edge; never cache authenticated responses, private media, account pages, or API responses containing personal data.
- Add emergency controls: temporary challenge mode, narrow path-specific blocks, and a documented rollback/disable procedure. Avoid broad rules that could lock out legitimate creators.

### Application / API layer

- Apply distributed, shared rate limits at the edge or in a shared store; per-process in-memory counters are insufficient when multiple instances are running.
- Use separate limits for anonymous traffic, authenticated reads, login/token attempts, AI generation, media upload, and expensive admin endpoints. Key limits by a combination of IP/network risk and verified account identity; do not rely on IP alone.
- Enforce concurrent request caps, bounded request bodies, upload timeouts, pagination limits, and backpressure. Reject oversized bodies before buffering or parsing them.
- Protect expensive AI/provider operations with per-account quotas, global concurrency ceilings, queue admission limits, idempotency, and a circuit breaker. Do not retry storms against a failing provider.
- Add login abuse controls: progressive delays, credential-stuffing detection, generic responses, and safe recovery throttles. Do not lock out an entire shared IP range automatically.
- Return 429 with a safe Retry-After value for rate-limited clients; use 503 with controlled retry guidance when the service is overloaded. Avoid exposing infrastructure details.

### Database / storage / cost protection

- Use connection pooling and strict query timeouts; cap concurrent database work and avoid unbounded list queries.
- Keep private buckets private; never let a traffic spike create public object access or mass signed-URL generation.
- Add per-user storage quotas, upload concurrency limits, daily upload budgets, and global storage/egress alarms.
- Apply spend alerts and hard provider-side limits where available. A DDoS or bot attack must not be able to trigger unlimited paid AI calls.

### Monitoring and response

- Monitor request rate, 4xx/5xx rates, latency, bandwidth, origin saturation, database connections, queue depth, provider spend, upload volume, and top paths/ASNs.
- Alert on sudden traffic spikes and cost anomalies; preserve privacy and never log bearer tokens, passwords, signed URLs, or raw media.
- Maintain an incident playbook: identify affected layer, enable edge mitigation, protect expensive endpoints, pause new generation admission if needed, preserve existing user data, communicate status, and restore gradually.
- Test with controlled load tests against a staging environment only. Do not run stress tests or simulated floods against production.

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
- Rate-limit correctness across multiple application instances, spoofed forwarding headers, burst traffic, account/IP keying, and fail-open/fail-closed behavior when the shared limiter is unavailable.
- Staging load tests for API, database, storage, and queue saturation; never flood production.
- Disposable Supabase project plus private test bucket round-trip; never use production for parser experiments.
- Security review of sandbox/container isolation, dependency pinning, patch cadence, and operational kill switch.
- Verify that the public Render origin cannot bypass the edge/WAF before claiming DDoS protection is active.

## Current release status

This contract is not an implementation. The current upload endpoint still performs signature checks only. Full parser isolation, malware scanning, quarantine promotion, moderation integration, quotas, shared rate limiting, CDN/WAF/origin protection, monitoring, incident playbook, and disposable Supabase end-to-end validation remain release blockers. No DDoS mitigation is currently claimed as enabled by this document.