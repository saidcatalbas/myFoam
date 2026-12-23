// Taslak kısıtları ve ölçüleri: sayısal kısıt çözücüsü (DOM'suz; node ile test edilir).
//
// Veri: params.constraints = [{ id:'k1', type, refs:[…], value?, driving?, side?, pos?, at? }], params.kseq.
// refs: varlık { e }, nokta { e, k } (k: handlesOf anahtarları: a b s e c p pt<i>), sabit { o:'origin'|'x'|'y' }.
//
// Model: serbest noktalar (çizgi uçları, nokta, eğri noktaları, daire/yay merkezleri) birleşim-bul ile gruplanır
// (örtük: birleşme toleransı içindeki uçlar, merkezler hariç; açık: coincident, concentric); her grup 2 değişken
// ya da sabit (fix, orijin). Yay değişkenleri merkez + r + a0 + a1 (radyan); yay uçları türetilmiş noktadır ve
// bağlı oldukları gruba "bağ" denklemiyle tutturulur. Daire: merkez + r.
// Adım: ağırlıklı en küçük normlu Gauss–Newton / Levenberg–Marquardt, dx = W⁻¹Jᵀ(JW⁻¹Jᵀ + μI)⁻¹(−f); sistem
// bağımsız bileşenlere ayrılır, yalnızca kısıt içeren ve sağlanmamış bileşenler çözülür.
import { mod360, dist, sketchBBox, mergeTol, handlesOf, addEnt } from './sketch.js';

const RAD = Math.PI / 180;
const TINY = 1e-300;
const clone = (o) => JSON.parse(JSON.stringify(o));
const sub = (a, b) => [a[0] - b[0], a[1] - b[1]];
const dot = (a, b) => a[0] * b[0] + a[1] * b[1];
const crs = (a, b) => a[0] * b[1] - a[1] * b[0];
const len = (v) => Math.hypot(v[0], v[1]);
const sgn = (v) => (v < 0 ? -1 : 1);

/** Kısıt tipleri: Türkçe ad, çizim simgesi, ölçü mü */
export const CTYPES = {
  coincident: { label: 'Çakışık', sym: '●', dim: false },
  onCurve: { label: 'Eğri üzerinde', sym: '◦', dim: false },
  horizontal: { label: 'Yatay', sym: 'H', dim: false },
  vertical: { label: 'Dikey', sym: 'V', dim: false },
  parallel: { label: 'Paralel', sym: '∥', dim: false },
  perpendicular: { label: 'Dik', sym: '⊥', dim: false },
  tangent: { label: 'Teğet', sym: 'T', dim: false },
  equal: { label: 'Eşit', sym: '=', dim: false },
  concentric: { label: 'Eşmerkezli', sym: '◎', dim: false },
  midpoint: { label: 'Orta nokta', sym: 'M', dim: false },
  symmetric: { label: 'Simetrik', sym: 'S', dim: false },
  fix: { label: 'Sabit', sym: '⊠', dim: false },
  distance: { label: 'Uzaklık', sym: '↔', dim: true },
  hdistance: { label: 'Yatay uzaklık', sym: '↔', dim: true },
  vdistance: { label: 'Dikey uzaklık', sym: '↕', dim: true },
  length: { label: 'Uzunluk', sym: '↔', dim: true },
  radius: { label: 'Yarıçap', sym: 'R', dim: true },
  diameter: { label: 'Çap', sym: 'Ø', dim: true },
  angle: { label: 'Açı', sym: '∠', dim: true },
};

export const hasConstraints = (p) => !!(p && Array.isArray(p.constraints) && p.constraints.length);
const isPtRef = (r) => !!r && (r.k != null || r.o === 'origin');
const isCurveRef = (r) => !!r && ((r.e != null && r.k == null) || r.o === 'x' || r.o === 'y');

// ---------------------------------------------------------------------------------------------------------------
// doğrudan geometri (ölçme)
// ---------------------------------------------------------------------------------------------------------------
/** Nokta referansının konumu (yoksa null) */
export function refPoint(ents, ref) {
  if (!ref) return null;
  if (ref.o === 'origin') return [0, 0];
  const e = (ents || []).find((x) => x.id === ref.e);
  if (!e) return null;
  const h = handlesOf(e, true).find(([k]) => k === ref.k);
  return h ? [h[1][0], h[1][1]] : null;
}

/** Eğri referansı: { t:'L', a, b } ya da { t:'C', c, r } (yoksa null) */
export function refCurve(ents, ref) {
  if (!ref) return null;
  if (ref.o === 'x') return { t: 'L', a: [0, 0], b: [1, 0] };
  if (ref.o === 'y') return { t: 'L', a: [0, 0], b: [0, 1] };
  const e = (ents || []).find((x) => x.id === ref.e);
  if (!e) return null;
  if (e.type === 'line') return { t: 'L', a: e.a, b: e.b };
  if (e.type === 'circle' || e.type === 'arc') return { t: 'C', c: e.c, r: e.r };
  return null;
}

const lineDist = (p, a, b) => { const d = sub(b, a), l = len(d); return l > 0 ? crs(d, sub(p, a)) / l : dist(p, a); };

/** Ölçünün bugünkü değeri (uzunluk birimi; açı derece). Ölçü değilse ya da referans bozuksa NaN. */
export function measure(params, c) {
  const ents = params.ents || [];
  const R = c.refs || [];
  const P = (i) => refPoint(ents, R[i]), C = (i) => refCurve(ents, R[i]);
  switch (c.type) {
    case 'length': { const l = C(0); return l && l.t === 'L' ? dist(l.a, l.b) : NaN; }
    case 'radius': case 'diameter': { const k = C(0); return k && k.t === 'C' ? (c.type === 'radius' ? k.r : 2 * k.r) : NaN; }
    case 'hdistance': case 'vdistance': { const p = P(0), q = P(1); if (!p || !q) return NaN; const i = c.type === 'hdistance' ? 0 : 1; return Math.abs(q[i] - p[i]); }
    case 'distance': {
      const pi = isPtRef(R[0]) ? 0 : 1, p = P(pi);
      if (!p) return NaN;
      if (isPtRef(R[1 - pi])) { const q = P(1 - pi); return q ? dist(p, q) : NaN; }
      const k = C(1 - pi);
      if (!k) return NaN;
      return k.t === 'L' ? Math.abs(lineDist(p, k.a, k.b)) : Math.abs(dist(p, k.c) - k.r);
    }
    case 'angle': {
      const l1 = C(0), l2 = C(1);
      if (!l1 || !l2 || l1.t !== 'L' || l2.t !== 'L') return NaN;
      const d1 = sub(l1.b, l1.a), d2 = sub(l2.b, l2.a), n = len(d1) * len(d2);
      return n > 0 ? Math.acos(Math.max(-1, Math.min(1, dot(d1, d2) / n))) / RAD : NaN;
    }
    default: return NaN;
  }
}

function sketchSize(params) {
  const [mn, mx] = sketchBBox(params.ents || []);
  let L = Number.isFinite(mn[0]) ? Math.hypot(mx[0] - mn[0], mx[1] - mn[1]) : 0;
  for (const c of params.constraints || []) {
    if (c.type !== 'angle' && CTYPES[c.type]?.dim && Number.isFinite(c.value)) L = Math.max(L, Math.abs(c.value));
  }
  return L > 0 ? L : 1;
}

// ---------------------------------------------------------------------------------------------------------------
// sistem kurma
// ---------------------------------------------------------------------------------------------------------------
/**
 * Denklem sistemi. hold: [{ref,to}] → bu noktalar `to`'da sabit; start: [{ref,to}] → başlangıç `to`, ağırlık yüksek.
 * Dönüş: { L, tol, x, x0, w, hs, eqs, groups, arcs, circles, conflicts }.
 */
