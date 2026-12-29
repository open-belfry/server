// The app for all communities, kept on the device: the whole of one build, so it opens without a connection. The list
// of files and the build's name are filled in when it is built (vite.config.ts). A new build is fetched whole beside the old one, then takes over.
// Only files of this origin; what the communities answer, relays and pictures never go through here.
const CACHE = 'belfry-app-d7df036_2026-12-29-BkvumBMB-D8fIWkAV', FILES = ["/assets/Accounts-C3cGS_V-.js","/assets/Admin-Blr4TknZ.js","/assets/AgentPrompt-EAMUAIaF.js","/assets/Branding-DBhdAzyH.js","/assets/ChannelInfo-C7pYKROn.js","/assets/ChannelMenu-ikyAJJCH.js","/assets/Connections-BIRjYOzl.js","/assets/Directory-CKNl_DKn.js","/assets/Events-By73KMBc.js","/assets/ExpenseSettings-C4S6QKA5.js","/assets/Expenses-CvTE0ndu.js","/assets/Invite-B1DyMJ2m.js","/assets/MobileDrawer-YWjgal5q.js","/assets/QuickExpense-DEH6VNlX.js","/assets/RemoteApps-DehvVV9g.js","/assets/Search-fwrDxu0-.js","/assets/Settings-eIfDwHdW.js","/assets/SignInMethods-DyJuxhFU.js","/assets/demo-setup-C9q5mVtH.js","/assets/frame-BkvumBMB.js","/assets/mailforward-BjX7O-Zk.js","/assets/multi-CHzVNKXS.css","/assets/multi-D8fIWkAV.js","/assets/qrcode-BM5wubp8.js","/assets/remoteapps-BHhitAej.js","/assets/scan-CKQjlw75.js","/assets/styles-B7sm2bVY.css","/assets/styles-BRgz0yuQ.js","/assets/vendor-nostr-DK_5wyRB.js","/assets/vendor-react-C8eemRQC.js","/boot.js","/frame.html","/icons/app/towers-192.png","/index.html","/manifest.webmanifest"]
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
