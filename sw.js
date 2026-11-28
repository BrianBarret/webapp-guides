const CACHE_NAME = 'lav-pwa-v22';
const APP_ASSETS = [
  './',
  './index.html',
  './app.css',
  './manifest.json',
  './icons/logo-app.webp',
  './icons/icon-180.png',
  './icons/icon-192.png',
  './vendor/leaflet/leaflet.min.css',
  './vendor/leaflet/leaflet.min.js',
  './vendor/offline-map.json',
  './guides/rga/guide.json',
  './guides/vercors/guide.json',
  './guides/cevennes/guide.json'
];
const EXTERNAL_ASSETS = [];
const HTML_NET_TIMEOUT_MS = 1500;

self.addEventListener('install', e => {
  e.waitUntil(
    caches.open(CACHE_NAME).then(async cache => {
      for (const url of APP_ASSETS) {
        try {
          const res = await fetch(new Request(url, { cache: 'no-cache' }));
          if (res && res.ok) await cache.put(url, res);
        } catch (err) { /* Asset local optionnel */ }
      }
      for (const url of EXTERNAL_ASSETS) {
        try {
          const res = await fetch(new Request(url, { mode: 'no-cors' }));
          if (res) await cache.put(url, res);
        } catch (err) { /* Hors-ligne lors de l'installation */ }
      }
    })
  );
  self.skipWaiting();
});

self.addEventListener('activate', e => {
  e.waitUntil(
    caches.keys().then(keys =>
      Promise.all(keys.filter(k => k !== CACHE_NAME).map(k => caches.delete(k)))
    ).then(() => self.clients.claim())
  );
});

async function putInCache(request, response) {
  if (!response || (!response.ok && response.type !== 'opaque')) return;
  try {
    const cache = await caches.open(CACHE_NAME);
    await cache.put(request, response.clone());
  } catch (e) { /* Quota ou stockage indisponible */ }
}

// 1. Cache-First : bibliothèques locales, icônes, polices, CDN statiques -> 0 ms en montagne
async function cacheFirst(request) {
  const cached = await caches.match(request);
  if (cached) return cached;
  try {
    const res = await fetch(request);
    await putInCache(request, res);
    return res;
  } catch (e) {
    return new Response('', { status: 503, statusText: 'Offline' });
  }
}

// 2. Stale-While-Revalidate : guide.json -> instantané + mise à jour silencieuse en arrière-plan
async function staleWhileRevalidate(request, isSameOrigin) {
  const cached = await caches.match(request);
  const netReq = isSameOrigin ? new Request(request, { cache: 'no-cache' }) : request;
  const networkUpdate = fetch(netReq)
    .then(async res => {
      await putInCache(request, res);
      return res;
    })
    .catch(() => null);

  if (cached) return cached;
  const fresh = await networkUpdate;
  return fresh || new Response('', { status: 503, statusText: 'Offline' });
}

// 3. Network-First avec timeout court (1,5 s) : index.html -> mises à jour rapides sans bloquer en col isolé
function networkFirstShortTimeout(request, isSameOrigin) {
  const netReq = isSameOrigin ? new Request(request, { cache: 'no-cache' }) : request;
  const netPromise = fetch(netReq).then(async res => {
    await putInCache(request, res);
    return res;
  });

  const timeoutPromise = new Promise(resolve => {
    setTimeout(async () => {
      const cached = await caches.match(request);
      if (cached) resolve(cached);
    }, HTML_NET_TIMEOUT_MS);
  });

  return Promise.race([netPromise, timeoutPromise])
    .then(r => r || netPromise)
    .catch(async () => {
      const cached = await caches.match(request);
      if (cached) return cached;
      if (isSameOrigin && request.mode === 'navigate') {
        const fallback = await caches.match('./index.html');
        if (fallback) return fallback;
      }
      return new Response('', { status: 503, statusText: 'Offline' });
    });
}

self.addEventListener('fetch', e => {
  if (e.request.method !== 'GET') return;
  const reqUrl = new URL(e.request.url);

  // Ne jamais mettre en cache les appels API WordPress/WooCommerce
  if (reqUrl.pathname.includes('/wp-json/')) return;

  // Tuiles carte Esri : réseau seul (hors-ligne assumé)
  if (reqUrl.hostname.includes('arcgisonline.com')) return;

  const isSameOrigin = reqUrl.origin === self.location.origin;
  const path = reqUrl.pathname;

  // Bibliothèques locales, CSS compilé, images, manifeste et polices -> Cache-First (instantané)
  const isImmutableAsset =
    path.includes('/vendor/') ||
    path.endsWith('/app.css') ||
    path.endsWith('.webp') ||
    path.endsWith('.png') ||
    path.endsWith('.svg') ||
    path.endsWith('manifest.json') ||
    reqUrl.hostname.endsWith('fonts.googleapis.com') ||
    reqUrl.hostname.endsWith('fonts.gstatic.com');

  if (isImmutableAsset) {
    e.respondWith(cacheFirst(e.request));
    return;
  }

  // Guides JSON -> Stale-While-Revalidate (immédiat depuis le cache + vérif en fond)
  if (isSameOrigin && path.endsWith('/guide.json')) {
    e.respondWith(staleWhileRevalidate(e.request, true));
    return;
  }

  // Document principal (index.html / navigation) -> Network-First avec timeout 1,5 s
  e.respondWith(networkFirstShortTimeout(e.request, isSameOrigin));
});
