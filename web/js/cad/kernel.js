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

/** Nokta, çokgen listesiyle verilen kapalı katının içinde mi? */
export function pointInSolid(polys, pt) {
  return !!(polys && polys.length) && insideSolid(polys, pt);
}

/** Işının (o + t d, t > 0) katı yüzeyine ilk değdiği uzaklık (d birim vektör); değmiyorsa Infinity. */
function firstHit(g, o, d) {
  const { dim, csz, mn, mx } = g;
  let t0 = 0, t1 = Infinity;
  for (let k = 0; k < 3; k++) {
    if (Math.abs(d[k]) < 1e-300) { if (o[k] < mn[k] || o[k] > mx[k]) return Infinity; continue; }
    let a = (mn[k] - o[k]) / d[k], b = (mx[k] - o[k]) / d[k];
    if (a > b) { const x = a; a = b; b = x; }
    if (a > t0) t0 = a;
    if (b < t1) t1 = b;
  }
  if (t1 < t0) return Infinity;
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
  const tmin = 1e-12 * g.size;
  let best = Infinity;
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
      if (u < -1e-9 || u > 1 + 1e-9) continue;
      const qx = sy * e1z - sz * e1y, qy = sz * e1x - sx * e1z, qz = sx * e1y - sy * e1x;
      const v = (d[0] * qx + d[1] * qy + d[2] * qz) * inv;
      if (v < -1e-9 || u + v > 1 + 1e-9) continue;
      const tt = (e2x * qx + e2y * qy + e2z * qz) * inv;
      if (tt > tmin && tt < best) best = tt;
    }
    let ax = 0;
    if (tMax[1] < tMax[ax]) ax = 1;
    if (tMax[2] < tMax[ax]) ax = 2;
    if (tMax[ax] > t1 || tMax[ax] > best) break;      // bulunan değme bu hücrenin içindeyse daha yakını olamaz
    idx[ax] += step[ax];
    if (idx[ax] < 0 || idx[ax] >= dim[ax]) break;
    tMax[ax] += tDel[ax];
  }
  return best;
}

const PROBE = (() => {
  const out = [];
  for (const v of [[1, 0, 0], [0, 1, 0], [0, 0, 1], [1, 1, 0], [1, -1, 0], [1, 0, 1], [1, 0, -1], [0, 1, 1], [0, 1, -1], [1, 1, 1], [1, 1, -1], [1, -1, 1], [-1, 1, 1]]) {
    const l = Math.hypot(...v);
    out.push(v.map((x) => x / l));
  }
  return out;
})();

/**
 * Katının içinde, duvarlardan olabildiğince uzak bir nokta (snappyHexMesh bölge tohumu / locationInMesh).
 * Aday: büyük yüzlerin ağırlık merkezinden içeri atılan ışının karşı duvara kadarki yolunun ortası; sonra nokta
 * karşılıklı duvar çiftlerinin ortasına doğru birkaç adım kaydırılır. clearance = noktadan yüzeye (örneklenen
 * yönlerdeki) en kısa uzaklık; 2 × clearance o bölgenin yerel kalınlığıdır.
 * @returns {{point: number[], clearance: number} | null}
 */
