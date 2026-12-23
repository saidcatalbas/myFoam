// Taslak kısıt ve ölçülerinin çizim geometrisi (DOM'suz, node ile test edilir): sketcher.js tuvalde çizmek için
// buradan dünya koordinatlarında ölçü çizgileri, oklar, yaylar, yazı yeri ve kısıt simgesi bağlama noktaları alır.
// px = bir ekran pikselinin dünya boyu (1 / ölçek); ok ve boşluk boyları ekranda sabit kalsın diye kullanılır.
// Ölçü yazısının yeri (c.pos) ölçülen geometrinin dayanak noktasına (dimAnchor) göre kaydırmadır: geometri
// taşınınca yazı da onunla gider.
import { refPoint, refCurve, measure } from './constraints.js';
import { dist, pol, sweepOf, mod360 } from './sketch.js';

const RAD = Math.PI / 180;
const sub = (a, b) => [a[0] - b[0], a[1] - b[1]];
const add = (a, b) => [a[0] + b[0], a[1] + b[1]];
const mul = (a, s) => [a[0] * s, a[1] * s];
const dot = (a, b) => a[0] * b[0] + a[1] * b[1];
const crs = (a, b) => a[0] * b[1] - a[1] * b[0];
const len = (v) => Math.hypot(v[0], v[1]);
const unit = (v, d = [1, 0]) => { const l = len(v); return l > 0 ? [v[0] / l, v[1] / l] : d; };
const ang = (v) => mod360(Math.atan2(v[1], v[0]) / RAD);
const isPt = (r) => !!r && (r.k != null || r.o === 'origin');
const fmtNum = (v) => (Number.isFinite(v) ? String(Number(v.toPrecision(6))) : '?');

/** İki noktalı ölçünün türü yazının yerine göre: x aralığı dışında ve y aralığı içinde → dikey, tersi → yatay, değilse hizalı */
export function inferDistType(a, b, pos) {
  const inX = pos[0] >= Math.min(a[0], b[0]) && pos[0] <= Math.max(a[0], b[0]);
  const inY = pos[1] >= Math.min(a[1], b[1]) && pos[1] <= Math.max(a[1], b[1]);
  if (!inX && inY) return 'vdistance';
  if (inX && !inY) return 'hdistance';
  return 'distance';
}

/** Ölçü yazısı: sürülen ölçüde değer (model parametresine bağlıysa "ifade = değer"), referans ölçüde ölçülen değer parantez içinde */
export function dimText(params, c) {
  const v = c.driving === false ? measure(params, c) : Number(c.value);
  const s = (c.type === 'radius' ? 'R' : c.type === 'diameter' ? 'Ø' : '') + fmtNum(v) + (c.type === 'angle' ? '°' : '');
  if (c.driving === false) return `(${s})`;
  return c.expr ? `${c.expr} = ${s}` : s;
}

/** Hizalı ölçü (a→b doğrultusunda), yazı pos'ta */
function aligned(a, b, pos, px, out) {
  const d = unit(sub(b, a));
  const n = [-d[1], d[0]];
  const L = dist(a, b);
  const P = pos || add(mul(add(a, b), 0.5), mul(n, 22 * px));
  const off = dot(sub(P, a), n);
  const t = dot(sub(P, a), d);
  const sg = off < 0 ? -1 : 1;
  const A = add(a, mul(n, off)), B = add(b, mul(n, off));
  out.lines.push([A, B]);
  if (t < 0) out.lines.push([add(a, add(mul(n, off), mul(d, t))), A]);
  if (t > L) out.lines.push([B, add(a, add(mul(n, off), mul(d, t)))]);
  if (Math.abs(off) > 3 * px) {
    out.lines.push([add(a, mul(n, sg * 2 * px)), add(A, mul(n, sg * 5 * px))]);
    out.lines.push([add(b, mul(n, sg * 2 * px)), add(B, mul(n, sg * 5 * px))]);
  }
  out.arrows.push({ p: A, d: mul(d, -1) }, { p: B, d });
  out.at = P;
  return out;
}

