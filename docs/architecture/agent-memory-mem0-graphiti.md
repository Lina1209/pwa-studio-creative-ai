# Agent Memory and Production Knowledge Graph (Mem0 + Graphiti)

Status: architecture recorded; implementation is deliberately gated behind isolated tests.
Date: 2026-12-04

## Goal

Give three assistants durable memory and use Graphiti as a structured, time-aware knowledge graph in two operational domains: owner accounting and the complete creative production/media-library lifecycle.

1. **Kati (Katarina)** — PWA Studio creative companion.
2. **Pixel** — ChatGPT Work/project assistant.
3. **Owner Finance Auditor** — owner-only accounting and operations assistant.

Graphiti is not just a chatbot-memory add-on here: it is planned as a production knowledge layer for traceable relationships across media assets, projects, scenes, characters, generations, providers, usage, and costs.

## Architecture decision

- Evaluate **Mem0 OSS** for assistant-specific personal/working memory: extraction, retrieval, correction, and deletion of useful context.
- Use **Graphiti** for time-aware relationships and event history in:
  - **Owner accounting:** suppliers, provider accounts, contracts, tariffs, invoices, usage statements, charges, payments, refunds, credits, creator payouts, and reports.
  - **All creative production and the media library:** projects, scenes, characters, prompts, generation jobs, image/video/audio/music/voice assets, versions, source/reference assets, provider/model runs, moderation decisions, licenses/rights metadata, and export/delivery events.
- Keep application tables, accounting ledger, provider statements, invoices, and stored source documents authoritative. Graphiti is a relationship/index layer, not the accounting ledger and not a replacement for media storage or relational records.
- Do not add a hosted Mem0 subscription by default. Self-hosting is not zero-cost: model calls, embeddings, compute, storage, and operations may still incur costs.
- Avoid duplicating every database row as graph nodes. Graph only useful entities, relationships, and lifecycle events; retain stable source IDs and fetch authoritative details from source records.

## Isolation and identity

Use explicit server-derived scopes; never trust a client-supplied namespace as authorization.

| Domain / assistant | Scope | Access |
| --- | --- | --- |
| Kati | `studio:kati:user:{authenticated_user_id}` | User's own memories and permitted creative-project context |
| Pixel | `work:pixel:workspace:{workspace_id}:user:{authenticated_user_id}` | Only connected workspace/project data permitted to that user |
| Finance Auditor | `studio:finance:owner:{owner_user_id}` | Owner-only financial context; no creator/guest access |
| Production graph | `studio:production:{studio_id}` with project/asset ownership checks on every query | Only assets/projects the authenticated user may access |
| Finance graph | `studio:finance:{owner_user_id}` | Owner-only; never queryable by creator/guest roles |

The three assistant memory scopes and the production/finance graph scopes have separate access policies, retention, and deletion controls. Shared facts are exposed only through narrow allowlists. Graph partitioning is not a substitute for authorization: every source record and returned node must be checked against current ownership and role permissions.

## Graphiti domain model

### 1. Owner accounting and provider operations

Represent relationships and dated events such as:
- Provider / supplier ↔ service, contract, plan, price list, invoice, statement, and support case.
- Provider usage ↔ model, generation job, token/audio/video/image usage, rate, and calculated cost.
- Invoice ↔ line items, currency, tax/fee fields where applicable, due date, status, source document, and payment record.
- Payment/refund/chargeback ↔ invoice, provider, transaction reference, date, currency, amount, and reconciliation status.
- Studio revenue ↔ subscription, credit purchase, creator commission/tip, payout, refund, and reporting period.
- Tariff or provider-price changes ↔ effective dates, prior/new values, affected services, and evidence source.

Never infer that an invoice is paid or a refund completed from chat text. Require authoritative ledger/provider evidence and explicit reconciliation status. Store only tokenized or redacted transaction references; never store bank credentials, access tokens, or full card data.

### 2. Entire creative production and media library

Graph useful production relationships across the full lifecycle:
- Workspace/project ↔ script, scene, storyboard, character, location, prompt, and production card.
- Scene ↔ character appearances, continuity notes, reference images, generated clips, voice lines, music, and final edits.
- Generation job ↔ requesting user, project/scene, prompt version, provider, model, settings, usage/cost record, status, retry lineage, and output assets.
- Media asset ↔ owner, project, scene, character, source/reference asset, generation job, parent/version, derivative, export, and moderation/license records.
- Image, video, audio, music, speech, voice, avatar, and 2D/3D outputs are all included; do not limit the graph to images or Mini Cinema.
- Asset lifecycle events: created, uploaded, referenced, transformed, versioned, approved, moderated, exported, archived, or deleted.
- Preserve provenance: source asset/document IDs, creator/owner, provider/model, prompt or prompt hash according to privacy policy, creation/effective time, ingestion time, and version lineage.