export function interiorPoint(polys, opts = {}) {
  if (!polys || !polys.length) return null;
  const g = gridOf(polys);
  const size = g.size;
  const tiny = 1e-7 * size;
  const neg = (d) => [-d[0], -d[1], -d[2]];
  const clearanceAt = (q, extra) => {
    let c = Infinity;
    for (const d of extra ? [extra, ...PROBE] : PROBE) {
      const a = firstHit(g, q, d), b = firstHit(g, q, neg(d));
      if (a < c) c = a;
      if (b < c) c = b;
    }
    return c;
  };
  // adaylar: alanı en büyük yüzler + düzenli aralıklı örnekler (küçük yüzlü ama geniş bölgeler kaçmasın)
  const cand = polys.map((p, i) => {
    const v = p.v;
    let a = 0;
    for (let k = 1; k + 1 < v.length; k++) {
      const ux = v[k][0] - v[0][0], uy = v[k][1] - v[0][1], uz = v[k][2] - v[0][2];
      const wx = v[k + 1][0] - v[0][0], wy = v[k + 1][1] - v[0][1], wz = v[k + 1][2] - v[0][2];
      a += Math.hypot(uy * wz - uz * wy, uz * wx - ux * wz, ux * wy - uy * wx);
    }
    return [a, i];
  }).sort((x, y) => y[0] - x[0]);
  const maxC = opts.candidates || 48;
  const pickIx = new Set(cand.slice(0, maxC).map((x) => x[1]));
  const stride = Math.max(1, Math.floor(polys.length / maxC));
  for (let i = 0; i < polys.length; i += stride) pickIx.add(i);
  let best = null;
  for (const i of pickIx) {
    const p = polys[i];
    const c = [0, 0, 0];
    for (const q of p.v) { c[0] += q[0]; c[1] += q[1]; c[2] += q[2]; }
    const m = p.v.length;
    const d = neg(p.n);
    const o = [c[0] / m + d[0] * tiny, c[1] / m + d[1] * tiny, c[2] / m + d[2] * tiny];
    const t = firstHit(g, o, d);
    if (!isFinite(t) || t < 100 * tiny) continue;
    const q = [o[0] + d[0] * t / 2, o[1] + d[1] * t / 2, o[2] + d[2] * t / 2];
    if (!insideSolid(polys, q)) continue;
    const cl = Math.min(t / 2, clearanceAt(q, d));
    if (!best || cl > best.clearance) best = { point: q, clearance: cl, dir: d };
  }
  if (!best) return null;
  // karşılıklı duvarların ortasına doğru kaydır (her eksen çifti için), açıklık arttıkça kabul et
  for (let it = 0; it < 4; it++) {
    let moved = false;
    for (const d of [best.dir, ...PROBE]) {
      const a = firstHit(g, best.point, d), b = firstHit(g, best.point, neg(d));
      if (!isFinite(a) || !isFinite(b)) continue;
      const s = (a - b) / 2;
      if (Math.abs(s) < 1e-3 * best.clearance) continue;
      const q = [best.point[0] + d[0] * s, best.point[1] + d[1] * s, best.point[2] + d[2] * s];
      if (!insideSolid(polys, q)) continue;
      const cl = clearanceAt(q, best.dir);
      if (cl > best.clearance * (1 + 1e-6)) { best = { point: q, clearance: cl, dir: best.dir }; moved = true; }
    }
    if (!moved) break;
  }
  // arka plan ağının hücre yüzlerine denk gelmesin diye açıklığın küçük bir kesri kadar "yuvarlak olmayan" bir öteleme
  const j = 0.02 * best.clearance;
  const pt = [best.point[0] + 0.731 * j, best.point[1] + 0.517 * j, best.point[2] + 0.293 * j];
  const point = insideSolid(polys, pt) ? pt : best.point;
  // En ince yer: her yüzün ağırlık merkezinden içeri atılan ışının karşı duvara kadarki yolu (duvar / kanal kalınlığı).
  // Tohum en ferah yerde durur, mesh çözünürlüğünü ise en ince yer belirler (kanatçık, sac, dar aralık).
  let thin = Infinity;
  const stride2 = Math.max(1, Math.floor(polys.length / (opts.thinSamples || 20000)));
  for (let i = 0; i < polys.length; i += stride2) {
    const p = polys[i];
    const v = p.v;
    let a2 = 0;
    for (let k = 1; k + 1 < v.length; k++) {
      const ux = v[k][0] - v[0][0], uy = v[k][1] - v[0][1], uz = v[k][2] - v[0][2];
      const wx = v[k + 1][0] - v[0][0], wy = v[k + 1][1] - v[0][1], wz = v[k + 1][2] - v[0][2];
      a2 += Math.hypot(uy * wz - uz * wy, uz * wx - ux * wz, ux * wy - uy * wx);
    }
    if (!(a2 > 1e-12 * size * size)) continue;        // yozlaşmış yüzün normali güvenilmez
    const c = [0, 0, 0];
    for (const q of v) { c[0] += q[0]; c[1] += q[1]; c[2] += q[2]; }
    const d = neg(p.n);
    const t = firstHit(g, [c[0] / v.length + d[0] * tiny, c[1] / v.length + d[1] * tiny, c[2] / v.length + d[2] * tiny], d);
    if (t > 1e-6 * size && t < thin) thin = t;
  }
  const clearance = clearanceAt(point, best.dir);
  return { point: point.map((x) => +x.toPrecision(9)), clearance, thin: Math.min(thin, 2 * clearance) };
}

/**
 * Kapalı bir katının birbirine değmeyen ayrı hacim sayısı: yüzeyin bağlı bileşenlerinden işaretli hacmi pozitif
 * olanlar (iç boşlukların yüzeyi negatif çıkar, sayılmaz; delikli / halka kesitli gövdeler tek bileşendir).
 */
