const { test, expect } = require("@playwright/test");

const ownerB = { id: "owner-b", email: "owner-b@example.test", user_metadata: { display_name: "Owner B" } };
const pngBytes = Buffer.from("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+/p7sAAAAASUVORK5CYII=", "base64");
function asset(id, file_name, mime_type = "image/png", archived = false) {
  return { id, file_name, file_type: mime_type, created_at: "2026-12-04T00:00:00Z", archived,
    metadata: { mime_type, file_size_bytes: 68, sha256: "sha-" + id } };
}

test("media library browser flow: upload, search, filters, pagination, archive, duplicates, download and account isolation", async ({ page }) => {
  let rowsByUser = {
    "owner-a": Array.from({ length: 31 }, (_, i) => asset("a-" + i, i === 0 ? "first-image.png" : "image-" + i + ".png")),
    "owner-b": [asset("b-only", "owner-b-private.png")]
  };
  let links = [];
  let uploadedAsset = null;
  const calls = [];
  const pageErrors = [];
  page.on("pageerror", error => pageErrors.push(error.message));

  await page.route("https://cdn.jsdelivr.net/npm/@supabase/supabase-js@2", route => route.fulfill({
    contentType: "application/javascript",
    body: `
      (() => {
        const makeQuery = () => {
          const q = {};
          ["select","insert","update","delete","eq","neq","in","order","limit","range","match","is","upsert"].forEach(k => q[k] = () => q);
          q.single = async () => ({ data: null, error: null });
          q.maybeSingle = async () => ({ data: null, error: null });
          q.then = (resolve, reject) => Promise.resolve({ data: [], error: null }).then(resolve, reject);
          return q;
        };
        window.supabase = { createClient: () => ({
          auth: {
            getSession: async () => ({ data: { session: {"access_token":"browser-test-token-owner-a","token_type":"bearer","user":{"id":"owner-a","email":"owner-a@example.test","user_metadata":{"display_name":"Owner A"}}} }, error: null }),
            onAuthStateChange: callback => { window.__authCallback = callback; return { data: { subscription: { unsubscribe() {} } } }; },
            signOut: async () => ({ error: null })
          },
          from: () => makeQuery(),
          rpc: async () => ({ data: null, error: null })
        }) };
        window.__switchTestUser = user => window.__authCallback && window.__authCallback("SIGNED_IN", {
          access_token: "browser-test-token-" + user.id, token_type: "bearer", user
        });
      })();
    `
  }));
  await page.route("https://cdn.tailwindcss.com", route => route.fulfill({ contentType: "application/javascript", body: "" }));
  await page.addInitScript(() => localStorage.setItem("pwa-studio-api-url", "http://127.0.0.1:4173"));
  await page.route("http://127.0.0.1:4173/mock-storage/**", route => route.fulfill({ status: 200, body: "" }));
  await page.route("http://127.0.0.1:4173/mock-download/**", route => route.fulfill({ status: 200, body: "download-ok" }));

  await page.route("http://127.0.0.1:4173/api/**", async route => {
    const request = route.request();
    const url = new URL(request.url());
    const path = url.pathname;
    const method = request.method();
    const userId = request.headers()["authorization"]?.split("browser-test-token-")[1] || "owner-a";
    calls.push({ path, method, userId });

    if (path === "/api/media/uploads/prepare" && method === "POST") {
      const body = request.postDataJSON();
      uploadedAsset = asset("uploaded-" + Date.now(), body.file_name, body.mime_type);
      return route.fulfill({ json: { asset_id: uploadedAsset.id, upload_url: "http://127.0.0.1:4173/mock-storage/" + uploadedAsset.id, mime_type: body.mime_type } });
    }
    if (path === "/api/media/uploads/complete" && method === "POST") {
      rowsByUser[userId] = [uploadedAsset, ...(rowsByUser[userId] || [])];
      return route.fulfill({ json: uploadedAsset });
    }
    if (path === "/api/media/assets" && method === "GET") {
      const archivedOnly = url.searchParams.get("archived_only") === "true";
      const offset = Number(url.searchParams.get("offset") || 0);
      const limit = Number(url.searchParams.get("limit") || 30);
      const rows = (rowsByUser[userId] || []).filter(row => Boolean(row.archived) === archivedOnly);
      return route.fulfill({ json: rows.slice(offset, offset + limit) });
    }
    const assetMatch = path.match(/^\/api\/media\/assets\/([^/]+)(?:\/(duplicates|download|archive|restore))?$/);
    if (assetMatch) {
      const [, id, action] = assetMatch;
      const rows = rowsByUser[userId] || [];
      const found = rows.find(row => row.id === id);
      if (!found) return route.fulfill({ status: 404, json: { detail: "Not found" } });
      if (action === "duplicates") return route.fulfill({ json: rows.filter(row => row.id !== id && row.file_name === found.file_name) });
      if (action === "download") return route.fulfill({ json: { signed_url: "http://127.0.0.1:4173/mock-download/" + id } });
      if (action === "archive" && method === "POST") found.archived = true;
      if (action === "restore" && method === "POST") found.archived = false;
      return route.fulfill({ json: found });
    }
    if (path === "/api/media/links" && method === "GET") return route.fulfill({ json: links.filter(link => link.owner_id === userId) });
    if (path === "/api/media/links" && method === "POST") {
      const body = request.postDataJSON();
      const link = { id: "link-" + links.length, asset_id: body.asset_id, owner_id: userId, metadata: body.metadata || {} };
      links.push(link);
      return route.fulfill({ json: link });
    }
    if (path.startsWith("/api/media/links/") && method === "DELETE") {
      links = links.filter(link => link.id !== path.split("/").pop());
      return route.fulfill({ json: { unlinked: true } });
    }
    return route.fulfill({ json: [] });
  });

  await page.goto("/index.html");
  await page.locator('.nav-item[data-view="library"]').click();
  await expect(page.locator("#mediaLibraryStatus")).toContainText("Активных материалов: 30");
  await expect(page.locator(".media-card")).toHaveCount(30);
  await expect(page.locator("#mediaLoadMore")).toBeVisible();

  await page.locator("#mediaLoadMore").click();
  await expect(page.locator(".media-card")).toHaveCount(31);
  await expect(page.locator("#mediaLibraryStatus")).toContainText("Активных материалов: 31");

  await page.locator("#mediaSearch").fill("first-image");
  await expect(page.locator(".media-card")).toHaveCount(1);
  await expect(page.locator(".media-card b")).toHaveText("first-image.png");
  await page.locator("#mediaSearch").fill("");

  await page.locator("#mediaTypeFilter").selectOption("video");
  await expect(page.locator(".media-empty")).toContainText("ничего не найдено");
  await page.locator("#mediaTypeFilter").selectOption("all");

  const firstCard = page.locator(".media-card").filter({ hasText: "first-image.png" });
  await firstCard.getByRole("button", { name: "Проверить дубли" }).click();
  await expect(page.locator("#mediaLibraryStatus")).toContainText("Точных совпадений не найдено");
  await firstCard.getByRole("button", { name: "Скачать" }).click();
  await expect(page.locator("#mediaLibraryStatus")).toContainText("Ссылка на скачивание подготовлена");

  await firstCard.getByRole("button", { name: "В архив" }).click();
  await expect(page.locator("#mediaLibraryStatus")).toContainText("Активных материалов: 30");
  await page.locator("#mediaArchiveFilter").selectOption("archived");
  await expect(page.locator(".media-card b")).toHaveText("first-image.png");
  await page.locator(".media-card").getByRole("button", { name: "Восстановить" }).click();
  await expect(page.locator("#mediaLibraryStatus")).toContainText("Архив пуст.");
  await page.locator("#mediaArchiveFilter").selectOption("active");

  await page.locator("#mediaUploadInput").setInputFiles({ name: "browser-upload.png", mimeType: "image/png", buffer: pngBytes });
  // The UI reports the number of currently loaded rows, not the server-wide
  // total. A reset intentionally returns to the first 30-item page.
  await expect(page.locator(".media-card b").filter({ hasText: "browser-upload.png" })).toBeVisible();
  await expect(page.locator("#mediaLibraryStatus")).toContainText("Активных материалов: 30");
  expect(calls.some(call => call.path.endsWith("/uploads/prepare"))).toBeTruthy();
  expect(calls.some(call => call.path.endsWith("/uploads/complete"))).toBeTruthy();
  await page.locator("#mediaLoadMore").click();
  await expect(page.locator(".media-card")).toHaveCount(32);
  await expect(page.locator("#mediaLibraryStatus")).toContainText("Активных материалов: 32");

  // Verify the mocked Supabase listener exists before simulating an account switch.
  expect(await page.evaluate(() => typeof window.__authCallback === "function")).toBeTruthy();
  await page.evaluate(user => window.__switchTestUser(user), ownerB);
  // Auth state changes schedule the library refresh on the next event-loop turn.
  try {
    await page.waitForFunction(
      () => document.querySelector("#mediaLibraryStatus")?.textContent?.includes("Активных материалов: 1"),
      null,
      { timeout: 5000 }
    );
  } catch {
    const diagnostics = await page.evaluate(() => ({
      callbackRegistered: typeof window.__authCallback === "function",
      libraryActive: document.querySelector("#view-library")?.classList.contains("active"),
      status: document.querySelector("#mediaLibraryStatus")?.textContent,
      pageErrors: window.__mediaLibraryTestPageErrors || []
    }));
    throw new Error("Owner B media request was not sent. " + JSON.stringify({
      ...diagnostics,
      pageErrors,
      calls: calls.slice(-8)
    }));
  }
  await expect(page.locator("#mediaLibraryStatus")).toContainText("Активных материалов: 1");
  await expect(page.locator(".media-card b")).toHaveText("owner-b-private.png");
  await expect(page.locator(".media-card b")).not.toContainText("browser-upload.png");
  expect(calls.some(call => call.path === "/api/media/assets" && call.userId === "owner-b")).toBeTruthy();
});
