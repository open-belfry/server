var Ui = Object.defineProperty;
var Ci = (t, e, n) => e in t ? Ui(t, e, { enumerable: !0, configurable: !0, writable: !0, value: n }) : t[e] = n;
var rt = (t, e, n) => Ci(t, typeof e != "symbol" ? e + "" : e, n);
const Ve = typeof globalThis == "object" && "crypto" in globalThis ? globalThis.crypto : void 0;
/*! noble-hashes - MIT License (c) 2022 Paul Miller (paulmillr.com) */
const Tn = (t) => t instanceof Uint8Array, We = (t) => new DataView(t.buffer, t.byteOffset, t.byteLength), ot = (t, e) => t << 32 - e | t >>> e, Mi = new Uint8Array(new Uint32Array([287454020]).buffer)[0] === 68;
if (!Mi)
  throw new Error("Non little-endian hardware is not supported");
const Hi = Array.from({ length: 256 }, (t, e) => e.toString(16).padStart(2, "0"));
function K(t) {
  if (!Tn(t))
    throw new Error("Uint8Array expected");
  let e = "";
  for (let n = 0; n < t.length; n++)
    e += Hi[t[n]];
  return e;
}
function Z(t) {
  if (typeof t != "string")
    throw new Error("hex string expected, got " + typeof t);
  const e = t.length;
  if (e % 2)
    throw new Error("padded hex string expected, got unpadded hex of length " + e);
  const n = new Uint8Array(e / 2);
  for (let r = 0; r < n.length; r++) {
    const o = r * 2, i = t.slice(o, o + 2), s = Number.parseInt(i, 16);
    if (Number.isNaN(s) || s < 0)
      throw new Error("Invalid byte sequence");
    n[r] = s;
  }
  return n;
}
function Pi(t) {
  if (typeof t != "string")
    throw new Error(`utf8ToBytes expected string, got ${typeof t}`);
  return new Uint8Array(new TextEncoder().encode(t));
}
function ie(t) {
  if (typeof t == "string" && (t = Pi(t)), !Tn(t))
    throw new Error(`expected Uint8Array, got ${typeof t}`);
  return t;
}
function Se(...t) {
  const e = new Uint8Array(t.reduce((r, o) => r + o.length, 0));
  let n = 0;
  return t.forEach((r) => {
    if (!Tn(r))
      throw new Error("Uint8Array expected");
    e.set(r, n), n += r.length;
  }), e;
}
let Gr = class {
  // Safe version that clones internal state
  clone() {
    return this._cloneInto();
  }
};
function qr(t) {
  const e = (r) => t().update(ie(r)).digest(), n = t();
  return e.outputLen = n.outputLen, e.blockLen = n.blockLen, e.create = () => t(), e;
}
function _t(t = 32) {
  if (Ve && typeof Ve.getRandomValues == "function")
    return Ve.getRandomValues(new Uint8Array(t));
  throw new Error("crypto.getRandomValues must be defined");
}
function gr(t) {
  if (!Number.isSafeInteger(t) || t < 0)
    throw new Error(`Wrong positive integer: ${t}`);
}
function jr(t, ...e) {
  if (!(t instanceof Uint8Array))
    throw new Error("Expected Uint8Array");
  if (e.length > 0 && !e.includes(t.length))
    throw new Error(`Expected Uint8Array of length ${e}, not of length=${t.length}`);
}
function Gi(t) {
  if (typeof t != "function" || typeof t.create != "function")
    throw new Error("Hash should be wrapped by utils.wrapConstructor");
  gr(t.outputLen), gr(t.blockLen);
}
function ye(t, e = !0) {
  if (t.destroyed)
    throw new Error("Hash instance has been destroyed");
  if (e && t.finished)
    throw new Error("Hash#digest() has already been called");
}
function qi(t, e) {
  jr(t);
  const n = e.outputLen;
  if (t.length < n)
    throw new Error(`digestInto() expects output buffer of length at least ${n}`);
}
const Ze = typeof globalThis == "object" && "crypto" in globalThis ? globalThis.crypto : void 0;
/*! noble-hashes - MIT License (c) 2022 Paul Miller (paulmillr.com) */
const Kr = (t) => t instanceof Uint8Array, Je = (t) => new DataView(t.buffer, t.byteOffset, t.byteLength), it = (t, e) => t << 32 - e | t >>> e, ji = new Uint8Array(new Uint32Array([287454020]).buffer)[0] === 68;
if (!ji)
  throw new Error("Non little-endian hardware is not supported");
