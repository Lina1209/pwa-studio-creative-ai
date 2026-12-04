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
test("production helpers round-trip story, characters, voice, editing and version snapshots",()=>{
 const payload=backup.makeProjectBackup(sourceProject,stamp);
 assert.equal(payload.schemaVersion,1);
 const [restored]=backup.restoreProjects(payload,{currentProjects:[],stages,makeId:()=>"fresh-id",now:stamp,expiresAt:"2026-12-05T00:00:00.000Z"});
 for(const key of ["story","storyboard","characters","voices","edit"])assert.equal(restored[key],sourceProject[key]);
 assert.equal(restored.charactersData[0].voice,"Евгения");assert.equal(restored.charactersData[0].description,"Рыжие волосы");
 assert.equal(restored.versions[0].data.story,"Предыдущая версия");
 assert.equal("reference_asset_ids" in restored.charactersData[0],false);
 assert.equal("reference_asset_ids" in restored.versions[0].data.charactersData[0],false);
 assert.equal(restored.cloudConflict,undefined);assert.equal(restored.owner_id,undefined);assert.equal(restored.storage_path,undefined);
 assert.equal(restored.guestExpiresAt,"2026-12-05T00:00:00.000Z");
});
test("workspace export excludes archived copies already active",()=>{
 const result=backup.makeWorkspaceBackup([{id:"a"},{id:"b"}],[{id:"a"},{id:"c"}],stamp);
 assert.deepEqual(result.archivedProjects,[{id:"c"}]);assert.equal(result.schemaVersion,2);
});
test("import creates unique IDs against current and earlier imported projects",()=>{
 const payload={format:"PWA Studio guest workspace",schemaVersion:2,projects:[{id:"same",name:"One"},{id:"same",name:"Two"}]};
 const ids=["same","new-1","same","new-2"];const restored=backup.restoreProjects(payload,{currentProjects:[{id:"same"}],stages,makeId:()=>ids.shift(),now:stamp});
 assert.deepEqual(restored.map(p=>p.id),["new-1","new-2"]);
});
test("version history is capped at 20 and only valid snapshots are retained",()=>{
 const versions=Array.from({length:25},(_,i)=>({savedAt:String(i),data:{story:"Версия "+i}}));
 versions.push(null,{},[]);
 const [restored]=backup.restoreProjects({format:"PWA Studio guest project",schemaVersion:1,project:{name:"История",versions}},{makeId:()=>"versions",stages,now:stamp});
 assert.equal(restored.versions.length,20);assert.equal(restored.versions[0].data.story,"Версия 0");
});
test("invalid format, schema and empty project lists are rejected",()=>{
 assert.throws(()=>backup.restoreProjects({format:"wrong",schemaVersion:1,project:{name:"x"}},{makeId:()=>"x"}));
 assert.throws(()=>backup.restoreProjects({format:"PWA Studio guest project",schemaVersion:9,project:{name:"x"}},{makeId:()=>"x"}));
 assert.throws(()=>backup.restoreProjects({format:"PWA Studio guest workspace",schemaVersion:2,projects:[{name:" "}]},{makeId:()=>"x"}));
});
