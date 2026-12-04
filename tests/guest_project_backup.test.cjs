const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");

const source = fs.readFileSync("app.js", "utf8");

function section(start, end) {
  const from = source.indexOf(start);
  assert.notEqual(from, -1, `missing source anchor: ${start}`);
  const to = source.indexOf(end, from);
  assert.notEqual(to, -1, `missing end anchor: ${end}`);
  return source.slice(from, to);
}

test("single-project export uses the supported versioned format", () => {
  const exportCode = section("const downloadGuestProject", "const renderGuestSpace");
  assert.match(exportCode, /format:\s*"PWA Studio guest project"/);
  assert.match(exportCode, /schemaVersion:\s*1/);
  assert.match(exportCode, /project\s*\}/);
});

test("workspace export includes active and archived projects in schema v2", () => {
  const exportCode = section('$("#guestExportAll")', "renderGuestSpace();");
  assert.match(exportCode, /format:\s*"PWA Studio guest workspace"/);
  assert.match(exportCode, /schemaVersion:\s*2/);
  assert.match(exportCode, /projects,\s*archivedProjects/);
  assert.match(exportCode, /const activeIds=new Set\(projects\.map\(project=>project\.id\)\)/);
  assert.match(exportCode, /readGuestArchive\(\)\.filter\(project=>!activeIds\.has\(project\.id\)\)/);
});

test("import accepts only known formats and schema versions", () => {
  const importCode = section('guestImportInput.addEventListener("change"', '  $("#guestCreateMovie")');
  assert.match(importCode, /PWA Studio guest project.*PWA Studio guest workspace/);
  assert.match(importCode, /\[1,\s*2\]\.includes\(Number\(data\.schemaVersion\)\)/);
  assert.match(importCode, /file\.size\s*>\s*5\s*\*\s*1024\s*\*\s*1024/);
});

test("import creates fresh IDs and strips account/storage references", () => {
  const importCode = section('guestImportInput.addEventListener("change"', '  $("#guestCreateMovie")');
  assert.match(importCode, /copy\.id\s*=\s*movieId\(\)/);
  assert.match(importCode, /cloudConflict,\s*cloudConflictAt,\s*cloudUpdatedAt,\s*owner_id,\s*ownerId,\s*project_id,\s*storage_path,\s*media_links/);
  assert.match(importCode, /const \{reference_asset_ids,\.\.\.safeCharacter\}/);
  assert.match(importCode, /copy\.charactersData\s*=\s*stripExternalReferences/);
});

test("import preserves screenplay, storyboard, character data and bounded version history", () => {
  const importCode = section('guestImportInput.addEventListener("change"', '  $("#guestCreateMovie")');
  for (const field of ["story", "storyboard", "characters", "voices", "edit"]) {
    assert.match(importCode, new RegExp(`copy\\.${field}\\s*=`), `preserves ${field}`);
  }
  assert.match(importCode, /copy\.versions\s*=\s*Array\.isArray\(copy\.versions\)\s*\?\s*copy\.versions\.slice\(0,\s*20\)/);
  assert.match(importCode, /entry\.data\.charactersData\).*stripExternalReferences/);
  assert.match(importCode, /copy\.guestExpiresAt\s*=\s*new Date\(Date\.now\(\)\s*\+\s*24\s*\*\s*60\s*\*\s*60\s*\*\s*1000\)/);
});

test("archive restore writes active copy before attempting archive cleanup", () => {
  const restoreCode = section('restore.addEventListener("click"', 'const download=document.createElement("button")');
  const activeWrite = restoreCode.indexOf("movieWrite([restored,...current])");
  const archiveWrite = restoreCode.indexOf("writeGuestArchive(nextArchive)");
  assert.notEqual(activeWrite, -1);
  assert.notEqual(archiveWrite, -1);
  assert.ok(activeWrite < archiveWrite, "active project must be durable before archive cleanup");
  assert.match(restoreCode, /if\(!movieWrite\(\[restored,\.\.\.current\]\)\)return/);
  assert.match(restoreCode, /if\(!archiveCleaned\)/);
});
