const { test } = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");

const source = fs.readFileSync(path.resolve(__dirname, "../../app.js"), "utf8");

test("owner workspace authorization is independent of the legacy admin role", () => {
  const start = source.indexOf("const loadAccountRole = async () =>");
  const end = source.indexOf("const apiRequest = async", start);
  assert.notEqual(start, -1, "loadAccountRole must exist");
  assert.notEqual(end, -1, "apiRequest must follow loadAccountRole");
  const roleLoader = source.slice(start, end);

  assert.match(roleLoader, /if\s*\(data\.role\s*===\s*"admin"\)\s*loadAdminWorkspace\(\)/);
  assert.match(roleLoader, /\/\/ Owner access is determined only by the backend OWNER_USER_ID gate[\s\S]*?loadOwnerWorkspace\(\)/);
  assert.match(roleLoader, /catch\s*\{[\s\S]*?loadOwnerWorkspace\(\)/);
  assert.doesNotMatch(roleLoader, /if\s*\(data\.role\s*===\s*"admin"\)\s*\{[^}]*loadOwnerWorkspace/s);
});

test("API errors preserve HTTP status for owner access-denied handling", () => {
  const start = source.indexOf("const apiRequest = async");
  const end = source.indexOf("return data;\n  };", start);
  const apiRequest = source.slice(start, end === -1 ? undefined : end + "return data;\n  };".length);
  assert.match(apiRequest, /error\.status\s*=\s*response\.status/);
});

test("owner directory renders public profile fields as text, never injected HTML", () => {
  const start = source.indexOf("const loadOwnerDirectory = async");
  const end = source.indexOf('$("#ownerDirectorySearchForm")', start);
  assert.notEqual(start, -1, "owner directory loader must exist");
  assert.notEqual(end, -1, "owner directory search binding must follow loader");
  const flow = source.slice(start, end);
  assert.match(flow, /apiRequest\("\/api\/owner\/users\?/);
  assert.match(flow, /name\.textContent\s*=\s*item\.display_name/);
  assert.match(flow, /handle\.textContent\s*=/);
  assert.doesNotMatch(flow, /innerHTML/);
});
