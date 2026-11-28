const CACHE = "weekend-where:reviewed-photos:v1";
const PATH = new URL("assets/photos/", self.registration.scope).pathname;
const NAME = /^[a-z0-9-]+-[a-f0-9]{12}-(480|960)\.jpg$/;
const LIMIT = 80;

self.addEventListener("install", event => event.waitUntil(self.skipWaiting()));
self.addEventListener("activate", event => event.waitUntil(self.clients.claim()));

async function loadPhoto(request) {
  let cache;
  try {
    cache = await caches.open(CACHE);
    const stored = await cache.match(request);
    if (stored) return stored;
  } catch { /* The browser may restrict Cache Storage. */ }
  const response = await fetch(request);
  if (cache && response.ok && response.headers.get("content-type")?.startsWith("image/jpeg")) {
    try {
      await cache.put(request, response.clone());
      const entries = await cache.keys();
      await Promise.all(entries.slice(0, Math.max(0, entries.length - LIMIT)).map(entry => cache.delete(entry)));
    } catch { /* Keep the network response when a cache write fails. */ }
  }
  return response;
}

self.addEventListener("fetch", event => {
  const url = new URL(event.request.url);
  if (event.request.method === "GET" && url.origin === self.location.origin && !url.search
    && url.pathname.startsWith(PATH) && NAME.test(url.pathname.slice(PATH.length))) {
    event.respondWith(loadPhoto(event.request));
  }
});
