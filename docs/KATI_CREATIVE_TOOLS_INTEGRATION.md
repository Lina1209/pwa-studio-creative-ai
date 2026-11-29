# Kati — creative tools and connector architecture

Updated: 2026-11-29

This document describes how Kati should work with the studio's creative tools. It does not claim that external generators are already embedded in the deployed PWA.

## Principle

Kati is the single conversational guide. Music, video, voice, image and editing tools are capabilities of the studio, not separate assistant personalities. The user chooses when to launch a generation or recording action; no microphone or playback starts automatically.

## Tool families identified for the next integration phase

| Studio area | Capability | Planned Kati workflow |
|---|---|---|
| Music and sound | Generate soundtrack, song, jingle, ambience and sound effects | Clarify mood, genre, duration, tempo and usage; prepare a prompt; let the user approve generation |
| Music library | Search music and sound-effect tracks | Search by mood or effect; preview and choose a track; add to an approved edit |
| Voice recording and narration | Generate WAV narration from text; transform an existing recording into a selected voice | Prepare script, pronunciation notes and pauses; use the user's selected voice (Arabella for Kati) only after subscription and user approval |
| Voice processing | Isolate speech or remove speech from a track | Explain source-file requirements and show a before/after result |
| Video generation | Generate clips and scene variants | Turn a script into shots, preserve chosen model/orientation, show progress, let the user review clips |
| Video assembly | Combine clips, narration, music and overlays | Build an edit plan; do not render a final story until the user approves the reviewed clips |
| Images and storyboards | Generate stills, variants and storyboards | Create visual references and shot plans for the video workflow |

The connected Everygen tool catalog currently exposes these capabilities in ChatGPT. That does not mean the PWA backend can call them yet. The PWA integration needs a server-side adapter and the provider's approved API credentials or an explicitly supported integration route.

## Integration architecture inside PWA Studio

1. **Kati conversation layer** — interprets the user's request, asks only for missing essentials, and explains the next action.
2. **Creative tool registry** — stable internal capability names such as `music.generate`, `music.search`, `voiceover.generate`, `voice.process`, `video.generate`, `video.compose`, and `image.generate`.
3. **Provider adapters** — one adapter per approved provider. Provider-specific model names and payloads stay out of the chat UI.
4. **Job manager** — records job owner, status, progress, provider job ID, safe output references, error and cost estimate.
5. **Media library** — stores generated assets with owner, project, type, duration, format, thumbnail and source metadata.
6. **Approval gates** — confirm before paid generation, voice transformation, final video render, publishing or overwriting a project.
7. **Admin controls** — provider enable/disable, quotas, cost limits, failed-job queue and audit events.

## Security and privacy

- Provider API keys and signing secrets stay in server-side environment variables.
- Never place provider keys in browser JavaScript or public repository files.
- Each job and asset is scoped to the authenticated user and project.
- Validate file type, size, duration and ownership before processing.
- Do not make microphone recordings without a clear user action and visible recording state.
- Do not autoplay audio.
- Show provider, model, expected credit/cost and output format before a paid operation whenever available.
- A provider outage must not break the text chat or the user's saved projects.

## Current UI preparation

Kati's chat now includes quick prompts for:
- Music and sound atmosphere
- Voiceover script and delivery
- Video scene planning

These shortcuts send a text request to Kati. They do not start an external generator or claim that an output file has been created.

## Phased implementation

### Phase A — complete without subscription
- Character movement and expressions driven by chat states.
- Music, voice and video quick prompts.
- Tool registry and adapter contract.
- Clear UI states for capabilities that are planned but not connected.
- Preserve the working text chat and existing per-user history.

### Phase B — after provider access is enabled
- Verify the provider's supported API route and credentials.
- Add backend-only adapters and job status polling.
- Add a user-approved generation flow and private media storage.
- Connect Arabella narration after the user's Everygen subscription is active.

### Phase C — studio production workflows
- Reusable soundtrack and voice assets.
- Scene-by-scene video generation and review.
- Timeline assembly, subtitles and final export.
- Optional avatar lip-sync only when the selected provider returns suitable audio timing/viseme data.

## Important capability boundary

The current avatar's blinking, idle float, thinking motion and short speaking-mouth animation are visual UI reactions to chat states. They are not real-time audio lip-sync. True lip-sync and a live speaking avatar remain a later integration task.
