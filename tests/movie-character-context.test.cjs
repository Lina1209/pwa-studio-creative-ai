const { test } = require("node:test");
const assert = require("node:assert/strict");
const { build } = require("../movie-character-context.js");

test("only includes active characters selected by the current project owner", () => {
  const project = { characterLinks: { ownerId: "user-a", characterIds: ["char-1", "char-2", "char-3"] } };
  const characters = [
    { id: "char-1", name: "Арина", description: "Главная героиня", appearance_notes: "Рыжие волосы" },
    { id: "char-2", name: "Марк", description: "Пилот", appearance_notes: "Шрам над бровью" },
    { id: "char-3", name: "Старый архив", is_archived: true, appearance_notes: "Не использовать" },
    { id: "char-4", name: "Чужой персонаж", appearance_notes: "Не включать" }
  ];
  const context = build(project, "user-a", characters);
  assert.match(context, /Арина/);
  assert.match(context, /Рыжие волосы/);
  assert.match(context, /Марк/);
  assert.doesNotMatch(context, /Старый архив|Чужой персонаж|Не использовать/);
});

test("does not leak project character names across account changes", () => {
  const project = { characterLinks: { ownerId: "user-a", characterIds: ["char-1"] } };
  const characters = [{ id: "char-1", name: "Арина", appearance_notes: "Рыжие волосы" }];
  assert.equal(build(project, "user-b", characters), "");
  assert.equal(build(project, null, characters), "");
});

test("bounds selected character count and text fields", () => {
  const ids = Array.from({ length: 25 }, (_, index) => "char-" + index);
  const project = { characterLinks: { ownerId: "user-a", characterIds: ids } };
  const characters = ids.map((id, index) => ({ id, name: "Герой " + index, description: "d".repeat(3000) }));
  const context = build(project, "user-a", characters);
  assert.match(context, /Герой 19/);
  assert.doesNotMatch(context, /Герой 20/);
  assert.ok(context.length < 30000);
});
