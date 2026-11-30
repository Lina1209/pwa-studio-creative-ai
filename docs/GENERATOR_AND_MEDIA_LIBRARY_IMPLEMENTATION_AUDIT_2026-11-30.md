# Generator and media-library implementation audit
Date: 2026-11-30
Scope: source comparison between current `main` and candidate `feature/studio-generators-foundation`, plus `feature/private-image-reference-proxy`.
Status: read-only source audit and documentation. No app code, database, Storage, secrets, user media or deployment changed.

## Executive summary

The main branch is still primarily a creative workflow shell: prompt drafting and Kati are connected, but image/video/music/speech generation and a persistent generated-media gallery are not present as a complete end-to-end API in the inspected main route file. The candidate generator branch contains substantial UI and backend implementation for image, video, music and speech, plus image gallery, collections, favorites, versions and character references. Those candidate features are **not production features on main** and have not been proven against live provider APIs or the actual production Supabase project.

The candidate work is a meaningful foundation, not a finished multi-modal studio. It needs integration, concurrency/billing hardening, privacy policy integration and real staging tests before release.

## 1. Main vs candidate capability matrix

| Capability | Main branch inspected | Candidate generator branch inspected | Assessment |
|---|---|---|---|
| Prompt drafting | POST /api/prompts | Present | Main-connected text feature |
| Kati text assistant | POST /api/chat | Present | Main-connected text feature; not speech |
| Image generation | No route found in main API file | Estimate + generation route and provider adapter | Candidate only; no production proof |
| Video generation | UI describes preparation only; no generation route found in main API file | Estimate + asynchronous job start/status routes and provider adapter | Candidate only; provider operation/polling/storage must be staging-tested |
| Music generation | No generation route found in main API file | Estimate + generation route and Lyria adapter | Candidate only; generation runs in request path |
| Speech/TTS | No generation route found in main API file | Estimate + generation route and Gemini TTS adapter | Candidate only; generation runs in request path |
| Image gallery | No backend image gallery route found in main API file | Owner-only saved-image listing | Candidate only |
| Image favorites | Not found on main | Owner-scoped favorite endpoint | Candidate only |
| Image collections | Not found on main | Owner-scoped collection endpoints | Candidate only |
| Image version groups | Not found on main | Owner-scoped version group endpoints | Candidate only |
| Character library | Main Mini Cinema UI has character workflow, but no verified generator character API in main route file | Character CRUD/archive and reference-link routes | Candidate only; reconcile with existing main schema |
| Private image reference | Not found on main | Authenticated API proxy in separate PR branch | Candidate only; real Storage round-trip still needed |
| Full video editor/render/export | Main UI explicitly says real editing/export is not connected | No complete timeline editor or verified scene stitching found in inspected generator UI | Not complete |
| 3D model generation | No verified route or generator service found | No verified 3D generation service found | Not implemented in inspected sources |
| Avatar generation | Image generator can create character portraits; no distinct avatar pipeline verified | No distinct avatar modality or lifecycle verified | Partial image use-case, not a separate avatar product |

## 2. Source evidence

### Current main
- `index.html`: blob `a98e2f8cb0d4a0726081c24145cd66c837832576`.
- `app.js`: blob `e86cb864cc77cc0c12635ea7975c3c29fb8c1f9a`.
- `backend/app/main.py`: blob `ace08435b8c2d8674bf44951d4cf0d50d1654df5`.

Main UI labels the video editor as not yet connected for real editing/export. The create-video view says script generation and rendering are connected at a later stage. The audio workspace contains planned voice/music sections and local recording/player behavior, but the inspected main API route file does not contain image/video/music/speech generation endpoints. Main has prompt and Kati text endpoints.

### Candidate generator foundation
- `index.html`: blob `5747e815e7c37e8c7b6e6fd91fc7932cebdea316`.
- `app.js`: blob `a45bfd177054771ee5600a60266db3488f472658`.
- `backend/app/services/image_service.py`: blob `55bdc757956dc306dc24f1b54bf7657b9a159c6f`.
- `backend/app/services/video_service.py`: blob `c434a4f3bf2d18a6a66686af26f734dacb7a098d`.
- `backend/app/services/music_service.py`: blob `4b19b222fe0d413e7ae5fe7ec75cdaf1974deab7`.
- `backend/app/services/speech_service.py`: blob `d9a3ce07b0eb41f6fd73e0c6c62b1bff26d270a2`.

Candidate UI has image and video forms, local audio/video player, job refresh, audio tabs and generation calls for image/video/music/speech. The browser calls the backend API, not provider APIs directly. Candidate routes include:
- `/api/generation/capabilities`
- `/api/generation/jobs` and per-job get/confirm/cancel
- `/api/generation/image/estimate` and `/api/generation/image`
- `/api/generation/video/estimate`, `/api/generation/video`, and `/api/generation/video/{job_id}`
- `/api/generation/music/estimate` and `/api/generation/music`
- `/api/generation/speech/estimate` and `/api/generation/speech`
- owner-only saved-image, favorite, collection, version and character-reference routes.

## 3. Generator pipeline findings

### Shared strengths
- Generation forms call server-side estimate/quote endpoints before generation.
- The client requires a separate confirmation step for image/video charges.
- Server code checks quote freshness before accepting generation.
- Candidate code uses authenticated owner IDs and private `studio-media` object paths.
- The candidate writes generation jobs and media asset metadata, and has size/MIME checks.
- Image reference proxy branch provides an authenticated server-side binary fetch to avoid browser Storage CORS; this is preferable to making private buckets public.

