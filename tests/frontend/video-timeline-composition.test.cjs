"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const { compileTimeline } = require("../../video-timeline-composition.js");

const file = name => ({ name, size: 10, type: "video/mp4" });

test("compiles multiple video clips sequentially with trim ranges", () => {
  const result = compileTimeline(
    { clips: [
      { id: "a", kind: "video", title: "Первый", trimStart: 2, trimEnd: 7 },
      { id: "b", kind: "video", title: "Второй", duration: 4, trimStart: 1, trimEnd: 5 }
    ] },
    [{ id: "a", kind: "video", file: file("a.mp4") }, { id: "b", kind: "video", file: file("b.mp4") }]
  );
  assert.equal(result.video.length, 2);
  assert.deepEqual(result.video.map(x => [x.timelineStart, x.timelineEnd]), [[0, 5], [5, 9]]);
  assert.equal(result.videoDuration, 9);
  assert.equal(result.timelineValid, true);
  assert.equal(result.renderImplemented, false);
});

test("keeps audio on its own timeline but trims it at the final video boundary", () => {
  const result = compileTimeline(
    { clips: [
      { id: "v", kind: "video", trimStart: 0, trimEnd: 8 },
      { id: "a1", kind: "audio", duration: 3 },
      { id: "a2", kind: "audio", duration: 7 }
    ] },
    [
      { id: "v", kind: "video", file: file("v.mp4") },
      { id: "a1", kind: "audio", file: { name: "a1.mp3", size: 1, type: "audio/mpeg" } },
      { id: "a2", kind: "audio", file: { name: "a2.mp3", size: 1, type: "audio/mpeg" } }
    ]
  );
  assert.deepEqual(result.audio.map(x => [x.timelineStart, x.timelineEnd]), [[0, 3], [3, 8]]);
  assert.equal(result.videoDuration, 8);
  assert.equal(result.duration, 8);
});

test("does not silently export storyboard placeholders or missing source files", () => {
  const result = compileTimeline(
    { clips: [{ id: "scene-1", kind: "scene", title: "Сцена" }, { id: "missing", kind: "video" }] },
    []
  );
  assert.equal(result.video.length, 0);
  assert.deepEqual(result.unsupported.map(x => x.reason), ["scene_has_no_media", "source_file_missing"]);
  assert.equal(result.timelineValid, false);
  assert.equal(result.renderImplemented, false);
});

test("rejects explicit trim ends beyond the source duration instead of silently exporting an invalid range", () => {
  const result = compileTimeline(
    { clips: [
      { id: "overrun", kind: "video", trimStart: 2, trimEnd: 8 },
      { id: "reversed", kind: "video", trimStart: 2, trimEnd: 1 },
      { id: "wrong-kind", kind: "video" }
    ] },
    [
      { id: "overrun", kind: "video", duration: 5, file: file("short.mp4") },
      { id: "reversed", kind: "video", duration: 5, file: file("short.mp4") },
      { id: "wrong-kind", kind: "audio", duration: 5, file: file("sound.mp3") }
    ]
  );
  assert.equal(result.video.length, 0);
  assert.deepEqual(result.unsupported.map(item => item.reason), [
    "invalid_trim_range", "invalid_trim_range", "media_kind_mismatch"
  ]);
  assert.equal(result.timelineValid, false);
  assert.equal(result.renderImplemented, false);
});

test("rejects invalid trim ranges and unsupported image assets explicitly", () => {
  const result = compileTimeline(
    { clips: [{ id: "bad", kind: "video", trimStart: 9, trimEnd: 4 }, { id: "img", kind: "image" }] },
    [{ id: "bad", kind: "video", file: file("bad.mp4") }, { id: "img", kind: "image", file: { name: "img.png", size: 1, type: "image/png" } }]
  );
  assert.deepEqual(result.unsupported.map(x => x.reason), ["invalid_trim_range", "unsupported_media_type"]);
});


