"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const { createMediaStorage, DB_NAME, STORE_NAME } = require("../../video-export-storage.js");

function makeIndexedDB(options = {}) {
  const records = new Map();
  let db;
  const api = {
    open(name, version) {
      assert.equal(name, DB_NAME);
      assert.equal(version, 1);
      const request = {};
      queueMicrotask(() => {
        if (!db) {
          const names = new Set();
          db = {
            objectStoreNames: { contains: value => names.has(value) },
            createObjectStore(value) { names.add(value); return {}; },
            transaction(storeName, mode) {
              assert.equal(storeName, STORE_NAME);
              const tx = {};
              const store = {
                put(record) { return requestFor(() => { if (options.quota) { const e = new Error("quota exceeded"); e.name = "QuotaExceededError"; throw e; } records.set(record.id, record); return record.id; }, tx); },
                get(id) { return requestFor(() => records.get(id), tx); },
                getAll() { return requestFor(() => [...records.values()], tx); },
                delete(id) { return requestFor(() => records.delete(id), tx); }
              };
              tx.objectStore = () => store;
              return tx;
            },
            close() {}
          };
          request.result = db;
          request.onupgradeneeded?.();
        } else request.result = db;
        request.onsuccess?.();
      });
      return request;
    }
  };
  function requestFor(operation, tx) {
    const request = {};
    queueMicrotask(() => {
      try {
        request.result = operation();
        request.onsuccess?.();
        queueMicrotask(() => tx.oncomplete?.());
      } catch (error) {
        request.error = error;
        request.onerror?.();
        tx.error = error;
        queueMicrotask(() => tx.onabort?.());
      }
    });
    return request;
  }
  return api;
}

test("persists a local Blob and returns its metadata and bytes", async () => {
  const storage = createMediaStorage(makeIndexedDB());
  const blob = new Blob(["sample-video-bytes"], { type: "video/mp4" });
  blob.name = "clip.mp4";
  const saved = await storage.save("clip-1", blob);
  assert.equal(saved.name, "clip.mp4");
  const restored = await storage.get("clip-1");
  assert.equal(restored.type, "video/mp4");
  assert.equal(await restored.blob.text(), "sample-video-bytes");
  assert.equal((await storage.list()).length, 1);
});

test("removes a stored file", async () => {
  const storage = createMediaStorage(makeIndexedDB());
  const blob = new Blob(["x"], { type: "video/mp4" });
  await storage.save("remove-me", blob, { name: "remove.mp4" });
  assert.equal(await storage.remove("remove-me"), true);
  assert.equal(await storage.get("remove-me"), null);
  assert.deepEqual(await storage.list(), []);
});

test("reports quota errors in plain Russian", async () => {
  const storage = createMediaStorage(makeIndexedDB({ quota: true }));
  await assert.rejects(
    storage.save("too-large", new Blob(["x"])),
    /Недостаточно места на устройстве/
  );
});

test("rejects invalid ids and missing browser storage", async () => {
  const storage = createMediaStorage(null);
  await assert.rejects(storage.save("", new Blob(["x"])), /идентификатор/);
  await assert.rejects(storage.get("clip"), /недоступно/);
});