export function lumps(polys) {
  if (!polys || !polys.length) return 0;
  // Hızlı ön eleme (ağ kurmadan): köşeleri yuvarlanmış koordinatla eşleyen bileşen sayımı. Eşleşmeyen köşeler
  // yüzünden bileşenleri yalnızca FAZLA sayabilir (her gerçek hacim en az bir pozitif parça verir), bu yüzden
  // "en çok bir" sonucu kesindir; "birden çok" çıkarsa kaynaklı ağ ile doğrulanır.
  {
    const bb = bounds(polys);
    const q = 1e-7 * sizeOf(bb);
    const ids = new Map();
    const par = [];
    const find = (x) => { while (par[x] !== x) { par[x] = par[par[x]]; x = par[x]; } return x; };
    const vol = [];
    const idOf = (p) => {
      const k = `${Math.round(p[0] / q)},${Math.round(p[1] / q)},${Math.round(p[2] / q)}`;
      let i = ids.get(k);
      if (i === undefined) { i = par.length; ids.set(k, i); par.push(i); vol.push(0); }
      return i;
    };
    const first = [];
    for (const p of polys) {
      const a = find(idOf(p.v[0]));
      for (let k = 1; k < p.v.length; k++) par[find(idOf(p.v[k]))] = a;
      first.push(a);
    }
    polys.forEach((p, n) => {
      const v = p.v, A = v[0];
      let s = 0;
      for (let k = 1; k + 1 < v.length; k++) {
        const B = v[k], C = v[k + 1];
        s += A[0] * (B[1] * C[2] - B[2] * C[1]) - A[1] * (B[0] * C[2] - B[2] * C[0]) + A[2] * (B[0] * C[1] - B[1] * C[0]);
      }
      vol[find(first[n])] += s;
    });
    let tot = 0, n = 0;
    for (let i = 0; i < par.length; i++) if (par[i] === i && vol[i] > 0) tot += vol[i];
    for (let i = 0; i < par.length; i++) if (par[i] === i && vol[i] > 1e-9 * tot) n++;
    if (n <= 1) return n;
  }
  const me = toMesh(polys);
  const par = new Int32Array(me.nPoints);
  for (let i = 0; i < par.length; i++) par[i] = i;
  const find = (x) => { while (par[x] !== x) { par[x] = par[par[x]]; x = par[x]; } return x; };
  const T = me.tris, P = me.positions;
  for (let t = 0; t < T.length; t += 3) { const a = find(T[t]); par[find(T[t + 1])] = a; par[find(T[t + 2])] = a; }
  const vol = new Map();
  for (let t = 0; t < T.length; t += 3) {
    const i = 3 * T[t], j = 3 * T[t + 1], k = 3 * T[t + 2];
    const v = P[i] * (P[j + 1] * P[k + 2] - P[j + 2] * P[k + 1]) - P[i + 1] * (P[j] * P[k + 2] - P[j + 2] * P[k])
      + P[i + 2] * (P[j] * P[k + 1] - P[j + 1] * P[k]);
    const r = find(T[t]);
    vol.set(r, (vol.get(r) || 0) + v);
  }
  let tot = 0, n = 0;
  for (const v of vol.values()) if (v > 0) tot += v;
  for (const v of vol.values()) if (v > 1e-9 * tot) n++;        // kaynak hatasından doğan toz parçalar sayılmaz
  return n;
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

/**
 * a'nın yüzlerinden b katısının DIŞINDA kalan parçalar. b'nin içinde kalan ve b'nin bir yüzüne ters yönlü olarak
 * yapışık (temas eden) parçalar atılır; çokgenler b'nin sınırı boyunca bölünür. a kapalı olmak zorunda değildir.
 */
export function outside(a, b) {
  if (!a.length) return [];
  if (!b.length || !prepare(a, b)) return a.slice();
  const [ain, aout] = splitByBox(a, bounds(b), 10 * EPS);
  if (!ain.length) return aout;
  return aout.concat(b.length > 5000 ? clipLocal(ain, b, false) : clip(ain, buildTree(b)));
}

/** outside()'ın tümleyeni: a'nın yüzlerinden b'nin içinde kalan ya da b'nin yüzüne ters yönlü yapışık olan parçalar. */
export function insideOrOn(a, b) {
  if (!a.length || !b.length || !prepare(a, b)) return [];
  const [ain] = splitByBox(a, bounds(b), 10 * EPS);
  if (!ain.length) return [];
  if (b.length > 5000) return clipLocal(ain, b, true);
  const T = buildTree(b);
  invertTree(T);
  return clip(ain, T);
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

/**
 * z = z0 ve z = z1 düzlemlerindeki kapak çokgenlerini atıp kapakları, yan yüzlerin bu düzlemlerdeki kenarlarından
 * (dış sınırlar ve delikler) yeniden üçgenler. BSP'nin düz kapağı gövdenin neredeyse paralel komşu düzlemleriyle
 * (ör. kanat profilinin firar kenarı) uçtan uca bölmesinden doğan ince, kaynaklanamayan parçaları ortadan kaldırır
 * (2B akış alanı). Bir kapak kurulamazsa (sınır kapanmıyor, alan tutmuyor…) o kapak olduğu gibi bırakılır.
 */
export function rebuildCaps(polys, z0, z1) {
  if (!polys.length) return polys;
  const size = sizeOf(bounds(polys));
  let out = polys;
  for (const [z, up] of [[z1, true], [z0, false]]) {
    try {
      const r = capPlane(out, z, up, 1e-7 * size);
      if (r) out = r;
    } catch { /* kurulamadı: kapak aynen kalır */ }
  }
  return out;
}

function capPlane(polys, z, up, tol) {
  const onP = (q) => Math.abs(q[2] - z) <= tol;
  const caps = [], rest = [];
  for (const p of polys) (p.v.every(onP) ? caps : rest).push(p);
  if (!caps.length) return null;
  const areaOf = (v) => { let a = 0; for (let i = 1; i + 1 < v.length; i++) a += orient2(v[0], v[i], v[i + 1]); return Math.abs(a) / 2; };
  const tagArea = new Map();
  let capArea = 0;
  for (const p of caps) { const a = areaOf(p.v); capArea += a; tagArea.set(p.tag, (tagArea.get(p.tag) || 0) + a); }
  let tag = null, best = -1;
  for (const [t, a] of tagArea) if (a > best) { best = a; tag = t; }
  // köşe kaynağı (xy ızgarası)
  const pts = [], grid = new Map();
  const vid = (q) => {
    const ix = Math.round(q[0] / tol), iy = Math.round(q[1] / tol);
    for (let dx = -1; dx <= 1; dx++) for (let dy = -1; dy <= 1; dy++) {
      const c = grid.get(`${ix + dx},${iy + dy}`);
      if (c) for (const k of c) if (Math.abs(pts[k][0] - q[0]) <= tol && Math.abs(pts[k][1] - q[1]) <= tol) return k;
    }
    pts.push(q);
    const key = `${ix},${iy}`;
    if (grid.has(key)) grid.get(key).push(pts.length - 1); else grid.set(key, [pts.length - 1]);
    return pts.length - 1;
  };
  // yan yüzün düzlemdeki a → b kenarı, kapakta b → a olarak dolaşılır
  const nextOf = new Map();
  for (const p of rest) {
    const v = p.v;
    for (let i = 0; i < v.length; i++) {
      const a = v[i], b = v[(i + 1) % v.length];
      if (!onP(a) || !onP(b)) continue;
      const ia = vid(a), ib = vid(b);
      if (ia === ib) continue;
      if (nextOf.has(ib)) return null;
      nextOf.set(ib, ia);
    }
  }
  const loops = [], seen = new Set();
  for (const s0 of nextOf.keys()) {
    if (seen.has(s0)) continue;
    const L = [];
    let c = s0;
    while (c !== undefined && !seen.has(c)) { seen.add(c); L.push(c); c = nextOf.get(c); }
    if (c !== s0 || L.length < 3) return null;
    loops.push(L);
  }
  if (!loops.length) return null;
  // 2B: üst kapak +z'den, alt kapak −z'den bakılarak (x aynalanır) — dış sınırlar saat yönü tersi, delikler saat yönü
  const q2 = (k) => [up ? pts[k][0] : -pts[k][0], pts[k][1]];
  const ring = (L) => L.map(q2);
  const outers = [], holes = [];
  for (const L of loops) { const a = area2(ring(L)); (a > 0 ? outers : holes).push({ L, a: Math.abs(a) }); }
  if (!outers.length) return null;
  const inside = (pt, R) => {
    let c = false;
    for (let i = 0, j = R.length - 1; i < R.length; j = i++) {
      const a = R[i], b = R[j];
      if ((a[1] > pt[1]) !== (b[1] > pt[1]) && pt[0] < ((b[0] - a[0]) * (pt[1] - a[1])) / (b[1] - a[1]) + a[0]) c = !c;
    }
    return c;
  };
  const groups = outers.map((o) => ({ o, hs: [] }));
  for (const hl of holes) {
    const R0 = ring(hl.L);
    // deliğin bir köşesi dış sınırın üstünde olabilir: kenar ortası denenir
    const pt = [(R0[0][0] + R0[1][0]) / 2, (R0[0][1] + R0[1][1]) / 2];
    let host = null;
    for (const g of groups) if (inside(pt, ring(g.o.L)) && (!host || g.o.a < host.o.a)) host = g;
    if (!host) return null;
    host.hs.push(hl);
  }
  const made = [];
  let sum = 0;
  for (const g of groups) {
    const Ls = [g.o.L, ...g.hs.map((x) => x.L)];
    const idx = [].concat(...Ls);
    for (const [i, j, k] of triangulateRings(Ls.map(ring))) {
      const v = [pts[idx[i]], pts[idx[j]], pts[idx[k]]];
      sum += areaOf(v);
      const pg = polygon(v, tag);
      if (pg) made.push(pg);
    }
  }
  if (Math.abs(sum - capArea) > 1e-6 * Math.max(capArea, 1e-300)) return null;
  return rest.concat(made);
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
  // Çok bölgeli yüzeyde (arayüz yüzleri "@if|…" etiketlidir) bir kenarda üç yüzün buluşması kusur değil kuraldır:
  // tolerans yalnızca açık kenar sayısına göre seçilir (yoksa hep en kaba tolerans denenir ve seçilebilirdi).
  const shared = opts.shared !== undefined ? !!opts.shared : polys.some((p) => typeof p.tag === 'string' && p.tag.startsWith('@if|'));
  const scoreOf = (m) => (shared ? m.nOpen : m.nOpen + m.nNonManifold);
  let best = null;
  for (const f of [1e-6, 1e-5, 1e-7, 3e-5, 1e-4]) {
    const m = meshOnce(polys, opts, bb, Math.max(1e-12, f * size));
    m.tol = f;
    if (!best || scoreOf(m) < scoreOf(best)) best = m;
    if (scoreOf(m) === 0) break;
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

  // 2) T-birleşim onarımı: eşi olmayan yönlü kenarların üzerindeki köşeleri kenara ekle. Üç yüzün buluştuğu
  // kenarlarda (çok bölgeli yüzeyde arayüz kenarı: boru kapağı + arayüz + kanal duvarı) uzun kenar yanlış eşle
  // "eşli" görünürken üçüncü yüz ortadan bölünmüş olabilir; bu yüzden eşli kenarlar da taranır, ama yalnızca eşi
  // olmayan kenarların köşeleri için (kapalı, tek bölgeli ağlarda hiçbir şey değişmez, maliyet artmaz).
  const N = pts.length + 1;
  for (let iter = 0; iter < 4; iter++) {
    const edges = new Map();
    for (const lp of loops) {
      const L = lp.L;
      for (let i = 0; i < L.length; i++) { const k = L[i] * N + L[(i + 1) % L.length]; edges.set(k, (edges.get(k) || 0) + 1); }
    }
    const un = [];
    const vset = new Set();
    const allE = [];
    const vall = new Set();
    for (const lp of loops) {
      const L = lp.L;
      for (let i = 0; i < L.length; i++) {
        const a = L[i], b = L[(i + 1) % L.length];
        allE.push([lp, i]);
        vall.add(a);
        if (!edges.has(b * N + a)) { un.push([lp, i]); vset.add(a); vset.add(b); }
      }
    }
    if (!un.length) break;
    const unKey = new Set(un.map(([lp, i]) => lp.L[i] * N + lp.L[(i + 1) % lp.L.length]));
    const index = (set) => {
      const vs = [...set].sort((p, q) => pts[p][0] - pts[q][0]);
      const xs = vs.map((k) => pts[k][0]);
      const lower = (x) => { let lo = 0, hi = xs.length; while (lo < hi) { const m = (lo + hi) >> 1; if (xs[m] < x) lo = m + 1; else hi = m; } return lo; };
      return { vs, xs, lower };
    };
    const SU = index(vset), SA = index(vall);
    const inserts = new Map();          // loop → [[i, [[t,k],…]], …]
    let changed = false;
    for (const [lp, i] of allE) {
      const a = lp.L[i], b = lp.L[(i + 1) % lp.L.length];
      // eşi olmayan kenar: bütün köşeler aday; eşli kenar: yalnızca eşi olmayan kenarların köşeleri aday
      const { vs, xs, lower } = unKey.has(a * N + b) ? SA : SU;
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