function build(params, { hold = [], start = [], weights = {}, all = false, joinFrom = null } = {}) {
  const ents = params.ents || [];
  const L = sketchSize(params);
  const mt = mergeTol(ents);
  const wOf = (e) => (e && weights[e.id] > 0 ? weights[e.id] : 1);

  // tutamaklar
  const H = [];
  const hk = new Map();
  const addH = (ent, k, pos, free) => {
    const i = H.length;
    H.push({ ent, k, pos: [pos[0], pos[1]], free, g: null });
    if (ent) hk.set(`${ent.id}:${k}`, i);
    return i;
  };
  const hO = addH(null, 'origin', [0, 0], true);
  const hX = addH(null, 'x', [1, 0], true);
  const hY = addH(null, 'y', [0, 1], true);
  for (const e of ents) for (const [k, q] of handlesOf(e, true)) addH(e, k, q, !(e.type === 'arc' && (k === 's' || k === 'e')));
  const hOf = (r) => (!r ? undefined : r.o === 'origin' ? hO : r.e != null && r.k != null ? hk.get(`${r.e}:${r.k}`) : undefined);

  // birleşim-bul
  const par = H.map((_, i) => i);
  const find = (i) => { while (par[i] !== i) { par[i] = par[par[i]]; i = par[i]; } return i; };
  const fixed = new Map([[hO, { pos: [0, 0], cids: [] }], [hX, { pos: [1, 0], cids: [] }], [hY, { pos: [0, 1], cids: [] }]]);
  const explicit = new Set();
  const conflicts = [];
  const applied = new Set();
  const union = (a, b, cid) => {
    const ra = find(a), rb = find(b);
    if (ra === rb) return true;
    const fa = fixed.get(ra), fb = fixed.get(rb);
    if (fa && fb && dist(fa.pos, fb.pos) > mt) { conflicts.push(cid, ...fa.cids, ...fb.cids); return false; }
    par[rb] = ra;
    if (fa && fb) fa.cids.push(...fb.cids);
    else if (fb) fixed.set(ra, fb);
    fixed.delete(rb);
    if (explicit.delete(rb)) explicit.add(ra);
    const f = fixed.get(ra);
    if (f && cid) f.cids.push(cid);
    return true;
  };
  const setFix = (a, pos, cid) => {
    const r = find(a), f = fixed.get(r);
    if (f && dist(f.pos, pos) > mt) { conflicts.push(cid, ...f.cids); return false; }
    if (f) { if (cid) f.cids.push(cid); } else fixed.set(r, { pos: [pos[0], pos[1]], cids: cid ? [cid] : [] });
    explicit.add(r);
    return true;
  };

  // örtük çakışıklık (uçlar, noktalar, eğri noktaları; merkezler hariç). joinFrom verilirse (sürükleme) gruplar
  // o geometriden kurulur: sürüklenen uç üzerinden geçtiği başka bir ucu kapıp götürmez.
  let jp = null;
  if (joinFrom) {
    jp = new Map();
    for (const e of joinFrom.ents || []) for (const [k, q] of handlesOf(e, true)) jp.set(`${e.id}:${k}`, q);
  }
  const posJ = (h) => (jp && h.ent && jp.get(`${h.ent.id}:${h.k}`)) || h.pos;
  const cs = mt * 4;
  const grid = new Map();
  for (let i = 3; i < H.length; i++) {
    const h = H[i];
    if (h.k === 'c') continue;
    const hp = posJ(h);
    const ix = Math.floor(hp[0] / cs), iy = Math.floor(hp[1] / cs);
    let hit = -1;
    for (let dx = -1; dx <= 1 && hit < 0; dx++) for (let dy = -1; dy <= 1 && hit < 0; dy++) {
      for (const j of grid.get(`${ix + dx},${iy + dy}`) || []) {
        const q = posJ(H[j]);
        if (Math.abs(q[0] - hp[0]) <= mt && Math.abs(q[1] - hp[1]) <= mt) { hit = j; break; }
      }
    }
    if (hit >= 0) union(hit, i, null);
    else { const key = `${ix},${iy}`; if (grid.has(key)) grid.get(key).push(i); else grid.set(key, [i]); }
  }

  // yapısal kısıtlar
  for (const c of params.constraints || []) {
    const R = c.refs || [];
    if (c.type === 'coincident') {
      const a = hOf(R[0]), b = hOf(R[1]);
      if (a === undefined || b === undefined) continue;
      applied.add(c.id);
      if (union(a, b, c.id)) explicit.add(find(a));
    } else if (c.type === 'concentric') {
      const a = R[0] && hk.get(`${R[0].e}:c`), b = R[1] && hk.get(`${R[1].e}:c`);
      if (a === undefined || b === undefined) continue;
      applied.add(c.id);
      if (union(a, b, c.id)) explicit.add(find(a));
    } else if (c.type === 'fix') {
      const a = hOf(R[0]);
      if (a === undefined) continue;
      applied.add(c.id);
      setFix(a, Array.isArray(c.at) ? c.at : H[a].pos, c.id);
    }
  }
  for (const d of hold) { const a = hOf(d.ref); if (a !== undefined) setFix(a, d.to, null); }

  // gruplar
  const groups = new Map();
  for (let i = 0; i < H.length; i++) {
    const r = find(i);
    let g = groups.get(r);
    if (!g) groups.set(r, (g = { hs: [], free: [], der: [], fixed: fixed.get(r)?.pos || null, dirty: explicit.has(r), vi: -1, val: null, w: 1 }));
    g.hs.push(i);
    (H[i].free ? g.free : g.der).push(i);
    H[i].g = g;
  }
  for (const g of groups.values()) {
    for (const i of g.hs) g.w = Math.max(g.w, wOf(H[i].ent));
    if (g.fixed) g.val = g.fixed;
    else if (g.free.length && g.dirty) {
      const s = [0, 0];
      for (const i of g.free) { s[0] += H[i].pos[0]; s[1] += H[i].pos[1]; }
      g.val = [s[0] / g.free.length, s[1] / g.free.length];
    } else if (g.free.length) g.val = H[g.free[0]].pos.slice();
  }
  for (const d of start) {
    const a = hOf(d.ref);
    if (a === undefined) continue;
    const g = H[a].g;
    if (!g.fixed && g.free.length) { g.val = [d.to[0], d.to[1]]; g.w *= 1e4; g.dirty = true; }
  }

  // değişkenler
  const x = [], w = [], hs = [];
  const useG = (g) => { if (g.vi < 0) { g.vi = x.length; x.push(g.val[0], g.val[1]); w.push(g.w, g.w); hs.push(1e-5 * L, 1e-5 * L); } };
  const useS = (s) => { if (s.vi < 0) { s.vi = x.length; x.push(s.val); w.push(s.w); hs.push(s.h); } };
  const circles = new Map(), arcs = new Map();
  for (const e of ents) {
    if (e.type === 'circle') circles.set(e.id, { ent: e, c: H[hk.get(`${e.id}:c`)].g, r: { vi: -1, val: e.r, w: wOf(e), h: 1e-5 * L } });
    if (e.type === 'arc') {
      const r2 = Math.max(e.r * e.r, 1e-12 * L * L);
      const sw = mod360(e.a1 - e.a0) < 1e-12 ? 360 : mod360(e.a1 - e.a0);
      arcs.set(e.id, {
        ent: e, c: H[hk.get(`${e.id}:c`)].g,
        r: { vi: -1, val: e.r, w: wOf(e), h: 1e-5 * L },
        a0: { vi: -1, val: e.a0 * RAD, w: wOf(e) * r2, h: 1e-5 },
        a1: { vi: -1, val: e.a0 * RAD + sw * RAD, w: wOf(e) * r2, h: 1e-5 },
      });
    }
  }

  // nokta / eğri okuyucuları (deps: denklemin bağlı olduğu değişkenler)
  const derived = (h, deps) => {
    const A = arcs.get(h.ent.id);
    const C = gp(A.c, deps);
    const t = h.k === 's' ? A.a0 : A.a1;
    useS(A.r); useS(t); deps.push(A.r.vi, t.vi);
    return (X) => { const c = C(X), r = X[A.r.vi], a = X[t.vi]; return [c[0] + r * Math.cos(a), c[1] + r * Math.sin(a)]; };
  };
  function gp(g, deps) {
    if (g.fixed) { const v = g.fixed; return () => v; }
    if (g.free.length) { useG(g); deps.push(g.vi, g.vi + 1); const i = g.vi; return (X) => [X[i], X[i + 1]]; }
    return derived(H[g.der[0]], deps);
  }
  const sv = (s, deps) => { useS(s); deps.push(s.vi); const i = s.vi; return (X) => X[i]; };
  const point = (ref, deps) => { const i = hOf(ref); return i === undefined ? null : gp(H[i].g, deps); };
  const curve = (ref, deps) => {
    if (!ref) return null;
    if (ref.o === 'x' || ref.o === 'y') return { t: 'L', A: gp(H[hO].g, deps), B: gp(H[ref.o === 'x' ? hX : hY].g, deps) };
    const e = ents.find((q) => q.id === ref.e);
    if (!e || ref.k != null) return null;
    if (e.type === 'line') return { t: 'L', A: point({ e: e.id, k: 'a' }, deps), B: point({ e: e.id, k: 'b' }, deps), id: e.id };
    if (e.type === 'circle') { const Q = circles.get(e.id); return { t: 'C', C: gp(Q.c, deps), R: sv(Q.r, deps), id: e.id }; }
    if (e.type === 'arc') { const Q = arcs.get(e.id); return { t: 'C', C: gp(Q.c, deps), R: sv(Q.r, deps), id: e.id, ang: (k) => sv(k === 's' ? Q.a0 : Q.a1, deps) }; }
    return null;
  };

  /** İki varlığın aynı gruptaki uçları: [k1, k2] (yoksa null) */
  const endKeys = { line: ['a', 'b'], arc: ['s', 'e'] };
  const shared = (id1, id2) => {
    const e1 = ents.find((q) => q.id === id1), e2 = ents.find((q) => q.id === id2);
    if (!e1 || !e2) return null;
    for (const k1 of endKeys[e1.type] || []) for (const k2 of endKeys[e2.type] || []) {
      if (H[hk.get(`${id1}:${k1}`)].g === H[hk.get(`${id2}:${k2}`)].g) return [k1, k2];
    }
    return null;
  };

  const eqs = [];
  const addEq = (cid, deps, f, seed) => eqs.push({ cid, deps: [...new Set(deps)], f, seed });

  // bağ denklemleri: yay uçları bağlı oldukları gruba
  for (const g of groups.values()) {
    if (!g.der.length) continue;
    const tieTo = (i, target) => {
      const deps = [];
      const D = derived(H[i], deps);
      const T = target(deps);
      addEq(null, deps, (X) => D(X)[0] - T(X)[0], g.dirty);
      addEq(null, deps, (X) => D(X)[1] - T(X)[1], g.dirty);
    };
    if (g.fixed || g.free.length) for (const i of g.der) tieTo(i, (deps) => gp(g, deps));
    else for (const i of g.der.slice(1)) tieTo(i, (deps) => derived(H[g.der[0]], deps));
  }

  // kısıt denklemleri
  for (const c of params.constraints || []) {
    if (c.driving === false) continue;
    const deps = [];
    const fs = constraintEqs(c, deps, { point, curve, L, X: x, shared });
    if (fs) { applied.add(c.id); for (const f of fs) addEq(c.id, deps, f, true); }
  }

  if (all) { // analiz: bütün varlık değişkenleri
    for (const g of groups.values()) if (!g.fixed && g.free.length && g.hs.some((i) => H[i].ent)) useG(g);
    for (const Q of circles.values()) useS(Q.r);
    for (const Q of arcs.values()) { useS(Q.r); useS(Q.a0); useS(Q.a1); }
  }
  return { L, tol: 1e-13 * L, okTol: 1e-9 * L, x, x0: x.slice(), w, hs, eqs, groups, arcs, circles, H, applied, conflicts: [...new Set(conflicts.filter(Boolean))], structuralFail: conflicts.length > 0 };
}

