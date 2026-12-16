# PWA Studio — UX research: video editor

Date: 2026-12-15

## Research scope
Reviewed official help/tutorial materials for Microsoft Clipchamp, Canva Video and CapCut to identify broadly useful editing patterns. The goal is an original PWA Studio interface, not copying proprietary code or visual identity.

## Reference patterns
- Clipchamp: media bin, preview monitor, timeline, contextual clip actions, export entry point.
- Canva Video: template-led start, separate media layers, canvas text editing and clear social formats.
- CapCut: approachable import → arrange → trim/split → captions/effects/audio → export workflow.

Reference material:
- https://support.microsoft.com/en-us/clipchamp/how-to-edit-a-video-in-clipchamp
- https://www.canva.com/help/creating-and-editing-videos/
- https://www.capcut.com/resource/capcut-tutorial-for-beginners

## Current PWA Studio baseline (main)
Existing workspace-studio.js provides local scene storage, a draft edit-plan store, local file import and preview, scene-to-plan insertion, basic track grouping, reorder/remove actions, and JSON plan download. It does not provide precise time-based editing or video rendering.

## Interface decisions
1. Project settings remain in a compact top toolbar.
2. Desktop workspace: asset library on the left, preview monitor and edit-plan tracks in the center, contextual information panel on the right.
3. Mobile workspace stacks preview first, then assets and information; controls remain touch-friendly.
4. Three visible draft tracks remain: video, audio and titles.
5. UI labels clearly distinguish the current draft sequence from a real time-based timeline.
6. MP4 export is not presented as available; JSON download is explicitly a project-plan export.
7. Original media stays local in this phase; no backend upload, provider calls, database changes or paid operations.

## Next implementation stages
- Add real clip selection and property editing backed by the project model.
- Add time-based positions, duration, trim handles, playhead, snapping and undo/redo.
- Add synchronized multi-clip preview.
- Add audio waveform, transitions, titles and subtitles.
- Implement rendering/export only after selecting and validating a safe rendering pipeline.

## Acceptance criteria for this UI shell
- Existing DOM IDs used by workspace-studio.js are preserved.
- Existing local project and scene data formats remain unchanged.
- Responsive desktop/tablet/mobile layout.
- No fake controls for unsupported editing or export functionality.
- Existing local preview, import, scene loading, reorder, remove and JSON plan export remain intact.
