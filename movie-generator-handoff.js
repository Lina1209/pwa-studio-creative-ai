(function (root) {
  "use strict";
  const KEY = "pwa-movie-generator-handoff-v1";
  const TTL_MS = 15 * 60 * 1000;
  const MAX_REFERENCES = 8;
  const validId = value => typeof value === "string" && value.length > 0 && value.length <= 128 && /^[A-Za-z0-9_-]+$/.test(value);
  function normalize(input, now) {
    if (!input || !validId(input.ownerId) || !validId(input.projectId) || !validId(input.characterId)) return null;
    if (!Array.isArray(input.referenceAssetIds) || input.referenceAssetIds.length > MAX_REFERENCES) return null;
    const ids = [...new Set(input.referenceAssetIds)];
    if (ids.some(id => !validId(id))) return null;
    const createdAt = Number(input.createdAt ?? now);
    const expiresAt = Number(input.expiresAt ?? (createdAt + TTL_MS));
    if (!Number.isFinite(createdAt) || !Number.isFinite(expiresAt) || expiresAt <= createdAt || expiresAt - createdAt > TTL_MS) return null;
    return { ownerId: input.ownerId, projectId: input.projectId, characterId: input.characterId,
      referenceAssetIds: ids, createdAt, expiresAt };
  }
  function create(storage) {
    const store = storage || root.sessionStorage;
    return {
      write(input, now = Date.now()) {
        const payload = normalize(input, now);
        if (!payload || payload.expiresAt <= now) { this.clear(); return false; }
        try { store.setItem(KEY, JSON.stringify(payload)); return true; } catch (_) { return false; }
      },
      read(ownerId, now = Date.now()) {
        try {
          const raw = store.getItem(KEY);
          if (!raw) return null;
          const parsed = JSON.parse(raw);
          const payload = normalize(parsed, now);
          if (!payload || payload.expiresAt <= now || payload.ownerId !== ownerId) { this.clear(); return null; }
          return payload;
        } catch (_) { this.clear(); return null; }
      },
      clear() { try { store.removeItem(KEY); } catch (_) {} }
    };
  }
  const api = { KEY, TTL_MS, MAX_REFERENCES, create };
  root.PWAMovieGeneratorHandoff = create();
  if (typeof module !== "undefined" && module.exports) module.exports = api;
})(typeof globalThis !== "undefined" ? globalThis : window);
