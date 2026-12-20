# Doitong provider evaluation for PWA Studio
Date: 2026-12-11
Status: research/design only; no provider credentials, paid API calls, migrations, deployments, or production changes.

## Executive decision

Treat Doitong as an optional multi-provider gateway and a reference for creative-workflow UX, not as the platform foundation and not as a replacement for Kati. Kati (Кати / Катарина) remains an independent PWA Studio assistant with its own identity, memory, dialogue policy, authentication, and voice profile. Doitong may be selected as one speech/avatar/video provider behind PWA Studio's provider-neutral backend interfaces.

Do not couple user credits to Doitong API credits. PWA Studio's existing wallet remains authoritative (1 PWA Studio credit = USD 0.01); quote, reserve, settle/release, reconciliation, and refunds remain in PWA Studio.

## What the public catalog verifies

The Doitong API model catalog currently advertises 1,496 models across 21 categories and 84 labs. The relevant categories include text-to-speech (60 models), lip-sync/avatars (65), text-to-video (126), image-to-video (152), video-to-video (147), image editing (376), and background removal (19). Counts are catalog claims and may change; they are not proof that every model is enabled for every account or region.

Official catalog: https://doitong.com/developers/models
API docs: https://doitong.ru/developers
Pricing docs: https://doitong.ru/developers/docs/pricing

### Candidate model IDs and published API prices

These are published list prices observed in the API pricing/catalog pages, not measured PWA Studio costs and not an offer/guarantee of availability.

| Capability | Model ID | Published price basis | PWA Studio use |
|---|---|---:|---|
| Talking portrait / avatar | `kling-video/ai-avatar/v2/pro` | $0.115 per second of input audio | Animate a portrait with a supplied voice track; evaluate as a talking-avatar path |
| Lip sync | `sync-lipsync/v3` | $8.00 per minute of output video | High-cost specialist option; do not make default |
| Text-to-video | `blackforestlabs/flux-3-max/text-to-video` | from $0.0425 per output second | Short scene generation candidate |
| Text-to-video | `alibaba/wan-3.0/text-to-video` | from $0.05 per output second | Budget-oriented short scene candidate |
| Image-to-video | `blackforestlabs/flux-3-max/image-to-video` | from $0.0425 per output second | Animate an approved still/background |
| Image-to-video | `alibaba/wan-3.0/image-to-video` | from $0.05 per output second | Animate a still |
| Reference-to-video | `bytedance/seedance-2.0/fast/reference-to-video` | from $0.113 per output second | Evaluate reference-guided identity/style continuity |
| Background removal | `bria/background/remove` | from $0.018 per request (published starting price) | Create transparent subject cut-outs for compositing |
| TTS | `elevenlabs/tts/eleven-v4` | $0.08 per 1,000 characters | Premium expressive narration candidate |
| TTS | `minimax/speech-2.8-hd` | $0.10 per 1,000 characters | Alternative high-quality TTS candidate |

Pricing source: https://doitong.ru/developers/docs/pricing
Catalog source: https://doitong.com/developers/models

The public API price page shows model-specific billing units and parameter-dependent prices. It states that 1,000 Doitong API credits = USD 1, and that API balance is separate from credits in Doitong apps. The API price is charged when a request is accepted according to the published documentation. Always call the model details/quote endpoint immediately before a real request; never hard-code the table above as a live invoice.

## Important distinction: "background studio" is a workflow, not a single API feature

The public catalog supports the building blocks for a studio-like result, but the API catalog does not prove that one model call creates an arbitrary custom studio, voice, wardrobe, background, and fully edited finished video together.

Recommended compositing workflow:
1. Choose a saved character or upload a user-authorized portrait.
2. Optionally remove the background using a background-removal model.
3. Create or select a background/set image (office, kitchen, news desk, classroom, beach, nature, fantasy set, product stage).
4. Composite the subject and set as a still image; keep a reusable set/scene preset in PWA Studio.
5. Generate speech using a separately selected TTS provider or a user-supplied audio track.
6. Generate talking-avatar/lip-sync video from portrait + audio.
7. Optionally use image/reference-to-video for camera movement or scene animation.
8. Assemble clips, audio, captions, and transitions in PWA Studio's own editor/export pipeline.

