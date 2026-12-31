(function (root, factory) {
  "use strict";
  const api = factory(root);
  if (typeof module === "object" && module.exports) module.exports = api;
  if (root) root.PWAStudioVideoExportRenderer = api;
})(typeof globalThis !== "undefined" ? globalThis : this, function (root) {
  "use strict";

  const LIBRARY_URL = "https://cdn.jsdelivr.net/npm/mediabunny@1.66.8/dist/bundles/mediabunny.min.mjs";
  const LIBRARY_INTEGRITY = "sha256-43kr21j26o3j10ows4AFdmGnYhRHpU3yEJCgs8jajYs=";
  let libraryPromise = null;
  let activeConversion = null;
  let exportInProgress = false;

  function loadLibrary() {
    if (root.Mediabunny) return Promise.resolve(root.Mediabunny);
    if (libraryPromise) return libraryPromise;
    if (!root.document) return Promise.reject(new Error("Экспорт MP4 доступен только в браузере."));
    const preload = root.document.createElement("link");
    preload.rel = "modulepreload";
    preload.href = LIBRARY_URL;
    preload.integrity = LIBRARY_INTEGRITY;
    preload.crossOrigin = "anonymous";
    root.document.head.append(preload);
    libraryPromise = import(LIBRARY_URL).then(library => {
      const required = ["Input", "ALL_FORMATS", "BlobSource", "Output", "BufferTarget", "Mp4OutputFormat", "Conversion"];
      const missing = required.filter(key => !library[key]);
      if (missing.length) throw new Error("В модуле MP4 отсутствуют компоненты: " + missing.join(", "));
      return library;
    }).catch(error => {
      libraryPromise = null;
      throw new Error("Не удалось безопасно загрузить модуль MP4: " + (error && error.message ? error.message : "ошибка загрузки"));
    });
    return libraryPromise;
  }

  function safeFileName(value) {
    const base = String(value || "video").replace(/\.[^.]+$/, "");
    const clean = base.replace(/[\/:*?"<>|\u0000-\u001f]/g, "-").trim().slice(0, 90);
    return (clean || "video") + ".mp4";
  }

  async function exportClip(options) {
    const opts = options || {};
    const file = opts.file;
    const signal = opts.signal;
    if (!file || typeof file.slice !== "function") throw new TypeError("Исходный видеофайл не найден.");
    if (exportInProgress) throw new Error("Экспорт уже выполняется. Дождитесь завершения или отмените его.");
    if (signal && signal.aborted) throw new Error("Экспорт отменён.");
    exportInProgress = true;
    let conversion = null;
    let abortHandler;

    try {
    const library = await loadLibrary();
    if (signal && signal.aborted) throw new Error("Экспорт отменён.");
    const required = ["Input", "ALL_FORMATS", "BlobSource", "Output", "BufferTarget", "Mp4OutputFormat", "Conversion"];
    const missing = required.filter(key => !library[key]);
    if (missing.length) throw new Error("В модуле MP4 отсутствуют компоненты: " + missing.join(", "));

    const startValue = opts.trimStart;
    const start = startValue === undefined || startValue === null || startValue === "" ? 0 : Number(startValue);
    if (!Number.isFinite(start) || start < 0) throw new Error("Начало фрагмента должно быть неотрицательным числом.");
    const hasEnd = opts.trimEnd !== undefined && opts.trimEnd !== null && opts.trimEnd !== "";
    const requestedEnd = hasEnd ? Number(opts.trimEnd) : undefined;
    if (hasEnd && (!Number.isFinite(requestedEnd) || requestedEnd <= start)) {
      throw new Error("Конец фрагмента должен быть больше начала.");
    }
    if (hasEnd && requestedEnd - start < 0.1) throw new Error("Выбранный фрагмент слишком короткий.");

    opts.onStatus?.("Проверяем исходное видео…");
    const input = new library.Input({ formats: library.ALL_FORMATS, source: new library.BlobSource(file) });
    const duration = await input.computeDuration();
    if (!Number.isFinite(duration) || duration <= 0 || start >= duration || (hasEnd && requestedEnd > duration + 0.0001)) {
      throw new Error("Границы фрагмента выходят за длительность исходного видео.");
    }
    const videoTrack = await input.getPrimaryVideoTrack();
    if (!videoTrack) throw new Error("В исходном файле не найдена видеодорожка.");
    const audioTrack = await input.getPrimaryAudioTrack();

    const output = new library.Output({
      format: new library.Mp4OutputFormat(),
      target: new library.BufferTarget()
    });
    const conversion = await library.Conversion.init({
      input,
      output,
      tracks: "primary",
      trim: start > 0 || hasEnd ? { start, end: requestedEnd } : undefined
    });
    activeConversion = conversion;
    if (signal && signal.aborted) {
      await conversion.cancel();
      activeConversion = null;
      throw new Error("Экспорт отменён.");
    }
    if (signal) {
      abortHandler = () => { void conversion.cancel(); };
      signal.addEventListener("abort", abortHandler, { once: true });
    }

    try {
      if (!conversion.isValid) {
        const reasons = (conversion.discardedTracks || []).map(item => item.reason).filter(Boolean);
        throw new Error("Этот файл нельзя корректно собрать в MP4 на данном устройстве." + (reasons.length ? " Причина: " + [...new Set(reasons)].join(", ") + "." : ""));
      }
      if (audioTrack && (conversion.discardedTracks || []).length) {
        throw new Error("Часть дорожек исходного видео не поддерживается. Экспорт остановлен, чтобы не потерять звук или изображение.");
      }
      opts.onStatus?.("Подготавливаем MP4…");
      conversion.onProgress = value => opts.onProgress?.(Math.max(0, Math.min(1, Number(value) || 0)));
      await conversion.execute();
      if (signal && signal.aborted) throw new Error("Экспорт отменён.");
      const buffer = output.target && output.target.buffer;
      if (!(buffer instanceof ArrayBuffer) || buffer.byteLength < 16) {
        throw new Error("MP4 не был создан: выходной файл пуст.");
      }
      const bytes = new Uint8Array(buffer, 4, 4);
      if (String.fromCharCode(...bytes) !== "ftyp") {
        throw new Error("Полученный файл не прошёл проверку MP4-контейнера.");
      }
      const blob = new Blob([buffer], { type: "video/mp4" });
      opts.onStatus?.("MP4 готов. Сохраняем файл…");
      const url = root.URL.createObjectURL(blob);
      try {
        const anchor = root.document.createElement("a");
        anchor.href = url;
        anchor.download = safeFileName(opts.fileName || file.name);
        anchor.hidden = true;
        root.document.body.append(anchor);
        anchor.click();
        anchor.remove();
      } finally {
        root.setTimeout(() => root.URL.revokeObjectURL(url), 30000);
      }
      return { blob, fileName: safeFileName(opts.fileName || file.name), hasAudio: Boolean(audioTrack) };
    } finally {
      if (signal && abortHandler) signal.removeEventListener("abort", abortHandler);
      activeConversion = null;
    }
    } finally {
      exportInProgress = false;
    }
  }

  return Object.freeze({ exportClip, loadLibrary, safeFileName, LIBRARY_URL, LIBRARY_INTEGRITY });
});
