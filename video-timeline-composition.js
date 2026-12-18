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
      const kind = clip.kind === "audio" ? "audio" : asset.kind;
      if (kind !== "video" && kind !== "audio") {
        unsupported.push({ id: clip.id, title: clip.title || asset.name, reason: "unsupported_media_type" });
        return;
      }
      const start = Math.max(0, Number(clip.trimStart) || 0);
      const sourceDuration = finitePositive(clip.sourceDuration || asset.duration, 0);
      const requestedEnd = Number(clip.trimEnd);
      const fallbackDuration = finitePositive(clip.duration, sourceDuration || 0);
      const end = Number.isFinite(requestedEnd) && requestedEnd > start
        ? requestedEnd
        : sourceDuration > 0 ? sourceDuration : start + fallbackDuration;
      if (!(end > start)) {
        unsupported.push({ id: clip.id, title: clip.title || asset.name, reason: "invalid_trim_range" });
        return;
      }
      const segment = {
        id: clip.id,
        title: String(clip.title || asset.name || "Без названия"),
        file: asset.file,
        sourceStart: start,
        sourceEnd: end,
        duration: Number((end - start).toFixed(4)),
        timelineStart: kind === "audio" ? audioCursor : videoCursor,
        timelineEnd: Number(((kind === "audio" ? audioCursor : videoCursor) + end - start).toFixed(4))
      };
      if (kind === "audio") {
        audio.push(segment);
        audioCursor = segment.timelineEnd;
      } else {
        video.push(segment);
        videoCursor = segment.timelineEnd;
      }
    });

    return Object.freeze({
      video: Object.freeze(video),
      audio: Object.freeze(audio),
      unsupported: Object.freeze(unsupported),
      videoDuration: Number(videoCursor.toFixed(4)),
      audioDuration: Number(audioCursor.toFixed(4)),
      duration: Number(Math.max(videoCursor, audioCursor).toFixed(4)),
      readyForVideoRender: video.length > 0 && unsupported.length === 0
    });
  }

  return Object.freeze({ compileTimeline });
});
