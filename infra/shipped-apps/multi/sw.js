// The app for all communities, kept on the device: the whole of one build, so it opens without a connection. The list
// of files and the build's name are filled in when it is built (vite.config.ts). A new build is fetched whole beside the old one, then takes over.
// Only files of this origin; what the communities answer, relays and pictures never go through here.
const CACHE = 'belfry-app-c6bb767_2026-12-28-D0U4X35K-Dn3vpJ7L', FILES = ["/assets/Accounts-DVrYc-69.js","/assets/Admin-Cqr4kXsE.js","/assets/AgentPrompt-Bt7yothC.js","/assets/Branding-Coavn95f.js","/assets/ChannelInfo-BkODSc1A.js","/assets/ChannelMenu-CetJUnb4.js","/assets/Connections-BvqUKbnx.js","/assets/Directory-DH7Fb8Hc.js","/assets/Events-B3kc5C0-.js","/assets/ExpenseSettings-3vD5eSlm.js","/assets/Expenses-DKgW5yrs.js","/assets/Invite-Bc4EnGgX.js","/assets/MobileDrawer-YWjgal5q.js","/assets/RemoteApps-BNaU-9vU.js","/assets/Search-frULzQhC.js","/assets/Settings-Bh6TPa1H.js","/assets/SignInMethods-B7w7GwLJ.js","/assets/demo-setup-CZ2BS72L.js","/assets/frame-D0U4X35K.js","/assets/mailforward-C9iuPhI7.js","/assets/multi-ClUDOs4d.css","/assets/multi-Dn3vpJ7L.js","/assets/qrcode-BM5wubp8.js","/assets/remoteapps-B-M_IwSn.js","/assets/scan-le3XXeVM.js","/assets/styles-DFwWNqq-.css","/assets/styles-LfbX6c69.js","/assets/vendor-nostr-DK_5wyRB.js","/assets/vendor-react-C8eemRQC.js","/boot.js","/frame.html","/icons/app/towers-192.png","/index.html","/manifest.webmanifest"]

self.addEventListener('install', (e) => { e.waitUntil(caches.open(CACHE).then((c) => c.addAll(FILES.map((f) => new Request(f, { cache: 'no-cache' })))).then(() => self.skipWaiting())) })
self.addEventListener('activate', (e) => { e.waitUntil((async () => { for (const k of await caches.keys()) if (k.startsWith('belfry-app-') && k !== CACHE) await caches.delete(k); await self.clients.claim() })()) })

/** A page: the kept one at once, never waiting for the network (Xavier, 28 Dec: the app stood white at every start). A new build comes with
 *  its own sw.js, which the browser looks for at each start: it is fetched beside this one and opens the next time (fresh.ts reloads a page
 *  that was away). Nothing kept: the network's. The address after ? says which community: it is never kept. */
async function page(e, name) {
  const c = await caches.open(CACHE), kept = await c.match(name)
  if (kept) return kept
  e.waitUntil(c.addAll(FILES.map((f) => new Request(f, { cache: 'no-cache' }))).catch(() => { /* the next start */ })) // (taken away by boot.js, or by the browser)
  return fetch(e.request, { cache: 'no-store' })
}
self.addEventListener('fetch', (e) => {
  const u = new URL(e.request.url)
  if (e.request.method !== 'GET' || u.origin !== self.location.origin) return
  if (e.request.mode === 'navigate') return e.respondWith(page(e, u.pathname === '/frame.html' ? '/frame.html' : '/index.html'))
  e.respondWith(caches.match(u.pathname).then((hit) => hit || fetch(e.request))) // (built files carry their content's name)
})