/** Kısıtın artık fonksiyonları (geçersiz başvuruda null). X: başlangıç değerleri (işaret seçimi için). */
function constraintEqs(c, deps, { point, curve, L, X, shared }) {
  const R = c.refs || [];
  const v = Number(c.value);
  const nz = (q) => Math.max(q, TINY);
  const init = (f) => f(X);
  const side = (q) => (c.side === 1 || c.side === -1 ? c.side : sgn(q));
  const pc = () => { // [nokta, eğri] (sıra serbest)
    const pi = isPtRef(R[0]) ? 0 : isPtRef(R[1]) ? 1 : -1;
    if (pi < 0) return null;
    const P = point(R[pi], deps), K = curve(R[1 - pi], deps);
    return P && K ? [P, K] : null;
  };
  switch (c.type) {
    case 'horizontal': case 'vertical': {
      const i = c.type === 'horizontal' ? 1 : 0;
      let A, B;
      if (R.length === 1) { const K = curve(R[0], deps); if (!K || K.t !== 'L') return null; A = K.A; B = K.B; }
      else { A = point(R[0], deps); B = point(R[1], deps); if (!A || !B) return null; }
      return [(Y) => B(Y)[i] - A(Y)[i]];
    }
    case 'parallel': case 'perpendicular': {
      const K1 = curve(R[0], deps), K2 = curve(R[1], deps);
      if (!K1 || !K2 || K1.t !== 'L' || K2.t !== 'L') return null;
      const op = c.type === 'parallel' ? crs : dot;
      return [(Y) => { const d1 = sub(K1.B(Y), K1.A(Y)), d2 = sub(K2.B(Y), K2.A(Y)); return L * op(d1, d2) / nz(len(d1) * len(d2)); }];
    }
    case 'tangent': {
      const K1 = curve(R[0], deps), K2 = curve(R[1], deps);
      if (!K1 || !K2) return null;
      if (K1.t === 'L' && K2.t === 'L') return null;
      // ortak uçta teğetlik: uçtaki yarıçap doğrultusu çizgiye dik / iki yayın yarıçapları aynı doğruda (uzaklık
      // yazımı uç bağıyla birinci mertebede aynı satırı verir, rank düşer)
      const sh = K1.id && K2.id ? shared(K1.id, K2.id) : null;
      const u = (t) => [Math.cos(t), Math.sin(t)];
      if (sh && K1.t === 'C' && K2.t === 'C' && K1.ang && K2.ang) {
        const t1 = K1.ang(sh[0]), t2 = K2.ang(sh[1]);
        return [(Y) => L * crs(u(t1(Y)), u(t2(Y)))];
      }
      if (sh && (K1.t === 'L' ? K2.ang : K1.ang)) {
        const [Ln, Ar, k] = K1.t === 'L' ? [K1, K2, sh[1]] : [K2, K1, sh[0]];
        const t = Ar.ang(k);
        return [(Y) => { const d = sub(Ln.B(Y), Ln.A(Y)); return L * dot(d, u(t(Y))) / nz(len(d)); }];
      }
      if (K1.t === 'L' || K2.t === 'L') {
        const [Ln, Ci] = K1.t === 'L' ? [K1, K2] : [K2, K1];
        const sd = (Y) => { const a = Ln.A(Y), d = sub(Ln.B(Y), a); return crs(d, sub(Ci.C(Y), a)) / nz(len(d)); };
        const s = side(init(sd));
        return [(Y) => s * sd(Y) - Ci.R(Y)];
      }
      const D = (Y) => dist(K1.C(Y), K2.C(Y));
      const d0 = init(D), r1 = init(K1.R), r2 = init(K2.R);
      const ext = c.side === 1 ? true : c.side === -1 ? false : Math.abs(d0 - (r1 + r2)) <= Math.abs(d0 - Math.abs(r1 - r2));
      if (ext) return [(Y) => D(Y) - (K1.R(Y) + K2.R(Y))];
      const s = sgn(r1 - r2);
      return [(Y) => D(Y) - s * (K1.R(Y) - K2.R(Y))];
    }
    case 'equal': {
      const K1 = curve(R[0], deps), K2 = curve(R[1], deps);
      if (!K1 || !K2 || K1.t !== K2.t) return null;
      if (K1.t === 'L') return [(Y) => dist(K1.A(Y), K1.B(Y)) - dist(K2.A(Y), K2.B(Y))];
      return [(Y) => K1.R(Y) - K2.R(Y)];
    }
    case 'midpoint': {
      const q = pc();
      if (!q || q[1].t !== 'L') return null;
      const [P, K] = q;
      return [0, 1].map((i) => (Y) => P(Y)[i] - (K.A(Y)[i] + K.B(Y)[i]) / 2);
    }
    case 'symmetric': {
      if (!isPtRef(R[0]) || !isPtRef(R[1])) return null;
      const P1 = point(R[0], deps), P2 = point(R[1], deps), K = curve(R[2], deps);
      if (!P1 || !P2 || !K || K.t !== 'L') return null;
      return [
        (Y) => { const a = K.A(Y), d = sub(K.B(Y), a); return dot(sub(P2(Y), P1(Y)), d) / nz(len(d)); },
        (Y) => { const a = K.A(Y), d = sub(K.B(Y), a), p = P1(Y), q = P2(Y); return crs(d, sub([(p[0] + q[0]) / 2, (p[1] + q[1]) / 2], a)) / nz(len(d)); },
      ];
    }
    case 'onCurve': {
      const q = pc();
      if (!q) return null;
      const [P, K] = q;
      if (K.t === 'L') return [(Y) => { const a = K.A(Y), d = sub(K.B(Y), a); return crs(d, sub(P(Y), a)) / nz(len(d)); }];
      return [(Y) => dist(P(Y), K.C(Y)) - K.R(Y)];
    }
    case 'distance': {
      if (!(v >= 0)) return null;
      if (isPtRef(R[0]) && isPtRef(R[1])) {
        const P = point(R[0], deps), Q = point(R[1], deps);
        if (!P || !Q) return null;
        return [(Y) => dist(P(Y), Q(Y)) - v];
      }
      const q = pc();
      if (!q) return null;
      const [P, K] = q;
      const sd = K.t === 'L'
        ? (Y) => { const a = K.A(Y), d = sub(K.B(Y), a); return crs(d, sub(P(Y), a)) / nz(len(d)); }
        : (Y) => dist(P(Y), K.C(Y)) - K.R(Y);
      const s = side(init(sd));
      return [(Y) => s * sd(Y) - v];
    }
    case 'hdistance': case 'vdistance': {
      if (!(v >= 0)) return null;
      const P = point(R[0], deps), Q = point(R[1], deps);
      if (!P || !Q) return null;
      const i = c.type === 'hdistance' ? 0 : 1;
      const s = side(init((Y) => Q(Y)[i] - P(Y)[i]));
      return [(Y) => s * (Q(Y)[i] - P(Y)[i]) - v];
    }
    case 'length': {
      const K = curve(R[0], deps);
      if (!K || K.t !== 'L' || !(v > 0)) return null;
      return [(Y) => dist(K.A(Y), K.B(Y)) - v];
    }
    case 'radius': case 'diameter': {
      const K = curve(R[0], deps);
      if (!K || K.t !== 'C' || !(v > 0)) return null;
      const k = c.type === 'radius' ? 1 : 2;
      return [(Y) => k * K.R(Y) - v];
    }
    case 'angle': {
      const K1 = curve(R[0], deps), K2 = curve(R[1], deps);
      if (!K1 || !K2 || K1.t !== 'L' || K2.t !== 'L' || !(v >= 0 && v <= 180)) return null;
      const cs = (Y) => { const d1 = sub(K1.B(Y), K1.A(Y)), d2 = sub(K2.B(Y), K2.A(Y)), n = nz(len(d1) * len(d2)); return [crs(d1, d2) / n, dot(d1, d2) / n]; };
      const s = side(init(cs)[0]);
      // işaretli açı farkı (−π, π] aralığına sarılır: tek kök. sin(θ − s·v) = 0 biçimi θ = s·v + 180°'de de sıfır
      // olur ve çözücü ters yöndeki çizgiye gidebilirdi.
      const tv = s * v * RAD;
      return [(Y) => { const [si, co] = cs(Y); const d = Math.atan2(si, co) - tv; return L * (d - 2 * Math.PI * Math.round(d / (2 * Math.PI))); }];
    }
    default: return null;
  }
}

