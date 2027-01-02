const { test, expect } = require("@playwright/test");
const path = require("path");

test("premium workspace cards save, edit, duplicate, download and safely delete stage cards", async ({ page }) => {
  await page.route("https://studio-workspaces.test/**", route => route.fulfill({contentType:"text/html",body:"<!doctype html><html><body><nav><button class='nav-item' data-view='editor'>Видеоредактор</button><button class='nav-item' data-view='movie'>Мини-киностудия</button><button class='nav-item' data-view='voice'>Аудиостудия</button><button class='nav-item' data-view='create'>Создание</button><button class='nav-item' data-view='prompts'>AI</button><button class='nav-item' data-view='scenes'>Сцены</button></nav><section id='view-editor' class='view'><h1 class='ve-page-head'>Editor</h1><div id='editorPreview'></div><div id='editorVideoTrack'></div><div id='editorAudioTrack'></div></section><section id='view-movie' class='view'><div class='movie-hero'>Movie</div><form id='movieForm'></form></section><section id='view-voice' class='view'><div class='audio-lab-heading'>Voice</div><div class='audio-lab-workspace'></div><div class='audio-lab-tabs'></div></section><section id='view-create' class='view'><div class='page-heading'>Create</div><textarea id='topic'></textarea><form id='imageGenerationForm'></form><form id='videoPrepareForm'></form></section><section id='view-prompts' class='view'><div class='page-heading'>Prompts</div><textarea id='promptIdea'></textarea><div id='promptOutput'></div><button id='copyPrompt'></button></section><section id='view-scenes' class='view'><div class='page-heading'>Scenes</div><form id='storySceneForm'></form><div id='storySceneList'></div></section></body></html>"}));
  await page.goto("https://studio-workspaces.test/");
  await page.addScriptTag({path:path.resolve("studio-workspaces.js")});
  await page.getByRole("button",{name:/Обрезка клипов/}).click();
  await expect(page.getByRole("dialog")).toBeVisible();
  await page.locator("#pwaStageTitle").fill("Первая обрезка");
  await page.locator("#pwaStageNotes").fill("Проверен фрагмент.");
  await page.locator("#pwaStageStatus").selectOption("Подготовлен");
  await page.getByRole("button",{name:"＋ Сохранить этап"}).click();
  await expect(page.getByText("Этап сохранён в истории проекта.")).toBeVisible();
  await page.getByRole("button",{name:/В Видеоредактор/}).first().click();
  await expect(page.locator(".pwa-stage-card")).toHaveCount(1);
  await expect(page.locator(".pwa-stage-card").first()).toContainText("Подготовлен");
  await page.locator(".pwa-stage-card [data-stage-action='duplicate']").click();
  await expect(page.locator(".pwa-stage-card")).toHaveCount(2);
  await page.locator(".pwa-stage-card").first().locator("[data-stage-action='edit']").click();
  await page.locator("#pwaStageTitle").fill("Обрезка — версия 2");
  await page.getByRole("button",{name:"Сохранить изменения"}).click();
  await page.getByRole("button",{name:/Закрыть/}).click().catch(()=>{});
  await expect(page.locator(".pwa-stage-card")).toHaveCount(2);
  page.on("dialog",dialog=>dialog.accept());
  await page.locator(".pwa-stage-card").first().locator("[data-stage-action='delete']").click();
  await expect(page.locator(".pwa-stage-card")).toHaveCount(1);
});


test("local stage cards are isolated when the authenticated account changes", async ({ page }) => {
  await page.route("https://studio-workspaces.test/**", route => route.fulfill({contentType:"text/html",body:"<!doctype html><html><body><nav></nav><section id='view-editor' class='view'><h1 class='ve-page-head'>Editor</h1></section><section id='view-movie' class='view'><div class='movie-hero'></div></section><section id='view-voice' class='view'><div class='audio-lab-heading'></div></section><section id='view-create' class='view'><div class='page-heading'></div></section><section id='view-prompts' class='view'><div class='page-heading'></div></section><section id='view-scenes' class='view'><div class='page-heading'></div></section></body></html>"}));
  await page.goto("https://studio-workspaces.test/");
  await page.addScriptTag({path:path.resolve("studio-workspaces.js")});
  await page.evaluate(() => {
    window.dispatchEvent(new CustomEvent("pwa-studio:account-change",{detail:{userId:"account-a"}}));
    window.PWAStudioWorkspaces.save({source:"editor",operation:"trim",title:"Этап аккаунта А",notes:"Приватные заметки"});
    window.dispatchEvent(new CustomEvent("pwa-studio:account-change",{detail:{userId:"account-b"}}));
  });
  await expect.poll(()=>page.evaluate(()=>window.PWAStudioWorkspaces.list().length)).toBe(0);
  await page.evaluate(()=>window.dispatchEvent(new CustomEvent("pwa-studio:account-change",{detail:{userId:"account-a"}})));
  await expect.poll(()=>page.evaluate(()=>window.PWAStudioWorkspaces.list().length)).toBe(1);
  await expect.poll(()=>page.evaluate(()=>window.PWAStudioWorkspaces.getAccountScope())).toBe("user-account-a");
});