/** Yatay (i=0) ya da dikey (i=1) uzaklık */
function axisDim(p, q, i, pos, px, out) {
  const j = 1 - i;
  const P = pos || (() => { const m = mul(add(p, q), 0.5); m[j] = Math.max(p[j], q[j]) + 22 * px; return m; })();
  const at = (r) => { const x = r.slice(); x[j] = P[j]; return x; };
  const A = at(p), B = at(q);
  const sgA = P[j] >= p[j] ? 1 : -1, sgB = P[j] >= q[j] ? 1 : -1;
  const e = (r, s) => { const x = r.slice(); x[j] += s; return x; };
  if (Math.abs(P[j] - p[j]) > 3 * px) out.lines.push([e(p, sgA * 2 * px), e(A, sgA * 5 * px)]);
  if (Math.abs(P[j] - q[j]) > 3 * px) out.lines.push([e(q, sgB * 2 * px), e(B, sgB * 5 * px)]);
  out.lines.push([A, B]);
  const lo = Math.min(A[i], B[i]), hi = Math.max(A[i], B[i]);
  if (P[i] < lo || P[i] > hi) { const T = A.slice(); T[i] = P[i]; out.lines.push([P[i] < lo ? T : (A[i] > B[i] ? A : B), P[i] < lo ? (A[i] < B[i] ? A : B) : T]); }
  if (hi - lo > 0) {
    const d = [0, 0]; d[i] = 1;
    const [L, H] = A[i] <= B[i] ? [A, B] : [B, A];
    out.arrows.push({ p: L, d: mul(d, -1) }, { p: H, d });
  }
  out.at = P;
  return out;
}

/**
 * Ölçü yazısının dayanak noktası: çizgi / iki nokta → orta nokta, nokta–eğri → nokta ile izdüşümünün ortası,
 * yarıçap / çap → merkez, açı → iki çizginin kesişimi (paralelse ilk çizginin ortası). Başvuru eksikse null.
 */
export function dimAnchor(params, c) {
  const ents = params.ents || [];
  const R = c.refs || [];
  const P = (i) => refPoint(ents, R[i]), K = (i) => refCurve(ents, R[i]);
  const mid = (a, b) => mul(add(a, b), 0.5);
  switch (c.type) {
    case 'length': { const l = K(0); return l && l.t === 'L' ? mid(l.a, l.b) : null; }
    case 'radius': case 'diameter': { const k = K(0); return k && k.t === 'C' ? k.c.slice() : null; }
    case 'hdistance': case 'vdistance': { const p = P(0), q = P(1); return p && q ? mid(p, q) : null; }
    case 'distance': {
      const pi = isPt(R[0]) ? 0 : 1, p = P(pi);
      if (!p) return null;
      if (isPt(R[1 - pi])) { const q = P(1 - pi); return q ? mid(p, q) : null; }
      const k = K(1 - pi);
      if (!k) return null;
      if (k.t === 'L') { const d = unit(sub(k.b, k.a)); return mid(p, add(k.a, mul(d, dot(sub(p, k.a), d)))); }
      return mid(p, add(k.c, mul(unit(sub(p, k.c)), k.r)));
    }
    case 'angle': {
      const l1 = K(0), l2 = K(1);
      if (!l1 || !l2 || l1.t !== 'L' || l2.t !== 'L') return null;
      const u1 = unit(sub(l1.b, l1.a)), u2 = unit(sub(l2.b, l2.a)), den = crs(u1, u2);
      return Math.abs(den) < 1e-9 ? mid(l1.a, l1.b) : add(l1.a, mul(u1, crs(sub(l2.a, l1.a), u2) / den));
    }
    default: return null;
  }
}

