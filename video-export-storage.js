(function (root, factory) {
  "use strict";
  const api = factory();
  if (typeof module === "object" && module.exports) module.exports = api;
  if (root) root.PWAStudioVideoExportStorage = api;
})(typeof globalThis !== "undefined" ? globalThis : this, function () {
  "use strict";

  const DB_NAME = "pwa-studio-video-media-v1";
  const STORE_NAME = "media";

  function createMediaStorage(indexedDBApi) {
    const idb = indexedDBApi || (typeof indexedDB !== "undefined" ? indexedDB : null);
    let databasePromise = null;

    function openDatabase() {
      if (!idb || typeof idb.open !== "function") {
        return Promise.reject(new Error("Локальное хранилище файлов недоступно в этом браузере."));
      }
      if (databasePromise) return databasePromise;
      databasePromise = new Promise((resolve, reject) => {
        let request;
        try { request = idb.open(DB_NAME, 1); }
        catch (error) { reject(error); return; }
        request.onupgradeneeded = () => {
          const db = request.result;
          if (!db.objectStoreNames.contains(STORE_NAME)) {
            db.createObjectStore(STORE_NAME, { keyPath: "id" });
          }
        };
        request.onsuccess = () => {
          const db = request.result;
          db.onversionchange = () => { db.close(); databasePromise = null; };
          resolve(db);
        };
        request.onerror = () => {
          databasePromise = null;
          reject(request.error || new Error("Не удалось открыть локальное хранилище."));
        };
        request.onblocked = () => {
          databasePromise = null;
          reject(new Error("Хранилище занято другой вкладкой. Закройте её и повторите попытку."));
        };
      });
      return databasePromise;
    }

    function run(mode, action) {
      return openDatabase().then(db => new Promise((resolve, reject) => {
        let transaction;
        let result;
        try {
          transaction = db.transaction(STORE_NAME, mode);
          const store = transaction.objectStore(STORE_NAME);
          const request = action(store);
          if (request) {
            request.onsuccess = () => { result = request.result; };
            request.onerror = () => reject(request.error || new Error("Ошибка локального хранилища."));
          }
          transaction.oncomplete = () => resolve(result);
          transaction.onerror = () => reject(transaction.error || new Error("Не удалось сохранить локальные данные."));
          transaction.onabort = () => reject(transaction.error || new Error("Операция локального хранения отменена."));
        } catch (error) { reject(error); }
      }));
    }

    async function save(id, file, metadata) {
      if (typeof id !== "string" || !id.trim()) throw new TypeError("Для файла нужен непустой идентификатор.");
      if (!file || typeof file.arrayBuffer !== "function" && typeof file.slice !== "function") {
        throw new TypeError("Выберите корректный локальный файл.");
      }
      const record = {
        id,
        blob: file,
        name: String(file.name || (metadata && metadata.name) || "media"),
        type: String(file.type || (metadata && metadata.type) || "application/octet-stream"),
        size: Number(file.size) || 0,
        updatedAt: Date.now(),
        role: String((metadata && metadata.role) || "")
      };
      try {
        await run("readwrite", store => store.put(record));
        return { id: record.id, name: record.name, type: record.type, size: record.size, updatedAt: record.updatedAt, role: record.role };
      } catch (error) {
        if (error && (error.name === "QuotaExceededError" || /quota/i.test(error.message || ""))) {
          throw new Error("Недостаточно места на устройстве. Освободите память и повторите сохранение.");
        }
        throw error;
      }
    }

    async function get(id) {
      const record = await run("readonly", store => store.get(id));
      return record || null;
    }

    async function remove(id) {
      await run("readwrite", store => store.delete(id));
      return true;
    }

    async function list() {
      const records = await run("readonly", store => store.getAll());
      return (records || []).map(({ id, name, type, size, updatedAt, role }) => ({ id, name, type, size, updatedAt, role }));
    }

    return Object.freeze({ save, get, remove, list });
  }

  return Object.freeze({ createMediaStorage, DB_NAME, STORE_NAME });
});
