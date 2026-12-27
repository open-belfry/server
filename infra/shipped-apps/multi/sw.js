// The app for all communities, kept on the device: the whole of one build, so it opens without a connection. The list
// of files and the build's name are filled in when it is built (vite.config.ts). A new build is fetched whole beside the old one, then takes over.
// Only files of this origin; what the communities answer, relays and pictures never go through here.
const CACHE = 'belfry-app-77e536b_2026-12-27-CKjtc97n-Qf7Q0DJ8', FILES = ["/assets/Accounts-CF_Bg6-S.js","/assets/Admin-DrhxSwwk.js","/assets/AgentPrompt-BA-EoK71.js","/assets/Branding-BU8SYccA.js","/assets/ChannelInfo-D9AiekNH.js","/assets/ChannelMenu-Bffohn4-.js","/assets/Connections-CJj9nvXP.js","/assets/Directory-C9930Qjg.js","/assets/Events-YyOeGOYu.js","/assets/Invite-B8BkRzMv.js","/assets/MobileDrawer-C4geu4NT.js","/assets/RemoteApps-BA0C4DSh.js","/assets/Search-CSU26__s.js","/assets/Settings-BtRtlfHX.js","/assets/SignInMethods-DBCQOr-F.js","/assets/demo-setup-Bepjcbl8.js","/assets/frame-Qf7Q0DJ8.js","/assets/mailforward-B2ItMxTR.js","/assets/multi-CKjtc97n.js","/assets/multi-CtuEhDhc.css","/assets/qrcode-BM5wubp8.js","/assets/remoteapps-5ZPSiamf.js","/assets/scan-DTlwa2RI.js","/assets/styles-CJK9ESz5.js","/assets/styles-DyEikHGH.css","/assets/vendor-nostr-DK_5wyRB.js","/assets/vendor-react-C8eemRQC.js","/boot.js","/frame.html","/icons/belfry/icon-192.png","/index.html","/manifest.webmanifest"]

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
