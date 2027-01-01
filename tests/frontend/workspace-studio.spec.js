const { test, expect } = require("@playwright/test");
const path = require("node:path");

test("storyboard scenes persist locally and can be added to the editing timeline", async ({ page }) => {
  await page.route("https://studio-workspace.test/**", route => route.fulfill({contentType:"text/html",body:"<!doctype html><html><body></body></html>"}));
  await page.goto("https://studio-workspace.test/");
  await page.setContent(`
    <form id="storySceneForm"><input id="storySceneId"><input id="storySceneTitle"><input id="storySceneLocation"><input id="storySceneDuration" value="12"><textarea id="storySceneAction"></textarea><input id="storySceneCharacters"><textarea id="storySceneVisual"></textarea><textarea id="storySceneDialogue"></textarea><button id="storySceneSubmit" type="submit">Добавить</button><button id="storySceneCancel" type="button" hidden>Отмена</button><h2 id="storyFormHeading"></h2><span id="storyNextNumber"></span></form>
    <span id="storySceneCount"></span><span id="storyDuration"></span><span id="storyCharacterCount"></span><span id="storySceneFeedback"></span><div id="storySceneList"></div>
    <button id="storyClearAll"></button><button id="storySendToEditor"></button><button id="storyExport"></button>
    <input id="editorProjectName"><select id="editorAspect"><option>16:9</option></select><select id="editorTransition"><option value="cut">cut</option></select><input id="editorShowTitles" type="checkbox" checked>
    <div id="editorAssetCount"></div><div id="editorAssetList"></div><div id="editorPreview"></div><span id="editorPreviewCaption"></span><span id="editorImportStatus"></span>
    <input id="editorMediaInput" type="file" multiple><button id="editorSavePlan"></button><button id="editorLoadScenes"></button><button id="editorClearTimeline"></button><button id="editorExportPlan"></button>
    <div id="editorVideoTrack"></div><div id="editorAudioTrack"></div><div id="editorTitleTrack"></div><span id="editorTimelineStatus"></span>
  `);
  await page.addScriptTag({ path: path.resolve("workspace-studio.js") });
  await page.locator("#storySceneTitle").fill("Встреча у маяка");
  await page.locator("#storySceneLocation").fill("Берег моря");
  await page.locator("#storySceneAction").fill("Героиня находит старую карту.");
  await page.locator("#storySceneCharacters").fill("Арина, Марк");
  await page.locator("#storySceneSubmit").click();
  await expect(page.locator(".story-card h3")).toHaveText("Встреча у маяка");
  await expect(page.locator("#storySceneCount")).toHaveText("1");
  await page.locator(".story-card-actions button", {hasText:"В монтаж"}).click();
  await expect(page.locator("#editorVideoTrack .timeline-clip b")).toHaveText("Встреча у маяка");
  await expect(page.locator("#editorTimelineStatus")).toHaveText("Сцена добавлена в монтажный план.");
  await page.reload();
  await page.setContent(`
    <form id="storySceneForm"><input id="storySceneId"><input id="storySceneTitle"><input id="storySceneLocation"><input id="storySceneDuration" value="10"><textarea id="storySceneAction"></textarea><input id="storySceneCharacters"><textarea id="storySceneVisual"></textarea><textarea id="storySceneDialogue"></textarea><button id="storySceneSubmit" type="submit">Добавить</button><button id="storySceneCancel" type="button" hidden>Отмена</button><h2 id="storyFormHeading"></h2><span id="storyNextNumber"></span></form>
    <span id="storySceneCount"></span><span id="storyDuration"></span><span id="storyCharacterCount"></span><span id="storySceneFeedback"></span><div id="storySceneList"></div>
    <button id="storyClearAll"></button><button id="storySendToEditor"></button><button id="storyExport"></button>
    <input id="editorProjectName"><select id="editorAspect"><option>16:9</option></select><select id="editorTransition"><option value="cut">cut</option></select><input id="editorShowTitles" type="checkbox" checked>
    <div id="editorAssetCount"></div><div id="editorAssetList"></div><div id="editorPreview"></div><span id="editorPreviewCaption"></span><span id="editorImportStatus"></span>
    <input id="editorMediaInput" type="file" multiple><button id="editorSavePlan"></button><button id="editorLoadScenes"></button><button id="editorClearTimeline"></button><button id="editorExportPlan"></button>
    <div id="editorVideoTrack"></div><div id="editorAudioTrack"></div><div id="editorTitleTrack"></div><span id="editorTimelineStatus"></span>
  `);
  await page.addScriptTag({ path: path.resolve("workspace-studio.js") });
  await expect(page.locator(".story-card h3")).toHaveText("Встреча у маяка");
  await expect(page.locator("#editorVideoTrack .timeline-clip b")).toHaveText("Встреча у маяка");
});