test("honors explicit timeline positions and preserves gaps without moving later clips", () => {
  const result = compileTimeline(
    { clips: [
      { id: "a", kind: "video", duration: 4, timelineStart: 3 },
      { id: "b", kind: "video", duration: 2 },
      { id: "music", kind: "audio", duration: 8, timelineStart: 1 }
    ] },
    [
      { id: "a", kind: "video", duration: 4, file: file("a.mp4") },
      { id: "b", kind: "video", duration: 2, file: file("b.mp4") },
      { id: "music", kind: "audio", duration: 8, file: { name: "music.mp3", size: 1, type: "audio/mpeg" } }
    ]
  );
  assert.deepEqual(result.video.map(x => [x.timelineStart, x.timelineEnd]), [[3, 7], [7, 9]]);
  assert.deepEqual(result.audio.map(x => [x.timelineStart, x.timelineEnd]), [[1, 9]]);
  assert.equal(result.duration, 9);
});

test("uses sequential placement when a clip has no explicit timeline position", () => {
  const result = compileTimeline(
    { clips: [{ id: "a", kind: "video", duration: 3 }, { id: "b", kind: "video", duration: 5, timelineStart: 12 }, { id: "c", kind: "video", duration: 2 }] },
    ["a", "b", "c"].map(id => ({ id, kind: "video", duration: id === "b" ? 5 : id === "a" ? 3 : 2, file: file(id + ".mp4") }))
  );
  assert.deepEqual(result.video.map(x => x.timelineStart), [0, 12, 17]);
  assert.equal(result.videoDuration, 19);
});

test("converts pointer movement into a clamped tenth-second timeline position", () => {
  const { timelineStartFromPointer } = require("../../video-timeline-composition.js");
  assert.equal(timelineStartFromPointer(5, 24, 12), 7);
  assert.equal(timelineStartFromPointer(5, -120, 12), 0);
  assert.equal(timelineStartFromPointer(1.04, 6, 12), 1.5);
  assert.equal(timelineStartFromPointer(86400, 120, 12), 86400);
  assert.equal(timelineStartFromPointer(3, Number.NaN, 12), 3);
});

test("normalizes media kind casing and does not allow soundtrack to extend a short video", () => {
  const result = compileTimeline(
    { clips: [
      { id: "v", kind: "VIDEO", trimStart: 0, trimEnd: 5 },
      { id: "music", kind: "AUDIO", duration: 204.937, timelineStart: 0 }
    ] },
    [
      { id: "v", kind: "video", duration: 5, file: file("v.mp4") },
      { id: "music", kind: "audio", duration: 204.937, file: { name: "music.mp3", size: 1, type: "audio/mpeg" } }
    ]
  );
  assert.equal(result.timelineValid, true);
  assert.equal(result.duration, 5);
  assert.equal(result.audio[0].duration, 5);
  assert.equal(result.audio[0].sourceEnd, 5);
});

test("clamps a trim endpoint rounded up to the nearest millisecond", () => {
  const exactDuration = 4.041666666666667;
  const result = compileTimeline(
    { clips: [
      { id: "first", kind: "video", trimStart: 0, trimEnd: 5.031, timelineStart: 0 },
      { id: "music", kind: "audio", trimStart: 0, trimEnd: 204.937, timelineStart: 0 },
      { id: "second", kind: "video", trimStart: 0, trimEnd: 4.042, timelineStart: 10 }
    ] },
    [
      { id: "first", kind: "video", duration: 5.031244444444445, file: file("first.mp4") },
      { id: "music", kind: "audio", duration: 204.93697916666667, file: { name: "music.mp3", size: 1, type: "audio/mpeg" } },
      { id: "second", kind: "video", duration: exactDuration, file: file("second.mp4") }
    ]
  );
  assert.equal(result.timelineValid, true);
  assert.deepEqual(result.unsupported, []);
  assert.equal(result.video[1].sourceEnd, exactDuration);
  assert.equal(result.video[1].timelineStart, 10);
  assert.equal(result.duration, Number((10 + exactDuration).toFixed(4)));
  assert.ok(Math.abs(result.audio[0].timelineEnd - (10 + exactDuration)) < 0.0001);
});

test("splits a clip into two contiguous source ranges", () => {
  const { splitClipRange } = require("../../video-timeline-composition.js");
  assert.deepEqual(splitClipRange(2, 8), [
    { start: 2, end: 5 },
    { start: 5, end: 8 }
  ]);
  assert.equal(splitClipRange(1, 1.1), null);
});

