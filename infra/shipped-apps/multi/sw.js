// The app for all communities, kept on the device: the whole of one build, so it opens without a connection. The list
// of files and the build's name are filled in when it is built (vite.config.ts). A new build is fetched whole beside the old one, then takes over.
// Only files of this origin; what the communities answer, relays and pictures never go through here.
const CACHE = 'belfry-app-9a82739_2027-01-02-BghDH__e-DmQqD6Wq', FILES = ["/assets/Accounts-G9o-kjZF.js","/assets/Admin-1ztVyz9M.js","/assets/AgentPrompt-B4GO_YoC.js","/assets/Branding-CPrGBiLF.js","/assets/ChannelMenu-Cjvg_i2e.js","/assets/Connections-CEjS3dTP.js","/assets/Directory-CJTkNK9L.js","/assets/Events-DUAwfkzI.js","/assets/MobileDrawer-YWjgal5q.js","/assets/QuickExpense-DY9PKUV5.js","/assets/RemoteApps-BJj7sBqp.js","/assets/Search-DI0C7g_d.js","/assets/Settings-BScyDf6i.js","/assets/SignInMethods-DMUh8huM.js","/assets/demo-setup-B2C-qr0I.js","/assets/frame-DmQqD6Wq.js","/assets/multi-BghDH__e.js","/assets/multi-DpKqye0N.css","/assets/qrcode-BM5wubp8.js","/assets/remoteapps-DnorOZKz.js","/assets/scan-CdoKTPOZ.js","/assets/styles-0I0GQt3b.js","/assets/styles-DrdJGDdK.css","/assets/vendor-nostr-DK_5wyRB.js","/assets/vendor-react-C8eemRQC.js","/boot.js","/frame.html","/icons/app/towers-192.png","/index.html","/manifest.webmanifest"]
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
