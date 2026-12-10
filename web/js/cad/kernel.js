// myFoam CAD çekirdeği — katı modelleme: BSP ağaçlı CSG boolean işlemleri ve su geçirmez üçgenleme.
//
// Katı = dışa bakan dışbükey çokgenlerin listesi. Çokgen: { v: [[x,y,z],…] (dışarıdan bakınca saat yönü tersi),
// n: [nx,ny,nz] birim normal, w: n·p düzlem sabiti, tag: bölge (yama) adı }.
// Boolean algoritması klasik BSP yöntemidir (Naylor/Thibault; csg.js'teki yaklaşım): her katı bir BSP ağacına
// dönüştürülür, çokgenler diğer ağaca göre kırpılır. Özyinelemesiz yazıldı (derin ağaçlarda yığın taşmasın diye).
// toMesh(): kaynak (weld), T-birleşim onarımı, kulak kırpma ile üçgenleme → kapalı, manifold üçgen ağı (snappy için).

let EPS = 1e-7;          // düzlem sınıflandırma toleransı (modelin boyutuna göre ayarlanır)
const COPLANAR = 0, FRONT = 1, BACK = 2, SPANNING = 3;

const dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];

/** Newell yöntemiyle düzlem (dışbükey olmayan / neredeyse doğrusal köşelerde de sağlam). */
export function planeOf(v) {
  let nx = 0, ny = 0, nz = 0;
  const m = v.length;
  for (let i = 0; i < m; i++) {
    const a = v[i], b = v[(i + 1) % m];
    nx += (a[1] - b[1]) * (a[2] + b[2]);
    ny += (a[2] - b[2]) * (a[0] + b[0]);
    nz += (a[0] - b[0]) * (a[1] + b[1]);
  }
  const l = Math.hypot(nx, ny, nz);
  if (!(l > 0) || !isFinite(l)) return null;
  nx /= l; ny /= l; nz /= l;
  let w = 0;
  for (const p of v) w += nx * p[0] + ny * p[1] + nz * p[2];
  return { n: [nx, ny, nz], w: w / m };
}

/** Çokgen oluştur; dejenere (alanı sıfır) ise null. */
export function polygon(v, tag) {
  const pl = planeOf(v);
  return pl ? { v, n: pl.n, w: pl.w, tag } : null;
}


const TYPES = [];
let LASTCOP = false;        // son splitPolygon çağrısı eş düzlemli miydi (hibrit sınıflandırma için)
function splitPolygon(pl, p, cf, cb, f, b) {
  const n = pl.n, w = pl.w, vs = p.v, m = vs.length;
  let type = 0;
  for (let i = 0; i < m; i++) {
    const q = vs[i];
    const t = n[0] * q[0] + n[1] * q[1] + n[2] * q[2] - w;
    const ty = t < -EPS ? BACK : t > EPS ? FRONT : COPLANAR;
    type |= ty;
    TYPES[i] = ty;
  }
  LASTCOP = type === COPLANAR;
  if (type === COPLANAR) { (dot(n, p.n) > 0 ? cf : cb).push(p); return; }
  if (type === FRONT) { f.push(p); return; }
  if (type === BACK) { b.push(p); return; }
  const fv = [], bv = [];
  const ty = TYPES.slice(0, m);
  for (let i = 0; i < m; i++) {
    const j = (i + 1) % m, ti = ty[i], tj = ty[j], vi = vs[i], vj = vs[j];
    if (ti !== BACK) fv.push(vi);
    if (ti !== FRONT) bv.push(vi);
    if ((ti | tj) === SPANNING) {
      const d = [vj[0] - vi[0], vj[1] - vi[1], vj[2] - vi[2]];
      const t = (w - dot(n, vi)) / dot(n, d);
      const x = [vi[0] + d[0] * t, vi[1] + d[1] * t, vi[2] + d[2] * t];
      fv.push(x);
      bv.push(x);
    }
  }
  if (fv.length >= 3) f.push({ v: fv, n: p.n, w: p.w, tag: p.tag });
  if (bv.length >= 3) b.push({ v: bv, n: p.n, w: p.w, tag: p.tag });
}

// Sınıflandırıcı BSP ağacı: yalnızca düzlemler tutulur (çokgenler ayrı listelerde kırpılır).
class Tree {
  constructor() { this.plane = null; this.front = null; this.back = null; }
}

/** Bölücü düzlem seçimi: büyük kümelerde birkaç aday düzlem örnek çokgenlerle puanlanır (dengeli, az bölen). */
function pickPlane(ps) {
  const mid = ps[ps.length >> 1];
  if (ps.length < 24) return mid;
  const NC = 6, NS = 40;
  const stepS = Math.max(1, Math.floor(ps.length / NS));
  let best = mid, bestScore = Infinity;
  for (let c = 0; c < NC; c++) {
    const cand = c === 0 ? mid : ps[Math.floor(((c * 2 + 1) * ps.length) / (2 * NC))];
    let nf = 0, nb = 0, ns = 0;
    for (let i = 0; i < ps.length; i += stepS) {
      const vs = ps[i].v;
      let hasF = false, hasB = false;
      for (let k = 0; k < vs.length; k++) {
        const t = cand.n[0] * vs[k][0] + cand.n[1] * vs[k][1] + cand.n[2] * vs[k][2] - cand.w;
        if (t > EPS) hasF = true; else if (t < -EPS) hasB = true;
      }
      if (hasF && hasB) ns++; else if (hasF) nf++; else nb++;
    }
    const score = Math.abs(nf - nb) + 4 * ns;
    if (score < bestScore) { bestScore = score; best = cand; }
  }
  return best;
}

function buildTree(polys) {
  const root = new Tree();
  const st = [[root, polys]];
  while (st.length) {
    const [nd, ps] = st.pop();
    if (!ps.length) continue;
    const pick = pickPlane(ps);
    nd.plane = { n: pick.n, w: pick.w };
    const f = [], b = [], c = [];
    for (const p of ps) splitPolygon(nd.plane, p, c, c, f, b);
    if (f.length) { nd.front = new Tree(); st.push([nd.front, f]); }
    if (b.length) { nd.back = new Tree(); st.push([nd.back, b]); }
  }
  return root;
}

/** Ağacı tümler (iç ↔ dış). */
function invertTree(T) {
  const st = [T];
  while (st.length) {
    const nd = st.pop();
    if (nd.plane) nd.plane = { n: [-nd.plane.n[0], -nd.plane.n[1], -nd.plane.n[2]], w: -nd.plane.w };
    const t = nd.front; nd.front = nd.back; nd.back = t;
    if (nd.front) st.push(nd.front);
    if (nd.back) st.push(nd.back);
  }
}

function flipped(p) { return { v: p.v.slice().reverse(), n: [-p.n[0], -p.n[1], -p.n[2]], w: -p.w, tag: p.tag }; }

/**
 * Çokgenlerin T ağacının katısı içinde kalan kısımlarını atar. Bölünen bir çokgenin hiçbir parçası atılmadıysa
 * parçalar yerine özgün çokgen döner (gereksiz parçalanma ve buna bağlı sayısal hatalar olmasın).
 */
