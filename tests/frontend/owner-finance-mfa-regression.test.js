const { test } = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");

const source = fs.readFileSync(path.resolve(__dirname, "../../app.js"), "utf8");

test("finance MFA challenge only uses a verified factor and has no dangling setup reference", () => {
  const start = source.indexOf("const openOwnerFinanceMfa = async () =>");
  const end = source.indexOf('$("#ownerFinanceOpen")', start);
  assert.notEqual(start, -1, "finance MFA entry function must exist");
  assert.notEqual(end, -1, "finance MFA event binding must follow the function");
  const flow = source.slice(start, end);
  assert.match(flow, /factor\?\.status\s*===\s*"verified"/);
  assert.match(flow, /auth\.mfa\.challenge\(\{factorId\}\)/);
  assert.doesNotMatch(flow, /\bsetup\b/);
  assert.match(flow, /if\s*\(!factorId\)[\s\S]*?return/);
});

test("MFA code is cleared after successful verification before protected status is requested", () => {
  const start = source.indexOf('$("#ownerFinanceMfaVerifyForm")?.addEventListener("submit"');
  const end = source.indexOf('$("#ownerWorkspaceRefresh")', start);
  assert.notEqual(start, -1, "finance MFA submit handler must exist");
  const flow = source.slice(start, end);
  assert.match(flow, /supabaseClient\.auth\.mfa\.verify/);
  assert.match(flow, /codeInput\.value\s*=\s*""/);
  assert.ok(flow.indexOf('codeInput.value = ""') < flow.indexOf('apiRequest("\/api\/owner\/finance\/status")'));
});
