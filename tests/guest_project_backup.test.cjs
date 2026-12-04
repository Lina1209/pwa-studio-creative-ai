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

test("JSON file round-trip preserves active and archived project content without duplicate archive entries",()=>{
 const active={...sourceProject,id:"active",name:"Активный проект"};
 const archived={...sourceProject,id:"archived",name:"Архивный проект",story:"Архивный сюжет"};
 const payload=backup.makeWorkspaceBackup([active],[active,archived],stamp);
 const fileContents=JSON.stringify(payload);
 const parsedFile=JSON.parse(fileContents);
 const restored=backup.restoreProjects(parsedFile,{currentProjects:[{id:"already-used"}],stages,makeId:(()=>{let n=0;return()=>`restored-${++n}`;})(),now:stamp,expiresAt:"2026-12-05T00:00:00.000Z"});
 assert.equal(parsedFile.archivedProjects.length,1);
 assert.equal(restored.length,2);
 assert.deepEqual(restored.map(p=>p.name),["Активный проект","Архивный проект"]);
 assert.equal(restored[1].story,"Архивный сюжет");
 assert.equal(restored[0].charactersData[0].voice,"Евгения");
 assert.equal(restored[0].versions[0].data.story,"Предыдущая версия");
 assert.deepEqual(restored.map(p=>p.id),["restored-1","restored-2"]);
});

test("failed browser storage write leaves the current project list untouched and reports failure",()=>{
 const current=[{id:"existing",name:"Существующий проект"}];
 const restored=[{id:"imported",name:"Новый проект"}];
 let attempted;
 const result=backup.persistImportedProjects(restored,current,projects=>{
  attempted=projects;
  throw new Error("QuotaExceededError");
 });
 assert.equal(result,false);
 assert.deepEqual(current,[{id:"existing",name:"Существующий проект"}]);
 assert.deepEqual(restored,[{id:"imported",name:"Новый проект"}]);
 assert.deepEqual(attempted,[{id:"imported",name:"Новый проект"},{id:"existing",name:"Существующий проект"}]);
});
test("successful browser storage write receives imported projects before current projects",()=>{
 let saved;
 const result=backup.persistImportedProjects([{id:"new"}],[{id:"old"}],projects=>{saved=projects;return true;});
 assert.equal(result,true);
 assert.deepEqual(saved,[{id:"new"},{id:"old"}]);
});

test("archive restore writes active project before removing archive copy",()=>{
 const archived={id:"expired",name:"Архив",story:"Сохранённый сценарий",versions:[{data:{story:"Старая версия"}}]};
 const archive=[archived];let activeSaved;let archiveSaved;
 const result=backup.restoreArchivedProject(archived,[],archive,{
  now:stamp,expiresAt:"2026-12-05T00:00:00.000Z",
  writeActive:items=>{activeSaved=items;return true;},
  writeArchive:items=>{archiveSaved=items;return true;}
 });
 assert.equal(result.restored,true);assert.equal(result.archiveCleaned,true);
 assert.equal(activeSaved[0].id,"expired");assert.equal(activeSaved[0].guestExpiresAt,"2026-12-05T00:00:00.000Z");
 assert.equal(activeSaved[0].story,"Сохранённый сценарий");
 assert.deepEqual(activeSaved[0].versions,archived.versions);
 assert.deepEqual(archiveSaved,[]);
});
test("archive remains untouched when writing the active project fails",()=>{
 const archived={id:"expired",name:"Не терять"};
 let archiveWriteCalled=false;
 const result=backup.restoreArchivedProject(archived,[],[archived],{
  writeActive:()=>false,
  writeArchive:()=>{archiveWriteCalled=true;return true;}
 });
 assert.equal(result.restored,false);assert.equal(result.reason,"active-write-failed");
 assert.equal(result.archiveCleaned,false);assert.equal(archiveWriteCalled,false);
});
test("archive safety copy remains when cleanup fails after successful restore",()=>{
 const archived={id:"expired",name:"Резерв"};
 const result=backup.restoreArchivedProject(archived,[],[archived],{
  now:stamp,writeActive:()=>true,writeArchive:()=>false
 });
 assert.equal(result.restored,true);assert.equal(result.archiveCleaned,false);
 assert.deepEqual(result.nextArchive,[archived]);
});
test("archive restore refuses duplicate active project without writing storage",()=>{
 const archived={id:"same",name:"Архив"};
 let writes=0;
 const result=backup.restoreArchivedProject(archived,[{id:"same"}],[archived],{
  writeActive:()=>{writes++;return true;},writeArchive:()=>{writes++;return true;}
 });
 assert.equal(result.restored,false);assert.equal(result.reason,"already-active");assert.equal(writes,0);
});