function clip(polys, T, cls) {
  if (!T.plane) return polys.slice();
  const roots = polys.map((p) => ({ p, up: null, kids: null, dead: false, part: false, cop: false }));
  const kill = (r) => {
    r.dead = true;
    for (let u = r.up; u && !u.part; u = u.up) u.part = true;
  };
  const st = [[T, roots]];
  while (st.length) {
    const [nd, rs] = st.pop();
    const f = [], b = [];
    for (const r of rs) {
      const F = [], B = [];
      splitPolygon(nd.plane, r.p, F, B, F, B);
      if (cls && LASTCOP) r.cop = true;
      if (F.length === 1 && F[0] === r.p) { f.push(r); continue; }
      if (B.length === 1 && B[0] === r.p) { b.push(r); continue; }
      r.kids = [];
      for (const q of F) { const k = { p: q, up: r, kids: null, dead: false, part: false, cop: r.cop }; r.kids.push(k); f.push(k); }
      for (const q of B) { const k = { p: q, up: r, kids: null, dead: false, part: false, cop: r.cop }; r.kids.push(k); b.push(k); }
      if (!r.kids.length) kill(r);
    }
    if (nd.front) { if (f.length) st.push([nd.front, f]); } else if (cls) { for (const r of f) if (leafKill(r, cls)) kill(r); }
    if (nd.back) { if (b.length) st.push([nd.back, b]); } else if (cls) { for (const r of b) if (leafKill(r, cls)) kill(r); } else for (const r of b) kill(r);
  }
  const out = [];
  const stack = roots.slice().reverse();
  while (stack.length) {
    const r = stack.pop();
    if (r.dead) continue;
    if (!r.part) { out.push(r.p); continue; }
    for (let i = r.kids.length - 1; i >= 0; i--) stack.push(r.kids[i]);
  }
  return out;
}


// ---------------------------------------------------------------------------
// Hibrit kırpma (bir işlenen ≫ diğerinden büyükse): küçük işlenenin çokgenleri yalnızca büyüğün YAKINDAKİ çokgenlerinden
// kurulan yerel BSP ile bölünür; parçalar (iç ağaç yaprağı) büyük katının TAMAMINA karşı ışın-eşlik testiyle
// içeride/dışarıda sınıflandırılır (düzgün ızgara hızlandırıcı, 3 ışının çoğunluğu).
// ---------------------------------------------------------------------------
const GRIDS = new WeakMap();

function gridOf(G) {
  let g = GRIDS.get(G);
  if (g) return g;
  const tv = [];
  for (const p of G) {
    const v = p.v;
    for (let i = 1; i + 1 < v.length; i++) tv.push(v[0], v[i], v[i + 1]);
  }
  const nT = tv.length / 3;
  const tri = new Float64Array(nT * 9);
  const mn = [Infinity, Infinity, Infinity], mx = [-Infinity, -Infinity, -Infinity];
  for (let t = 0; t < nT; t++) {
    for (let c = 0; c < 3; c++) {
      const q = tv[3 * t + c];
      for (let k = 0; k < 3; k++) { tri[9 * t + 3 * c + k] = q[k]; if (q[k] < mn[k]) mn[k] = q[k]; if (q[k] > mx[k]) mx[k] = q[k]; }
    }
  }
  const ext = [mx[0] - mn[0], mx[1] - mn[1], mx[2] - mn[2]];
  const size = Math.max(ext[0], ext[1], ext[2], 1e-12);
  for (let k = 0; k < 3; k++) if (ext[k] < size * 1e-6) ext[k] = size * 1e-6;
  const vol = ext[0] * ext[1] * ext[2];
  const cs = Math.cbrt(vol / Math.max(1, nT / 2));
  const dim = ext.map((e) => Math.min(128, Math.max(1, Math.ceil(e / cs))));
  const csz = ext.map((e, k) => e / dim[k]);
  const cellOf = (x, k) => Math.min(dim[k] - 1, Math.max(0, Math.floor((x - mn[k]) / csz[k])));
  const nC = dim[0] * dim[1] * dim[2];
  const count = new Int32Array(nC + 1);
  const range = (t) => {
    const lo = [0, 0, 0], hi = [0, 0, 0];
    for (let k = 0; k < 3; k++) {
      const a = tri[9 * t + k], b = tri[9 * t + 3 + k], c = tri[9 * t + 6 + k];
      lo[k] = cellOf(Math.min(a, b, c), k); hi[k] = cellOf(Math.max(a, b, c), k);
    }
    return [lo, hi];
  };
  for (let pass = 0; pass < 2; pass++) {
    if (pass === 1) { for (let i = 1; i <= nC; i++) count[i] += count[i - 1]; g = { items: new Int32Array(count[nC]), fill: count.slice(0, nC) }; }
    for (let t = 0; t < nT; t++) {
      const [lo, hi] = range(t);
      for (let z = lo[2]; z <= hi[2]; z++) for (let y = lo[1]; y <= hi[1]; y++) for (let x = lo[0]; x <= hi[0]; x++) {
        const ci = x + dim[0] * (y + dim[1] * z);
        if (pass === 0) count[ci + 1]++; else g.items[g.fill[ci]++] = t;
      }
    }
  }
  g = { tri, nT, mn, mx, dim, csz, start: count, items: g.items, mark: new Int32Array(nT), stamp: 0, size };
  GRIDS.set(G, g);
  return g;
}

