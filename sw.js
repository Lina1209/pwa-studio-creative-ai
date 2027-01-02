const CACHE_NAME = "pwa-studio-shell-v57";
const CORE_ASSETS = [
  "./",
  "./index.html",
  "./styles.css",
  "./app.js",
  "./audio-lab.js",
  "./showcase.js",
  "./showfactory.js",
  "./showfactory.css",
  "./media-library.js",
  "./media-library.css",
  "./workspace-studio.js",
  "./studio-library-picker.js",
  "./studio-workspaces.js",
  "./studio-workspaces.css",
  "./workspace-studio.css",
  "./video-timeline-composition.js",
  "./video-timeline-renderer.js",
  "./video-timeline-mp4-renderer.js",
  "./video-generation-ui.js",
  "./video-generation-ui.css",
  "./video-editor-interface.js",
  "./video-editor-interface.css",
  "./image-generator-ui.js",
  "./character-library-ui.js",
  "./movie-character-link-ui.js",
  "./character-library.css",
  "./supabase-config.js",
  "./manifest.webmanifest",
  "./assets/icon.svg"
];

self.addEventListener("install", event => {
  event.waitUntil(
    caches.open(CACHE_NAME)
      .then(cache => cache.addAll(CORE_ASSETS))
      .then(() => self.skipWaiting())
  );
});

self.addEventListener("activate", event => {
  event.waitUntil(
    caches.keys()
      .then(keys => Promise.all(
        keys
          .filter(key => key.startsWith("pwa-studio-shell-") && key !== CACHE_NAME)
          .map(key => caches.delete(key))
      ))
      .then(() => self.clients.claim())
  );
});

self.addEventListener("fetch", event => {
  const request = event.request;
  const url = new URL(request.url);

  if (request.method !== "GET" || url.origin !== self.location.origin) return;

  const isShellAsset = request.mode === "navigate" ||
    ["/index.html", "/app.js", "/audio-lab.js", "/showcase.js", "/showfactory.js", "/showfactory.css", "/media-library.js", "/media-library.css", "/workspace-studio.js", "/studio-library-picker.js", "/studio-workspaces.js", "/studio-workspaces.css", "/workspace-studio.css", "/video-timeline-composition.js", "/video-timeline-renderer.js", "/video-timeline-mp4-renderer.js", "/video-generation-ui.js", "/video-generation-ui.css", "/video-editor-interface.js", "/video-editor-interface.css", "/image-generator-ui.js", "/character-library-ui.js", "/movie-character-link-ui.js", "/character-library.css", "/styles.css", "/supabase-config.js", "/manifest.webmanifest"].some(asset => url.pathname.endsWith(asset));

  if (isShellAsset) {
    event.respondWith(
      fetch(request)
        .then(response => {
          if (response && response.ok && response.type === "basic") {
            const copy = response.clone();
            caches.open(CACHE_NAME).then(cache => cache.put(request, copy));
          }
          return response;
        })
        .catch(async () => {
          const cached = await caches.match(request);
          return cached || (request.mode === "navigate" ? (await caches.match("./index.html")) : null) || Response.error();
        })
    );
    return;
  }

  event.respondWith(
    caches.match(request).then(cached => {
      if (cached) return cached;
      return fetch(request).then(response => {
        if (response && response.ok && response.type === "basic") {
          const copy = response.clone();
          caches.open(CACHE_NAME).then(cache => cache.put(request, copy));
        }
        return response;
      });
    })
  );
});