test("version preview preparation clones the selected snapshot without mutating it",()=>{
 const snapshot={id:"film",name:"Версия 1",story:"Первоначальный сценарий",storyboard:"Старая раскадровка",characters:"Старые герои",voices:"Евгения",edit:"Старый монтаж",charactersData:[{id:"hero",name:"Героиня"}],completedSteps:["story","characters"]};
 const entry={savedAt:stamp,data:snapshot};
 const restored=backup.prepareVersionRestore(entry,[{savedAt:"now",data:{story:"Текущая"}}]);
 assert.equal(restored.story,"Первоначальный сценарий");
 assert.equal(restored.storyboard,"Старая раскадровка");
 assert.equal(restored.characters,"Старые герои");
 assert.equal(restored.voices,"Евгения");
 assert.equal(restored.edit,"Старый монтаж");
 assert.equal(restored.completedSteps.length,2);
 assert.equal(restored.versions.length,1);
 restored.charactersData[0].name="Изменено после восстановления";
 assert.equal(snapshot.charactersData[0].name,"Героиня");
 assert.equal(snapshot.story,"Первоначальный сценарий");
});
test("version restore preparation rejects missing or malformed snapshots",()=>{
 assert.equal(backup.prepareVersionRestore(null,[]),null);
 assert.equal(backup.prepareVersionRestore({data:null},[]),null);
 assert.equal(backup.prepareVersionRestore({data:[]},[]),null);
});
test("restoring an older snapshot keeps the current bounded version history",()=>{
 const history=Array.from({length:20},(_,i)=>({savedAt:String(i),data:{name:"v"+i}}));
 const restored=backup.prepareVersionRestore({data:{name:"Старая версия",story:"Сценарий"}},history);
 assert.equal(restored.name,"Старая версия");
 assert.equal(restored.versions.length,20);
 assert.equal(restored.versions[0].data.name,"v0");
});

test("version restore guard allows an unchanged project and same account",()=>{
 const state={currentUpdatedAt:"2026-12-04T10:00:00.000Z",expectedUpdatedAt:"2026-12-04T10:00:00.000Z",currentAuthVersion:4,expectedAuthVersion:4,currentUserId:"user-a",expectedUserId:"user-a"};
 assert.equal(backup.canApplyVersionRestore(state),true);
});
test("version restore guard rejects edits made while history is open",()=>{
 const state={currentUpdatedAt:"2026-12-04T10:01:00.000Z",expectedUpdatedAt:"2026-12-04T10:00:00.000Z",currentAuthVersion:4,expectedAuthVersion:4,currentUserId:"user-a",expectedUserId:"user-a"};
 assert.equal(backup.canApplyVersionRestore(state),false);
});
test("version restore guard rejects account switches, including guest transitions",()=>{
 const base={currentUpdatedAt:"same",expectedUpdatedAt:"same",currentAuthVersion:5,expectedAuthVersion:4,currentUserId:"user-b",expectedUserId:"user-a"};
 assert.equal(backup.canApplyVersionRestore(base),false);
 assert.equal(backup.canApplyVersionRestore({...base,currentAuthVersion:4,currentUserId:null,expectedUserId:"user-a"}),false);
 assert.equal(backup.canApplyVersionRestore({...base,currentAuthVersion:5,currentUserId:null,expectedUserId:null}),false);
});
