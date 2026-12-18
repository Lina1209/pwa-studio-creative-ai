# Doitong creative workflow integration contract for PWA Studio

**Status:** design contract only, isolated research branch. No schema migration, provider credentials, provider calls, wallet writes, deployment, or production changes.

## 1. Architecture decision

Doitong is an optional provider gateway behind PWA Studio's backend. It is not the source of truth for characters, voices, backgrounds, projects, media, identity, billing, or user permissions.

PWA Studio remains authoritative for:
- authenticated owner identity and ownership checks;
- canonical character records;
- canonical media assets and private storage;
- project/scene relationships;
- quotes, credit reservations, provider budgets, settlement, refunds, and reconciliation;
- consent, content safety, and publication permissions.

Kati (Кати / Катарина) remains a separate assistant runtime. Doitong may supply an optional TTS rendering operation for user-created content, but must never change Kati's identity, memory, dialogue engine, or conversational voice profile. A rendered talking-avatar clip is not live conversational audio.

## 2. Existing repository capabilities to reuse

Verified in the current repository default branch:

| Need | Existing backend route/service | Integration rule |
|---|---|---|
| Browse private media | `GET /api/media` → `media_service.list_media` | Reuse canonical asset IDs; never expose storage paths |
| Upload private media | `POST /api/media/upload` → `media_upload_service.upload_media` | Upload generated outputs through the existing private-media path |
| Read/update media metadata | `GET/PATCH /api/media/{asset_id}` | Use safe metadata; do not store provider secrets or signed URLs |
| Browse/create characters | `GET/POST /api/characters` → `character_service` | Reuse canonical owner-scoped character records |
| Attach/detach visual references | `POST/DELETE /api/characters/{character_id}/references/{asset_id}` | Reuse existing unique owner/character/asset link |
| Browse character references | `GET /api/characters/{character_id}/references` | Use only assets owned by the authenticated user |

Existing schema includes `characters`, `media_assets`, and `character_media_references`. The character service validates ownership of both the character and reference asset and accepts image references only. Do not create a second character table, media table, or reference-link table for Doitong.

Important gaps found:
- There is no verified persistent `voice_profiles` table or voice assignment API yet.
- There is no verified reusable `background_sets` / `studio_presets` table or endpoint yet.
- The existing character reference relation is specifically for image assets; it should not be overloaded with voice or background semantics.
- Media metadata supports categories such as `background`, `voice`, `audio`, and `reference`, but category labels alone do not implement a reusable voice profile or studio preset.

## 3. Canonical creative workflow

1. User selects an existing character from the existing Character Library (or creates one).
2. User selects an existing private image asset as a character reference. The backend checks ownership and image MIME type, then links the asset using the existing reference endpoint.
3. User selects a background/studio asset from the private Media Library. Until a dedicated preset entity exists, it remains a normal media asset with category `background`; a UI may offer named local presets, but must not imply they are persisted reusable entities unless saved.
4. User selects a voice profile. This is a planned entity, not an existing production feature. Until its schema, rights, and assignment API are implemented, the prototype may show provider candidates as disabled choices only.
5. User supplies text or an audio asset. TTS, when enabled, produces an audio job/output; it does not silently alter the character's canonical voice.
6. User requests talking-avatar/lip-sync or video generation. The backend obtains a fresh provider quote and verifies model availability, regional entitlement, content/consent, spend ceiling, and wallet balance.
7. Backend reserves PWA credits and provider budget before provider submission. Durable job uses an idempotency key and stores a minimal sanitized provider request snapshot. Ambiguous timeouts remain held for owner reconciliation; never automatically refund an unknown provider outcome.
8. Successful outputs are uploaded to private storage as new canonical media assets. Existing originals are never overwritten. The new asset links back to its parent/source assets and project/scene context.
9. Backend settles actual cost and credits from authoritative provider/job data. The UI reports actual charged credits, not catalog estimates.

## 4. Provider-neutral backend contract

Proposed interfaces (names are conceptual; do not add provider-specific code to frontend):

- `ProviderCatalog.list(capability, filters)` — normalized capability metadata, with no secrets.
- `ProviderCatalog.get_model(model_id)` — current model detail and supported parameter schema.
- `ProviderQuotes.quote(model_id, normalized_input)` — live provider quote; unknown/missing prices fail closed.
- `CreativeProvider.submit(job, idempotency_key)` — server-side submission only.
- `CreativeProvider.get_status(provider_request_id)` — poll a durable request.
- `CreativeProvider.verify_webhook(headers, body)` — verify signature before accepting callback.
- `CreativeOutputNormalizer.normalize(result)` — validate MIME, size, duration, dimensions, and output URL/reference before private ingestion.

