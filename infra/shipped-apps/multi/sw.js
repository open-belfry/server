// The app for all communities, kept on the device: the whole of one build, so it opens without a connection. The list
// of files and the build's name are filled in when it is built (vite.config.ts). A new build is fetched whole beside the old one, then takes over.
// Only files of this origin; what the communities answer, relays and pictures never go through here.
const CACHE = 'belfry-app-23c466a_2026-12-28-Bixx44NR-CWV0mYOE', FILES = ["/assets/Accounts-CVxHdwRt.js","/assets/Admin-OWG2l_Nl.js","/assets/AgentPrompt-Dydko8YY.js","/assets/Branding-BoTI7SfO.js","/assets/ChannelInfo-C06EjMYC.js","/assets/ChannelMenu-W7KmL6X1.js","/assets/Connections-bc1a-gTT.js","/assets/Directory-C5IFL6Ai.js","/assets/Events-CKGgM6Hm.js","/assets/ExpenseSettings-C2N4SZzb.js","/assets/Expenses-BeVxysMg.js","/assets/Invite-Dl0aizU-.js","/assets/MobileDrawer-YWjgal5q.js","/assets/RemoteApps-B7mR82FZ.js","/assets/Search-BsSg7F87.js","/assets/Settings-DSuSbS8I.js","/assets/SignInMethods-BJYurAPO.js","/assets/demo-setup-Bl-T-vb8.js","/assets/frame-Bixx44NR.js","/assets/mailforward-Bpok1OWM.js","/assets/multi-CWV0mYOE.js","/assets/multi-ClUDOs4d.css","/assets/qrcode-BM5wubp8.js","/assets/remoteapps-CLzaHtZw.js","/assets/scan-hm94EroF.js","/assets/styles-CY9SrQaD.css","/assets/styles-DYwIHWld.js","/assets/vendor-nostr-DK_5wyRB.js","/assets/vendor-react-C8eemRQC.js","/boot.js","/frame.html","/icons/app/towers-192.png","/index.html","/manifest.webmanifest"]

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
