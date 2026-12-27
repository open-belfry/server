// The app for all communities, kept on the device: the whole of one build, so it opens without a connection. The list
// of files and the build's name are filled in when it is built (vite.config.ts). A new build is fetched whole beside the old one, then takes over.
// Only files of this origin; what the communities answer, relays and pictures never go through here.
const CACHE = 'belfry-app-9ee264f_2026-12-27-CcvCDDa3-DqFWb4OR', FILES = ["/assets/Accounts-W2V-KqOT.js","/assets/Admin-FUhMI-UZ.js","/assets/AgentPrompt-z_oSXnQz.js","/assets/Branding-BhnfONA1.js","/assets/ChannelInfo-_-zs70oy.js","/assets/ChannelMenu-BSoedloK.js","/assets/Connections-Be5q3Z5f.js","/assets/Directory-BuzLxoCG.js","/assets/Events-hGuvHDqL.js","/assets/Invite-v0EceVBC.js","/assets/MobileDrawer-C4geu4NT.js","/assets/RemoteApps-CmzsFTzC.js","/assets/Search-DBdHVEuo.js","/assets/Settings-Bojt6e4k.js","/assets/SignInMethods-D7ir7ixK.js","/assets/demo-setup-B2tm7YWd.js","/assets/frame-DqFWb4OR.js","/assets/mailforward-CeyjccW_.js","/assets/multi-BmiUgKZd.css","/assets/multi-CcvCDDa3.js","/assets/qrcode-BM5wubp8.js","/assets/remoteapps-Di5HoCFS.js","/assets/scan-B6TovBIa.js","/assets/styles-D2RTWObp.js","/assets/styles-DyEikHGH.css","/assets/vendor-nostr-DK_5wyRB.js","/assets/vendor-react-C8eemRQC.js","/boot.js","/frame.html","/icons/belfry/icon-192.png","/index.html","/manifest.webmanifest"]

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