// ---------------------------------------------------------------------------------------------------------------
// sayısal çözüm
// ---------------------------------------------------------------------------------------------------------------
function cholSolve(A, m, b) {
  for (let j = 0; j < m; j++) {
    let s = A[j * m + j];
    for (let k = 0; k < j; k++) s -= A[j * m + k] * A[j * m + k];
    if (!(s > 0)) return null;
    const d = Math.sqrt(s);
    A[j * m + j] = d;
    for (let i = j + 1; i < m; i++) {
      let t = A[i * m + j];
      for (let k = 0; k < j; k++) t -= A[i * m + k] * A[j * m + k];
      A[i * m + j] = t / d;
    }
  }
  const y = Float64Array.from(b);
  for (let i = 0; i < m; i++) { let t = y[i]; for (let k = 0; k < i; k++) t -= A[i * m + k] * y[k]; y[i] = t / A[i * m + i]; }
  for (let i = m - 1; i >= 0; i--) { let t = y[i]; for (let k = i + 1; k < m; k++) t -= A[k * m + i] * y[k]; y[i] = t / A[i * m + i]; }
  return y;
}

const maxAbs = (f) => { let m = 0; for (const v of f) m = Math.max(m, Math.abs(v)); return Number.isFinite(m) ? m : Infinity; };
const sumSq = (f) => { let s = 0; for (const v of f) s += v * v; return Number.isFinite(s) ? s : Infinity; };

/** Sayısal Jacobian satırları: her denklem için deps sırasıyla türevler */
function jacobian(S, eqs) {
  const X = S.x;
  return eqs.map((e) => e.deps.map((j) => {
    const xj = X[j], h = S.hs[j];
    X[j] = xj + h; const fp = e.f(X);
    X[j] = xj - h; const fm = e.f(X);
    X[j] = xj;
    return (fp - fm) / (2 * h);
  }));
}

