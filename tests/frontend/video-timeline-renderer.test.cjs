"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const core = require("../../video-timeline-renderer.js");

const file = name => ({ name, slice() {} });
const segment = (id, start, sourceStart, sourceEnd) => ({
  id, title:id, file:file(id+".mp4"), timelineStart:start,
  sourceStart, sourceEnd, duration:sourceEnd-sourceStart
});
const compiled = (video, audio=[]) => ({
  timelineValid:true, unsupported:[], video, audio,
  duration:Math.max(0,...video.map(x=>x.timelineStart+x.duration),...audio.map(x=>x.timelineStart+x.duration))
});

test("creates a bounded render plan with ordered visual and audio clips", () => {
  const plan=core.createRenderPlan(compiled(
    [segment("second",5,1,4),segment("first",0,2,6)],
    [segment("music",1,0,8)]
  ));
  assert.equal(plan.fps,30);
  assert.equal(plan.frameCount,270);
  assert.deepEqual(plan.video.map(x=>x.id),["first","second"]);
  assert.equal(plan.audio[0].id,"music");
  assert.equal(plan.hasAudio,true);
});

test("returns all overlapping video layers and maps timeline time to source time", () => {
  const plan=core.createRenderPlan(compiled([
    segment("base",0,2,8),segment("overlay",3,5,7)
  ]));
  const layers=core.getVideoLayersAtTime(plan,4);
  assert.deepEqual(layers.map(x=>[x.clip.id,x.sourceTime]),[["base",6],["overlay",6]]);
  assert.deepEqual(core.getVideoLayersAtTime(plan,9),[]);
  assert.equal(core.sourceTimeAt(plan.video[0],1),3);
  assert.equal(core.sourceTimeAt(plan.video[0],8),null);
});

test("preserves gaps as empty frames instead of shifting later clips", () => {
  const plan=core.createRenderPlan(compiled([
    segment("opening",0,0,2),segment("ending",5,3,5)
  ]));
  assert.deepEqual(core.getVideoLayersAtTime(plan,3),[]);
  assert.deepEqual(core.getVideoLayersAtTime(plan,5.5).map(x=>x.sourceTime),[3.5]);
});

test("exposes audio clip source and timeline ranges for mixing", () => {
  const plan=core.createRenderPlan(compiled(
    [segment("video",0,0,6)],
    [segment("music",1,4,9),segment("voice",3,2,5)]
  ));
  assert.deepEqual(core.getAudioSegments(plan).map(x=>[
    x.clip.id,x.timelineStart,x.sourceStart,x.sourceEnd,x.duration
  ]),[["music",1,4,9,5],["voice",3,2,5,3]]);
});

test("rejects unsupported plans, invalid sources, invalid frame rates and long renders", () => {
  assert.throws(()=>core.createRenderPlan({timelineValid:false,video:[],audio:[],duration:0}),/нет готовых/);
  assert.throws(()=>core.createRenderPlan({...compiled([segment("x",0,0,2)]),unsupported:[{reason:"scene"}]}),/неподдерживаемые/);
  assert.throws(()=>core.createRenderPlan(compiled([segment("x",0,0,2)]),{fps:120}),/от 1 до 60/);
  assert.throws(()=>core.createRenderPlan(compiled([segment("x",0,0,121)])),/не превышать 2 минуты/);
  const invalid=segment("bad",0,4,2);
  const invalidPlan=compiled([invalid]);invalidPlan.duration=1;\n  assert.throws(()=>core.createRenderPlan(invalidPlan),/некорректные границы/);
});

test("calculates exact frame timestamps and aspect-ratio dimensions", () => {
  assert.equal(core.frameTimestamp(45,30),1.5);
  assert.deepEqual(core.dimensionsForAspect("9:16",720),{width:720,height:1280});
  assert.deepEqual(core.dimensionsForAspect("16:9",1280),{width:1280,height:720});
  assert.throws(()=>core.frameTimestamp(-1,30),/Некорректный/);
});
