// Network first, so prices are always fresh when there's signal; the last copy shows when there isn't.
const C = 'league-v1';
self.addEventListener('install', e => self.skipWaiting());
self.addEventListener('activate', e => e.waitUntil(self.clients.claim()));
self.addEventListener('fetch', e => {
  if (e.request.method !== 'GET' || new URL(e.request.url).origin !== location.origin) return;
  const key = e.request.url.split('?')[0];
  e.respondWith(fetch(e.request).then(r => { const copy = r.clone(); caches.open(C).then(c => c.put(key, copy)); return r; })
    .catch(() => caches.match(key)));
});