test("removes gaps between video clips without moving the audio track", () => {
  const { compactVideoTimeline } = require("../../video-timeline-composition.js");
  const audio = { id: "music", kind: "audio", timelineStart: 0, duration: 50 };
  const second = { id: "b", kind: "video", trimStart: 1, trimEnd: 5, timelineStart: 10, duration: 4 };
  const first = { id: "a", kind: "video", trimStart: 0, trimEnd: 3, timelineStart: 0, duration: 3 };
  const clips = compactVideoTimeline({ clips: [first, second, audio] });
  assert.equal(clips.find(item => item.id === "a").timelineStart, 0);
  assert.equal(clips.find(item => item.id === "b").timelineStart, 3);
  assert.equal(clips.find(item => item.id === "music").timelineStart, 0);
});


test("repeats a trimmed video fragment as sequential render segments and extends duration", () => {
  const result = compileTimeline(
    { clips: [{ id: "v", kind: "video", trimStart: 1, trimEnd: 3, repeatCount: 3, repeatPause: 0 }] },
    [{ id: "v", kind: "video", duration: 4, file: file("v.mp4") }]
  );
  assert.equal(result.timelineValid, true);
  assert.deepEqual(result.video.map(x => [x.sourceStart, x.sourceEnd, x.timelineStart, x.timelineEnd]), [
    [1, 3, 0, 2], [1, 3, 2, 4], [1, 3, 4, 6]
  ]);
  assert.equal(result.duration, 6);
});

test("repeats video and audio together with a pause between each playback", () => {
  const result = compileTimeline(
    { clips: [
      { id: "v", kind: "video", trimStart: 0, trimEnd: 2, repeatCount: 2, repeatPause: 1 },
      { id: "music", kind: "audio", trimStart: 0, trimEnd: 2, repeatCount: 2, repeatPause: 1 }
    ] },
    [
      { id: "v", kind: "video", duration: 2, file: file("v.mp4") },
      { id: "music", kind: "audio", duration: 2, file: { name: "music.mp3", size: 1, type: "audio/mpeg" } }
    ]
  );
  assert.deepEqual(result.video.map(x => [x.timelineStart, x.timelineEnd]), [[0, 2], [3, 5]]);
  assert.deepEqual(result.audio.map(x => [x.timelineStart, x.timelineEnd]), [[0, 2], [3, 5]]);
  assert.equal(result.duration, 5);
});

test("defaults to one playback and rejects unsafe repeat values", () => {
  const defaults = compileTimeline(
    { clips: [{ id: "v", kind: "video", trimStart: 0, trimEnd: 2 }] },
    [{ id: "v", kind: "video", duration: 2, file: file("v.mp4") }]
  );
  assert.equal(defaults.video.length, 1);
  assert.equal(defaults.duration, 2);
  const invalid = compileTimeline(
    { clips: [
      { id: "many", kind: "video", trimStart: 0, trimEnd: 2, repeatCount: 11 },
      { id: "pause", kind: "video", trimStart: 0, trimEnd: 2, repeatCount: 2, repeatPause: 11 }
    ] },
    [
      { id: "many", kind: "video", duration: 2, file: file("many.mp4") },
      { id: "pause", kind: "video", duration: 2, file: file("pause.mp4") }
    ]
  );
  assert.deepEqual(invalid.unsupported.map(x => x.reason), ["invalid_repeat_count", "invalid_repeat_pause"]);
});


test("calculates the visible timeline duration including finite repeats and pauses", () => {
  const { effectiveClipDuration } = require("../../video-timeline-composition.js");
  assert.equal(effectiveClipDuration({ duration: 4, repeatCount: 3, repeatPause: 0 }), 12);
  assert.equal(effectiveClipDuration({ duration: 4, repeatCount: 3, repeatPause: 1 }), 14);
  assert.equal(effectiveClipDuration({ duration: 4, repeatCount: 1, repeatPause: 5 }), 4);
  assert.equal(effectiveClipDuration({ duration: 4, repeatCount: 5, repeatPause: 0.5 }), 22);
  assert.equal(effectiveClipDuration({ duration: 4 }), 4);
});
