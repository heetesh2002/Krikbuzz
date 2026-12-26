// Krikbuzz Live service worker: app shell works offline, and the last scoreboard is served when the network is gone.
const SHELL = 'kb-shell-v4'
const DATA = 'kb-data-v1'

self.addEventListener('install', (e) => {
  e.waitUntil(caches.open(SHELL).then((c) => c.addAll(['/', '/icon.svg', '/manifest.webmanifest'])).then(() => self.skipWaiting()))
})
self.addEventListener('activate', (e) => {
  e.waitUntil(
    caches.keys().then((keys) => Promise.all(keys.filter((k) => ![SHELL, DATA].includes(k)).map((k) => caches.delete(k)))).then(() => self.clients.claim()),
  )
})
self.addEventListener('fetch', (e) => {
  const req = e.request
  const url = new URL(req.url)
  if (req.method !== 'GET' || url.origin !== location.origin || url.pathname.startsWith('/ws')) return
  if (url.pathname.endsWith('/state') || url.pathname === '/api/matches') {
    // network first, fall back to the last scoreboard we saw
    e.respondWith(
      fetch(req).then((res) => { const copy = res.clone(); caches.open(DATA).then((c) => c.put(req, copy)); return res })
        .catch(() => caches.match(req)),
    )
    return
  }
  if (url.pathname.startsWith('/api/')) return
  if (req.mode === 'navigate' || url.pathname === '/' || url.pathname.endsWith('.html')) {
    // network first for HTML so new deployments appear immediately
    e.respondWith(
      fetch(req).then((res) => { const copy = res.clone(); caches.open(SHELL).then((c) => c.put(req, copy)); return res })
        .catch(() => caches.match(req).then((hit) => hit || caches.match('/'))),
    )
    return
  }
  // hashed static assets: cache first, refresh in the background
  e.respondWith(
    caches.match(req).then((hit) => {
      const net = fetch(req).then((res) => { const copy = res.clone(); caches.open(SHELL).then((c) => c.put(req, copy)); return res }).catch(() => hit || caches.match('/'))
      return hit || net
    }),
  )
})
