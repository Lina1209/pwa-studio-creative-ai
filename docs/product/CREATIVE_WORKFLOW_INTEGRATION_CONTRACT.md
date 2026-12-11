# Provider-neutral creative workflow integration contract for PWA Studio

**Status:** architecture guidance only. This document does not authorize provider selection, credentials, paid requests, migrations, deployment, or production changes.

## 1. Architecture decision

PWA Studio owns the creative workflow and remains the source of truth for:
- authenticated identity and owner-scoped permissions;
- canonical characters, projects, scenes, media assets, and private storage;
- consent, content safety, rights declarations, moderation, and publication;
- quotes, PWA credit reservations, provider spend budgets, settlement, refunds, and reconciliation.

External services are replaceable execution adapters only. No provider may become the source of truth for PWA Studio users, characters, assets, billing, or permissions.

Kati (Кати / Катарина) remains an independent assistant runtime with its own identity, memory, dialogue policy, authentication, and conversational voice configuration. Batch speech synthesis or rendered talking-avatar video must never be represented as live two-way conversation or silently replace Kati's configured voice.

## 2. Existing repository capabilities to reuse

| Need | Existing backend capability | Integration rule |
|---|---|---|
| Browse private media | `GET /api/media` | Reuse canonical asset IDs; never expose storage paths |
| Upload private media | `POST /api/media/upload` | Ingest generated outputs through the existing private-media path |
| Read/update media metadata | `GET/PATCH /api/media/{asset_id}` | Preserve server-owned provenance; do not store credentials or signed URLs |
| Browse/create characters | `GET/POST /api/characters` | Reuse canonical owner-scoped character records |
| Attach/detach visual references | Character reference endpoints | Reuse ownership checks and existing image-reference relation |

Do not create duplicate character, media, or reference-link tables. A category label such as `voice` or `background` does not itself implement a reusable voice profile or studio preset.

## 3. Canonical creative workflow

1. The user selects an existing character or creates a new one.
2. The user selects private image references; the backend verifies ownership and MIME type.
3. The user selects a background/set asset. Until a dedicated preset entity exists, it remains a normal private media asset.
4. The user selects a voice profile or supplies an audio track. Voice profiles require their own schema, consent, rights evidence, and assignment API before they can be treated as persistent entities.
5. The user chooses a creative operation such as speech, talking-avatar, image editing, or video generation.
6. The backend validates capabilities, current availability, region/account entitlement, input limits, rights, and consent.
7. The backend obtains a fresh quote, reserves PWA credits and provider budget, then creates an idempotent durable job before submission.
8. A webhook or bounded poller resolves the job. Ambiguous outcomes remain held for reconciliation; unknown outcomes must never trigger an automatic refund.
9. Validated outputs are copied to private storage as new canonical assets. Originals are not overwritten; provenance and source relationships are retained.
10. Settlement uses authoritative provider/job evidence. Estimates must be labelled as estimates, not provider-reported actual usage.

## 4. Provider-neutral adapter contract

Proposed interfaces are conceptual; do not add provider-specific code to browser bundles.

- `ProviderCatalog.list(capability, filters)`: normalized capability metadata without secrets.
- `ProviderCatalog.get_model(model_id)`: current model details and supported parameter schema.
- `ProviderQuotes.quote(model_id, normalized_input)`: fresh price quote; missing, stale, or ambiguous prices fail closed.
- `CreativeProvider.submit(job, idempotency_key)`: server-side submission only.
- `CreativeProvider.get_status(request_id)`: status lookup for a durable request.
- `CreativeProvider.verify_webhook(headers, body)`: verify callback signatures before processing.
- `CreativeOutputNormalizer.normalize(result)`: validate MIME, size, duration, dimensions, and output reference before private ingestion.

Capability interfaces may include `SpeechProvider`, `AvatarProvider`, `VideoProvider`, and `ImageEditProvider`. The workflow orchestrator composes them. Provider-specific model IDs and raw request payloads must not leak into browser code.

## 5. Normalized job shape

A durable job should refer to PWA Studio IDs, not raw storage paths:

```json
{
  "schema_version": 1,
  "workflow": "talking_avatar",
  "owner_id": "authenticated-server-context-only",
  "character_id": "canonical-character-uuid",
  "reference_asset_ids": ["private-image-asset-uuid"],
  "background_asset_id": "optional-private-background-asset-uuid",
  "voice_profile_id": "optional-profile-id-after-implementation",
  "audio_asset_id": "optional-private-audio-asset-uuid",
  "output": { "aspect_ratio": "9:16", "duration_seconds": 10 },
  "quote_id": "server-issued-quote-uuid",
  "idempotency_key": "server-issued-operation-key"
}
```

The browser must not set owner identity, provider credentials, provider spend, authoritative price, credit amount, storage path, or signed URL. The server derives owner identity from verified authentication and resolves every referenced asset under that owner. This is a conceptual contract, not an accepted API payload.

## 6. Planned entities — not yet migrated

Reuse existing entities first. Add only after confirming the migration chain and reviewing a dedicated migration PR:

- `voice_profiles`: owner scope, display name, source, voice identifier, language/style, rights and consent evidence, availability, optional preview asset. Never store provider credentials.
- `character_voice_assignments`: owner, character, voice profile, purpose, and optional effective dates. Kati's assistant voice remains outside this relation.
- `studio_presets`: owner, display name, background asset, layout/lighting settings, preview asset, and status.
- `creative_jobs`: owner, workflow, provider/model, quote/reservation references, idempotency key, state, request ID, sanitized result metadata, and timestamps.
- `creative_job_assets`: job, asset, role (input/reference/background/audio/output), and creation time.

Every new table requires owner-scoped RLS, appropriate service-role-only writes, foreign keys, uniqueness/idempotency constraints, and migration assertions. No migration should be applied to live Supabase as part of this design document.

## 7. Fail-closed and privacy requirements

- Unknown capability, missing fresh quote, unsupported parameter, unavailable region/account, or missing rights/consent blocks work before spend.
- Authorize every character, reference, background, audio, project, and scene asset on the server.
- Never expose permanent upstream URLs as canonical asset URLs.
- Keep credentials and raw provider request/response payloads server-side; redact logs.
- Reserve user credits and provider budget before paid work.
- Make submissions and webhook handling idempotent.
- Release reserves only after a definitive failure. Hold ambiguous timeouts for owner reconciliation.
- Validate output signatures and metadata before private storage ingestion.
- Require explicit, revocable consent for real-person likeness and voice cloning, with deletion controls and audit events.
- Keep public publishing disabled until ownership, rights, moderation, RLS, and abuse controls are complete.

## 8. Implementation order

1. Complete and review the existing wallet/financial foundation.
2. Keep the current image generation path as the reference implementation for quote, reserve, job, private asset, settlement, and reconciliation.
3. Add shared provenance to every future generated-media path.
4. Add capability discovery and quote-only interfaces with no paid submission.
5. Implement one additional provider-neutral capability behind feature flags, with mocks and contract tests.
6. Add persistent voice profiles/studio presets only with explicit schema and consent design.
7. Enable paid jobs only after idempotency, spend limits, reconciliation, observability, and owner-scoped access tests pass.

This contract preserves the useful compositing, adapter, wallet, consent, and durable-job architecture without selecting or endorsing any particular external provider.
