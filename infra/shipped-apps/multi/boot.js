// Runs before the app (a classic script: the chat's CSP allows no inline script). If the app's own
// files can't load (a page or a tab from before a new build, a network hiccup), reload once; if it
// still hasn't started, fixed words and a Reload button instead of a blank page (Xavier,
// 2026-11-18: "sometimes when loading the web app the entire page blank until i refresh").
(function () {
  var KEY = 'osv-reloaded-at' // the same guard as the app's reloadOnce (ui/common.tsx)
  function fallback() {
    var root = document.getElementById('root')
    if (!root || root.childElementCount || window.__belfryStarted) return
    var box = document.createElement('div')
    box.setAttribute('role', 'alert')
    box.style.cssText = 'font:16px/1.4 system-ui,-apple-system,sans-serif;padding:64px 24px;text-align:center;color:inherit'
    var p = document.createElement('p')
    p.textContent = 'The chat could not start. Reloading usually fixes it.'
    var b = document.createElement('button')
    b.textContent = 'Reload'
    b.style.cssText = 'font:inherit;padding:10px 24px;border-radius:99px;border:1px solid currentColor;background:none;color:inherit;cursor:pointer'
    b.onclick = again
    box.appendChild(p); box.appendChild(b); root.appendChild(box)
  }
  // the app for all communities opens from what it keeps on the device (src/multi/sw.js): a page that can't start is not opened again from
  // there, what is kept goes first (with a connection only) and the network's comes
  function again() {
    var go = function () { location.reload() }
    if (!window.caches || !navigator.onLine) return go()
    caches.keys().then(function (l) { return Promise.all(l.filter(function (k) { return k.indexOf('belfry-app-') === 0 }).map(function (k) { return caches.delete(k) })) }).then(go, go)
    setTimeout(go, 2000)
  }
  function reloadOnce() {
    try {
      var at = Number(sessionStorage.getItem(KEY) || 0)
      if (Date.now() - at < 60000) return fallback()
      sessionStorage.setItem(KEY, String(Date.now()))
    } catch (e) { /* private mode: reload anyway */ }
    again()
  }
  // a script or stylesheet of the app that didn't load (errors don't bubble: listen while capturing)
  window.addEventListener('error', function (e) {
    var t = e.target
    if (t && (t.tagName === 'SCRIPT' || t.tagName === 'LINK') && /\/assets\//.test(t.src || t.href || '')) reloadOnce()
  }, true)
  window.__belfryReloadOnce = reloadOnce
  // nothing started after 12 s: say so
  setTimeout(fallback, 12000)
})()
