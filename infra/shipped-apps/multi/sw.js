// The app for all communities, kept on the device: the whole of one build, so it opens without a connection. The list
// of files and the build's name are filled in when it is built (vite.config.ts). A new build is fetched whole beside the old one, then takes over.
// Only files of this origin; what the communities answer, relays and pictures never go through here.
const CACHE = 'belfry-app-681dcf7_2026-12-27-Cj2Jcegv-yt8V', FILES = ["/assets/Accounts-Bqqj0mvq.js","/assets/Admin-BDQXzj1Z.js","/assets/AgentPrompt-D2U-Hfhx.js","/assets/Branding-Ziz8zHKF.js","/assets/ChannelInfo-DC2_ZzzH.js","/assets/ChannelMenu-CitncGBL.js","/assets/Connections-B1W1ld7k.js","/assets/Directory-D5nU-6CL.js","/assets/Events-JZwkpUgm.js","/assets/Invite-BSkEF-n8.js","/assets/MobileDrawer-C4geu4NT.js","/assets/RemoteApps-BOpw4fRW.js","/assets/Search-3swAbrC4.js","/assets/Settings-zGJFgOEo.js","/assets/SignInMethods-D6ugKe_Z.js","/assets/demo-setup-CdiUS7x-.js","/assets/frame-D2p-yt8V.js","/assets/mailforward-BQtr19lr.js","/assets/multi-Bwcf2NMJ.css","/assets/multi-Cj2Jcegv.js","/assets/qrcode-BM5wubp8.js","/assets/remoteapps-CLpC_BbV.js","/assets/scan-BxmeTght.js","/assets/styles-ByHRQtQa.css","/assets/styles-CgkPseRo.js","/assets/vendor-nostr-DK_5wyRB.js","/assets/vendor-react-C8eemRQC.js","/boot.js","/frame.html","/icons/belfry/icon-192.png","/index.html","/manifest.webmanifest"]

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
