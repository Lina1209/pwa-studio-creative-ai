const test=require("node:test");
const assert=require("node:assert/strict");
const backup=require("../guest-backup.js");
const stages=["story","characters","voices","edit"];
const stamp="2026-12-04T00:00:00.000Z";
const sourceProject={
 id:"original",name:"Тестовый фильм",idea:"Идея фильма",story:"История с диалогами",
 storyboard:"Кадр 1: общий план",characters:"Героиня и её путь",voices:"Русский женский голос",
 edit:"Монтаж: плавные переходы",charactersData:[{id:"hero",name:"Лина",description:"Рыжие волосы",voice:"Евгения",reference_asset_ids:["private-asset"]}],
 completedSteps:["story","characters","voices","edit","unknown"],workflowStep:2,
 versions:[{savedAt:stamp,data:{story:"Предыдущая версия",charactersData:[{id:"hero",name:"Лина",reference_asset_ids:["old-private"]}]}}],
 cloudConflict:true,cloudUpdatedAt:stamp,owner_id:"owner",storage_path:"private/path"
};
test("production backup helpers round-trip story, characters, voice, editing and versions",()=>{
 const payload=backup.makeProjectBackup(sourceProject,stamp);
 assert.equal(payload.schemaVersion,1);
 const [restored]=backup.restoreProjects(payload,{currentProjects:[],stages,makeId:()=>"fresh-id",now:stamp,expiresAt:"2026-12-05T00:00:00.000Z"});
 assert.equal(restored.story,sourceProject.story);assert.equal(restored.storyboard,sourceProject.storyboard);
 assert.equal(restored.characters,sourceProject.characters);assert.equal(restored.voices,sourceProject.voices);assert.equal(restored.edit,sourceProject.edit);
 assert.equal(restored.charactersData[0].voice,"Евгения");assert.equal(restored.charactersData[0].description,"Рыжие волосы");
 assert.deepEqual(restored.versions[0].data.story,"Предыдущая версия");
 assert.equal("reference_asset_ids" in restored.charactersData[0],false);
 assert.equal("reference_asset_ids" in restored.versions[0].data.charactersData[0],false);
 assert.equal(restored.cloudConflict,undefined);assert.equal(restored.owner_id,undefined);assert.equal(restored.storage_path,undefined);
 assert.equal(restored.guestExpiresAt,"2026-12-05T00:00:00.000Z");
});
test("workspace export excludes archived copies already active",()=>{
 const result=backup.makeWorkspaceBackup([{id:"a"},{id:"b"}],[{id:"a"},{id:"c"}],stamp);
 assert.deepEqual(result.archivedProjects,[{id:"c"}]);assert.equal(result.schemaVersion,2);
});
test("import creates unique ids against current and earlier imported projects",()=>{
 const payload={format:"PWA Studio guest workspace",schemaVersion:2,projects:[{id:"same",name:"One"},{id:"same",name:"Two"}]};
 const ids=["same","new-1","same","new-2"];const restored=backup.restoreProjects(payload,{currentProjects:[{id:"same"}],stages,makeId:()=>ids.shift(),now:stamp});
 assert.deepEqual(restored.map(p=>p.id),["new-1","new-2"]);
});
test("invalid backup is rejected before any persistence layer is involved",()=>{
 assert.throws(()=>backup.restoreProjects({format:"wrong",schemaVersion:1,project:{name:"x"}},{makeId:()=>"x"}));
 assert.throws(()=>backup.restoreProjects({format:"PWA Studio guest project",schemaVersion:9,project:{name:"x"}},{makeId:()=>"x"}));
});
