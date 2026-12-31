(function (root, factory) {
  "use strict";
  const api = factory();
  if (typeof module === "object" && module.exports) module.exports = api;
  if (root) { root.PWAStudioVideoExportCapabilities = api; if (root.document) api.mountStatus(root.document); }
})(typeof globalThis !== "undefined" ? globalThis : this, function () {
  "use strict";

  function detectCapabilities(environment, pipeline) {
    const env = environment || {};
    const codecs = pipeline || {};
    const hasEncoder = typeof env.VideoEncoder === "function";
    const hasDecoder = typeof env.VideoDecoder === "function";
    const secure = env.isSecureContext === true;
    const muxerReady = codecs.mp4MuxerIntegrated === true || Boolean(env.PWAStudioVideoExportRenderer);
    const pipelineVerified = codecs.endToEndVerified === true;

    // WebCodecs alone cannot create an MP4 container. Never report MP4-ready
    // until the muxer is integrated and the complete path has been verified.
    const mp4Ready = secure && hasEncoder && hasDecoder && muxerReady && pipelineVerified;

    return Object.freeze({
      status: mp4Ready ? "mp4-ready" : "preview-only",
      secureContext: secure,
      webCodecs: hasEncoder && hasDecoder,
      videoEncoder: hasEncoder,
      videoDecoder: hasDecoder,
      mp4MuxerIntegrated: muxerReady,
      endToEndVerified: pipelineVerified,
      canExportMp4: mp4Ready,
      message: mp4Ready
        ? "Экспорт MP4 доступен."
        : muxerReady
          ? "Модуль экспорта MP4 загружен, но создание файла ещё не подтверждено на этом устройстве."
          : "Доступен предпросмотр. Модуль экспорта MP4 ещё не подключён."
    });
  }

  function mountStatus(documentObject) {
    const doc = documentObject || (typeof document !== "undefined" ? document : null);
    const root = doc && doc.getElementById("view-editor");
    if (!root || root.querySelector("[data-video-export-capability]")) return;
    const result = detectCapabilities(
      typeof globalThis !== "undefined" ? globalThis : {},
      null
    );
    const status = doc.createElement("p");
    status.dataset.videoExportCapability = "true";
    status.setAttribute("role", "status");
    status.setAttribute("aria-live", "polite");
    status.textContent = result.message;
    status.style.cssText = "margin:10px 0;padding:9px 11px;border:1px solid var(--line);border-radius:10px;color:var(--muted);font-size:12px;line-height:1.5";
    const inspector = root.querySelector("#editorInspector");
    if (inspector) inspector.insertAdjacentElement("afterend", status);
    else root.prepend(status);
  }

  return Object.freeze({ detectCapabilities, mountStatus });
});
