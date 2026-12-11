const CACHE_NAME = "multi-plaza-shell-v4-11";
const SHELL = ["/manifest.webmanifest", "/static/css/style.css", "/static/icons/icon-192.png", "/static/icons/icon-512.png"];
self.addEventListener("install", event => {
  event.waitUntil(caches.open(CACHE_NAME).then(cache => cache.addAll(SHELL)).then(() => self.skipWaiting()));
});
self.addEventListener("activate", event => {
  event.waitUntil(caches.keys().then(keys => Promise.all(keys.filter(key => key !== CACHE_NAME).map(key => caches.delete(key)))).then(() => self.clients.claim()));
});
self.addEventListener("fetch", event => {
  const req = event.request;
  const url = new URL(req.url);
  if (req.method !== "GET" || url.origin !== self.location.origin) return;
  // Never cache live billing, invoice, customer, payment, stock or analysis pages.
  if (url.pathname === "/" || url.pathname.startsWith("/invoices") || url.pathname.startsWith("/parties") ||
      url.pathname.startsWith("/items") || url.pathname.startsWith("/stock-in") || url.pathname.startsWith("/analysis") ||
      url.pathname.startsWith("/settings") || url.pathname.startsWith("/health")) return;
  if (url.pathname.startsWith("/static/") || url.pathname === "/manifest.webmanifest") {
    event.respondWith(caches.match(req).then(cached => cached || fetch(req).then(response => {
      const copy = response.clone();
      caches.open(CACHE_NAME).then(cache => cache.put(req, copy));
      return response;
    })));
  }
});