/** Işının (o + t d, t > 0) katıyla kesişme sayısı. */
function crossings(g, o, d) {
  const { dim, csz, mn, mx } = g;
  let t0 = 0, t1 = Infinity;
  for (let k = 0; k < 3; k++) {
    if (Math.abs(d[k]) < 1e-300) { if (o[k] < mn[k] || o[k] > mx[k]) return 0; continue; }
    let a = (mn[k] - o[k]) / d[k], b = (mx[k] - o[k]) / d[k];
    if (a > b) { const x = a; a = b; b = x; }
    if (a > t0) t0 = a;
    if (b < t1) t1 = b;
  }
  if (t1 < t0) return 0;
  const idx = [0, 0, 0], step = [0, 0, 0], tMax = [0, 0, 0], tDel = [0, 0, 0];
  for (let k = 0; k < 3; k++) {
    const x = o[k] + d[k] * t0;
    idx[k] = Math.min(dim[k] - 1, Math.max(0, Math.floor((x - mn[k]) / csz[k])));
    if (d[k] > 0) { step[k] = 1; tDel[k] = csz[k] / d[k]; tMax[k] = t0 + (mn[k] + (idx[k] + 1) * csz[k] - x) / d[k]; }
    else if (d[k] < 0) { step[k] = -1; tDel[k] = -csz[k] / d[k]; tMax[k] = t0 + (mn[k] + idx[k] * csz[k] - x) / d[k]; }
    else { step[k] = 0; tDel[k] = Infinity; tMax[k] = Infinity; }
  }
  const stamp = ++g.stamp;
  const tri = g.tri;
  let n = 0;
  const tmin = 1e-12 * g.size;
  for (;;) {
    const ci = idx[0] + dim[0] * (idx[1] + dim[1] * idx[2]);
    for (let q = g.start[ci]; q < g.start[ci + 1]; q++) {
      const t = g.items[q];
      if (g.mark[t] === stamp) continue;
      g.mark[t] = stamp;
      const b = 9 * t;
      const e1x = tri[b + 3] - tri[b], e1y = tri[b + 4] - tri[b + 1], e1z = tri[b + 5] - tri[b + 2];
      const e2x = tri[b + 6] - tri[b], e2y = tri[b + 7] - tri[b + 1], e2z = tri[b + 8] - tri[b + 2];
      const px = d[1] * e2z - d[2] * e2y, py = d[2] * e2x - d[0] * e2z, pz = d[0] * e2y - d[1] * e2x;
      const det = e1x * px + e1y * py + e1z * pz;
      if (Math.abs(det) < 1e-300) continue;
      const inv = 1 / det;
      const sx = o[0] - tri[b], sy = o[1] - tri[b + 1], sz = o[2] - tri[b + 2];
      const u = (sx * px + sy * py + sz * pz) * inv;
      if (u < 0 || u > 1) continue;
      const qx = sy * e1z - sz * e1y, qy = sz * e1x - sx * e1z, qz = sx * e1y - sy * e1x;
      const v = (d[0] * qx + d[1] * qy + d[2] * qz) * inv;
      if (v < 0 || u + v > 1) continue;
      const tt = (e2x * qx + e2y * qy + e2z * qz) * inv;
      if (tt > tmin) n++;
    }
    let ax = 0;
    if (tMax[1] < tMax[ax]) ax = 1;
    if (tMax[2] < tMax[ax]) ax = 2;
    if (tMax[ax] > t1) break;
    idx[ax] += step[ax];
    if (idx[ax] < 0 || idx[ax] >= dim[ax]) break;
    tMax[ax] += tDel[ax];
  }
  return n;
}

const RAYS = [[0.2673, 0.5345, 0.8018], [-0.5025, 0.3015, 0.8090], [0.7071, -0.6124, 0.3536]].map((v) => {
  const l = Math.hypot(...v);
  return v.map((x) => x / l);
});

/** Nokta G katısının içinde mi? (3 ışın, çoğunluk oyu) */
function insideSolid(G, pt) {
  const g = gridOf(G);
  for (let k = 0; k < 3; k++) if (pt[k] < g.mn[k] || pt[k] > g.mx[k]) return false;
  let odd = 0;
  for (const d of RAYS) if (crossings(g, pt, d) & 1) odd++;
  return odd >= 2;
}

/** Parça atılmalı mı? cls = { G, inverted }. Eş düzlemli parçalar yüzeyin kendi normali yönünde azıcık itilir. */
function leafKill(r, cls) {
  const v = r.p.v;
  const c = [0, 0, 0];
  for (const q of v) { c[0] += q[0]; c[1] += q[1]; c[2] += q[2]; }
  const m = v.length;
  c[0] /= m; c[1] /= m; c[2] /= m;
  if (r.cop) { const dl = 100 * EPS; c[0] += r.p.n[0] * dl; c[1] += r.p.n[1] * dl; c[2] += r.p.n[2] * dl; }
  const inside = insideSolid(cls.G, c);
  return cls.inverted ? !inside : inside;
}

/** polys'u G katısına göre kırp (T yerine): yalnızca polys kutusundaki G çokgenlerinden yerel ağaç kurulur. */
function clipLocal(polys, G, inverted, bbPolys) {
  if (!polys.length) return [];
  const bb = bounds(bbPolys || polys);
  const [near] = splitByBox(G, bb, 10 * EPS);
  const cls = { G, inverted };
  if (!near.length) return polys.filter((p) => !leafKill({ p, cop: false }, cls));
  return clip(polys, buildTree(near), cls);
}

/** Hibrit mod: bir işlenen diğerinden ≫ çokgenli ise büyük olan ('a' | 'b'), yoksa null. */
function bigSide(a, b) {
  if (a.length > 5000 && a.length > 8 * b.length) return 'a';
  if (b.length > 5000 && b.length > 8 * a.length) return 'b';
  return null;
}

// ---------------------------------------------------------------------------
// bounding boxes / tolerance
// ---------------------------------------------------------------------------
export function bounds(polys) {
  const mn = [Infinity, Infinity, Infinity], mx = [-Infinity, -Infinity, -Infinity];
  for (const p of polys) {
    for (const q of p.v) {
      for (let k = 0; k < 3; k++) { if (q[k] < mn[k]) mn[k] = q[k]; if (q[k] > mx[k]) mx[k] = q[k]; }
    }
  }
  return [mn, mx];
}

function overlap(a, b, tol) {
  for (let k = 0; k < 3; k++) if (a[0][k] > b[1][k] + tol || b[0][k] > a[1][k] + tol) return false;
  return true;
}

function sizeOf(bb) { return Math.max(bb[1][0] - bb[0][0], bb[1][1] - bb[0][1], bb[1][2] - bb[0][2], 1e-12); }

function prepare(a, b) {
  const ba = bounds(a), bb = bounds(b);
  const size = Math.max(sizeOf(ba), sizeOf(bb));
  EPS = Math.max(1e-15, 1e-9 * size);
  return overlap(ba, bb, 10 * EPS);
}

// ---------------------------------------------------------------------------
// booleans
// ---------------------------------------------------------------------------
// Sınırlayıcı kutu ön süzgeci: diğer katının kutusuna değmeyen çokgenler kesinlikle onun dışındadır; BSP'ye girmez.
// Ağaçlar yalnızca gerçekten kırpılacak çokgen varsa (tembel) kurulur — büyük alan içindeki küçük gövdelerde
// büyük ağacın kurulması tamamen atlanır.
function bbOf(p) {
  const v = p.v;
  let x0 = Infinity, y0 = Infinity, z0 = Infinity, x1 = -Infinity, y1 = -Infinity, z1 = -Infinity;
  for (let i = 0; i < v.length; i++) {
    const q = v[i];
    if (q[0] < x0) x0 = q[0]; if (q[0] > x1) x1 = q[0];
    if (q[1] < y0) y0 = q[1]; if (q[1] > y1) y1 = q[1];
    if (q[2] < z0) z0 = q[2]; if (q[2] > z1) z1 = q[2];
  }
  return [x0, y0, z0, x1, y1, z1];
}

function splitByBox(polys, bb, tol) {
  const inn = [], out = [];
  for (const p of polys) {
    const c = bbOf(p);
    if (c[0] > bb[1][0] + tol || c[3] < bb[0][0] - tol || c[1] > bb[1][1] + tol || c[4] < bb[0][1] - tol ||
        c[2] > bb[1][2] + tol || c[5] < bb[0][2] - tol) out.push(p); else inn.push(p);
  }
  return [inn, out];
}

function lazyTree(polys) { let T = null; return () => T || (T = buildTree(polys)); }

