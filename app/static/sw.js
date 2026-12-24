const CACHE_NAME = "shield-shell-v12";
const APP_SHELL = [
  "/",
  "/static/styles.css",
  "/static/app.js",
  "/static/offline-queue.js",
  "/static/safety-timer.js",
  "/static/manifest.webmanifest",
  "/static/favicon.svg",
  "/static/offline.html"
];

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches.open(CACHE_NAME).then((cache) => cache.addAll(APP_SHELL))
  );
  self.skipWaiting();
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches.keys().then((keys) =>
      Promise.all(keys.filter((key) =>
        key.startsWith("shield-shell-") && key !== CACHE_NAME
      ).map((key) => caches.delete(key)))
    )
  );
  self.clients.claim();
});

self.addEventListener("fetch", (event) => {
  if (event.request.method !== "GET") return;
  const requestUrl = new URL(event.request.url);
  if (requestUrl.origin !== self.location.origin) return;
  if (requestUrl.pathname === "/api" || requestUrl.pathname.startsWith("/api/")) return;
  const isNavigation = event.request.mode === "navigate";
  if (isNavigation && requestUrl.pathname !== "/") return;
  const isShellAsset = APP_SHELL.includes(requestUrl.pathname);
  if (!isNavigation && !isShellAsset) return;

  event.respondWith(
    fetch(event.request).catch(async () => {
      const cached = isShellAsset
        ? await caches.match(event.request)
        : await caches.match("/");
      if (cached) return cached;
      if (isNavigation) {
        return caches.match("/static/offline.html");
      }
      return Response.error();
    })
  );
});
