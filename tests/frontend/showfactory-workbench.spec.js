const { test, expect } = require("@playwright/test");
const path = require("node:path");

async function openShowFactory(page, withLibrary = false) {
  await page.route("https://showfactory.test/**", route => route.fulfill({
    contentType: "text/html",
    body: "<!doctype html><html><body></body></html>"
  }));
  await page.goto("https://showfactory.test/");
  await page.setContent(`
    <main>
      <div class="movie-hero-actions"><button id="movieStart">New film</button></div>
      <section class="movie-workbench"></section>
      <form id="imageGenerationForm"><select id="imageGenerationCharacter"><option value="library-ariana">Ариана — Феникс</option></select></form>
    </main>
  `);
  await page.evaluate((enableLibrary) => {
    const project = { id: "project-test", name: "Тестовый фильм", showFactory: null };
    window.PWAStudioShowFactoryBridge = {
      listProjects: () => [{ id: project.id, name: project.name }],
      getProject: id => id === project.id ? project : null,
      generateWritersRoom: async payload => { window.__writerPayload = payload; return { draft: "Название: Город света\\n\\nСцена 1: Алиса находит карту.", provider: "mock", model: "mock-writer" }; },
      save: (id, value) => {
        if (id !== project.id) throw new Error("unknown project");
        project.showFactory = structuredClone(value);
        window.__savedShowFactory = project.showFactory;
        return project;
      }
    };
    if (enableLibrary) {
      localStorage.setItem("pwa-studio-api-url", "https://api.test.invalid");
      window.PWA_SUPABASE_CONFIG = { url: "https://supabase.test.invalid", publishableKey: "test-public-key" };
      window.supabase = { createClient: () => ({ auth: { getSession: async () => ({ data: { session: { access_token: "test-session-token" } } }) } }) };
    }
  }, withLibrary);
  await page.addScriptTag({ path: path.resolve("showfactory-core.js") });
  await page.addScriptTag({ path: path.resolve("showfactory.js") });
  await expect(page.locator("#showFactoryOpen")).toBeVisible();
  await page.locator("#showFactoryOpen").click();
  await expect(page.locator("#showFactoryPanel")).toBeVisible();
}

test("ShowFactory opens from Mini Cinema and saves Show Bible edits", async ({ page }) => {
  await openShowFactory(page);
  await page.locator("#sfLogline").fill("Героиня ищет потерянный город.");
  await page.locator('[data-tab="writers"]').click();
  await page.locator("#sfBrief").fill("Героиня получает карту. Она проходит испытание. Город найден.");
  await page.locator("#sfBeats").click();
  await expect(page.locator("#sfBeatList li")).toHaveCount(3);
  await page.locator('[data-tab="bible"]').click();
  await expect(page.locator("#sfLogline")).toHaveValue("Героиня ищет потерянный город.");
  await page.locator("#sfSave").click();
  await expect(page.locator("#sfStatus")).toContainText("сохранён в проекте");
});

test("Character Lock and scene blocking can be added and saved", async ({ page }) => {
  await openShowFactory(page);
  await page.locator('[data-tab="characters"]').click();
  await page.locator("#sfAddCharacter").click();
  await page.locator('[data-char="0"][data-key="name"]').fill("Алиса");
  await page.locator('[data-char="0"][data-key="appearanceLock"]').fill("Рыжие волосы, зелёные глаза");
  await page.locator('[data-char="0"][data-key="voiceLock"]').fill("Мягкий русский голос");
  await page.locator('[data-tab="scenes"]').click();
  await page.locator("#sfAddScene").click();
  await page.locator('[data-scene="0"][data-key="title"]').fill("Встреча у ворот");
  await page.locator('[data-scene="0"][data-key="camera"]').fill("Общий план, затем крупный");
  await page.locator("#sfSave").click();
  await expect(page.locator("#sfStatus")).toContainText("сохранён в проекте");
  const saved = await page.evaluate(() => window.__savedShowFactory);
  expect(saved.characters[0].name).toBe("Алиса");
  expect(saved.characters[0].appearanceLock).toContain("зелёные глаза");
  expect(saved.scenes[0].title).toBe("Встреча у ворот");
  expect(saved.scenes[0].camera).toContain("крупный");
});

test("AI Writers Room sends canon context, renders editable draft and saves it", async ({ page }) => {
  await openShowFactory(page);
  await page.locator("#sfLogline").fill("Алиса ищет затерянный город.");
  await page.locator('[data-tab="writers"]').click();
  await page.locator("#sfBrief").fill("Приключение Алисы начинается с древней карты и загадки.");
  await page.locator("#sfAiWrite").click();
  await expect(page.locator("#sfDraft")).toHaveValue(/Город света/);
  const payload = await page.evaluate(() => window.__writerPayload);
  expect(payload.brief).toContain("древней карты");
  expect(payload.bible.logline).toContain("затерянный город");
  await page.locator("#sfDraft").fill("Отредактированный сценарий.");
  await page.locator("#sfSave").click();
  const saved = await page.evaluate(() => window.__savedShowFactory);
  expect(saved.writersRoom.draft).toBe("Отредактированный сценарий.");
});

test("Character Lock links a private library character and selects its existing image reference", async ({ page }) => {
  await page.route("https://api.test.invalid/**", async route => {
    const url = new URL(route.request().url());
    if (url.pathname === "/api/characters") {
      return route.fulfill({ json: [{
        id: "library-ariana",
        name: "Ариана — Феникс",
        description: "Главная героиня эпического фэнтези.",
        appearance_notes: "Длинные огненно-рыжие волосы, изумрудные глаза и золотистые веснушки.",
        is_archived: false
      }] });
    }
    return route.fulfill({ status: 404, json: { detail: "unexpected_test_request" } });
  });
  await openShowFactory(page, true);
  await page.locator('[data-tab="characters"]').click();
  await expect(page.locator("#sfStatus")).toContainText("Библиотека персонажей загружена");
  await page.locator("#sfAddCharacter").click();
  await page.locator('[data-library-character="0"]').selectOption("library-ariana");
  await expect(page.locator('[data-char="0"][data-key="name"]')).toHaveValue("Ариана — Феникс");
  await expect(page.locator('[data-char="0"][data-key="appearanceLock"]')).toContainText("огненно-рыжие волосы");
  await page.locator('[data-use-character="0"]').click();
  await expect(page.locator("#imageGenerationCharacter")).toHaveValue("library-ariana");
  await page.locator("#sfSave").click();
  const saved = await page.evaluate(() => window.__savedShowFactory);
  expect(saved.characters[0].libraryId).toBe("library-ariana");
  expect(saved.characters[0].appearanceLock).toContain("изумрудные глаза");
});