export function union(a, b) {
  if (!a.length) return b.slice();
  if (!b.length) return a.slice();
  if (!prepare(a, b)) return a.concat(b);
  const tol = 10 * EPS;
  const [ain, aout] = splitByBox(a, bounds(b), tol);
  const [bin, bout] = splitByBox(b, bounds(a), tol);
  const TA = lazyTree(a), TB = lazyTree(b);
  const big = bigSide(a, b);
  const a1 = ain.length ? aout.concat(big === 'b' ? clipLocal(ain, b, false) : clip(ain, TB())) : aout;
  let b3 = [];
  if (bin.length) {
    if (big === 'a') {
      const b1 = clipLocal(bin, a, false);
      b3 = clipLocal(b1.map(flipped), a, false, bin);
    } else {
      const b1 = clip(bin, TA());
      b3 = clip(b1.map(flipped), TA());     // A ile çakışan (eş düzlemli) B yüzlerini at
    }
  }
  return a1.concat(bout, b3.map(flipped));
}

export function subtract(a, b) {
  if (!a.length) return [];
  if (!b.length || !prepare(a, b)) return a.slice();
  const tol = 10 * EPS;
  const [ain, aout] = splitByBox(a, bounds(b), tol);
  const [bin] = splitByBox(b, bounds(a), tol);
  const big = bigSide(a, b);
  let a1 = aout;
  if (ain.length) a1 = aout.concat((big === 'b' ? clipLocal(ain.map(flipped), b, false) : clip(ain.map(flipped), buildTree(b))).map(flipped));
  let b3 = [];
  if (bin.length) {
    if (big === 'a') {
      const b1 = clipLocal(bin, a, true);
      b3 = clipLocal(b1.map(flipped), a, true, bin);
    } else {
      const TA = buildTree(a);
      invertTree(TA);
      const b1 = clip(bin, TA);
      b3 = clip(b1.map(flipped), TA);
    }
  }
  return a1.concat(b3);
}

export function intersect(a, b) {
  if (!a.length || !b.length || !prepare(a, b)) return [];
  const tol = 10 * EPS;
  const [ain] = splitByBox(a, bounds(b), tol);
  const [bin] = splitByBox(b, bounds(a), tol);
  if (!ain.length && !bin.length) return [];
  const big = bigSide(a, b);
  let b1 = [], b3 = [], a1 = [];
  if (bin.length) {
    if (big === 'a') {
      b1 = clipLocal(bin, a, true);
      b3 = clipLocal(b1.map(flipped), a, true, bin);
    } else {
      const TA = buildTree(a);
      invertTree(TA);
      b1 = clip(bin, TA);
      b3 = clip(b1.map(flipped), TA);
    }
  }
  if (ain.length) {
    if (big === 'b') a1 = clipLocal(ain.map(flipped), b, true);
    else {
      const TB = buildTree(b);
      invertTree(TB);
      a1 = clip(ain.map(flipped), TB);
    }
  }
  return a1.map(flipped).concat(b3.map(flipped));
}

// ---------------------------------------------------------------------------
// transforms (3x4 matrices, row-major [m00 m01 m02 tx, m10 … ty, m20 … tz])
// ---------------------------------------------------------------------------
export const IDENTITY = [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0];

export function mul(A, B) {        // A ∘ B (önce B)
  const r = new Array(12);
  for (let i = 0; i < 3; i++) {
    for (let j = 0; j < 4; j++) {
      let s = j === 3 ? A[i * 4 + 3] : 0;
      for (let k = 0; k < 3; k++) s += A[i * 4 + k] * B[k * 4 + j];
      r[i * 4 + j] = s;
    }
  }
  return r;
}

export function translation(t) { return [1, 0, 0, t[0], 0, 1, 0, t[1], 0, 0, 1, t[2]]; }
export function scaling(s) { return [s[0], 0, 0, 0, 0, s[1], 0, 0, 0, 0, s[2], 0]; }

/** Dönme (derece): önce X, sonra Y, sonra Z ekseni etrafında (sabit eksenler). */
export function rotation(r) {
  const [a, b, c] = r.map((d) => (d * Math.PI) / 180);
  // tam sayılı açılarda (90°, 180°…) sin/cos'u temiz tut: 6.1e-17 yerine 0
  const cs = (x) => { const v = Math.cos(x); return Math.abs(v) < 1e-15 ? 0 : v; };
  const sn = (x) => { const v = Math.sin(x); return Math.abs(v) < 1e-15 ? 0 : v; };
  const Rx = [1, 0, 0, 0, 0, cs(a), -sn(a), 0, 0, sn(a), cs(a), 0];
  const Ry = [cs(b), 0, sn(b), 0, 0, 1, 0, 0, -sn(b), 0, cs(b), 0];
  const Rz = [cs(c), -sn(c), 0, 0, sn(c), cs(c), 0, 0, 0, 0, 1, 0];
  return mul(Rz, mul(Ry, Rx));
}

/** Eksen (birim olmayabilir) etrafında açı (derece), merkez noktası etrafında. */
export function axisRotation(axis, deg, centre = [0, 0, 0]) {
  const l = Math.hypot(...axis) || 1;
  const [x, y, z] = axis.map((v) => v / l);
  const t = (deg * Math.PI) / 180, c = Math.cos(t), s = Math.sin(t), C = 1 - c;
  const R = [x * x * C + c, x * y * C - z * s, x * z * C + y * s, 0,
    y * x * C + z * s, y * y * C + c, y * z * C - x * s, 0,
    z * x * C - y * s, z * y * C + x * s, z * z * C + c, 0];
  return mul(translation(centre), mul(R, translation(centre.map((v) => -v))));
}

/** ölçek → döndürme → öteleme */
export function trs(t = [0, 0, 0], r = [0, 0, 0], s = [1, 1, 1]) {
  return mul(translation(t), mul(rotation(r), scaling(s)));
}

function det3(M) {
  return M[0] * (M[5] * M[10] - M[6] * M[9]) - M[1] * (M[4] * M[10] - M[6] * M[8]) + M[2] * (M[4] * M[9] - M[5] * M[8]);
}

export function isIdentity(M) { return M.every((v, i) => Math.abs(v - IDENTITY[i]) < 1e-15); }

export function transform(polys, M) {
  if (isIdentity(M)) return polys;
  const neg = det3(M) < 0;
  const cache = new Map();
  const tv = (q) => {
    let r = cache.get(q);
    if (!r) {
      r = [M[0] * q[0] + M[1] * q[1] + M[2] * q[2] + M[3], M[4] * q[0] + M[5] * q[1] + M[6] * q[2] + M[7], M[8] * q[0] + M[9] * q[1] + M[10] * q[2] + M[11]];
      cache.set(q, r);
    }
    return r;
  };
  const out = [];
  for (const p of polys) {
    const v = p.v.map(tv);
    if (neg) v.reverse();
    const q = polygon(v, p.tag);
    if (q) out.push(q);
  }
  return out;
}

export function retag(polys, fn) { return polys.map((p) => ({ v: p.v, n: p.n, w: p.w, tag: fn(p.tag) })); }

