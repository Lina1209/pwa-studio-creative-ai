(function (root, factory) {
  "use strict";
  const api = factory();
  if (typeof module === "object" && module.exports) module.exports = api;
  if (root) root.PWAStudioTimelineComposition = api;
})(typeof globalThis !== "undefined" ? globalThis : this, function () {
  "use strict";

  function finitePositive(value, fallback) {
    const number = Number(value);
    return Number.isFinite(number) && number > 0 ? number : fallback;
  }

  function effectiveClipDuration(clip) {
    const base = finitePositive(clip && clip.duration, 10);
    const count = clip && clip.repeatCount === undefined ? 1 : Number(clip.repeatCount);
    const pause = clip && clip.repeatPause === undefined ? 0 : Number(clip.repeatPause);
    if (!Number.isInteger(count) || count < 1 || count > 10 || !Number.isFinite(pause) || pause < 0 || pause > 10) return base;
    return Number((base * count + pause * (count - 1)).toFixed(4));
  }

  function timelineStartFromPointer(currentStart, deltaPixels, pixelsPerSecond) {
    const scale = Number.isFinite(Number(pixelsPerSecond)) && Number(pixelsPerSecond) > 0 ? Number(pixelsPerSecond) : 12;
    const start = Number.isFinite(Number(currentStart)) ? Number(currentStart) : 0;
    const delta = Number.isFinite(Number(deltaPixels)) ? Number(deltaPixels) : 0;
    return Number(Math.max(0, Math.min(86400, start + delta / scale)).toFixed(1));
  }

  function splitClipRange(startValue, endValue) {
    const start = Math.max(0, Number(startValue) || 0);
    const end = Number(endValue);
    if (!Number.isFinite(end) || end - start < 0.2) return null;
    const split = Number(((start + end) / 2).toFixed(3));
    if (split - start < 0.1 || end - split < 0.1) return null;
    return Object.freeze([
      Object.freeze({ start, end: split }),
      Object.freeze({ start: split, end })
    ]);
  }

  function compactVideoTimeline(plan) {
    const clips = Array.isArray(plan && plan.clips) ? plan.clips : [];
    const ordered = clips
      .filter(clip => String(clip && clip.kind || "").toLowerCase() === "video")
      .slice()
      .sort((a, b) => (Number(a.timelineStart) || 0) - (Number(b.timelineStart) || 0));
    let cursor = 0;
    const positions = new Map();
    for (const clip of ordered) {
      const start = Math.max(0, Number(clip.trimStart) || 0);
      const end = Number(clip.trimEnd) || Number(clip.sourceDuration) || Number(clip.duration) || 0;
      const duration = Math.max(0.1, end - start);
      positions.set(clip, { timelineStart: Number(cursor.toFixed(3)), duration: Number(duration.toFixed(3)) });
      cursor += duration;
    }
    return clips.map(clip => positions.has(clip) ? { ...clip, ...positions.get(clip) } : { ...clip });
  }

  function compileTimeline(plan, assets) {
    const clips = Array.isArray(plan && plan.clips) ? plan.clips : [];
    const assetList = Array.isArray(assets) ? assets : [];
    const byId = new Map(assetList.map(asset => [asset.id, asset]));
    const video = [];
    const audio = [];
    const unsupported = [];
    let videoCursor = 0;
    let audioCursor = 0;

    clips.forEach((clip, index) => {
      if (!clip || typeof clip.id !== "string") {
        unsupported.push({ index, reason: "invalid_clip" });
        return;
      }
      if (clip.kind === "scene") {
        unsupported.push({ id: clip.id, title: clip.title || "Сцена", reason: "scene_has_no_media" });
        return;
      }
      const asset = byId.get(clip.id);
      if (!asset || !asset.file) {
        unsupported.push({ id: clip.id, title: clip.title || "Материал", reason: "source_file_missing" });
        return;
      }
      const kind = String(clip.kind || asset.kind || "").toLowerCase();
      const assetKind = String(asset.kind || "").toLowerCase();
      if (kind !== "video" && kind !== "audio") {
        unsupported.push({ id: clip.id, title: clip.title || asset.name, reason: "unsupported_media_type" });
        return;
      }
      if (assetKind && assetKind !== kind) {
        unsupported.push({ id: clip.id, title: clip.title || asset.name, reason: "media_kind_mismatch" });
        return;
      }
      const start = Math.max(0, Number(clip.trimStart) || 0);
      const sourceDuration = finitePositive(clip.sourceDuration || asset.duration, 0);
      const hasExplicitEnd = clip.trimEnd !== undefined && clip.trimEnd !== null && clip.trimEnd !== "";
      const requestedEnd = hasExplicitEnd ? Number(clip.trimEnd) : NaN;
      if (hasExplicitEnd && (!Number.isFinite(requestedEnd) || requestedEnd <= start)) {
        unsupported.push({ id: clip.id, title: clip.title || asset.name, reason: "invalid_trim_range" });
        return;
      }
      const fallbackDuration = finitePositive(clip.duration, sourceDuration || 0);
      let end = hasExplicitEnd ? requestedEnd : sourceDuration > 0 ? sourceDuration : start + fallbackDuration;
      // The editor stores trim points to milliseconds. A rounded-up endpoint
      // may exceed the exact media duration by less than half a millisecond.
      // Clamp only that serialization drift; continue rejecting real overruns.
      if (sourceDuration > 0 && end > sourceDuration && end - sourceDuration <= 0.0005) {
        end = sourceDuration;
      }
      if (!(end > start) || (sourceDuration > 0 && (start >= sourceDuration || end > sourceDuration + 0.0001))) {
        unsupported.push({ id: clip.id, title: clip.title || asset.name, reason: "invalid_trim_range" });
        return;
      }
      const requestedPosition = Number(clip.timelineStart);
      const timelineStart = Number.isFinite(requestedPosition) && requestedPosition >= 0
        ? requestedPosition
        : (kind === "audio" ? audioCursor : videoCursor);
      const duration = Number((end - start).toFixed(4));
      const repeatCount = clip.repeatCount === undefined ? 1 : Number(clip.repeatCount);
      const repeatPause = clip.repeatPause === undefined ? 0 : Number(clip.repeatPause);
      if (!Number.isInteger(repeatCount) || repeatCount < 1 || repeatCount > 10) {
        unsupported.push({ id: clip.id, title: clip.title || asset.name, reason: "invalid_repeat_count" });
        return;
      }
      if (!Number.isFinite(repeatPause) || repeatPause < 0 || repeatPause > 10) {
        unsupported.push({ id: clip.id, title: clip.title || asset.name, reason: "invalid_repeat_pause" });
        return;
      }
      for (let repeatIndex = 0; repeatIndex < repeatCount; repeatIndex++) {
        const repeatedStart = timelineStart + repeatIndex * (duration + repeatPause);
        const segment = {
          id: clip.id,
          repeatIndex,
          repeatCount,
          title: String(clip.title || asset.name || "Без названия") + (repeatCount > 1 ? " · повтор " + (repeatIndex + 1) + "/" + repeatCount : ""),
          file: asset.file,
          sourceStart: start,
          sourceEnd: end,
          duration,
          timelineStart: Number(repeatedStart.toFixed(4)),
          timelineEnd: Number((repeatedStart + duration).toFixed(4))
        };
        if (kind === "audio") {
          audio.push(segment);
          audioCursor = Math.max(audioCursor, segment.timelineEnd);
        } else {
          video.push(segment);
          videoCursor = Math.max(videoCursor, segment.timelineEnd);
        }
      }
    });

    // Background music must not extend the rendered movie beyond its visual edit.
    const boundedAudio = audio.flatMap(segment => {
      const available = Math.max(0, videoCursor - segment.timelineStart);
      const duration = Math.min(segment.duration, available);
      if (duration <= 0) return [];
      const sourceEnd = Number((segment.sourceStart + duration).toFixed(4));
      return [{
        ...segment,
        sourceEnd,
        duration: Number(duration.toFixed(4)),
        timelineEnd: Number((segment.timelineStart + duration).toFixed(4))
      }];
    });
    const boundedAudioDuration = boundedAudio.reduce((end, segment) => Math.max(end, segment.timelineEnd), 0);

    return Object.freeze({
      video: Object.freeze(video),
      audio: Object.freeze(boundedAudio),
      unsupported: Object.freeze(unsupported),
      videoDuration: Number(videoCursor.toFixed(4)),
      audioDuration: Number(boundedAudioDuration.toFixed(4)),
      duration: Number(videoCursor.toFixed(4)),
      timelineValid: video.length > 0 && unsupported.length === 0,
      renderImplemented: false
    });
  }

  return Object.freeze({ compileTimeline, timelineStartFromPointer, splitClipRange, compactVideoTimeline, effectiveClipDuration });
});
