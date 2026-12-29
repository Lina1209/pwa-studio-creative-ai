"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");

class FakeElement {
  constructor(tag = "div") {
    this.tagName = tag.toUpperCase(); this.children = []; this.listeners = {};
    this.attributes = {}; this.hidden = false; this.disabled = false;
    this.value = ""; this.textContent = ""; this.className = ""; this.id = "";
  }
  append(...items) { this.children.push(...items); }
  appendChild(item) { this.children.push(item); return item; }
  addEventListener(type, fn) { (this.listeners[type] ||= []).push(fn); }
  dispatchEvent(event) { for (const fn of this.listeners[event.type] || []) fn(event); return true; }
  setAttribute(k, v) { this.attributes[k] = v; }
  insertAdjacentElement(_where, el) { this.inserted = el; }
  focus() {}
  closest() { return null; }
  click() { this.dispatchEvent({ type: "click", target: this }); }
}
class FakeEvent { constructor(type, options = {}) { this.type = type; Object.assign(this, options); } }

function setup({ confirm = true, mode = "kati" } = {}) {
  const form = new FakeElement("form"), input = new FakeElement("textarea");
  const assistantMode = new FakeElement("select"); assistantMode.value = mode;
  const nodes = { assistantForm: form, assistantInput: input, assistantMode };
  const document = {
    readyState: "complete", hidden: false, head: new FakeElement("head"),
    getElementById: id => nodes[id] || null,
    createElement: tag => new FakeElement(tag),
    addEventListener() {}
  };
  const instances = [];
  class Recognition {
    constructor() { instances.push(this); }
    start() { this.started = true; }
    stop() { this.stopped = true; }
    abort() { this.aborted = true; }
  }
  const windowListeners = {};
  const timers = new Map(); let nextTimerId = 1;
  const speechSynthesis = { cancelCalls: 0, cancel() { this.cancelCalls += 1; } };
  const window = {
    SpeechRecognition: Recognition, isSecureContext: true, speechSynthesis,
    confirm: () => confirm,
    addEventListener(type, fn) { (windowListeners[type] ||= []).push(fn); },
    setTimeout(fn, delay) { const id = nextTimerId++; timers.set(id, { fn, delay }); return id; },
    clearTimeout(id) { timers.delete(id); },
    dispatchEvent(event) { for (const fn of windowListeners[event.type] || []) fn(event); }
  };
  const context = { document, window, location: { hostname: "localhost" },
    Event: FakeEvent, Element: FakeElement };
  vm.runInNewContext(fs.readFileSync("kati-speech-input.js", "utf8"), context);
  const controls = form.inserted;
  const [start, stop, cancel] = controls.children[1].children;
  const preview = controls.children[2];
  return { input, start, stop, cancel, preview, controls, assistantMode, instances, window, speechSynthesis, timers };
}

test("requires explicit consent before starting recognition", () => {
  const app = setup({ confirm: false });
  app.start.click();
  assert.equal(app.instances.length, 0);
  assert.match(app.preview.textContent, /не запущен/i);
});

test("inserts final transcript into input but never submits the form", () => {
  const app = setup();
  app.start.click();
  const session = app.instances[0];
  assert.equal(session.lang, "ru-RU");
  session.onresult({ resultIndex: 0, results: [{ isFinal: true, 0: { transcript: "Привет, Кати" } }] });
  assert.equal(app.input.value, "Привет, Кати", "recognized words should appear in the input while the mic is active");
  app.stop.click();
  session.onend();
  assert.equal(app.input.value, "Привет, Кати");
  assert.match(app.preview.textContent, /нажмите «Отправить»/);
  assert.equal(session.stopped, true);
});

test("cancel discards transcript even if a late result arrives", () => {
  const app = setup();
  app.start.click();
  const session = app.instances[0];
  app.cancel.click();
  assert.equal(session.aborted, true);
  session.onresult({ resultIndex: 0, results: [{ isFinal: true, 0: { transcript: "секрет" } }] });
  session.onend();
  assert.equal(app.input.value, "");
  assert.match(app.preview.textContent, /отменён/i);
});

test("cancelling recognition preserves text typed before microphone start", () => {
  const app = setup();
  app.input.value = "Уже набранный текст";
  app.start.click();
  const session = app.instances[0];
  session.onresult({ resultIndex: 0, results: [{ isFinal: true, 0: { transcript: "добавка" } }] });
  assert.equal(app.input.value, "Уже набранный текст добавка");
  app.cancel.click();
  assert.equal(app.input.value, "Уже набранный текст");
  session.onend();
  assert.equal(app.input.value, "Уже набранный текст");
});