### Important limitations and risks
1. **Quote reuse check is not an atomic reservation.** Image/music/speech paths check whether a quote was used by querying generation jobs, then create a job. Two concurrent requests can pass the check together unless a database uniqueness/atomic admission constraint exists and is used by these endpoints.
2. **Provider work is not uniformly durable.** Image, music and speech service functions call the provider and upload media in the request path. A server restart, Render sleep, client disconnect or request timeout can interrupt the journey. Video uses an external operation/status pattern, but still needs verified durable job recovery and completion handling.
3. **Provider cost is not a customer credit wallet.** The quoted provider cost and recorded actual cost are not a complete user credit ledger, payment order, refund workflow or creator payout system. Do not treat an estimate as a charge or as proof of final invoice cost.
4. **Prompt text is stored in sensitive metadata.** Image/music/speech generation writes prompt or text into `media_assets.metadata`; owner gallery responses can expose the prompt to the owner. This is appropriate for private owner history but must never be reused as a public creator-card serializer.
5. **Temporary signed URLs are bearer credentials.** Candidate services request signed URLs with a 3600-second lifetime. Anyone who obtains one can use it until expiry. Keep them out of public metadata, logs, analytics, referrers and long-lived browser state.
6. **Signed URL revocation is not immediate.** A policy change does not necessarily revoke an already-issued signed URL. Use short lifetimes, private originals, derivative previews, cache controls and a revocation plan; test actual CDN behavior.
7. **Metadata validation needs deeper verification.** MIME/size checks are useful but do not prove robust file-signature validation, safe decoding, EXIF/audio metadata removal, duration limits or protection against malformed/polyglot files.
8. **Provider adapters and pricing are version-sensitive.** Verify current model availability, region/account eligibility, API tier, limits, billing basis and price review dates in isolated staging. Never infer live availability from a static quote response.
9. **Cleanup is a distributed transaction.** If provider generation succeeds but Storage upload or database metadata insertion fails, cleanup can itself fail. Need an orphan/reconciliation job; do not blindly delete media during repair.
10. **No complete end-to-end test evidence.** Existing unit/mock tests do not prove live Gemini/Lyria calls, actual Storage upload/download, job recovery after process restart, or correct provider billing.

## 4. Media library and creator rights boundary

The candidate image gallery, favorites, collections and version groups are owner-scoped organizational features. They are not public sharing, collaboration or rights-management features.

- Owner gallery may return the owner's full prompt and temporary signed media URL.
- Collections and version groups must remain private unless each asset is separately authorized.
- A character reference link must not grant permission to expose the referenced image, character profile, project or prompt.
- A public image preview must use a dedicated allowlist serializer and a separate derivative. Never reuse the private owner gallery response.
- Original download, prompt display/copy, use as reference, repost, embed, remix and commercial use need independent server-side permissions.
- Do not publish an entire project because one image or video is shared.
- Preserve all existing media and creative examples; no cleanup or destructive migration is part of this audit.

## 5. Integration and release order

1. Select one canonical base branch and reconcile the overlapping generator, image-reference, character, scene-handoff and security PRs. Record exact SHAs.
2. Reconcile migration numbering and schema collisions against the actual applied Supabase migration history. Do not run candidate migrations in production to discover compatibility.
3. Establish atomic quote admission/reservation and a single consistent billing lifecycle before allowing paid generation. Add concurrency tests.
4. Move provider work to a durable job/worker model with leases, heartbeats, idempotency keys, bounded retries, provider-cost reconciliation and orphan recovery. Keep request handlers short.
5. Validate each modality independently: image, video, music, speech. Do not mark a modality ready until real staging provider and Storage round-trips pass.
6. Implement the unified creator permission evaluator and private/public serializer boundary before any public gallery or sharing.
7. Add media-library features only after asset ownership, prompt privacy, version semantics and storage access are reconciled.
8. Treat video editor, scene stitching/export, avatars and 3D as separate projects with their own provider adapters, job lifecycle, storage and QA.

## 6. Required staging tests before any production integration

- Two independent user accounts and an anonymous guest: owner read allowed; cross-account asset/job/collection/character access denied.
- Private Storage bucket: anonymous direct URL denied; owner JWT allowed only by RLS; signed URL expires as expected.
- Prompt privacy: full prompt only appears in private owner history; no prompt, negative prompt, hidden settings, signed URL or object path in public responses.
- Quote concurrency: simultaneous requests using one quote create at most one billable job.
- Provider failure before generation, during polling, after provider success, during upload, after upload and during metadata insert.
- Process restart while a job is processing; lease expiry and idempotent recovery.
- Duplicate browser submit, double tap, retry after timeout and account switching.
- File signature/MIME mismatch, oversized file, malformed image/audio/video, metadata stripping and duration checks.
- Real provider billing record vs estimate and provider invoice reconciliation.
- Per-modality preview/playback/download and deletion/retention behavior.
- Full mobile browser journey on Android, including low memory, backgrounding and network interruption.

## 7. External security references checked

Supabase documents that private-bucket downloads are controlled by Storage RLS or time-limited signed URLs, while public buckets allow anyone with the URL to retrieve assets. Storage operations have their own `storage.objects` policies; table RLS does not automatically protect Storage objects. citeturn481753search0turn481753search1

Supabase also documents that signed URLs remain valid until expiry unless the signing key is revoked (with cache caveats), and that secret/service-role keys bypass RLS and must stay server-side. citeturn481753search4turn481753search5turn481753search9

## Conclusion

The candidate generator work is the strongest available starting point for image/video/music/speech, but it is not yet a verified production generator suite. Main still lacks those end-to-end endpoints. The safe path is to integrate one modality at a time after atomic billing, durable jobs, private Storage, permission evaluation and real staging tests. No user creative content should be deleted or overwritten as part of that work.