/** Tek bileşeni çöz (S.x yerinde değişir). Dönüş { ok, iters, f } */
function solveComponent(S, eqs, maxIter) {
  const X = S.x, m = eqs.length, tol = S.tol;
  const F = () => Float64Array.from(eqs, (e) => e.f(X));
  let f = F(), n2 = sumSq(f), mu = 1e-14, it = 0, nudges = 0, stall = 0;
  while (it < maxIter) {
    if (maxAbs(f) <= tol) return { ok: true, iters: it, f };
    const J = jacobian(S, eqs);
    // tekil başlangıç (ör. üst üste iki nokta arasında uzaklık): türevsiz satırın değişkenlerini biraz kaydır
    let nudged = false;
    for (let i = 0; i < m && nudges < 8; i++) {
      if (Math.abs(f[i]) <= tol || J[i].some((v) => Math.abs(v) > 1e-12)) continue;
      const d = eqs[i].deps;
      if (!d.length) continue;
      X[d[0]] += 10 * S.hs[d[0]];
      if (d.length > 1) X[d[1]] += 6 * S.hs[d[1]];
      nudges++; nudged = true;
    }
    if (nudged) { f = F(); n2 = sumSq(f); it++; continue; }
    // A = J W⁻¹ Jᵀ (sütun listeleriyle)
    const cols = new Map();
    J.forEach((row, i) => row.forEach((v, k) => { if (v === 0) return; const j = eqs[i].deps[k]; let l = cols.get(j); if (!l) cols.set(j, (l = [])); l.push(i, v); }));
    const A0 = new Float64Array(m * m);
    for (const [j, l] of cols) {
      const iw = 1 / S.w[j];
      for (let p = 0; p < l.length; p += 2) for (let q = 0; q < l.length; q += 2) A0[l[p] * m + l[q]] += l[p + 1] * l[q + 1] * iw;
    }
    let dmax = 0;
    for (let i = 0; i < m; i++) dmax = Math.max(dmax, A0[i * m + i]);
    if (!(dmax > 0)) break;
    const rhs = f.map((v) => -v);
    let accepted = false;
    while (mu < 1e8) {
      const A = Float64Array.from(A0);
      for (let i = 0; i < m; i++) A[i * m + i] += mu * dmax;
      const y = cholSolve(A, m, rhs);
      if (!y) { mu = Math.max(mu * 100, 1e-12); continue; }
      const old = new Map();
      for (const [j, l] of cols) {
        let s = 0;
        for (let p = 0; p < l.length; p += 2) s += l[p + 1] * y[l[p]];
        old.set(j, X[j]);
        X[j] += s / S.w[j];
      }
      const f2 = F(), m2 = sumSq(f2);
      if (m2 < n2 || maxAbs(f2) <= tol) {
        stall = m2 > n2 * (1 - 1e-10) ? stall + 1 : 0;
        f = f2; n2 = m2; mu = Math.max(mu / 10, 1e-15); accepted = true;
        break;
      }
      for (const [j, v] of old) X[j] = v;
      mu *= 10;
    }
    it++;
    if (!accepted || stall >= 3) break;
  }
  return { ok: maxAbs(f) <= S.okTol, iters: it, f };
}

/** Bağımsız bileşenler (değişken birleşim-bul). Dönüş: [{ eqs, vars:Set, seed }] ve sabit denklemler */
function components(S) {
  const n = S.x.length;
  const par = Array.from({ length: n }, (_, i) => i);
  const find = (i) => { while (par[i] !== i) { par[i] = par[par[i]]; i = par[i]; } return i; };
  for (const e of S.eqs) for (let k = 1; k < e.deps.length; k++) { const a = find(e.deps[0]), b = find(e.deps[k]); if (a !== b) par[b] = a; }
  const comps = new Map(), constant = [];
  for (const e of S.eqs) {
    if (!e.deps.length) { constant.push(e); continue; }
    const r = find(e.deps[0]);
    let c = comps.get(r);
    if (!c) comps.set(r, (c = { eqs: [], vars: new Set(), seed: false }));
    c.eqs.push(e);
    for (const j of e.deps) c.vars.add(j);
    if (e.seed) c.seed = true;
  }
  for (const g of S.groups.values()) {
    if (g.dirty && g.vi >= 0) { const c = comps.get(find(g.vi)); if (c) c.seed = true; }
  }
  return { comps: [...comps.values()], constant };
}

/** Bir aşama: kur, bileşenleri çöz, geri yaz. */
function runOnce(params, opts) {
  const S = build(params, opts);
  const fail = (conflicts, maxResidual = Infinity, iters = 0) => ({ ok: false, params: clone(params), maxResidual, iters, conflicts: [...new Set(conflicts.filter(Boolean))], moved: [] });
  if (S.structuralFail) return fail(S.conflicts);
  const { comps, constant } = components(S);
  const bad = [];
  for (const e of constant) if (Math.abs(e.f(S.x)) > S.okTol) bad.push(e.cid);
  if (bad.length) return fail(bad);
  const active = new Uint8Array(S.x.length);
  let iters = 0, maxRes = 0;
  for (const c of comps) {
    if (!c.seed) continue;
    // zaten sağlanmış bileşene dokunma (sürüklemede başka bileşenler titremesin)
    const f0 = maxAbs(c.eqs.map((e) => e.f(S.x)));
    if (f0 <= S.okTol) { maxRes = Math.max(maxRes, f0); continue; }
    const maxIter = opts.maxIter || Math.max(80, Math.min(200, 60 + Math.floor(c.eqs.length / 2)));
    const r = solveComponent(S, c.eqs, maxIter);
    iters += r.iters;
    if (!r.ok) {
      const big = Math.max(100 * S.tol, 1e-7 * S.L);
      let cids = c.eqs.filter((e, i) => e.cid && Math.abs(r.f[i]) > big).map((e) => e.cid);
      if (!cids.length) cids = c.eqs.filter((e, i) => e.cid && Math.abs(r.f[i]) > S.tol).map((e) => e.cid);
      if (!cids.length) cids = c.eqs.filter((e) => e.cid).map((e) => e.cid);
      return fail(cids, maxAbs(r.f), iters);
    }
    maxRes = Math.max(maxRes, maxAbs(r.f));
    for (const j of c.vars) active[j] = 1;
  }
  return writeBack(params, S, active, iters, maxRes, fail);
}

/** Çözümü taslak kopyasına yaz; geçersiz sonuç (r ≤ 0, yayın yönü dönmüş) → başarısız. */
function writeBack(params, S, active, iters, maxRes, fail) {
  const out = clone(params);
  const byId = new Map(out.ents.map((e) => [e.id, e]));
  const moved = new Set();
  const X = S.x;
  const isAct = (s) => s.vi >= 0 && active[s.vi];
  const valOf = (s) => (s.vi >= 0 ? X[s.vi] : s.val);
  for (const g of S.groups.values()) {
    if (!g.free.length) continue;
    const written = g.dirty || (g.vi >= 0 && active[g.vi]);
    if (!written) continue;
    const v = g.fixed ? g.fixed : g.vi >= 0 ? [X[g.vi], X[g.vi + 1]] : g.val;
    for (const i of g.free) {
      const h = S.H[i];
      if (!h.ent) continue;
      if (h.pos[0] === v[0] && h.pos[1] === v[1]) continue;
      const e = byId.get(h.ent.id);
      const P = [v[0], v[1]];
      if (h.k === 'a') e.a = P; else if (h.k === 'b') e.b = P; else if (h.k === 'p') e.p = P;
      else if (h.k === 'c') e.c = P; else if (/^pt\d+$/.test(h.k)) e.pts[Number(h.k.slice(2))] = P;
      moved.add(e.id);
    }
  }
  const sizeTol = 1e-12 * S.L;
  for (const [id, Q] of S.circles) {
    if (!isAct(Q.r)) continue;
    const r = X[Q.r.vi];
    if (!(r > sizeTol)) return fail(cidsOf(params, id), Infinity, iters);
    const e = byId.get(id);
    if (e.r !== r) { e.r = r; moved.add(id); }
  }
  for (const [id, Q] of S.arcs) {
    if (!(isAct(Q.r) || isAct(Q.a0) || isAct(Q.a1))) continue;
    const e = byId.get(id);
    const r = valOf(Q.r), a0 = valOf(Q.a0), a1 = valOf(Q.a1);
    const sw = a1 - a0;
    if (!(r > sizeTol) || !(sw > 1e-9) || sw > 2 * Math.PI + 1e-9) return fail(cidsOf(params, id), Infinity, iters);
    if (Q.r.vi >= 0 && X[Q.r.vi] !== S.x0[Q.r.vi]) e.r = r;
    if (Q.a0.vi >= 0 && X[Q.a0.vi] !== S.x0[Q.a0.vi]) e.a0 = mod360(a0 / RAD);
    if (Q.a1.vi >= 0 && X[Q.a1.vi] !== S.x0[Q.a1.vi]) e.a1 = mod360(a1 / RAD);
    moved.add(id);
  }
  return { ok: true, params: out, maxResidual: maxRes, iters, conflicts: [], moved: [...moved] };
}