// ---------------------------------------------------------------------------
// 2B üçgenleme (basit çokgen, kulak kırpma) — profil çekme kapakları için
// ---------------------------------------------------------------------------
export function area2(pts) {
  let a = 0;
  for (let i = 0; i < pts.length; i++) { const p = pts[i], q = pts[(i + 1) % pts.length]; a += p[0] * q[1] - q[0] * p[1]; }
  return a / 2;
}

function inTri(p, a, b, c) {
  const d1 = (p[0] - b[0]) * (a[1] - b[1]) - (a[0] - b[0]) * (p[1] - b[1]);
  const d2 = (p[0] - c[0]) * (b[1] - c[1]) - (b[0] - c[0]) * (p[1] - c[1]);
  const d3 = (p[0] - a[0]) * (c[1] - a[1]) - (c[0] - a[0]) * (p[1] - a[1]);
  const neg = d1 < 0 || d2 < 0 || d3 < 0, pos = d1 > 0 || d2 > 0 || d3 > 0;
  return !(neg && pos);
}

/** Saat yönü tersi basit çokgen → üçgen indeksleri [[i,j,k],…]. */
export function triangulate2d(pts) {
  const idx = pts.map((_, i) => i);
  const out = [];
  let span = 0;
  for (const p of pts) span = Math.max(span, Math.abs(p[0]), Math.abs(p[1]));
  const eps = 1e-14 * span * span;
  let guard = 0;
  while (idx.length > 3 && guard++ < 100000) {
    let clipped = false;
    for (let k = 0; k < idx.length; k++) {
      const i0 = idx[(k + idx.length - 1) % idx.length], i1 = idx[k], i2 = idx[(k + 1) % idx.length];
      const a = pts[i0], b = pts[i1], c = pts[i2];
      const cr = (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0]);
      if (cr <= eps) continue;
      let ok = true;
      for (const j of idx) {
        if (j === i0 || j === i1 || j === i2) continue;
        const p = pts[j];
        if ((p[0] === a[0] && p[1] === a[1]) || (p[0] === b[0] && p[1] === b[1]) || (p[0] === c[0] && p[1] === c[1])) continue;
        if (inTri(p, a, b, c)) { ok = false; break; }
      }
      if (!ok) continue;
      out.push([i0, i1, i2]);
      idx.splice(k, 1);
      clipped = true;
      break;
    }
    if (!clipped) break;      // kendini kesen ya da dejenere profil
  }
  if (idx.length === 3) out.push([idx[0], idx[1], idx[2]]);
  return out;
}

/** Profil kenarları kesişiyor mu (basit çokgen değil mi)? */
export function selfIntersects(pts) {
  const n = pts.length;
  const segX = (p1, p2, p3, p4) => {
    const d = (a, b, c) => (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0]);
    const d1 = d(p3, p4, p1), d2 = d(p3, p4, p2), d3 = d(p1, p2, p3), d4 = d(p1, p2, p4);
    return ((d1 > 0 && d2 < 0) || (d1 < 0 && d2 > 0)) && ((d3 > 0 && d4 < 0) || (d3 < 0 && d4 > 0));
  };
  for (let i = 0; i < n; i++) {
    for (let j = i + 1; j < n; j++) {
      if (j === i + 1 || (i === 0 && j === n - 1)) continue;
      if (segX(pts[i], pts[(i + 1) % n], pts[j], pts[(j + 1) % n])) return true;
    }
  }
  return false;
}

// ---------------------------------------------------------------------------
// 2B delikli çokgen üçgenlemesi (taslak kapakları): delikler köprüyle dış sınıra bağlanır, sonra kulak kırpılır
// ---------------------------------------------------------------------------
const orient2 = (a, b, c) => (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0]);

function ringArea(pts, ix) {
  let a = 0;
  for (let i = 0; i < ix.length; i++) { const p = pts[ix[i]], q = pts[ix[(i + 1) % ix.length]]; a += p[0] * q[1] - q[0] * p[1]; }
  return a / 2;
}

/** a–b ile c–d kesişiyor mu (uç noktalar ortaksa sayılmaz; bir köşenin açık segment üzerinde olması sayılır) */
function blocks(a, b, c, d, eps) {
  const same = (p, q) => p[0] === q[0] && p[1] === q[1];
  if (same(a, c) || same(a, d) || same(b, c) || same(b, d)) return false;
  const d1 = orient2(c, d, a), d2 = orient2(c, d, b), d3 = orient2(a, b, c), d4 = orient2(a, b, d);
  if (((d1 > eps && d2 < -eps) || (d1 < -eps && d2 > eps)) && ((d3 > eps && d4 < -eps) || (d3 < -eps && d4 > eps))) return true;
  const onAB = (p, e) => Math.abs(e) <= eps && (p[0] - a[0]) * (p[0] - b[0]) + (p[1] - a[1]) * (p[1] - b[1]) < 0;
  return onAB(c, d3) || onAB(d, d4);
}

/**
 * rings[0] dış sınır, rings[1…] delikler (yönleri önemsiz) → saat yönü tersi üçgenler [[i,j,k],…]; indeksler halkaların
 * art arda eklendiği nokta dizisine göredir. Üçgenlerin toplam alanı bölgeninkini tutmazsa hata fırlatır.
 */
export function triangulateRings(rings) {
  const pts = [];
  const idxs = [];
  for (const r of rings) { const b = pts.length; for (const p of r) pts.push(p); idxs.push(r.map((_, i) => b + i)); }
  if (!idxs.length || idxs[0].length < 3) return [];
  let span = 0;
  for (const p of pts) span = Math.max(span, Math.abs(p[0]), Math.abs(p[1]));
  let mn = [Infinity, Infinity], mx = [-Infinity, -Infinity];
  for (const p of pts) { mn = [Math.min(mn[0], p[0]), Math.min(mn[1], p[1])]; mx = [Math.max(mx[0], p[0]), Math.max(mx[1], p[1])]; }
  const size = Math.max(mx[0] - mn[0], mx[1] - mn[1], 1e-300);
  const epsA = 1e-13 * Math.max(size * size, span * span * 1e-3);
  let outer = idxs[0];
  const aOut = ringArea(pts, outer);
  if (aOut < 0) outer = outer.slice().reverse();
  let target = Math.abs(aOut);
  const holes = [];
  for (const hl of idxs.slice(1)) {
    if (hl.length < 3) continue;
    const a = ringArea(pts, hl);
    if (!a) continue;
    target -= Math.abs(a);
    holes.push(a > 0 ? hl.slice().reverse() : hl.slice());
  }
  const maxX = (ix) => { let m = -Infinity; for (const i of ix) m = Math.max(m, pts[i][0]); return m; };
  holes.sort((p, q) => maxX(q) - maxX(p));
  let ring = outer;
  for (let hi = 0; hi < holes.length; hi++) {
    const hole = holes[hi];
    let mi = 0;
    for (let k = 1; k < hole.length; k++) {
      const a = pts[hole[k]], b = pts[hole[mi]];
      if (a[0] > b[0] || (a[0] === b[0] && a[1] < b[1])) mi = k;
    }
    const M = pts[hole[mi]];
    const order = ring.map((_, k) => k);
    const d2 = (k) => { const p = pts[ring[k]]; return (p[0] - M[0]) ** 2 + (p[1] - M[1]) ** 2; };
    order.sort((p, q) => d2(p) - d2(q));
    let done = false;
    for (const k of order) {
      const A = pts[ring[(k + ring.length - 1) % ring.length]], P = pts[ring[k]], B = pts[ring[(k + 1) % ring.length]];
      const convex = orient2(A, P, B) >= 0;
      const l1 = orient2(A, P, M) > 0, l2 = orient2(P, B, M) > 0;
      if (convex ? !(l1 && l2) : !(l1 || l2)) continue;
      let hit = false;
      const test = (ix) => {
        for (let i = 0; i < ix.length && !hit; i++) if (blocks(P, M, pts[ix[i]], pts[ix[(i + 1) % ix.length]], epsA)) hit = true;
      };
      test(ring);
      for (let j = hi; j < holes.length && !hit; j++) test(holes[j]);
      if (hit) continue;
      const rot = hole.slice(mi).concat(hole.slice(0, mi));
      ring = ring.slice(0, k + 1).concat(rot, [hole[mi], ring[k]], ring.slice(k + 1));
      done = true;
      break;
    }
    if (!done) throw new Error('Delik dış sınıra bağlanamadı (profil kendini kesiyor olabilir)');
  }
  const tris = earClip(ring, pts, epsA);
  let sum = 0;
  for (const [i, j, k] of tris) sum += orient2(pts[i], pts[j], pts[k]) / 2;
  if (Math.abs(sum - target) > 1e-7 * Math.max(Math.abs(target), size * size * 1e-6)) throw new Error('Kapak üçgenlenemedi (profil kendini kesiyor olabilir)');
  return tris;
}

