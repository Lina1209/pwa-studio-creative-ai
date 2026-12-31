"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const { detectCapabilities } = require("../../video-export-capabilities.js");

test("does not claim MP4 support from WebCodecs alone", () => {
  const result = detectCapabilities({
    isSecureContext: true,
    VideoEncoder: function VideoEncoder() {},
    VideoDecoder: function VideoDecoder() {}
  });
  assert.equal(result.status, "preview-only");
  assert.equal(result.canExportMp4, false);
  assert.equal(result.webCodecs, true);
});

test("does not claim MP4 support when the browser is not secure", () => {
  const result = detectCapabilities({
    isSecureContext: false,
    VideoEncoder: function VideoEncoder() {},
    VideoDecoder: function VideoDecoder() {}
  }, { mp4MuxerIntegrated: true, endToEndVerified: true });
  assert.equal(result.status, "preview-only");
  assert.equal(result.canExportMp4, false);
});

test("requires encoder, decoder, muxer and verified end-to-end path", () => {
  const environment = {
    isSecureContext: true,
    VideoEncoder: function VideoEncoder() {},
    VideoDecoder: function VideoDecoder() {}
  };
  assert.equal(detectCapabilities(environment, {
    mp4MuxerIntegrated: true,
    endToEndVerified: false
  }).canExportMp4, false);
  assert.equal(detectCapabilities(environment, {
    mp4MuxerIntegrated: true,
    endToEndVerified: true
  }).canExportMp4, true);
});

test("gracefully falls back when WebCodecs APIs are absent", () => {
  const result = detectCapabilities({ isSecureContext: true });
  assert.equal(result.status, "preview-only");
  assert.equal(result.webCodecs, false);
  assert.match(result.message, /предпросмотр/i);
});

test("reports the integrated renderer without claiming device-verified export", () => {
  const result = detectCapabilities({
    isSecureContext: true,
    VideoEncoder: function VideoEncoder() {},
    VideoDecoder: function VideoDecoder() {},
    PWAStudioVideoExportRenderer: {}
  });
  assert.equal(result.mp4MuxerIntegrated, true);
  assert.equal(result.endToEndVerified, false);
  assert.equal(result.canExportMp4, false);
  assert.match(result.message, /не подтверждено/i);
});
