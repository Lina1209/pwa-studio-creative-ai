(function (root, factory) {
  "use strict";
  const api = factory();
  if (typeof module === "object" && module.exports) module.exports = api;
  if (root) root.PWAStudioVideoExportCapabilities = api;
})(typeof globalThis !== "undefined" ? globalThis : this, function () {
  "use strict";

  function detectCapabilities(environment, pipeline) {
    const env = environment || {};
    const codecs = pipeline || {};
    const hasEncoder = typeof env.VideoEncoder === "function";
    const hasDecoder = typeof env.VideoDecoder === "function";
    const secure = env.isSecureContext === true;
    const muxerReady = codecs.mp4MuxerIntegrated === true;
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
        : "Доступен предпросмотр. Экспорт MP4 ещё не подключён или не проверен."
    });
  }

  return Object.freeze({ detectCapabilities });
});