function earClip(ring, pts, epsA) {
  const n = ring.length;
  const P = (i) => pts[ring[i]];
  const prev = new Int32Array(n), next = new Int32Array(n);
  for (let i = 0; i < n; i++) { prev[i] = (i + n - 1) % n; next[i] = (i + 1) % n; }
  const alive = new Uint8Array(n).fill(1);
  const reflex = new Set();
  const upd = (i) => { if (orient2(P(prev[i]), P(i), P(next[i])) <= epsA) reflex.add(i); else reflex.delete(i); };
  for (let i = 0; i < n; i++) upd(i);
  const same = (p, q) => p[0] === q[0] && p[1] === q[1];
  const isEar = (b) => {
    const a = prev[b], c = next[b];
    const A = P(a), B = P(b), C = P(c);
    if (orient2(A, B, C) <= epsA) return false;
    const x0 = Math.min(A[0], B[0], C[0]), x1 = Math.max(A[0], B[0], C[0]), y0 = Math.min(A[1], B[1], C[1]), y1 = Math.max(A[1], B[1], C[1]);
    for (const j of reflex) {
      if (j === a || j === b || j === c || !alive[j]) continue;
      const Q = P(j);
      if (Q[0] < x0 || Q[0] > x1 || Q[1] < y0 || Q[1] > y1) continue;
      if (same(Q, A) || same(Q, B) || same(Q, C)) continue;
      const o1 = orient2(A, B, Q), o2 = orient2(B, C, Q), o3 = orient2(C, A, Q);
      if (o1 > epsA && o2 > epsA && o3 > epsA) return false;
      if (Math.abs(o3) <= epsA && o1 > -epsA && o2 > -epsA) return false;      // köşegen (A–C) üzerinde
    }
    return true;
  };
  const remove = (i) => { alive[i] = 0; reflex.delete(i); next[prev[i]] = next[i]; prev[next[i]] = prev[i]; };
  const out = [];
  let cur = 0, count = n, stall = 0;
  while (count > 3) {
    if (isEar(cur)) {
      const a = prev[cur], c = next[cur];
      out.push([ring[a], ring[cur], ring[c]]);
      remove(cur);
      count--;
      upd(a); upd(c);
      cur = c;
      stall = 0;
      continue;
    }
    cur = next[cur];
    if (++stall < count) continue;
    stall = 0;
    // kulak yok: önce eşdoğrusal (sıfır alanlı) köşe at, yoksa en büyük dışbükey üçgeni zorla kırp
    let j = cur, fixed = false;
    for (let s = 0; s < count; s++) {
      if (Math.abs(orient2(P(prev[j]), P(j), P(next[j]))) <= epsA) { const nx = next[j]; remove(j); count--; upd(prev[nx]); upd(nx); cur = nx; fixed = true; break; }
      j = next[j];
    }
    if (fixed) continue;
    let best = -1, bestA = epsA;
    j = cur;
    for (let s = 0; s < count; s++) { const a = orient2(P(prev[j]), P(j), P(next[j])); if (a > bestA) { bestA = a; best = j; } j = next[j]; }
    if (best < 0) break;
    const a = prev[best], c = next[best];
    out.push([ring[a], ring[best], ring[c]]);
    remove(best);
    count--;
    upd(a); upd(c);
    cur = c;
  }
  if (count === 3) {
    const a = prev[cur], c = next[cur];
    if (orient2(P(a), P(cur), P(c)) > epsA) out.push([ring[a], ring[cur], ring[c]]);
  }
  return out;
}

// ---------------------------------------------------------------------------
// katı → kapalı üçgen ağı
// ---------------------------------------------------------------------------
/**
 * Kapalı üçgen ağı üretir. Varsayılan kaynak toleransı (1e-6 × model boyutu) açık kenar bırakırsa, eğik
 * kesişimlerin ürettiği "neredeyse çakışık" noktaları yakalamak için daha geniş toleranslar denenir; en az
 * kusurlu sonuç döner.
 * @returns {{positions: Float64Array, tris: Uint32Array, tags: Int32Array, regions: string[], nOpen: number,
 *   nNonManifold: number, area: number, volume: number, bounds: number[][], featureEdges: Uint32Array}}
 */
export function toMesh(polys, opts = {}) {
  const bb = bounds(polys);
  const size = polys.length ? sizeOf(bb) : 1;
  if (opts.tol) return meshOnce(polys, opts, bb, opts.tol);
  let best = null;
  for (const f of [1e-6, 1e-5, 1e-7, 3e-5, 1e-4]) {
    const m = meshOnce(polys, opts, bb, Math.max(1e-12, f * size));
    m.tol = f;
    const score = m.nOpen + m.nNonManifold;
    if (!best || score < best.nOpen + best.nNonManifold) best = m;
    if (score === 0) break;
  }
  return best;
}

