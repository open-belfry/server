// The app for all communities, kept on the device: the whole of one build, so it opens without a connection. The list
// of files and the build's name are filled in when it is built (vite.config.ts). A new build is fetched whole beside the old one, then takes over.
// Only files of this origin; what the communities answer, relays and pictures never go through here.
const CACHE = 'belfry-app-18028b5_2026-12-30-DUtAa0mu-JTBM2sJ4', FILES = ["/assets/Accounts-CBbWcSiV.js","/assets/Admin-B9sBAho0.js","/assets/AgentPrompt-CK56qPWB.js","/assets/Branding-DXfhmGSV.js","/assets/ChannelInfo-BnJTQqKl.js","/assets/ChannelMenu-C1l-GNd4.js","/assets/Connections-CpPB8yPy.js","/assets/Directory-DOMMGPER.js","/assets/Events-DHd394Yo.js","/assets/ExpenseSettings-CrourYVV.js","/assets/Expenses-17VYXJnZ.js","/assets/Invite-noJCg6sP.js","/assets/MobileDrawer-YWjgal5q.js","/assets/QuickExpense-B_osSBan.js","/assets/RemoteApps-K2cSdnqp.js","/assets/Search-CUKMtrz7.js","/assets/Settings-B69IseoA.js","/assets/SignInMethods-yum6sYFO.js","/assets/demo-setup-CRC-E24H.js","/assets/frame-JTBM2sJ4.js","/assets/mailforward-CsNTr17E.js","/assets/multi-DUtAa0mu.js","/assets/multi-hltRo8kn.css","/assets/qrcode-BM5wubp8.js","/assets/remoteapps-BEOsaDjC.js","/assets/scan-DX7vTOAz.js","/assets/styles-4IBqs_mQ.css","/assets/styles-DR5o9JTW.js","/assets/vendor-nostr-DK_5wyRB.js","/assets/vendor-react-C8eemRQC.js","/boot.js","/frame.html","/icons/app/towers-192.png","/index.html","/manifest.webmanifest"]
const OWN = { '/index.html': FILES.find((f) => /\/multi-[^/]*\.js$/.test(f)), '/frame.html': FILES.find((f) => /\/frame-[^/]*\.js$/.test(f)) } // the file each page starts with

// what a build before had already (a built file carries its content's name) is copied, only the rest is fetched: a phone may give it seconds
const fill = async () => {
  const c = await caches.open(CACHE)
  await Promise.all(FILES.map(async (f) => {
    if (await c.match(f)) return
    const had = f.startsWith('/assets/') ? await caches.match(f) : undefined
    if (had) return c.put(f, had)
    const r = await fetch(new Request(f, { cache: 'no-cache' }))
    if (!r.ok) throw new Error(f)
    // a page of another build (one came out in this very moment): not with these files. The browser finds that one's own sw.js next
    const own = OWN[f]
    if (own && !(await r.clone().text()).includes(own)) throw new Error('another build')
    await c.put(f, r)
  }))
}
// (interrupted, the next start goes on where this one stopped: what is in the cache stays)
self.addEventListener('install', (e) => { e.waitUntil(fill().then(() => self.skipWaiting())) })
self.addEventListener('activate', (e) => { e.waitUntil((async () => { for (const k of await caches.keys()) if (k.startsWith('belfry-app-') && k !== CACHE) await caches.delete(k); await self.clients.claim() })()) })

/** A page: the kept one at once, never waiting for the network (Xavier, 28 Dec: the app stood white at every start). A new build comes with
 *  its own sw.js, which the browser looks for at each start: it is fetched beside this one and opens the next time (fresh.ts reloads a page
 *  that was away). Nothing kept: the network's. The address after ? says which community: it is never kept. */
async function page(e, name) {
  const c = await caches.open(CACHE), kept = await c.match(name)
  if (kept) return kept
  e.waitUntil(fill().catch(() => { /* the next start */ })) // (taken away by boot.js, or by the browser)
  return fetch(e.request, { cache: 'no-store' })
}
self.addEventListener('fetch', (e) => {
  const u = new URL(e.request.url)
  if (e.request.method !== 'GET' || u.origin !== self.location.origin) return
  if (e.request.mode === 'navigate') return e.respondWith(page(e, u.pathname === '/frame.html' ? '/frame.html' : '/index.html'))
  e.respondWith(caches.match(u.pathname).then((hit) => hit || fetch(e.request))) // (built files carry their content's name)
})