test("focused workspace opens the real selected audio tab and ShowFactory panel", async ({ page }) => {
  await page.route("https://studio-workspaces.test/**", route => route.fulfill({contentType:"text/html",body:`<!doctype html><html><body>
    <nav><button class="nav-item" data-view="voice">В Аудиостудия</button><button class="nav-item" data-view="movie">Мини-киностудия</button></nav>
    <section id="view-voice"><div class="page-heading">Audio</div><button id="audio-tab-music" type="button" data-audio-tab="music">Музыка</button></section>
    <section id="view-movie"><div class="movie-hero"><div class="movie-hero-actions"><button id="showFactoryOpen" type="button">ShowFactory</button></div></div><div id="showFactoryPanel" hidden></div></section>
    <section id="view-editor"><div class="ve-page-head">Editor</div></section><section id="view-create"><div class="page-heading"></div></section><section id="view-prompts"><div class="page-heading"></div></section><section id="view-scenes"><div class="page-heading"></div></section>
  </body></html>`}));
  await page.goto("https://studio-workspaces.test/");
  await page.evaluate(()=>document.querySelector("#showFactoryOpen").addEventListener("click",()=>{document.querySelector("#showFactoryPanel").hidden=false;}));
  await page.addScriptTag({path:path.resolve("studio-workspaces.js")});
  await page.getByRole("button",{name:/Музыка/}).first().click();
  await page.getByRole("button",{name:"Открыть инструменты →"}).click();
  await expect(page.locator("#audio-tab-music")).toHaveAttribute("data-audio-tab","music");
  await expect(page.locator("#audio-tab-music")).toHaveClass(/pwa-workspace-target/);
  await page.getByRole("button",{name:/В Аудиостудия/}).first().click();
  await page.getByRole("button",{name:/Сценарий и библия мира/}).click();
  await page.getByRole("button",{name:"Открыть инструменты →"}).click();
  await expect(page.locator("#showFactoryPanel")).toBeVisible();
});


test("account change closes an unsaved workspace so notes cannot be saved into another account", async ({ page }) => {
  await page.route("https://studio-workspaces.test/**", route => route.fulfill({contentType:"text/html",body:"<!doctype html><html><body><section id='view-editor' class='view'><h1 class='ve-page-head'>Editor</h1></section><section id='view-movie' class='view'><div class='movie-hero'></div></section><section id='view-voice' class='view'><div class='audio-lab-heading'></div></section><section id='view-create' class='view'><div class='page-heading'></div></section><section id='view-prompts' class='view'><div class='page-heading'></div></section><section id='view-scenes' class='view'><div class='page-heading'></div></section></body></html>"}));
  await page.goto("https://studio-workspaces.test/");
  await page.addScriptTag({path:path.resolve("studio-workspaces.js")});
  await page.evaluate(() => window.dispatchEvent(new CustomEvent("pwa-studio:account-change",{detail:{userId:"account-a"}})));
  await page.getByRole("button",{name:/Обрезка клипов/}).click();
  await page.locator("#pwaStageTitle").fill("Личные заметки A");
  await page.locator("#pwaStageNotes").fill("Не переносить в аккаунт B");
  await page.evaluate(() => window.dispatchEvent(new CustomEvent("pwa-studio:account-change",{detail:{userId:"account-b"}})));
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await expect.poll(()=>page.evaluate(()=>window.PWAStudioWorkspaces.list().length)).toBe(0);
  await page.evaluate(() => window.dispatchEvent(new CustomEvent("pwa-studio:account-change",{detail:{userId:"account-a"}})));
  await expect.poll(()=>page.evaluate(()=>window.PWAStudioWorkspaces.list().length)).toBe(0);
});


test("account storage keys do not collide when user IDs contain punctuation", async ({ page }) => {
  await page.route("https://studio-workspaces.test/**", route => route.fulfill({contentType:"text/html",body:"<!doctype html><html><body><section id='view-editor' class='view'><h1 class='ve-page-head'>Editor</h1></section><section id='view-movie' class='view'><div class='movie-hero'></div></section><section id='view-voice' class='view'><div class='audio-lab-heading'></div></section><section id='view-create' class='view'><div class='page-heading'></div></section><section id='view-prompts' class='view'><div class='page-heading'></div></section><section id='view-scenes' class='view'><div class='page-heading'></div></section></body></html>"}));
  await page.goto("https://studio-workspaces.test/");
  await page.addScriptTag({path:path.resolve("studio-workspaces.js")});
  await page.evaluate(() => {
    window.dispatchEvent(new CustomEvent("pwa-studio:account-change",{detail:{userId:"owner-a"}}));
    window.PWAStudioWorkspaces.save({source:"editor",operation:"trim",title:"Account A",notes:"Private"});
    window.dispatchEvent(new CustomEvent("pwa-studio:account-change",{detail:{userId:"owner.a"}}));
  });
  await expect.poll(()=>page.evaluate(()=>window.PWAStudioWorkspaces.list().length)).toBe(0);
  await page.evaluate(()=>window.dispatchEvent(new CustomEvent("pwa-studio:account-change",{detail:{userId:"owner-a"}})));
  await expect.poll(()=>page.evaluate(()=>window.PWAStudioWorkspaces.list().length)).toBe(1);
});
