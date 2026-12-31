"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const renderer = require("../../video-export-renderer.js");

function makeEnvironment(options = {}) {
  let downloaded = 0;
  const buffer = new ArrayBuffer(24);
  new Uint8Array(buffer).set([0,0,0,24,0x66,0x74,0x79,0x70],0);
  const conversion = {
    isValid: options.valid !== false,
    discardedTracks: options.discardedTracks || [],
    onProgress: null,
    async execute() { this.onProgress?.(0.5); },
    async cancel() { this.cancelled = true; }
  };
  globalThis.Mediabunny = {
    Input: class { constructor(){} async computeDuration(){return options.duration || 12} async getPrimaryVideoTrack(){return options.noVideo?null:{}} async getPrimaryAudioTrack(){return options.audio?{}:null} },
    ALL_FORMATS: [],
    BlobSource: class { constructor(file){this.file=file} },
    Output: class { constructor(){this.target={buffer}} },
    BufferTarget: class {},
    Mp4OutputFormat: class {},
    Conversion: { async init(){return conversion;} }
  };
  globalThis.document = {
    head:{append(){}},
    createElement(tag){return {tag,click(){downloaded++},remove(){},setAttribute(){}};},
    body:{append(){}}
  };
  globalThis.URL = {createObjectURL(){return "blob:test"},revokeObjectURL(){}};
  globalThis.setTimeout = fn => { fn(); return 1; };
  return {conversion,downloads:()=>downloaded};
}

test("exports a trimmed MP4 locally and reports progress", async () => {
  const env=makeEnvironment({audio:true});
  const progress=[];
  const result=await renderer.exportClip({
    file:new Blob(["video"],{type:"video/mp4"}),fileName:"scene.mp4",
    trimStart:2,trimEnd:8,onProgress:value=>progress.push(value)
  });
  assert.equal(result.blob.type,"video/mp4");
  assert.equal(result.fileName,"scene.mp4");
  assert.equal(result.hasAudio,true);
  assert.deepEqual(progress,[0.5]);
  assert.equal(env.downloads(),1);
});

test("refuses to export when source has no video track", async () => {
  makeEnvironment({noVideo:true});
  await assert.rejects(renderer.exportClip({file:new Blob(["x"])}),/не найдена видеодорожка/);
});

test("refuses invalid conversion instead of creating a misleading MP4", async () => {
  makeEnvironment({valid:false,discardedTracks:[{reason:"no_encodable_target_codec"}]});
  await assert.rejects(renderer.exportClip({file:new Blob(["x"])}),/нельзя корректно собрать в MP4/);
});

test("rejects output that does not contain an MP4 ftyp signature", async () => {
  const env=makeEnvironment();
  globalThis.Mediabunny.Output=class {constructor(){this.target={buffer:new ArrayBuffer(24)}}};
  await assert.rejects(renderer.exportClip({file:new Blob(["x"])}),/не прошёл проверку MP4/);
});

test("rejects invalid and out-of-range trim boundaries", async () => {
  makeEnvironment({duration: 12});
  const file = new Blob(["x"], {type: "video/mp4"});
  await assert.rejects(renderer.exportClip({file, trimStart: 5, trimEnd: 4}), /Конец фрагмента/);
  await assert.rejects(renderer.exportClip({file, trimStart: 13}), /выходят за длительность/);
  await assert.rejects(renderer.exportClip({file, trimStart: 2, trimEnd: 13}), /выходят за длительность/);
});

test("rejects a second export while the first one is still being prepared", async () => {
  const env = makeEnvironment();
  let release;
  env.conversion.execute = () => new Promise(resolve => { release = resolve; });
  const file = new Blob(["x"], {type: "video/mp4"});
  const first = renderer.exportClip({file, fileName: "first.mp4"});
  await new Promise(resolve => setImmediate(resolve));
  await assert.rejects(renderer.exportClip({file, fileName: "second.mp4"}), /уже выполняется/);
  release();
  await first;
});

test("rejects a second export while the first is still in asynchronous setup", async () => {
  const env = makeEnvironment();
  const first = renderer.exportClip({ file: new Blob(["first"], { type: "video/mp4" }) });
  await assert.rejects(
    renderer.exportClip({ file: new Blob(["second"], { type: "video/mp4" }) }),
    /Экспорт уже выполняется/
  );
  await first;
  assert.equal(env.downloads(), 1);
});

test("sanitizes the exported filename", () => {
  assert.equal(renderer.safeFileName("../my:movie.mov"),"..-my-movie.mp4");
});