function meshOnce(polys, opts, bb, tol) {

  // 1) köşe kaynağı (tolerans içindeki noktalar tek köşe). Aynı dizi nesnesi → doğrudan aynı köşe.
  const pts = [];
  const grid = new Map();
  const byObj = new Map();
  const inv = 1 / tol;
  const hkey = (ix, iy, iz) => ((ix * 73856093) ^ (iy * 19349663) ^ (iz * 83492791)) | 0;
  const vid = (q) => {
    const hit = byObj.get(q);
    if (hit !== undefined) return hit;
    const ix = Math.floor(q[0] * inv), iy = Math.floor(q[1] * inv), iz = Math.floor(q[2] * inv);
    for (let dx = -1; dx <= 1; dx++) {
      for (let dy = -1; dy <= 1; dy++) {
        for (let dz = -1; dz <= 1; dz++) {
          const cell = grid.get(hkey(ix + dx, iy + dy, iz + dz));
          if (!cell) continue;
          for (const k of cell) {
            const p = pts[k];
            if (Math.abs(p[0] - q[0]) <= tol && Math.abs(p[1] - q[1]) <= tol && Math.abs(p[2] - q[2]) <= tol) { byObj.set(q, k); return k; }
          }
        }
      }
    }
    const k = pts.length;
    pts.push(q);
    const key = hkey(ix, iy, iz);
    const c = grid.get(key);
    if (c) c.push(k); else grid.set(key, [k]);
    byObj.set(q, k);
    return k;
  };
  const tagIds = new Map();
  const regions = [];
  const loops = [];
  for (const p of polys) {
    let L = p.v.map(vid);
    L = L.filter((x, i) => x !== L[(i + 1) % L.length]);
    if (L.length < 3) continue;
    // kıymık (genişliği < tol) çokgenleri at: komşuları T-birleşim onarımıyla birbirine dikilir
    let nx = 0, ny = 0, nz = 0, emax = 0;
    for (let i = 0; i < L.length; i++) {
      const a = pts[L[i]], b = pts[L[(i + 1) % L.length]];
      nx += (a[1] - b[1]) * (a[2] + b[2]);
      ny += (a[2] - b[2]) * (a[0] + b[0]);
      nz += (a[0] - b[0]) * (a[1] + b[1]);
      emax = Math.max(emax, Math.hypot(b[0] - a[0], b[1] - a[1], b[2] - a[2]));
    }
    if (Math.hypot(nx, ny, nz) / Math.max(emax, 1e-300) < tol) continue;     // 2·alan / en uzun kenar ≈ genişlik
    if (!tagIds.has(p.tag)) { tagIds.set(p.tag, regions.length); regions.push(p.tag); }
    loops.push({ L, n: p.n, tag: tagIds.get(p.tag) });
  }

  // 2) T-birleşim onarımı: eşi olmayan yönlü kenarların üzerindeki köşeleri kenara ekle
  const N = pts.length + 1;
  for (let iter = 0; iter < 4; iter++) {
    const edges = new Map();
    for (const lp of loops) {
      const L = lp.L;
      for (let i = 0; i < L.length; i++) { const k = L[i] * N + L[(i + 1) % L.length]; edges.set(k, (edges.get(k) || 0) + 1); }
    }
    const un = [];
    const vset = new Set();
    for (const lp of loops) {
      const L = lp.L;
      for (let i = 0; i < L.length; i++) {
        const a = L[i], b = L[(i + 1) % L.length];
        if (!edges.has(b * N + a)) { un.push([lp, i]); vset.add(a); vset.add(b); }
      }
    }
    if (!un.length) break;
    const vs = [...vset].sort((p, q) => pts[p][0] - pts[q][0]);
    const xs = vs.map((k) => pts[k][0]);
    const lower = (x) => { let lo = 0, hi = xs.length; while (lo < hi) { const m = (lo + hi) >> 1; if (xs[m] < x) lo = m + 1; else hi = m; } return lo; };
    const inserts = new Map();          // loop → [[i, [[t,k],…]], …]
    let changed = false;
    for (const [lp, i] of un) {
      const a = lp.L[i], b = lp.L[(i + 1) % lp.L.length];
      const A = pts[a], B = pts[b];
      const d = [B[0] - A[0], B[1] - A[1], B[2] - A[2]];
      const len2 = dot(d, d);
      if (!(len2 > 0)) continue;
      const x0 = Math.min(A[0], B[0]) - tol, x1 = Math.max(A[0], B[0]) + tol;
      const y0 = Math.min(A[1], B[1]) - tol, y1 = Math.max(A[1], B[1]) + tol;
      const z0 = Math.min(A[2], B[2]) - tol, z1 = Math.max(A[2], B[2]) + tol;
      const found = [];
      for (let s = lower(x0); s < vs.length && xs[s] <= x1; s++) {
        const k = vs[s];
        if (k === a || k === b) continue;
        const P = pts[k];
        if (P[1] < y0 || P[1] > y1 || P[2] < z0 || P[2] > z1) continue;
        const w = [P[0] - A[0], P[1] - A[1], P[2] - A[2]];
        const t = dot(w, d) / len2;
        if (t <= 1e-9 || t >= 1 - 1e-9) continue;
        const e = [w[0] - d[0] * t, w[1] - d[1] * t, w[2] - d[2] * t];
        if (dot(e, e) <= tol * tol * 4) found.push([t, k]);
      }
      if (found.length) {
        found.sort((p, q) => p[0] - q[0]);
        if (!inserts.has(lp)) inserts.set(lp, []);
        inserts.get(lp).push([i, found]);
        changed = true;
      }
    }
    for (const [lp, list] of inserts) {
      list.sort((p, q) => q[0] - p[0]);
      for (const [i, found] of list) lp.L.splice(i + 1, 0, ...found.map((f) => f[1]));
    }
    if (!changed) break;
  }

  // 3) üçgenleme (dışbükey + doğrusal köşeli çokgenler; sıfır alanlı kulaklar atlanır)
  const tris = [];
  const ttag = [];
  for (const lp of loops) {
    const n = lp.n;
    const ax = Math.abs(n[0]) > Math.abs(n[1]) ? (Math.abs(n[0]) > Math.abs(n[2]) ? 0 : 2) : (Math.abs(n[1]) > Math.abs(n[2]) ? 1 : 2);
    const u = (ax + 1) % 3, v = (ax + 2) % 3;
    const sgn = n[ax] >= 0 ? 1 : -1;
    const P2 = (k) => [pts[k][u], pts[k][v] * sgn];
    const idx = lp.L.slice();
    const htol = 1e-2 * tol;          // kulak yüksekliği bundan küçükse (doğrusal köşe) kulak sayılmaz
    const cross = (i0, i1, i2) => {
      const a = P2(i0), b = P2(i1), c = P2(i2);
      return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0]);
    };
    const isEar = (i0, i1, i2, cr) => {
      const a = pts[i0], c = pts[i2];
      const base = Math.hypot(a[0] - c[0], a[1] - c[1], a[2] - c[2]);
      return cr > htol * base * Math.abs(n[ax]);
    };
    // kalan çokgenin (2×) izdüşüm alanı: yalnızca doğrusal köşeler bırakacak kulak seçilmez
    let A2 = 0, Lmax = 0;
    for (let k = 0; k < idx.length; k++) {
      const a = P2(idx[k]), b = P2(idx[(k + 1) % idx.length]);
      A2 += a[0] * b[1] - b[0] * a[1];
      const pa = pts[idx[k]], pb = pts[idx[(k + 1) % idx.length]];
      Lmax = Math.max(Lmax, Math.hypot(pb[0] - pa[0], pb[1] - pa[1], pb[2] - pa[2]));
    }
    const remEps = htol * Lmax * Math.abs(n[ax]);
    let guard = 0;
    while (idx.length > 3 && guard++ < 10000) {
      let best = -1, bestQ = -Infinity, bestCr = 0;
      for (let k = 0; k < idx.length; k++) {
        const i0 = idx[(k + idx.length - 1) % idx.length], i1 = idx[k], i2 = idx[(k + 1) % idx.length];
        const cr = cross(i0, i1, i2);
        if (!isEar(i0, i1, i2, cr)) continue;
        if (A2 - cr <= remEps) continue;
        // kalite: üçgenin en kısa kenarının karesi / alan oranı (kıymık üçgenlerden kaçın)
        const a = pts[i0], b = pts[i1], c = pts[i2];
        const l2 = Math.max((a[0] - c[0]) ** 2 + (a[1] - c[1]) ** 2 + (a[2] - c[2]) ** 2, 1e-300);
        const q = cr / l2;
        if (q > bestQ) { bestQ = q; best = k; bestCr = cr; }
      }
      if (best < 0) break;
      const k = best;
      tris.push(idx[(k + idx.length - 1) % idx.length], idx[k], idx[(k + 1) % idx.length]);
      ttag.push(lp.tag);
      idx.splice(k, 1);
      A2 -= bestCr;
    }
    if (idx.length === 3 && isEar(idx[0], idx[1], idx[2], cross(idx[0], idx[1], idx[2]))) { tris.push(idx[0], idx[1], idx[2]); ttag.push(lp.tag); }
  }

  // 4) kullanılan köşeleri sıkıştır, kenar istatistikleri, hacim/alan
  const used = new Int32Array(pts.length).fill(-1);
  let nv = 0;
  for (const k of tris) if (used[k] < 0) used[k] = nv++;
  const positions = new Float64Array(nv * 3);
  for (let k = 0; k < pts.length; k++) {
    if (used[k] >= 0) { positions[3 * used[k]] = pts[k][0]; positions[3 * used[k] + 1] = pts[k][1]; positions[3 * used[k] + 2] = pts[k][2]; }
  }
  const T = new Uint32Array(tris.length);
  for (let i = 0; i < tris.length; i++) T[i] = used[tris[i]];
  const nT = T.length / 3;
  const M = nv + 1;
  const eCount = new Map();
  const eTris = new Map();
  let area = 0, volume = 0;
  const tn = new Float64Array(nT * 3);
  for (let t = 0; t < nT; t++) {
    const i = T[3 * t], j = T[3 * t + 1], k = T[3 * t + 2];
    const ax = positions[3 * i], ay = positions[3 * i + 1], az = positions[3 * i + 2];
    const bx = positions[3 * j] - ax, by = positions[3 * j + 1] - ay, bz = positions[3 * j + 2] - az;
    const cx = positions[3 * k] - ax, cy = positions[3 * k + 1] - ay, cz = positions[3 * k + 2] - az;
    const nx = by * cz - bz * cy, ny = bz * cx - bx * cz, nz = bx * cy - by * cx;
    const l = Math.hypot(nx, ny, nz);
    area += l / 2;
    tn[3 * t] = nx / (l || 1); tn[3 * t + 1] = ny / (l || 1); tn[3 * t + 2] = nz / (l || 1);
    volume += (ax * (positions[3 * j + 1] * positions[3 * k + 2] - positions[3 * j + 2] * positions[3 * k + 1])
      - ay * (positions[3 * j] * positions[3 * k + 2] - positions[3 * j + 2] * positions[3 * k])
      + az * (positions[3 * j] * positions[3 * k + 1] - positions[3 * j + 1] * positions[3 * k])) / 6;
    for (const [p, q] of [[i, j], [j, k], [k, i]]) {
      const key = p < q ? p * M + q : q * M + p;
      eCount.set(key, (eCount.get(key) || 0) + 1);
      const l2 = eTris.get(key);
      if (l2) l2.push(t); else eTris.set(key, [t]);
    }
  }
  let nOpen = 0, nNonManifold = 0;
  const feat = [];
  const cosF = Math.cos(((opts.featureAngle ?? 30) * Math.PI) / 180);
  for (const [key, c] of eCount) {
    const p = Math.floor(key / M), q = key - p * M;
    if (c === 1) { nOpen++; feat.push(p, q); continue; }
    if (c > 2) { nNonManifold++; feat.push(p, q); continue; }
    const [t1, t2] = eTris.get(key);
    const d = tn[3 * t1] * tn[3 * t2] + tn[3 * t1 + 1] * tn[3 * t2 + 1] + tn[3 * t1 + 2] * tn[3 * t2 + 2];
    if (d < cosF || ttag[t1] !== ttag[t2]) feat.push(p, q);
  }
  return {
    ...(opts.debug ? { _loops: loops, _pts: pts } : {}), positions, tris: T, tags: Int32Array.from(ttag), regions, nOpen, nNonManifold, area, volume,
    bounds: nv ? bb : [[0, 0, 0], [0, 0, 0]], featureEdges: Uint32Array.from(feat), nTriangles: nT, nPoints: nv,
  };
}

