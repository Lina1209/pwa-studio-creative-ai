"use strict";
const { chromium } = require("playwright");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const http = require("node:http");
const path = require("node:path");

(async () => {
  const htmlPath = path.join(__dirname, "video-export-browser-smoke.html");
  const server = http.createServer((request, response) => {
    response.writeHead(200, { "content-type": "text/html; charset=utf-8", "cache-control": "no-store" });
    response.end(fs.readFileSync(htmlPath));
  });
  await new Promise(resolve => server.listen(0, "127.0.0.1", resolve));
  const address = server.address();
  const browser = await chromium.launch({ headless: true, executablePath: process.env.CHROME_PATH || undefined });
  try {
    const page = await browser.newPage();
    const errors = [];
    const failedRequests = [];
    const consoleErrors = [];
    page.on("pageerror", error => errors.push(error.message));
    page.on("requestfailed", request => failedRequests.push({ url: request.url(), error: request.failure()?.errorText }));
    page.on("console", message => { if (message.type() === "error") consoleErrors.push(message.text()); });
    await page.goto("http://127.0.0.1:" + address.port + "/", { waitUntil: "load" });
    await page.waitForFunction(() => window.__mediabunnySmoke?.status === "ready" || window.__mediabunnySmoke?.status === "failed", { timeout: 30000 });
    const result = await page.evaluate(() => window.__mediabunnySmoke);
    assert.equal(result.status, "ready", JSON.stringify({ ...result, failedRequests, consoleErrors }) || "Mediabunny browser API did not initialize");
    for (const key of ["Input", "ALL_FORMATS", "BlobSource", "Output", "BufferTarget", "Mp4OutputFormat", "Conversion", "CanvasSource", "VideoSampleSink", "AudioSampleSink", "AudioBufferSource", "Quality"]) {
      assert.ok(result.api.includes(key), "Missing Mediabunny browser API: " + key);
    }
    assert.deepEqual(errors, []);
    console.log("Mediabunny browser smoke passed:", result.api.join(", "));
  } finally {
    await browser.close();
    await new Promise(resolve => server.close(resolve));
  }
})().catch(error => {
  console.error(error);
  process.exitCode = 1;
});
