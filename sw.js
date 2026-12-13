/* Field Kit suite — offline service worker.
   HTML is network-first (always loads the latest when online, falls back to cache offline),
   static assets are cache-first. Bump CACHE on any change so clients refresh. */
const CACHE = 'fieldkit-v106';
const ASSETS = [
  './',
  './index.html', './scrub.html', './markets.html', './tax.html', './places.html', './mortgage.html', './optout.html', './intel.html', './radar.html', './debt.html', './ascii.html', './chef.html', './pivot.html', './crash.html', './banks.html', './d3.min.js', './plot.min.js',
  './leaflet.js', './leaflet.css', './nowcast.js',
  './manifest-field.webmanifest', './manifest-scrub.webmanifest', './manifest-markets.webmanifest', './manifest-tax.webmanifest', './manifest-places.webmanifest', './manifest-mortgage.webmanifest', './manifest-optout.webmanifest', './manifest-intel.webmanifest', './manifest-radar.webmanifest', './manifest-debt.webmanifest', './manifest-ascii.webmanifest', './manifest-chef.webmanifest', './manifest-pivot.webmanifest', './manifest-crash.webmanifest', './manifest-banks.webmanifest',
  './field-192.png', './field-512.png', './field-180.png',
  './scrub-192.png', './scrub-512.png', './scrub-180.png',
  './tax-192.png', './tax-512.png', './tax-180.png',
  './places-192.png', './places-512.png', './places-180.png',
  './mortgage-192.png', './mortgage-512.png', './mortgage-180.png',
  './optout-192.png', './optout-512.png', './optout-180.png',
  './markets-192.png', './markets-512.png', './markets-180.png',
  './intel-192.png', './intel-512.png', './intel-180.png',
  './radar-192.png', './radar-512.png', './radar-180.png',
  './debt-192.png', './debt-512.png', './debt-180.png',
  './ascii-192.png', './ascii-512.png', './ascii-180.png',
  './chef-192.png', './chef-512.png', './chef-180.png',
  './pivot-192.png', './pivot-512.png', './pivot-180.png',
  './crash-192.png', './crash-512.png', './crash-180.png',
  './banks-192.png', './banks-512.png', './banks-180.png'
];

self.addEventListener('install', e => {
  e.waitUntil(
    caches.open(CACHE)
      .then(c => Promise.allSettled(ASSETS.map(a => c.add(a))))
      .then(() => self.skipWaiting())
  );
});

self.addEventListener('activate', e => {
  e.waitUntil(
    caches.keys()
      .then(keys => Promise.all(keys.filter(k => k !== CACHE).map(k => caches.delete(k))))
      .then(() => self.clients.claim())
  );
});

self.addEventListener('fetch', e => {
  const req = e.request;
  if (req.method !== 'GET') return;
  const url = new URL(req.url);
  if (url.origin !== location.origin) return;  // APIs / relays / radar → straight to network

  const isHTML = req.mode === 'navigation'
    || url.pathname.endsWith('.html')
    || url.pathname.endsWith('/');
  const isData = url.pathname.endsWith('.json');   // pollen.json etc: refreshed by cron, must not be pinned

  if (isHTML || isData) {
    // network-first: newest version wins; cache is only the offline safety net
    // no-store: GitHub Pages sends max-age=600, and the browser's HTTP cache would otherwise hand back a 10-minute-old build
    e.respondWith(
      fetch(req.url, { cache: 'no-store', credentials: 'same-origin' }).then(res => {
        const copy = res.clone();
        caches.open(CACHE).then(c => c.put(req, copy));
        return res;
      }).catch(() =>
        caches.match(req).then(hit => hit || caches.match('./index.html'))
      )
    );
  } else {
    // static assets (icons, manifests): cache-first, refresh in the background
    e.respondWith(
      caches.match(req).then(hit =>
        hit || fetch(req).then(res => {
          const copy = res.clone();
          caches.open(CACHE).then(c => c.put(req, copy));
          return res;
        })
      )
    );
  }
});
