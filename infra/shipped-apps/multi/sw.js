// The app for all communities, kept on the device: the whole of one build, so it opens without a connection. The list
// of files and the build's name are filled in when it is built (vite.config.ts). A new build is fetched whole beside the old one, then takes over.
// Only files of this origin; what the communities answer, relays and pictures never go through here.
const CACHE = 'belfry-app-f42561a_2026-12-28-ZsQphrrr-i8vLukoe', FILES = ["/assets/Accounts-B31ibk8S.js","/assets/Admin-iLaQfSdZ.js","/assets/AgentPrompt-CIT48PzG.js","/assets/Branding-DwaVms54.js","/assets/ChannelInfo-HlkoXrij.js","/assets/ChannelMenu-Hc5hC_Rj.js","/assets/Connections-ucmYIXw3.js","/assets/Directory-D5iGlv21.js","/assets/Events-Cs8zc9og.js","/assets/ExpenseSettings-DiVP3bDm.js","/assets/Expenses-BlRJ8RHe.js","/assets/Invite-D0D0X1Su.js","/assets/MobileDrawer-YWjgal5q.js","/assets/RemoteApps-nmS1Imkv.js","/assets/Search-BoIZdc4f.js","/assets/Settings-CC7oz8rh.js","/assets/SignInMethods-Cn8kVn55.js","/assets/demo-setup-Bj4rqwq3.js","/assets/frame-ZsQphrrr.js","/assets/mailforward-c2AjYZFH.js","/assets/multi-B8m7lLOD.css","/assets/multi-i8vLukoe.js","/assets/qrcode-BM5wubp8.js","/assets/remoteapps-ob3sQpfU.js","/assets/scan-DwyEUACV.js","/assets/styles-BVIeE8ej.js","/assets/styles-Cs-rZrjn.css","/assets/vendor-nostr-DK_5wyRB.js","/assets/vendor-react-C8eemRQC.js","/boot.js","/frame.html","/icons/app/towers-192.png","/index.html","/manifest.webmanifest"]

// what a build before had already (a built file carries its content's name) is copied, only the rest is fetched: a phone may give it seconds
const fill = async () => {
  const c = await caches.open(CACHE)
  await Promise.all(FILES.map(async (f) => {
    if (await c.match(f)) return
    const had = f.startsWith('/assets/') ? await caches.match(f) : undefined
    if (had) return c.put(f, had)
    const r = await fetch(new Request(f, { cache: 'no-cache' }))
    if (!r.ok) throw new Error(f)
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
