const { test } = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");

const root = path.resolve(__dirname, "../..");
const html = fs.readFileSync(path.join(root, "index.html"), "utf8");
const serviceWorker = fs.readFileSync(path.join(root, "sw.js"), "utf8");

function localAssetPath(reference) {
  const url = new URL(reference, "https://pwa-studio.test/");
  if (url.origin !== "https://pwa-studio.test") return null;
  return path.join(root, decodeURIComponent(url.pathname).replace(/^\/+/, ""));
}

test("all local script and link references in index.html resolve to repository assets", () => {
  const references = [...html.matchAll(/\b(?:src|href)\s*=\s*["']([^"']+)["']/gi)]
    .map(match => match[1])
    .filter(value => value && !/^(?:#|data:|blob:|javascript:|mailto:|tel:|\/\/)/i.test(value));

  const missing = references.filter(reference => {
    const target = localAssetPath(reference);
    return target && !fs.existsSync(target);
  });

  assert.deepEqual(missing, [], `Missing local HTML assets: ${missing.join(", ")}`);
});

test("every precached service-worker asset exists in the repository", () => {
  const match = serviceWorker.match(/const CORE_ASSETS\s*=\s*\[([\s\S]*?)\];/);
  assert.ok(match, "CORE_ASSETS array must be present in sw.js");

  const assets = [...match[1].matchAll(/["']([^"']+)["']/g)].map(item => item[1]);
  assert.ok(assets.length > 0, "CORE_ASSETS must not be empty");

  const missing = assets.filter(asset => {
    const target = localAssetPath(asset);
    return !target || !fs.existsSync(target);
  });

  assert.deepEqual(missing, [], `Missing precached assets: ${missing.join(", ")}`);
});

test("pre-cached JavaScript and CSS shell modules are covered by network-first routing", () => {
  const match = serviceWorker.match(/const isShellAsset[\s\S]*?\[([\s\S]*?)\]\.some\(asset/);
  assert.ok(match, "network-first shell asset matcher must be present in sw.js");

  const routedAssets = new Set([...match[1].matchAll(/["']([^"']+)["']/g)].map(item => item[1]));
  const shellModules = [...serviceWorker.match(/const CORE_ASSETS\s*=\s*\[([\s\S]*?)\];/)[1].matchAll(/["']([^"']+)["']/g)]
    .map(item => item[1])
    .filter(asset => /\.(?:js|css)$/i.test(asset));

  const missingRoutes = shellModules.filter(asset => !routedAssets.has(`/${path.basename(asset)}`));
  assert.deepEqual(missingRoutes, [], `Shell modules missing network-first routing: ${missingRoutes.join(", ")}`);
});