test("editor imports local files for preview and builds an exportable plan without uploading", async ({ page }) => {
  await page.route("https://studio-editor.test/**", route => route.fulfill({contentType:"text/html",body:"<!doctype html><html><body></body></html>"}));
  await page.goto("https://studio-editor.test/");
  await page.setContent(`
    <input id="editorProjectName"><select id="editorAspect"><option>16:9</option></select><select id="editorTransition"><option value="cut">cut</option></select><input id="editorShowTitles" type="checkbox" checked>
    <div id="editorAssetCount"></div><div id="editorAssetList"></div><div id="editorPreview"></div><span id="editorPreviewCaption"></span><span id="editorImportStatus"></span>
    <input id="editorMediaInput" type="file" multiple><button id="editorSavePlan"></button><button id="editorLoadScenes"></button><button id="editorClearTimeline"></button><button id="editorExportPlan"></button>
    <div id="editorVideoTrack"></div><div id="editorAudioTrack"></div><div id="editorTitleTrack"></div><span id="editorTimelineStatus"></span>
    <form id="storySceneForm"><input id="storySceneId"><input id="storySceneTitle"><input id="storySceneLocation"><input id="storySceneDuration"><textarea id="storySceneAction"></textarea><input id="storySceneCharacters"><textarea id="storySceneVisual"></textarea><textarea id="storySceneDialogue"></textarea><button id="storySceneSubmit"></button><button id="storySceneCancel"></button><h2 id="storyFormHeading"></h2><span id="storyNextNumber"></span></form>
    <span id="storySceneCount"></span><span id="storyDuration"></span><span id="storyCharacterCount"></span><span id="storySceneFeedback"></span><div id="storySceneList"></div><button id="storyClearAll"></button><button id="storySendToEditor"></button><button id="storyExport"></button>
  `);
  await page.addScriptTag({ path: path.resolve("workspace-studio.js") });
  await page.locator("#editorMediaInput").setInputFiles({name:"shot.mp4",mimeType:"video/mp4",buffer:Buffer.from("fake-video")});
  await expect(page.locator("#editorAssetCount")).toHaveText("1");
  await page.locator(".editor-asset-add").click();
  await expect(page.locator("#editorVideoTrack").getByText("shot.mp4", { exact: true })).toBeVisible();
  await expect(page.locator("#editorImportStatus")).toContainText("не загружаются");
});


test("video editor inspector reports local preview state without enabling fake editing controls", async ({ page }) => {
  await page.setContent(`
    <section id="view-editor">
      <div id="editorInspector" class="ve-inspector-empty"><span>✧</span><b>Рабочая область</b><p>Выберите материал.</p></div>
      <span id="editorPreviewCaption">Пока ничего не выбрано.</span>
      <div id="editorPreview"></div>
      <div id="editorAssetList"></div>
    </section>
  `);
  await page.addScriptTag({ path: path.resolve("video-editor-interface.js") });
  await expect(page.locator("#editorInspector")).toContainText("Рабочая область");
  await page.locator("#editorPreviewCaption").evaluate(node => { node.textContent = "clip.mp4 · предпросмотр только на этом устройстве"; });
  await page.locator("#editorPreview").evaluate(node => { node.append(document.createElement("video")); });
  await expect(page.locator("#editorInspector")).toContainText("Выбранный материал");
  await expect(page.locator("#editorInspector")).toContainText("clip.mp4");
  await expect(page.locator("#editorInspector")).toContainText("не загружен на сервер");
});


