const { test, expect } = require("@playwright/test");
const fs = require("node:fs");
const path = require("node:path");

test("media library pins list requests to the originating session", () => {
  const source = fs.readFileSync(path.resolve("media-library.js"), "utf8");
  expect(source).toContain('const request = async (path, options={}, session=state.session)');
  expect(source).toContain('headers.set("Authorization", "Bearer " + session.access_token)');
  const load = source.slice(source.indexOf("const load = async"), source.indexOf("const normalizeFile"));
  expect(load).toContain("const generation = state.loadGeneration;");
  expect(load).toContain("const session = state.session;");
  expect(load).toContain('request("/api/media?"+params.toString(),{},session)');
  expect(load).toContain("generation !== state.loadGeneration || session !== state.session");
  expect(load).toContain("if (generation === state.loadGeneration) state.busy=false;");
});

test("account changes invalidate in-flight media loads and clear previous account data", () => {
  const source = fs.readFileSync(path.resolve("media-library.js"), "utf8");
  const sync = source.slice(source.indexOf("const syncSession ="), source.indexOf("if(!client)"));
  expect(sync).toContain("state.loadGeneration += 1;");
  expect(sync).toContain("state.busy = false;");
  expect(sync).toContain("state.items=[];");
  expect(sync).toContain("closeDetail();");
  expect(sync).toContain("load(false);");
  expect(sync.indexOf("state.loadGeneration += 1;")).toBeLessThan(sync.indexOf("load(false);"));
});

test("stale media responses cannot render or display errors after a session switch", () => {
  const source = fs.readFileSync(path.resolve("media-library.js"), "utf8");
  const load = source.slice(source.indexOf("const load = async"), source.indexOf("const normalizeFile"));
  expect(load.match(/generation !== state\.loadGeneration \|\| session !== state\.session/g)).toHaveLength(2);
  expect(load).toContain("if (generation !== state.loadGeneration || session !== state.session) return false;");
});

test("private media previews are invalidated when the detail closes or the account changes", () => {
  const source = fs.readFileSync(path.resolve("media-library.js"), "utf8");
  expect(source).toContain("detailGeneration:0");
  const close = source.slice(source.indexOf("const closeDetail ="), source.indexOf("const showDetail ="));
  expect(close).toContain("state.detailGeneration += 1;");
  const show = source.slice(source.indexOf("const showDetail ="), source.indexOf("const patchCurrent ="));
  expect(show).toContain("const generation = ++state.detailGeneration;");
  expect(show).toContain("const session = state.session;");
  expect(show).toContain('request("/api/media/"+encodeURIComponent(item.id)+"/preview",{},session)');
  expect(show).toContain("generation !== state.detailGeneration || session !== state.session || state.current?.id !== item.id");
  expect(show).toContain("generation === state.detailGeneration && session === state.session && state.current?.id === item.id");
});
