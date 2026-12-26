// The app for all communities, kept on the device: the whole of one build, so it opens without a connection. The list
// of files and the build's name are filled in when it is built (vite.config.ts). A new build is fetched whole beside the old one, then takes over.
// Only files of this origin; what the communities answer, relays and pictures never go through here.
const CACHE = 'belfry-app-b3c742c_2026-12-26-1hQI-CXzYSKHX', FILES = ["/assets/Accounts-C9RKT17Z.js","/assets/Admin-BTDetW3i.js","/assets/AgentPrompt-RTSG51fK.js","/assets/Branding-DkXGRjy5.js","/assets/ChannelInfo-CN0Kt7wJ.js","/assets/ChannelMenu-CvbQ4ama.js","/assets/Connections-C4Dci6kC.js","/assets/Directory-HsyEDLmr.js","/assets/Events-Cmc6MJxx.js","/assets/Invite-DFbx3Cs9.js","/assets/MobileDrawer-C4geu4NT.js","/assets/RemoteApps-CNElH8U2.js","/assets/Search-CdFpXSJ7.js","/assets/Settings-DKllhCSv.js","/assets/SignInMethods-D58Sk1Ts.js","/assets/demo-setup-B0pR1vba.js","/assets/frame-B0L-1hQI.js","/assets/mailforward-DZ3nCnWO.js","/assets/multi-B0wq0qQI.css","/assets/multi-CXzYSKHX.js","/assets/qrcode-BM5wubp8.js","/assets/remoteapps-D67YD54m.js","/assets/scan-BEz3z6dW.js","/assets/styles-CJK9ESz5.js","/assets/styles-DyEikHGH.css","/assets/vendor-nostr-DK_5wyRB.js","/assets/vendor-react-C8eemRQC.js","/boot.js","/frame.html","/icons/belfry/icon-192.png","/index.html","/manifest.webmanifest"]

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