function Ki(t) {
  if (typeof t != "string")
    throw new Error(`utf8ToBytes expected string, got ${typeof t}`);
  return new Uint8Array(new TextEncoder().encode(t));
}
function Bn(t) {
  if (typeof t == "string" && (t = Ki(t)), !Kr(t))
    throw new Error(`expected Uint8Array, got ${typeof t}`);
  return t;
}
function Di(...t) {
  const e = new Uint8Array(t.reduce((r, o) => r + o.length, 0));
  let n = 0;
  return t.forEach((r) => {
    if (!Kr(r))
      throw new Error("Uint8Array expected");
    e.set(r, n), n += r.length;
  }), e;
}
class Dr {
  // Safe version that clones internal state
  clone() {
    return this._cloneInto();
  }
}
function zi(t) {
  const e = (r) => t().update(Bn(r)).digest(), n = t();
  return e.outputLen = n.outputLen, e.blockLen = n.blockLen, e.create = () => t(), e;
}
function zr(t = 32) {
  if (Ze && typeof Ze.getRandomValues == "function")
    return Ze.getRandomValues(new Uint8Array(t));
  throw new Error("crypto.getRandomValues must be defined");
}
function Fi(t, e, n, r) {
  if (typeof t.setBigUint64 == "function")
    return t.setBigUint64(e, n, r);
  const o = BigInt(32), i = BigInt(4294967295), s = Number(n >> o & i), c = Number(n & i), a = r ? 4 : 0, f = r ? 0 : 4;
  t.setUint32(e + a, s, r), t.setUint32(e + f, c, r);
}
let Vi = class extends Dr {
  constructor(e, n, r, o) {
    super(), this.blockLen = e, this.outputLen = n, this.padOffset = r, this.isLE = o, this.finished = !1, this.length = 0, this.pos = 0, this.destroyed = !1, this.buffer = new Uint8Array(e), this.view = Je(this.buffer);
  }
  update(e) {
    ye(this);
    const { view: n, buffer: r, blockLen: o } = this;
    e = Bn(e);
    const i = e.length;
    for (let s = 0; s < i; ) {
      const c = Math.min(o - this.pos, i - s);
      if (c === o) {
        const a = Je(e);
        for (; o <= i - s; s += o)
          this.process(a, s);
        continue;
      }
      r.set(e.subarray(s, s + c), this.pos), this.pos += c, s += c, this.pos === o && (this.process(n, 0), this.pos = 0);
    }
    return this.length += e.length, this.roundClean(), this;
  }
  digestInto(e) {
    ye(this), qi(e, this), this.finished = !0;
    const { buffer: n, view: r, blockLen: o, isLE: i } = this;
    let { pos: s } = this;
    n[s++] = 128, this.buffer.subarray(s).fill(0), this.padOffset > o - s && (this.process(r, 0), s = 0);
    for (let u = s; u < o; u++)
      n[u] = 0;
    Fi(r, o - 8, BigInt(this.length * 8), i), this.process(r, 0);
    const c = Je(e), a = this.outputLen;
    if (a % 4)
      throw new Error("_sha2: outputLen should be aligned to 32bit");
    const f = a / 4, l = this.get();
    if (f > l.length)
      throw new Error("_sha2: outputLen bigger than state");
    for (let u = 0; u < f; u++)
      c.setUint32(4 * u, l[u], i);
  }
  digest() {
    const { buffer: e, outputLen: n } = this;
    this.digestInto(e);
    const r = e.slice(0, n);
    return this.destroy(), r;
  }
  _cloneInto(e) {
    e || (e = new this.constructor()), e.set(...this.get());
    const { blockLen: n, buffer: r, length: o, finished: i, destroyed: s, pos: c } = this;
    return e.length = o, e.pos = c, e.finished = i, e.destroyed = s, o % n && e.buffer.set(r), e;
  }
};
const Wi = (t, e, n) => t & e ^ ~t & n, Zi = (t, e, n) => t & e ^ t & n ^ e & n, Ji = /* @__PURE__ */ new Uint32Array([
  1116352408,
  1899447441,
  3049323471,
  3921009573,
  961987163,
  1508970993,
  2453635748,
  2870763221,
  3624381080,
  310598401,
  607225278,
  1426881987,
  1925078388,
  2162078206,
  2614888103,
  3248222580,
  3835390401,
  4022224774,
  264347078,
  604807628,
  770255983,
  1249150122,
  1555081692,
  1996064986,
  2554220882,
  2821834349,
  2952996808,
  3210313671,
  3336571891,
  3584528711,
  113926993,
  338241895,
  666307205,
  773529912,
  1294757372,
  1396182291,
  1695183700,
  1986661051,
  2177026350,
  2456956037,
  2730485921,
  2820302411,
  3259730800,
  3345764771,
  3516065817,
  3600352804,
  4094571909,
  275423344,
  430227734,
  506948616,
  659060556,
  883997877,
  958139571,
  1322822218,
  1537002063,
  1747873779,
  1955562222,
  2024104815,
  2227730452,
  2361852424,
  2428436474,
  2756734187,
  3204031479,
  3329325298
]), xt = /* @__PURE__ */ new Uint32Array([
  1779033703,
  3144134277,
  1013904242,
  2773480762,
  1359893119,
  2600822924,
  528734635,
  1541459225
]), At = /* @__PURE__ */ new Uint32Array(64);
let Yi = class extends Vi {
  constructor() {
    super(64, 32, 8, !1), this.A = xt[0] | 0, this.B = xt[1] | 0, this.C = xt[2] | 0, this.D = xt[3] | 0, this.E = xt[4] | 0, this.F = xt[5] | 0, this.G = xt[6] | 0, this.H = xt[7] | 0;
  }
  get() {
    const { A: e, B: n, C: r, D: o, E: i, F: s, G: c, H: a } = this;
    return [e, n, r, o, i, s, c, a];
  }
  // prettier-ignore
  set(e, n, r, o, i, s, c, a) {
    this.A = e | 0, this.B = n | 0, this.C = r | 0, this.D = o | 0, this.E = i | 0, this.F = s | 0, this.G = c | 0, this.H = a | 0;
  }
  process(e, n) {
    for (let u = 0; u < 16; u++, n += 4)
      At[u] = e.getUint32(n, !1);
    for (let u = 16; u < 64; u++) {
      const y = At[u - 15], h = At[u - 2], g = it(y, 7) ^ it(y, 18) ^ y >>> 3, d = it(h, 17) ^ it(h, 19) ^ h >>> 10;
      At[u] = d + At[u - 7] + g + At[u - 16] | 0;
    }
    let { A: r, B: o, C: i, D: s, E: c, F: a, G: f, H: l } = this;
    for (let u = 0; u < 64; u++) {
      const y = it(c, 6) ^ it(c, 11) ^ it(c, 25), h = l + y + Wi(c, a, f) + Ji[u] + At[u] | 0, d = (it(r, 2) ^ it(r, 13) ^ it(r, 22)) + Zi(r, o, i) | 0;
      l = f, f = a, a = c, c = s + h | 0, s = i, i = o, o = r, r = h + d | 0;
    }
    r = r + this.A | 0, o = o + this.B | 0, i = i + this.C | 0, s = s + this.D | 0, c = c + this.E | 0, a = a + this.F | 0, f = f + this.G | 0, l = l + this.H | 0, this.set(r, o, i, s, c, a, f, l);
  }
  roundClean() {
    At.fill(0);
  }
  destroy() {
    this.set(0, 0, 0, 0, 0, 0, 0, 0), this.buffer.fill(0);
  }
};
const an = /* @__PURE__ */ zi(() => new Yi());
/*! noble-curves - MIT License (c) 2022 Paul Miller (paulmillr.com) */
BigInt(0);
const Xi = BigInt(1), Qi = BigInt(2), _e = (t) => t instanceof Uint8Array, ts = /* @__PURE__ */ Array.from({ length: 256 }, (t, e) => e.toString(16).padStart(2, "0"));
function Wt(t) {
  if (!_e(t))
    throw new Error("Uint8Array expected");
  let e = "";
  for (let n = 0; n < t.length; n++)
    e += ts[t[n]];
  return e;
}
function Ln(t) {
  if (typeof t != "string")
    throw new Error("hex string expected, got " + typeof t);
  return BigInt(t === "" ? "0" : `0x${t}`);
}
function se(t) {
  if (typeof t != "string")
    throw new Error("hex string expected, got " + typeof t);
  const e = t.length;
  if (e % 2)
    throw new Error("padded hex string expected, got unpadded hex of length " + e);
  const n = new Uint8Array(e / 2);
  for (let r = 0; r < n.length; r++) {
    const o = r * 2, i = t.slice(o, o + 2), s = Number.parseInt(i, 16);
    if (Number.isNaN(s) || s < 0)
      throw new Error("Invalid byte sequence");
    n[r] = s;
  }
  return n;
}
function J(t) {
  return Ln(Wt(t));
}
function In(t) {
  if (!_e(t))
    throw new Error("Uint8Array expected");
  return Ln(Wt(Uint8Array.from(t).reverse()));
}
function Lt(t, e) {
  return se(t.toString(16).padStart(e * 2, "0"));
}
function Nn(t, e) {
  return Lt(t, e).reverse();
}
function V(t, e, n) {
  let r;
  if (typeof e == "string")
    try {
      r = se(e);
    } catch (i) {
      throw new Error(`${t} must be valid hex string, got "${e}". Cause: ${i}`);
    }
  else if (_e(e))
    r = Uint8Array.from(e);
  else
    throw new Error(`${t} must be hex string or Uint8Array`);
  const o = r.length;
  if (typeof n == "number" && o !== n)
    throw new Error(`${t} expected ${n} bytes, got ${o}`);
  return r;
}
function Gt(...t) {
  const e = new Uint8Array(t.reduce((r, o) => r + o.length, 0));
  let n = 0;
  return t.forEach((r) => {
    if (!_e(r))
      throw new Error("Uint8Array expected");
    e.set(r, n), n += r.length;
  }), e;
}
const $n = (t) => (Qi << BigInt(t - 1)) - Xi, Ye = (t) => new Uint8Array(t), yr = (t) => Uint8Array.from(t);
function Fr(t, e, n) {
  if (typeof t != "number" || t < 2)
    throw new Error("hashLen must be a number");
  if (typeof e != "number" || e < 2)
    throw new Error("qByteLen must be a number");
  if (typeof n != "function")
    throw new Error("hmacFn must be a function");
  let r = Ye(t), o = Ye(t), i = 0;
  const s = () => {
    r.fill(1), o.fill(0), i = 0;
  }, c = (...u) => n(o, r, ...u), a = (u = Ye()) => {
    o = c(yr([0]), u), r = c(), u.length !== 0 && (o = c(yr([1]), u), r = c());
  }, f = () => {
    if (i++ >= 1e3)
      throw new Error("drbg: tried 1000 values");
    let u = 0;
    const y = [];
    for (; u < e; ) {
      r = c();
      const h = r.slice();
      y.push(h), u += r.length;
    }
    return Gt(...y);
  };
  return (u, y) => {
    s(), a(u);
    let h;
    for (; !(h = y(f())); )
      a();
    return s(), h;
  };
}
const es = {
  bigint: (t) => typeof t == "bigint",
  function: (t) => typeof t == "function",
  boolean: (t) => typeof t == "boolean",
  string: (t) => typeof t == "string",
  stringOrUint8Array: (t) => typeof t == "string" || t instanceof Uint8Array,
  isSafeInteger: (t) => Number.isSafeInteger(t),
  array: (t) => Array.isArray(t),
  field: (t, e) => e.Fp.isValid(t),
  hash: (t) => typeof t == "function" && Number.isSafeInteger(t.outputLen)
};
function le(t, e, n = {}) {
  const r = (o, i, s) => {
    const c = es[i];
    if (typeof c != "function")
      throw new Error(`Invalid validator "${i}", expected function`);
    const a = t[o];
    if (!(s && a === void 0) && !c(a, t))
      throw new Error(`Invalid param ${String(o)}=${a} (${typeof a}), expected ${i}`);
  };
  for (const [o, i] of Object.entries(e))
    r(o, i, !1);
  for (const [o, i] of Object.entries(n))
    r(o, i, !0);
  return t;
}
const ns = /* @__PURE__ */ Object.freeze(/* @__PURE__ */ Object.defineProperty({
  __proto__: null,
  bitMask: $n,
  bytesToHex: Wt,
  bytesToNumberBE: J,
  bytesToNumberLE: In,
  concatBytes: Gt,
  createHmacDrbg: Fr,
  ensureBytes: V,
  hexToBytes: se,
  hexToNumber: Ln,
  numberToBytesBE: Lt,
  numberToBytesLE: Nn,
  validateObject: le
}, Symbol.toStringTag, { value: "Module" }));
/*! noble-curves - MIT License (c) 2022 Paul Miller (paulmillr.com) */
const z = BigInt(0), D = BigInt(1), Ut = BigInt(2), rs = BigInt(3), cn = BigInt(4), wr = BigInt(5), br = BigInt(8);
BigInt(9);
BigInt(16);
function F(t, e) {
  const n = t % e;
  return n >= z ? n : e + n;
}
function os(t, e, n) {
  if (n <= z || e < z)
    throw new Error("Expected power/modulo > 0");
  if (n === D)
    return z;
  let r = D;
  for (; e > z; )
    e & D && (r = r * t % n), t = t * t % n, e >>= D;
  return r;
}
function X(t, e, n) {
  let r = t;
  for (; e-- > z; )
    r *= r, r %= n;
  return r;
}
function fn(t, e) {
  if (t === z || e <= z)
    throw new Error(`invert: expected positive integers, got n=${t} mod=${e}`);
  let n = F(t, e), r = e, o = z, i = D;
  for (; n !== z; ) {
    const c = r / n, a = r % n, f = o - i * c;
    r = n, n = a, o = i, i = f;
  }
  if (r !== D)
    throw new Error("invert: does not exist");
  return F(o, e);
}
function is(t) {
  const e = (t - D) / Ut;
  let n, r, o;
  for (n = t - D, r = 0; n % Ut === z; n /= Ut, r++)
    ;
  for (o = Ut; o < t && os(o, e, t) !== t - D; o++)
    ;
  if (r === 1) {
    const s = (t + D) / cn;
    return function(a, f) {
      const l = a.pow(f, s);
      if (!a.eql(a.sqr(l), f))
        throw new Error("Cannot find square root");
      return l;
    };
  }
  const i = (n + D) / Ut;
  return function(c, a) {
    if (c.pow(a, e) === c.neg(c.ONE))
      throw new Error("Cannot find square root");
    let f = r, l = c.pow(c.mul(c.ONE, o), n), u = c.pow(a, i), y = c.pow(a, n);
    for (; !c.eql(y, c.ONE); ) {
      if (c.eql(y, c.ZERO))
        return c.ZERO;
      let h = 1;
      for (let d = c.sqr(y); h < f && !c.eql(d, c.ONE); h++)
        d = c.sqr(d);
      const g = c.pow(l, D << BigInt(f - h - 1));
      l = c.sqr(g), u = c.mul(u, g), y = c.mul(y, l), f = h;
    }
    return u;
  };
}
function ss(t) {
  if (t % cn === rs) {
    const e = (t + D) / cn;
    return function(r, o) {
      const i = r.pow(o, e);
      if (!r.eql(r.sqr(i), o))
        throw new Error("Cannot find square root");
      return i;
    };
  }
  if (t % br === wr) {
    const e = (t - wr) / br;
    return function(r, o) {
      const i = r.mul(o, Ut), s = r.pow(i, e), c = r.mul(o, s), a = r.mul(r.mul(c, Ut), s), f = r.mul(c, r.sub(a, r.ONE));
      if (!r.eql(r.sqr(f), o))
        throw new Error("Cannot find square root");
      return f;
    };
  }
  return is(t);
}
const as = [
  "create",
  "isValid",
  "is0",
  "neg",
  "inv",
  "sqrt",
  "sqr",
  "eql",
  "add",
  "sub",
  "mul",
  "pow",
  "div",
  "addN",
  "subN",
  "mulN",
  "sqrN"
];
function cs(t) {
  const e = {
    ORDER: "bigint",
    MASK: "bigint",
    BYTES: "isSafeInteger",
    BITS: "isSafeInteger"
  }, n = as.reduce((r, o) => (r[o] = "function", r), e);
  return le(t, n);
}
function fs(t, e, n) {
  if (n < z)
    throw new Error("Expected power > 0");
  if (n === z)
    return t.ONE;
  if (n === D)
    return e;
  let r = t.ONE, o = e;
  for (; n > z; )
    n & D && (r = t.mul(r, o)), o = t.sqr(o), n >>= D;
  return r;
}
function ls(t, e) {
  const n = new Array(e.length), r = e.reduce((i, s, c) => t.is0(s) ? i : (n[c] = i, t.mul(i, s)), t.ONE), o = t.inv(r);
  return e.reduceRight((i, s, c) => t.is0(s) ? i : (n[c] = t.mul(i, n[c]), t.mul(i, s)), o), n;
}
function Vr(t, e) {
  const n = e !== void 0 ? e : t.toString(2).length, r = Math.ceil(n / 8);
  return { nBitLength: n, nByteLength: r };
}
function us(t, e, n = !1, r = {}) {
  if (t <= z)
    throw new Error(`Expected Field ORDER > 0, got ${t}`);
  const { nBitLength: o, nByteLength: i } = Vr(t, e);
  if (i > 2048)
    throw new Error("Field lengths over 2048 bytes are not supported");
  const s = ss(t), c = Object.freeze({
    ORDER: t,
    BITS: o,
    BYTES: i,
    MASK: $n(o),
    ZERO: z,
    ONE: D,
    create: (a) => F(a, t),
    isValid: (a) => {
      if (typeof a != "bigint")
        throw new Error(`Invalid field element: expected bigint, got ${typeof a}`);
      return z <= a && a < t;
    },
    is0: (a) => a === z,
    isOdd: (a) => (a & D) === D,
    neg: (a) => F(-a, t),
    eql: (a, f) => a === f,
    sqr: (a) => F(a * a, t),
    add: (a, f) => F(a + f, t),
    sub: (a, f) => F(a - f, t),
    mul: (a, f) => F(a * f, t),
    pow: (a, f) => fs(c, a, f),
    div: (a, f) => F(a * fn(f, t), t),
    // Same as above, but doesn't normalize
    sqrN: (a) => a * a,
    addN: (a, f) => a + f,
    subN: (a, f) => a - f,
    mulN: (a, f) => a * f,
    inv: (a) => fn(a, t),
    sqrt: r.sqrt || ((a) => s(c, a)),
    invertBatch: (a) => ls(c, a),
    // TODO: do we really need constant cmov?
    // We don't have const-time bigints anyway, so probably will be not very useful
    cmov: (a, f, l) => l ? f : a,
    toBytes: (a) => n ? Nn(a, i) : Lt(a, i),
    fromBytes: (a) => {
      if (a.length !== i)
        throw new Error(`Fp.fromBytes: expected ${i}, got ${a.length}`);
      return n ? In(a) : J(a);
    }
  });
  return Object.freeze(c);
}
function Wr(t) {
  if (typeof t != "bigint")
    throw new Error("field order must be bigint");
  const e = t.toString(2).length;
  return Math.ceil(e / 8);
}
function Zr(t) {
  const e = Wr(t);
  return e + Math.ceil(e / 2);
}
function ds(t, e, n = !1) {
  const r = t.length, o = Wr(e), i = Zr(e);
  if (r < 16 || r < i || r > 1024)
    throw new Error(`expected ${i}-1024 bytes of input, got ${r}`);
  const s = n ? J(t) : In(t), c = F(s, e - D) + D;
  return n ? Nn(c, o) : Lt(c, o);
}
/*! noble-curves - MIT License (c) 2022 Paul Miller (paulmillr.com) */
const hs = BigInt(0), Xe = BigInt(1);
function ps(t, e) {
  const n = (o, i) => {
    const s = i.negate();
    return o ? s : i;
  }, r = (o) => {
    const i = Math.ceil(e / o) + 1, s = 2 ** (o - 1);
    return { windows: i, windowSize: s };
  };
  return {
    constTimeNegate: n,
    // non-const time multiplication ladder
    unsafeLadder(o, i) {
      let s = t.ZERO, c = o;
      for (; i > hs; )
        i & Xe && (s = s.add(c)), c = c.double(), i >>= Xe;
      return s;
    },
    /**
     * Creates a wNAF precomputation window. Used for caching.
     * Default window size is set by `utils.precompute()` and is equal to 8.
     * Number of precomputed points depends on the curve size:
     * 2^(𝑊−1) * (Math.ceil(𝑛 / 𝑊) + 1), where:
     * - 𝑊 is the window size
     * - 𝑛 is the bitlength of the curve order.
     * For a 256-bit curve and window size 8, the number of precomputed points is 128 * 33 = 4224.
     * @returns precomputed point tables flattened to a single array
     */
    precomputeWindow(o, i) {
      const { windows: s, windowSize: c } = r(i), a = [];
      let f = o, l = f;
      for (let u = 0; u < s; u++) {
        l = f, a.push(l);
        for (let y = 1; y < c; y++)
          l = l.add(f), a.push(l);
        f = l.double();
      }
      return a;
    },
    /**
     * Implements ec multiplication using precomputed tables and w-ary non-adjacent form.
     * @param W window size
     * @param precomputes precomputed tables
     * @param n scalar (we don't check here, but should be less than curve order)
     * @returns real and fake (for const-time) points
     */
    wNAF(o, i, s) {
      const { windows: c, windowSize: a } = r(o);
      let f = t.ZERO, l = t.BASE;
      const u = BigInt(2 ** o - 1), y = 2 ** o, h = BigInt(o);
      for (let g = 0; g < c; g++) {
        const d = g * a;
        let p = Number(s & u);
        s >>= h, p > a && (p -= y, s += Xe);
        const w = d, v = d + Math.abs(p) - 1, S = g % 2 !== 0, L = p < 0;
        p === 0 ? l = l.add(n(S, i[w])) : f = f.add(n(L, i[v]));
      }
      return { p: f, f: l };
    },
    wNAFCached(o, i, s, c) {
      const a = o._WINDOW_SIZE || 1;
      let f = i.get(o);
      return f || (f = this.precomputeWindow(o, a), a !== 1 && i.set(o, c(f))), this.wNAF(a, f, s);
    }
  };
}
function Jr(t) {
  return cs(t.Fp), le(t, {
    n: "bigint",
    h: "bigint",
    Gx: "field",
    Gy: "field"
  }, {
    nBitLength: "isSafeInteger",
    nByteLength: "isSafeInteger"
  }), Object.freeze({
    ...Vr(t.n, t.nBitLength),
    ...t,
    p: t.Fp.ORDER
  });
}
/*! noble-curves - MIT License (c) 2022 Paul Miller (paulmillr.com) */
function gs(t) {
  const e = Jr(t);
  le(e, {
    a: "field",
    b: "field"
  }, {
    allowedPrivateKeyLengths: "array",
    wrapPrivateKey: "boolean",
    isTorsionFree: "function",
    clearCofactor: "function",
    allowInfinityPoint: "boolean",
    fromBytes: "function",
    toBytes: "function"
  });
  const { endo: n, Fp: r, a: o } = e;
  if (n) {
    if (!r.eql(o, r.ZERO))
      throw new Error("Endomorphism can only be defined for Koblitz curves that have a=0");
    if (typeof n != "object" || typeof n.beta != "bigint" || typeof n.splitScalar != "function")
      throw new Error("Expected endomorphism with beta: bigint and splitScalar: function");
  }
  return Object.freeze({ ...e });
}
const { bytesToNumberBE: ys, hexToBytes: ws } = ns, Ct = {
  // asn.1 DER encoding utils
  Err: class extends Error {
    constructor(e = "") {
      super(e);
    }
  },
  _parseInt(t) {
    const { Err: e } = Ct;
    if (t.length < 2 || t[0] !== 2)
      throw new e("Invalid signature integer tag");
    const n = t[1], r = t.subarray(2, n + 2);
    if (!n || r.length !== n)
      throw new e("Invalid signature integer: wrong length");
    if (r[0] & 128)
      throw new e("Invalid signature integer: negative");
    if (r[0] === 0 && !(r[1] & 128))
      throw new e("Invalid signature integer: unnecessary leading zero");
    return { d: ys(r), l: t.subarray(n + 2) };
  },
  toSig(t) {
    const { Err: e } = Ct, n = typeof t == "string" ? ws(t) : t;
    if (!(n instanceof Uint8Array))
      throw new Error("ui8a expected");
    let r = n.length;
    if (r < 2 || n[0] != 48)
      throw new e("Invalid signature tag");
    if (n[1] !== r - 2)
      throw new e("Invalid signature: incorrect length");
    const { d: o, l: i } = Ct._parseInt(n.subarray(2)), { d: s, l: c } = Ct._parseInt(i);
    if (c.length)
      throw new e("Invalid signature: left bytes after parsing");
    return { r: o, s };
  },
  hexFromSig(t) {
    const e = (f) => Number.parseInt(f[0], 16) & 8 ? "00" + f : f, n = (f) => {
      const l = f.toString(16);
      return l.length & 1 ? `0${l}` : l;
    }, r = e(n(t.s)), o = e(n(t.r)), i = r.length / 2, s = o.length / 2, c = n(i), a = n(s);
    return `30${n(s + i + 4)}02${a}${o}02${c}${r}`;
  }
}, ut = BigInt(0), Q = BigInt(1);
BigInt(2);
const mr = BigInt(3);
BigInt(4);
function bs(t) {
  const e = gs(t), { Fp: n } = e, r = e.toBytes || ((g, d, p) => {
    const w = d.toAffine();
    return Gt(Uint8Array.from([4]), n.toBytes(w.x), n.toBytes(w.y));
  }), o = e.fromBytes || ((g) => {
    const d = g.subarray(1), p = n.fromBytes(d.subarray(0, n.BYTES)), w = n.fromBytes(d.subarray(n.BYTES, 2 * n.BYTES));
    return { x: p, y: w };
  });
  function i(g) {
    const { a: d, b: p } = e, w = n.sqr(g), v = n.mul(w, g);
    return n.add(n.add(v, n.mul(g, d)), p);
  }
  if (!n.eql(n.sqr(e.Gy), i(e.Gx)))
    throw new Error("bad generator point: equation left != right");
  function s(g) {
    return typeof g == "bigint" && ut < g && g < e.n;
  }
  function c(g) {
    if (!s(g))
      throw new Error("Expected valid bigint: 0 < bigint < curve.n");
  }
  function a(g) {
    const { allowedPrivateKeyLengths: d, nByteLength: p, wrapPrivateKey: w, n: v } = e;
    if (d && typeof g != "bigint") {
      if (g instanceof Uint8Array && (g = Wt(g)), typeof g != "string" || !d.includes(g.length))
        throw new Error("Invalid key");
      g = g.padStart(p * 2, "0");
    }
    let S;
    try {
      S = typeof g == "bigint" ? g : J(V("private key", g, p));
    } catch {
      throw new Error(`private key must be ${p} bytes, hex or bigint, not ${typeof g}`);
    }
    return w && (S = F(S, v)), c(S), S;
  }
  const f = /* @__PURE__ */ new Map();
  function l(g) {
    if (!(g instanceof u))
      throw new Error("ProjectivePoint expected");
  }
  class u {
    constructor(d, p, w) {
      if (this.px = d, this.py = p, this.pz = w, d == null || !n.isValid(d))
        throw new Error("x required");
      if (p == null || !n.isValid(p))
        throw new Error("y required");
      if (w == null || !n.isValid(w))
        throw new Error("z required");
    }
    // Does not validate if the point is on-curve.
    // Use fromHex instead, or call assertValidity() later.
    static fromAffine(d) {
      const { x: p, y: w } = d || {};
      if (!d || !n.isValid(p) || !n.isValid(w))
        throw new Error("invalid affine point");
      if (d instanceof u)
        throw new Error("projective point not allowed");
      const v = (S) => n.eql(S, n.ZERO);
      return v(p) && v(w) ? u.ZERO : new u(p, w, n.ONE);
    }
    get x() {
      return this.toAffine().x;
    }
    get y() {
      return this.toAffine().y;
    }
    /**
     * Takes a bunch of Projective Points but executes only one
     * inversion on all of them. Inversion is very slow operation,
     * so this improves performance massively.
     * Optimization: converts a list of projective points to a list of identical points with Z=1.
     */
    static normalizeZ(d) {
      const p = n.invertBatch(d.map((w) => w.pz));
      return d.map((w, v) => w.toAffine(p[v])).map(u.fromAffine);
    }
    /**
     * Converts hash string or Uint8Array to Point.
     * @param hex short/long ECDSA hex
     */
    static fromHex(d) {
      const p = u.fromAffine(o(V("pointHex", d)));
      return p.assertValidity(), p;
    }
    // Multiplies generator point by privateKey.
    static fromPrivateKey(d) {
      return u.BASE.multiply(a(d));
    }
    // "Private method", don't use it directly
    _setWindowSize(d) {
      this._WINDOW_SIZE = d, f.delete(this);
    }
    // A point on curve is valid if it conforms to equation.
    assertValidity() {
      if (this.is0()) {
        if (e.allowInfinityPoint && !n.is0(this.py))
          return;
        throw new Error("bad point: ZERO");
      }
      const { x: d, y: p } = this.toAffine();
      if (!n.isValid(d) || !n.isValid(p))
        throw new Error("bad point: x or y not FE");
      const w = n.sqr(p), v = i(d);
      if (!n.eql(w, v))
        throw new Error("bad point: equation left != right");
      if (!this.isTorsionFree())
        throw new Error("bad point: not in prime-order subgroup");
    }
    hasEvenY() {
      const { y: d } = this.toAffine();
      if (n.isOdd)
        return !n.isOdd(d);
      throw new Error("Field doesn't support isOdd");
    }
    /**
     * Compare one point to another.
     */
    equals(d) {
      l(d);
      const { px: p, py: w, pz: v } = this, { px: S, py: L, pz: _ } = d, E = n.eql(n.mul(p, _), n.mul(S, v)), x = n.eql(n.mul(w, _), n.mul(L, v));
      return E && x;
    }
    /**
     * Flips point to one corresponding to (x, -y) in Affine coordinates.
     */
    negate() {
      return new u(this.px, n.neg(this.py), this.pz);
    }
    // Renes-Costello-Batina exception-free doubling formula.
    // There is 30% faster Jacobian formula, but it is not complete.
    // https://eprint.iacr.org/2015/1060, algorithm 3
    // Cost: 8M + 3S + 3*a + 2*b3 + 15add.
    double() {
      const { a: d, b: p } = e, w = n.mul(p, mr), { px: v, py: S, pz: L } = this;
      let _ = n.ZERO, E = n.ZERO, x = n.ZERO, A = n.mul(v, v), H = n.mul(S, S), N = n.mul(L, L), T = n.mul(v, S);
      return T = n.add(T, T), x = n.mul(v, L), x = n.add(x, x), _ = n.mul(d, x), E = n.mul(w, N), E = n.add(_, E), _ = n.sub(H, E), E = n.add(H, E), E = n.mul(_, E), _ = n.mul(T, _), x = n.mul(w, x), N = n.mul(d, N), T = n.sub(A, N), T = n.mul(d, T), T = n.add(T, x), x = n.add(A, A), A = n.add(x, A), A = n.add(A, N), A = n.mul(A, T), E = n.add(E, A), N = n.mul(S, L), N = n.add(N, N), A = n.mul(N, T), _ = n.sub(_, A), x = n.mul(N, H), x = n.add(x, x), x = n.add(x, x), new u(_, E, x);
    }
    // Renes-Costello-Batina exception-free addition formula.
    // There is 30% faster Jacobian formula, but it is not complete.
    // https://eprint.iacr.org/2015/1060, algorithm 1
    // Cost: 12M + 0S + 3*a + 3*b3 + 23add.
    add(d) {
      l(d);
      const { px: p, py: w, pz: v } = this, { px: S, py: L, pz: _ } = d;
      let E = n.ZERO, x = n.ZERO, A = n.ZERO;
      const H = e.a, N = n.mul(e.b, mr);
      let T = n.mul(p, S), U = n.mul(w, L), C = n.mul(v, _), P = n.add(p, w), b = n.add(S, L);
      P = n.mul(P, b), b = n.add(T, U), P = n.sub(P, b), b = n.add(p, v);
      let m = n.add(S, _);
      return b = n.mul(b, m), m = n.add(T, C), b = n.sub(b, m), m = n.add(w, v), E = n.add(L, _), m = n.mul(m, E), E = n.add(U, C), m = n.sub(m, E), A = n.mul(H, b), E = n.mul(N, C), A = n.add(E, A), E = n.sub(U, A), A = n.add(U, A), x = n.mul(E, A), U = n.add(T, T), U = n.add(U, T), C = n.mul(H, C), b = n.mul(N, b), U = n.add(U, C), C = n.sub(T, C), C = n.mul(H, C), b = n.add(b, C), T = n.mul(U, b), x = n.add(x, T), T = n.mul(m, b), E = n.mul(P, E), E = n.sub(E, T), T = n.mul(P, U), A = n.mul(m, A), A = n.add(A, T), new u(E, x, A);
    }
    subtract(d) {
      return this.add(d.negate());
    }
    is0() {
      return this.equals(u.ZERO);
    }
    wNAF(d) {
      return h.wNAFCached(this, f, d, (p) => {
        const w = n.invertBatch(p.map((v) => v.pz));
        return p.map((v, S) => v.toAffine(w[S])).map(u.fromAffine);
      });
    }
    /**
     * Non-constant-time multiplication. Uses double-and-add algorithm.
     * It's faster, but should only be used when you don't care about
     * an exposed private key e.g. sig verification, which works over *public* keys.
     */
    multiplyUnsafe(d) {
      const p = u.ZERO;
      if (d === ut)
        return p;
      if (c(d), d === Q)
        return this;
      const { endo: w } = e;
      if (!w)
        return h.unsafeLadder(this, d);
      let { k1neg: v, k1: S, k2neg: L, k2: _ } = w.splitScalar(d), E = p, x = p, A = this;
      for (; S > ut || _ > ut; )
        S & Q && (E = E.add(A)), _ & Q && (x = x.add(A)), A = A.double(), S >>= Q, _ >>= Q;
      return v && (E = E.negate()), L && (x = x.negate()), x = new u(n.mul(x.px, w.beta), x.py, x.pz), E.add(x);
    }
    /**
     * Constant time multiplication.
     * Uses wNAF method. Windowed method may be 10% faster,
     * but takes 2x longer to generate and consumes 2x memory.
     * Uses precomputes when available.
     * Uses endomorphism for Koblitz curves.
     * @param scalar by which the point would be multiplied
     * @returns New point
     */
    multiply(d) {
      c(d);
      let p = d, w, v;
      const { endo: S } = e;
      if (S) {
        const { k1neg: L, k1: _, k2neg: E, k2: x } = S.splitScalar(p);
        let { p: A, f: H } = this.wNAF(_), { p: N, f: T } = this.wNAF(x);
        A = h.constTimeNegate(L, A), N = h.constTimeNegate(E, N), N = new u(n.mul(N.px, S.beta), N.py, N.pz), w = A.add(N), v = H.add(T);
      } else {
        const { p: L, f: _ } = this.wNAF(p);
        w = L, v = _;
      }
      return u.normalizeZ([w, v])[0];
    }
    /**
     * Efficiently calculate `aP + bQ`. Unsafe, can expose private key, if used incorrectly.
     * Not using Strauss-Shamir trick: precomputation tables are faster.
     * The trick could be useful if both P and Q are not G (not in our case).
     * @returns non-zero affine point
     */
    multiplyAndAddUnsafe(d, p, w) {
      const v = u.BASE, S = (_, E) => E === ut || E === Q || !_.equals(v) ? _.multiplyUnsafe(E) : _.multiply(E), L = S(this, p).add(S(d, w));
      return L.is0() ? void 0 : L;
    }
    // Converts Projective point to affine (x, y) coordinates.
    // Can accept precomputed Z^-1 - for example, from invertBatch.
    // (x, y, z) ∋ (x=x/z, y=y/z)
    toAffine(d) {
      const { px: p, py: w, pz: v } = this, S = this.is0();
      d == null && (d = S ? n.ONE : n.inv(v));
      const L = n.mul(p, d), _ = n.mul(w, d), E = n.mul(v, d);
      if (S)
        return { x: n.ZERO, y: n.ZERO };
      if (!n.eql(E, n.ONE))
        throw new Error("invZ was invalid");
      return { x: L, y: _ };
    }
    isTorsionFree() {
      const { h: d, isTorsionFree: p } = e;
      if (d === Q)
        return !0;
      if (p)
        return p(u, this);
      throw new Error("isTorsionFree() has not been declared for the elliptic curve");
    }
    clearCofactor() {
      const { h: d, clearCofactor: p } = e;
      return d === Q ? this : p ? p(u, this) : this.multiplyUnsafe(e.h);
    }
    toRawBytes(d = !0) {
      return this.assertValidity(), r(u, this, d);
    }
    toHex(d = !0) {
      return Wt(this.toRawBytes(d));
    }
  }
  u.BASE = new u(e.Gx, e.Gy, n.ONE), u.ZERO = new u(n.ZERO, n.ONE, n.ZERO);
  const y = e.nBitLength, h = ps(u, e.endo ? Math.ceil(y / 2) : y);
  return {
    CURVE: e,
    ProjectivePoint: u,
    normPrivateKeyToScalar: a,
    weierstrassEquation: i,
    isWithinCurveOrder: s
  };
}
function ms(t) {
  const e = Jr(t);
  return le(e, {
    hash: "hash",
    hmac: "function",
    randomBytes: "function"
  }, {
    bits2int: "function",
    bits2int_modN: "function",
    lowS: "boolean"
  }), Object.freeze({ lowS: !0, ...e });
}
function vs(t) {
  const e = ms(t), { Fp: n, n: r } = e, o = n.BYTES + 1, i = 2 * n.BYTES + 1;
  function s(b) {
    return ut < b && b < n.ORDER;
  }
  function c(b) {
    return F(b, r);
  }
  function a(b) {
    return fn(b, r);
  }
  const { ProjectivePoint: f, normPrivateKeyToScalar: l, weierstrassEquation: u, isWithinCurveOrder: y } = bs({
    ...e,
    toBytes(b, m, k) {
      const I = m.toAffine(), B = n.toBytes(I.x), $ = Gt;
      return k ? $(Uint8Array.from([m.hasEvenY() ? 2 : 3]), B) : $(Uint8Array.from([4]), B, n.toBytes(I.y));
    },
    fromBytes(b) {
      const m = b.length, k = b[0], I = b.subarray(1);
      if (m === o && (k === 2 || k === 3)) {
        const B = J(I);
        if (!s(B))
          throw new Error("Point is not on curve");
        const $ = u(B);
        let M = n.sqrt($);
        const R = (M & Q) === Q;
        return (k & 1) === 1 !== R && (M = n.neg(M)), { x: B, y: M };
      } else if (m === i && k === 4) {
        const B = n.fromBytes(I.subarray(0, n.BYTES)), $ = n.fromBytes(I.subarray(n.BYTES, 2 * n.BYTES));
        return { x: B, y: $ };
      } else
        throw new Error(`Point of length ${m} was invalid. Expected ${o} compressed bytes or ${i} uncompressed bytes`);
    }
  }), h = (b) => Wt(Lt(b, e.nByteLength));
  function g(b) {
    const m = r >> Q;
    return b > m;
  }
  function d(b) {
    return g(b) ? c(-b) : b;
  }
  const p = (b, m, k) => J(b.slice(m, k));
  class w {
    constructor(m, k, I) {
      this.r = m, this.s = k, this.recovery = I, this.assertValidity();
    }
    // pair (bytes of r, bytes of s)
    static fromCompact(m) {
      const k = e.nByteLength;
      return m = V("compactSignature", m, k * 2), new w(p(m, 0, k), p(m, k, 2 * k));
    }
    // DER encoded ECDSA signature
    // https://bitcoin.stackexchange.com/questions/57644/what-are-the-parts-of-a-bitcoin-transaction-input-script
    static fromDER(m) {
      const { r: k, s: I } = Ct.toSig(V("DER", m));
      return new w(k, I);
    }
    assertValidity() {
      if (!y(this.r))
        throw new Error("r must be 0 < r < CURVE.n");
      if (!y(this.s))
        throw new Error("s must be 0 < s < CURVE.n");
    }
    addRecoveryBit(m) {
      return new w(this.r, this.s, m);
    }
    recoverPublicKey(m) {
      const { r: k, s: I, recovery: B } = this, $ = x(V("msgHash", m));
      if (B == null || ![0, 1, 2, 3].includes(B))
        throw new Error("recovery id invalid");
      const M = B === 2 || B === 3 ? k + e.n : k;
      if (M >= n.ORDER)
        throw new Error("recovery id 2 or 3 invalid");
      const R = B & 1 ? "03" : "02", tt = f.fromHex(R + h(M)), vt = a(M), qt = c(-$ * vt), te = c(I * vt), Et = f.BASE.multiplyAndAddUnsafe(tt, qt, te);
      if (!Et)
        throw new Error("point at infinify");
      return Et.assertValidity(), Et;
    }
    // Signatures should be low-s, to prevent malleability.
    hasHighS() {
      return g(this.s);
    }
    normalizeS() {
      return this.hasHighS() ? new w(this.r, c(-this.s), this.recovery) : this;
    }
    // DER-encoded
    toDERRawBytes() {
      return se(this.toDERHex());
    }
    toDERHex() {
      return Ct.hexFromSig({ r: this.r, s: this.s });
    }
    // padded bytes of r, then padded bytes of s
    toCompactRawBytes() {
      return se(this.toCompactHex());
    }
    toCompactHex() {
      return h(this.r) + h(this.s);
    }
  }
  const v = {
    isValidPrivateKey(b) {
      try {
        return l(b), !0;
      } catch {
        return !1;
      }
    },
    normPrivateKeyToScalar: l,
    /**
     * Produces cryptographically secure private key from random of size
     * (groupLen + ceil(groupLen / 2)) with modulo bias being negligible.
     */
    randomPrivateKey: () => {
      const b = Zr(e.n);
      return ds(e.randomBytes(b), e.n);
    },
    /**
     * Creates precompute table for an arbitrary EC point. Makes point "cached".
     * Allows to massively speed-up `point.multiply(scalar)`.
     * @returns cached point
     * @example
     * const fast = utils.precompute(8, ProjectivePoint.fromHex(someonesPubKey));
     * fast.multiply(privKey); // much faster ECDH now
     */
    precompute(b = 8, m = f.BASE) {
      return m._setWindowSize(b), m.multiply(BigInt(3)), m;
    }
  };
  function S(b, m = !0) {
    return f.fromPrivateKey(b).toRawBytes(m);
  }
  function L(b) {
    const m = b instanceof Uint8Array, k = typeof b == "string", I = (m || k) && b.length;
    return m ? I === o || I === i : k ? I === 2 * o || I === 2 * i : b instanceof f;
  }
  function _(b, m, k = !0) {
    if (L(b))
      throw new Error("first arg must be private key");
    if (!L(m))
      throw new Error("second arg must be public key");
    return f.fromHex(m).multiply(l(b)).toRawBytes(k);
  }
  const E = e.bits2int || function(b) {
    const m = J(b), k = b.length * 8 - e.nBitLength;
    return k > 0 ? m >> BigInt(k) : m;
  }, x = e.bits2int_modN || function(b) {
    return c(E(b));
  }, A = $n(e.nBitLength);
  function H(b) {
    if (typeof b != "bigint")
      throw new Error("bigint expected");
    if (!(ut <= b && b < A))
      throw new Error(`bigint expected < 2^${e.nBitLength}`);
    return Lt(b, e.nByteLength);
  }
  function N(b, m, k = T) {
    if (["recovered", "canonical"].some((Ot) => Ot in k))
      throw new Error("sign() legacy options not supported");
    const { hash: I, randomBytes: B } = e;
    let { lowS: $, prehash: M, extraEntropy: R } = k;
    $ == null && ($ = !0), b = V("msgHash", b), M && (b = V("prehashed msgHash", I(b)));
    const tt = x(b), vt = l(m), qt = [H(vt), H(tt)];
    if (R != null) {
      const Ot = R === !0 ? B(n.BYTES) : R;
      qt.push(V("extraEntropy", Ot));
    }
    const te = Gt(...qt), Et = tt;
    function Fe(Ot) {
      const jt = E(Ot);
      if (!y(jt))
        return;
      const dr = a(jt), nt = f.BASE.multiply(jt).toAffine(), Kt = c(nt.x);
      if (Kt === ut)
        return;
      const ue = c(dr * c(Et + Kt * vt));
      if (ue === ut)
        return;
      let hr = (nt.x === Kt ? 0 : 2) | Number(nt.y & Q), pr = ue;
      return $ && g(ue) && (pr = d(ue), hr ^= 1), new w(Kt, pr, hr);
    }
    return { seed: te, k2sig: Fe };
  }
  const T = { lowS: e.lowS, prehash: !1 }, U = { lowS: e.lowS, prehash: !1 };
  function C(b, m, k = T) {
    const { seed: I, k2sig: B } = N(b, m, k), $ = e;
    return Fr($.hash.outputLen, $.nByteLength, $.hmac)(I, B);
  }
  f.BASE._setWindowSize(8);
  function P(b, m, k, I = U) {
    const B = b;
    if (m = V("msgHash", m), k = V("publicKey", k), "strict" in I)
      throw new Error("options.strict was renamed to lowS");
    const { lowS: $, prehash: M } = I;
    let R, tt;
    try {
      if (typeof B == "string" || B instanceof Uint8Array)
        try {
          R = w.fromDER(B);
        } catch (nt) {
          if (!(nt instanceof Ct.Err))
            throw nt;
          R = w.fromCompact(B);
        }
      else if (typeof B == "object" && typeof B.r == "bigint" && typeof B.s == "bigint") {
        const { r: nt, s: Kt } = B;
        R = new w(nt, Kt);
      } else
        throw new Error("PARSE");
      tt = f.fromHex(k);
    } catch (nt) {
      if (nt.message === "PARSE")
        throw new Error("signature must be Signature instance, Uint8Array or hex string");
      return !1;
    }
    if ($ && R.hasHighS())
      return !1;
    M && (m = e.hash(m));
    const { r: vt, s: qt } = R, te = x(m), Et = a(qt), Fe = c(te * Et), Ot = c(vt * Et), jt = f.BASE.multiplyAndAddUnsafe(tt, Fe, Ot)?.toAffine();
    return jt ? c(jt.x) === vt : !1;
  }
  return {
    CURVE: e,
    getPublicKey: S,
    getSharedSecret: _,
    sign: C,
    verify: P,
    ProjectivePoint: f,
    Signature: w,
    utils: v
  };
}
let Yr = class extends Dr {
  constructor(e, n) {
    super(), this.finished = !1, this.destroyed = !1, Gi(e);
    const r = Bn(n);
    if (this.iHash = e.create(), typeof this.iHash.update != "function")
      throw new Error("Expected instance of class which extends utils.Hash");
    this.blockLen = this.iHash.blockLen, this.outputLen = this.iHash.outputLen;
    const o = this.blockLen, i = new Uint8Array(o);
    i.set(r.length > o ? e.create().update(r).digest() : r);
    for (let s = 0; s < i.length; s++)
      i[s] ^= 54;
    this.iHash.update(i), this.oHash = e.create();
    for (let s = 0; s < i.length; s++)
      i[s] ^= 106;
    this.oHash.update(i), i.fill(0);
  }
  update(e) {
    return ye(this), this.iHash.update(e), this;
  }
  digestInto(e) {
    ye(this), jr(e, this.outputLen), this.finished = !0, this.iHash.digestInto(e), this.oHash.update(e), this.oHash.digestInto(e), this.destroy();
  }
  digest() {
    const e = new Uint8Array(this.oHash.outputLen);
    return this.digestInto(e), e;
  }
  _cloneInto(e) {
    e || (e = Object.create(Object.getPrototypeOf(this), {}));
    const { oHash: n, iHash: r, finished: o, destroyed: i, blockLen: s, outputLen: c } = this;
    return e = e, e.finished = o, e.destroyed = i, e.blockLen = s, e.outputLen = c, e.oHash = n._cloneInto(e.oHash), e.iHash = r._cloneInto(e.iHash), e;
  }
  destroy() {
    this.destroyed = !0, this.oHash.destroy(), this.iHash.destroy();
  }
};
const Xr = (t, e, n) => new Yr(t, e).update(n).digest();
Xr.create = (t, e) => new Yr(t, e);
/*! noble-curves - MIT License (c) 2022 Paul Miller (paulmillr.com) */
function Es(t) {
  return {
    hash: t,
    hmac: (e, ...n) => Xr(t, e, Di(...n)),
    randomBytes: zr
  };
}
function xs(t, e) {
  const n = (r) => vs({ ...t, ...Es(r) });
  return Object.freeze({ ...n(e), create: n });
}
/*! noble-curves - MIT License (c) 2022 Paul Miller (paulmillr.com) */
const Te = BigInt("0xfffffffffffffffffffffffffffffffffffffffffffffffffffffffefffffc2f"), we = BigInt("0xfffffffffffffffffffffffffffffffebaaedce6af48a03bbfd25e8cd0364141"), Qr = BigInt(1), be = BigInt(2), vr = (t, e) => (t + e / be) / e;
function to(t) {
  const e = Te, n = BigInt(3), r = BigInt(6), o = BigInt(11), i = BigInt(22), s = BigInt(23), c = BigInt(44), a = BigInt(88), f = t * t * t % e, l = f * f * t % e, u = X(l, n, e) * l % e, y = X(u, n, e) * l % e, h = X(y, be, e) * f % e, g = X(h, o, e) * h % e, d = X(g, i, e) * g % e, p = X(d, c, e) * d % e, w = X(p, a, e) * p % e, v = X(w, c, e) * d % e, S = X(v, n, e) * l % e, L = X(S, s, e) * g % e, _ = X(L, r, e) * f % e, E = X(_, be, e);
  if (!ln.eql(ln.sqr(E), t))
    throw new Error("Cannot find square root");
  return E;
}
const ln = us(Te, void 0, void 0, { sqrt: to }), Jt = xs({
  a: BigInt(0),
  b: BigInt(7),
  Fp: ln,
  n: we,
  // Base point (x, y) aka generator point
  Gx: BigInt("55066263022277343669578718895168534326250603453777594175500187360389116729240"),
  Gy: BigInt("32670510020758816978083085130507043184471273380659243275938904335757337482424"),
  h: BigInt(1),
  lowS: !0,
  /**
   * secp256k1 belongs to Koblitz curves: it has efficiently computable endomorphism.
   * Endomorphism uses 2x less RAM, speeds up precomputation by 2x and ECDH / key recovery by 20%.
   * For precomputed wNAF it trades off 1/2 init time & 1/3 ram for 20% perf hit.
   * Explanation: https://gist.github.com/paulmillr/eb670806793e84df628a7c434a873066
   */
  endo: {
    beta: BigInt("0x7ae96a2b657c07106e64479eac3434e99cf0497512f58995c1396c28719501ee"),
    splitScalar: (t) => {
      const e = we, n = BigInt("0x3086d221a7d46bcde86c90e49284eb15"), r = -Qr * BigInt("0xe4437ed6010e88286f547fa90abfe4c3"), o = BigInt("0x114ca50f7a8e2f3f657c1108d9d44cfd8"), i = n, s = BigInt("0x100000000000000000000000000000000"), c = vr(i * t, e), a = vr(-r * t, e);
      let f = F(t - c * n - a * o, e), l = F(-c * r - a * i, e);
      const u = f > s, y = l > s;
      if (u && (f = e - f), y && (l = e - l), f > s || l > s)
        throw new Error("splitScalar: Endomorphism failed, k=" + t);
      return { k1neg: u, k1: f, k2neg: y, k2: l };
    }
  }
}, an), Be = BigInt(0), eo = (t) => typeof t == "bigint" && Be < t && t < Te, As = (t) => typeof t == "bigint" && Be < t && t < we, Er = {};
function me(t, ...e) {
  let n = Er[t];
  if (n === void 0) {
    const r = an(Uint8Array.from(t, (o) => o.charCodeAt(0)));
    n = Gt(r, r), Er[t] = n;
  }
  return an(Gt(n, ...e));
}
const On = (t) => t.toRawBytes(!0).slice(1), un = (t) => Lt(t, 32), Qe = (t) => F(t, Te), ae = (t) => F(t, we), Rn = Jt.ProjectivePoint, ks = (t, e, n) => Rn.BASE.multiplyAndAddUnsafe(t, e, n);
function dn(t) {
  let e = Jt.utils.normPrivateKeyToScalar(t), n = Rn.fromPrivateKey(e);
  return { scalar: n.hasEvenY() ? e : ae(-e), bytes: On(n) };
}
function no(t) {
  if (!eo(t))
    throw new Error("bad x: need 0 < x < p");
  const e = Qe(t * t), n = Qe(e * t + BigInt(7));
  let r = to(n);
  r % be !== Be && (r = Qe(-r));
  const o = new Rn(t, r, Qr);
  return o.assertValidity(), o;
}
function ro(...t) {
  return ae(J(me("BIP0340/challenge", ...t)));
}
function Ss(t) {
  return dn(t).bytes;
}
function _s(t, e, n = zr(32)) {
  const r = V("message", t), { bytes: o, scalar: i } = dn(e), s = V("auxRand", n, 32), c = un(i ^ J(me("BIP0340/aux", s))), a = me("BIP0340/nonce", c, o, r), f = ae(J(a));
  if (f === Be)
    throw new Error("sign failed: k is zero");
  const { bytes: l, scalar: u } = dn(f), y = ro(l, o, r), h = new Uint8Array(64);
  if (h.set(l, 0), h.set(un(ae(u + y * i)), 32), !oo(h, r, o))
    throw new Error("sign: Invalid signature produced");
  return h;
}
function oo(t, e, n) {
  const r = V("signature", t, 64), o = V("message", e), i = V("publicKey", n, 32);
  try {
    const s = no(J(i)), c = J(r.subarray(0, 32));
    if (!eo(c))
      return !1;
    const a = J(r.subarray(32, 64));
    if (!As(a))
      return !1;
    const f = ro(un(c), On(s), o), l = ks(s, a, ae(-f));
    return !(!l || !l.hasEvenY() || l.toAffine().x !== c);
  } catch {
    return !1;
  }
}
const Ft = {
  getPublicKey: Ss,
  sign: _s,
  verify: oo,
  utils: {
    randomPrivateKey: Jt.utils.randomPrivateKey,
    lift_x: no,
    pointToBytes: On,
    numberToBytesBE: Lt,
    bytesToNumberBE: J,
    taggedHash: me,
    mod: F
  }
};
function hn(t) {
  if (!Number.isSafeInteger(t) || t < 0)
    throw new Error(`Wrong positive integer: ${t}`);
}
function Ts(t) {
  if (typeof t != "boolean")
    throw new Error(`Expected boolean, not ${t}`);
}
function io(t, ...e) {
  if (!(t instanceof Uint8Array))
    throw new Error("Expected Uint8Array");
  if (e.length > 0 && !e.includes(t.length))
    throw new Error(`Expected Uint8Array of length ${e}, not of length=${t.length}`);
}
function Bs(t) {
  if (typeof t != "function" || typeof t.create != "function")
    throw new Error("Hash should be wrapped by utils.wrapConstructor");
  hn(t.outputLen), hn(t.blockLen);
}
function Ls(t, e = !0) {
  if (t.destroyed)
    throw new Error("Hash instance has been destroyed");
  if (e && t.finished)
    throw new Error("Hash#digest() has already been called");
}
function Is(t, e) {
  io(t);
  const n = e.outputLen;
  if (t.length < n)
    throw new Error(`digestInto() expects output buffer of length at least ${n}`);
}
const st = {
  number: hn,
  bool: Ts,
  bytes: io,
  hash: Bs,
  exists: Ls,
  output: Is
};
function Ns(t, e, n, r) {
  if (typeof t.setBigUint64 == "function")
    return t.setBigUint64(e, n, r);
  const o = BigInt(32), i = BigInt(4294967295), s = Number(n >> o & i), c = Number(n & i), a = r ? 4 : 0, f = r ? 0 : 4;
  t.setUint32(e + a, s, r), t.setUint32(e + f, c, r);
}
class $s extends Gr {
  constructor(e, n, r, o) {
    super(), this.blockLen = e, this.outputLen = n, this.padOffset = r, this.isLE = o, this.finished = !1, this.length = 0, this.pos = 0, this.destroyed = !1, this.buffer = new Uint8Array(e), this.view = We(this.buffer);
  }
  update(e) {
    st.exists(this);
    const { view: n, buffer: r, blockLen: o } = this;
    e = ie(e);
    const i = e.length;
    for (let s = 0; s < i; ) {
      const c = Math.min(o - this.pos, i - s);
      if (c === o) {
        const a = We(e);
        for (; o <= i - s; s += o)
          this.process(a, s);
        continue;
      }
      r.set(e.subarray(s, s + c), this.pos), this.pos += c, s += c, this.pos === o && (this.process(n, 0), this.pos = 0);
    }
    return this.length += e.length, this.roundClean(), this;
  }
  digestInto(e) {
    st.exists(this), st.output(e, this), this.finished = !0;
    const { buffer: n, view: r, blockLen: o, isLE: i } = this;
    let { pos: s } = this;
    n[s++] = 128, this.buffer.subarray(s).fill(0), this.padOffset > o - s && (this.process(r, 0), s = 0);
    for (let u = s; u < o; u++)
      n[u] = 0;
    Ns(r, o - 8, BigInt(this.length * 8), i), this.process(r, 0);
    const c = We(e), a = this.outputLen;
    if (a % 4)
      throw new Error("_sha2: outputLen should be aligned to 32bit");
    const f = a / 4, l = this.get();
    if (f > l.length)
      throw new Error("_sha2: outputLen bigger than state");
    for (let u = 0; u < f; u++)
      c.setUint32(4 * u, l[u], i);
  }
  digest() {
    const { buffer: e, outputLen: n } = this;
    this.digestInto(e);
    const r = e.slice(0, n);
    return this.destroy(), r;
  }
  _cloneInto(e) {
    e || (e = new this.constructor()), e.set(...this.get());
    const { blockLen: n, buffer: r, length: o, finished: i, destroyed: s, pos: c } = this;
    return e.length = o, e.pos = c, e.finished = i, e.destroyed = s, o % n && e.buffer.set(r), e;
  }
}
const Os = (t, e, n) => t & e ^ ~t & n, Rs = (t, e, n) => t & e ^ t & n ^ e & n, Us = new Uint32Array([
  1116352408,
  1899447441,
  3049323471,
  3921009573,
  961987163,
  1508970993,
  2453635748,
  2870763221,
  3624381080,
  310598401,
  607225278,
  1426881987,
  1925078388,
  2162078206,
  2614888103,
  3248222580,
  3835390401,
  4022224774,
  264347078,
  604807628,
  770255983,
  1249150122,
  1555081692,
  1996064986,
  2554220882,
  2821834349,
  2952996808,
  3210313671,
  3336571891,
  3584528711,
  113926993,
  338241895,
  666307205,
  773529912,
  1294757372,
  1396182291,
  1695183700,
  1986661051,
  2177026350,
  2456956037,
  2730485921,
  2820302411,
  3259730800,
  3345764771,
  3516065817,
  3600352804,
  4094571909,
  275423344,
  430227734,
  506948616,
  659060556,
  883997877,
  958139571,
  1322822218,
  1537002063,
  1747873779,
  1955562222,
  2024104815,
  2227730452,
  2361852424,
  2428436474,
  2756734187,
  3204031479,
  3329325298
]), kt = new Uint32Array([
  1779033703,
  3144134277,
  1013904242,
  2773480762,
  1359893119,
  2600822924,
  528734635,
  1541459225
]), St = new Uint32Array(64);
class so extends $s {
  constructor() {
    super(64, 32, 8, !1), this.A = kt[0] | 0, this.B = kt[1] | 0, this.C = kt[2] | 0, this.D = kt[3] | 0, this.E = kt[4] | 0, this.F = kt[5] | 0, this.G = kt[6] | 0, this.H = kt[7] | 0;
  }
  get() {
    const { A: e, B: n, C: r, D: o, E: i, F: s, G: c, H: a } = this;
    return [e, n, r, o, i, s, c, a];
  }
  // prettier-ignore
  set(e, n, r, o, i, s, c, a) {
    this.A = e | 0, this.B = n | 0, this.C = r | 0, this.D = o | 0, this.E = i | 0, this.F = s | 0, this.G = c | 0, this.H = a | 0;
  }
  process(e, n) {
    for (let u = 0; u < 16; u++, n += 4)
      St[u] = e.getUint32(n, !1);
    for (let u = 16; u < 64; u++) {
      const y = St[u - 15], h = St[u - 2], g = ot(y, 7) ^ ot(y, 18) ^ y >>> 3, d = ot(h, 17) ^ ot(h, 19) ^ h >>> 10;
      St[u] = d + St[u - 7] + g + St[u - 16] | 0;
    }
    let { A: r, B: o, C: i, D: s, E: c, F: a, G: f, H: l } = this;
    for (let u = 0; u < 64; u++) {
      const y = ot(c, 6) ^ ot(c, 11) ^ ot(c, 25), h = l + y + Os(c, a, f) + Us[u] + St[u] | 0, d = (ot(r, 2) ^ ot(r, 13) ^ ot(r, 22)) + Rs(r, o, i) | 0;
      l = f, f = a, a = c, c = s + h | 0, s = i, i = o, o = r, r = h + d | 0;
    }
    r = r + this.A | 0, o = o + this.B | 0, i = i + this.C | 0, s = s + this.D | 0, c = c + this.E | 0, a = a + this.F | 0, f = f + this.G | 0, l = l + this.H | 0, this.set(r, o, i, s, c, a, f, l);
  }
  roundClean() {
    St.fill(0);
  }
  destroy() {
    this.set(0, 0, 0, 0, 0, 0, 0, 0), this.buffer.fill(0);
  }
}
class Cs extends so {
  constructor() {
    super(), this.A = -1056596264, this.B = 914150663, this.C = 812702999, this.D = -150054599, this.E = -4191439, this.F = 1750603025, this.G = 1694076839, this.H = -1090891868, this.outputLen = 28;
  }
}
const Yt = qr(() => new so());
qr(() => new Cs());
/*! scure-base - MIT License (c) 2022 Paul Miller (paulmillr.com) */
function Xt(t) {
  if (!Number.isSafeInteger(t))
    throw new Error(`Wrong integer: ${t}`);
}
function wt(...t) {
  const e = (o, i) => (s) => o(i(s)), n = Array.from(t).reverse().reduce((o, i) => o ? e(o, i.encode) : i.encode, void 0), r = t.reduce((o, i) => o ? e(o, i.decode) : i.decode, void 0);
  return { encode: n, decode: r };
}
function bt(t) {
  return {
    encode: (e) => {
      if (!Array.isArray(e) || e.length && typeof e[0] != "number")
        throw new Error("alphabet.encode input should be an array of numbers");
      return e.map((n) => {
        if (Xt(n), n < 0 || n >= t.length)
          throw new Error(`Digit index outside alphabet: ${n} (alphabet: ${t.length})`);
        return t[n];
      });
    },
    decode: (e) => {
      if (!Array.isArray(e) || e.length && typeof e[0] != "string")
        throw new Error("alphabet.decode input should be array of strings");
      return e.map((n) => {
        if (typeof n != "string")
          throw new Error(`alphabet.decode: not string element=${n}`);
        const r = t.indexOf(n);
        if (r === -1)
          throw new Error(`Unknown letter: "${n}". Allowed: ${t}`);
        return r;
      });
    }
  };
}
function mt(t = "") {
  if (typeof t != "string")
    throw new Error("join separator should be string");
  return {
    encode: (e) => {
      if (!Array.isArray(e) || e.length && typeof e[0] != "string")
        throw new Error("join.encode input should be array of strings");
      for (let n of e)
        if (typeof n != "string")
          throw new Error(`join.encode: non-string input=${n}`);
      return e.join(t);
    },
    decode: (e) => {
      if (typeof e != "string")
        throw new Error("join.decode input should be string");
      return e.split(t);
    }
  };
}
function Le(t, e = "=") {
  if (Xt(t), typeof e != "string")
    throw new Error("padding chr should be string");
  return {
    encode(n) {
      if (!Array.isArray(n) || n.length && typeof n[0] != "string")
        throw new Error("padding.encode input should be array of strings");
      for (let r of n)
        if (typeof r != "string")
          throw new Error(`padding.encode: non-string input=${r}`);
      for (; n.length * t % 8; )
        n.push(e);
      return n;
    },
    decode(n) {
      if (!Array.isArray(n) || n.length && typeof n[0] != "string")
        throw new Error("padding.encode input should be array of strings");
      for (let o of n)
        if (typeof o != "string")
          throw new Error(`padding.decode: non-string input=${o}`);
      let r = n.length;
      if (r * t % 8)
        throw new Error("Invalid padding: string should have whole number of bytes");
      for (; r > 0 && n[r - 1] === e; r--)
        if (!((r - 1) * t % 8))
          throw new Error("Invalid padding: string has too much padding");
      return n.slice(0, r);
    }
  };
}
function ao(t) {
  if (typeof t != "function")
    throw new Error("normalize fn should be function");
  return { encode: (e) => e, decode: (e) => t(e) };
}
function xr(t, e, n) {
  if (e < 2)
    throw new Error(`convertRadix: wrong from=${e}, base cannot be less than 2`);
  if (n < 2)
    throw new Error(`convertRadix: wrong to=${n}, base cannot be less than 2`);
  if (!Array.isArray(t))
    throw new Error("convertRadix: data should be array");
  if (!t.length)
    return [];
  let r = 0;
  const o = [], i = Array.from(t);
  for (i.forEach((s) => {
    if (Xt(s), s < 0 || s >= e)
      throw new Error(`Wrong integer: ${s}`);
  }); ; ) {
    let s = 0, c = !0;
    for (let a = r; a < i.length; a++) {
      const f = i[a], l = e * s + f;
      if (!Number.isSafeInteger(l) || e * s / e !== s || l - f !== e * s)
        throw new Error("convertRadix: carry overflow");
      if (s = l % n, i[a] = Math.floor(l / n), !Number.isSafeInteger(i[a]) || i[a] * n + s !== l)
        throw new Error("convertRadix: carry overflow");
      if (c)
        i[a] ? c = !1 : r = a;
      else continue;
    }
    if (o.push(s), c)
      break;
  }
  for (let s = 0; s < t.length - 1 && t[s] === 0; s++)
    o.push(0);
  return o.reverse();
}
const co = (t, e) => e ? co(e, t % e) : t, ve = (t, e) => t + (e - co(t, e));
function pn(t, e, n, r) {
  if (!Array.isArray(t))
    throw new Error("convertRadix2: data should be array");
  if (e <= 0 || e > 32)
    throw new Error(`convertRadix2: wrong from=${e}`);
  if (n <= 0 || n > 32)
    throw new Error(`convertRadix2: wrong to=${n}`);
  if (ve(e, n) > 32)
    throw new Error(`convertRadix2: carry overflow from=${e} to=${n} carryBits=${ve(e, n)}`);
  let o = 0, i = 0;
  const s = 2 ** n - 1, c = [];
  for (const a of t) {
    if (Xt(a), a >= 2 ** e)
      throw new Error(`convertRadix2: invalid data word=${a} from=${e}`);
    if (o = o << e | a, i + e > 32)
      throw new Error(`convertRadix2: carry overflow pos=${i} from=${e}`);
    for (i += e; i >= n; i -= n)
      c.push((o >> i - n & s) >>> 0);
    o &= 2 ** i - 1;
  }
  if (o = o << n - i & s, !r && i >= e)
    throw new Error("Excess padding");
  if (!r && o)
    throw new Error(`Non-zero padding: ${o}`);
  return r && i > 0 && c.push(o >>> 0), c;
}
function Ms(t) {
  return Xt(t), {
    encode: (e) => {
      if (!(e instanceof Uint8Array))
        throw new Error("radix.encode input should be Uint8Array");
      return xr(Array.from(e), 2 ** 8, t);
    },
    decode: (e) => {
      if (!Array.isArray(e) || e.length && typeof e[0] != "number")
        throw new Error("radix.decode input should be array of strings");
      return Uint8Array.from(xr(e, t, 2 ** 8));
    }
  };
}
function $t(t, e = !1) {
  if (Xt(t), t <= 0 || t > 32)
    throw new Error("radix2: bits should be in (0..32]");
  if (ve(8, t) > 32 || ve(t, 8) > 32)
    throw new Error("radix2: carry overflow");
  return {
    encode: (n) => {
      if (!(n instanceof Uint8Array))
        throw new Error("radix2.encode input should be Uint8Array");
      return pn(Array.from(n), 8, t, !e);
    },
    decode: (n) => {
      if (!Array.isArray(n) || n.length && typeof n[0] != "number")
        throw new Error("radix2.decode input should be array of strings");
      return Uint8Array.from(pn(n, t, 8, e));
    }
  };
}
function Ar(t) {
  if (typeof t != "function")
    throw new Error("unsafeWrapper fn should be function");
  return function(...e) {
    try {
      return t.apply(null, e);
    } catch {
    }
  };
}
const Hs = wt($t(4), bt("0123456789ABCDEF"), mt("")), Ps = wt($t(5), bt("ABCDEFGHIJKLMNOPQRSTUVWXYZ234567"), Le(5), mt(""));
wt($t(5), bt("0123456789ABCDEFGHIJKLMNOPQRSTUV"), Le(5), mt(""));
wt($t(5), bt("0123456789ABCDEFGHJKMNPQRSTVWXYZ"), mt(""), ao((t) => t.toUpperCase().replace(/O/g, "0").replace(/[IL]/g, "1")));
const gt = wt($t(6), bt("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/"), Le(6), mt("")), Gs = wt($t(6), bt("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_"), Le(6), mt("")), Un = (t) => wt(Ms(58), bt(t), mt("")), gn = Un("123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz");
Un("123456789abcdefghijkmnopqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ");
Un("rpshnaf39wBUDNEGHJKLM4PQRST7VWXYZ2bcdeCg65jkm8oFqi1tuvAxyz");
const kr = [0, 2, 3, 5, 6, 7, 9, 10, 11], qs = {
  encode(t) {
    let e = "";
    for (let n = 0; n < t.length; n += 8) {
      const r = t.subarray(n, n + 8);
      e += gn.encode(r).padStart(kr[r.length], "1");
    }
    return e;
  },
  decode(t) {
    let e = [];
    for (let n = 0; n < t.length; n += 11) {
      const r = t.slice(n, n + 11), o = kr.indexOf(r.length), i = gn.decode(r);
      for (let s = 0; s < i.length - o; s++)
        if (i[s] !== 0)
          throw new Error("base58xmr: wrong padding");
      e = e.concat(Array.from(i.slice(i.length - o)));
    }
    return Uint8Array.from(e);
  }
}, yn = wt(bt("qpzry9x8gf2tvdw0s3jn54khce6mua7l"), mt("")), Sr = [996825010, 642813549, 513874426, 1027748829, 705979059];
function ee(t) {
  const e = t >> 25;
  let n = (t & 33554431) << 5;
  for (let r = 0; r < Sr.length; r++)
    (e >> r & 1) === 1 && (n ^= Sr[r]);
  return n;
}
function _r(t, e, n = 1) {
  const r = t.length;
  let o = 1;
  for (let i = 0; i < r; i++) {
    const s = t.charCodeAt(i);
    if (s < 33 || s > 126)
      throw new Error(`Invalid prefix (${t})`);
    o = ee(o) ^ s >> 5;
  }
  o = ee(o);
  for (let i = 0; i < r; i++)
    o = ee(o) ^ t.charCodeAt(i) & 31;
  for (let i of e)
    o = ee(o) ^ i;
  for (let i = 0; i < 6; i++)
    o = ee(o);
  return o ^= n, yn.encode(pn([o % 2 ** 30], 30, 5, !1));
}
function fo(t) {
  const e = t === "bech32" ? 1 : 734539939, n = $t(5), r = n.decode, o = n.encode, i = Ar(r);
  function s(l, u, y = 90) {
    if (typeof l != "string")
      throw new Error(`bech32.encode prefix should be string, not ${typeof l}`);
    if (!Array.isArray(u) || u.length && typeof u[0] != "number")
      throw new Error(`bech32.encode words should be array of numbers, not ${typeof u}`);
    const h = l.length + 7 + u.length;
    if (y !== !1 && h > y)
      throw new TypeError(`Length ${h} exceeds limit ${y}`);
    return l = l.toLowerCase(), `${l}1${yn.encode(u)}${_r(l, u, e)}`;
  }
  function c(l, u = 90) {
    if (typeof l != "string")
      throw new Error(`bech32.decode input should be string, not ${typeof l}`);
    if (l.length < 8 || u !== !1 && l.length > u)
      throw new TypeError(`Wrong string length: ${l.length} (${l}). Expected (8..${u})`);
    const y = l.toLowerCase();
    if (l !== y && l !== l.toUpperCase())
      throw new Error("String must be lowercase or uppercase");
    l = y;
    const h = l.lastIndexOf("1");
    if (h === 0 || h === -1)
      throw new Error('Letter "1" must be present between prefix and data only');
    const g = l.slice(0, h), d = l.slice(h + 1);
    if (d.length < 6)
      throw new Error("Data must be at least 6 characters long");
    const p = yn.decode(d).slice(0, -6), w = _r(g, p, e);
    if (!d.endsWith(w))
      throw new Error(`Invalid checksum in ${l}: expected "${w}"`);
    return { prefix: g, words: p };
  }
  const a = Ar(c);
  function f(l) {
    const { prefix: u, words: y } = c(l, !1);
    return { prefix: u, words: y, bytes: r(y) };
  }
  return { encode: s, decode: c, decodeToBytes: f, decodeUnsafe: a, fromWords: r, fromWordsUnsafe: i, toWords: o };
}
const Zt = fo("bech32");
fo("bech32m");
const js = {
  encode: (t) => new TextDecoder().decode(t),
  decode: (t) => new TextEncoder().encode(t)
}, Ks = wt($t(4), bt("0123456789abcdef"), mt(""), ao((t) => {
  if (typeof t != "string" || t.length % 2)
    throw new TypeError(`hex.decode: expected string, got ${typeof t} with length ${t.length}`);
  return t.toLowerCase();
})), Ds = {
  utf8: js,
  hex: Ks,
  base16: Hs,
  base32: Ps,
  base64: gt,
  base64url: Gs,
  base58: gn,
  base58xmr: qs
};
`${Object.keys(Ds).join(", ")}`;
function tn(t) {
  if (!Number.isSafeInteger(t) || t < 0)
    throw new Error(`positive integer expected, not ${t}`);
}
function Tr(t) {
  if (typeof t != "boolean")
    throw new Error(`boolean expected, not ${t}`);
}
function zs(t) {
  return t instanceof Uint8Array || t != null && typeof t == "object" && t.constructor.name === "Uint8Array";
}
function dt(t, ...e) {
  if (!zs(t))
    throw new Error("Uint8Array expected");
  if (e.length > 0 && !e.includes(t.length))
    throw new Error(`Uint8Array expected of length ${e}, not of length=${t.length}`);
}
/*! noble-ciphers - MIT License (c) 2023 Paul Miller (paulmillr.com) */
const W = (t) => new Uint32Array(t.buffer, t.byteOffset, Math.floor(t.byteLength / 4)), Fs = new Uint8Array(new Uint32Array([287454020]).buffer)[0] === 68;
if (!Fs)
  throw new Error("Non little-endian hardware is not supported");