/** Çok parçalı ASCII STL (her bölge ayrı "solid" → snappy'de ayrı bölge/yama). */
export function toSTL(mesh, name = 'cad') {
  const P = mesh.positions, T = mesh.tris;
  const out = [];
  const f = (x) => {
    const s = x.toPrecision(10);
    return s.includes('e') ? s : String(+s);
  };
  for (let r = 0; r < mesh.regions.length; r++) {
    const rn = mesh.regions[r] || name;
    out.push(`solid ${rn}`);
    for (let t = 0; t < mesh.tags.length; t++) {
      if (mesh.tags[t] !== r) continue;
      const i = T[3 * t], j = T[3 * t + 1], k = T[3 * t + 2];
      const ax = P[3 * i], ay = P[3 * i + 1], az = P[3 * i + 2];
      const bx = P[3 * j] - ax, by = P[3 * j + 1] - ay, bz = P[3 * j + 2] - az;
      const cx = P[3 * k] - ax, cy = P[3 * k + 1] - ay, cz = P[3 * k + 2] - az;
      let nx = by * cz - bz * cy, ny = bz * cx - bx * cz, nz = bx * cy - by * cx;
      const l = Math.hypot(nx, ny, nz) || 1;
      nx /= l; ny /= l; nz /= l;
      out.push(`  facet normal ${f(nx)} ${f(ny)} ${f(nz)}`, '    outer loop',
        `      vertex ${f(P[3 * i])} ${f(P[3 * i + 1])} ${f(P[3 * i + 2])}`,
        `      vertex ${f(P[3 * j])} ${f(P[3 * j + 1])} ${f(P[3 * j + 2])}`,
        `      vertex ${f(P[3 * k])} ${f(P[3 * k + 1])} ${f(P[3 * k + 2])}`,
        '    endloop', '  endfacet');
    }
    out.push(`endsolid ${rn}`);
  }
  return out.join('\n') + '\n';
}
