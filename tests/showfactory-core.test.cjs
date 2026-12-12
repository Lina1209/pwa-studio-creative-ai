const test = require("node:test");
const assert = require("node:assert/strict");
const core = require("../../showfactory-core.js");

test("creates a versioned empty Show Bible", () => {
  const value = core.createDefault();
  assert.equal(value.schemaVersion, 1);
  assert.deepEqual(value.scenes, []);
  assert.equal(value.production.mode, "standard");
});

test("normalizes and bounds imported content", () => {
  const value = core.normalize({
    bible: { logline: "  A story  " },
    scenes: [{ title: "Finale", duration: 9999 }],
    production: { mode: "unknown", aspectRatio: "4:3", targetMinutes: 999 }
  });
  assert.equal(value.bible.logline, "A story");
  assert.equal(value.scenes[0].duration, 900);
  assert.equal(value.production.mode, "standard");
  assert.equal(value.production.aspectRatio, "16:9");
  assert.equal(value.production.targetMinutes, 180);
});

test("turns a Writers Room brief into a bounded beat outline", () => {
  const beats = core.beatsFromBrief("Герой теряет ключ. Он ищет его в городе. В финале находит друга.");
  assert.equal(beats.length, 3);
  assert.match(beats[0], /^Завязка:/);
  assert.match(beats[2], /^Поворот:/);
  assert.throws(() => core.beatsFromBrief("  "), /Writers/);
});

test("exports and imports a project without changing its Show Bible", () => {
  const original = core.normalize({ bible: { logline: "Тестовая история" }, scenes: [{ title: "Сцена 1" }] });
  const restored = core.importProject(core.exportProject({ id: "project-1", name: "Тест", showFactory: original }));
  assert.equal(restored.bible.logline, original.bible.logline);
  assert.equal(restored.scenes[0].title, original.scenes[0].title);
});

test("rejects an unrelated or malformed import", () => {
  assert.throws(() => core.importProject({ format: "other", showFactory: {} }), /PWA ShowFactory/);
});
