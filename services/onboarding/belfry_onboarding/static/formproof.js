// The proof of work of a public form (formguard.py, SRV-141): find a number so that
// SHA-256("<challenge>:<number>") starts with `bits` zero bits, and send both in the form's
// hidden field `pow`. Starts at the first touch of the form, in short slices, so nothing on the
// page waits and nothing is shown. This file is written into the page after the field it fills.
(function () {
  var K = [], H = [];
  for (var n = 2; K.length < 64; n++) {
    var prime = true;
    for (var d = 2; d * d <= n; d++) if (n % d === 0) { prime = false; break; }
    if (!prime) continue;
    if (H.length < 8) H.push((Math.pow(n, 1 / 2) * 4294967296) | 0);
    K.push((Math.pow(n, 1 / 3) * 4294967296) | 0);
  }
  var W = new Int32Array(64);
  // SHA-256 of at most 55 ASCII characters (one block): its first 32 bits
  function first32(text) {
    var i, len = text.length;
    for (i = 0; i < 16; i++) W[i] = 0;
    for (i = 0; i < len; i++) W[i >> 2] |= text.charCodeAt(i) << (24 - (i & 3) * 8);
    W[len >> 2] |= 0x80 << (24 - (len & 3) * 8);
    W[15] = len * 8;
    var a = H[0], b = H[1], c = H[2], d = H[3], e = H[4], f = H[5], g = H[6], h = H[7];
    for (i = 0; i < 64; i++) {
      if (i > 15) {
        var x = W[i - 15], y = W[i - 2];
        W[i] = (W[i - 16] + ((x >>> 7 | x << 25) ^ (x >>> 18 | x << 14) ^ (x >>> 3)) + W[i - 7] +
          ((y >>> 17 | y << 15) ^ (y >>> 19 | y << 13) ^ (y >>> 10))) | 0;
      }
      var t = (h + ((e >>> 6 | e << 26) ^ (e >>> 11 | e << 21) ^ (e >>> 25 | e << 7)) +
        ((e & f) ^ (~e & g)) + K[i] + W[i]) | 0;
      var u = (((a >>> 2 | a << 30) ^ (a >>> 13 | a << 19) ^ (a >>> 22 | a << 10)) +
        ((a & b) ^ (a & c) ^ (b & c))) | 0;
      h = g; g = f; f = e; e = (d + t) | 0; d = c; c = b; b = a; a = (t + u) | 0;
    }
    return (a + H[0]) >>> 0;
  }
  function solve(challenge, bits, done) {
    var nonce = 0;
    (function slice() {
      var until = Date.now() + 25;
      do {
        for (var i = 0; i < 200; i++, nonce++) {
          if (first32(challenge + ':' + nonce) >>> (32 - bits) === 0) return done(challenge + ':' + nonce);
        }
      } while (Date.now() < until);
      setTimeout(slice, 0);
    })();
  }
  if (typeof document === 'undefined') { module.exports = { first32: first32, solve: solve }; return; }

  var field = document.currentScript.previousElementSibling, form = field.form;
  var challenge, bits, life, made, busy = false, waiting = null;
  function take(f) {
    challenge = f.getAttribute('data-challenge'); bits = +f.getAttribute('data-bits');
    life = f.getAttribute('data-life') * 1000 - 60000; made = Date.now();
  }
  take(field);
  field.value = ''; // a browser may fill in the one of an earlier visit
  function ready() { return field.value && Date.now() - made < life; }
  function finish(value) {
    field.value = value; busy = false;
    if (!waiting) return;
    var by = waiting.by; waiting = null;
    if (by) by.removeAttribute('aria-busy');
    if (form.requestSubmit) form.requestSubmit(by || undefined); else form.submit();
  }
  function start() {
    if (busy || ready()) return;
    busy = true; field.value = '';
    if (challenge && Date.now() - made < life) return solve(challenge, bits, finish);
    // too old, or used: the page itself has a new one
    fetch(location.href, { cache: 'no-store', credentials: 'same-origin' }).then(function (r) { return r.text(); })
      .then(function (html) {
        take(new DOMParser().parseFromString(html, 'text/html').querySelector('input[name=pow][data-challenge]'));
        solve(challenge, bits, finish);
      }).catch(function () { made = Date.now(); life = 9e9; finish('-'); }); // the server says what is wrong
  }
  ['focusin', 'pointerdown', 'input'].forEach(function (t) { form.addEventListener(t, start); });
  form.addEventListener('submit', function (e) {
    if (ready()) return;
    e.preventDefault();
    if (waiting) return;
    waiting = { by: e.submitter || null };
    if (waiting.by) waiting.by.setAttribute('aria-busy', 'true');
    start();
  });
  // back to the page after sending: the proof was used
  window.addEventListener('pageshow', function (e) { if (e.persisted) { field.value = ''; challenge = ''; } });
})();