test("recognition error discards partial text and permits a new session after onend", () => {
  const app = setup();
  app.start.click();
  const first = app.instances[0];
  first.onresult({ resultIndex: 0, results: [{ isFinal: true, 0: { transcript: "не добавлять" } }] });
  assert.equal(app.input.value, "не добавлять");
  first.onerror({ error: "network" });
  assert.equal(app.start.disabled, true, "start remains locked until onend");
  first.onend();
  assert.equal(app.input.value, "");
  assert.equal(app.start.disabled, false);
  app.start.click();
  assert.equal(app.instances.length, 2);
});

test("starting microphone cancels any Kati speech playback", () => {
  const app = setup();
  app.start.click();
  assert.equal(app.speechSynthesis.cancelCalls, 1);
});

test("cancel keeps microphone locked until its recognition session ends", () => {
  const app = setup();
  app.start.click();
  const first = app.instances[0];
  app.cancel.click();
  assert.equal(app.start.disabled, true);
  app.start.click();
  assert.equal(app.instances.length, 1, "must not start a second session before onend");
  first.onend();
  assert.equal(app.start.disabled, false);
  app.start.click();
  assert.equal(app.instances.length, 2);
});

test("assistant speech/submit event cancels active microphone session", () => {
  const app = setup();
  app.start.click();
  const session = app.instances[0];
  app.window.dispatchEvent({ type: "pwa-kati-stop-speech-input" });
  assert.equal(session.aborted, true);
  assert.equal(app.start.disabled, true);
  session.onend();
  assert.equal(app.start.disabled, false);
});


test("voice input is isolated to Kati and stops when switching to Pixel", () => {
  const app = setup();
  app.start.click();
  const session = app.instances[0];
  assert.equal(app.controls.hidden, false);
  app.assistantMode.value = "pixel";
  app.assistantMode.dispatchEvent({ type: "change" });
  assert.equal(app.controls.hidden, true);
  assert.equal(session.aborted, true);
  session.onend();
  assert.equal(app.input.value, "");
  app.start.click();
  assert.equal(app.instances.length, 1, "Pixel must not start Kati voice input");
  app.assistantMode.value = "kati";
  app.assistantMode.dispatchEvent({ type: "change" });
  assert.equal(app.controls.hidden, false);
});


test("auth state changes stop active voice recognition", () => {
  const app = setup();
  app.start.click();
  const session = app.instances[0];
  app.window.dispatchEvent({ type: "pwa-auth-ready", detail: { authenticated: false, userId: null } });
  assert.equal(session.aborted, true);
  session.onend();
  assert.equal(app.start.disabled, false);
});


test("reports browser recognition, audio capture, speech and transcript as separate states", () => {
  const app = setup();
  app.start.click();
  const session = app.instances[0];
  assert.match(app.preview.textContent, /запуск распознавания/i);
  session.onstart();
  assert.match(app.preview.textContent, /ожидаю подтверждение аудиопотока/i);
  session.onaudiostart();
  assert.match(app.preview.textContent, /передаёт звук/i);
  session.onspeechstart();
  assert.match(app.preview.textContent, /речь обнаружена/i);
  session.onresult({ resultIndex: 0, results: [{ isFinal: true, 0: { transcript: "Проверка связи" } }] });
  assert.match(app.preview.textContent, /распознавание:/i);
  assert.equal(app.timers.size, 0, "a transcript clears the no-result watchdog");
  session.onend();
  assert.equal(app.input.value, "Проверка связи");
});

test("no-result watchdog explains when browser never confirms microphone audio", () => {
  const app = setup();
  app.start.click();
  const session = app.instances[0];
  const timer = [...app.timers.values()][0];
  assert.equal(timer.delay, 12000);
  timer.fn();
  assert.match(app.preview.textContent, /аудиопоток не подтвердился/i);
  assert.equal(session.aborted, undefined, "watchdog diagnoses but does not silently stop recognition");
});

test("no-result watchdog distinguishes active audio with no detected speech", () => {
  const app = setup();
  app.start.click();
  const session = app.instances[0];
  session.onaudiostart();
  [...app.timers.values()][0].fn();
  assert.match(app.preview.textContent, /речь не обнаружена/i);
});

test("no-result watchdog distinguishes detected speech without returned transcript", () => {
  const app = setup();
  app.start.click();
  const session = app.instances[0];
  session.onaudiostart();
  session.onspeechstart();
  [...app.timers.values()][0].fn();
  assert.match(app.preview.textContent, /браузер не вернул текст/i);
});