/** Varlığa başvuran kısıt kimlikleri */
function cidsOf(params, entId) {
  return (params.constraints || []).filter((c) => (c.refs || []).some((r) => r && r.e === entId)).map((c) => c.id);
}

/**
 * Taslağı kısıtlara göre çöz. opts: { weights: {entId: w}, drag: {ref,to} | [{ref,to}], maxIter, joinFrom }.
 * joinFrom: örtük çakışıklık gruplarının kurulacağı taslak (sürüklemede sürükleme başındaki taslak).
 * Sürükleme önce nokta hedefte sabit tutularak çözülür; olmazsa nokta hedefte ağır başlatılıp serbest bırakılır.
 * Dönüş: { ok, params, maxResidual, iters, conflicts, moved }. ok=false → params girdiyle aynı geometri.
 */
export function solve(params, opts = {}) {
  if (!hasConstraints(params)) return { ok: true, params: clone(params), maxResidual: 0, iters: 0, conflicts: [], moved: [] };
  const drags = opts.drag ? (Array.isArray(opts.drag) ? opts.drag : [opts.drag]) : [];
  const base = { weights: opts.weights || {}, maxIter: opts.maxIter, joinFrom: opts.joinFrom || null };
  if (!drags.length) return runOnce(params, base);
  const r1 = runOnce(params, { ...base, hold: drags });
  if (r1.ok) return r1;
  const r2 = runOnce(params, { ...base, start: drags });
  return r2.ok ? r2 : { ...r2, conflicts: r2.conflicts.length ? r2.conflicts : r1.conflicts };
}

// ---------------------------------------------------------------------------------------------------------------
// serbestlik analizi
// ---------------------------------------------------------------------------------------------------------------
/**
 * Taslağın serbestlik analizi (çözülmüş geometride). Satırlar sırayla (bağlar, sonra kısıtlar oluşturma sırasıyla)
 * dikgenleştirilir: bağımlı satır → gereksiz kısıt. Değişkenin satır uzayına izdüşümü 1 ise değişken belirlidir.
 * Dönüş: { status: 'none'|'under'|'full'|'over'|'skipped', dof, n, rank, redundant, conflicts, fullEnts: Set }
 */
export function analyzeDof(params, { limit = 600 } = {}) {
  const has = hasConstraints(params);
  const S = build(params, { all: true });
  const n = S.x.length;
  const out = { status: has ? 'under' : 'none', dof: n, n, rank: 0, redundant: [], conflicts: [], fullEnts: new Set() };
  if (n > limit) return { ...out, status: has ? 'skipped' : 'none', dof: NaN };
  if (S.structuralFail) return { ...out, status: 'over', dof: NaN, conflicts: S.conflicts };
  const f = S.eqs.map((e) => e.f(S.x));
  out.conflicts = [...new Set(S.eqs.filter((e, i) => e.cid && Math.abs(f[i]) > S.okTol).map((e) => e.cid))];
  const J = jacobian(S, S.eqs);
  const sc = S.w.map((w) => 1 / Math.sqrt(w));
  // bileşenler
  const par = Array.from({ length: n }, (_, i) => i);
  const find = (i) => { while (par[i] !== i) { par[i] = par[par[i]]; i = par[i]; } return i; };
  S.eqs.forEach((e) => { for (let k = 1; k < e.deps.length; k++) { const a = find(e.deps[0]), b = find(e.deps[k]); if (a !== b) par[b] = a; } });
  const comps = new Map();
  S.eqs.forEach((e, i) => {
    if (!e.deps.length) return;
    const r = find(e.deps[0]);
    if (!comps.has(r)) comps.set(r, []);
    comps.get(r).push(i);
  });
  const det = new Uint8Array(n);
  const redundant = new Set();
  let rank = 0;
  for (const rows of comps.values()) {
    const vars = [...new Set(rows.flatMap((i) => S.eqs[i].deps))];
    const loc = new Map(vars.map((j, k) => [j, k]));
    const m = vars.length;
    const Q = [];
    for (const i of rows) {
      const v = new Float64Array(m);
      S.eqs[i].deps.forEach((j, k) => { v[loc.get(j)] = J[i][k] * sc[j]; });
      let n0 = 0;
      for (const a of v) n0 += a * a;
      n0 = Math.sqrt(n0);
      if (n0 > 1e-12) {
        for (let pass = 0; pass < 2; pass++) for (const q of Q) { let d = 0; for (let k = 0; k < m; k++) d += v[k] * q[k]; for (let k = 0; k < m; k++) v[k] -= d * q[k]; }
        let nr = 0;
        for (const a of v) nr += a * a;
        nr = Math.sqrt(nr);
        if (nr > 1e-9 * n0) { for (let k = 0; k < m; k++) v[k] /= nr; Q.push(v); continue; }
      }
      if (S.eqs[i].cid) redundant.add(S.eqs[i].cid);
    }
    rank += Q.length;
    vars.forEach((j, k) => { let s = 0; for (const q of Q) s += q[k] * q[k]; if (s > 1 - 1e-8) det[j] = 1; });
  }
  const gDet = (g) => g.fixed || (g.vi >= 0 && det[g.vi] && det[g.vi + 1]) || (!g.free.length && g.der.length);
  const sDet = (s) => s.vi >= 0 && det[s.vi];
  const byEnt = new Map();
  for (const h of S.H) if (h.ent && h.free) { if (!byEnt.has(h.ent.id)) byEnt.set(h.ent.id, []); byEnt.get(h.ent.id).push(h.g); }
  for (const e of params.ents || []) {
    let ok = (byEnt.get(e.id) || []).every(gDet);
    if (e.type === 'circle') ok = ok && sDet(S.circles.get(e.id).r);
    if (e.type === 'arc') { const A = S.arcs.get(e.id); ok = ok && sDet(A.r) && sDet(A.a0) && sDet(A.a1); }
    if (ok) out.fullEnts.add(e.id);
  }
  out.rank = rank;
  out.dof = n - rank;
  out.redundant = [...redundant];
  if (has) out.status = out.conflicts.length || out.redundant.length ? 'over' : out.dof === 0 ? 'full' : 'under';
  return out;
}

// ---------------------------------------------------------------------------------------------------------------
// kısıt ekleme, ölçü değeri
// ---------------------------------------------------------------------------------------------------------------
const EQN = { coincident: 2, concentric: 2, fix: 2, midpoint: 2, symmetric: 2 };

