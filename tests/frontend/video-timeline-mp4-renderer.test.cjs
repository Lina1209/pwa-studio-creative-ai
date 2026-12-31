"use strict";
const test=require("node:test");
const assert=require("node:assert/strict");
require("../../video-timeline-renderer.js");
const renderer=require("../../video-timeline-mp4-renderer.js");
test("builds a deterministic frame schedule with gaps and stacked layers",()=>{
 const plan={fps:2,frameCount:8,video:[
  {id:"base",timelineStart:0,timelineEnd:3,sourceStart:2,duration:3},
  {id:"overlay",timelineStart:1,timelineEnd:2,sourceStart:5,duration:1}
 ]};
 const schedule=renderer.createFrameSchedule(plan);
 assert.equal(schedule.length,8);
 assert.deepEqual(schedule.map(x=>x.layers.map(layer=>layer.clip.id)),[["base"],["base"],["base","overlay"],["base","overlay"],["base"],["base"],[],[]]);
 assert.deepEqual(schedule[2].layers.map(x=>x.sourceTime),[3,5]);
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
  await assert.rejects(renderer.exportTimeline({compiled:{timelineValid:true,unsupported:[],video:[{}],audio:[],duration:1},transition:"fade"}),/склейки/);
  await assert.rejects(renderer.exportTimeline({compiled:{timelineValid:true,unsupported:[],video:[{}],audio:[],duration:121},transition:"cut"}),/не более 2 минут/);
 }finally{if(prevCore)globalThis.PWAStudioTimelineRenderCore=prevCore;else delete globalThis.PWAStudioTimelineRenderCore;if(prevBase)globalThis.PWAStudioVideoExportRenderer=prevBase;else delete globalThis.PWAStudioVideoExportRenderer}
});

test("renders a complete local MP4 timeline through the browser media adapters",async()=>{
 const previousDocument=globalThis.document,previousUrl=globalThis.URL,previousBase=globalThis.PWAStudioVideoExportRenderer,previousOffline=globalThis.OfflineAudioContext;
 const renderedFrames=[],downloads=[];
 class FakeInput{
  async computeDuration(){return 1}
  async getPrimaryVideoTrack(){return{canDecode:async()=>true}}
  async getPrimaryAudioTrack(){return{canDecode:async()=>true}}
  dispose(){}
 }
 class FakeCanvasSource{
  constructor(canvas){this.canvas=canvas}
  async add(timestamp,duration){renderedFrames.push({timestamp,duration})}
  close(){}
 }
 class FakeOutput{
  constructor(options){this.target=options.target}
  addVideoTrack(source){this.videoSource=source}
  addAudioTrack(){}
  async start(){}
  async finalize(){const bytes=new Uint8Array(24);bytes.set([0x66,0x74,0x79,0x70],4);this.target.buffer=bytes.buffer}
  async cancel(){}
 }
 globalThis.document={
  createElement(tag){
   if(tag==="canvas")return{width:0,height:0,getContext:()=>({fillStyle:"",fillRect(){}})};
   return{hidden:false,click(){downloads.push(this.download)},remove(){}};
  },
  body:{append(){}}
 };
 globalThis.URL={createObjectURL:()=>"blob:mock",revokeObjectURL(){}};
 class FakeOfflineAudioContext{constructor(channels,length,rate){this.channels=channels;this.length=length;this.rate=rate;this.destination={}}createBufferSource(){return{connect(){},start(){}}}async startRendering(){return{numberOfChannels:this.channels,length:this.length,sampleRate:this.rate}}}
 globalThis.OfflineAudioContext=FakeOfflineAudioContext;
 globalThis.PWAStudioVideoExportRenderer={loadLibrary:async()=>({
  Input:FakeInput,ALL_FORMATS:[],BlobSource:class{constructor(file){this.file=file}},
  Output:FakeOutput,BufferTarget:class{},Mp4OutputFormat:class{},
  CanvasSource:FakeCanvasSource,VideoSampleSink:class{async getSample(){return{drawWithFit(){},close(){}}}},
  AudioSampleSink:class{async *samples(){yield{timestamp:0,duration:0.1,sampleRate:48000,numberOfFrames:4800,trim(){return{timestamp:0,duration:0.1,setTimestamp(value){this.timestamp=value},toAudioBuffer(){return{}},close(){}}},close(){}}}},AudioBufferSource:class{async add(buffer){this.added=buffer}close(){}},Quality:class{}
 })};
 try{
  const result=await renderer.exportTimeline({
   compiled:{timelineValid:true,unsupported:[],duration:0.1,audio:[{id:"a1",title:"Музыка",file:{name:"music.mp3",slice(){}},timelineStart:0,sourceStart:0,sourceEnd:0.1,duration:0.1}],video:[{
    id:"v1",title:"Клип",file:{name:"clip.mp4",slice(){}},timelineStart:0,
    sourceStart:0,sourceEnd:0.1,duration:0.1
   }]},
   aspect:"16:9",transition:"cut",projectName:"Тестовый монтаж"
  });
  assert.equal(result.frameCount,3);
  assert.equal(renderedFrames.length,3);
  assert.equal(result.hasAudio,true);
  assert.deepEqual(downloads,["Тестовый монтаж.mp4"]);
 }finally{
  if(previousDocument===undefined)delete globalThis.document;else globalThis.document=previousDocument;
  globalThis.URL=previousUrl;
  if(previousOffline)globalThis.OfflineAudioContext=previousOffline;else delete globalThis.OfflineAudioContext;
  if(previousBase)globalThis.PWAStudioVideoExportRenderer=previousBase;else delete globalThis.PWAStudioVideoExportRenderer;
 }
});

test("mixes overlapping source audio at its original timeline offsets",async()=>{
 const previous=globalThis.OfflineAudioContext,scheduled=[];
 class FakeOfflineAudioContext{
  constructor(channels,length,rate){this.channels=channels;this.length=length;this.rate=rate;this.destination={}}
  createBufferSource(){return{connect(){},start(timestamp){scheduled.push(timestamp)}}}
  async startRendering(){return{numberOfChannels:this.channels,length:this.length,sampleRate:this.rate}}
 }
 globalThis.OfflineAudioContext=FakeOfflineAudioContext;
 const samples=[0.25,1.5].map(timestamp=>({timestamp,toAudioBuffer(){return{}},close(){this.closed=true}}));
 try{
  const mixed=await renderer.mixAudioSamples(samples,2);
  assert.equal(mixed.numberOfChannels,2);
  assert.equal(mixed.length,96000);
  assert.deepEqual(scheduled,[0.25,1.5]);
  assert.ok(samples.every(sample=>sample.closed));
 }finally{if(previous)globalThis.OfflineAudioContext=previous;else delete globalThis.OfflineAudioContext}
});
