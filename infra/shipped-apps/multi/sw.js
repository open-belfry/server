// The app for all communities, kept on the device: the whole of one build, so it opens without a connection. The list
// of files and the build's name are filled in when it is built (vite.config.ts). A new build is fetched whole beside the old one, then takes over.
// Only files of this origin; what the communities answer, relays and pictures never go through here.
const CACHE = 'belfry-app-e01d0bb_2026-12-27-DhlAbT6C-P', FILES = ["/assets/Accounts-DO2N_WZn.js","/assets/Admin-DSufL_8C.js","/assets/AgentPrompt-CUlHu8MY.js","/assets/Branding-dYSpmZuZ.js","/assets/ChannelInfo-FDbkEoOs.js","/assets/ChannelMenu-COXMGEju.js","/assets/Connections-Dq99G44a.js","/assets/Directory-DJGgHeiR.js","/assets/Events-DKSKdgp8.js","/assets/Invite-D7tarxpU.js","/assets/MobileDrawer-C4geu4NT.js","/assets/RemoteApps-CtwlItsX.js","/assets/Search-0BmJHkXl.js","/assets/Settings-BVy6Romq.js","/assets/SignInMethods-BvXxdCDZ.js","/assets/demo-setup-hBsykwMs.js","/assets/frame-DJDvC5-P.js","/assets/mailforward-m9t1L1DC.js","/assets/multi-DNaYSUvQ.css","/assets/multi-DhlAbT6C.js","/assets/qrcode-BM5wubp8.js","/assets/remoteapps-Dricxkde.js","/assets/scan-536Om4-S.js","/assets/styles-ByHRQtQa.css","/assets/styles-Doq8nQMr.js","/assets/vendor-nostr-DK_5wyRB.js","/assets/vendor-react-C8eemRQC.js","/boot.js","/frame.html","/icons/app/towers-192.png","/index.html","/manifest.webmanifest"]

self.addEventListener('install', (e) => { e.waitUntil(caches.open(CACHE).then((c) => c.addAll(FILES.map((f) => new Request(f, { cache: 'no-cache' })))).then(() => self.skipWaiting())) })
self.addEventListener('activate', (e) => { e.waitUntil((async () => { for (const k of await caches.keys()) if (k.startsWith('belfry-app-') && k !== CACHE) await caches.delete(k); await self.clients.claim() })()) })

const html = (r) => (r.headers.get('content-type') || '').includes('text/html')
/** A page: the network's (4 s at most), else the kept one. The address after ? says which community: it is never kept. */
async function page(req, name) {
  const kept = await (await caches.open(CACHE)).match(name), ctl = new AbortController(), t = kept ? setTimeout(() => ctl.abort(), 4000) : 0
  try { const r = await fetch(req, { cache: 'no-store', signal: ctl.signal }); return r.ok && html(r) ? r : kept || r } catch { return kept || Response.error() } finally { clearTimeout(t) }
}
self.addEventListener('fetch', (e) => {
  const u = new URL(e.request.url)
  if (e.request.method !== 'GET' || u.origin !== self.location.origin) return
  if (e.request.mode === 'navigate') return e.respondWith(page(e.request, u.pathname === '/frame.html' ? '/frame.html' : '/index.html'))
  e.respondWith(caches.match(u.pathname).then((hit) => hit || fetch(e.request))) // (built files carry their content's name)
})