The actual quality of subject preservation, hand/face artifacts, lip-sync alignment, audio duration limits, and background edge quality must be tested with approved sample assets. Keep a still-image compositing fallback if the video model cannot preserve identity.

## PWA Studio architecture recommendation

Add a provider adapter boundary rather than calling Doitong from browser code:

- `SpeechProvider`: voices/languages, estimate, synthesize, result metadata.
- `AvatarProvider`: portrait + audio -> talking video; estimate, submit, poll/webhook, cancel if supported.
- `VideoProvider`: text/image/reference-to-video jobs; estimate, submit, poll/webhook.
- `ImageEditProvider`: background removal and image edits.
- `ProviderCatalog`: normalized model capability schema, provider/model ID, supported inputs, output types, language/voice metadata, duration/resolution limits, price unit, price mode, availability timestamp, terms/rights flags.
- `CreativeWorkflow`: orchestrates character + set + voice + avatar + edit stages, persisting each stage as a durable job and asset.

Each adapter must expose a server-side estimate/quote step and return a normalized cost breakdown. Provider API keys remain in backend secrets only. The browser sees normalized catalog data and user-facing prices, never upstream credentials or raw provider request payloads.

### Wallet and reliability contract

1. Validate user ownership, content policy, file type/size/duration, and consent.
2. Obtain fresh provider quote/model metadata; reject unknown or stale pricing.
3. Calculate PWA Studio credits using the current price version and USD-cent unit, rounding up.
4. Reserve user credits atomically and reserve provider spend against provider/day/month budgets.
5. Persist a durable job with a PWA Studio idempotency key before provider submission.
6. Submit once; store upstream request ID without exposing it to the client.
7. Complete via webhook or bounded polling; make callback handling idempotent.
8. Copy output to private Supabase Storage; verify file signature and metadata; create owner-scoped media asset.
9. Settle credits using reconciled actual cost; release only when failure is definitive. Ambiguous timeout keeps reservation held for owner reconciliation.
10. Retain provider request/response metadata only after redaction; never log prompts, voice samples, signed URLs, API keys, or personal media.

The existing PWA Studio wallet is authoritative. Never accept Doitong app credits as a substitute for user balance. Because Doitong documents debit on request acceptance, a timeout after acceptance must be treated as ambiguous until the upstream request status and billing are reconciled.

## Kati identity and voice boundary

- Kati remains the PWA Studio assistant, not a Doitong avatar/account.
- Preserve her current personality, dialogue system, memory, safety rules, and independent chat endpoint.
- Keep Kati's selected voice ID and voice-provider mapping in a protected server-side configuration, separate from user-created character voices.
- A Doitong voice may be tested as an optional TTS engine, but it must not silently replace Kati's chosen voice.
- Live conversational speech (speech recognition + low-latency response + streaming TTS) is a separate capability from batch TTS and rendered talking-avatar video. Do not assume a batch avatar endpoint provides real-time two-way conversation.
- Voice cloning and real-person likeness use require explicit, revocable consent, private samples, deletion controls, and audit events.

## Cost illustrations (provider cost only)

At the published starting prices:
- 10-second FLUX 3 Max video: about $0.425 (about 43 PWA Studio credits before platform margin).
- 10-second Wan 3.0 video: about $0.50 (about 50 credits before margin).
- 10-second Kling Avatar 2.0 Pro using 10 seconds of input audio: about $1.15 (about 115 credits).
- One minute of Sync Lipsync 3 output: $8.00 (about 800 credits); clearly premium and unsuitable as a default.
- 1,000 characters Eleven v4 TTS: $0.08 (about 8 credits).
- 1,000 characters MiniMax Speech 2.8 HD: $0.10 (about 10 credits).