/**
 * Ölçünün çizim geometrisi: { lines:[[p,q]…], arrows:[{p (uç), d (uca doğru birim yön)}], arcs:[{c,r,a0,a1}] (derece,
 * a0'dan a1'e saat yönü tersine), text, at (yazı yeri) }; çizilemiyorsa (eksik başvuru, paralel çizgiler arası açı) null.
 */
export function dimGeometry(params, c, px) {
  const ents = params.ents || [];
  const R = c.refs || [];
  const out = { lines: [], arrows: [], arcs: [], text: dimText(params, c), at: null };
  const an = c.pos ? dimAnchor(params, c) : null;
  const pos = an ? add(an, c.pos) : null;
  const P = (i) => refPoint(ents, R[i]), K = (i) => refCurve(ents, R[i]);
  switch (c.type) {
    case 'length': {
      const l = K(0);
      return l && l.t === 'L' ? aligned(l.a, l.b, pos, px, out) : null;
    }
    case 'hdistance': case 'vdistance': {
      const p = P(0), q = P(1);
      return p && q ? axisDim(p, q, c.type === 'hdistance' ? 0 : 1, pos, px, out) : null;
    }
    case 'distance': {
      const pi = isPt(R[0]) ? 0 : 1, p = P(pi);
      if (!p) return null;
      if (isPt(R[1 - pi])) { const q = P(1 - pi); return q ? aligned(p, q, pos, px, out) : null; }
      const k = K(1 - pi);
      if (!k) return null;
      let f;
      if (k.t === 'L') {
        const d = unit(sub(k.b, k.a));
        const t = dot(sub(p, k.a), d);
        f = add(k.a, mul(d, t));
        const Lk = dist(k.a, k.b);
        if (t < 0) out.lines.push([k.a, f]);
        else if (t > Lk) out.lines.push([k.b, f]);
      } else f = add(k.c, mul(unit(sub(p, k.c)), k.r));
      if (dist(p, f) <= 1e-12 * Math.max(1, len(p))) { out.at = pos || add(p, [10 * px, 10 * px]); return out; }
      return aligned(f, p, pos, px, out);
    }
    case 'radius': case 'diameter': {
      const k = K(0);
      if (!k || k.t !== 'C') return null;
      const e = ents.find((x) => x.id === R[0].e);
      const a0 = e && e.type === 'arc' ? e.a0 + sweepOf(e) / 2 : 45;
      const Pp = pos || pol(k.c, k.r + 22 * px, a0);
      const u = unit(sub(Pp, k.c), [Math.cos(a0 * RAD), Math.sin(a0 * RAD)]);
      const tip = add(k.c, mul(u, k.r));
      const far = add(k.c, mul(u, Math.max(k.r, dist(k.c, Pp))));
      if (c.type === 'radius') { out.lines.push([k.c, far]); out.arrows.push({ p: tip, d: u }); }
      else {
        const back = add(k.c, mul(u, -k.r));
        out.lines.push([back, far]);
        out.arrows.push({ p: tip, d: u }, { p: back, d: mul(u, -1) });
      }
      out.at = Pp;
      return out;
    }
    case 'angle': {
      const l1 = K(0), l2 = K(1);
      if (!l1 || !l2 || l1.t !== 'L' || l2.t !== 'L') return null;
      const u1 = unit(sub(l1.b, l1.a)), u2 = unit(sub(l2.b, l2.a));
      const den = crs(u1, u2);
      if (Math.abs(den) < 1e-9) return null;
      const X = add(l1.a, mul(u1, crs(sub(l2.a, l1.a), u2) / den));
      const m1 = mul(add(l1.a, l1.b), 0.5);
      let s = dot(sub(m1, X), u1) < 0 ? -1 : 1;
      const bis = (sg) => unit(mul(add(u1, u2), sg), [-u1[1], u1[0]]);
      const Pp = pos || add(X, mul(bis(s), Math.max(30 * px, 0.5 * Math.min(dist(l1.a, l1.b), dist(l2.a, l2.b)))));
      if (pos && dot(sub(pos, X), bis(s)) < 0) s = -s;
      const r1 = mul(u1, s), r2 = mul(u2, s);
      const rr = Math.max(dist(X, Pp), 4 * px);
      const [from, to] = crs(r1, r2) > 0 ? [r1, r2] : [r2, r1];
      const a0 = ang(from), a1 = ang(to), la = ang(sub(Pp, X));
      out.arcs.push({ c: X, r: rr, a0, a1 });
      const ccw = (a, b) => mod360(b - a);     // a'dan b'ye saat yönü tersine açı
      if (ccw(a0, la) > ccw(a0, a1)) {         // yazı yayın dışında: en yakın uçtan yazıya uzatma yayı
        out.arcs.push(ccw(la, a0) < ccw(a1, la) ? { c: X, r: rr, a0: la, a1: a0 } : { c: X, r: rr, a0: a1, a1: la });
      }
      const tf = [-from[1], from[0]], tt = [-to[1], to[0]];
      out.arrows.push({ p: add(X, mul(from, rr)), d: mul(tf, -1) }, { p: add(X, mul(to, rr)), d: tt });
      for (const [l, r] of [[l1, r1], [l2, r2]]) {
        const far = add(X, mul(r, rr + 5 * px));
        const ta = dot(sub(l.a, X), r), tb = dot(sub(l.b, X), r);
        if (Math.max(ta, tb) < rr) out.lines.push([add(X, mul(r, Math.max(0, Math.max(ta, tb)))), far]);
      }
      out.at = Pp;
      return out;
    }
    default: return null;
  }
}

