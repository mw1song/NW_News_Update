// 연결되면 항상 새 내용을 받고, 연결이 없거나 4초 넘게 걸리면 저장해 둔 내용을 보여준다.
const CACHE = "nw-news-__VERSION__";
const CORE = __CORE__;

self.addEventListener("install", (ev) => {
  ev.waitUntil(caches.open(CACHE)
    .then((c) => c.addAll(CORE.map((u) => new Request(u, { cache: "no-cache" }))))
    .then(() => self.skipWaiting()));
});

self.addEventListener("activate", (ev) => {
  ev.waitUntil(caches.keys()
    .then((keys) => Promise.all(keys.filter((k) => k.startsWith("nw-news-") && k !== CACHE).map((k) => caches.delete(k))))
    .then(() => self.clients.claim()));
});

const load = async (req) => {
  const cache = await caches.open(CACHE);
  const url = new URL(req.url);
  const key = url.searchParams.has("v") ? url.href : url.origin + url.pathname; // ?new=1 도 같은 화면
  const saved = await cache.match(key);
  const fresh = fetch(key, { cache: "no-cache" }).then(async (res) => {
    if (res.ok) await cache.put(key, res.clone());
    return res;
  });
  if (!saved) return fresh;
  const wait = new Promise((done) => setTimeout(() => done(saved), 4000));
  return Promise.race([fresh, wait]).catch(() => saved);
};

self.addEventListener("fetch", (ev) => {
  const { request } = ev;
  // 다른 사이트의 이미지는 저장하지 않는다.
  if (request.method !== "GET" || new URL(request.url).origin !== location.origin) return;
  ev.respondWith(load(request).catch(() => (request.mode === "navigate"
    ? Response.redirect(new URL("offline.html", self.registration.scope).href) : Response.error())));
});
