// Ölçüm aracı çekirdeği (DOM'suz, saf): mesafe, köşeye yapışma, kenar, yüz alanı / normali, yüzler arası açı,
// gövde bilgisi ve iki gövde arasındaki en kısa boşluk. Uzunluklar modelin biriminde; açı derece.
import { pointInSolid, interiorPoint, bounds, intersect } from './kernel.js';

const sub = (a, b) => [a[0] - b[0], a[1] - b[1], a[2] - b[2]];
const add = (a, b) => [a[0] + b[0], a[1] + b[1], a[2] + b[2]];
const mulv = (a, s) => [a[0] * s, a[1] * s, a[2] * s];
const dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
const cross = (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
const clamp01 = (x) => (x < 0 ? 0 : x > 1 ? 1 : x);

/** İki nokta arası uzaklık ve bileşenleri (b − a) */
export function distance(a, b) {
  const dx = b[0] - a[0], dy = b[1] - a[1], dz = b[2] - a[2];
  return { d: Math.hypot(dx, dy, dz), dx, dy, dz };
}

/** Ağın tri üçgeninin tol içindeki en yakın köşesi; yoksa nokta olduğu gibi */
export function snapToVertex(me, tri, point, tol) {
  if (!me || !(tri >= 0)) return point;
  let best = null, bd = tol;
  for (let c = 0; c < 3; c++) {
    const v = me.tris[3 * tri + c];
    const q = [me.positions[3 * v], me.positions[3 * v + 1], me.positions[3 * v + 2]];
    const d = Math.hypot(q[0] - point[0], q[1] - point[1], q[2] - point[2]);
    if (d <= bd) { bd = d; best = q; }
  }
  return best || point;
}

/** Noktanın [p, q] doğru parçasına uzaklığı */
function segDist(p, q, x) {
  const d = sub(q, p), L2 = dot(d, d);
  const t = L2 > 0 ? clamp01(dot(sub(x, p), d) / L2) : 0;
  const c = add(p, mulv(d, t));
  return Math.hypot(x[0] - c[0], x[1] - c[1], x[2] - c[2]);
}

/** fillet.edgesOf kenarlarından noktaya tol içinde en yakın olanı (yoksa null) */
export function nearestEdge(edges, point, tol) {
  let best = null, bd = tol;
  for (const e of edges || []) {
    for (const s of e.segs || []) {
      const d = segDist(s.p, s.q, point);
      if (d <= bd) { bd = d; best = e; }
    }
  }
  return best;
}

/** Ağın tag yüzünün alanı; yüz düzse birim dış normali, değilse normal null */
export function faceArea(me, tag) {
  const P = me.positions, T = me.tris;
  const pt = (v) => [P[3 * v], P[3 * v + 1], P[3 * v + 2]];
  const size = Math.max(...me.bounds[1].map((x, i) => x - me.bounds[0][i]), 1e-12);
  let area = 0, N = null, a0 = null, planar = true;
  for (let t = 0; t < me.tags.length; t++) {
    if (me.tags[t] !== tag) continue;
    const a = pt(T[3 * t]), b = pt(T[3 * t + 1]), c = pt(T[3 * t + 2]);
    const n = cross(sub(b, a), sub(c, a));
    const l = Math.hypot(...n);
    if (!(l > 0)) continue;
    area += l / 2;
    const u = mulv(n, 1 / l);
    if (!N) { N = u; a0 = a; continue; }
    if (dot(u, N) < 1 - 1e-6 || Math.abs(dot(sub(a, a0), N)) > 1e-6 * size) planar = false;
  }
  return { area, normal: N && planar ? N : null };
}

/** İki normal arasındaki açı (derece, 0–180) */
export function faceAngle(n1, n2) {
  const l = Math.hypot(...n1) * Math.hypot(...n2);
  if (!(l > 0)) return NaN;
  const c = Math.max(-1, Math.min(1, dot(n1, n2) / l));
  return (Math.acos(c) * 180) / Math.PI;
}

/** Gövdenin sınır kutusu, hacmi ve yüzey alanı (çokgenlerden) */
export function bodyInfo(polys) {
  const [min, max] = bounds(polys || []);
  let area = 0, vol = 0;
  for (const p of polys || []) {
    const v = p.v;
    let nx = 0, ny = 0, nz = 0;
    for (let i = 0; i < v.length; i++) {
      const c = cross(v[i], v[(i + 1) % v.length]);
      nx += c[0]; ny += c[1]; nz += c[2];
    }
    area += Math.hypot(nx, ny, nz) / 2;
    for (let i = 1; i + 1 < v.length; i++) vol += dot(v[0], cross(v[i], v[i + 1])) / 6;
  }
  const ok = polys && polys.length;
  return { min: ok ? min : [0, 0, 0], max: ok ? max : [0, 0, 0], size: ok ? max.map((x, i) => x - min[i]) : [0, 0, 0], volume: Math.abs(vol), area };
}

// ---------------------------------------------------------------------------
// iki gövde arası en kısa boşluk: üçgen BVH'leri ve ikili gezinme (dal-sınır)
// ---------------------------------------------------------------------------

/** Çokgenleri yelpaze üçgenlerine aç: Float64Array (üçgen başına 9 sayı) */
function triangles(polys) {
  let n = 0;
  for (const p of polys) n += Math.max(0, p.v.length - 2);
  const T = new Float64Array(9 * n);
  let k = 0;
  for (const p of polys) {
    const v = p.v;
    for (let i = 1; i + 1 < v.length; i++) {
      for (const q of [v[0], v[i], v[i + 1]]) { T[k++] = q[0]; T[k++] = q[1]; T[k++] = q[2]; }
    }
  }
  return T;
}

const LEAF = 4;

/** Orta nokta bölmeli AABB ağacı: { T, idx, mn, mx, left, right, start, count, n } */
function buildBVH(T) {
  const nt = T.length / 9;
  const idx = new Int32Array(nt);
  const cen = new Float64Array(3 * nt);
  const tmn = new Float64Array(3 * nt), tmx = new Float64Array(3 * nt);
  for (let t = 0; t < nt; t++) {
    idx[t] = t;
    for (let k = 0; k < 3; k++) {
      const a = T[9 * t + k], b = T[9 * t + 3 + k], c = T[9 * t + 6 + k];
      tmn[3 * t + k] = Math.min(a, b, c); tmx[3 * t + k] = Math.max(a, b, c);
      cen[3 * t + k] = (a + b + c) / 3;
    }
  }
  const cap = Math.max(1, 2 * nt);
  const B = { T, idx, mn: new Float64Array(3 * cap), mx: new Float64Array(3 * cap), left: new Int32Array(cap), right: new Int32Array(cap),
    start: new Int32Array(cap), count: new Int32Array(cap), n: 0 };
  const stack = [[0, nt, B.n++]];
  while (stack.length) {
    const [s, e, node] = stack.pop();
    let lo = [Infinity, Infinity, Infinity], hi = [-Infinity, -Infinity, -Infinity];
    let clo = [Infinity, Infinity, Infinity], chi = [-Infinity, -Infinity, -Infinity];
    for (let i = s; i < e; i++) {
      const t = idx[i];
      for (let k = 0; k < 3; k++) {
        if (tmn[3 * t + k] < lo[k]) lo[k] = tmn[3 * t + k];
        if (tmx[3 * t + k] > hi[k]) hi[k] = tmx[3 * t + k];
        if (cen[3 * t + k] < clo[k]) clo[k] = cen[3 * t + k];
        if (cen[3 * t + k] > chi[k]) chi[k] = cen[3 * t + k];
      }
    }
    for (let k = 0; k < 3; k++) { B.mn[3 * node + k] = lo[k]; B.mx[3 * node + k] = hi[k]; }
    B.start[node] = s; B.count[node] = e - s; B.left[node] = -1; B.right[node] = -1;
    if (e - s <= LEAF) continue;
    let ax = 0;
    for (let k = 1; k < 3; k++) if (chi[k] - clo[k] > chi[ax] - clo[ax]) ax = k;
    const mid = (clo[ax] + chi[ax]) / 2;
    let i = s, j = e - 1;
    while (i <= j) {
      if (cen[3 * idx[i] + ax] < mid) i++;
      else { const x = idx[i]; idx[i] = idx[j]; idx[j] = x; j--; }
    }
    let m = i;
    if (m === s || m === e) m = (s + e) >> 1;        // aynı merkezli üçgenler: sayıca ikiye böl
    const L = B.n++, R = B.n++;
    B.left[node] = L; B.right[node] = R;
    stack.push([s, m, L], [m, e, R]);
  }
  return B;
}

/** İki düğüm kutusu arasındaki uzaklığın karesi */
function boxDist2(A, a, B, b) {
  let s = 0;
  for (let k = 0; k < 3; k++) {
    const d = Math.max(0, A.mn[3 * a + k] - B.mx[3 * b + k], B.mn[3 * b + k] - A.mx[3 * a + k]);
    s += d * d;
  }
  return s;
}

/** Noktaya üçgen üzerindeki en yakın nokta (Ericson 5.1.5) */
function closestOnTri(p, a, b, c) {
  const ab = sub(b, a), ac = sub(c, a), ap = sub(p, a);
  const d1 = dot(ab, ap), d2 = dot(ac, ap);
  if (d1 <= 0 && d2 <= 0) return a;
  const bp = sub(p, b);
  const d3 = dot(ab, bp), d4 = dot(ac, bp);
  if (d3 >= 0 && d4 <= d3) return b;
  const vc = d1 * d4 - d3 * d2;
  if (vc <= 0 && d1 >= 0 && d3 <= 0) return add(a, mulv(ab, d1 / (d1 - d3)));
  const cp = sub(p, c);
  const d5 = dot(ab, cp), d6 = dot(ac, cp);
  if (d6 >= 0 && d5 <= d6) return c;
  const vb = d5 * d2 - d1 * d6;
  if (vb <= 0 && d2 >= 0 && d6 <= 0) return add(a, mulv(ac, d2 / (d2 - d6)));
  const va = d3 * d6 - d5 * d4;
  if (va <= 0 && d4 - d3 >= 0 && d5 - d6 >= 0) return add(b, mulv(sub(c, b), (d4 - d3) / ((d4 - d3) + (d5 - d6))));
  const den = 1 / (va + vb + vc);
  return add(a, add(mulv(ab, vb * den), mulv(ac, vc * den)));
}

/** İki doğru parçasının en yakın noktaları (Ericson 5.1.9) → [c1, c2] */
function closestSegSeg(p1, q1, p2, q2) {
  const d1 = sub(q1, p1), d2 = sub(q2, p2), r = sub(p1, p2);
  const a = dot(d1, d1), e = dot(d2, d2), f = dot(d2, r);
  let s, t;
  if (a <= 1e-300 && e <= 1e-300) { s = 0; t = 0; } else if (a <= 1e-300) { s = 0; t = clamp01(f / e); } else {
    const c = dot(d1, r);
    if (e <= 1e-300) { t = 0; s = clamp01(-c / a); } else {
      const b = dot(d1, d2), den = a * e - b * b;
      s = den > 0 ? clamp01((b * f - c * e) / den) : 0;
      t = (b * s + f) / e;
      if (t < 0) { t = 0; s = clamp01(-c / a); } else if (t > 1) { t = 1; s = clamp01((b - c) / a); }
    }
  }
  return [add(p1, mulv(d1, s)), add(p2, mulv(d2, t))];
}

/** [p, q] parçası üçgeni kesin olarak deliyor mu (uçlar düzlemin iki yanında, kesişim üçgende) → nokta | null */
function pierce(p, q, a, b, c, eps) {
  const n0 = cross(sub(b, a), sub(c, a));
  const l = Math.hypot(...n0);
  if (!(l > 0)) return null;
  const n = mulv(n0, 1 / l);
  const dp = dot(sub(p, a), n), dq = dot(sub(q, a), n);
  if (!((dp > eps && dq < -eps) || (dp < -eps && dq > eps))) return null;
  const x = add(p, mulv(sub(q, p), dp / (dp - dq)));
  for (const [u, v] of [[a, b], [b, c], [c, a]]) {
    const e = sub(v, u);
    if (dot(cross(e, sub(x, u)), n) < -eps * Math.hypot(...e)) return null;
  }
  return x;
}

const corner = (T, t, i) => [T[9 * t + 3 * i], T[9 * t + 3 * i + 1], T[9 * t + 3 * i + 2]];

/** İki üçgen: { d2, pa, pb, hit } (hit: kesin delme) */
function triTri(TA, ta, TB, tb, eps) {
  const A = [corner(TA, ta, 0), corner(TA, ta, 1), corner(TA, ta, 2)];
  const B = [corner(TB, tb, 0), corner(TB, tb, 1), corner(TB, tb, 2)];
  for (let i = 0; i < 3; i++) {
    const x = pierce(A[i], A[(i + 1) % 3], B[0], B[1], B[2], eps) || pierce(B[i], B[(i + 1) % 3], A[0], A[1], A[2], eps);
    if (x) return { d2: 0, pa: x, pb: x, hit: true };
  }
  let best = Infinity, pa = null, pb = null;
  const take = (u, v) => { const d = sub(u, v), s = dot(d, d); if (s < best) { best = s; pa = u; pb = v; } };
  for (let i = 0; i < 3; i++) {
    take(A[i], closestOnTri(A[i], B[0], B[1], B[2]));
    take(closestOnTri(B[i], A[0], A[1], A[2]), B[i]);
  }
  for (let i = 0; i < 3; i++) {
    for (let j = 0; j < 3; j++) {
      const [c1, c2] = closestSegSeg(A[i], A[(i + 1) % 3], B[j], B[(j + 1) % 3]);
      take(c1, c2);
    }
  }
  return { d2: best, pa, pb, hit: false };
}

const contains = (o, i, tol) => o[0].every((x, k) => x <= i[0][k] + tol) && o[1].every((x, k) => x >= i[1][k] - tol);

/**
 * İki kapalı gövde arasındaki en kısa uzaklık ve uç noktaları → { d, pa, pb }; hacimleri kesişiyorsa (biri ötekini
 * deliyor ya da içeriyorsa) { intersect: true }. Dokunan gövdeler d = 0 verir.
 */
export function minGap(polysA, polysB) {
  if (!polysA || !polysA.length || !polysB || !polysB.length) return { d: NaN, pa: null, pb: null };
  const bbA = bounds(polysA), bbB = bounds(polysB);
  const size = Math.max(...bbA[1].map((x, i) => x - bbA[0][i]), ...bbB[1].map((x, i) => x - bbB[0][i]), 1e-12);
  const eps = 1e-9 * size, eps2 = eps * eps;
  const A = buildBVH(triangles(polysA)), B = buildBVH(triangles(polysB));
  let best = Infinity, pa = null, pb = null;
  const stack = [0, 0];
  while (stack.length && best > 0) {
    const b = stack.pop(), a = stack.pop();
    if (boxDist2(A, a, B, b) >= best) continue;
    const la = A.left[a] < 0, lb = B.left[b] < 0;
    if (la && lb) {
      for (let i = A.start[a]; i < A.start[a] + A.count[a] && best > 0; i++) {
        for (let j = B.start[b]; j < B.start[b] + B.count[b]; j++) {
          const r = triTri(A.T, A.idx[i], B.T, B.idx[j], eps);
          if (r.d2 < best) { best = r.d2; pa = r.pa; pb = r.pb; }
          if (r.hit) break;
        }
      }
      continue;
    }
    // büyük olan düğüm bölünür; yakın çift en son itilir (önce gezilir)
    const splitA = !la && (lb || A.count[a] >= B.count[b]);
    const pairs = splitA ? [[A.left[a], b], [A.right[a], b]] : [[a, B.left[b]], [a, B.right[b]]];
    const d0 = boxDist2(A, pairs[0][0], B, pairs[0][1]), d1 = boxDist2(A, pairs[1][0], B, pairs[1][1]);
    const order = d0 <= d1 ? [pairs[1], pairs[0]] : [pairs[0], pairs[1]];
    for (const [x, y] of order) stack.push(x, y);
  }
  if (best <= eps2) {
    // yüzeyler değiyor ya da kesişiyor: dokunma ile iç içe geçmeyi ortak hacim ayırır (yüzleri hizalı kutularda
    // bütün kesişimler kenarlara düşer, kenar–yüz testi ikisini ayıramaz)
    const vA = bodyInfo(polysA).volume, vB = bodyInfo(polysB).volume;
    const common = bodyInfo(intersect(polysA, polysB)).volume;
    if (common > 1e-6 * Math.min(vA, vB)) return { intersect: true };
    return { d: 0, pa, pb };
  }
  // yüzeyler ayrık: biri ötekinin içinde olabilir
  const inside = (outer, bbO, inner, bbI) => {
    if (!contains(bbO, bbI, eps)) return false;
    const ip = interiorPoint(inner);
    return !!(ip && ip.point && pointInSolid(outer, ip.point));
  };
  if (inside(polysB, bbB, polysA, bbA) || inside(polysA, bbA, polysB, bbB)) return { intersect: true };
  return { d: Math.sqrt(best), pa, pb };
}
