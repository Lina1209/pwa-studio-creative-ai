# Video editor: export preparation and route map

Status: preparation/specification only. This document does not claim that MP4 rendering is implemented.

## Current application paths

The frontend is a single-page application. Navigation is driven by `button[data-view]` and matching `section#view-<name>` elements; these are UI view identifiers, not server-side URL routes.

| User journey | UI path | Current behavior |
|---|---|---|
| Open studio | `home` | Landing workspace |
| Open video editor | `editor` | Local asset import, preview, timeline edit plan |
| Open storyboard | `scenes` | Scene authoring and local persistence |
| Send scenes to editor | `scenes → editor` | Adds scene metadata to the local edit plan |
| Import media | `editor → #editorMediaInput` | File objects held in memory for the current page session |
| Preview source | `editor → #editorAssetList` | Local object URL preview |
| Preview trimmed segment | `editor → timeline clip → ▶ Фрагмент` | Seeks and pauses at trim-out; source bytes are unchanged |
| Save edit plan | `editor → #editorSavePlan` | Stores metadata in localStorage |
| Export edit plan | `editor → #editorExportPlan` | Downloads JSON only; not a rendered video |
| Media library | `library` | Separate authenticated media-library workflow |

There is currently no backend render endpoint or upload route in the local editor flow. Do not add one as part of the first browser-rendering milestone.

## Current data paths and limitations

- Original media is selected through the browser file picker.
- `assets[]` holds `File` objects in page memory. Object URLs are revoked on replacement and before unload.
- `pwa-studio-edit-plan-v1` stores project and clip metadata in localStorage. It does not store source file bytes.
- `trimStart`, `trimEnd`, `sourceDuration`, and `duration` are edit metadata only. No source file is physically trimmed.
- JSON export is an edit-plan interchange file, not MP4.
- A page refresh currently loses the imported File objects; localStorage alone cannot restore the source media.

## Recommended export architecture

### Phase 0 — capability preflight (required before enabling export)

1. Detect secure context, browser support for WebCodecs (`VideoEncoder`, `VideoDecoder`, `AudioEncoder`, `AudioDecoder`), `OffscreenCanvas`/canvas, `MediaStream`, and available storage.
2. Probe candidate codecs at runtime with `VideoEncoder.isConfigSupported` and `AudioEncoder.isConfigSupported`; never assume H.264/AAC support from browser name alone.
3. Report a clear capability state: MP4-ready, preview-only, or unsupported. Do not display an enabled MP4 button unless the complete encode + mux path is available.
4. Show storage and memory guidance before a long render. Do not promise a duration limit that the device cannot safely sustain.

### Phase 1 — durable local project assets

1. Move source-file persistence to IndexedDB (Blob/File records), keyed by stable asset IDs.
2. Keep localStorage for small project preferences and metadata only.
3. Handle quota errors, unavailable storage, private browsing restrictions, and missing source files with recoverable messages.
4. Add explicit remove/replace actions and cleanup for object URLs and IndexedDB records.
5. Never silently upload local assets to Supabase or a provider.

### Phase 2 — deterministic render pipeline

1. Normalize the edit plan into a validated render manifest: ordered video clips, source ranges, output dimensions, frame rate, audio tracks, title overlays, and transitions.
2. Validate every referenced asset and trim range before starting.
3. Demux supported input containers (initial target: browser-tested MP4/H.264 + AAC; WebM support can be a separate matrix).
4. Decode video/audio, render frames to canvas, apply trim/scale/letterbox and overlays, encode video/audio, then mux into an MP4 container.
5. Use a maintained MP4 muxer compatible with WebCodecs; pin and audit the exact version before adding it. Keep dependencies local/bundled or integrity-pinned; avoid an unpinned runtime CDN dependency.
6. Process in bounded chunks, yield to the UI, expose progress/cancel, and release VideoFrame/AudioData/decoder/encoder resources promptly.
7. Save the finished Blob through a user-initiated download. No server upload by default.

### Phase 3 — graceful fallback

- If MP4 codecs or muxing are unavailable, explain why and keep MP4 disabled.
- A WebM export may be offered only as a separately labelled format when MediaRecorder or WebCodecs WebM support is actually verified. Never name a WebM file MP4.
- Do not silently fall back to cloud rendering, paid provider calls, or server uploads.

## UI layout and interaction

1. Project bar: name, aspect ratio, default transition, save.
2. Assets rail: import, type/size, availability, preview, remove.
3. Preview monitor: source/segment preview and playhead.
4. Timeline: ordered tracks, clip duration, source in/out, audio, titles.
5. Inspector: selected clip properties and source availability.
6. Export panel: output format, resolution, frame rate, estimated file size/storage, capability status, progress, cancel, final download.
7. On narrow screens, stack panels and keep import, preview, timeline, and export actions reachable without horizontal page overflow.

All controls must reflect real capability. Disabled or unavailable functions must be labelled honestly; no decorative controls that imply successful rendering.

## Frontend route / module boundaries

- `workspace-studio.js`: storyboard and edit-plan state; should remain independent of encoding implementation.
- `video-editor-interface.js`: editor inspector and UI status only.
- Proposed new module: `video-export-capabilities.js` for feature detection and codec probes.
- Proposed new module: `video-export-renderer.js` for validated manifest rendering and encoding.
- Proposed new module: `video-export-storage.js` for IndexedDB source-file persistence and quota handling.
- Proposed tests: `tests/frontend/video-export-capabilities.spec.js`, `tests/frontend/video-export-storage.spec.js`, and `tests/frontend/video-export-renderer.spec.js`.
- Do not put encoding logic in `app.js`; do not add an API route until a separately reviewed server-rendering requirement exists.

## Acceptance and regression checks

### Navigation and layout
- Editor opens from the sidebar and returns through existing SPA navigation.
- Scene-to-editor handoff adds scenes exactly once.
- Editor remains usable at 360px, 390px, 720px, and desktop widths.
- Keyboard focus is visible; controls have Russian labels and accessible status announcements.

### Project and media integrity
- Import one video, one image, and one audio file; verify type detection and preview.
- Missing/unsupported/corrupt source files produce a visible error, not a broken export.
- Save/reload restores the edit plan and scene metadata.
- After IndexedDB is implemented, reload restores source files only when the stored blobs are present and readable.
- Trim values clamp to valid source bounds; start is always before end; duration equals end minus start.
- Reordering/removing clips does not mutate original source files.

### Export correctness
- No export action may report success before a non-empty output Blob exists and the muxer finalizes successfully.
- Output MIME type and extension must match the actual container.
- Verify output duration, dimensions, frame rate, audio presence, and trim boundaries using an independent media probe in CI or a documented manual test.
- Cancel and failure paths release resources and leave the source project intact.
- Test small fixtures first; test large files only on representative desktop and Android devices.

### Safety and operational boundaries
- Local export must not call backend, Supabase, DeepSeek, Claude, Google, Kling, or any paid provider.
- No migration, secret, production environment, or mirror-project changes are required.
- No server-side rendering on the Render Free service.
- Production rollout only after CI, browser tests, and manual Android smoke test pass.

## Exit criteria for calling MP4 export complete

MP4 export is complete only when a real MP4 file downloads and independently decodes, with correct duration, dimensions, video, audio (when present), trim ranges, and cancellation/error handling. A JSON plan, a preview, a WebM file, or a successful capability probe alone does not meet this criterion.
