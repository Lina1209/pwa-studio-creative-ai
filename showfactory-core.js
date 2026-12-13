(function(root,factory){const api=factory();if(typeof module==="object"&&module.exports)module.exports=api;else root.PWAShowFactoryCore=api;})(typeof globalThis!=="undefined"?globalThis:this,function(){
  "use strict";
  const LIMITS={text:12000,scenes:80,characters:40};
  const clean=(value,max=LIMITS.text)=>String(value??"").trim().slice(0,max);
  function createDefault(){return {schemaVersion:1,bible:{logline:"",world:"",rules:"",visualStyle:"",storyArcs:""},characters:[],scenes:[],writersRoom:{brief:"",beats:[],draft:""},production:{mode:"standard",aspectRatio:"16:9",targetMinutes:5},updatedAt:new Date().toISOString()};}
  function normalize(input){
    const base=createDefault(),src=input&&typeof input==="object"?input:{};
    const bible=src.bible&&typeof src.bible==="object"?src.bible:{};
    const writers=src.writersRoom&&typeof src.writersRoom==="object"?src.writersRoom:{};
    const production=src.production&&typeof src.production==="object"?src.production:{};
    return {schemaVersion:1,
      bible:{logline:clean(bible.logline),world:clean(bible.world),rules:clean(bible.rules),visualStyle:clean(bible.visualStyle),storyArcs:clean(bible.storyArcs)},
      characters:Array.isArray(src.characters)?src.characters.slice(0,LIMITS.characters).map((c,i)=>({id:clean(c?.id,80)||"character-"+(i+1),libraryId:clean(c?.libraryId,80),name:clean(c?.name,100),appearanceLock:clean(c?.appearanceLock,3000),costumeLock:clean(c?.costumeLock,2000),voiceLock:clean(c?.voiceLock,1000),notes:clean(c?.notes,2000)})):[],
      scenes:Array.isArray(src.scenes)?src.scenes.slice(0,LIMITS.scenes).map((s,i)=>({id:clean(s?.id,80)||"scene-"+(i+1),title:clean(s?.title,160)||"Сцена "+(i+1),purpose:clean(s?.purpose,1500),location:clean(s?.location,500),action:clean(s?.action,3000),camera:clean(s?.camera,1500),continuity:clean(s?.continuity,1500),duration:Math.max(1,Math.min(900,Number(s?.duration)||10))})):[],
      writersRoom:{brief:clean(writers.brief),beats:Array.isArray(writers.beats)?writers.beats.slice(0,40).map(x=>clean(x,1500)).filter(Boolean):[],draft:clean(writers.draft,30000)},
      production:{mode:["economy","standard","cinematic"].includes(production.mode)?production.mode:"standard",aspectRatio:["16:9","9:16","1:1"].includes(production.aspectRatio)?production.aspectRatio:"16:9",targetMinutes:Math.max(1,Math.min(180,Number(production.targetMinutes)||5))},
      updatedAt:clean(src.updatedAt,40)||base.updatedAt};
  }
  function beatsFromBrief(brief){const text=clean(brief);if(!text)throw new Error("Сначала опишите замысел в Writers’ Room.");const sentences=text.split(/(?<=[.!?])\s+|\n+/).map(x=>x.trim()).filter(Boolean);const labels=["Завязка","Развитие","Поворот","Кульминация","Финал"];return (sentences.length>1?sentences:[text]).slice(0,5).map((line,i)=>labels[i]+": "+line);}
  function exportProject(project){return JSON.stringify({format:"pwa-showfactory-v1",project:{id:clean(project?.id,100),name:clean(project?.name,120)},showFactory:normalize(project?.showFactory)},null,2);}
  function importProject(raw){const data=typeof raw==="string"?JSON.parse(raw):raw;if(!data||data.format!=="pwa-showfactory-v1"||!data.showFactory)throw new Error("Файл не похож на экспорт PWA ShowFactory.");return normalize(data.showFactory);}
  return {createDefault,normalize,beatsFromBrief,exportProject,importProject,LIMITS};
});
