"use strict";
const { chromium } = require("playwright");
const assert = require("node:assert/strict");

(async () => {
  const browser = await chromium.launch({ headless: true });
  try {
    const page = await browser.newPage();
    const errors = [];
    page.on("pageerror", error => errors.push(error.message));
    await page.goto("file://" + process.cwd() + "/tests/frontend/video-export-browser-smoke.html");
    await page.waitForFunction(() => window.__mediabunnySmoke?.status === "ready" || window.__mediabunnySmoke?.status === "failed", { timeout: 30000 });
    const result = await page.evaluate(() => window.__mediabunnySmoke);
    assert.equal(result.status, "ready", result.error || "Mediabunny browser API did not initialize");
    for (const key of ["Input", "ALL_FORMATS", "BlobSource", "Output", "BufferTarget", "Mp4OutputFormat", "Conversion"]) {
      assert.ok(result.api.includes(key), "Missing Mediabunny browser API: " + key);
    }
    assert.deepEqual(errors, []);
    console.log("Mediabunny browser smoke passed:", result.api.join(", "));
  } finally {
    await browser.close();
  }
})().catch(error => {
  console.error(error);
  process.exitCode = 1;
});
