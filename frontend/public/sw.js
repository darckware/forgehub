const CACHE_NAME = "forgehub-pwa-shell-v1";
const APP_SHELL = "/index.html";
const STATIC_PATHS = ["/assets/", "/brand/", "/fonts/", "/icons/", "/favicon.svg"];

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches.open(CACHE_NAME)
      .then((cache) => cache.add(APP_SHELL))
      .then(() => self.skipWaiting())
  );
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches.keys()
      .then((names) => Promise.all(
        names
          .filter((name) => name.startsWith("forgehub-pwa-shell-") && name !== CACHE_NAME)
          .map((name) => caches.delete(name))
      ))
      .then(() => self.clients.claim())
  );
});

self.addEventListener("fetch", (event) => {
  const request = event.request;
  const url = new URL(request.url);
  if (request.method !== "GET" || url.origin !== self.location.origin || url.pathname.startsWith("/api/")) return;

  if (url.pathname.startsWith("/hindsight-control/")) return;

  if (request.mode === "navigate") {
    event.respondWith(
      fetch(request).catch(async () => (await caches.match(APP_SHELL)) || Response.error())
    );
    return;
  }

  if (!STATIC_PATHS.some((path) => url.pathname.startsWith(path))) return;
  event.respondWith(
    caches.match(request).then((cached) => {
      if (cached) return cached;
      return fetch(request).then(async (response) => {
        const contentType = response.headers.get("Content-Type") || "";
        if (!response.ok || response.redirected || contentType.includes("text/html")) return response;
        await (await caches.open(CACHE_NAME)).put(request, response.clone());
        return response;
      });
    })
  );
});
