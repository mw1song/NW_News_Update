// 연결되면 항상 새 내용을 받고, 연결이 없거나 4초 넘게 걸리면 저장해 둔 내용을 보여준다.
const CACHE = "nw-news-317056c052";
const CORE = ["./", "index.html", "category/telco.html", "category/ran.html", "category/satellite.html", "category/chips.html", "category/people.html", "category/market.html", "category/papers.html", "category/products.html", "category/shows.html", "category/profiles.html", "category/new.html", "category/events.html", "company/ericsson.html", "company/spacex.html", "company/ooredoo.html", "company/vodafone.html", "company/nvidia.html", "company/samsung.html", "company/sk-hynix.html", "company/softbank.html", "company/kddi.html", "company/ntt-docomo.html", "company/t-rk-telekom.html", "company/tsmc.html", "company/broadcom.html", "company/apple.html", "company/huawei.html", "company/zain.html", "company/bsnl.html", "company/nokia.html", "company/skylo.html", "company/att.html", "company/echostar.html", "company/crown-castle.html", "company/bt.html", "company/verizon.html", "company/intel.html", "company/ast-spacemobile.html", "company/t-mobile.html", "company/deutsche-telekom.html", "company/telefonica.html", "company/airtel.html", "company/viavi.html", "company/bouygues-telecom.html", "company/free-iliad.html", "company/orange.html", "company/sfr.html", "company/qualcomm.html", "company/micron.html", "company/ciena.html", "company/marvell.html", "company/kt.html", "company/lg-u.html", "company/skt.html", "company/amazon.html", "company/globalstar.html", "company/1finity.html", "company/keysight.html", "company/index.html", "assets/search-index.js", "search.html", "offline.html", "manifest.webmanifest", "assets/icons/apple-180.png", "assets/icons/icon-192.png", "assets/icons/icon-512.png", "assets/icons/maskable-512.png", "assets/site.js?v=1da08e78", "assets/style.css?v=1da08e78"];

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
