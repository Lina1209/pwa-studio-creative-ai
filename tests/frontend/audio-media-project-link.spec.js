const { test, expect } = require("@playwright/test");
const fs = require("node:fs");
const path = require("node:path");

const read = file => fs.readFileSync(path.resolve(file), "utf8");

test("audio recording save forwards only the active project context", () => {
  const source = read("audio-lab.js");
  const handler = source.slice(
    source.indexOf('$("#audioSaveToLibrary")'),
    source.indexOf('fileInput?.addEventListener("change"')
  );
  expect(handler).toContain("window.PWAStudioShowFactoryBridge?.getActiveProjectId?.() || null");
  expect(handler).toContain('uploadBlob(currentAudioBlob, currentAudioName || "voice-recording.webm", "voice", projectId)');
});

test("blob upload validates the optional project UUID before sending it", () => {
  const source = read("media-library.js");
  const uploadBlob = source.slice(source.indexOf("const uploadBlob ="), source.indexOf("const revokePreview ="));
  expect(uploadBlob).toMatch(/projectId=null/);
  expect(uploadBlob).toMatch(/const safeProjectId = typeof projectId === "string" && \/\^\[0-9a-f\]\{8\}/);
  expect(uploadBlob).toContain('uploadFile(file,{category,projectId:safeProjectId})');
});

test("media upload scopes its idempotency identity and API request to the project", () => {
  const source = read("media-library.js");
  const keyBuilder = source.slice(source.indexOf("const makeIdempotencyKey ="), source.indexOf("const uploadFile ="));
  const upload = source.slice(source.indexOf("const uploadFile ="), source.indexOf("const uploadBlob ="));
  expect(keyBuilder).toContain('projectId || ""');
  expect(upload).toContain("makeIdempotencyKey(file, extra.projectId || null)");
  expect(upload).toContain('"/api/media/upload" + (extra.projectId ? "?project_id=" + encodeURIComponent(extra.projectId) : "")');
  expect(upload).toContain("generation !== state.loadGeneration || session !== state.session");
});

test("audio project context is optional and never embeds credentials or private file data", () => {
  const media = read("media-library.js");
  const audio = read("audio-lab.js");
  expect(media).toContain("const uploadBlob = async (blob,name,category=\"voice\",projectId=null)");
  expect(audio).not.toMatch(/projectId[^;]*(access_token|storage_path|signed_url|base64)/i);
});