/** Ölçü değeri geçerli mi (uzunluk/yarıçap/çap > 0, yatay/dikey uzaklık ≥ 0, açı (0, 180]) */
export function validValue(c, v) {
  if (!Number.isFinite(v)) return false;
  const R = c.refs || [];
  switch (c.type) {
    case 'length': case 'radius': case 'diameter': return v > 0;
    case 'hdistance': case 'vdistance': return v >= 0;
    case 'distance': return isPtRef(R[0]) && isPtRef(R[1]) ? v > 0 : v >= 0;
    case 'angle': return v > 0 && v <= 180;
    default: return false;
  }
}

/** Oluşturma anındaki yön işareti (çözüm dalı sıçramasın) */
function sideOf(params, c) {
  const ents = params.ents || [];
  const R = c.refs || [];
  const s = (q) => (Number.isFinite(q) && q !== 0 ? sgn(q) : 1);
  const P = (i) => refPoint(ents, R[i]), K = (i) => refCurve(ents, R[i]);
  switch (c.type) {
    case 'hdistance': case 'vdistance': { const p = P(0), q = P(1); if (!p || !q) return undefined; const i = c.type === 'hdistance' ? 0 : 1; return s(q[i] - p[i]); }
    case 'distance': {
      if (isPtRef(R[0]) && isPtRef(R[1])) return undefined;
      const pi = isPtRef(R[0]) ? 0 : 1, p = P(pi), k = K(1 - pi);
      if (!p || !k) return undefined;
      return k.t === 'L' ? s(lineDist(p, k.a, k.b)) : s(dist(p, k.c) - k.r);
    }
    case 'angle': { const a = K(0), b = K(1); if (!a || !b || a.t !== 'L' || b.t !== 'L') return undefined; return s(crs(sub(a.b, a.a), sub(b.b, b.a))); }
    case 'tangent': {
      const a = K(0), b = K(1);
      if (!a || !b || (a.t === 'L' && b.t === 'L')) return undefined;
      if (a.t === 'L' || b.t === 'L') { const [l, k] = a.t === 'L' ? [a, b] : [b, a]; return s(lineDist(k.c, l.a, l.b)); }
      const d = dist(a.c, b.c);
      return Math.abs(d - (a.r + b.r)) <= Math.abs(d - Math.abs(a.r - b.r)) ? 1 : -1;
    }
    default: return undefined;
  }
}

/**
 * Kısıt ekle: değer (yoksa ölçülür) ve yön doldurulur, kimlik k<n> verilir, taslak çözülür.
 * Dönüş: { ok, params?, id?, reason?: 'invalid'|'conflict'|'redundant', conflicts? }. Girdi değişmez.
 */
export function addConstraint(params, c0) {
  const T = c0 && CTYPES[c0.type];
  const invalid = { ok: false, reason: 'invalid' };
  if (!T) return invalid;
  const c = clone(c0);
  delete c.id;
  c.refs = Array.isArray(c.refs) ? c.refs : [];
  if (!c.refs.length) return invalid;
  if (c.refs.length === 2 && JSON.stringify(c.refs[0]) === JSON.stringify(c.refs[1])) return invalid;
  if (T.dim) {
    if (c.value === undefined || c.value === null) c.value = measure(params, c);
    c.value = Number(c.value);
    if (!Number.isFinite(measure(params, c)) || !validValue(c, c.value)) return invalid;
  }
  if (c.side === undefined) { const s = sideOf(params, c); if (s !== undefined) c.side = s; }
  if (c.type === 'fix' && !Array.isArray(c.at)) { const p = refPoint(params.ents, c.refs[0]); if (!p) return invalid; c.at = p; }
  const used = new Set((params.constraints || []).map((q) => q.id));
  let n = params.kseq || 0;
  do { n++; } while (used.has(`k${n}`));
  c.id = `k${n}`;
  const next = { ...params, constraints: [...(params.constraints || []), c], kseq: n };
  if (c.driving === false) return T.dim ? { ok: true, params: clone(next), id: c.id } : invalid;
  if (!build(next).applied.has(c.id)) return invalid;
  const sol = solve(next);
  if (!sol.ok) return { ok: false, reason: 'conflict', conflicts: sol.conflicts };
  const after = analyzeDof(sol.params);
  if (Number.isFinite(after.dof)) {
    const before = analyzeDof({ ...sol.params, constraints: params.constraints || [] });
    // iki denklemli kısıt (çakışık / sabit / orta nokta / simetrik) en az 1 serbestlik derecesi düşürüyorsa kabul edilir;
    // hiç düşürmüyorsa (0) gerçekten yeni bir şey eklemiyordur ve reddedilir
    if (Number.isFinite(before.dof) && before.dof - after.dof < 1) return { ok: false, reason: 'redundant' };
  }
  return { ok: true, params: sol.params, id: c.id };
}

/** Sürülen ölçünün değerini değiştir ve çöz. Dönüş: { ok, params?, reason?, conflicts? } */
export function setValue(params, id, v) {
  const c = (params.constraints || []).find((q) => q.id === id);
  v = Number(v);
  if (!c || !CTYPES[c.type]?.dim || c.driving === false || !validValue(c, v)) return { ok: false, reason: 'invalid' };
  const next = { ...params, constraints: params.constraints.map((q) => (q.id === id ? { ...q, value: v } : q)) };
  const r = solve(next);
  if (!r.ok) return { ok: false, reason: 'conflict', conflicts: r.conflicts };
  // ayrı noktaları üst üste getiren değer (ör. genişlik 0) reddedilir: birleşen uçlar bir daha ayrılamazdı
  if (newMerges(params, r.params)) return { ok: false, reason: 'conflict', conflicts: [id] };
  return { ok: true, params: r.params };
}

/** after'da aynı yere düşen ama before'da ayrı olan tutamak var mı (örtük çakışıklık gruplarına göre)? */
function newMerges(before, after) {
  const gOf = (params) => {
    const S = build(params, { all: true });
    const m = new Map();
    for (const h of S.H) if (h.ent) m.set(`${h.ent.id}:${h.k}`, h.g);
    return m;
  };
  const gb = gOf(before), ga = gOf(after);
  const seen = new Map();
  for (const [key, g] of ga) {
    const b = gb.get(key);
    if (!b) continue;
    const prev = seen.get(g);
    if (prev === undefined) seen.set(g, b);
    else if (prev !== b) return true;
  }
  return false;
}

/** Varlığın uzunluk ya da yarıçap/çap alanını süren ölçü (yoksa null) */
export function governing(params, entId, what) {
  const types = what === 'length' ? ['length'] : ['radius', 'diameter'];
  return (params.constraints || []).find((c) => c.driving !== false && types.includes(c.type) && c.refs?.[0]?.e === entId && c.refs[0].k == null) || null;
}

/** Kısıtın başvurduğu varlık kimlikleri */
export function constraintRefsEnts(c) {
  return [...new Set((c.refs || []).filter((r) => r && r.e != null).map((r) => r.e))];
}

const fmtNum = (v) => (Number.isFinite(v) ? String(Number(v.toPrecision(6))) : '?');

/** Liste etiketi: "Uzunluk 2.5", referans ölçü parantezli. tr: çeviri işlevi */
export function constraintLabel(c, tr = (s) => s) {
  const T = CTYPES[c.type];
  if (!T) return String(c.type);
  let s = tr(T.label);
  if (T.dim) s += ` ${fmtNum(Number(c.value))}${c.type === 'angle' ? '°' : ''}`;
  return c.driving === false ? `(${s})` : s;
}