test("editor clip duration controls clamp, persist and update the total plan duration", async ({ page }) => {
  await page.route("https://studio-editor.test/**", route => route.fulfill({contentType:"text/html",body:"<!doctype html><html><body></body></html>"}));
  await page.goto("https://studio-editor.test/");
  await page.evaluate(() => localStorage.setItem("pwa-studio-edit-plan-v1", JSON.stringify({
    name: "Тестовый монтаж", aspect: "16:9", transition: "cut", showTitles: true,
    clips: [{ id: "clip-1", kind: "video", title: "shot.mp4", duration: 10 }]
  })));
  await page.setContent(`
    <input id="editorProjectName"><select id="editorAspect"><option>16:9</option></select>
    <select id="editorTransition"><option value="cut">cut</option></select><input id="editorShowTitles" type="checkbox">
    <div id="editorVideoTrack"></div><div id="editorAudioTrack"></div><div id="editorTitleTrack"></div>
    <span id="editorTimelineStatus"></span>
  `);
  await page.addScriptTag({ path: path.resolve("workspace-studio.js") });
  const duration = page.getByRole("spinbutton", { name: "Длительность: shot.mp4" });
  await expect(duration).toHaveValue("10");
  await duration.fill("45");
  await duration.dispatchEvent("change");
  await expect(page.locator("#editorTimelineStatus")).toContainText("0:45 общей длительности");
  await expect.poll(() => page.evaluate(() => JSON.parse(localStorage.getItem("pwa-studio-edit-plan-v1")).clips[0].duration)).toBe(45);
  await duration.fill("99999");
  await duration.dispatchEvent("change");
  await expect(page.getByRole("spinbutton", { name: "Длительность: shot.mp4" })).toHaveValue("3600");
  await expect(page.locator("#editorTimelineStatus")).toContainText("60:00 общей длительности");
});


test("video clip in and out points persist and recalculate the selected segment duration", async ({ page }) => {
  await page.route("https://studio-editor-trim.test/**", route => route.fulfill({contentType:"text/html",body:"<!doctype html><html><body></body></html>"}));
  await page.goto("https://studio-editor-trim.test/");
  await page.evaluate(() => localStorage.setItem("pwa-studio-edit-plan-v1", JSON.stringify({
    name: "Trim test", aspect: "16:9", transition: "cut", showTitles: true,
    clips: [{ id: "clip-trim", kind: "video", title: "source.mp4", duration: 20, sourceDuration: 120, trimStart: 5, trimEnd: 25 }]
  })));
  await page.setContent(`
    <input id="editorProjectName"><select id="editorAspect"><option>16:9</option></select>
    <select id="editorTransition"><option value="cut">cut</option></select><input id="editorShowTitles" type="checkbox">
    <div id="editorVideoTrack"></div><div id="editorAudioTrack"></div><div id="editorTitleTrack"></div>
    <div id="editorPreview"></div><span id="editorPreviewCaption"></span><span id="editorTimelineStatus"></span>
  `);
  await page.addScriptTag({ path: path.resolve("workspace-studio.js") });
  const inPoint = page.getByRole("spinbutton", { name: "Начало, сек.: source.mp4" });
  const outPoint = page.getByRole("spinbutton", { name: "Конец, сек.: source.mp4" });
  await expect(inPoint).toHaveValue("5");
  await expect(outPoint).toHaveValue("25");
  await inPoint.fill("8");
  await inPoint.dispatchEvent("change");
  await expect.poll(() => page.evaluate(() => JSON.parse(localStorage.getItem("pwa-studio-edit-plan-v1")).clips[0].duration)).toBe(17);
  await outPoint.fill("20");
  await outPoint.dispatchEvent("change");
  await expect.poll(() => page.evaluate(() => {
    const clip = JSON.parse(localStorage.getItem("pwa-studio-edit-plan-v1")).clips[0];
    return [clip.trimStart, clip.trimEnd, clip.duration];
  })).toEqual([8, 20, 12]);
  await expect(page.locator("#editorTimelineStatus")).toContainText("0:12 общей длительности");
});


