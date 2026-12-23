const CACHE = 'finance-pwa-v1';
const ASSETS = ['./', './index.html', './style.css', './app.js', './ledger.js',
  './manifest.webmanifest', './icons/icon-180.png', './icons/icon-192.png', './icons/icon-512.png'];

self.addEventListener('install', event => {
  event.waitUntil(caches.open(CACHE).then(cache => cache.addAll(ASSETS)));
});

self.addEventListener('activate', event => {
  event.waitUntil((async () => {
    for (const key of await caches.keys()) {
      if (key.startsWith('finance-pwa-') && key !== CACHE) await caches.delete(key);
    }
    await self.clients.claim();
  })());
});

self.addEventListener('fetch', event => {
  const request = event.request;
  if (request.method !== 'GET' || !request.url.startsWith(self.registration.scope)) return;
  const url = new URL(request.url);
  const scope = new URL(self.registration.scope);
  const relative = './' + url.pathname.slice(scope.pathname.length);
  if (request.mode === 'navigate') {
    event.respondWith(caches.open(CACHE).then(async cache =>
      await cache.match('./index.html') || fetch(request)));
  } else if (ASSETS.includes(relative)) {
    event.respondWith(caches.open(CACHE).then(async cache =>
      await cache.match(relative) || fetch(request)));
  }
});
