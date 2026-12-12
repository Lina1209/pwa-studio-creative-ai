const { test } = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");

const source = fs.readFileSync(path.resolve(__dirname, "../../app.js"), "utf8");
const backend = fs.readFileSync(path.resolve(__dirname, "../../backend/app/main.py"), "utf8");

test("owner workspace loads its health snapshot only through the protected API", () => {
  const start = source.indexOf('const loadOwnerWorkspace = async () =>');
  const end = source.indexOf('const setOwnerFinanceMfaMessage', start);
  assert.notEqual(start, -1);
  assert.notEqual(end, -1);
  const flow = source.slice(start, end);
  assert.match(flow, /apiRequest\("\/api\/owner\/workspace\/summary"\)/);
  assert.match(flow, /apiRequest\("\/api\/owner\/workspace\/health"\)/);
  assert.match(flow, /healthStatus\.textContent\s*=/);
  assert.doesNotMatch(flow, /healthStatus\.innerHTML\s*=/);
});

test("owner health rendering clearly distinguishes configuration from live reachability", () => {
  assert.match(backend, /"provider_reachability": "not_probed"/);
  assert.match(backend, /"database_connectivity": "not_probed"/);
  assert.match(source, /внешние сервисы не проверялись/);
  assert.match(source, /проверка не выполнялась/);
});
