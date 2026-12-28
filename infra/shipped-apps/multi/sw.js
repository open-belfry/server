// The app for all communities, kept on the device: the whole of one build, so it opens without a connection. The list
// of files and the build's name are filled in when it is built (vite.config.ts). A new build is fetched whole beside the old one, then takes over.
// Only files of this origin; what the communities answer, relays and pictures never go through here.
const CACHE = 'belfry-app-e3b7b8f_2026-12-28-BkRJ4a3A-Hs8nWLys', FILES = ["/assets/Accounts-B9at9T7V.js","/assets/Admin-DvEsZs_V.js","/assets/AgentPrompt-BSjx_p0M.js","/assets/Branding-Dti0t4Hx.js","/assets/ChannelInfo-DEy9fkXw.js","/assets/ChannelMenu-Cqh3Wtkb.js","/assets/Connections-DzthUSwc.js","/assets/Directory-DKzmkM7t.js","/assets/Events-CO7PKPMY.js","/assets/ExpenseSettings-D4xMLi7m.js","/assets/Expenses-BQvkFY1Y.js","/assets/Invite-VIfwFUao.js","/assets/MobileDrawer-YWjgal5q.js","/assets/RemoteApps-DS-pxoT6.js","/assets/Search-HCQAIQYQ.js","/assets/Settings-3KMNfCdM.js","/assets/SignInMethods-DUF1t6zB.js","/assets/demo-setup-uVSpCRn0.js","/assets/frame-Hs8nWLys.js","/assets/mailforward-BRF4UNk1.js","/assets/multi-BkRJ4a3A.js","/assets/multi-DNaYSUvQ.css","/assets/qrcode-BM5wubp8.js","/assets/remoteapps-14mzpZ9n.js","/assets/scan-DCfhUuHM.js","/assets/styles-DFwWNqq-.css","/assets/styles-DKpGdge7.js","/assets/vendor-nostr-DK_5wyRB.js","/assets/vendor-react-C8eemRQC.js","/boot.js","/frame.html","/icons/app/towers-192.png","/index.html","/manifest.webmanifest"]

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
