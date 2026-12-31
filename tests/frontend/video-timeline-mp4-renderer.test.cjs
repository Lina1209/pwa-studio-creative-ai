"use strict";
const test=require("node:test");
const assert=require("node:assert/strict");
require("../../video-timeline-renderer.js");\nconst renderer=require("../../video-timeline-mp4-renderer.js");
test("builds a deterministic frame schedule with gaps and stacked layers",()=>{
 const plan={fps:2,frameCount:8,video:[
  {id:"base",timelineStart:0,timelineEnd:3,sourceStart:2,duration:3},
  {id:"overlay",timelineStart:1,timelineEnd:2,sourceStart:5,duration:1}
 ]};
 const schedule=renderer.createFrameSchedule(plan);
 assert.equal(schedule.length,8);
 assert.deepEqual(schedule.map(x=>x.layers.map(layer=>layer.clip.id)),[["base"],["base","overlay"],["base"],[],[],[],[],[]]);
 assert.deepEqual(schedule[1].layers.map(x=>x.sourceTime),[2.5,5]);
 assert.equal(schedule[6].timestamp,3);
});
test("trims decoded audio samples to source boundaries and offsets them to the timeline",()=>{
 const sample={timestamp:2,duration:4,sampleRate:10,numberOfFrames:40,trim(start,end){return{timestamp:this.timestamp+start/this.sampleRate,duration:(end-start)/this.sampleRate,setTimestamp(value){this.timestamp=value},close(){}}}};
 const trimmed=renderer.trimAudioSample(sample,{sourceStart:2.5,sourceEnd:5,timelineStart:7});
 assert.equal(trimmed.timestamp,7);assert.equal(trimmed.duration,2.5);
 assert.equal(renderer.trimAudioSample(sample,{sourceStart:8,sourceEnd:9,timelineStart:0}),null);
});
test("sanitizes the exported project filename",()=>{
 assert.equal(renderer.safeFileName("Мой проект / тест"),"Мой проект - тест.mp4");
 assert.equal(renderer.safeFileName(""),"Мой монтаж.mp4");
});
test("rejects unsupported transitions and projects longer than the mobile-safe limit",async()=>{
 const prevCore=globalThis.PWAStudioTimelineRenderCore,prevBase=globalThis.PWAStudioVideoExportRenderer;
 globalThis.PWAStudioTimelineRenderCore={MAX_DURATION_SECONDS:120,dimensionsForAspect:()=>({width:1280,height:720}),createRenderPlan:()=>({duration:121,frameCount:2904,fps:24,video:[],audio:[],width:1280,height:720})};
 globalThis.PWAStudioVideoExportRenderer={loadLibrary:async()=>({})};
 try{
  await assert.rejects(renderer.exportTimeline({compiled:{timelineValid:true,unsupported:[],video:[{}],audio:[],duration:1},transition:"fade"}),/переходы/);
  await assert.rejects(renderer.exportTimeline({compiled:{timelineValid:true,unsupported:[],video:[{}],audio:[],duration:121},transition:"cut"}),/не более 2 минут/);
 }finally{if(prevCore)globalThis.PWAStudioTimelineRenderCore=prevCore;else delete globalThis.PWAStudioTimelineRenderCore;if(prevBase)globalThis.PWAStudioVideoExportRenderer=prevBase;else delete globalThis.PWAStudioVideoExportRenderer}
});
