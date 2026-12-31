"use strict";
const { chromium } = require("playwright");

(async () => {
  const endpoint = process.env.ANDROID_CDP_URL || "http://127.0.0.1:9222";
  const targetUrl = process.env.TARGET_URL || "https://lina1209.github.io/pwa-studio-creative-ai/";
  let browser;
  let lastConnectError;
  for (let attempt = 1; attempt <= 15; attempt += 1) {
    try {
      browser = await chromium.connectOverCDP(endpoint, { timeout: 10000 });
      break;
    } catch (error) {
      lastConnectError = error;
      if (attempt === 15) break;
      console.warn(`Chrome DevTools connection attempt ${attempt}/15 failed; retrying: ${error.message}`);
      await new Promise(resolve => setTimeout(resolve, 2000));
    }
  }
  if (!browser) throw new Error(`Could not connect to Android Chrome DevTools after 15 attempts: ${lastConnectError && lastConnectError.message}`);
  try {
    const contexts = browser.contexts();
    if (!contexts.length) throw new Error("Android Chrome не создал browser context");
    const context = contexts[0];
    let pages = context.pages();
    let page = pages.find(item => item.url().startsWith(targetUrl)) || pages[0];
    if (!page) page = await context.newPage();
    await page.waitForLoadState("domcontentloaded", { timeout: 60000 }).catch(() => {});
    await page.goto(targetUrl, { waitUntil: "domcontentloaded", timeout: 60000 });
    await page.waitForTimeout(5000);

    const app = await page.evaluate(async () => {
      const nav = performance.getEntriesByType("navigation")[0];
      const dbName = "pwa-android-smoke-" + Date.now();
      let indexedDbOk = false;
      try {
        await new Promise((resolve, reject) => {
          const request = indexedDB.open(dbName, 1);
          request.onupgradeneeded = () => request.result.createObjectStore("probe");
          request.onsuccess = () => { request.result.close(); indexedDB.deleteDatabase(dbName); resolve(); };
          request.onerror = () => reject(request.error);
        });
        indexedDbOk = true;
      } catch {}
      let mediabunnyApi = [];
      let mediabunnyError = null;
      try {
        const api = await import("https://cdn.jsdelivr.net/npm/mediabunny@1.66.8/dist/bundles/mediabunny.min.mjs");
        mediabunnyApi = ["Input","ALL_FORMATS","BlobSource","Output","BufferTarget","Mp4OutputFormat","Conversion"].filter(key => Boolean(api[key]));
      } catch (error) { mediabunnyError = String(error && error.message || error); }
      return {
        url: location.href,
        title: document.title,
        readyState: document.readyState,
        secureContext: isSecureContext,
        webCodecs: Boolean(window.VideoEncoder && window.VideoDecoder),
        indexedDbOk,
        mediabunnyApi,
        mediabunnyError,
        navigationType: nav && nav.type
      };
    });

    if (!app.url.startsWith(targetUrl)) throw new Error("Открылся неожиданный URL: " + app.url);
    if (!app.indexedDbOk) throw new Error("IndexedDB недоступна на Android Chrome");
    if (app.mediabunnyApi.length !== 7) throw new Error("Mediabunny API неполный: " + JSON.stringify(app));
    console.log("ANDROID_CHROME_SMOKE_RESULT=" + JSON.stringify(app));
  } finally {
    await browser.close();
  }
})().catch(error => {
  console.error(error);
  process.exitCode = 1;
});
