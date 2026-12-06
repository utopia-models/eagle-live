// sw.js: the page's cached bundle. Served from Ra (GET /ui/sw.js, scope /ui/). Network first with a 2.5 s timeout, then the last good copy of any /ui/ file,
// so a reload while Ra or the Wi-Fi is slow or down opens Vizier (and the sync worker, which then draws the queue from IndexedDB) instead of a blank window.
// Only /ui/ GETs are touched; the API is never intercepted. Prior art: the "network falling back to cache" recipe, https://web.dev/articles/offline-cookbook | copy.
const CACHE = "vizier-ui-v1";
self.addEventListener("install", e => { e.waitUntil(caches.open(CACHE).then(c => c.addAll(["/ui/app.html", "/ui/qsync.js"])).catch(() => {}).then(() => self.skipWaiting())); });
self.addEventListener("activate", e => { e.waitUntil(self.clients.claim()); });
self.addEventListener("fetch", e => {
  const u = new URL(e.request.url);
  if (e.request.method !== "GET" || u.origin !== location.origin || !u.pathname.startsWith("/ui/") || u.pathname === "/ui/sw.js") return;
  e.respondWith((async () => {
    const c = await caches.open(CACHE);
    try {
      const r = await Promise.race([fetch(e.request, { cache: "no-store" }), new Promise((_, rej) => setTimeout(() => rej(new Error("slow")), 2500))]);
      if (r.ok) c.put(u.pathname + u.search, r.clone());
      return r;
    } catch (err) {
      const hit = await c.match(u.pathname + u.search, { ignoreSearch: true });
      if (hit) return hit;
      return fetch(e.request);   // nothing cached yet: wait for the network like any page
    }
  })());
});