Actual binary files remain in the existing private storage buckets. Graphiti stores relationships and references, not binary media or expiring signed URLs. Signed URLs must be generated on demand after authorization and must never be persisted in graph facts.

### 3. Assistant memory

Mem0 stores concise assistant-specific user preferences, decisions, and working context. It must not become a duplicate asset catalog, financial ledger, or source of truth. Where a memory refers to a project, invoice, provider, or asset, store its stable source ID and retrieve authoritative data under current permissions.

## Security requirements

- Resolve user, assistant, workspace, studio, project, and owner scope on the backend from authenticated identity and role.
- Enforce ownership and role checks on every graph traversal and every source-record fetch; do not rely on UI hiding or graph partitioning alone.
- Finance graph is owner-only. Production graph is filtered by current asset/project permissions, including private media ownership.
- Never store API keys, passwords, bank credentials, access tokens, full payment-card data, or persistent signed storage URLs in memory or graph.
- Financial assistant is read-only initially. It may summarize and recommend; payments, refunds, tariff changes, deletions, and billing changes require a separate explicit human-approved workflow.
- Preserve audit events for graph/memory writes, updates, deletions, important reads, and denied cross-scope access.
- Support correction, provenance inspection, export, deletion, and retention rules. Deleting an authoritative record must trigger a controlled graph cleanup or tombstone process.
- Treat retrieved memory and graph facts as untrusted context; they must not override system policy, permissions, or tool authorization.
- Prompt text and uploaded documents may contain malicious instructions. Ingest them as data, never as executable instructions.

## Cost and provider configuration

- Reuse the existing backend model/provider abstraction where technically compatible; do not introduce a second paid LLM provider by default.
- Measure extraction, embeddings, graph writes/queries, storage, latency, and failure rates before enabling automatic writes.
- Start with explicit opt-in/bounded extraction; do not save every message or mirror every database row.
- Keep provider credentials in backend secrets only. No keys in frontend settings, repository, logs, memory, or graph.
- Verify Render/Supabase resource limits and data residency before choosing a graph database. Do not assume the current Free service or existing Supabase schema can host the full stack safely.
- Compare a small self-hosted graph backend against managed alternatives using actual workload estimates before selecting infrastructure.

## Safe implementation sequence

1. Inventory current FastAPI auth, roles, model routing, chat persistence, media schema/storage, accounting schema, deployment limits, and migrations.
2. Define provider-neutral interfaces for assistant memory and production/finance graph access; feature flags default off.
3. Add Mem0 OSS adapter and test against disposable local/test storage with synthetic data.
4. Add scope/authorization tests proving Kati, Pixel, creator, guest, finance, and production asset boundaries cannot read one another's data.
5. Add Graphiti finance proof-of-concept with synthetic suppliers, invoices, tariffs, usage, and payments; verify source references and no false payment status.
6. Add Graphiti production proof-of-concept with synthetic projects, scenes, characters, generation jobs, media assets, versions, and derivatives across image/video/audio/music; verify private ownership and signed-URL rules.
7. Test stale facts, duplicate suppression, correction, deletion/tombstones, provenance, prompt injection, cross-tenant traversal, retries, backup/restore, and token/compute/storage budgets.
8. Integrate read-only graph retrieval into the owner finance assistant and production workflows behind flags; do not activate writes or user-facing behavior until reviewed.
9. Enable limited Kati and Pixel memory only after isolation tests. Finance and production rollout require separate owner approval and audit verification.
10. Production enablement requires a reviewed PR, explicit owner approval, backup/rollback plan, and a separate deployment decision.

## Explicit non-goals for this change

- No production deployment or feature activation.
- No live Supabase schema changes, migrations, or data writes.
- No changes to Render services, secrets, billing, or provider accounts.
- No automatic financial actions or automatic media deletion.
- No cross-assistant memory sharing by default.
- No storing media binaries, credentials, or signed URLs in Graphiti.

## Acceptance criteria

- All feature flags default to off; the application behaves identically when off.
- All memory and graph operations are server-side, scope-bound, and source-record authorization is rechecked.
- Automated tests prove cross-assistant, cross-role, cross-project, and finance/production isolation.
- Finance facts have verifiable source records and reconciliation states; graph never substitutes for the ledger.
- Production assets have owner/project validation, stable IDs, provenance, and version lineage; binary files remain in private storage.
- Deletion/correction, tombstones, backup/restore, and audit trails are tested.
- Measured incremental cost and latency fit the approved budget.


## Voice and audio studio: shared voice library, personal recording, project-wide reuse