Provider adapters should implement capability interfaces such as `SpeechProvider`, `AvatarProvider`, `VideoProvider`, and `ImageEditProvider`. The workflow orchestrator composes them; no Doitong-specific model IDs should leak into browser code.

## 5. Normalized job shape

A job should refer to PWA Studio IDs, not raw storage paths:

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
  "script": "optional-user-approved-script",
  "output": { "aspect_ratio": "9:16", "duration_seconds": 10 },
  "provider_selection": { "provider": "doitong", "model_id": "server-allowlisted-id" },
  "quote_id": "server-issued-quote-uuid",
  "idempotency_key": "server-issued-operation-key"
}
```

The browser must not set `owner_id`, provider credentials, provider spend, credit amount, authoritative price, storage path, or signed URL. Server derives owner from verified auth and resolves every asset ID under that owner. The JSON above is a conceptual contract, not an accepted API payload.

## 6. Planned data model — not yet migrated

Reuse existing entities first. Add only the minimum missing concepts after confirming the current database migration chain and reviewing a migration PR:

- `voice_profiles`: owner scope, display name, source/provider, provider voice identifier, language, style, rights/consent evidence, availability status, optional preview asset ID. Never store provider credentials here.
- `character_voice_assignments`: owner, character ID, voice profile ID, purpose (narration/dialogue/assistant-independent), optional effective dates. A character may have multiple named voice uses; Kati's assistant voice is explicitly outside this relation.
- `studio_presets`: owner, display name, background asset ID, optional overlay/lighting/layout settings, preview asset ID, status. The background itself remains a canonical media asset.
- `creative_jobs`: owner, workflow, provider/model, quote/reservation references, idempotency key, state, provider request ID, sanitized result metadata, timestamps. Reuse the existing financial reservation and reconciliation services; do not duplicate the wallet ledger.
- `creative_job_assets`: job ID, asset ID, role (input/reference/background/audio/output), created timestamp. This relation supports provenance and reuse without copying files.

Every new table must have owner-scoped RLS, service-role-only writes where appropriate, foreign keys, uniqueness/idempotency constraints, and integration assertions. No migration should be applied to the live Supabase project as part of this research PR.

## 7. Fail-closed requirements

- Unknown model, missing live quote, unsupported parameter, unavailable region/account, or missing provider rights => block before spend.
- Resolve and authorize every character, reference, background, audio, and project asset on the server.
- No public or permanent provider URL is exposed as the canonical asset URL.
- Provider credentials remain backend-only.
- Quote and reserve PWA credits before paid work; provider budget reservation is separate.
- Duplicate retries with the same idempotency key return the same job; conflicting payloads return a conflict.
- Definitive pre-acceptance rejection releases reservations; ambiguous timeout remains pending for reconciliation.
- Validate output MIME, size, duration, and ownership before private storage ingestion.
- Never overwrite original user assets; outputs are new derived assets.
- Provider webhooks require signature verification and replay protection.
- Keep user-visible model availability and prices separate from research fixtures.

## 8. Delivery sequence

1. **Read-only mapping (this document):** reuse existing character/media APIs and identify missing voice/preset/job entities.
2. **Contract tests:** prove owner isolation, invalid asset rejection, idempotency, quote-required fail-closed behavior, no Kati voice mutation, and no frontend secrets.
3. **Schema proposal:** add only the minimum voice/preset/job relations in a new isolated migration PR, with SQL assertions. Do not apply to production.
4. **Mock provider adapter:** exercise quote → reserve → submit → poll → private asset ingest → settle/reconcile using deterministic fixtures only.
5. **UI integration:** connect the prototype to existing character/media APIs, then add voice/preset pickers only after their backend contracts exist.
6. **Real provider pilot:** only after explicit approval, current terms/privacy review, regional entitlement check, owner-configured backend key, live quote, and spend cap.

## 9. Non-goals for this branch

No provider key setup, real Doitong calls, paid generation, live database migrations, production deployments, public model activation, Kati voice changes, or changes to the primary/mirror Supabase projects.