// ---------------------------------------------------------------------------------------------------------------
// kısıt bakımı (düzenleme işlemlerinden sonra; params yerinde değişir ve döner)
// ---------------------------------------------------------------------------------------------------------------
/** Var olmayan varlığa/tutamağa başvuran kısıtları at; liste boşalırsa constraints/kseq alanları kalkar. */
export function prune(params) {
  const byId = new Map((params.ents || []).map((e) => [e.id, e]));
  const okRef = (r) => {
    if (!r) return false;
    if (r.o != null) return r.o === 'origin' || r.o === 'x' || r.o === 'y';
    const e = byId.get(r.e);
    if (!e) return false;
    if (r.k == null) return e.type === 'line' || e.type === 'circle' || e.type === 'arc';
    return handlesOf(e, true).some(([k]) => k === r.k);
  };
  if (Array.isArray(params.constraints)) params.constraints = params.constraints.filter((c) => CTYPES[c.type] && (c.refs || []).length && c.refs.every(okRef));
  if (!hasConstraints(params)) { delete params.constraints; delete params.kseq; }
  return params;
}

/**
 * Yerinde döndürme / aynalama / taşıma sonrası (params değiştirilir). ids: aynı dönüşümü görmüş varlıklar (aynada
 * eksen de). Bütün başvuruları bu kümede olan kısıtların yönü (side) yeni geometriden yeniden hesaplanır: 180°
 * döndürme ya da ayna yatay/dikey uzaklıkların, açıların ve teğetliklerin yönünü çevirir. mirrored: aynalanan
 * yayların uçları yer değiştirir (a0 ↔ a1), bu yüzden onlara başvuran s/e takas edilir.
 */
export function afterTransform(params, ids, { mirrored = false } = {}) {
  if (!hasConstraints(params)) return params;
  const set = new Set(ids);
  const arcs = mirrored ? new Set(ids.filter((id) => (params.ents || []).some((e) => e.id === id && e.type === 'arc'))) : new Set();
  for (const c of params.constraints) {
    for (const r of c.refs || []) if (r && arcs.has(r.e) && (r.k === 's' || r.k === 'e')) r.k = r.k === 's' ? 'e' : 's';
    if (c.side === undefined) continue;
    if (!(c.refs || []).every((r) => r && r.e != null && set.has(r.e))) continue;
    const sd = sideOf(params, c);
    if (sd !== undefined) c.side = sd;
  }
  return params;
}

/**
 * Kırpma / bölme sonrası (before: işlemden önceki kopya, after: işlenmiş taslak, id: kırpılan varlık).
 * Yeri değişen uca başvuranlar düşer (bölmede o uç yeni parçaya geçtiyse oraya taşınır); kırpılan çizginin
 * uzunluk, eşitlik ve orta nokta kısıtları düşer; yön kısıtları kalır.
 */
export function afterTrim(before, after, id) {
  if (!hasConstraints(after)) return prune(after);
  const eb = (before.ents || []).find((e) => e.id === id), ea = (after.ents || []).find((e) => e.id === id);
  const mt = mergeTol(before.ents || []);
  const posB = new Map(eb ? handlesOf(eb, true) : []), posA = new Map(ea ? handlesOf(ea, true) : []);
  const oldIds = new Set((before.ents || []).map((e) => e.id));
  const fresh = (after.ents || []).filter((e) => !oldIds.has(e.id));
  const remap = (r) => {
    if (!r || r.e !== id || r.k == null) return r;
    const p = posB.get(r.k), q = posA.get(r.k);
    if (p && q && dist(p, q) <= mt) return r;
    if (p) for (const n of fresh) for (const [k, h] of handlesOf(n, true)) if (k !== 'c' && dist(h, p) <= mt) return { e: n.id, k };
    return null;
  };
  const extra = [];
  const usedIds = new Set(after.constraints.map((c) => c.id));
  let kseq = after.kseq || 0;
  const freshLines = ea && ea.type === 'line' ? fresh.filter((e) => e.type === 'line') : [];
  after.constraints = after.constraints.filter((c) => {
    const onCurve = (c.refs || []).some((r) => r && r.e === id && r.k == null);
    if (onCurve && ea && ea.type === 'line' && (c.type === 'length' || c.type === 'equal' || c.type === 'midpoint')) return false;
    const refs = (c.refs || []).map(remap);
    if (refs.some((r) => r === null)) return false;
    c.refs = refs;
    // kırpmayla ikiye bölünen çizginin yeni parçası yatay / dikey / paralel kısıtlarını miras alır
    if (onCurve && freshLines.length && (c.type === 'horizontal' || c.type === 'vertical' || c.type === 'parallel')) {
      for (const fl of freshLines) {
        do { kseq++; } while (usedIds.has(`k${kseq}`));
        usedIds.add(`k${kseq}`);
        extra.push({
          ...clone(c),
          id: `k${kseq}`,
          refs: c.refs.map((r) => (r && r.e === id && r.k == null ? { e: fl.id } : clone(r))),
        });
      }
    }
    return true;
  });
  if (extra.length) { after.constraints.push(...extra); after.kseq = kseq; }
  return prune(after);
}

/**
 * Köşe yuvarlama / pah sonrası "sanal köşe" (corner: findCorner sonucu). Köşeye başvuran kısıt ya da kısalan
 * kenarda uzunluk ölçüsü varsa eski köşeye yardımcı nokta eklenir, iki kenarın doğrusu üzerinde tutulur, köşe
 * başvuruları ona taşınır, uzunluk ölçüsü "diğer uç – sanal köşe" uzaklığına çevrilir. Kısalan çizgilerin eşitlik
 * ve orta nokta kısıtları düşer.
 */
export function keepCorner(before, after, corner) {
  if (!hasConstraints(after) || !corner) return prune(after);
  const entB = (id) => (before.ents || []).find((e) => e.id === id);
  const sides = [corner.a, corner.b];
  const cref = sides.map(({ id, end }) => ({ e: id, k: entB(id)?.type === 'arc' ? (end === 0 ? 's' : 'e') : end === 0 ? 'a' : 'b' }));
  const isCorner = (r) => !!r && r.k != null && cref.some((q) => q.e === r.e && q.k === r.k);
  const short = new Set(sides.map((s) => s.id).filter((id) => entB(id)?.type === 'line'));
  const onShort = (c) => (c.refs || []).some((r) => r && r.k == null && short.has(r.e));
  after.constraints = after.constraints.filter((c) => !((c.type === 'equal' || c.type === 'midpoint') && onShort(c)));
  const isLen = (c) => c.type === 'length' && short.has(c.refs?.[0]?.e);
  if (!after.constraints.some((c) => isLen(c) || (c.refs || []).some(isCorner))) return prune(after);
  const pt = addEnt(after, { type: 'point', p: [corner.p[0], corner.p[1]], cons: true });
  const V = { e: pt.id, k: 'p' };
  const out = [];
  for (const c of after.constraints) {
    if (isLen(c)) {
      const k = cref.find((q) => q.e === c.refs[0].e).k;
      out.push({ ...c, type: 'distance', refs: [{ e: c.refs[0].e, k: k === 'a' ? 'b' : 'a' }, V] });
      continue;
    }
    if (!(c.refs || []).some(isCorner)) { out.push(c); continue; }
    const refs = c.refs.map((r) => (isCorner(r) ? V : r));
    if (refs.filter((r) => r === V).length >= 2) continue;
    out.push({ ...c, refs });
  }
  const used = new Set(out.map((c) => c.id));
  let n = after.kseq || 0;
  for (const { id } of sides) {
    do { n++; } while (used.has(`k${n}`));
    out.push({ id: `k${n}`, type: 'onCurve', refs: [V, { e: id }] });
  }
  after.constraints = out;
  after.kseq = n;
  return prune(after);
}