function Vs(t, e) {
  if (e == null || typeof e != "object")
    throw new Error("options must be defined");
  return Object.assign(t, e);
}
function Ws(t, e) {
  if (t.length !== e.length)
    return !1;
  let n = 0;
  for (let r = 0; r < t.length; r++)
    n |= t[r] ^ e[r];
  return n === 0;
}
const Zs = /* @__NO_SIDE_EFFECTS__ */ (t, e) => (Object.assign(e, t), e), Bt = 16, Js = 283;
function Cn(t) {
  return t << 1 ^ Js & -(t >> 7);
}
function Vt(t, e) {
  let n = 0;
  for (; e > 0; e >>= 1)
    n ^= t & -(e & 1), t = Cn(t);
  return n;
}
const wn = /* @__PURE__ */ (() => {
  let t = new Uint8Array(256);
  for (let n = 0, r = 1; n < 256; n++, r ^= Cn(r))
    t[n] = r;
  const e = new Uint8Array(256);
  e[0] = 99;
  for (let n = 0; n < 255; n++) {
    let r = t[255 - n];
    r |= r << 8, e[t[n]] = (r ^ r >> 4 ^ r >> 5 ^ r >> 6 ^ r >> 7 ^ 99) & 255;
  }
  return e;
})(), Ys = /* @__PURE__ */ wn.map((t, e) => wn.indexOf(e)), Xs = (t) => t << 24 | t >>> 8, en = (t) => t << 8 | t >>> 24;
function lo(t, e) {
  if (t.length !== 256)
    throw new Error("Wrong sbox length");
  const n = new Uint32Array(256).map((f, l) => e(t[l])), r = n.map(en), o = r.map(en), i = o.map(en), s = new Uint32Array(256 * 256), c = new Uint32Array(256 * 256), a = new Uint16Array(256 * 256);
  for (let f = 0; f < 256; f++)
    for (let l = 0; l < 256; l++) {
      const u = f * 256 + l;
      s[u] = n[f] ^ r[l], c[u] = o[f] ^ i[l], a[u] = t[f] << 8 | t[l];
    }
  return { sbox: t, sbox2: a, T0: n, T1: r, T2: o, T3: i, T01: s, T23: c };
}
const Mn = /* @__PURE__ */ lo(wn, (t) => Vt(t, 3) << 24 | t << 16 | t << 8 | Vt(t, 2)), uo = /* @__PURE__ */ lo(Ys, (t) => Vt(t, 11) << 24 | Vt(t, 13) << 16 | Vt(t, 9) << 8 | Vt(t, 14)), Qs = /* @__PURE__ */ (() => {
  const t = new Uint8Array(16);
  for (let e = 0, n = 1; e < 16; e++, n = Cn(n))
    t[e] = n;
  return t;
})();
function ho(t) {
  dt(t);
  const e = t.length;
  if (![16, 24, 32].includes(e))
    throw new Error(`aes: wrong key size: should be 16, 24 or 32, got: ${e}`);
  const { sbox2: n } = Mn, r = W(t), o = r.length, i = (c) => at(n, c, c, c, c), s = new Uint32Array(e + 28);
  s.set(r);
  for (let c = o; c < s.length; c++) {
    let a = s[c - 1];
    c % o === 0 ? a = i(Xs(a)) ^ Qs[c / o - 1] : o > 6 && c % o === 4 && (a = i(a)), s[c] = s[c - o] ^ a;
  }
  return s;
}
function ta(t) {
  const e = ho(t), n = e.slice(), r = e.length, { sbox2: o } = Mn, { T0: i, T1: s, T2: c, T3: a } = uo;
  for (let f = 0; f < r; f += 4)
    for (let l = 0; l < 4; l++)
      n[f + l] = e[r - f - 4 + l];
  e.fill(0);
  for (let f = 4; f < r - 4; f++) {
    const l = n[f], u = at(o, l, l, l, l);
    n[f] = i[u & 255] ^ s[u >>> 8 & 255] ^ c[u >>> 16 & 255] ^ a[u >>> 24];
  }
  return n;
}
function Tt(t, e, n, r, o, i) {
  return t[n << 8 & 65280 | r >>> 8 & 255] ^ e[o >>> 8 & 65280 | i >>> 24 & 255];
}
function at(t, e, n, r, o) {
  return t[e & 255 | n & 65280] | t[r >>> 16 & 255 | o >>> 16 & 65280] << 16;
}
function Br(t, e, n, r, o) {
  const { sbox2: i, T01: s, T23: c } = Mn;
  let a = 0;
  e ^= t[a++], n ^= t[a++], r ^= t[a++], o ^= t[a++];
  const f = t.length / 4 - 2;
  for (let g = 0; g < f; g++) {
    const d = t[a++] ^ Tt(s, c, e, n, r, o), p = t[a++] ^ Tt(s, c, n, r, o, e), w = t[a++] ^ Tt(s, c, r, o, e, n), v = t[a++] ^ Tt(s, c, o, e, n, r);
    e = d, n = p, r = w, o = v;
  }
  const l = t[a++] ^ at(i, e, n, r, o), u = t[a++] ^ at(i, n, r, o, e), y = t[a++] ^ at(i, r, o, e, n), h = t[a++] ^ at(i, o, e, n, r);
  return { s0: l, s1: u, s2: y, s3: h };
}
function ea(t, e, n, r, o) {
  const { sbox2: i, T01: s, T23: c } = uo;
  let a = 0;
  e ^= t[a++], n ^= t[a++], r ^= t[a++], o ^= t[a++];
  const f = t.length / 4 - 2;
  for (let g = 0; g < f; g++) {
    const d = t[a++] ^ Tt(s, c, e, o, r, n), p = t[a++] ^ Tt(s, c, n, e, o, r), w = t[a++] ^ Tt(s, c, r, n, e, o), v = t[a++] ^ Tt(s, c, o, r, n, e);
    e = d, n = p, r = w, o = v;
  }
  const l = t[a++] ^ at(i, e, o, r, n), u = t[a++] ^ at(i, n, e, o, r), y = t[a++] ^ at(i, r, n, e, o), h = t[a++] ^ at(i, o, r, n, e);
  return { s0: l, s1: u, s2: y, s3: h };
}
function po(t, e) {
  if (!e)
    return new Uint8Array(t);
  if (dt(e), e.length < t)
    throw new Error(`aes: wrong destination length, expected at least ${t}, got: ${e.length}`);
  return e;
}
function na(t) {
  if (dt(t), t.length % Bt !== 0)
    throw new Error(`aes/(cbc-ecb).decrypt ciphertext should consist of blocks with size ${Bt}`);
}
function ra(t, e, n) {
  let r = t.length;
  const o = r % Bt;
  if (!e && o !== 0)
    throw new Error("aec/(cbc-ecb): unpadded plaintext with disabled padding");
  const i = W(t);
  if (e) {
    let a = Bt - o;
    a || (a = Bt), r = r + a;
  }
  const s = po(r, n), c = W(s);
  return { b: i, o: c, out: s };
}
function oa(t, e) {
  if (!e)
    return t;
  const n = t.length;
  if (!n)
    throw new Error("aes/pcks5: empty ciphertext not allowed");
  const r = t[n - 1];
  if (r <= 0 || r > 16)
    throw new Error(`aes/pcks5: wrong padding byte: ${r}`);
  const o = t.subarray(0, -r);
  for (let i = 0; i < r; i++)
    if (t[n - i - 1] !== r)
      throw new Error("aes/pcks5: wrong padding");
  return o;
}
function ia(t) {
  const e = new Uint8Array(16), n = W(e);
  e.set(t);
  const r = Bt - t.length;
  for (let o = Bt - r; o < Bt; o++)
    e[o] = r;
  return n;
}
const go = /* @__PURE__ */ Zs({ blockSize: 16, nonceLength: 16 }, function(e, n, r = {}) {
  dt(e), dt(n, 16);
  const o = !r.disablePadding;
  return {
    encrypt: (i, s) => {
      const c = ho(e), { b: a, o: f, out: l } = ra(i, o, s), u = W(n);
      let y = u[0], h = u[1], g = u[2], d = u[3], p = 0;
      for (; p + 4 <= a.length; )
        y ^= a[p + 0], h ^= a[p + 1], g ^= a[p + 2], d ^= a[p + 3], { s0: y, s1: h, s2: g, s3: d } = Br(c, y, h, g, d), f[p++] = y, f[p++] = h, f[p++] = g, f[p++] = d;
      if (o) {
        const w = ia(i.subarray(p * 4));
        y ^= w[0], h ^= w[1], g ^= w[2], d ^= w[3], { s0: y, s1: h, s2: g, s3: d } = Br(c, y, h, g, d), f[p++] = y, f[p++] = h, f[p++] = g, f[p++] = d;
      }
      return c.fill(0), l;
    },
    decrypt: (i, s) => {
      na(i);
      const c = ta(e), a = W(n), f = po(i.length, s), l = W(i), u = W(f);
      let y = a[0], h = a[1], g = a[2], d = a[3];
      for (let p = 0; p + 4 <= l.length; ) {
        const w = y, v = h, S = g, L = d;
        y = l[p + 0], h = l[p + 1], g = l[p + 2], d = l[p + 3];
        const { s0: _, s1: E, s2: x, s3: A } = ea(c, y, h, g, d);
        u[p++] = _ ^ w, u[p++] = E ^ v, u[p++] = x ^ S, u[p++] = A ^ L;
      }
      return c.fill(0), oa(f, o);
    }
  };
}), yo = (t) => Uint8Array.from(t.split("").map((e) => e.charCodeAt(0))), sa = yo("expand 16-byte k"), aa = yo("expand 32-byte k"), ca = W(sa), wo = W(aa);
wo.slice();
function O(t, e) {
  return t << e | t >>> 32 - e;
}
function bn(t) {
  return t.byteOffset % 4 === 0;
}
const de = 64, fa = 16, bo = 2 ** 32 - 1, Lr = new Uint32Array();
function la(t, e, n, r, o, i, s, c) {
  const a = o.length, f = new Uint8Array(de), l = W(f), u = bn(o) && bn(i), y = u ? W(o) : Lr, h = u ? W(i) : Lr;
  for (let g = 0; g < a; s++) {
    if (t(e, n, r, l, s, c), s >= bo)
      throw new Error("arx: counter overflow");
    const d = Math.min(de, a - g);
    if (u && d === de) {
      const p = g / 4;
      if (g % 4 !== 0)
        throw new Error("arx: invalid block position");
      for (let w = 0, v; w < fa; w++)
        v = p + w, h[v] = y[v] ^ l[w];
      g += de;
      continue;
    }
    for (let p = 0, w; p < d; p++)
      w = g + p, i[w] = o[w] ^ f[p];
    g += d;
  }
}
function ua(t, e) {
  const { allowShortKeys: n, extendNonceFn: r, counterLength: o, counterRight: i, rounds: s } = Vs({ allowShortKeys: !1, counterLength: 8, counterRight: !1, rounds: 20 }, e);
  if (typeof t != "function")
    throw new Error("core must be a function");
  return tn(o), tn(s), Tr(i), Tr(n), (c, a, f, l, u = 0) => {
    dt(c), dt(a), dt(f);
    const y = f.length;
    if (l || (l = new Uint8Array(y)), dt(l), tn(u), u < 0 || u >= bo)
      throw new Error("arx: counter overflow");
    if (l.length < y)
      throw new Error(`arx: output (${l.length}) is shorter than data (${y})`);
    const h = [];
    let g = c.length, d, p;
    if (g === 32)
      d = c.slice(), h.push(d), p = wo;
    else if (g === 16 && n)
      d = new Uint8Array(32), d.set(c), d.set(c, 16), p = ca, h.push(d);
    else
      throw new Error(`arx: invalid 32-byte key, got length=${g}`);
    bn(a) || (a = a.slice(), h.push(a));
    const w = W(d);
    if (r) {
      if (a.length !== 24)
        throw new Error("arx: extended nonce must be 24 bytes");
      r(p, w, W(a.subarray(0, 16)), w), a = a.subarray(16);
    }
    const v = 16 - o;
    if (v !== a.length)
      throw new Error(`arx: nonce must be ${v} or 16 bytes`);
    if (v !== 12) {
      const L = new Uint8Array(12);
      L.set(a, i ? 0 : 12 - a.length), a = L, h.push(a);
    }
    const S = W(a);
    for (la(t, p, w, S, f, l, u, s); h.length > 0; )
      h.pop().fill(0);
    return l;
  };
}
function da(t, e, n, r, o, i = 20) {
  let s = t[0], c = t[1], a = t[2], f = t[3], l = e[0], u = e[1], y = e[2], h = e[3], g = e[4], d = e[5], p = e[6], w = e[7], v = o, S = n[0], L = n[1], _ = n[2], E = s, x = c, A = a, H = f, N = l, T = u, U = y, C = h, P = g, b = d, m = p, k = w, I = v, B = S, $ = L, M = _;
  for (let tt = 0; tt < i; tt += 2)
    E = E + N | 0, I = O(I ^ E, 16), P = P + I | 0, N = O(N ^ P, 12), E = E + N | 0, I = O(I ^ E, 8), P = P + I | 0, N = O(N ^ P, 7), x = x + T | 0, B = O(B ^ x, 16), b = b + B | 0, T = O(T ^ b, 12), x = x + T | 0, B = O(B ^ x, 8), b = b + B | 0, T = O(T ^ b, 7), A = A + U | 0, $ = O($ ^ A, 16), m = m + $ | 0, U = O(U ^ m, 12), A = A + U | 0, $ = O($ ^ A, 8), m = m + $ | 0, U = O(U ^ m, 7), H = H + C | 0, M = O(M ^ H, 16), k = k + M | 0, C = O(C ^ k, 12), H = H + C | 0, M = O(M ^ H, 8), k = k + M | 0, C = O(C ^ k, 7), E = E + T | 0, M = O(M ^ E, 16), m = m + M | 0, T = O(T ^ m, 12), E = E + T | 0, M = O(M ^ E, 8), m = m + M | 0, T = O(T ^ m, 7), x = x + U | 0, I = O(I ^ x, 16), k = k + I | 0, U = O(U ^ k, 12), x = x + U | 0, I = O(I ^ x, 8), k = k + I | 0, U = O(U ^ k, 7), A = A + C | 0, B = O(B ^ A, 16), P = P + B | 0, C = O(C ^ P, 12), A = A + C | 0, B = O(B ^ A, 8), P = P + B | 0, C = O(C ^ P, 7), H = H + N | 0, $ = O($ ^ H, 16), b = b + $ | 0, N = O(N ^ b, 12), H = H + N | 0, $ = O($ ^ H, 8), b = b + $ | 0, N = O(N ^ b, 7);
  let R = 0;
  r[R++] = s + E | 0, r[R++] = c + x | 0, r[R++] = a + A | 0, r[R++] = f + H | 0, r[R++] = l + N | 0, r[R++] = u + T | 0, r[R++] = y + U | 0, r[R++] = h + C | 0, r[R++] = g + P | 0, r[R++] = d + b | 0, r[R++] = p + m | 0, r[R++] = w + k | 0, r[R++] = v + I | 0, r[R++] = S + B | 0, r[R++] = L + $ | 0, r[R++] = _ + M | 0;
}
const mo = /* @__PURE__ */ ua(da, {
  counterRight: !1,
  counterLength: 4,
  allowShortKeys: !1
});
class vo extends Gr {
  constructor(e, n) {
    super(), this.finished = !1, this.destroyed = !1, st.hash(e);
    const r = ie(n);
    if (this.iHash = e.create(), typeof this.iHash.update != "function")
      throw new Error("Expected instance of class which extends utils.Hash");
    this.blockLen = this.iHash.blockLen, this.outputLen = this.iHash.outputLen;
    const o = this.blockLen, i = new Uint8Array(o);
    i.set(r.length > o ? e.create().update(r).digest() : r);
    for (let s = 0; s < i.length; s++)
      i[s] ^= 54;
    this.iHash.update(i), this.oHash = e.create();
    for (let s = 0; s < i.length; s++)
      i[s] ^= 106;
    this.oHash.update(i), i.fill(0);
  }
  update(e) {
    return st.exists(this), this.iHash.update(e), this;
  }
  digestInto(e) {
    st.exists(this), st.bytes(e, this.outputLen), this.finished = !0, this.iHash.digestInto(e), this.oHash.update(e), this.oHash.digestInto(e), this.destroy();
  }
  digest() {
    const e = new Uint8Array(this.oHash.outputLen);
    return this.digestInto(e), e;
  }
  _cloneInto(e) {
    e || (e = Object.create(Object.getPrototypeOf(this), {}));
    const { oHash: n, iHash: r, finished: o, destroyed: i, blockLen: s, outputLen: c } = this;
    return e = e, e.finished = o, e.destroyed = i, e.blockLen = s, e.outputLen = c, e.oHash = n._cloneInto(e.oHash), e.iHash = r._cloneInto(e.iHash), e;
  }
  destroy() {
    this.destroyed = !0, this.oHash.destroy(), this.iHash.destroy();
  }
}
const Ie = (t, e, n) => new vo(t, e).update(n).digest();
Ie.create = (t, e) => new vo(t, e);
function ha(t, e, n) {
  return st.hash(t), Ie(t, ie(n), ie(e));
}
const nn = new Uint8Array([0]), Ir = new Uint8Array();
function pa(t, e, n, r = 32) {
  if (st.hash(t), st.number(r), r > 255 * t.outputLen)
    throw new Error("Length should be <= 255*HashLen");
  const o = Math.ceil(r / t.outputLen);
  n === void 0 && (n = Ir);
  const i = new Uint8Array(o * t.outputLen), s = Ie.create(t, e), c = s._cloneInto(), a = new Uint8Array(s.outputLen);
  for (let f = 0; f < o; f++)
    nn[0] = f + 1, c.update(f === 0 ? Ir : a).update(n).update(nn).digestInto(a), i.set(a, t.outputLen * f), s._cloneInto(c);
  return s.destroy(), c.destroy(), a.fill(0), nn.fill(0), i.slice(0, r);
}
var ga = Object.defineProperty, j = (t, e) => {
  for (var n in e)
    ga(t, n, { get: e[n], enumerable: !0 });
}, Dt = Symbol("verified"), ya = (t) => t instanceof Object;
function Hn(t) {
  if (!ya(t) || typeof t.kind != "number" || typeof t.content != "string" || typeof t.created_at != "number" || typeof t.pubkey != "string" || !t.pubkey.match(/^[a-f0-9]{64}$/) || !Array.isArray(t.tags))
    return !1;
  for (let e = 0; e < t.tags.length; e++) {
    let n = t.tags[e];
    if (!Array.isArray(n))
      return !1;
    for (let r = 0; r < n.length; r++)
      if (typeof n[r] == "object")
        return !1;
  }
  return !0;
}
var wa = {};
j(wa, {
  Queue: () => Ea,
  QueueNode: () => Eo,
  binarySearch: () => Pn,
  insertEventIntoAscendingList: () => va,
  insertEventIntoDescendingList: () => ma,
  normalizeURL: () => ba,
  utf8Decoder: () => ht,
  utf8Encoder: () => et
});
var ht = new TextDecoder("utf-8"), et = new TextEncoder();
function ba(t) {
  t.indexOf("://") === -1 && (t = "wss://" + t);
  let e = new URL(t);
  return e.pathname = e.pathname.replace(/\/+/g, "/"), e.pathname.endsWith("/") && (e.pathname = e.pathname.slice(0, -1)), (e.port === "80" && e.protocol === "ws:" || e.port === "443" && e.protocol === "wss:") && (e.port = ""), e.searchParams.sort(), e.hash = "", e.toString();
}
function ma(t, e) {
  const [n, r] = Pn(t, (o) => e.id === o.id ? 0 : e.created_at === o.created_at ? -1 : o.created_at - e.created_at);
  return r || t.splice(n, 0, e), t;
}
function va(t, e) {
  const [n, r] = Pn(t, (o) => e.id === o.id ? 0 : e.created_at === o.created_at ? -1 : e.created_at - o.created_at);
  return r || t.splice(n, 0, e), t;
}
function Pn(t, e) {
  let n = 0, r = t.length - 1;
  for (; n <= r; ) {
    const o = Math.floor((n + r) / 2), i = e(t[o]);
    if (i === 0)
      return [o, !0];
    i < 0 ? r = o - 1 : n = o + 1;
  }
  return [n, !1];
}
var Eo = class {
  constructor(t) {
    rt(this, "value");
    rt(this, "next", null);
    rt(this, "prev", null);
    this.value = t;
  }
}, Ea = class {
  constructor() {
    rt(this, "first");
    rt(this, "last");
    this.first = null, this.last = null;
  }
  enqueue(t) {
    const e = new Eo(t);
    return this.last ? this.last === this.first ? (this.last = e, this.last.prev = this.first, this.first.next = e) : (e.prev = this.last, this.last.next = e, this.last = e) : (this.first = e, this.last = e), !0;
  }
  dequeue() {
    if (!this.first)
      return null;
    if (this.first === this.last) {
      const e = this.first;
      return this.first = null, this.last = null, e.value;
    }
    const t = this.first;
    return this.first = t.next, t.value;
  }
}, xa = class {
  generateSecretKey() {
    return Ft.utils.randomPrivateKey();
  }
  getPublicKey(t) {
    return K(Ft.getPublicKey(t));
  }
  finalizeEvent(t, e) {
    const n = t;
    return n.pubkey = K(Ft.getPublicKey(e)), n.id = Mt(n), n.sig = K(Ft.sign(Mt(n), e)), n[Dt] = !0, n;
  }
  verifyEvent(t) {
    if (typeof t[Dt] == "boolean")
      return t[Dt];
    const e = Mt(t);
    if (e !== t.id)
      return t[Dt] = !1, !1;
    try {
      const n = Ft.verify(t.sig, e, t.pubkey);
      return t[Dt] = n, n;
    } catch {
      return t[Dt] = !1, !1;
    }
  }
};
function Aa(t) {
  if (!Hn(t))
    throw new Error("can't serialize event with wrong or missing properties");
  return JSON.stringify([0, t.pubkey, t.created_at, t.kind, t.tags, t.content]);
}
function Mt(t) {
  let e = Yt(et.encode(Aa(t)));
  return K(e);
}
var Ne = new xa(), ka = Ne.generateSecretKey, Y = Ne.getPublicKey, ct = Ne.finalizeEvent, Ht = Ne.verifyEvent, Sa = {};
j(Sa, {
  Application: () => Tc,
  BadgeAward: () => Ra,
  BadgeDefinition: () => vc,
  BlockedRelaysList: () => oc,
  BookmarkList: () => ec,
  Bookmarksets: () => wc,
  Calendar: () => Rc,
  CalendarEventRSVP: () => Uc,
  ChannelCreation: () => To,
  ChannelHideMessage: () => Io,
  ChannelMessage: () => Lo,
  ChannelMetadata: () => Bo,
  ChannelMuteUser: () => No,
  ClassifiedListing: () => Ic,
  ClientAuth: () => Oo,
  CommunitiesList: () => nc,
  CommunityDefinition: () => Hc,
  CommunityPostApproval: () => Da,
  Contacts: () => Na,
  CreateOrUpdateProduct: () => Ac,
  CreateOrUpdateStall: () => xc,
  Curationsets: () => bc,
  Date: () => $c,
  DirectMessageRelaysList: () => cc,
  DraftClassifiedListing: () => Nc,
  DraftLong: () => Sc,
  Emojisets: () => _c,
  EncryptedDirectMessage: () => $a,
  EventDeletion: () => Oa,
  FileMetadata: () => Ha,
  FileServerPreference: () => fc,
  Followsets: () => pc,
  GenericRepost: () => Ca,
  Genericlists: () => gc,
  GiftWrap: () => $o,
  HTTPAuth: () => jn,
  Handlerinformation: () => Mc,
  Handlerrecommendation: () => Cc,
  Highlights: () => Ya,
  InterestsList: () => sc,
  Interestsets: () => Ec,
  JobFeedback: () => Va,
  JobRequest: () => za,
  JobResult: () => Fa,
  Label: () => Ka,
  LightningPubRPC: () => uc,
  LiveChatMessage: () => Pa,
  LiveEvent: () => Bc,
  LongFormArticle: () => kc,
  Metadata: () => Ba,
  Mutelist: () => Xa,
  NWCWalletInfo: () => lc,
  NWCWalletRequest: () => Ro,
  NWCWalletResponse: () => dc,
  NostrConnect: () => hc,
  OpenTimestamps: () => Ma,
  Pinlist: () => Qa,
  PrivateDirectMessage: () => Ua,
  ProblemTracker: () => Ga,
  ProfileBadges: () => mc,
  PublicChatsList: () => rc,
  Reaction: () => qn,
  RecommendRelay: () => Ia,
  RelayList: () => tc,
  Relaysets: () => yc,
  Report: () => qa,
  Reporting: () => ja,
  Repost: () => Gn,
  Seal: () => _o,
  SearchRelaysList: () => ic,
  ShortTextNote: () => La,
  Time: () => Oc,
  UserEmojiList: () => ac,
  UserStatuses: () => Lc,
  Zap: () => Ja,
  ZapGoal: () => Wa,
  ZapRequest: () => Za,
  classifyKind: () => _a,
  isEphemeralKind: () => ko,
  isKind: () => Ta,
  isParameterizedReplaceableKind: () => So,
  isRegularKind: () => xo,
  isReplaceableKind: () => Ao
});
function xo(t) {
  return 1e3 <= t && t < 1e4 || [1, 2, 4, 5, 6, 7, 8, 16, 40, 41, 42, 43, 44].includes(t);
}
function Ao(t) {
  return [0, 3].includes(t) || 1e4 <= t && t < 2e4;
}
function ko(t) {
  return 2e4 <= t && t < 3e4;
}
function So(t) {
  return 3e4 <= t && t < 4e4;
}
function _a(t) {
  return xo(t) ? "regular" : Ao(t) ? "replaceable" : ko(t) ? "ephemeral" : So(t) ? "parameterized" : "unknown";
}
function Ta(t, e) {
  const n = e instanceof Array ? e : [e];
  return Hn(t) && n.includes(t.kind) || !1;
}
var Ba = 0, La = 1, Ia = 2, Na = 3, $a = 4, Oa = 5, Gn = 6, qn = 7, Ra = 8, _o = 13, Ua = 14, Ca = 16, To = 40, Bo = 41, Lo = 42, Io = 43, No = 44, Ma = 1040, $o = 1059, Ha = 1063, Pa = 1311, Ga = 1971, qa = 1984, ja = 1984, Ka = 1985, Da = 4550, za = 5999, Fa = 6999, Va = 7e3, Wa = 9041, Za = 9734, Ja = 9735, Ya = 9802, Xa = 1e4, Qa = 10001, tc = 10002, ec = 10003, nc = 10004, rc = 10005, oc = 10006, ic = 10007, sc = 10015, ac = 10030, cc = 10050, fc = 10096, lc = 13194, uc = 21e3, Oo = 22242, Ro = 23194, dc = 23195, hc = 24133, jn = 27235, pc = 3e4, gc = 30001, yc = 30002, wc = 30003, bc = 30004, mc = 30008, vc = 30009, Ec = 30015, xc = 30017, Ac = 30018, kc = 30023, Sc = 30024, _c = 30030, Tc = 30078, Bc = 30311, Lc = 30315, Ic = 30402, Nc = 30403, $c = 31922, Oc = 31923, Rc = 31924, Uc = 31925, Cc = 31989, Mc = 31990, Hc = 34550, Pc = {};
j(Pc, {
  getHex64: () => Kn,
  getInt: () => Uo,
  getSubscriptionId: () => Gc,
  matchEventId: () => qc,
  matchEventKind: () => Kc,
  matchEventPubkey: () => jc
});
function Kn(t, e) {
  let n = e.length + 3, r = t.indexOf(`"${e}":`) + n, o = t.slice(r).indexOf('"') + r + 1;
  return t.slice(o, o + 64);
}
function Uo(t, e) {
  let n = e.length, r = t.indexOf(`"${e}":`) + n + 3, o = t.slice(r), i = Math.min(o.indexOf(","), o.indexOf("}"));
  return parseInt(o.slice(0, i), 10);
}
function Gc(t) {
  let e = t.slice(0, 22).indexOf('"EVENT"');
  if (e === -1)
    return null;
  let n = t.slice(e + 7 + 1).indexOf('"');
  if (n === -1)
    return null;
  let r = e + 7 + 1 + n, o = t.slice(r + 1, 80).indexOf('"');
  if (o === -1)
    return null;
  let i = r + 1 + o;
  return t.slice(r + 1, i);
}
function qc(t, e) {
  return e === Kn(t, "id");
}
function jc(t, e) {
  return e === Kn(t, "pubkey");
}
function Kc(t, e) {
  return e === Uo(t, "kind");
}
var Dc = {};
j(Dc, {
  makeAuthEvent: () => zc
});
function zc(t, e) {
  return {
    kind: Oo,
    created_at: Math.floor(Date.now() / 1e3),
    tags: [
      ["relay", t],
      ["challenge", e]
    ],
    content: ""
  };
}
var Fc;
try {
  Fc = WebSocket;
} catch {
}
var Vc;
try {
  Vc = WebSocket;
} catch {
}
var Wc = {};
j(Wc, {
  BECH32_REGEX: () => Co,
  Bech32MaxSize: () => Dn,
  NostrTypeGuard: () => Zc,
  decode: () => $e,
  encodeBytes: () => Re,
  naddrEncode: () => nf,
  neventEncode: () => ef,
  noteEncode: () => Qc,
  nprofileEncode: () => tf,
  npubEncode: () => Xc,
  nsecEncode: () => Yc
});
var Zc = {
  isNProfile: (t) => /^nprofile1[a-z\d]+$/.test(t || ""),
  isNEvent: (t) => /^nevent1[a-z\d]+$/.test(t || ""),
  isNAddr: (t) => /^naddr1[a-z\d]+$/.test(t || ""),
  isNSec: (t) => /^nsec1[a-z\d]{58}$/.test(t || ""),
  isNPub: (t) => /^npub1[a-z\d]{58}$/.test(t || ""),
  isNote: (t) => /^note1[a-z\d]+$/.test(t || ""),
  isNcryptsec: (t) => /^ncryptsec1[a-z\d]+$/.test(t || "")
}, Dn = 5e3, Co = /[\x21-\x7E]{1,83}1[023456789acdefghjklmnpqrstuvwxyz]{6,}/;
function Jc(t) {
  const e = new Uint8Array(4);
  return e[0] = t >> 24 & 255, e[1] = t >> 16 & 255, e[2] = t >> 8 & 255, e[3] = t & 255, e;
}
function $e(t) {
  let { prefix: e, words: n } = Zt.decode(t, Dn), r = new Uint8Array(Zt.fromWords(n));
  switch (e) {
    case "nprofile": {
      let o = rn(r);
      if (!o[0]?.[0])
        throw new Error("missing TLV 0 for nprofile");
      if (o[0][0].length !== 32)
        throw new Error("TLV 0 should be 32 bytes");
      return {
        type: "nprofile",
        data: {
          pubkey: K(o[0][0]),
          relays: o[1] ? o[1].map((i) => ht.decode(i)) : []
        }
      };
    }
    case "nevent": {
      let o = rn(r);
      if (!o[0]?.[0])
        throw new Error("missing TLV 0 for nevent");
      if (o[0][0].length !== 32)
        throw new Error("TLV 0 should be 32 bytes");
      if (o[2] && o[2][0].length !== 32)
        throw new Error("TLV 2 should be 32 bytes");
      if (o[3] && o[3][0].length !== 4)
        throw new Error("TLV 3 should be 4 bytes");
      return {
        type: "nevent",
        data: {
          id: K(o[0][0]),
          relays: o[1] ? o[1].map((i) => ht.decode(i)) : [],
          author: o[2]?.[0] ? K(o[2][0]) : void 0,
          kind: o[3]?.[0] ? parseInt(K(o[3][0]), 16) : void 0
        }
      };
    }
    case "naddr": {
      let o = rn(r);
      if (!o[0]?.[0])
        throw new Error("missing TLV 0 for naddr");
      if (!o[2]?.[0])
        throw new Error("missing TLV 2 for naddr");
      if (o[2][0].length !== 32)
        throw new Error("TLV 2 should be 32 bytes");
      if (!o[3]?.[0])
        throw new Error("missing TLV 3 for naddr");
      if (o[3][0].length !== 4)
        throw new Error("TLV 3 should be 4 bytes");
      return {
        type: "naddr",
        data: {
          identifier: ht.decode(o[0][0]),
          pubkey: K(o[2][0]),
          kind: parseInt(K(o[3][0]), 16),
          relays: o[1] ? o[1].map((i) => ht.decode(i)) : []
        }
      };
    }
    case "nsec":
      return { type: e, data: r };
    case "npub":
    case "note":
      return { type: e, data: K(r) };
    default:
      throw new Error(`unknown prefix ${e}`);
  }
}
function rn(t) {
  let e = {}, n = t;
  for (; n.length > 0; ) {
    let r = n[0], o = n[1], i = n.slice(2, 2 + o);
    if (n = n.slice(2 + o), i.length < o)
      throw new Error(`not enough data to read on TLV ${r}`);
    e[r] = e[r] || [], e[r].push(i);
  }
  return e;
}
function Yc(t) {
  return Re("nsec", t);
}
function Xc(t) {
  return Re("npub", Z(t));
}
function Qc(t) {
  return Re("note", Z(t));
}
function Oe(t, e) {
  let n = Zt.toWords(e);
  return Zt.encode(t, n, Dn);
}
function Re(t, e) {
  return Oe(t, e);
}
function tf(t) {
  let e = zn({
    0: [Z(t.pubkey)],
    1: (t.relays || []).map((n) => et.encode(n))
  });
  return Oe("nprofile", e);
}
function ef(t) {
  let e;
  t.kind !== void 0 && (e = Jc(t.kind));
  let n = zn({
    0: [Z(t.id)],
    1: (t.relays || []).map((r) => et.encode(r)),
    2: t.author ? [Z(t.author)] : [],
    3: e ? [new Uint8Array(e)] : []
  });
  return Oe("nevent", n);
}
function nf(t) {
  let e = new ArrayBuffer(4);
  new DataView(e).setUint32(0, t.kind, !1);
  let n = zn({
    0: [et.encode(t.identifier)],
    1: (t.relays || []).map((r) => et.encode(r)),
    2: [Z(t.pubkey)],
    3: [new Uint8Array(e)]
  });
  return Oe("naddr", n);
}
function zn(t) {
  let e = [];
  return Object.entries(t).reverse().forEach(([n, r]) => {
    r.forEach((o) => {
      let i = new Uint8Array(o.length + 2);
      i.set([parseInt(n)], 0), i.set([o.length], 1), i.set(o, 2), e.push(i);
    });
  }), Se(...e);
}
var rf = {};
j(rf, {
  decrypt: () => of,
  encrypt: () => Mo
});
async function Mo(t, e, n) {
  const r = t instanceof Uint8Array ? K(t) : t, o = Jt.getSharedSecret(r, "02" + e), i = Ho(o);
  let s = Uint8Array.from(_t(16)), c = et.encode(n), a = go(i, s).encrypt(c), f = gt.encode(new Uint8Array(a)), l = gt.encode(new Uint8Array(s.buffer));
  return `${f}?iv=${l}`;
}
async function of(t, e, n) {
  const r = t instanceof Uint8Array ? K(t) : t;
  let [o, i] = n.split("?iv="), s = Jt.getSharedSecret(r, "02" + e), c = Ho(s), a = gt.decode(i), f = gt.decode(o), l = go(c, a).decrypt(f);
  return ht.decode(l);
}
function Ho(t) {
  return t.slice(1, 33);
}
var sf = {};
j(sf, {
  NIP05_REGEX: () => Fn,
  isNip05: () => af,
  isValid: () => lf,
  queryProfile: () => Po,
  searchDomain: () => ff,
  useFetchImplementation: () => cf
});
var Fn = /^(?:([\w.+-]+)@)?([\w_-]+(\.[\w_-]+)+)$/, af = (t) => Fn.test(t || ""), Ue;
try {
  Ue = fetch;
} catch {
}
function cf(t) {
  Ue = t;
}
async function ff(t, e = "") {
  try {
    const n = `https://${t}/.well-known/nostr.json?name=${e}`, r = await Ue(n, { redirect: "manual" });
    if (r.status !== 200)
      throw Error("Wrong response code");
    return (await r.json()).names;
  } catch {
    return {};
  }
}
async function Po(t) {
  const e = t.match(Fn);
  if (!e)
    return null;
  const [, n = "_", r] = e;
  try {
    const o = `https://${r}/.well-known/nostr.json?name=${n}`, i = await Ue(o, { redirect: "manual" });
    if (i.status !== 200)
      throw Error("Wrong response code");
    const s = await i.json(), c = s.names[n];
    return c ? { pubkey: c, relays: s.relays?.[c] } : null;
  } catch {
    return null;
  }
}
async function lf(t, e) {
  const n = await Po(e);
  return n ? n.pubkey === t : !1;
}
var uf = {};
j(uf, {
  parse: () => df
});
function df(t) {
  const e = {
    reply: void 0,
    root: void 0,
    mentions: [],
    profiles: [],
    quotes: []
  };
  let n, r;
  for (let o = t.tags.length - 1; o >= 0; o--) {
    const i = t.tags[o];
    if (i[0] === "e" && i[1]) {
      const [s, c, a, f, l] = i, u = {
        id: c,
        relays: a ? [a] : [],
        author: l
      };
      if (f === "root") {
        e.root = u;
        continue;
      }
      if (f === "reply") {
        e.reply = u;
        continue;
      }
      if (f === "mention") {
        e.mentions.push(u);
        continue;
      }
      n ? r = u : n = u, e.mentions.push(u);
      continue;
    }
    if (i[0] === "q" && i[1]) {
      const [s, c, a] = i;
      e.quotes.push({
        id: c,
        relays: a ? [a] : []
      });
    }
    if (i[0] === "p" && i[1]) {
      e.profiles.push({
        pubkey: i[1],
        relays: i[2] ? [i[2]] : []
      });
      continue;
    }
  }
  return e.root || (e.root = r || n || e.reply), e.reply || (e.reply = n || e.root), [e.reply, e.root].forEach((o) => {
    if (!o)
      return;
    let i = e.mentions.indexOf(o);
    if (i !== -1 && e.mentions.splice(i, 1), o.author) {
      let s = e.profiles.find((c) => c.pubkey === o.author);
      s && s.relays && (o.relays || (o.relays = []), s.relays.forEach((c) => {
        o.relays?.indexOf(c) === -1 && o.relays.push(c);
      }), s.relays = o.relays);
    }
  }), e.mentions.forEach((o) => {
    if (o.author) {
      let i = e.profiles.find((s) => s.pubkey === o.author);
      i && i.relays && (o.relays || (o.relays = []), i.relays.forEach((s) => {
        o.relays.indexOf(s) === -1 && o.relays.push(s);
      }), i.relays = o.relays);
    }
  }), e;
}
var hf = {};
j(hf, {
  fetchRelayInformation: () => gf,
  useFetchImplementation: () => pf
});
var Go;
try {
  Go = fetch;
} catch {
}
function pf(t) {
  Go = t;
}
async function gf(t) {
  return await (await fetch(t.replace("ws://", "http://").replace("wss://", "https://"), {
    headers: { Accept: "application/nostr+json" }
  })).json();
}
var yf = {};
j(yf, {
  fastEventHash: () => jo,
  getPow: () => qo,
  minePow: () => wf
});
function qo(t) {
  let e = 0;
  for (let n = 0; n < 64; n += 8) {
    const r = parseInt(t.substring(n, n + 8), 16);
    if (r === 0)
      e += 32;
    else {
      e += Math.clz32(r);
      break;
    }
  }
  return e;
}
function wf(t, e) {
  let n = 0;
  const r = t, o = ["nonce", n.toString(), e.toString()];
  for (r.tags.push(o); ; ) {
    const i = Math.floor((/* @__PURE__ */ new Date()).getTime() / 1e3);
    if (i !== r.created_at && (n = 0, r.created_at = i), o[1] = (++n).toString(), r.id = jo(r), qo(r.id) >= e)
      break;
  }
  return r;
}
function jo(t) {
  return K(
    Yt(et.encode(JSON.stringify([0, t.pubkey, t.created_at, t.kind, t.tags, t.content])))
  );
}
var bf = {};
j(bf, {
  finishRepostEvent: () => mf,
  getRepostedEvent: () => vf,
  getRepostedEventPointer: () => Ko
});
function mf(t, e, n, r) {
  return ct(
    {
      kind: Gn,
      tags: [...t.tags ?? [], ["e", e.id, n], ["p", e.pubkey]],
      content: t.content === "" ? "" : JSON.stringify(e),
      created_at: t.created_at
    },
    r
  );
}
function Ko(t) {
  if (t.kind !== Gn)
    return;
  let e, n;
  for (let r = t.tags.length - 1; r >= 0 && (e === void 0 || n === void 0); r--) {
    const o = t.tags[r];
    o.length >= 2 && (o[0] === "e" && e === void 0 ? e = o : o[0] === "p" && n === void 0 && (n = o));
  }
  if (e !== void 0)
    return {
      id: e[1],
      relays: [e[2], n?.[2]].filter((r) => typeof r == "string"),
      author: n?.[1]
    };
}
function vf(t, { skipVerification: e } = {}) {
  const n = Ko(t);
  if (n === void 0 || t.content === "")
    return;
  let r;
  try {
    r = JSON.parse(t.content);
  } catch {
    return;
  }
  if (r.id === n.id && !(!e && !Ht(r)))
    return r;
}
var Ef = {};
j(Ef, {
  NOSTR_URI_REGEX: () => Ce,
  parse: () => Af,
  test: () => xf
});
var Ce = new RegExp(`nostr:(${Co.source})`);
function xf(t) {
  return typeof t == "string" && new RegExp(`^${Ce.source}$`).test(t);
}
function Af(t) {
  const e = t.match(new RegExp(`^${Ce.source}$`));
  if (!e)
    throw new Error(`Invalid Nostr URI: ${t}`);
  return {
    uri: e[0],
    value: e[1],
    decoded: $e(e[1])
  };
}
var kf = {};
j(kf, {
  finishReactionEvent: () => Sf,
  getReactedEventPointer: () => _f
});
function Sf(t, e, n) {
  const r = e.tags.filter((o) => o.length >= 2 && (o[0] === "e" || o[0] === "p"));
  return ct(
    {
      ...t,
      kind: qn,
      tags: [...t.tags ?? [], ...r, ["e", e.id], ["p", e.pubkey]],
      content: t.content ?? "+"
    },
    n
  );
}
function _f(t) {
  if (t.kind !== qn)
    return;
  let e, n;
  for (let r = t.tags.length - 1; r >= 0 && (e === void 0 || n === void 0); r--) {
    const o = t.tags[r];
    o.length >= 2 && (o[0] === "e" && e === void 0 ? e = o : o[0] === "p" && n === void 0 && (n = o));
  }
  if (!(e === void 0 || n === void 0))
    return {
      id: e[1],
      relays: [e[2], n[2]].filter((r) => r !== void 0),
      author: n[1]
    };
}
var Tf = {};
j(Tf, {
  matchAll: () => Bf,
  regex: () => Vn,
  replaceAll: () => Lf
});
var Vn = () => new RegExp(`\\b${Ce.source}\\b`, "g");
function* Bf(t) {
  const e = t.matchAll(Vn());
  for (const n of e)
    try {
      const [r, o] = n;
      yield {
        uri: r,
        value: o,
        decoded: $e(o),
        start: n.index,
        end: n.index + r.length
      };
    } catch {
    }
}
function Lf(t, e) {
  return t.replaceAll(Vn(), (n, r) => e({
    uri: n,
    value: r,
    decoded: $e(r)
  }));
}
var If = {};
j(If, {
  channelCreateEvent: () => Nf,
  channelHideMessageEvent: () => Rf,
  channelMessageEvent: () => Of,
  channelMetadataEvent: () => $f,
  channelMuteUserEvent: () => Uf
});
var Nf = (t, e) => {
  let n;
  if (typeof t.content == "object")
    n = JSON.stringify(t.content);
  else if (typeof t.content == "string")
    n = t.content;
  else
    return;
  return ct(
    {
      kind: To,
      tags: [...t.tags ?? []],
      content: n,
      created_at: t.created_at
    },
    e
  );
}, $f = (t, e) => {
  let n;
  if (typeof t.content == "object")
    n = JSON.stringify(t.content);
  else if (typeof t.content == "string")
    n = t.content;
  else
    return;
  return ct(
    {
      kind: Bo,
      tags: [["e", t.channel_create_event_id], ...t.tags ?? []],
      content: n,
      created_at: t.created_at
    },
    e
  );
}, Of = (t, e) => {
  const n = [["e", t.channel_create_event_id, t.relay_url, "root"]];
  return t.reply_to_channel_message_event_id && n.push(["e", t.reply_to_channel_message_event_id, t.relay_url, "reply"]), ct(
    {
      kind: Lo,
      tags: [...n, ...t.tags ?? []],
      content: t.content,
      created_at: t.created_at
    },
    e
  );
}, Rf = (t, e) => {
  let n;
  if (typeof t.content == "object")
    n = JSON.stringify(t.content);
  else if (typeof t.content == "string")
    n = t.content;
  else
    return;
  return ct(
    {
      kind: Io,
      tags: [["e", t.channel_message_event_id], ...t.tags ?? []],
      content: n,
      created_at: t.created_at
    },
    e
  );
}, Uf = (t, e) => {
  let n;
  if (typeof t.content == "object")
    n = JSON.stringify(t.content);
  else if (typeof t.content == "string")
    n = t.content;
  else
    return;
  return ct(
    {
      kind: No,
      tags: [["p", t.pubkey_to_mute], ...t.tags ?? []],
      content: n,
      created_at: t.created_at
    },
    e
  );
}, Cf = {};
j(Cf, {
  EMOJI_SHORTCODE_REGEX: () => Do,
  matchAll: () => Mf,
  regex: () => Wn,
  replaceAll: () => Hf
});
var Do = /:(\w+):/, Wn = () => new RegExp(`\\B${Do.source}\\B`, "g");
function* Mf(t) {
  const e = t.matchAll(Wn());
  for (const n of e)
    try {
      const [r, o] = n;
      yield {
        shortcode: r,
        name: o,
        start: n.index,
        end: n.index + r.length
      };
    } catch {
    }
}
function Hf(t, e) {
  return t.replaceAll(Wn(), (n, r) => e({
    shortcode: n,
    name: r
  }));
}
var Pf = {};
j(Pf, {
  useFetchImplementation: () => Gf,
  validateGithub: () => qf
});
var Zn;
try {
  Zn = fetch;
} catch {
}
function Gf(t) {
  Zn = t;
}
async function qf(t, e, n) {
  try {
    return await (await Zn(`https://gist.github.com/${e}/${n}/raw`)).text() === `Verifying that I control the following Nostr public key: ${t}`;
  } catch {
    return !1;
  }
}
var ft = {};
j(ft, {
  decrypt: () => Qn,
  encrypt: () => Xn,
  getConversationKey: () => Jn,
  v2: () => Ff
});
var zo = 1, Fo = 65535;
function Jn(t, e) {
  const n = Jt.getSharedSecret(t, "02" + e).subarray(1, 33);
  return ha(Yt, n, "nip44-v2");
}
function Vo(t, e) {
  const n = pa(Yt, t, e, 76);
  return {
    chacha_key: n.subarray(0, 32),
    chacha_nonce: n.subarray(32, 44),
    hmac_key: n.subarray(44, 76)
  };
}
function Yn(t) {
  if (!Number.isSafeInteger(t) || t < 1)
    throw new Error("expected positive integer");
  if (t <= 32)
    return 32;
  const e = 1 << Math.floor(Math.log2(t - 1)) + 1, n = e <= 256 ? 32 : e / 8;
  return n * (Math.floor((t - 1) / n) + 1);
}
function jf(t) {
  if (!Number.isSafeInteger(t) || t < zo || t > Fo)
    throw new Error("invalid plaintext size: must be between 1 and 65535 bytes");
  const e = new Uint8Array(2);
  return new DataView(e.buffer).setUint16(0, t, !1), e;
}
function Kf(t) {
  const e = et.encode(t), n = e.length, r = jf(n), o = new Uint8Array(Yn(n) - n);
  return Se(r, e, o);
}
function Df(t) {
  const e = new DataView(t.buffer).getUint16(0), n = t.subarray(2, 2 + e);
  if (e < zo || e > Fo || n.length !== e || t.length !== 2 + Yn(e))
    throw new Error("invalid padding");
  return ht.decode(n);
}
function Wo(t, e, n) {
  if (n.length !== 32)
    throw new Error("AAD associated data must be 32 bytes");
  const r = Se(n, e);
  return Ie(Yt, t, r);
}
function zf(t) {
  if (typeof t != "string")
    throw new Error("payload must be a valid string");
  const e = t.length;
  if (e < 132 || e > 87472)
    throw new Error("invalid payload length: " + e);
  if (t[0] === "#")
    throw new Error("unknown encryption version");
  let n;
  try {
    n = gt.decode(t);
  } catch (i) {
    throw new Error("invalid base64: " + i.message);
  }
  const r = n.length;
  if (r < 99 || r > 65603)
    throw new Error("invalid data length: " + r);
  const o = n[0];
  if (o !== 2)
    throw new Error("unknown encryption version " + o);
  return {
    nonce: n.subarray(1, 33),
    ciphertext: n.subarray(33, -32),
    mac: n.subarray(-32)
  };
}
function Xn(t, e, n = _t(32)) {
  const { chacha_key: r, chacha_nonce: o, hmac_key: i } = Vo(e, n), s = Kf(t), c = mo(r, o, s), a = Wo(i, c, n);
  return gt.encode(Se(new Uint8Array([2]), n, c, a));
}
function Qn(t, e) {
  const { nonce: n, ciphertext: r, mac: o } = zf(t), { chacha_key: i, chacha_nonce: s, hmac_key: c } = Vo(e, n), a = Wo(c, r, n);
  if (!Ws(a, o))
    throw new Error("invalid MAC");
  const f = mo(i, s, r);
  return Df(f);
}
var Ff = {
  utils: {
    getConversationKey: Jn,
    calcPaddedLen: Yn
  },
  encrypt: Xn,
  decrypt: Qn
}, Vf = {};
j(Vf, {
  makeNwcRequestEvent: () => Zf,
  parseConnectionString: () => Wf
});
function Wf(t) {
  const { pathname: e, searchParams: n } = new URL(t), r = e, o = n.get("relay"), i = n.get("secret");
  if (!r || !o || !i)
    throw new Error("invalid connection string");
  return { pubkey: r, relay: o, secret: i };
}
async function Zf(t, e, n) {
  const o = await Mo(e, t, JSON.stringify({
    method: "pay_invoice",
    params: {
      invoice: n
    }
  })), i = {
    kind: Ro,
    created_at: Math.round(Date.now() / 1e3),
    content: o,
    tags: [["p", t]]
  };
  return ct(i, e);
}
var Jf = {};
j(Jf, {
  getZapEndpoint: () => Xf,
  makeZapReceipt: () => el,
  makeZapRequest: () => Qf,
  useFetchImplementation: () => Yf,
  validateZapRequest: () => tl
});
var tr;
try {
  tr = fetch;
} catch {
}
function Yf(t) {
  tr = t;
}
async function Xf(t) {
  try {
    let e = "", { lud06: n, lud16: r } = JSON.parse(t.content);
    if (n) {
      let { words: s } = Zt.decode(n, 1e3), c = Zt.fromWords(s);
      e = ht.decode(c);
    } else if (r) {
      let [s, c] = r.split("@");
      e = new URL(`/.well-known/lnurlp/${s}`, `https://${c}`).toString();
    } else
      return null;
    let i = await (await tr(e)).json();
    if (i.allowsNostr && i.nostrPubkey)
      return i.callback;
  } catch {
  }
  return null;
}
function Qf({
  profile: t,
  event: e,
  amount: n,
  relays: r,
  comment: o = ""
}) {
  if (!n)
    throw new Error("amount not given");
  if (!t)
    throw new Error("profile not given");
  let i = {
    kind: 9734,
    created_at: Math.round(Date.now() / 1e3),
    content: o,
    tags: [
      ["p", t],
      ["amount", n.toString()],
      ["relays", ...r]
    ]
  };
  return e && i.tags.push(["e", e]), i;
}
function tl(t) {
  let e;
  try {
    e = JSON.parse(t);
  } catch {
    return "Invalid zap request JSON.";
  }
  if (!Hn(e))
    return "Zap request is not a valid Nostr event.";
  if (!Ht(e))
    return "Invalid signature on zap request.";
  let n = e.tags.find(([i, s]) => i === "p" && s);
  if (!n)
    return "Zap request doesn't have a 'p' tag.";
  if (!n[1].match(/^[a-f0-9]{64}$/))
    return "Zap request 'p' tag is not valid hex.";
  let r = e.tags.find(([i, s]) => i === "e" && s);
  return r && !r[1].match(/^[a-f0-9]{64}$/) ? "Zap request 'e' tag is not valid hex." : e.tags.find(([i, s]) => i === "relays" && s) ? null : "Zap request doesn't have a 'relays' tag.";
}
function el({
  zapRequest: t,
  preimage: e,
  bolt11: n,
  paidAt: r
}) {
  let o = JSON.parse(t), i = o.tags.filter(([c]) => c === "e" || c === "p" || c === "a"), s = {
    kind: 9735,
    created_at: Math.round(r.getTime() / 1e3),
    content: "",
    tags: [...i, ["P", o.pubkey], ["bolt11", n], ["description", t]]
  };
  return e && s.tags.push(["preimage", e]), s;
}
var nl = {};
j(nl, {
  createRumor: () => Qo,
  createSeal: () => ti,
  createWrap: () => ei,
  unwrapEvent: () => ni,
  unwrapManyEvents: () => il,
  wrapEvent: () => mn,
  wrapManyEvents: () => ol
});
var rl = 2 * 24 * 60 * 60, Zo = () => Math.round(Date.now() / 1e3), Jo = () => Math.round(Zo() - Math.random() * rl), Yo = (t, e) => Jn(t, e), Xo = (t, e, n) => Xn(JSON.stringify(t), Yo(e, n)), Nr = (t, e) => JSON.parse(Qn(t.content, Yo(e, t.pubkey)));
function Qo(t, e) {
  const n = {
    created_at: Zo(),
    content: "",
    tags: [],
    ...t,
    pubkey: Y(e)
  };
  return n.id = Mt(n), n;
}
function ti(t, e, n) {
  return ct(
    {
      kind: _o,
      content: Xo(t, e, n),
      created_at: Jo(),
      tags: []
    },
    e
  );
}
function ei(t, e) {
  const n = ka();
  return ct(
    {
      kind: $o,
      content: Xo(t, n, e),
      created_at: Jo(),
      tags: [["p", e]]
    },
    n
  );
}
function mn(t, e, n) {
  const r = Qo(t, e), o = ti(r, e, n);
  return ei(o, n);
}
function ol(t, e, n) {
  if (!n || n.length === 0)
    throw new Error("At least one recipient is required.");
  const r = Y(e), o = [mn(t, e, r)];
  return n.forEach((i) => {
    o.push(mn(t, e, i));
  }), o;
}
function ni(t, e) {
  const n = Nr(t, e);
  return Nr(n, e);
}
function il(t, e) {
  let n = [];
  return t.forEach((r) => {
    n.push(ni(r, e));
  }), n.sort((r, o) => r.created_at - o.created_at), n;
}
var sl = {};
j(sl, {
  getToken: () => al,
  hashPayload: () => er,
  unpackEventFromToken: () => oi,
  validateEvent: () => li,
  validateEventKind: () => si,
  validateEventMethodTag: () => ci,
  validateEventPayloadTag: () => fi,
  validateEventTimestamp: () => ii,
  validateEventUrlTag: () => ai,
  validateToken: () => cl
});
var ri = "Nostr ";
async function al(t, e, n, r = !1, o) {
  const i = {
    kind: jn,
    tags: [
      ["u", t],
      ["method", e]
    ],
    created_at: Math.round((/* @__PURE__ */ new Date()).getTime() / 1e3),
    content: ""
  };
  o && i.tags.push(["payload", er(o)]);
  const s = await n(i);
  return (r ? ri : "") + gt.encode(et.encode(JSON.stringify(s)));
}
async function cl(t, e, n) {
  const r = await oi(t).catch((i) => {
    throw i;
  });
  return await li(r, e, n).catch((i) => {
    throw i;
  });
}
async function oi(t) {
  if (!t)
    throw new Error("Missing token");
  t = t.replace(ri, "");
  const e = ht.decode(gt.decode(t));
  if (!e || e.length === 0 || !e.startsWith("{"))
    throw new Error("Invalid token");
  return JSON.parse(e);
}
function ii(t) {
  return t.created_at ? Math.round((/* @__PURE__ */ new Date()).getTime() / 1e3) - t.created_at < 60 : !1;
}
function si(t) {
  return t.kind === jn;
}
function ai(t, e) {
  const n = t.tags.find((r) => r[0] === "u");
  return n ? n.length > 0 && n[1] === e : !1;
}
function ci(t, e) {
  const n = t.tags.find((r) => r[0] === "method");
  return n ? n.length > 0 && n[1].toLowerCase() === e.toLowerCase() : !1;
}
function er(t) {
  const e = Yt(et.encode(JSON.stringify(t)));
  return K(e);
}
function fi(t, e) {
  const n = t.tags.find((o) => o[0] === "payload");
  if (!n)
    return !1;
  const r = er(e);
  return n.length > 0 && n[1] === r;
}
async function li(t, e, n, r) {
  if (!Ht(t))
    throw new Error("Invalid nostr event, signature invalid");
  if (!si(t))
    throw new Error("Invalid nostr event, kind invalid");
  if (!ii(t))
    throw new Error("Invalid nostr event, created_at timestamp invalid");
  if (!ai(t, e))
    throw new Error("Invalid nostr event, url tag invalid");
  if (!ci(t, n))
    throw new Error("Invalid nostr event, method tag invalid");
  if (r && typeof r == "object" && Object.keys(r).length > 0 && !fi(t, r))
    throw new Error("Invalid nostr event, payload tag does not match request body hash");
  return !0;
}
const Pt = { decrypt: 0, encrypt: 0, ecdh: 0, verify: 0, bumps: 0, wakes: 0 }, zt = ft.v2;
try {
  const t = zt.decrypt, e = zt.encrypt, n = zt.utils.getConversationKey;
  zt.decrypt = (...r) => (Pt.decrypt++, t(...r)), zt.encrypt = (...r) => (Pt.encrypt++, e(...r)), zt.utils.getConversationKey = (...r) => (Pt.ecdh++, n(...r));
} catch {
}
const fl = (t) => (Pt.verify++, Ht(t)), ll = /* @__PURE__ */ new Set(["c", "dm", "u", "m", "t", "thread", "todos", "pinned", "proposals", "photos", "files", "groups", "topics", "members", "notifications", "settings", "log", "unverified", "events", "search", "home", "today", "calendar", "cal", "town", "places", "mentions", "about", "diagnostics", "me", "profile", "lock", "who", "info", "requests", "new", "description", "instructions", "note", "group", "app"]);
function nr(t = location.hash) {
  const e = t.replace(/^#\/?/, "").split("/").filter(Boolean);
  return e.length ? e.map((n, r) => r === 0 || ll.has(n) ? n : "·").join("/").slice(0, 60) : "home";
}
const rr = "belfry-taps";
let oe = (() => {
  try {
    return JSON.parse(localStorage.getItem(rr) || "[]");
  } catch {
    return [];
  }
})();
const ul = () => oe, dl = () => {
  oe = [];
  try {
    localStorage.removeItem(rr);
  } catch {
  }
};
let ne = 0, vn = null, $r = typeof PerformanceObserver == "function" && PerformanceObserver.supportedEntryTypes?.includes("longtask");
const pe = [];
if ($r)
  try {
    new PerformanceObserver((t) => {
      for (const e of t.getEntries())
        pe.push({ start: e.startTime, dur: e.duration }), pe.length > 200 && pe.shift();
    }).observe({ type: "longtask", buffered: !1 });
  } catch {
    $r = !1;
  }
function on() {
  const t = vn;
  if (!t || (vn = null, t.mo.disconnect(), clearTimeout(t.quiet), clearTimeout(t.stop), cancelAnimationFrame(t.frame), t.first === null)) return;
  const e = Math.max(t.longest, ...pe.filter((r) => r.start + r.dur >= t.t0 && r.start <= t.last).map((r) => r.dur)), n = {
    at: Date.now(),
    from: t.from,
    to: nr(),
    paint: t.paint === null ? null : Math.round(t.paint - t.t0),
    done: Math.round(Math.max(t.last, t.paint ?? t.last) - t.t0),
    longest: Math.round(e),
    ...Object.fromEntries(Object.entries(Pt).map(([r, o]) => [r, o - t.c0[r]]))
  };
  oe = [...oe, n].slice(-50);
  try {
    localStorage.setItem(rr, JSON.stringify(oe));
  } catch {
  }
}
function hl(t) {
  on();
  const e = { t0: t, from: nr(), c0: { ...Pt }, first: null, paint: null, last: t, longest: 0, mo: null, quiet: 0, frame: 0, prevFrame: performance.now(), stop: 0 }, n = () => {
    clearTimeout(e.quiet), e.quiet = window.setTimeout(on, 300);
  };
  e.mo = new MutationObserver(() => {
    const o = performance.now();
    e.last = o, e.first === null && (e.first = o, requestAnimationFrame(() => {
      e.paint = performance.now();
    })), n();
  }), e.mo.observe(document.body, { childList: !0, subtree: !0, characterData: !0, attributes: !0, attributeFilter: ["class", "style", "hidden", "aria-expanded", "aria-pressed", "open"] });
  const r = () => {
    const o = performance.now();
    e.longest = Math.max(e.longest, o - e.prevFrame - 16.7), e.prevFrame = o, e.frame = requestAnimationFrame(r);
  };
  e.frame = requestAnimationFrame(r), e.stop = window.setTimeout(on, 8e3), n(), vn = e;
}
typeof window < "u" && typeof document < "u" && (document.addEventListener("touchstart", () => {
}, { passive: !0 }), addEventListener("pointerdown", (t) => {
  ne = t.timeStamp || performance.now();
}, { capture: !0, passive: !0 }), addEventListener("click", (t) => {
  const e = ne && t.timeStamp - ne < 1500 ? ne : t.timeStamp || performance.now();
  ne = 0, hl(e);
}, { capture: !0 }), window.__perf = { counts: Pt, taps: ul, clear: dl, screenKind: nr });
const ui = 13, pl = /^[0-9a-f]{64}$/, q = (t) => typeof t == "string" && pl.test(t);
function yt(t) {
  if (!t || typeof t != "object") return !1;
  const e = t;
  if (!q(e.pubkey) || !q(e.id) || typeof e.sig != "string" || !Number.isInteger(e.created_at) || !Number.isInteger(e.kind) || typeof e.content != "string" || !Array.isArray(e.tags)) return !1;
  try {
    if (Mt(e) !== e.id) return !1;
    const n = e.id + e.sig;
    return he.has(n) ? !0 : fl({ ...e }) ? (he.size >= 2e4 && he.clear(), he.add(n), !0) : !1;
  } catch {
    return !1;
  }
}
const he = /* @__PURE__ */ new Set();
function or(t) {
  if (!t || typeof t != "object") throw new Error("the rumor is not an event");
  const e = t;
  if (!q(e.pubkey)) throw new Error("the rumor has no author");
  if (!Number.isInteger(e.created_at) || !Number.isInteger(e.kind) || typeof e.content != "string" || !Array.isArray(e.tags) || !e.tags.every((r) => Array.isArray(r) && r.every((o) => typeof o == "string"))) throw new Error("the rumor is not an event");
  const n = {};
  for (const [r, o] of Object.entries(e)) r !== "id" && r !== "sig" && (n[r] = o);
  return { ...n, id: Mt(n) };
}
const gl = (t) => ({ id: t.id, pubkey: t.pubkey, created_at: t.created_at, kind: t.kind, tags: t.tags, content: t.content }), Or = (t) => JSON.stringify(gl(t));
function di(t, e, n) {
  const r = { kind: e.kind, created_at: e.created_at, tags: e.tags, content: e.content, pubkey: Y(t) };
  return r.id = Mt(r), r.sig = K(Ft.sign(r.id, t, n ?? _t(32))), r;
}
const yl = 8570, It = 8571, Me = 8572, wl = 20, hi = 6e4, bl = 4e4, Ee = 900, ml = 300, vl = /^[1-9][0-9]{0,8}$/, El = (t) => new TextEncoder().encode(t).length, pi = (t, e) => t.tags.filter((n) => n[0] === e && typeof n[1] == "string").map((n) => n[1]), Rr = (t, e) => {
  const n = pi(t, e);
  return n.length === 1 ? n[0] : void 0;
}, gi = (t, e) => ft.v2.utils.getConversationKey(t, e), yi = () => Math.floor(Date.now() / 1e3), xl = (t, e) => t?.nonce?.(e);
function Al(t, e) {
  if (!yt(t) || t.kind !== yl || t.pubkey !== e || t.content !== "") return null;
  const n = Rr(t, "p"), r = Rr(t, "n"), o = pi(t, "prev");
  if (!q(n) || !r || !vl.test(r)) return null;
  const i = Number(r);
  if (i === 1 ? o.length !== 0 : o.length !== 1 || !q(o[0])) return null;
  const s = [], c = [];
  for (const a of t.tags) {
    if (a[0] !== "device") continue;
    if (!q(a[1]) || a.length > 3 || a[2] === "self" && a[1] !== n) return null;
    if (a.length === 3 && a[2] !== "reader" && a[2] !== "self") continue;
    const f = a[2] === "reader" ? c : s;
    if (s.includes(a[1]) || c.includes(a[1])) return null;
    f.push(a[1]);
  }
  return s.length > wl || t.tags.some((a) => a[0] === "device" && a[2] === "self") && s.length !== 1 ? null : { id: t.id, account: n, n: i, ...i > 1 ? { prev: o[0] } : {}, devices: s, readers: c, created_at: t.created_at };
}
const kl = (t) => [...t.devices, ...t.readers], Sl = (t, e, n, r, o = 0) => {
  if (El(Or(e)) > bl) throw new Error("the message is too long to encrypt");
  return di(t, { kind: ui, created_at: r?.sealAt ?? r?.at ?? yi(), tags: [], content: ft.v2.encrypt(Or(e), gi(t, n), xl(r, o)) }, r?.aux);
};
function _l(t, e, n, r, o, i = []) {
  const s = or(e);
  return { kind: Me, created_at: o?.at ?? yi(), tags: [["h", r], ["d", n], ...[...new Set(i)].filter(q).map((c) => ["p", c])], content: JSON.stringify(Sl(t, s, n, o, 0)) };
}
function Tl(t, e) {
  let n;
  try {
    n = JSON.parse(e);
  } catch {
    throw new Error("the seal is not an event");
  }
  if (!yt(n) || n.kind !== ui) throw new Error("the seal is not signed");
  let r;
  try {
    r = or(JSON.parse(ft.v2.decrypt(n.content, gi(Z(t), n.pubkey))));
  } catch {
    throw new Error("the seal does not open with this key");
  }
  return { seal: n, rumor: r };
}
function Bl(t, e, n = Me) {
  if (!yt(e) || e.kind !== n) throw new Error("not a message");
  return Tl(t, e.content);
}
const ir = 1985, ce = "belfry/device", sr = "member-device", ar = 30 * 86400, cr = 37 * 86400, He = "group", Pe = "thread", fe = "g:", Ge = (t, e) => ft.v2.utils.getConversationKey(t, e), qe = (t, e) => t.tags.filter((n) => n[0] === e), G = (t, e) => {
  const n = qe(t, e);
  return n.length === 1 ? n[0][1] : void 0;
}, fr = /^[1-9][0-9]{0,8}$/, wi = (t, e) => t?.nonce?.(e), Qt = () => Math.floor(Date.now() / 1e3), En = (t, e) => t.id < e.id ? -1 : t.id > e.id ? 1 : 0, je = (t) => Y(Z(t)), Ll = (t, e, n, r, o) => ({
  kind: ir,
  created_at: o,
  content: "",
  tags: [["L", ce], ["l", sr, ce], ["p", t], ["device", e], ["list", t, String(n)], ["h", r]]
});
function xe(t, e) {
  if (!yt(t) || t.kind !== ir || t.pubkey !== e || G(t, "L") !== ce || !t.tags.some((s) => s[0] === "l" && s[1] === sr && s[2] === ce)) return "proof";
  const n = G(t, "p"), r = G(t, "device"), o = G(t, "h"), i = qe(t, "list");
  return !q(n) || !q(r) || !o || i.length !== 1 || i[0][1] !== n || !fr.test(i[0][2] ?? "") ? "proof" : { id: t.id, account: n, device: r, group: o, listN: Number(i[0][2]), at: t.created_at };
}
const Ke = (t) => ["proof", JSON.stringify(t)];
function lr(t) {
  const e = qe(t, "proof");
  if (e.length === 1)
    try {
      return JSON.parse(e[0][1]);
    } catch {
      return;
    }
}
function Il(t, e, n) {
  return !yt(t) || t.kind !== 39002 && t.kind !== 39001 || t.pubkey !== e || G(t, "d") !== n ? null : new Set(t.tags.filter((r) => r[0] === "p" && q(r[1])).map((r) => r[1]));
}
function De(t, e, n, r, o, i) {
  const s = xe(t, i.belfry);
  if (typeof s == "string") return s;
  if (s.device !== e) return "proof_device";
  if (s.account !== n) return "proof_account";
  if (s.group !== r) return "proof_group";
  if (s.at > o + Ee || o - s.at > cr) return "proof_old";
  const c = i.knownListN?.(n, o);
  return c !== void 0 && s.listN < c ? "proof_behind" : i.members.has(n) ? s : "not_member";
}
const bi = (t) => JSON.stringify(t);
function mi(t, e, n, r, o = 0) {
  const i = {};
  let s = o;
  for (const c of [...new Set(n)].sort()) i[c] = ft.v2.encrypt(e, Ge(t, c), wi(r, s++));
  return i;
}
const Nl = (t) => K(t?.oneTime ?? _t(32));
function vi(t, e, n, r, o, i, s, c) {
  const a = je(n), f = Y(t), l = c?.at ?? Qt(), u = [["h", e], ["d", a], ["n", String(r)], ...o ? [["prev", o]] : []], y = di(t, { kind: It, created_at: l, tags: u, content: "" }, c?.aux), h = JSON.stringify({ ...mi(t, bi({ k: n, K: a, h: e, n: r }), i, c), maker: f, declare: y });
  if (new TextEncoder().encode(h).length > hi) throw new Error("too many devices for one announcement");
  return { kind: It, created_at: l, content: h, tags: [["h", e], ["d", a], ["role", He], ["n", String(r)], ...o ? [["prev", o]] : [], ["maker", f], Ke(s)] };
}
function xn(t, e, n, r = Qt()) {
  if (!yt(t) || t.kind !== It || G(t, "role") !== He) return "shape";
  const o = G(t, "h"), i = G(t, "d"), s = G(t, "n"), c = G(t, "prev"), a = G(t, "maker");
  if (o !== e || !q(i) || !fr.test(s ?? "") || !q(a) || c !== void 0 && !q(c)) return "shape";
  const f = Number(s);
  if (f === 1 != (c === void 0)) return "shape";
  if (t.created_at > r + Ee) return "future";
  let l;
  try {
    l = JSON.parse(t.content);
  } catch {
    return "shape";
  }
  if (!l || typeof l != "object" || l.maker !== a) return "shape";
  const u = l.declare;
  if (!yt(u) || u.kind !== It || u.pubkey !== a || G(u, "h") !== o || G(u, "d") !== i || G(u, "n") !== s || G(u, "prev") !== c || u.created_at > r + Ee) return "declare";
  const y = De(lr(t), a, t.pubkey, e, u.created_at, n);
  if (typeof y == "string") return y;
  const h = Object.keys(l).filter(q).sort();
  return { id: t.id, group: e, Gp: i, n: f, ...c ? { prev: c } : {}, maker: a, account: t.pubkey, at: u.created_at, devices: h };
}
const $l = (t, e) => {
  const n = [...new Set(e)].sort();
  return n.length === t.devices.length && n.every((r, o) => r === t.devices[o]);
};
function An(t, e, n) {
  let r;
  try {
    r = JSON.parse(e.content);
  } catch {
    throw new Error("entry");
  }
  const o = r[Y(t)];
  if (typeof o != "string") return null;
  let i;
  try {
    i = JSON.parse(ft.v2.decrypt(o, Ge(t, n.maker)));
  } catch {
    throw new Error("entry");
  }
  if (!q(i.k) || i.K !== n.Gp || i.h !== n.group || i.n !== n.n || je(i.k) !== n.Gp) throw new Error("entry");
  return { Gs: i.k, Gp: n.Gp, group: n.group, n: n.n };
}
function Ei(t, e = []) {
  if (!t.length) return null;
  const n = /* @__PURE__ */ new Map(), r = new Set(e);
  for (const s of t) (s.n === 1 || r.has(s.id)) && n.set(s.id, s);
  for (let s = !0; s; ) {
    s = !1;
    for (const c of t) {
      if (n.has(c.id) || !c.prev) continue;
      const a = n.get(c.prev);
      (a && a.n === c.n - 1 || !a && r.has(c.prev)) && (n.set(c.id, c), s = !0);
    }
  }
  const o = n.size ? [...n.values()] : t, i = Math.max(...o.map((s) => s.n));
  return o.filter((s) => s.n === i).sort(En)[0];
}
const xi = (t, e = Qt()) => e - t.at > cr;
function Ai(t, e, n = Qt()) {
  if (!t) return ["no_key"];
  const r = new Set(e), o = new Set(t.devices), i = [];
  return n - t.at >= ar && i.push("old"), [...r].some((s) => !o.has(s)) && i.push("device_added"), [...o].some((s) => !r.has(s)) && i.push("device_removed"), i;
}
function Rt(t, e, n, r, o, i, s) {
  const c = je(n), a = Y(t), f = i?.at ?? Qt(), l = bi({ k: n, K: c, h: e }), u = {};
  r.group && (u[fe + r.group.Gp] = ft.v2.encrypt(l, Ge(t, r.group.Gp), wi(i, 0))), Object.assign(u, mi(t, l, r.devices, i, 1));
  const y = JSON.stringify({ ...u, maker: a });
  if (new TextEncoder().encode(y).length > hi) throw new Error("too many devices for one envelope");
  return {
    kind: It,
    created_at: f,
    content: y,
    tags: [
      ["h", e],
      ["d", c],
      ["role", Pe],
      ["maker", a],
      ...r.group ? [["for", r.group.id, r.group.Gp, String(r.group.n)]] : [],
      ...s ? [["prev-thread", s]] : [],
      Ke(o)
    ]
  };
}
function ki(t, e, n, r = Qt()) {
  if (!yt(t) || t.kind !== It || G(t, "role") !== Pe) return "shape";
  const o = G(t, "d"), i = G(t, "maker"), s = G(t, "prev-thread");
  if (G(t, "h") !== e || !q(o) || !q(i) || s !== void 0 && !q(s)) return "shape";
  const c = qe(t, "for");
  if (c.length > 1 || c[0] && (!c[0][1] || !q(c[0][2]) || !fr.test(c[0][3] ?? ""))) return "shape";
  if (t.created_at > r + Ee) return "future";
  let a;
  try {
    a = JSON.parse(t.content);
  } catch {
    return "shape";
  }
  if (!a || typeof a != "object" || a.maker !== i) return "shape";
  const f = Object.keys(a).filter((u) => u.startsWith(fe));
  if (f.length > 1 || f[0] && (!c[0] || f[0] !== fe + c[0][2]) || c[0] && !f[0]) return "shape";
  const l = De(lr(t), i, t.pubkey, e, t.created_at, n);
  return typeof l == "string" ? l : {
    id: t.id,
    thread: e,
    Tp: o,
    maker: i,
    account: t.pubkey,
    at: t.created_at,
    ...c[0] ? { for: { group: c[0][1], Gp: c[0][2], n: Number(c[0][3]) }, gEntry: f[0] } : {},
    ...s ? { prevThread: s } : {},
    devices: Object.keys(a).filter(q).sort()
  };
}
function kn(t, e, n) {
  let r;
  try {
    r = JSON.parse(t.content);
  } catch {
    throw new Error("entry");
  }
  let o, i;
  if ("device" in n)
    i = n.device, o = r[Y(n.device)];
  else {
    if (!e.for || e.for.Gp !== n.group.Gp || e.for.group !== n.group.group) return null;
    i = Z(n.group.Gs), o = r[fe + n.group.Gp];
  }
  if (typeof o != "string") return null;
  let s;
  try {
    s = JSON.parse(ft.v2.decrypt(o, Ge(i, e.maker)));
  } catch {
    throw new Error("entry");
  }
  if (!q(s.k) || s.K !== e.Tp || s.h !== e.thread || je(s.k) !== e.Tp) throw new Error("entry");
  return { Ts: s.k, Tp: e.Tp, thread: e.thread };
}
function ge(t) {
  const e = /* @__PURE__ */ new Map();
  for (const r of t) if (r.prevThread) {
    const o = e.get(r.prevThread) ?? [];
    o.push(r), e.set(r.prevThread, o);
  }
  if (!t.some((r) => !r.prevThread)) return null;
  let n = t.filter((r) => !r.prevThread).sort(En)[0].Tp;
  for (let r = 0; r < t.length; r++) {
    const o = (e.get(n) ?? []).filter((i) => i.Tp !== n).sort(En)[0];
    if (!o) break;
    n = o.Tp;
  }
  return n;
}
function Si(t, e, n, r, o, i, s = []) {
  const c = _l(t, e, n, r, i);
  return { ...c, tags: [...c.tags, ...s, Ke(o)] };
}
function _i(t, e, n, r) {
  if (!yt(e) || e.kind !== Me || G(e, "h") !== n) return "shape";
  let o;
  try {
    o = Bl(t, e);
  } catch {
    return "entry";
  }
  if (e.pubkey !== o.rumor.pubkey || G(o.rumor, "h") !== n || o.rumor.created_at > e.created_at + ml) return "shape";
  const i = De(lr(e), o.seal.pubkey, o.rumor.pubkey, n, e.created_at, r);
  return typeof i == "string" ? i : o;
}
const Xl = /* @__PURE__ */ Object.freeze(/* @__PURE__ */ Object.defineProperty({
  __proto__: null,
  G_ENTRY: fe,
  LABEL: ir,
  LABEL_MEMBER: sr,
  LABEL_NS: ce,
  ROLE_GROUP: He,
  ROLE_THREAD: Pe,
  ROTATE_AGE: ar,
  STALE: cr,
  checkAnnouncement: xn,
  checkProof: De,
  checkThreadEnvelope: ki,
  currentGroupKey: Ei,
  currentThreadKey: ge,
  entriesMatch: $l,
  groupAnnouncement: vi,
  isStale: xi,
  membersOf: Il,
  newGroupSecret: Nl,
  openAnnouncement: An,
  openThreadEnvelope: kn,
  proofTag: Ke,
  proofTemplate: Ll,
  readProof: xe,
  readThreadMessage: _i,
  rotationDue: Ai,
  threadEnvelope: Rt,
  threadMessage: Si
}, Symbol.toStringTag, { value: "Module" })), pt = (t) => !!t && t.startsWith("pod-apply-"), ur = (t) => !!t && t.startsWith("pod-hosts-"), Ur = (t) => pt(t) || ur(t), Ol = /* @__PURE__ */ new Set([1069]), Cr = "enc-gk";
class Ae extends Error {
  constructor() {
    super("held: the hosts have no key yet");
  }
}
const ke = (t) => /(^|\D)(403|404)(\D|$)|not_member/.test(String(t?.message ?? t));
class Rl {
  constructor(e) {
    rt(this, "s", { g: {}, t: {}, held: {}, labels: {} });
    rt(this, "loaded", null);
    rt(this, "busy", /* @__PURE__ */ new Map());
    this.io = e;
  }
  /** everything this engine makes is dated by IO's clock */
  at() {
    return { at: this.io.now() };
  }
  load() {
    return this.loaded ?? (this.loaded = this.io.load(Cr).then((e) => {
      e && typeof e == "object" && (this.s = { g: e.g ?? {}, t: e.t ?? {}, held: e.held ?? {}, labels: e.labels ?? {} });
    }));
  }
  save() {
    return this.io.save(Cr, this.s);
  }
  /** one at a time per name (two tabs aside: the relay's tie rule settles those) */
  once(e, n) {
    const r = this.busy.get(e);
    if (r) return r;
    const o = n().finally(() => this.busy.delete(e));
    return this.busy.set(e, o), o;
  }
  // ---- trust and labels ---------------------------------------------------------------------------
  /** The members a group's labels are checked against. A participant can't read the hosts group's
   *  39002: the hosts are the admins of its own thread, kept in the thread's 39002 (VIA). */
  trust(e, n) {
    const r = this.io.members(e) ?? (n ? this.io.members(n) : void 0);
    return r ? { belfry: this.io.belfry(), members: r, knownListN: (o, i) => this.io.knownListN(o, i) } : null;
  }
  /** My device's label in GROUP: kept, asked again when 30 days old (a reader refuses one over 37 days before what it proves). */
  async myLabel(e) {
    const n = this.s.labels[e], r = n && xe(n, this.io.belfry()), o = this.io.knownListN(this.io.me(), this.io.now());
    if (n && r && typeof r != "string" && this.io.now() - n.created_at < ar && (o === void 0 || r.listN >= o)) return n;
    const i = await this.io.label(e), s = xe(i, this.io.belfry());
    if (typeof s == "string" || s.device !== this.io.device.pub || s.group !== e || s.account !== this.io.me()) throw new Error("proof: the belfry’s label is not for this device");
    return this.s.labels[e] = i, await this.save(), i;
  }
  /** a read said proof_behind for my own label: ask again next time */
  dropLabel(e) {
    delete this.s.labels[e], this.save();
  }
  // ---- the group key (§5) ----------------------------------------------------------------------------
  announcements(e, n) {
    const r = this.trust(e, n);
    if (!r) return null;
    const o = /* @__PURE__ */ new Map(), i = [];
    for (const s of this.io.events(e, [It])) {
      if (!s.tags.some((a) => a[0] === "role" && a[1] === He)) continue;
      const c = xn(s, e, r, this.io.now());
      typeof c != "string" && (i.push(c), o.set(c.id, s));
    }
    return { valid: i, raw: o };
  }
  /** The current group key of HOSTS and, when this device has its entry, its secret (held). */
  current(e, n) {
    var c, a;
    const r = this.announcements(e, n);
    if (!r) return null;
    const o = this.s.g[e] ?? [], i = Ei(r.valid, o.map((f) => f.ann));
    if (!i) return null;
    let s = o.find((f) => f.Gp === i.Gp);
    if (!s)
      try {
        const f = An(this.io.device.secret, r.raw.get(i.id), i);
        f && (s = { Gs: f.Gs, Gp: f.Gp, n: f.n, ann: i.id }, ((c = this.s.g)[e] ?? (c[e] = [])).push(s), this.save());
      } catch {
      }
    for (const f of r.valid) if (f.id !== i.id && !o.some((l) => l.Gp === f.Gp))
      try {
        const l = An(this.io.device.secret, r.raw.get(f.id), f);
        l && (((a = this.s.g)[e] ?? (a[e] = [])).push({ Gs: l.Gs, Gp: l.Gp, n: l.n, ann: f.id }), this.save());
      } catch {
      }
    return { a: i, key: s };
  }
  groupSecret(e, n) {
    return this.s.g[e]?.find((r) => r.Gp === n);
  }
  /** §5 rotation, by a member's device: when due, after a random wait, only if nobody did it meanwhile.
   *  Returns why it rotated ([] when not). DEVICES: every member's current devices. */
  rotate(e) {
    return this.once("rotate:" + e, async () => {
      var h;
      await this.io.settle?.(e);
      const n = this.io.members(e);
      if (!n?.has(this.io.me())) return [];
      const r = await this.io.devicesOf([...n]);
      if (!r || !r.includes(this.io.device.pub)) return [];
      const o = this.current(e), i = Ai(o?.a ?? null, r, this.io.now());
      if (!i.length) return [];
      if (await this.io.wait(Math.floor(Math.random() * 2e4)), await this.io.refresh(e), (this.current(e)?.a.id ?? null) !== (o?.a.id ?? null)) return [];
      const c = await this.myLabel(e), a = this.io.members(e);
      if (this.io.settled?.(e) === !1 || a?.size !== n.size || [...n].some((g) => !a.has(g))) return [];
      const f = K(_t(32)), l = (o?.a.n ?? 0) + 1, u = vi(this.io.device.secret, e, f, l, o?.a.id, r, c, this.at()), y = await this.io.publish(u);
      return ((h = this.s.g)[e] ?? (h[e] = [])).push({ Gs: f, Gp: Y(Z(f)), n: l, ann: y.id }), await this.save(), i;
    });
  }
  // ---- the thread key (§6) ----------------------------------------------------------------------------
  threadEnvelopes(e) {
    const n = this.trust(e);
    if (!n) return null;
    const r = /* @__PURE__ */ new Map(), o = [];
    for (const i of this.io.events(e, [It])) {
      if (!i.tags.some((c) => c[0] === "role" && c[1] === Pe)) continue;
      const s = ki(i, e, n, this.io.now());
      typeof s != "string" && (o.push(s), r.set(s.id, i));
    }
    return { valid: o, raw: r };
  }
  /** Open every envelope of THREAD this device can (its own entry, or a hosts' key it holds). */
  openThread(e) {
    var i;
    const n = this.threadEnvelopes(e);
    if (!n) return [];
    const r = (i = this.s.t)[e] ?? (i[e] = []);
    let o = !1;
    for (const s of n.valid) {
      if (r.some((f) => f.Tp === s.Tp)) continue;
      const c = n.raw.get(s.id);
      let a = null;
      try {
        a = kn(c, s, { device: this.io.device.secret });
      } catch {
      }
      if (!a && s.for) {
        let f = this.groupSecret(s.for.group, s.for.Gp);
        if (!f && ur(s.for.group) && (this.current(s.for.group), f = this.groupSecret(s.for.group, s.for.Gp)), f) try {
          a = kn(c, s, { group: { Gs: f.Gs, Gp: f.Gp, group: s.for.group, n: f.n } });
        } catch {
        }
      }
      a && (r.push({ Ts: a.Ts, Tp: a.Tp, at: s.at }), o = !0);
    }
    return o && this.save(), n.valid;
  }
  /** The thread's current key this device holds, or null. */
  threadKey(e) {
    const n = this.openThread(e), r = ge(n);
    return r && this.s.t[e]?.find((o) => o.Tp === r) || null;
  }
  isHeld(e) {
    return !!this.s.held[e];
  }
  /** One more message for a held thread: kept after what already waits, sent by retryHeld in that order. */
  async holdMore(e, n) {
    const r = this.s.held[e];
    return r ? (r.rumors = [...r.rumors, n], await this.save(), !0) : !1;
  }
  /** §4 step 5, the starter (here: the applicant). With the hosts' current key: one envelope with
   *  g: and the own devices, then the first messages. With none (or a stale one): held: an envelope
   *  for the own devices only, the messages kept on the device until the key exists (retryHeld). */
  startThread(e, n, r, o) {
    return this.once("start:" + e, async () => {
      if (this.threadKey(e)) {
        if (this.isHeld(e)) throw new Ae();
        return this.sendAll(e, n, r, o);
      }
      for (let i = 0; ; i++)
        try {
          await this.myLabel(e);
          break;
        } catch (s) {
          if (!ke(s)) throw s;
          if (i >= 2)
            return this.s.held[e] = { hosts: n, link: r, rumors: o, since: this.io.now(), start: !0 }, await this.save(), "held";
          await this.io.wait(2e3 + i * 1e3), await this.io.refresh(e).catch(() => {
          });
        }
      return this.startThreadNow(e, n, r, o);
    });
  }
  async startThreadNow(e, n, r, o) {
    var i;
    {
      const s = await this.io.ownDevices(), c = [.../* @__PURE__ */ new Set([...s ?? [], this.io.device.pub])], a = await this.hostsKeyForStarter(n, e), f = K(_t(32)), l = await this.io.publish(Rt(this.io.device.secret, e, f, { group: a ?? void 0, devices: c }, await this.myLabel(e), this.at()));
      return ((i = this.s.t)[e] ?? (i[e] = [])).push({ Ts: f, Tp: Y(Z(f)), at: l.created_at }), a ? (await this.save(), this.sendAll(e, n, r, o)) : (this.s.held[e] = { hosts: n, link: r, rumors: o, since: this.io.now() }, await this.save(), "held");
    }
  }
  /** The first messages, in order. One that can't go now (who is in the group isn't settled, the signer): it and the ones after it are kept
   *  here for retryHeld ('held'); never lost, never sent twice. */
  async sendAll(e, n, r, o) {
    for (const [i, s] of o.entries())
      try {
        await this.send(s);
      } catch {
        return this.s.held[e] = { hosts: n, link: r, rumors: o.slice(i), since: this.io.now() }, await this.save(), "held";
      }
    return await this.io.answersSent(r), "sent";
  }
  /** The hosts' key a starter may wrap for: valid, current among what the belfry serves, not stale. */
  async hostsKeyForStarter(e, n) {
    const r = await this.io.groupKey(e);
    if ("no_key" in r) return null;
    const o = this.trust(e, n);
    if (!o) return null;
    const i = xn(r.announcement, e, o, this.io.now());
    return typeof i == "string" || xi(i, this.io.now()) || r.stale ? null : { id: e, Gp: i.Gp, n: i.n };
  }
  /** §6 held → held_wrapped: on open and every 15 minutes while open. */
  retryHeld() {
    return this.once("held", async () => {
      const e = [];
      for (const [n, r] of Object.entries(this.s.held)) {
        if (r.start) {
          try {
            await this.myLabel(n);
          } catch (s) {
            if (ke(s)) continue;
            throw s;
          }
          delete this.s.held[n], await this.save();
          try {
            await this.startThreadNow(n, r.hosts, r.link, r.rumors) === "sent" && e.push(n);
          } catch (s) {
            throw this.s.t[n]?.length || (this.s.held[n] = r, await this.save()), s;
          }
          continue;
        }
        const o = this.threadKey(n);
        if (!o) continue;
        const i = await this.hostsKeyForStarter(r.hosts, n).catch(() => null);
        i && (await this.io.publish(Rt(this.io.device.secret, n, o.Ts, { group: i, devices: [] }, await this.myLabel(n), this.at())), delete this.s.held[n], await this.save(), await this.sendAll(n, r.hosts, r.link, r.rumors) === "sent" && e.push(n));
      }
      return e;
    });
  }
  /** §6 "When the group key changes", by any member's device of the hosts group, for every thread
   *  this device holds a key of that names HOSTS: a device added → the same key wrapped for the new
   *  G; a device removed → a new thread key (prev-thread) for the new G and the participant's devices. */
  settleThreads(e, n) {
    return this.once("settle:" + e, async () => {
      await this.io.settle?.(e);
      const r = this.current(e);
      if (!r?.key) return 0;
      let o = 0;
      for (const i of n) {
        const s = this.openThread(i), c = ge(s), a = c && this.s.t[i]?.find((h) => h.Tp === c);
        if (!a || this.s.held[i] || s.some((h) => h.Tp === a.Tp && h.for?.Gp === r.a.Gp)) continue;
        await this.io.settle?.(i);
        const f = s.filter((h) => h.Tp === a.Tp && h.for).sort((h, g) => g.at - h.at)[0], l = f?.for && this.announcements(e)?.valid.find((h) => h.Gp === f.for.Gp), u = !!l && l.devices.some((h) => !r.a.devices.includes(h)), y = { group: { id: e, Gp: r.a.Gp, n: r.a.n }, devices: [] };
        if (u) {
          const h = this.io.members(i), g = this.io.members(e), d = h && g ? [...h].filter((S) => !g.has(S)) : null, p = d ? await this.io.devicesOf(d) : null;
          if (!p) continue;
          const w = K(_t(32)), v = await this.io.publish(Rt(this.io.device.secret, i, w, { ...y, devices: p }, await this.myLabel(i), this.at(), a.Tp));
          this.s.t[i].push({ Ts: w, Tp: Y(Z(w)), at: v.created_at }), await this.save();
        } else await this.io.publish(Rt(this.io.device.secret, i, a.Ts, y, await this.myLabel(i), this.at()));
        o++;
      }
      return o;
    });
  }
  /** §6 "The participant's devices change", by the participant's own device: an added device gets
   *  the current key; a removed one: a new key for the hosts' current G and the remaining devices. */
  settleOwn(e, n) {
    return this.once("own:" + e, async () => {
      if (this.s.held[e]) return "later";
      await this.io.settle?.(e);
      const r = this.openThread(e), o = ge(r), i = o && this.s.t[e]?.find((d) => d.Tp === o), s = await this.io.ownDevices();
      if (!i || !s) return "later";
      const c = this.io.me(), a = r.filter((d) => d.Tp === i.Tp && d.account === c), f = new Set(a.flatMap((d) => d.devices));
      for (const d of r) d.Tp === i.Tp && d.devices.forEach((p) => f.add(p));
      const l = s.filter((d) => !f.has(d)), u = [...f].filter((d) => !s.includes(d) && a.some((p) => p.devices.includes(d)));
      if (!l.length && !u.length) return "same";
      if (!u.length)
        return await this.io.publish(Rt(this.io.device.secret, e, i.Ts, { devices: l }, await this.myLabel(e), this.at())), "added";
      const y = await this.hostsKeyForStarter(n, e).catch(() => null);
      if (!y) return "later";
      const h = K(_t(32)), g = await this.io.publish(Rt(this.io.device.secret, e, h, { group: y, devices: s }, await this.myLabel(e), this.at(), i.Tp));
      return this.s.t[e].push({ Ts: h, Tp: Y(Z(h)), at: g.created_at }), await this.save(), "changed";
    });
  }
  // ---- messages ----------------------------------------------------------------------------------------
  /** The 8572 for TPL in a keyed group (unsigned: the outbox signs it as the account). Throws HeldError
   *  in a held thread, 'timeout: …' when no key is held yet. */
  async encrypt(e) {
    const n = e.tags.find((s) => s[0] === "h")?.[1];
    if (!Ur(n)) throw new Error("not a keyed group");
    if (pt(n) && this.s.held[n]) throw new Ae();
    await this.io.settle?.(n);
    const r = this.keyNow(n);
    if (!r) throw new Error("timeout: no key for this conversation on this device yet");
    const o = or({ ...e, pubkey: this.io.me() }), i = Ol.has(e.kind) ? [["silent", "1"]] : [];
    return Si(this.io.device.secret, o, r, n, await this.myLabel(n), this.at(), i);
  }
  /** The key a message in keyed group H is written with now. */
  keyNow(e) {
    if (pt(e)) return this.threadKey(e)?.Tp;
    const n = this.current(e);
    return n?.key ? n.a.Gp : void 0;
  }
  /** Is message M (made a moment ago) still under the key one would write with now? */
  stillCurrent(e) {
    const n = e.tags.find((o) => o[0] === "h")?.[1], r = e.tags.find((o) => o[0] === "d")?.[1];
    return !!n && !(pt(n) && this.s.held[n]) && this.keyNow(n) === r;
  }
  /** Send TPL into its keyed group now (encrypted, then published). */
  async send(e) {
    return this.io.publish(await this.encrypt(e));
  }
  /** Open a keyed group's 8572: the rumor, why it was refused, or 'wait' (no key or members yet). */
  open(e) {
    if (e.kind !== Me) return "shape";
    const n = e.tags.find((s) => s[0] === "h")?.[1], r = e.tags.find((s) => s[0] === "d")?.[1];
    if (!Ur(n) || !q(r)) return "shape";
    let o;
    if (pt(n) ? (this.openThread(n), o = this.s.t[n]?.find((s) => s.Tp === r)?.Ts) : (this.current(n), o = this.groupSecret(n, r)?.Gs), !o) return "wait";
    const i = this.trust(n);
    return i ? _i(o, e, n, i) : "wait";
  }
}
const Nt = 30168, ze = 1069, Ti = "prompt", Ul = /^[a-z0-9]{4,8}$/, Cl = 50, Ml = 500, Hl = 50, Pl = 5e3, Bi = (t) => !!t && typeof t == "object" && typeof t.id == "string" && typeof t.pubkey == "string" && typeof t.kind == "number" && typeof t.created_at == "number" && Array.isArray(t.tags), Sn = (t, e) => t.tags.find((n) => n[0] === e)?.[1], Mr = (t) => {
  if (typeof t == "string")
    try {
      return JSON.parse(t);
    } catch {
      return;
    }
}, Li = (t, e) => e.created_at - t.created_at || (t.id < e.id ? -1 : t.id > e.id ? 1 : 0), Hr = { text: ["shortText", "paragraph"], option: ["radioButton", "checkboxes"] };
function Ii(t) {
  if (t[0] !== "field" || t.length < 6) return null;
  const [, e, n, r, o, i] = t;
  if (!(Ul.test(e) || e === Ti) || !Hr[n] || typeof r != "string" || !r.trim() || r.length > Ml) return null;
  const s = Mr(i);
  if (!s || typeof s != "object" || Array.isArray(s)) return null;
  const c = s, a = c.renderElement ?? (n === "text" ? "shortText" : "radioButton");
  if (!Hr[n].includes(a)) return null;
  let f = [];
  if (n === "option") {
    const u = Mr(o);
    if (!Array.isArray(u) || !u.length || u.length > Hl || (f = u.map((y) => Array.isArray(y) && typeof y[0] == "string" && typeof y[1] == "string" && y[0] && !y[0].includes(";") && y[1].trim() ? { id: y[0], label: y[1] } : null).filter((y) => !!y), f.length !== u.length || new Set(f.map((y) => y.id)).size !== f.length)) return null;
  }
  const l = Array.isArray(c.tickets) ? [...new Set(c.tickets.filter((u) => typeof u == "string" && !!u))] : void 0;
  return { id: e, render: a, label: r.trim(), options: f, required: c.required === !0, ...l && l.length ? { tickets: l } : {} };
}
function Gl(t, e, n) {
  const r = new Set(n), i = t.filter((a) => Bi(a) && a.kind === Nt && r.has(a.pubkey) && Sn(a, "d") === e).sort(Li)[0];
  if (!i) return null;
  const s = /* @__PURE__ */ new Set(), c = [];
  for (const a of i.tags) {
    if (c.length >= Cl) break;
    const f = Ii(a);
    f && !s.has(f.id) && (s.add(f.id), c.push(f));
  }
  return { id: i.id, author: i.pubkey, d: e, coord: `${Nt}:${i.pubkey}:${e}`, at: i.created_at, fields: c };
}
function Ni(t) {
  const e = t.render === "shortText" || t.render === "paragraph" ? "text" : "option", n = { renderElement: t.render, required: t.required };
  return t.tickets && t.tickets.length && (n.tickets = t.tickets), ["field", t.id, e, t.label, JSON.stringify(e === "option" ? t.options.map((r) => [r.id, r.label]) : []), JSON.stringify(n)];
}
const ql = (t, e, n, r) => ({ kind: Nt, created_at: r, tags: [["d", t], ["name", e], ...n.map(Ni)], content: "" });
function $i(t, e) {
  if (e === void 0) return null;
  if (t.render === "checkboxes") {
    const o = new Set(Array.isArray(e) ? e : e.split(";")), i = t.options.map((s) => s.id).filter((s) => o.has(s));
    return i.length ? i.join(";") : null;
  }
  const n = (Array.isArray(e) ? e[0] : e) ?? "";
  if (t.render === "radioButton") return t.options.some((o) => o.id === n) ? n : null;
  const r = n.trim();
  return r ? r.slice(0, Pl) : null;
}
class _n extends Error {
  constructor(e) {
    super(e === "form_coord" ? "These questions don’t belong to this event. Reload and try again." : "Answer at least one question."), this.code = e, this.name = "FormError";
  }
}
function Oi(t, e, n, r, o, i) {
  const s = n.split(":").slice(2).join(":");
  if (!new RegExp(`^${Nt}:[0-9a-f]{64}:`).test(e.coord) || !s || e.coord.slice(String(Nt).length + 66) !== s) throw new _n("form_coord");
  const c = new Set(e.fields.map((f) => f.id));
  if (!Object.keys(o).some((f) => c.has(f))) throw new _n("no_answers");
  const a = [["a", e.coord], ["e", e.id], ["a", n], ["ticket", r]];
  for (const f of e.fields) {
    const l = $i(f, o[f.id]);
    l !== null && a.push(["response", f.id, l, "{}"]);
  }
  return { pubkey: t, kind: ze, created_at: i, tags: a, content: "" };
}
const jl = (t, e) => typeof t == "string" && t.startsWith(Nt + ":") && t.endsWith(":" + e) && t.length === String(Nt).length + 66 + e.length;
function Ri(t, e, n) {
  const r = t.filter((i) => Bi(i) && i.kind === ze && i.pubkey === e && i.tags.some((s) => s[0] === "a" && jl(s[1], n))).sort(Li)[0];
  if (!r) return null;
  const o = {};
  for (const i of r.tags) i[0] === "response" && typeof i[1] == "string" && typeof i[2] == "string" && !(i[1] in o) && (o[i[1]] = i[2]);
  return { id: r.id, at: r.created_at, formVersion: Sn(r, "e"), ticket: Sn(r, "ticket"), values: o };
}
function Kl(t, e) {
  const n = {};
  if (!e) return n;
  for (const r of t.fields) {
    const o = e.values[r.id];
    o !== void 0 && (n[r.id] = r.render === "checkboxes" ? o.split(";").filter(Boolean) : o);
  }
  return n;
}
function Dl(t, e) {
  return t.fields.filter((n) => n.required && $i(n, e?.values[n.id]) === null).map((n) => n.id);
}
const Ql = /* @__PURE__ */ Object.freeze(/* @__PURE__ */ Object.defineProperty({
  __proto__: null,
  ANSWERS: ze,
  FORM: Nt,
  FormError: _n,
  PROMPT: Ti,
  answersRumor: Oi,
  currentAnswers: Ri,
  currentForm: Gl,
  fieldTag: Ni,
  formEvent: ql,
  parseField: Ii,
  unanswered: Dl,
  valuesOf: Kl
}, Symbol.toStringTag, { value: "Module" })), tu = 2;
class Pr extends Error {
  constructor(n) {
    super(n === "no_key" ? "sendMessage: this device has no key for the thread" : "sendMessage: no text");
    rt(this, "code");
    this.name = "MessageError", this.code = n;
  }
}
const sn = (t) => t.tags.find((e) => e[0] === "h")?.[1], zl = (t) => t.tags.find((e) => e[0] === "d")?.[1], re = /^[0-9a-f]{64}$/, lt = (t, e) => new Error(e ? `${t}: ${e}` : t);
function eu(t) {
  if (!re.test(t.deviceSecret) || !re.test(t.account) || !re.test(t.belfry) || !re.test(t.relay)) throw lt("options: a key is not 64 hex");
  if (!t.storage || typeof t.storage.get != "function" || typeof t.storage.set != "function") throw lt("options: storage is required");
  const e = Z(t.deviceSecret), n = { secret: e, pub: Y(e) }, r = /* @__PURE__ */ new Map(), o = /* @__PURE__ */ new Map();
  let i = null;
  const s = async (h, g, d) => {
    const p = await t.api(h, g, d);
    if (p.status < 200 || p.status >= 300) throw lt(`${h} ${g.split("?")[0]}`, p.status);
    return p.json;
  }, c = (h) => {
    for (const g of Array.isArray(h) ? h : []) {
      if (!g || typeof g != "object" || typeof g.id != "string") continue;
      const d = g;
      if (d.kind >= 39e3 && d.kind <= 39002) {
        if (d.pubkey !== t.relay || !Ht(d)) continue;
        const p = `${d.kind}:${zl(d)}`, w = o.get(p);
        (!w || d.created_at >= w.created_at) && o.set(p, d);
      } else !r.has(d.id) && Ht(d) && r.set(d.id, d);
    }
  }, a = async (h, g) => {
    const d = await s("GET", `/site/groups/${encodeURIComponent(h)}/events?kinds=${g.join(",")}`);
    c(d.events);
  }, f = {
    device: n,
    me: () => t.account,
    now: () => Math.floor(Date.now() / 1e3),
    belfry: () => t.belfry,
    members: (h) => {
      const g = o.get(`39002:${h}`);
      if (!g) return;
      const d = new Set(g.tags.filter((p) => p[0] === "p" && re.test(p[1] ?? "")).map((p) => p[1]));
      return d.size ? d : void 0;
    },
    // only this account's list is known here (GET /me/devices); other accounts: unknown
    knownListN: (h, g) => h === t.account && i && i.at <= g ? i.n : void 0,
    devicesOf: async () => null,
    // an applicant never rotates a hosts' key
    ownDevices: async () => {
      try {
        const h = await s("GET", "/me/devices"), g = h.list ? Al(h.list, t.belfry) : null;
        return !g || g.account !== t.account ? null : (i = { n: g.n, at: h.list.created_at }, kl(g));
      } catch {
        return null;
      }
    },
    label: async (h) => {
      const g = await s("GET", `/devices/proof?group=${encodeURIComponent(h)}`);
      if (!g.proof || typeof g.proof != "object") throw lt("proof: no label");
      return g.proof;
    },
    groupKey: async (h) => await s("GET", `/groups/${encodeURIComponent(h)}/key`),
    events: (h, g) => [...r.values()].filter((d) => g.includes(d.kind) && sn(d) === h),
    refresh: async (h) => {
      await a(h, pt(h) ? [8571, 39002] : [8571]);
    },
    publish: async (h) => {
      const g = sn(h);
      if (!g) throw lt("publish: no group");
      const d = await s("POST", `/site/groups/${encodeURIComponent(g)}/events`, { kind: h.kind, tags: h.tags, content: h.content }), p = d.event;
      if (!p || typeof p != "object" || p.id !== d.id || !Ht(p)) throw lt("publish: the belfry’s answer has no signed event");
      return r.set(p.id, p), p;
    },
    answersSent: async (h) => {
      await s("POST", `/events/${encodeURIComponent(h)}/application/sent`, {});
    },
    load: async (h) => await t.storage.get(h),
    save: async (h, g) => {
      await t.storage.set(h, g);
    },
    wait: (h) => new Promise((g) => setTimeout(g, h))
  }, l = new Rl(f), u = l.load(), y = async (h, g) => {
    await a(h, [8571, 39e3, 39001, 39002]), g && await a(g, [39e3, 39001, 39002]).catch(() => {
    });
  };
  return {
    /** The answers as the thread's first message (or a new version of them). 'held': the hosts have no
     *  key yet; the answers wait in storage and retryHeld() sends them once they have one. */
    async sendAnswers(h) {
      if (!pt(h.thread) || !ur(h.hosts)) throw lt("sendAnswers: not an application thread");
      await u;
      const g = Oi(t.account, h.form, h.eventCoord, h.ticket, h.values, f.now());
      await y(h.thread, h.hosts).catch((p) => {
        if (!ke(p)) throw p;
      });
      const d = { kind: g.kind, created_at: g.created_at, content: "", tags: [["h", h.thread], ...g.tags] };
      try {
        return l.threadKey(h.thread) ? (await l.send(d), await f.answersSent(h.link), "sent") : await l.startThread(h.thread, h.hosts, h.link, [d]);
      } catch (p) {
        if (p instanceof Ae) return "held";
        throw p;
      }
    },
    /** Send what is held, for every thread whose hosts now have a key: the threads sent. Call it on
     *  each visit (the chat does on open and every 15 minutes). */
    async retryHeld(h = []) {
      await u;
      for (const g of h) await y(g.thread, g.hosts).catch(() => {
      });
      return l.retryHeld();
    },
    isHeld: (h) => l.isHeld(h),
    /** A text message into a thread this device can already open (kind 9). 'held': the thread's answers
     *  still wait for the hosts' key; the message waits after them in storage and retryHeld() sends both, in
     *  order. Throws MessageError 'no_key' when this device holds no key for the thread (never a silent drop). */
    async sendMessage(h) {
      if (!pt(h.thread)) throw lt("sendMessage: not an application thread");
      const g = typeof h.text == "string" ? h.text.trim() : "";
      if (!g) throw new Pr("empty");
      await u;
      const d = { kind: 9, created_at: f.now(), content: g, tags: [["h", h.thread]] };
      if (l.isHeld(h.thread))
        return await l.holdMore(h.thread, d), "held";
      if (await y(h.thread).catch((p) => {
        if (!ke(p)) throw p;
      }), !l.threadKey(h.thread)) throw new Pr("no_key");
      try {
        return await l.send(d), "sent";
      } catch (p) {
        if (p instanceof Ae)
          return await l.holdMore(h.thread, d), "held";
        throw p;
      }
    },
    /** The thread's messages this device can open, oldest first (the answers parsed on kind 1069). */
    async readThread(h) {
      if (!pt(h)) throw lt("readThread: not an application thread");
      await u, await y(h), await a(h, [8572]);
      const g = [];
      for (const d of r.values()) {
        if (d.kind !== 8572 || sn(d) !== h) continue;
        const p = l.open(d);
        if (typeof p == "string") continue;
        const w = p.rumor, v = { id: w.id, from: w.pubkey, at: w.created_at, kind: w.kind, content: w.content, tags: w.tags };
        if (w.kind === ze) {
          const L = w.tags.find((_) => _[0] === "a" && typeof _[1] == "string" && _[1].startsWith("30168:"))?.[1]?.split(":").slice(2).join(":");
          L && (v.answers = Ri([w], w.pubkey, L) ?? void 0);
        }
        g.push(v);
      }
      return g.sort((d, p) => d.at - p.at || (d.id < p.id ? -1 : 1));
    }
  };
}
export {
  _n as FormError,
  Ae as HeldError,
  Pr as MessageError,
  tu as VERSION,
  eu as createThreads,
  Ql as forms,
  Xl as groupkeys
};
