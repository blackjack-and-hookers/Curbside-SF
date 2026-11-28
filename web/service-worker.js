const VERSION = "__VERSION__";
const SHELL = "__SHELL__";
const prefix = "curbside-web:";
const cacheName = prefix + VERSION;
const base = new URL(self.registration.scope);
const home = new URL("index.html", base).href;

self.addEventListener("install", (event) => {
  event.waitUntil(caches.open(cacheName).then((cache) => cache.addAll(SHELL)));
});

self.addEventListener("activate", (event) => {
  event.waitUntil((async () => {
    for (const key of await caches.keys()) {
      if (key.startsWith(prefix) && key !== cacheName) await caches.delete(key);
    }
    await self.clients.claim();
  })());
});

self.addEventListener("fetch", (event) => {
  const request = event.request;
  const url = new URL(request.url);
  if (request.method !== "GET" || url.origin !== base.origin ||
      !url.pathname.startsWith(base.pathname)) return;
  const name = url.pathname.slice(base.pathname.length);
  if (!SHELL.includes(name) && name !== "" && !/^packs\/h?\d+_\d+\.pack$/.test(name)) return;
  event.respondWith((async () => {
    const cache = await caches.open(cacheName);
    const key = name ? request : home;
    const stored = await cache.match(key, { ignoreSearch: true });
    if (stored) return stored;
    const response = await fetch(request);
    if (response.ok) await cache.put(key, response.clone());
    return response;
  })());
});

self.addEventListener("message", (event) => {
  if (event.data !== "save-city-map" || !event.ports[0]) return;
  const port = event.ports[0];
  event.waitUntil((async () => {
    try {
      const cache = await caches.open(cacheName);
      const manifest = await (await cache.match(new URL("packs/manifest.json", base))).json();
      const paths = Object.keys(manifest.files).map((name) => "packs/" + name.replace(/\.gz$/, ".pack"));
      for (let i = 0; i < paths.length; i += 8) {
        const batch = paths.slice(i, i + 8);
        await Promise.all(batch.map(async (path) => {
          if (!(await cache.match(new URL(path, base)))) await cache.add(path);
        }));
        port.postMessage({ status: "progress", count: Math.min(i + batch.length, paths.length), total: paths.length });
      }
      port.postMessage({ status: "complete" });
    } catch {
      port.postMessage({ status: "error" });
    }
  })());
});

self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  event.waitUntil((async () => {
    const windows = await self.clients.matchAll({ type: "window" });
    const app = windows.find(({ url }) => url === home || url === base.href);
    if (app) await app.focus();
    else await self.clients.openWindow(base.href);
  })());
});
