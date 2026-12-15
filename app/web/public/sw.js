// The service worker: keeps the app and the last library it loaded, so that the installed app also opens while the
// server is off or out of reach. The server always comes first; the copies only answer when it does not. Everything
// else (semantic search, the assistant, the status page, projects) goes to the server as without this file.
const CACHE = "libwalk";
const PAGE = "/", DATA = "/api/data";
const OFFLINE = "X-LibWalk-Offline";  // set on the stored library's answer; the app then says so (src/api.ts)

const assetsOf = html => [...html.matchAll(/(?:src|href)="(\/assets\/[^"]+)"/g)].map(m => m[1]);

async function fromServer(request, key) {
  const r = await fetch(request);
  if (r.ok) await (await caches.open(CACHE)).put(key, r.clone());
  return r;
}

/** Every route is the same page. A new build's page drops the old build's files. */
async function page(request) {
  const cache = await caches.open(CACHE);
  try {
    const r = await fetch(request);
    if (r.ok) {
      const copy = r.clone(), assets = assetsOf(await r.clone().text());
      await cache.put(PAGE, copy);
      for (const k of await cache.keys()) {
        const path = new URL(k.url).pathname;
        if (path.startsWith("/assets/") && !assets.includes(path)) await cache.delete(k);
      }
    }
    return r;
  } catch (e) {
    const kept = await cache.match(PAGE);
    if (kept) return kept;
    throw e;
  }
}

async function data(request) {
  try {
    return await fromServer(request, DATA);
  } catch (e) {
    const kept = await caches.match(DATA);
    if (!kept) throw e;
    return new Response(kept.body, { headers: { "Content-Type": "application/json", [OFFLINE]: "1" } });
  }
}

self.addEventListener("install", event => {
  // The page that registers this has loaded already, so fetch what it loaded once more.
  event.waitUntil((async () => {
    const r = await fromServer(PAGE, PAGE);
    await (await caches.open(CACHE)).addAll([...assetsOf(await r.text()), DATA]);
    await self.skipWaiting();
  })());
});
self.addEventListener("activate", event => event.waitUntil(self.clients.claim()));

self.addEventListener("fetch", event => {
  const { request } = event, url = new URL(request.url);
  if (request.method !== "GET" || url.origin !== self.location.origin) return;
  if (request.mode === "navigate") { if (!url.pathname.startsWith("/api/")) event.respondWith(page(request)); }
  else if (url.pathname === DATA) event.respondWith(data(request));
  else if (url.pathname.startsWith("/assets/"))  // file names carry a content hash, so a copy is always right
    event.respondWith(caches.match(request).then(kept => kept ?? fromServer(request, request)));
});
