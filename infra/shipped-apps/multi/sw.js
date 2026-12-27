// The app for all communities, kept on the device: the whole of one build, so it opens without a connection. The list
// of files and the build's name are filled in when it is built (vite.config.ts). A new build is fetched whole beside the old one, then takes over.
// Only files of this origin; what the communities answer, relays and pictures never go through here.
const CACHE = 'belfry-app-a7d4de4_2026-12-27-fWISM9tT-vS5roOzh', FILES = ["/assets/Accounts-CHakVeoj.js","/assets/Admin-CqagnyL8.js","/assets/AgentPrompt-BKrFE6Uf.js","/assets/Branding-CTSkZ9ox.js","/assets/ChannelInfo-CtYPyPnW.js","/assets/ChannelMenu-kzLvzTb5.js","/assets/Connections-dMm78BHV.js","/assets/Directory-DYyXbH49.js","/assets/Events-BE_mVPNq.js","/assets/ExpenseSettings-QbT8tGaH.js","/assets/Expenses-BRhuqRPq.js","/assets/Invite-3VRzjzkl.js","/assets/MobileDrawer-YWjgal5q.js","/assets/RemoteApps-BD8w8d1x.js","/assets/Search-BF3wrgbz.js","/assets/Settings-CwXwFdMI.js","/assets/SignInMethods-DltgMCiF.js","/assets/demo-setup-NkyNcBZY.js","/assets/frame-fWISM9tT.js","/assets/mailforward-C2qSCK2t.js","/assets/multi-DNaYSUvQ.css","/assets/multi-vS5roOzh.js","/assets/qrcode-BM5wubp8.js","/assets/remoteapps-B6dEwRxK.js","/assets/scan-C55n6YUs.js","/assets/styles-DKIWix5E.css","/assets/styles-W2pYRzjp.js","/assets/vendor-nostr-DK_5wyRB.js","/assets/vendor-react-C8eemRQC.js","/boot.js","/frame.html","/icons/app/towers-192.png","/index.html","/manifest.webmanifest"]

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
