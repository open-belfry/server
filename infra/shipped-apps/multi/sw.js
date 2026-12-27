// The app for all communities, kept on the device: the whole of one build, so it opens without a connection. The list
// of files and the build's name are filled in when it is built (vite.config.ts). A new build is fetched whole beside the old one, then takes over.
// Only files of this origin; what the communities answer, relays and pictures never go through here.
const CACHE = 'belfry-app-2902018_2026-12-27-J4hY6_-qHWHSBPZ', FILES = ["/assets/Accounts-CrK87ZdN.js","/assets/Admin-BKn7dMm6.js","/assets/AgentPrompt-DCIZ-T_t.js","/assets/Branding-yILh56e-.js","/assets/ChannelInfo-COYQpgqB.js","/assets/ChannelMenu-S6W6YdkN.js","/assets/Connections-1O7_64Lf.js","/assets/Directory-uPpyxHU4.js","/assets/Events-DPmoauTd.js","/assets/Invite-Dn1PRJ91.js","/assets/MobileDrawer-C4geu4NT.js","/assets/RemoteApps-CE6rFlO7.js","/assets/Search-Zo2FVh1S.js","/assets/Settings-ibk_Tpl3.js","/assets/SignInMethods-Cox9EOc6.js","/assets/demo-setup-BOIEFcyK.js","/assets/frame-qHWHSBPZ.js","/assets/mailforward-C7NufGK4.js","/assets/multi-B-J4hY6_.js","/assets/multi-DNaYSUvQ.css","/assets/qrcode-BM5wubp8.js","/assets/remoteapps-DhpZ1YGa.js","/assets/scan-536Om4-S.js","/assets/styles-ByHRQtQa.css","/assets/styles-Doq8nQMr.js","/assets/vendor-nostr-DK_5wyRB.js","/assets/vendor-react-C8eemRQC.js","/boot.js","/frame.html","/icons/app/towers-192.png","/index.html","/manifest.webmanifest"]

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
