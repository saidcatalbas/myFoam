// myFoam CAD: katılarda 3B radyus / pah. DOM'dan bağımsızdır (node ile test edilir).
//
// Kenar = iki farklı etiketli yüzün buluştuğu yer (etiket "düğümId|yüzAnahtarı", boolean'dan sonra da korunur);
// ölçü değişince aynı iki yüz yine buluşur ve kenar yeniden bulunur. Seçilen kenarlar boyunca ince bir "araç" tüpü
// kurulur: kesiti kenar noktası, iki teğet noktası ve aradaki yay (pahta düz kesim). Dışbükey kenarda (malzeme açısı
// < 180°) araç katıdan çıkarılır, içbükey kenarda (iç köşe) katıya eklenir (dolgu). Zincir içinde ardışık kesitler
// gönye düzleminde birleşir; dik üç yüzlü bir köşede üç yuvarlatılmış kenar küre parçasıyla kapanır.
import { polygon, union, subtract, toMesh, triangulateRings, pointInSolid } from './kernel.js';

const sub = (a, b) => [a[0] - b[0], a[1] - b[1], a[2] - b[2]];
const add = (a, b) => [a[0] + b[0], a[1] + b[1], a[2] + b[2]];
const mul = (a, s) => [a[0] * s, a[1] * s, a[2] * s];
const dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
const cross = (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
const len = (a) => Math.hypot(a[0], a[1], a[2]);
const unit = (a) => { const l = len(a); return l > 0 ? [a[0] / l, a[1] / l, a[2] / l] : [0, 0, 0]; };
const clamp1 = (x) => Math.max(-1, Math.min(1, x));

const COS_FLAT = Math.cos(Math.PI / 180);       // yüzler arası açı < 1° → kenar değil (eş düzlemli)
const COS_FILLET_SMOOTH = Math.cos((20 * Math.PI) / 180); // radyus yüzü ile teğet komşu yüz arasındaki yumuşak geçiş eşiği
const COS_SMOOTH = Math.cos(Math.PI / 6);       // zincirde dönüş < 30° → gönyeyle birleşir
const OPEN_END = 0.3;                           // uç yüzü normali · kenar yönü ≥ bu → açık uç (araç uç yüzünün dışına uzar)
const EXT = 0.05;                               // araç kesitinin yüzlerin dışına (dolguda içine) uzatılması (× ölçü)
// araç kurgusu seçenekleri (sonucu değiştirmez): ilk ikisi her zaman, kalanı sonuç kapalı çıkmazsa zincir zincir denenir
const TOOL_VARIANTS = [
  { exact: true, ext: EXT, flip: false }, { exact: false, ext: EXT, flip: false },
  { exact: true, ext: EXT, flip: true }, { exact: false, ext: EXT, flip: true },
  { exact: true, ext: 1.6 * EXT, flip: false }, { exact: false, ext: 1.6 * EXT, flip: true },
  { exact: true, ext: 0.6 * EXT, flip: true }, { exact: false, ext: 0.6 * EXT, flip: false },
];

// ---------------------------------------------------------------------------------------------------------------
// kenar bulma
// ---------------------------------------------------------------------------------------------------------------
const CACHE = new WeakMap();

/** Katının kaynaklı ağı ve kenarları (önbellekli: aynı çokgen dizisi için bir kez hesaplanır). */
function analyze(polys) {
  let A = CACHE.get(polys);
  if (A) return A;
  const me = toMesh(polys);
  const P = me.positions, T = me.tris, nT = T.length / 3;
  const pt = (i) => [P[3 * i], P[3 * i + 1], P[3 * i + 2]];
  const tag = (t) => me.regions[me.tags[t]];
  const tn = new Array(nT);
  const area = {};
  const vtris = Array.from({ length: me.nPoints }, () => []);
  for (let t = 0; t < nT; t++) {
    const a = pt(T[3 * t]), b = pt(T[3 * t + 1]), c = pt(T[3 * t + 2]);
    const n = cross(sub(b, a), sub(c, a));
    tn[t] = unit(n);
    area[tag(t)] = (area[tag(t)] || 0) + len(n) / 2;
    for (let k = 0; k < 3; k++) vtris[T[3 * t + k]].push(t);
  }
  const emap = new Map();
  for (let t = 0; t < nT; t++) {
    for (let k = 0; k < 3; k++) {
      const a = T[3 * t + k], b = T[3 * t + (k + 1) % 3];
      const key = a < b ? a * 4294967296 + b : b * 4294967296 + a;
      const l = emap.get(key);
      if (l) l.push([t, a, b]); else emap.set(key, [[t, a, b]]);
    }
  }
  const byKey = new Map();
  for (const l of emap.values()) {
    if (l.length !== 2) continue;
    let [x, y] = l;
    if (tag(x[0]) === tag(y[0])) continue;
    if (tag(x[0]) > tag(y[0])) [x, y] = [y, x];      // x: sözlükte önce gelen etiketin (a) üçgeni
    const nA = tn[x[0]], nB = tn[y[0]];
    if (dot(nA, nB) > COS_FLAT) continue;
    // yön: a üçgenindeki sıra (dışarıdan bakınca a yüzünün içi kenarın solunda kalır: iç yön = nA × e)
    const p = pt(x[1]), q = pt(x[2]);
    const e = unit(sub(q, p));
    const convex = dot(nB, cross(nA, e)) < 0;
    const a = tag(x[0]), b = tag(y[0]);
    const key = `${a}#${b}`;
    let E = byKey.get(key);
    if (!E) { E = { key, a, b, segs: [], length: 0 }; byKey.set(key, E); }
    E.segs.push({ ip: x[1], iq: x[2], p, q, nA, nB, ta: a, tb: b, convex });
    E.length += len(sub(q, p));
  }
  for (const E of byKey.values()) {
    const cv = E.segs.some((s) => s.convex), cc = E.segs.some((s) => !s.convex);
    E.convex = cv && cc ? 'mixed' : cv;
    E.area = { [E.a]: area[E.a] || 0, [E.b]: area[E.b] || 0 };
  }
  const size = Math.max(...me.bounds[1].map((x, i) => x - me.bounds[0][i]), 1e-12);
  A = { me, pt, tag, tn, vtris, byKey, size, closed: me.nOpen === 0 && me.nNonManifold === 0 };
  CACHE.set(polys, A);
  return A;
}

/**
 * Katının keskin kenarları: [{ key, a, b, segs, convex: true|false|'mixed', length, area }]. a < b (sözlük sırası);
 * segs[i] = { p, q, nA, nB, convex } (nA a yüzünün, nB b yüzünün dış normali); area = iki yüzün toplam alanı.
 * opts.smoothNodes: Set<düğümId> (ör. alt ağaçtaki önceki radyus düğümleri) — bu düğümlerin yüzleriyle teğet buluşan
 * yumuşak dikişler (< 20°) keskin kenar sayılmaz.
 */
export function edgesOf(polys, opts = {}) {
  if (!polys || !polys.length) return [];
  const list = [...analyze(polys).byKey.values()];
  const sm = opts && opts.smoothNodes;
  if (!sm || !sm.size) return list;
  const nodeOf = (tag) => { const i = String(tag).indexOf('|'); return i < 0 ? null : String(tag).slice(0, i); };
  return list.filter((E) => {
    if (!sm.has(nodeOf(E.a)) && !sm.has(nodeOf(E.b))) return true;
    // radyus yüzünün komşusuyla her segmenti yumuşak teğet geçiş (< 20°) ise keskin kenar değildir
    return E.segs.some((s) => dot(s.nA, s.nB) <= COS_FILLET_SMOOTH);
  });
}

// ---------------------------------------------------------------------------------------------------------------
// kesit ve araç tüpü
// ---------------------------------------------------------------------------------------------------------------
/** m1'den m2'ye büyük çember üzerinde s ∈ [0, 1] (aralarındaki açı th) */
function slerp(m1, m2, th, s) {
  if (s <= 0) return m1;
  if (s >= 1) return m2;
  const sn = Math.sin(th);
  return unit(add(mul(m1, Math.sin((1 - s) * th) / sn), mul(m2, Math.sin(s * th) / sn)));
}

/** Kaç yay segmenti: 90°'lik kenarda seg, diğerlerinde açıyla orantılı */
function arcCount(m1, m2, seg) { return Math.max(1, Math.round((seg * Math.acos(clamp1(dot(m1, m2)))) / (Math.PI / 2))); }

/**
 * P noktasındaki kesit (kenara dik düzlemde): [P', T1', T1, yay…, T2, T2'] (pahta yay yok). mk, aracın bulunduğu
 * kamanın dış normalleri (dışbükeyde yüz normali, içbükeyde tersi). P', T1', T2' yüzlerin δ dışında kalır ki araç
 * yüzlerle çakışmasın.
 */
function section(P, m1, m2, mode, r, k, ext = EXT) {
  const c = clamp1(dot(m1, m2));
  const d = ext * r;
  const s12 = add(m1, m2);
  const Pp = add(P, mul(s12, d / (1 + c)));
  if (mode === 'chamfer') {
    const sn = Math.sqrt(Math.max(1e-300, 1 - c * c));
    const T1 = add(P, mul(sub(mul(m1, c), m2), r / sn)), T2 = add(P, mul(sub(mul(m2, c), m1), r / sn));
    return [Pp, add(T1, mul(m1, d)), T1, T2, add(T2, mul(m2, d))];
  }
  const C = sub(P, mul(s12, r / (1 + c)));
  const th = Math.acos(c);
  const out = [Pp, add(C, mul(m1, r + d))];
  for (let j = 0; j <= k; j++) out.push(add(C, mul(slerp(m1, m2, th, j / k), r)));
  out.push(add(C, mul(m2, r + d)));
  return out;
}

/** Teğet noktaları (ölçü denetimi için) */
function tangents(P, m1, m2, mode, r) {
  const c = clamp1(dot(m1, m2));
  if (mode === 'chamfer') {
    const sn = Math.sqrt(Math.max(1e-300, 1 - c * c));
    return [add(P, mul(sub(mul(m1, c), m2), r / sn)), add(P, mul(sub(mul(m2, c), m1), r / sn))];
  }
  const C = sub(P, mul(add(m1, m2), r / (1 + c)));
  return [add(C, mul(m1, r)), add(C, mul(m2, r))];
}

/** Noktaları t yönünde düzleme (normal n, nokta O) taşı */
function project(S, t, pl) {
  const dn = dot(pl.n, t);
  return S.map((X) => add(X, mul(t, dot(pl.n, sub(pl.O, X)) / dn)));
}

/** 3×3 doğrusal sistem: satırlar R[i] · x = b[i] (Cramer); tekilse null */
function solve3(R, b) {
  const det = dot(R[0], cross(R[1], R[2]));
  if (!(Math.abs(det) > 1e-6)) return null;
  const c0 = cross(R[1], R[2]), c1 = cross(R[2], R[0]), c2 = cross(R[0], R[1]);
  return mul(add(mul(c0, b[0]), add(mul(c1, b[1]), mul(c2, b[2]))), 1 / det);
}

/**
 * Gönyedeki kesit (V köşesinde a segmentinden b'ye). Ortak yüz varsa her kesit noktası, iki segmentteki yüz
 * düzlemlerine uzaklıkları (u: ortak yüz, w: diğer yüz; iki segmentin ortalaması) korunarak üç düzlemin kesişimi
 * olarak bulunur: diğer yüzün iki parçasının (a ve b) açıortay düzleminde kalır, araç yüzleri gövde yüzleriyle
 * çakışık kalır (eğri yüzde ortalama almak noktaları yüzlerden kaydırır ve ince artıklar bırakır). Ortak yüz yoksa,
 * sistem tekilse ya da o.exact kapalıysa iki kesit gönye düzlemine taşınıp ortalanır.
 */
function joinSection(V, a, b, mode, r, k, o) {
  const SA = section(V, a.m1, a.m2, mode, r, k, o.ext), SB = section(V, b.m1, b.m2, mode, r, k, o.ext);
  const same = (x, y) => dot(x, y) > 1 - 1e-9;
  const role = !o.exact ? 0 : same(a.m1, b.m1) ? 1 : same(a.m2, b.m2) ? 2 : 0;
  if (role) {
    const ms = role === 1 ? a.m1 : a.m2, oa = role === 1 ? a.m2 : a.m1, ob = role === 1 ? b.m2 : b.m1;
    const dd = sub(oa, ob), dl = len(dd);
    // açıortay düzlemi kenara yeterince dik olmalı (iki yüzün ara çizgisi kenarla neredeyse aynı yöndeyse kesit kenar
    // boyunca yatar): değilse ortalamaya düş
    if (dl > 1e-9 && Math.abs(dot(dd, unit(add(a.t, b.t)))) > 0.7 * dl) {
      const R = [ms, oa, mul(dd, 1 / dl)];
      const out = [];
      for (let j = 0; j < SA.length; j++) {
        const xa = sub(SA[j], V), xb = sub(SB[j], V);
        const u = (dot(xa, ms) + dot(xb, ms)) / 2, w = (dot(xa, oa) + dot(xb, ob)) / 2;
        const x = solve3(R, [u, w, 0]);
        if (!x) { out.length = 0; break; }
        out.push(add(V, x));
      }
      if (out.length) return out;
    }
  }
  const pl = { n: unit(add(a.t, b.t)), O: V };
  const A = project(SA, a.t, pl), B = project(SB, b.t, pl);
  return A.map((x, j) => mul(add(x, B[j]), 0.5));
}

function pushQuad(out, a, b, c, d, tag, tol, flip = false) {
  const pl = polygon([a, b, c, d], tag);
  if (pl && [a, b, c, d].every((x) => Math.abs(dot(pl.n, x) - pl.w) <= tol)) { out.push(pl); return; }
  // düzlemsel değil: iki üçgen (flip: öbür köşegen)
  const p1 = flip ? polygon([a, b, d], tag) : polygon([a, b, c], tag), p2 = flip ? polygon([b, c, d], tag) : polygon([a, c, d], tag);
  if (p1) out.push(p1);
  if (p2) out.push(p2);
}

/** Düzlemsel halkayı üçgenle; normal `want` yönüne baksın */
function capPolys(out, ring, want, tag) {
  const e1 = unit(sub(ring[1], ring[0]));
  let e2 = cross(want, e1);
  if (len(e2) < 1e-12) e2 = cross(unit(sub(ring[2], ring[0])), e1);
  e2 = unit(e2);
  const r2 = ring.map((X) => [dot(sub(X, ring[0]), e1), dot(sub(X, ring[0]), e2)]);
  for (const [i, j, k] of triangulateRings([r2])) {
    let v = [ring[i], ring[j], ring[k]];
    if (dot(cross(sub(v[1], v[0]), sub(v[2], v[0])), want) < 0) v = v.reverse();
    const p = polygon(v, tag);
    if (p) out.push(p);
  }
}

function signedVolume(polys) {
  let V = 0;
  for (const p of polys) { const a = p.v[0]; for (let i = 1; i + 1 < p.v.length; i++) V += dot(a, cross(p.v[i], p.v[i + 1])); }
  return V / 6;
}

/**
 * Zincir boyunca araç tüpü. ch.segs[i] = { P0, P1, t, m1, m2 } (sırayla, P1[i] = P0[i+1]); ch.closed;
 * açık zincirde ch.start / ch.end = { pl: {n, O}, tag } (uç düzlemi ve kapak etiketi). Geçersizse (gönyeler kesit
 * içinde kesişiyor: ölçü kenar eğriliğine göre büyük) null. o = { exact, ext, flip } (gönye kurgusu, yüz dışına uzama
 * payı, düzlemsel olmayan dörtgenin köşegeni: sonucu değiştirmeyen seçenekler); verilmezse önce tam gönye, geçersizse
 * ortalama denenir.
 */
function tube(ch, mode, r, k, tag, tol, o = null) {
  if (!o) return tube(ch, mode, r, k, tag, tol, TOOL_VARIANTS[0]) || tube(ch, mode, r, k, tag, tol, TOOL_VARIANTS[1]);
  const S = ch.segs, n = S.length;
  const secs = [];
  const nsec = ch.closed ? n : n + 1;
  for (let i = 0; i < nsec; i++) {
    if (!ch.closed && i === 0) { secs.push(project(section(S[0].P0, S[0].m1, S[0].m2, mode, r, k, o.ext), S[0].t, ch.start.pl)); continue; }
    if (!ch.closed && i === n) { const s = S[n - 1]; secs.push(project(section(s.P1, s.m1, s.m2, mode, r, k, o.ext), s.t, ch.end.pl)); continue; }
    secs.push(joinSection(S[i % n].P0, S[(i - 1 + n) % n], S[i % n], mode, r, k, o));
  }
  // her segmentte kesit noktaları ileri gitmeli (gönyeler kesitin içinde kesişmemeli)
  for (let i = 0; i < n; i++) {
    const A = secs[i], B = secs[(i + 1) % nsec];
    for (let j = 0; j < A.length; j++) if (!(dot(S[i].t, sub(B[j], A[j])) > tol)) return null;
  }
  // halka yönü: t'ye göre saat yönü tersi olsun (yan yüzler dışa baksın)
  {
    const t0 = S[0].t, R = secs[0];
    const e1 = unit(sub(R[1], R[0])), e2 = cross(t0, e1);
    let a2 = 0;
    for (let j = 0; j < R.length; j++) {
      const u = sub(R[j], R[0]), w = sub(R[(j + 1) % R.length], R[0]);
      a2 += dot(u, e1) * dot(w, e2) - dot(w, e1) * dot(u, e2);
    }
    if (a2 < 0) for (const s of secs) s.reverse();
  }
  const out = [];
  const m = secs[0].length;
  for (let i = 0; i < n; i++) {
    const A = secs[i], B = secs[(i + 1) % nsec];
    const tg = S[i].tagF || tag;
    for (let j = 0; j < m; j++) { const j2 = (j + 1) % m; pushQuad(out, A[j], A[j2], B[j2], B[j], tg, tol, o.flip); }
  }
  if (!ch.closed) {
    capPolys(out, secs[0], mul(S[0].t, -1), ch.start.tag || S[0].tagF || tag);
    capPolys(out, secs[n], S[n - 1].t, ch.end.tag || S[n - 1].tagF || tag);
  }
  return signedVolume(out) < 0 ? out.map((p) => polygon(p.v.slice().reverse(), p.tag)).filter(Boolean) : out;
}

/**
 * Dik üç yüzlü köşenin aracı: X'ten (üç yüzden r içeride) üç normalin gerdiği küp (yüzlerin δ dışına kadar)
 * eksi X merkezli r yarıçaplı küre. İç yüzler, kenar tüplerinin X düzlemindeki kesitiyle birebir aynıdır.
 */
function cornerTool(X, N0, r, k, tag, tol) {
  // sağ elli çerçeve: dış kare yüzlerin köşe sırası ve küre üçgenlerinin yönü buna göre yazıldı
  const N = dot(cross(N0[0], N0[1]), N0[2]) > 0 ? N0 : [N0[0], N0[2], N0[1]];
  const L = r * (1 + EXT);
  const at = (a, b, c) => add(X, add(mul(N[0], a), add(mul(N[1], b), mul(N[2], c))));
  const sk = (i) => Math.sin((i * Math.PI) / (2 * k));
  const dir = (i, j, l) => unit(add(mul(N[0], sk(i)), add(mul(N[1], sk(j)), mul(N[2], sk(l)))));
  const G = new Map();
  const gp = (i, j, l) => { const key = `${i},${j},${l}`; let p = G.get(key); if (!p) { p = add(X, mul(dir(i, j, l), r)); G.set(key, p); } return p; };
  const out = [];
  // dış kare yüzler
  pushQuad(out, at(L, 0, 0), at(L, L, 0), at(L, L, L), at(L, 0, L), tag, tol);
  pushQuad(out, at(0, L, 0), at(0, L, L), at(L, L, L), at(L, L, 0), tag, tol);
  pushQuad(out, at(0, 0, L), at(L, 0, L), at(L, L, L), at(0, L, L), tag, tol);
  // iç yüzler: kare eksi çeyrek daire (a = 0, b = 0, c = 0 düzlemleri)
  const inner = (ax) => {
    const o = [(ax + 1) % 3, (ax + 2) % 3];
    const P3 = (u, w) => { const c = [0, 0, 0]; c[o[0]] = u; c[o[1]] = w; return at(c[0], c[1], c[2]); };
    const ring = [P3(L, L), P3(L, 0)];
    for (let s = 0; s <= k; s++) { const c = [0, 0, 0]; c[o[0]] = k - s; c[o[1]] = s; ring.push(gp(c[0], c[1], c[2])); }
    ring.push(P3(0, L));
    capPolys(out, ring, mul(N[ax], -1), tag);
  };
  inner(0); inner(1); inner(2);
  // küre parçası: aracın dış normali X'e bakar (sağ elli çerçevede (i,j,l) → (i,j+1,l-1) → (i+1,j,l-1) sırası)
  const tri = (a, b, c) => { const p = polygon([a, b, c], tag); if (p) out.push(p); };
  for (let i = 0; i < k; i++) {
    for (let j = 0; j < k - i; j++) {
      const l = k - i - j;
      tri(gp(i, j, l), gp(i, j + 1, l - 1), gp(i + 1, j, l - 1));
      if (l >= 2) tri(gp(i + 1, j, l - 1), gp(i, j + 1, l - 1), gp(i + 1, j + 1, l - 2));
    }
  }
  return out;
}

const isClosed = (polys) => { const me = toMesh(polys); return me.nOpen === 0 && me.nNonManifold === 0; };

function unionAll(list) {
  let L = list.filter((x) => x && x.length);
  while (L.length > 1) {
    const nx = [];
    for (let i = 0; i < L.length; i += 2) nx.push(i + 1 < L.length ? union(L[i], L[i + 1]) : L[i]);
    L = nx;
  }
  return L[0] || [];
}

// ---------------------------------------------------------------------------------------------------------------
// uygulama
// ---------------------------------------------------------------------------------------------------------------
/**
 * Seçilen kenarları yuvarlat (mode 'round', yarıçap r, 90°'lik kenarda seg yay segmenti) ya da pahla ('chamfer',
 * mesafe r). edges = [{ id, a, b }] (yüz etiketi çiftleri), tagOf(edge) → radyus/pah yüzlerinin etiketi.
 * Bulunamayan ya da ölçüsü komşu yüzden büyük kenarlar atlanır (skipped, notes); gövde korunur.
 * Sonuç kapalı çıkmazsa sorunlu zincirler başka araç kurgularıyla denenir, olmazsa o kenarlar atlanır (not düşülür).
 * @returns {{polys: object[], notes: string[], skipped: string[], detail: {missing: object[], tooBig: object[], open: object[]}}}
 */
export function applyFillet(polys, { mode = 'round', r, seg = 8, edges = [], tagOf = (e) => `fillet|${e.id}` } = {}) {
  const notes = [], skipped = [];
  if (!polys || !polys.length || !edges.length || !(r > 0)) return { polys, notes, skipped, detail: { missing: [], tooBig: [], open: [] } };
  const A = analyze(polys);
  const tol = 1e-9 * A.size;
  const seg0 = Math.max(1, Math.round(seg) || 8);
  const missing = [], tooBig = [];
  // 1) seçili kenarların segmentleri (ölçü denetiminden geçenler)
  const cand = [];
  for (const e of edges) {
    const key = e.a < e.b ? `${e.a}#${e.b}` : `${e.b}#${e.a}`;
    const E = A.byKey.get(key);
    if (!E) { missing.push(e); skipped.push(e.id); continue; }
    const tagF = tagOf(e);
    const mine = E.segs.map((s) => {
      const sg = s.convex ? 1 : -1;
      return { ...s, mA: mul(s.nA, sg), mB: mul(s.nB, sg), edge: e, tagF };
    });
    let ok = true;
    for (const s of mine) {
      const M = mul(add(s.p, s.q), 0.5);
      const [T1, T2] = tangents(M, s.mA, s.mB, mode, r);
      const sb = len(sub(T1, M));
      if (!pointInSolid(polys, sub(T1, mul(s.nA, 0.2 * sb))) || !pointInSolid(polys, sub(T2, mul(s.nB, 0.2 * sb)))) { ok = false; break; }
    }
    if (!ok) { tooBig.push(e); skipped.push(e.id); continue; }
    cand.push({ e, mine });
  }
  // 1b) iki radyusun paylaştığı dar yüz denetimi: aynı düz yüzün karşıt kenarlarından gelen geri çekilmelerin toplamı
  //     yüz genişliğini aşıyorsa her iki çakışan kenar da açıkça bildirilir (yanlış kenar suçlanmaz)
  const faceUses = new Map();     // yüz etiketi → [{ edge, M, n, dir, sb }]
  for (const { e, mine } of cand) {
    for (const s of mine) {
      const M = mul(add(s.p, s.q), 0.5);
      const [T1, T2] = tangents(M, s.mA, s.mB, mode, r);
      const sb = len(sub(T1, M));
      if (!(sb > tol)) continue;
      for (const [fTag, nF, T] of [[s.ta, s.nA, T1], [s.tb, s.nB, T2]]) {
        const d = unit(sub(T, M));
        if (len(d) < 0.5) continue;
        let l = faceUses.get(fTag);
        if (!l) { l = []; faceUses.set(fTag, l); }
        l.push({ edge: e, M, n: nF, dir: d, sb });
      }
    }
  }
  const narrowBad = new Set();
  for (const list of faceUses.values()) {
    if (list.length < 2) continue;
    for (let i = 0; i < list.length; i++) {
      const a = list[i];
      for (let j = i + 1; j < list.length; j++) {
        const b = list[j];
        if (a.edge === b.edge) continue;
        if (dot(a.n, b.n) < 1 - 1e-6) continue;
        const dv = sub(b.M, a.M);
        if (Math.abs(dot(dv, a.n)) > 1e-5 * A.size) continue;
        if (dot(a.dir, b.dir) > -0.7) continue;         // karşıt yönlü geri çekilme (yüzün iki karşı kenarı)
        const along = dot(dv, a.dir);
        if (along > tol && a.sb + b.sb > along + 1e-5 * A.size) {
          // kenarlar yüz boyunca gerçekten karşılıklı mı (yüzün diğer doğrultusunda çakışma payı)
          const perp = sub(dv, mul(a.dir, along));
          if (len(perp) < Math.max(along, a.sb + b.sb) * 2) {
            narrowBad.add(a.edge);
            narrowBad.add(b.edge);
          }
        }
      }
    }
  }
  const segs = [];
  for (const { e, mine } of cand) {
    if (narrowBad.has(e)) { tooBig.push(e); skipped.push(e.id); continue; }
    for (const s of mine) segs.push(s);
  }
  // 2) zincirler: köşede iki segment (aynı tür, ortak yüz) küçük açıyla dönüyorsa ya da araçtan uzağa dönüyorsa
  //    gönyeyle birleşir; araca doğru dönüyorsa (açık köşe) ayrı kalır ve araçlar örtüşür
  const inc = new Map();
  segs.forEach((s, i) => { for (const v of [s.ip, s.iq]) { const l = inc.get(v); if (l) l.push(i); else inc.set(v, [i]); } });
  const dirFrom = (s, v) => (s.ip === v ? unit(sub(s.q, s.p)) : unit(sub(s.p, s.q)));
  // ortak yüz: aynı düzlem (köşede buluştukları için normaller eşitse düzlem de aynıdır; iki gövdenin birleşiminde
  // eş düzlemli yüzlerin etiketleri farklı olabilir)
  const sameN = (a, b) => dot(a, b) > 1 - 1e-9;
  // birleşim dışbükey (kesen) ve içbükey (dolgu) segmentler için ayrı ayrı: köşede ikişer tane varsa
  const jkey = (v, cv) => `${v}|${cv ? 1 : 0}`;
  const joinAt = new Map();
  for (const [v, all] of inc) {
    for (const cv of [true, false]) {
      const l = all.filter((i) => segs[i].convex === cv);
      if (l.length !== 2) continue;
      const [s1, s2] = l.map((i) => segs[i]);
      if (![s1.nA, s1.nB].some((n) => sameN(n, s2.nA) || sameN(n, s2.nB))) continue;
      const tIn = mul(dirFrom(s1, v), -1), tOut = dirFrom(s2, v);
      const w1 = unit(mul(add(s1.mA, s1.mB), -1)), w2 = unit(mul(add(s2.mA, s2.mB), -1));
      if (dot(tIn, tOut) >= COS_SMOOTH || dot(tOut, w1) - dot(tIn, w2) < 0) joinAt.set(jkey(v, cv), l);
    }
  }
  const seen = new Set();
  const chains = [];
  const walk = (i0, v0) => {
    const path = [];
    let i = i0, v = v0;
    for (;;) {
      seen.add(i);
      const s = segs[i];
      const nv = s.ip === v ? s.iq : s.ip;
      path.push({ s, from: v, to: nv });
      const J = joinAt.get(jkey(nv, s.convex));
      if (!J) return { path, closed: false };
      const nx = J[0] === i ? J[1] : J[0];
      if (seen.has(nx)) return { path, closed: nx === i0 && nv === v0 };
      i = nx; v = nv;
    }
  };
  segs.forEach((s, i) => {
    if (seen.has(i)) return;
    for (const v of [s.ip, s.iq]) if (!joinAt.has(jkey(v, s.convex))) { chains.push(walk(i, v)); return; }
  });
  segs.forEach((s, i) => { if (!seen.has(i)) chains.push(walk(i, s.ip)); });

  // 3) zincir çerçeveleri (ortak yüz aynı rolde kalsın: kesit noktaları gönyede sırayla eşlenir), eş doğrusal
  //    segmentlerin birleştirilmesi
  const P = (v) => A.pt(v);
  const built = chains.map(({ path, closed }) => {
    let prev = null;
    const fs = path.map(({ s, from, to }) => {
      let m1 = s.mA, m2 = s.mB, t1 = s.ta, t2 = s.tb, n1 = s.nA, n2 = s.nB;
      if (prev && dot(prev.n1, n2) + dot(prev.n2, n1) > dot(prev.n1, n1) + dot(prev.n2, n2)) [m1, m2, t1, t2, n1, n2] = [m2, m1, t2, t1, n2, n1];
      const P0 = P(from), P1 = P(to);
      const t = unit(sub(P1, P0));
      const orth = (m) => unit(sub(m, mul(t, dot(m, t))));
      prev = { P0, P1, v0: from, v1: to, t, m1: orth(m1), m2: orth(m2), n1, n2, t1, t2, s, tagF: s.tagF };
      return prev;
    });
    const same = (a, b) => a.tagF === b.tagF && dot(a.t, b.t) > 1 - 1e-12 && dot(a.m1, b.m1) > 1 - 1e-12 && dot(a.m2, b.m2) > 1 - 1e-12;
    const merged = [];
    for (const f of fs) {
      const l = merged[merged.length - 1];
      if (l && same(l, f)) { l.P1 = f.P1; l.v1 = f.v1; continue; }
      merged.push({ ...f });
    }
    if (closed && merged.length > 1) {
      const a = merged[merged.length - 1], b = merged[0];
      if (same(a, b)) { b.P0 = a.P0; b.v0 = a.v0; merged.pop(); }
    }
    const convex = merged[0].s.convex;
    const k = mode === 'chamfer' ? 1 : Math.max(...merged.map((f) => arcCount(f.m1, f.m2, seg0)));
    return { segs: merged, closed, convex, k, edgesIn: [...new Set(path.map((x) => x.s.edge))], tagF: merged[0].s.tagF };
  });

  // 4) zincir uçları: uç yüzünün dışına uzat (açık uç) ya da kenara dik kes (kapalı uç)
  const endInfo = (f, V, tout, convex) => {
    let best = null, bd = -Infinity;
    for (const t of A.vtris[V]) {
      const g = A.tag(t);
      if (g === f.t1 || g === f.t2) continue;
      const d = dot(A.tn[t], tout);
      if (d > bd) { bd = d; best = t; }
    }
    if (best !== null && bd >= OPEN_END) {
      const n = A.tn[best];
      const O = add(P(V), mul(n, convex ? EXT * r : 0));
      return { open: true, pl: { n, O }, tag: convex ? null : A.tag(best) };
    }
    return { open: false, pl: { n: tout, O: P(V) }, tag: null };
  };
  for (const ch of built) {
    if (ch.closed) continue;
    const f0 = ch.segs[0], f1 = ch.segs[ch.segs.length - 1];
    ch.start = endInfo(f0, f0.v0, mul(f0.t, -1), ch.convex);
    ch.end = endInfo(f1, f1.v1, f1.t, ch.convex);
  }

  // 5) köşe küresi: dik üç yüzlü köşede üç açık uçlu dışbükey radyus zinciri
  const corners = [];
  if (mode === 'round') {
    const ends = new Map();
    for (const ch of built) {
      if (ch.closed || !ch.convex) continue;
      const f0 = ch.segs[0], f1 = ch.segs[ch.segs.length - 1];
      for (const [V, f, which, tout] of [[f0.v0, f0, 'start', mul(f0.t, -1)], [f1.v1, f1, 'end', f1.t]]) {
        if (!ch[which].open) continue;
        const l = ends.get(V);
        const e = { ch, f, which, tout };
        if (l) l.push(e); else ends.set(V, [e]);
      }
    }
    for (const [V, l] of ends) {
      if (l.length !== 3) continue;
      const nrm = new Map();
      for (const { f } of l) { nrm.set(f.t1, f.n1); nrm.set(f.t2, f.n2); }
      if (nrm.size !== 3) continue;
      const N = [...nrm.values()];
      if (Math.abs(dot(N[0], N[1])) > 1e-6 || Math.abs(dot(N[1], N[2])) > 1e-6 || Math.abs(dot(N[0], N[2])) > 1e-6) continue;
      const faces = new Set(A.vtris[V].map((t) => A.tag(t)));
      if (faces.size !== 3) continue;
      if (!l.every(({ f }) => len(sub(f.P1, f.P0)) > r * (1 + 1e-6))) continue;
      const X = sub(P(V), mul(add(N[0], add(N[1], N[2])), r));
      for (const { ch, which, tout } of l) ch[which] = { open: false, pl: { n: tout, O: sub(P(V), mul(tout, r)) }, tag: null };
      corners.push({ X, N, tag: l[0].ch.tagF, chs: l.map((x) => x.ch) });
    }
  }

  // 6) araçlar: hepsi birden (hızlı yol); sonuç kapalı değilse zincir zincir, araç seçenekleriyle; yine kapanmayan
  //    zincirin kenarları atlanır ve kalanlarla yeniden hesaplanır (gövde her durumda kapalı kalır)
  const tools = [];
  const bad = new Set();
  for (const ch of built) {
    const T = tube(ch, mode, r, ch.k, ch.tagF, tol);
    if (!T) { for (const e of ch.edgesIn) bad.add(e); continue; }
    tools.push({ ch, T });
  }
  for (const e of bad) if (!tooBig.includes(e)) { tooBig.push(e); skipped.push(e.id); }
  const open = [];
  let out = polys;
  const redo = () => {
    // bir kısım kenar atlandı: kalanlarla baştan (alt çağrının atladıkları da bildirilir)
    const keep = edges.filter((e) => !skipped.includes(e.id));
    if (!keep.length) return polys;
    const R = applyFillet(polys, { mode, r, seg, edges: keep, tagOf });
    for (const e of R.detail.tooBig) if (!tooBig.includes(e)) { tooBig.push(e); skipped.push(e.id); }
    for (const e of R.detail.open) if (!open.includes(e)) { open.push(e); skipped.push(e.id); }
    return R.polys;
  };
  if (bad.size) out = redo();
  else {
    const cut = tools.filter((t) => t.ch.convex).map((t) => t.T), fill = tools.filter((t) => !t.ch.convex).map((t) => t.T);
    for (const c of corners) cut.push(cornerTool(c.X, c.N, r, seg0, c.tag, tol));
    if (cut.length) out = subtract(out, unionAll(cut));
    if (fill.length) out = union(out, unionAll(fill));
    if (A.closed && !isClosed(out)) {
      out = polys;
      const failed = new Set();
      for (const { ch } of tools) {
        let ok = false;
        for (const o of TOOL_VARIANTS) {
          const T = tube(ch, mode, r, ch.k, ch.tagF, tol, o);
          if (!T) continue;
          const nx = ch.convex ? subtract(out, T) : union(out, T);
          if (isClosed(nx)) { out = nx; ok = true; break; }
        }
        if (!ok) for (const e of ch.edgesIn) failed.add(e);
      }
      for (const c of corners) {
        if (failed.size) break;
        const nx = subtract(out, cornerTool(c.X, c.N, r, seg0, c.tag, tol));
        if (isClosed(nx)) out = nx;
        else for (const ch of c.chs) for (const e of ch.edgesIn) failed.add(e);
      }
      if (failed.size) {
        for (const e of failed) if (!open.includes(e)) { open.push(e); skipped.push(e.id); }
        out = redo();
      }
    }
  }
  const what = mode === 'chamfer' ? 'pah mesafesi' : 'yarıçap';
  const ids = (l) => l.map((e) => e.id).join(', ');
  if (missing.length) notes.push(`${missing.length} kenar bulunamadı (gövde değişmiş olabilir): ${ids(missing)}`);
  if (tooBig.length) notes.push(`${tooBig.length} kenar atlandı (${what} komşu yüzden ya da kenar eğriliğinden büyük): ${ids(tooBig)}`);
  if (open.length) notes.push(`${open.length} kenar atlandı (bu kenarda yüzey kapalı kalmadı; ölçüyü ya da segment sayısını değiştirmeyi deneyin): ${ids(open)}`);
  return { polys: out, notes, skipped, detail: { missing, tooBig, open } };
}