These examples assume the listed unit is the only billed input. Parameter-dependent pricing, retries, storage, taxes, FX, platform margin, and provider-side adjustments may change the final price. PWA Studio must use a live quote rather than these illustrations.

## Staging evaluation matrix

No paid provider test has been run as part of this research. Before integration, run only with an explicitly funded, isolated test account and a strict spend cap. Start with catalog/model metadata calls, which are documented as read-only.

| Test | Acceptance criteria |
|---|---|
| Russian TTS | Native-sounding Russian, correct stress/pronunciation, stable voice identity, controllable pauses/speed |
| Talking portrait | Lip sync acceptable on Russian speech; face/identity stable; no major mouth/teeth artifacts |
| Studio background | Hair/shoulder edges clean; subject and set can be reused; portrait proportions preserved |
| Character continuity | Same character remains recognizable across at least 3 scenes and outfits |
| Video scene | Output duration, resolution, fps, audio, watermark and generation time match quote/model metadata |
| Webhook/poll | Duplicate callback cannot settle twice; restart-safe recovery; provider request ID traceable |
| Storage | Output copied to private owner-scoped bucket; no permanent public URL |
| Cost | Quote matches provider debit; failed/ambiguous calls reconciled; user charge never exceeds approved quote without a new confirmation |
| Rights/privacy | Commercial-use terms verified per underlying model; consent and deletion flows work |

## Risks and go/no-go

- **Account/region availability:** catalog visibility does not guarantee account-level access, Kazakhstan availability, or stable model IDs.
- **Terms and data transfer:** Doitong may route media to underlying model vendors. Review data processing, retention, cross-border transfer, commercial rights, and model-specific terms before sending user portraits or voice samples.
- **Pricing:** model prices are dynamic; quote immediately before each request and enforce hard spend limits.
- **Product UI vs API:** Doitong Studio subscriptions and API balance are separate products/billing systems. Do not assume a Studio subscription includes API credits or vice versa.
- **Reliability:** use durable jobs and reconciliation; do not rely on a long-running HTTP request for video/avatar generation.
- **Vendor lock-in:** keep model catalog IDs and provider-specific payloads inside adapters; persist normalized job/asset metadata in PWA Studio.

Go/no-go recommendation: proceed with a read-only catalog ingestion prototype and an offline UI/workflow design. Do not add a production provider key, perform paid generation, deploy, or modify live Supabase until the user explicitly authorizes an isolated funded test and the provider terms/region are reviewed.

## Next implementation tasks (safe, non-production)

1. Add a read-only catalog sync script that downloads model metadata into a local/generated JSON fixture; do not call paid `quote`/run endpoints.
2. Normalize only the selected categories: TTS, lip-sync/avatar, text/image/reference-to-video, background removal, image editing.
3. Add a provider comparison page/feature flag with capability, accepted inputs, output, price unit/mode, and "availability not verified" state.
4. Add workflow UX wireframe: Character → Set/Background → Voice → Talking Avatar → Edit/Export.
5. Add contract tests using fixtures and fake provider responses; assert no network generation call and no secrets in frontend bundle.
6. Keep Kati's existing identity and voice configuration untouched.


## Interactive UI prototype
A standalone, dependency-free prototype is available at `prototypes/doitong-creative-studio.html`. It demonstrates character selection, reusable virtual sets/backgrounds, separate voice selection, text/language/tone inputs, video formats, a step-by-step workflow preview, and a deliberately non-priced estimate placeholder. The action button only assembles a local plan; it makes no network calls and cannot spend provider credits. This is a prototype, not a production page and not connected to authentication, wallet, media library, or providers.


## Machine-readable research fixture (not runtime configuration)

A normalized, static candidate catalog is stored at `prototypes/doitong-model-catalog.fixture.json`. It preserves capability, billing unit, published reference price, provenance, and explicit `availability: unverified` / `enabled_for_users: false` flags. Every entry requires a live server-side quote. Missing or unknown pricing must fail closed. The fixture is for design and validation only: it does not register a provider, expose a model in the user interface, or make network calls. Kati's voice profile is deliberately unbound and remains outside this catalog.