test("video trim controls snap to the source frame rate and persist after reload", async ({ page }) => {
  await page.route("https://studio-frame-trim.test/**", route => route.fulfill({contentType:"text/html",body:"<!doctype html><html><body></body></html>"}));
  await page.goto("https://studio-frame-trim.test/");
  const initial = {
    name: "Frame trim test", aspect: "16:9", transition: "cut", showTitles: true,
    clips: [{ id: "frame-clip", kind: "video", title: "source-25fps.mp4", duration: 3, sourceDuration: 10, sourceFrameRate: 25, trimStart: 1, trimEnd: 4 }]
  };
  await page.evaluate(value => localStorage.setItem("pwa-studio-edit-plan-v1", JSON.stringify(value)), initial);
  const shell = `
    <input id="editorProjectName"><select id="editorAspect"><option>16:9</option></select>
    <select id="editorTransition"><option value="cut">cut</option></select><input id="editorShowTitles" type="checkbox">
    <div id="editorVideoTrack"></div><div id="editorAudioTrack"></div><div id="editorTitleTrack"></div>
    <div id="editorPreview"></div><span id="editorPreviewCaption"></span><span id="editorTimelineStatus"></span>
  `;
  await page.setContent(shell);
  await page.addScriptTag({ path: path.resolve("workspace-studio.js") });
  const start = page.getByRole("spinbutton", { name: "Начало, сек.: source-25fps.mp4" });
  const end = page.getByRole("spinbutton", { name: "Конец, сек.: source-25fps.mp4" });
  await expect(start).toHaveAttribute("step", "0.04");
  await expect(end).toHaveAttribute("step", "0.04");
  await start.fill("1.03");
  await start.dispatchEvent("change");
  await expect.poll(() => page.evaluate(() => JSON.parse(localStorage.getItem("pwa-studio-edit-plan-v1")).clips[0].trimStart)).toBe(1.04);
  await end.fill("4.02");
  await end.dispatchEvent("change");
  await expect.poll(() => page.evaluate(() => {
    const clip = JSON.parse(localStorage.getItem("pwa-studio-edit-plan-v1")).clips[0];
    return [clip.trimStart, clip.trimEnd, clip.duration, clip.sourceFrameRate];
  })).toEqual([1.04, 4, 2.96, 25]);
  await page.reload();
  await page.setContent(shell);
  await page.addScriptTag({ path: path.resolve("workspace-studio.js") });
  await expect(page.getByRole("spinbutton", { name: "Начало, сек.: source-25fps.mp4" })).toHaveValue("1.04");
  await expect(page.getByRole("spinbutton", { name: "Конец, сек.: source-25fps.mp4" })).toHaveValue("4");
});


test("workspace bridge imports private library media locally and attaches character context without making a clip", async ({ page }) => {
  await page.route("https://studio-library-bridge.test/**", route => route.fulfill({contentType:"text/html",body:"<!doctype html><html><body></body></html>"}));
  await page.goto("https://studio-library-bridge.test/");
  await page.setContent(`
    <input id="editorProjectName"><select id="editorAspect"><option>16:9</option></select>
    <select id="editorTransition"><option value="cut">cut</option></select><input id="editorShowTitles" type="checkbox">
    <div id="editorAssetCount"></div><div id="editorAssetList"></div><div id="editorPreview"></div>
    <span id="editorPreviewCaption"></span><span id="editorImportStatus"></span><span id="editorTimelineStatus"></span>
    <div id="editorVideoTrack"></div><div id="editorAudioTrack"></div><div id="editorTitleTrack"></div>
  `);
  await page.evaluate(() => {
    window.__storedMedia = new Map();
    window.PWAStudioVideoExportStorage = {
      createMediaStorage: () => ({
        save: async (id, file, metadata) => { window.__storedMedia.set(id, { id, blob: file, name: file.name, type: file.type, size: file.size, role: metadata?.role || "" }); return { id }; },
        list: async () => [...window.__storedMedia.values()].map(({id,name,type,size,role}) => ({id,name,type,size,role})),
        get: async id => window.__storedMedia.get(id) || null
      })
    };
  });
  await page.addScriptTag({ path: path.resolve("workspace-studio.js") });
  const result = await page.evaluate(async () => {
    const file = new File([new Uint8Array([1,2,3])], "library-song.mp3", { type: "audio/mpeg" });
    const imported = await window.PWAStudioWorkspaceBridge.importLibraryAsset({id:"asset-1",file_name:"library-song.mp3",file_type:"audio/mpeg"}, file, "owner-1");
    const duplicate = await window.PWAStudioWorkspaceBridge.importLibraryAsset({id:"asset-1",file_name:"library-song.mp3",file_type:"audio/mpeg"}, file, "owner-1");
    const character = window.PWAStudioWorkspaceBridge.attachCharacter({id:"character-1",name:"Ариана",appearance_notes:"Рыжие волосы"});
    const context = window.PWAStudioWorkspaceBridge.getProjectContext();
    return { imported, duplicate, character, context, clips: JSON.parse(localStorage.getItem("pwa-studio-edit-plan-v1")).clips };
  });
  expect(result.imported.duplicate).toBe(false);
  expect(result.duplicate.duplicate).toBe(true);
  expect(result.character.duplicate).toBe(false);
  expect(result.context.characters).toEqual([{id:"character-1",name:"Ариана",description:"",appearance_notes:"Рыжие волосы",is_archived:false}]);
  expect(result.context.assetCount).toBe(1);
  expect(result.clips).toEqual([]);
  await expect(page.locator("#editorAssetCount")).toHaveText("1");
});
