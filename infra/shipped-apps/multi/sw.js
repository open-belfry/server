// The app for all communities, kept on the device: the whole of one build, so it opens without a connection. The list
// of files and the build's name are filled in when it is built (vite.config.ts). A new build is fetched whole beside the old one, then takes over.
// Only files of this origin; what the communities answer, relays and pictures never go through here.
const CACHE = 'belfry-app-d3f44bb_2026-12-28-Br9dcwPe-yayTW', FILES = ["/assets/Accounts-JL2cP3P5.js","/assets/Admin-Bz0Qbckt.js","/assets/AgentPrompt-9INbe1iB.js","/assets/Branding-B4MF4JgR.js","/assets/ChannelInfo-gK5gCAuR.js","/assets/ChannelMenu-B2n2p2Pb.js","/assets/Connections-CjWtaTkg.js","/assets/Directory--LYFUaYC.js","/assets/Events-BwwZjpBF.js","/assets/ExpenseSettings-8tHB1hDU.js","/assets/Expenses-DW7s9QM9.js","/assets/Invite-Co3-a8r3.js","/assets/MobileDrawer-YWjgal5q.js","/assets/RemoteApps-DT3HYE-1.js","/assets/Search-BNMsfJLc.js","/assets/Settings-qnko7Kdj.js","/assets/SignInMethods-8J098C_7.js","/assets/demo-setup-9uS6sn0f.js","/assets/frame-Br9dcwPe.js","/assets/mailforward-D4ea-z-o.js","/assets/multi-C7-yayTW.js","/assets/multi-CSSWZDRN.css","/assets/qrcode-BM5wubp8.js","/assets/remoteapps-BW4VuOqV.js","/assets/scan-Bcv1RVXg.js","/assets/styles-DFwWNqq-.css","/assets/styles-DkSOt8ut.js","/assets/vendor-nostr-DK_5wyRB.js","/assets/vendor-react-C8eemRQC.js","/boot.js","/frame.html","/icons/app/towers-192.png","/index.html","/manifest.webmanifest"]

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