/** Varlığın simge noktası: çizgi ortası, yay ortası, dairenin 45° noktası, nokta, eğrinin ortadaki noktası */
export function entAnchor(e) {
  if (!e) return null;
  if (e.type === 'line') return mul(add(e.a, e.b), 0.5);
  if (e.type === 'arc') return pol(e.c, e.r, e.a0 + sweepOf(e) / 2);
  if (e.type === 'circle') return pol(e.c, e.r, 45);
  if (e.type === 'point') return e.p.slice();
  if (e.type === 'spline') { const q = e.pts || []; return q.length ? q[Math.floor(q.length / 2)].slice() : null; }
  return null;
}

/** Geometrik kısıt simgesinin bağlandığı dünya noktaları (eksen/orijin ve ölçüler için yok) */
export function glyphAnchors(params, c) {
  const ents = params.ents || [];
  const R = c.refs || [];
  const byId = (id) => ents.find((x) => x.id === id);
  const pts = () => R.filter((r) => r.k != null).map((r) => refPoint(ents, r)).filter(Boolean);
  const curves = () => R.filter((r) => r.e != null && r.k == null).map((r) => entAnchor(byId(r.e))).filter(Boolean);
  switch (c.type) {
    case 'coincident': case 'onCurve': case 'midpoint': case 'fix': return pts().slice(0, 1);
    case 'symmetric': return pts();
    case 'concentric': { const k = R.map((r) => refCurve(ents, r)).find((x) => x && x.t === 'C'); return k ? [k.c.slice()] : []; }
    case 'horizontal': case 'vertical': return R[0] && R[0].e != null && R[0].k == null ? curves() : pts();
    case 'tangent': {
      const [e1, e2] = R.map((r) => byId(r.e));
      if (e1 && e2) {
        const E = (e) => (e.type === 'line' ? [e.a, e.b] : e.type === 'arc' ? [pol(e.c, e.r, e.a0), pol(e.c, e.r, e.a1)] : []);
        const tol = 1e-6 * Math.max(1, ...E(e1).concat(E(e2)).map(len));
        for (const p of E(e1)) for (const q of E(e2)) if (dist(p, q) <= tol) return [p.slice()];
      }
      return curves();
    }
    case 'parallel': case 'perpendicular': case 'equal': return curves();
    default: return [];
  }
}
