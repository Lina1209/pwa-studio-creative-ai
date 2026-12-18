"use strict";
const { test, expect } = require("@playwright/test");
const path = require("node:path");

test("a delayed character response from the previous account cannot replace the new account library", async ({ page }) => {
  await page.setContent(`
    <div id="characterLibraryStatus"></div>
    <div id="characterGrid"></div>
    <button id="characterNewButton"></button>
    <button id="characterCancel"></button>
    <input id="characterShowArchived" type="checkbox" />
    <form id="characterForm" hidden>
      <div id="characterFormTitle"></div>
      <input id="characterName" />
      <textarea id="characterDescription"></textarea>
      <textarea id="characterAppearance"></textarea>
      <div id="characterFormFeedback"></div>
      <button id="characterSave"></button>
    </form>
  `);
  await page.evaluate(() => {
    Object.defineProperty(window, "localStorage", {
      configurable: true,
      value: { getItem: () => null, setItem() {}, removeItem() {} }
    });
    const sessionA = { access_token: "token-account-a", user: { id: "account-a" } };
    window.__sessionCallback = null;
    window.__oldAuth = null;
    window.__newAuth = null;
    window.__resolveOldCharacters = null;
    window.PWA_SUPABASE_CONFIG = { url: "https://supabase.example", publishableKey: "public-test-key" };
    window.supabase = {
      createClient: () => ({
        auth: {
          getSession: async () => ({ data: { session: sessionA } }),
          onAuthStateChange: callback => { window.__sessionCallback = callback; return { data: { subscription: { unsubscribe() {} } } }; }
        }
      })
    };
    window.fetch = (url, options = {}) => {
      const headers = new Headers(options.headers || {});
      const authorization = headers.get("Authorization");
      if (String(url).includes("/api/characters?limit=100")) {
        if (authorization === "Bearer token-account-a") {
          window.__oldAuth = authorization;
          // Deliberately ignore AbortSignal to model a response that wins a cancellation race.
          return new Promise(resolve => {
            window.__resolveOldCharacters = () => resolve(new Response(JSON.stringify([{
              id: "character-a", name: "Персонаж аккаунта A", description: "", appearance_notes: "", is_archived: false
            }]), { status: 200, headers: { "Content-Type": "application/json" } }));
          });
        }
        window.__newAuth = authorization;
        return Promise.resolve(new Response(JSON.stringify([{
          id: "character-b", name: "Персонаж аккаунта B", description: "", appearance_notes: "", is_archived: false
        }]), { status: 200, headers: { "Content-Type": "application/json" } }));
      }
      if (String(url).includes("/api/media?")) {
        return Promise.resolve(new Response(JSON.stringify({ items: [] }), {
          status: 200, headers: { "Content-Type": "application/json" }
        }));
      }
      if (String(url).includes("/references")) {
        return Promise.resolve(new Response("[]", { status: 200, headers: { "Content-Type": "application/json" } }));
      }
      return Promise.resolve(new Response("{}", { status: 200, headers: { "Content-Type": "application/json" } }));
    };
  });
  await page.addScriptTag({ path: path.resolve("character-library-ui.js") });
  await expect.poll(() => page.evaluate(() => window.__oldAuth)).toBe("Bearer token-account-a");

  await page.evaluate(() => window.__sessionCallback("SIGNED_IN", {
    access_token: "token-account-b", user: { id: "account-b" }
  }));
  await expect.poll(() => page.evaluate(() => window.__newAuth)).toBe("Bearer token-account-b");
  await expect(page.locator("#characterGrid")).toContainText("Персонаж аккаунта B");
  await expect(page.locator("#characterLibraryStatus")).toContainText("Загружено персонажей: 1");

  await page.evaluate(() => window.__resolveOldCharacters());
  await expect(page.locator("#characterGrid")).toContainText("Персонаж аккаунта B");
  await expect(page.locator("#characterGrid")).not.toContainText("Персонаж аккаунта A");
  await expect(page.locator("#characterLibraryStatus")).toContainText("Загружено персонажей: 1");
});
