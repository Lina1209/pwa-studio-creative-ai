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
