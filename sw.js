const CACHE_NAME = 'lav-pwa-v0.65';
const APP_ASSETS = [
  './',
  './index.html',
  './app.css',
  './manifest.json',
  './icons/logo-app.webp',
  './icons/badge-partenaires.webp',
  './icons/icon-180.png',
  './icons/icon-192.png',
  './vendor/leaflet/leaflet.min.css',
  './vendor/leaflet/leaflet.min.js',
  './vendor/offline-map.json',
  './vendor/fonts/inter-latin.woff2',
  './vendor/fonts/inter-latin-ext.woff2',
  './vendor/fonts/plus-jakarta-sans-latin.woff2',
  './vendor/fonts/plus-jakarta-sans-latin-ext.woff2'
];
// Les guides (guide.json) ne passent plus par le service worker : ils vivent dans IndexedDB.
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
});

self.addEventListener('message', e => {
  if (e.data && e.data.type === 'SKIP_WAITING') {
    self.skipWaiting();
  }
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

// 2. Network-First avec timeout court (1,5 s) : index.html -> mises à jour rapides sans bloquer en col isolé
function networkFirstShortTimeout(request, isSameOrigin, event) {
  const netReq = isSameOrigin ? new Request(request, { cache: 'no-cache' }) : request;
  const netPromise = fetch(netReq).then(async res => {
    await putInCache(request, res);
    return res;
  });

  // Garde le SW en vie jusqu'à la fin du téléchargement, même si on a répondu depuis le cache
  if (event) event.waitUntil(netPromise.catch(() => {}));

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

  // Bibliothèques locales, CSS compilé, images, manifeste et polices locales -> Cache-First (instantané)
  const isImmutableAsset =
    path.includes('/vendor/') ||
    path.endsWith('/app.css') ||
    path.endsWith('.woff2') ||
    path.endsWith('.webp') ||
    path.endsWith('.png') ||
    path.endsWith('.svg') ||
    path.endsWith('manifest.json');

  if (isImmutableAsset) {
    e.respondWith(cacheFirst(e.request));
    return;
  }

  // Guides JSON et versions.json -> jamais gérés par le SW (IndexedDB + vérification applicative)
  if (isSameOrigin && (path.endsWith('/guide.json') || path.endsWith('/versions.json'))) return;

  // Document principal (index.html / navigation) -> Network-First avec timeout 1,5 s
  e.respondWith(networkFirstShortTimeout(e.request, isSameOrigin, e));
});