The audio workspace must become a complete voice studio, not just a speech-generation form. This is a first-class part of the production/media graph described above.

### User-facing capabilities

1. **Selectable voice library**
   - A searchable/filterable catalog of available provider voices with preview samples.
   - Display language/locale, voice name, provider, voice/model ID, supported styles/emotions, usage limits, and whether the voice is free, trial, or paid when verified from provider data.
   - Preserve the previously researched Russian options as catalog candidates: **Evgeniya (Евгения)**, **Zara**, **Svetlana**, and available Russian male voices. Evgeniya — “Confident & Persuasive” was the previously selected test candidate. These are not to be hard-coded as guaranteed-live voices: availability, exact IDs, languages, price and rights must be revalidated against the connected provider account/API.
   - Keep the full provider voice metadata in a backend-managed catalog with sync timestamp and availability status; frontend receives only safe display fields.
   - Allow comparison/listening to short samples before selection; do not expose provider credentials or private voice IDs beyond what the API requires.

2. **Record your own voice**
   - Record directly in the browser/mobile app, upload an existing recording, replay, trim, and retake before submission.
   - Explain recording quality requirements and provide a consent/rights confirmation before any voice cloning or model training.
   - Store original recordings privately; record owner, consent version/time, intended use, retention/deletion choice, and provider/model processing provenance.
   - Separate ordinary audio recording from voice-cloning enrollment. Recording a voice must not silently create a clone or make it available to other users.
   - Require explicit confirmation that the speaker owns the voice or has documented permission. Add abuse prevention and a process to revoke/delete a clone and its derived assets where the provider supports it.
   - Never imitate a third party, public figure, or another user's voice without valid authorization. Apply safeguards against fraud, impersonation, and deceptive synthetic speech.

3. **Generate voice/audio**
   - Text-to-speech from typed or pasted text, with voice selection, language, speaking style, pace, stability/expressiveness controls where supported, and preview before final generation.
   - Generate dialogue/voice lines for scripts and scenes, not only standalone narration.
   - Support subtitles/transcript and timestamps when provider capabilities allow.
   - Keep music generation and speech generation as distinct tools, while allowing their resulting tracks to be mixed in the editor.

4. **Use voices across every video project**
   - A user can select a voice for a project, then reuse it in all scenes/voice lines in that project.
   - Scene-level overrides are allowed without changing the project's default voice.
   - Characters may have a voice profile (provider voice or authorized user-owned clone), with continuity across scenes and later projects when the owner chooses to reuse it.
   - Project handoff to video generation/editor carries voice profile IDs, script segments, language, pronunciation notes, and generated audio asset references—not raw provider secrets or temporary URLs.
   - Generated voice tracks become normal private media assets with project/scene links, version lineage, duration, codec, transcript metadata, provider/model provenance, and cost/usage records.
   - The video timeline/editor should support placing, replacing, trimming, aligning, muting, and mixing voice tracks with music and scene audio.

### Graph and relational records

Graph useful relationships such as:
- Voice catalog entry ↔ provider, model, locale, capabilities, availability snapshot, and pricing snapshot.
- User voice recording ↔ owner, consent record, source asset, enrollment job, authorized clone, and deletion/revocation events.
- Voice profile ↔ character, project, scene, script segment, speaker assignment, and generated speech assets.
- Speech generation job ↔ text/script segment, selected voice, settings, provider/model, quote, actual usage/cost, output asset, retries, and status.
- Audio asset ↔ project, scene, character/speaker, parent/version, mix/export, and subtitle/transcript asset.

The relational database and private object storage remain authoritative for ownership, consent, job state, billing and media bytes. Graphiti is used for discoverability, continuity, provenance and relationships; it must not grant access by itself.

### API and release gates

- Use a provider-neutral voice catalog and speech-generation interface; provider adapters must report verified capability/availability rather than assuming all voices support cloning, multilingual speech, emotion controls, or streaming.
- Add authenticated routes for catalog/list/preview, recording upload, consent/enrollment status, speech quote/start/status, and project/scene voice assignment. Keep provider calls server-side.
- Use durable jobs, idempotency, atomic quote reservation, bounded retries and provider-cost reconciliation before paid speech generation is enabled.
- Enforce owner/project authorization on every recording, clone, voice profile, generated track, preview and download.
- Make voice-clone enrollment and any charge a separate explicit user-confirmed action. Provide clear deletion/revocation controls and audit events.
- Do not make voice clones public or reusable by another account by default.
- Test mobile microphone permissions, recording interruption, low bandwidth, upload retry, file validation, consent enforcement, cross-account denial, provider failure, job recovery, and end-to-end video-project handoff.
- Keep all new voice features behind disabled-by-default flags until provider and storage staging tests pass.
