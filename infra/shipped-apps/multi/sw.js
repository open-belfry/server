// The app for all communities, kept on the device: the whole of one build, so it opens without a connection. The list
// of files and the build's name are filled in when it is built (vite.config.ts). A new build is fetched whole beside the old one, then takes over.
// Only files of this origin; what the communities answer, relays and pictures never go through here.
const CACHE = 'belfry-app-8201745_2026-12-28-BBotFD6z-CJ8F5_b0', FILES = ["/assets/Accounts-ZcKWakEG.js","/assets/Admin-JrxmeL6m.js","/assets/AgentPrompt-CCsQ8xUK.js","/assets/Branding-D_sThi8A.js","/assets/ChannelInfo-cruv4rou.js","/assets/ChannelMenu-C8TsSCQi.js","/assets/Connections-LVv3I6Ni.js","/assets/Directory-Dx0Y5dlC.js","/assets/Events-DTKUM4gi.js","/assets/ExpenseSettings-BVdf-msp.js","/assets/Expenses-57UJz0xw.js","/assets/Invite-BREXxD4L.js","/assets/MobileDrawer-YWjgal5q.js","/assets/RemoteApps-D26RpZXv.js","/assets/Search-m9P5VmB-.js","/assets/Settings-jNITHyDW.js","/assets/SignInMethods-ETIfdRyg.js","/assets/demo-setup-BF5KYbAM.js","/assets/frame-BBotFD6z.js","/assets/mailforward-bnq0BFi9.js","/assets/multi-CJ8F5_b0.js","/assets/multi-CSSWZDRN.css","/assets/qrcode-BM5wubp8.js","/assets/remoteapps-CoCytS20.js","/assets/scan-Bcv1RVXg.js","/assets/styles-DFwWNqq-.css","/assets/styles-DkSOt8ut.js","/assets/vendor-nostr-DK_5wyRB.js","/assets/vendor-react-C8eemRQC.js","/boot.js","/frame.html","/icons/app/towers-192.png","/index.html","/manifest.webmanifest"]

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
