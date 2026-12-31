(function (root, factory) {
  "use strict";
  const api = factory();
  if (typeof module === "object" && module.exports) module.exports = api;
  if (root) root.PWAStudioTimelineRenderCore = api;
})(typeof globalThis !== "undefined" ? globalThis : this, function () {
  "use strict";

  const DEFAULT_FPS = 30;
  const MAX_DURATION_SECONDS = 120;
  const MAX_FPS = 60;

  function finite(value, fallback) {
    const number = Number(value);
    return Number.isFinite(number) ? number : fallback;
  }

  function createRenderPlan(compiled, options) {
    const timeline = compiled || {};
    const opts = options || {};
    const fps = finite(opts.fps, DEFAULT_FPS);
    const duration = finite(timeline.duration, 0);
    const visuals = Array.isArray(timeline.video) ? timeline.video : [];
    const audio = Array.isArray(timeline.audio) ? timeline.audio : [];
    const unsupported = Array.isArray(timeline.unsupported) ? timeline.unsupported : [];

    if (!timeline.timelineValid || visuals.length === 0) {
      throw new Error("В монтажном плане нет готовых видеоматериалов для сборки.");
    }
    if (unsupported.length) {
      throw new Error("В монтажном плане есть неподдерживаемые элементы. Исправьте их перед экспортом.");
    }
    if (!Number.isFinite(fps) || fps < 1 || fps > MAX_FPS) {
      throw new RangeError("Частота кадров должна быть от 1 до 60 кадров/с.");
    }
    if (!Number.isFinite(duration) || duration <= 0 || duration > MAX_DURATION_SECONDS) {
      throw new RangeError("Длительность проекта должна быть больше нуля и не превышать 2 минуты.");
    }

    const frameCount = Math.ceil(duration * fps);
    if (!Number.isSafeInteger(frameCount) || frameCount < 1) {
      throw new RangeError("Не удалось рассчитать количество кадров проекта.");
    }

    const normalize = (items, kind) => items.map((clip, index) => {
      const start = finite(clip.timelineStart, NaN);
      const sourceStart = finite(clip.sourceStart, NaN);
      const sourceEnd = finite(clip.sourceEnd, NaN);
      const clipDuration = finite(clip.duration, NaN);
      if (![start, sourceStart, sourceEnd, clipDuration].every(Number.isFinite) ||
          start < 0 || sourceStart < 0 || sourceEnd <= sourceStart || clipDuration <= 0 ||
          Math.abs((sourceEnd - sourceStart) - clipDuration) > 0.01 ||
          !clip.file || typeof clip.file.slice !== "function") {
        throw new Error("Один из элементов монтажного плана содержит некорректные границы или исходный файл.");
      }
      return Object.freeze({
        ...clip,
        kind,
        timelineStart: start,
        timelineEnd: start + clipDuration,
        sourceStart,
        sourceEnd,
        duration: clipDuration,
        order: index
      });
    });

    const videoClips = normalize(visuals, "video").sort((a, b) =>
      a.timelineStart - b.timelineStart || a.order - b.order
    );
    const audioClips = normalize(audio, "audio").sort((a, b) =>
      a.timelineStart - b.timelineStart || a.order - b.order
    );

    return Object.freeze({
      fps,
      duration,
      frameCount,
      width: Math.max(2, Math.floor(finite(opts.width, 1280) / 2) * 2),
      height: Math.max(2, Math.floor(finite(opts.height, 720) / 2) * 2),
      video: Object.freeze(videoClips),
      audio: Object.freeze(audioClips),
      hasAudio: audioClips.length > 0
    });
  }

  function getVideoLayersAtTime(renderPlan, timestamp) {
    const time = finite(timestamp, -1);
    if (time < 0) return [];
    return (renderPlan && Array.isArray(renderPlan.video) ? renderPlan.video : [])
      .filter(clip => time >= clip.timelineStart && time < clip.timelineEnd)
      .map(clip => Object.freeze({
        clip,
        sourceTime: clip.sourceStart + (time - clip.timelineStart)
      }));
  }

  function getAudioSegments(renderPlan) {
    return (renderPlan && Array.isArray(renderPlan.audio) ? renderPlan.audio : []).map(clip =>
      Object.freeze({
        clip,
        timelineStart: clip.timelineStart,
        timelineEnd: clip.timelineEnd,
        sourceStart: clip.sourceStart,
        sourceEnd: clip.sourceEnd,
        duration: clip.duration
      })
    );
  }

  function frameTimestamp(frameIndex, fps) {
    const frame = Number(frameIndex);
    const rate = finite(fps, DEFAULT_FPS);
    if (!Number.isInteger(frame) || frame < 0 || !Number.isFinite(rate) || rate <= 0) {
      throw new RangeError("Некорректный номер кадра или частота кадров.");
    }
    return frame / rate;
  }

  function sourceTimeAt(clip, timelineTimestamp) {
    const time = finite(timelineTimestamp, NaN);
    if (!clip || !Number.isFinite(time) || time < clip.timelineStart || time >= clip.timelineEnd) return null;
    return clip.sourceStart + (time - clip.timelineStart);
  }

  function dimensionsForAspect(aspect, maxWidth) {
    const widthLimit = Math.max(2, Math.floor(finite(maxWidth, 1280)));
    const ratio = String(aspect || "16:9");
    const match = ratio.match(/^(\\d+(?:\\.\\d+)?):(\\d+(?:\\.\\d+)?)$/);
    const w = match ? Number(match[1]) : 16;
    const h = match ? Number(match[2]) : 9;
    if (!(w > 0) || !(h > 0)) throw new RangeError("Неверный формат кадра.");
    const width = Math.max(2, Math.floor(widthLimit / 2) * 2);
    const height = Math.max(2, Math.floor((width * h / w) / 2) * 2);
    return Object.freeze({ width, height });
  }

  return Object.freeze({
    createRenderPlan,
    getVideoLayersAtTime,
    getAudioSegments,
    frameTimestamp,
    sourceTimeAt,
    dimensionsForAspect,
    DEFAULT_FPS,
    MAX_DURATION_SECONDS,
    MAX_FPS
  });
});
