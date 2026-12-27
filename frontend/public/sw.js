// Minimal service worker: makes the app installable and lets the shell load from cache when
// the network is flaky. Never touches API calls (another origin): the app keeps those itself
// (src/saved.js). Decisions: docs/decisions/0019-hosting-and-pwa.md, 0033-saved-on-the-phone.md
// Bump CACHE to drop everything cached by an older worker.
const CACHE = 'meal-planner-v5' // v5: new logo; icon file names don't change, so drop old copies
const PAGE_MS = 2000

self.addEventListener('install', () => self.skipWaiting())

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches
      .keys()
      .then((keys) => Promise.all(keys.filter((k) => k !== CACHE).map((k) => caches.delete(k))))
      .then(() => self.clients.claim()),
  )
})

self.addEventListener('fetch', (event) => {
  const req = event.request
  const url = new URL(req.url)
  // no-store is Settings asking whether there is a newer version: the cache can't know.
  if (req.cache === 'no-store') return
  if (req.method !== 'GET' || url.origin !== self.location.origin) return

  if (req.mode === 'navigate') {
    // Network first: a new deploy is seen on the next launch. The cached page when offline, or
    // when a weak signal takes longer than PAGE_MS (normally 0.3 s).
    const cached = () => caches.match(req).then((hit) => hit || caches.match('./'))
    const fresh = fetch(req).then((res) => {
      if (res.ok) {
        const copy = res.clone()
        caches.open(CACHE).then((c) => c.put(req, copy))
      }
      return res
    })
    const late = new Promise((r) => setTimeout(r, PAGE_MS)).then(cached)
    event.respondWith(Promise.race([fresh, late.then((hit) => hit || fresh)]).catch(() => cached()))
    return
  }

  // Cache first for JS/CSS/icons: Vite file names change with their content, so a cached
  // file is never stale; old ones just stop being requested.
  event.respondWith(
    caches.match(req).then(
      (hit) =>
        hit ||
        fetch(req).then((res) => {
          if (res.ok) {
            const copy = res.clone()
            caches.open(CACHE).then((c) => c.put(req, copy))
          }
          return res
        }),
    ),
  )
})
