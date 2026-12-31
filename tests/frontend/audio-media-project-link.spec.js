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
  expect(upload).toContain("generation !== state.loadGeneration || !sameAccount(session,state.session)");
});

test("audio project context is optional and never embeds credentials or private file data", () => {
  const media = read("media-library.js");
  const audio = read("audio-lab.js");
  expect(media).toContain("const uploadBlob = async (blob,name,category=\"voice\",projectId=null)");
  expect(audio).not.toMatch(/projectId[^;]*(access_token|storage_path|signed_url|base64)/i);
});


test("audio studio saves an imported Blob to the active project", async ({ page }) => {
  const projectId = "123e4567-e89b-42d3-a456-426614174000";
  await page.setContent(`
    <button data-audio-tab="mixer" role="tab"></button>
    <section data-audio-panel="mixer" hidden></section>
    <audio id="audioVoicePreview"></audio>
    <span id="audioPreviewName"></span>
    <button id="audioClearPreview" disabled></button>
    <button id="audioSaveToLibrary" hidden>Сохранить в медиатеку</button>
    <div id="audioRecordStatus"></div>
    <div id="audioFileStatus"></div>
  `);
  await page.evaluate((activeProjectId) => {
    window.__savedAudio = null;
    window.PWAStudioShowFactoryBridge = {
      getActiveProjectId: () => activeProjectId
    };
    window.PWAStudioMediaLibrary = {
      uploadBlob: async (...args) => {
        window.__savedAudio = {
          isBlob: args[0] instanceof Blob,
          type: args[0].type,
          size: args[0].size,
          name: args[1],
          category: args[2],
          projectId: args[3]
        };
        return { file_name: args[1] };
      }
    };
  }, projectId);
  await page.addScriptTag({ path: path.resolve("audio-lab.js") });
  await page.evaluate(() => {
    window.PWAStudioAudioLab.loadMediaBlob(
      new Blob(["audio-sample-data"], { type: "audio/webm" }),
      "imported-take.webm"
    );
  });
  await expect(page.locator('[data-audio-tab="mixer"]')).toHaveAttribute("aria-selected", "true");
  await expect(page.locator("#audioVoicePreview")).toHaveAttribute("src", /^blob:/);
  await expect(page.locator("#audioPreviewName")).toHaveText("imported-take.webm");
  await page.locator("#audioSaveToLibrary").click();
  await expect.poll(() => page.evaluate(() => window.__savedAudio)).toEqual({
    isBlob: true,
    type: "audio/webm",
    size: 17,
    name: "imported-take.webm",
    category: "voice",
    projectId
  });
  await expect(page.locator("#audioRecordStatus")).toContainText("сохранён в медиатеке");
});


test("audio-to-story AI bridge blocks guests before making an API request", () => {
  const source = read("app.js");
  const bridge = source.slice(
    source.indexOf("window.PWAStudioAudioBridge ="),
    source.indexOf("const communityFeedback")
  );
  const authGuard = bridge.indexOf("if (!authSession?.access_token)");
  const apiCall = bridge.indexOf('apiRequest("/api/chat"');
  expect(authGuard).toBeGreaterThanOrEqual(0);
  expect(apiCall).toBeGreaterThan(authGuard);
  expect(bridge).toContain("Гостевой режим сохраняет только локальные черновики.");
});


test("audio story offers private in-browser technical analysis without uploading the source file", () => {
  const source = read("audio-lab.js");
  expect(source).toContain("new AudioContextClass()");
  expect(source).toContain("context.decodeAudioData(await selectedFile.arrayBuffer())");
  expect(source).toContain("Пиковый уровень:");
  expect(source).toContain("Средний уровень RMS:");
  expect(source).toContain("не отправляется на сервер");
  expect(source).toContain("не распознавание речи");
});
