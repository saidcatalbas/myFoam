// myFoam CAD taslağı (sketch): 2B varlıklar, düzlem çerçevesi, profil (kapalı döngü / delikli bölge) çıkarımı ve
// düzenleme işlemleri (köşe yuvarlama, pah, kırpma, ayna, ofset, taşıma/döndürme), nokta listesi ve ASCII DXF içe
// aktarma. DOM'dan bağımsızdır (node ile test edilir); düzenleyici (sketcher.js) ve özellikler (features.js) kullanır.
//
// Taslak düğümünün parametreleri (node.params):
//   plane: { type: 'XY'|'XZ'|'YZ', offset }  ya da  { type: 'custom', origin:[x,y,z], normal:[…], xdir:[…], offset, ref }
//   ents:  [{ id:'e1', type:'line', a:[x,y], b:[x,y] },
//           { id, type:'arc', c:[x,y], r, a0, a1 }          (derece; a0'dan a1'e saat yönü tersine)
//           { id, type:'circle', c:[x,y], r },
//           { id, type:'spline', pts:[[x,y]…], closed },    (noktalardan geçen merkezcil Catmull–Rom eğrisi)
//           { id, type:'point', p:[x,y] }]                  — her varlıkta cons: true → yardımcı (profile girmez)
//   eseq:  son varlık numarası;  tess: { mode:'n'|'tol', n: tam çember başına segment, tol: kiriş toleransı }
// Saklanan geometri tamdır; yay/daire/eğri ancak değerlendirmede (tess ayarıyla) çokgenleştirilir.

const RAD = Math.PI / 180;
export const TESS_DEFAULT = { mode: 'n', n: 64, tol: 0.001 };

export function mod360(a) { const m = a % 360; return m < 0 ? m + 360 : m; }
export function cosd(a) { const m = mod360(a); if (m === 0) return 1; if (m === 90 || m === 270) return 0; if (m === 180) return -1; return Math.cos(a * RAD); }
export function sind(a) { const m = mod360(a); if (m === 0 || m === 180) return 0; if (m === 90) return 1; if (m === 270) return -1; return Math.sin(a * RAD); }
export const pol = (c, r, a) => [c[0] + r * cosd(a), c[1] + r * sind(a)];
export const angOf = (c, p) => mod360(Math.atan2(p[1] - c[1], p[0] - c[0]) / RAD);
export const dist = (a, b) => Math.hypot(a[0] - b[0], a[1] - b[1]);
const sub = (a, b) => [a[0] - b[0], a[1] - b[1]];
const dot = (a, b) => a[0] * b[0] + a[1] * b[1];
const crs = (a, b) => a[0] * b[1] - a[1] * b[0];
const unit = (v) => { const l = Math.hypot(v[0], v[1]); return l > 0 ? [v[0] / l, v[1] / l] : [0, 0]; };
const lerp = (a, b, t) => [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t];
const orient = (a, b, c) => (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0]);
const clone = (o) => JSON.parse(JSON.stringify(o));
export const idNum = (id) => { const m = /(\d+)$/.exec(String(id)); return m ? Number(m[1]) : 0; };

export function newSketchParams(plane) {
  return { plane: plane || { type: 'XY', offset: 0 }, ents: [], eseq: 0, tess: { ...TESS_DEFAULT } };
}

// ---------------------------------------------------------------------------------------------------------------
// düzlem çerçevesi
// ---------------------------------------------------------------------------------------------------------------
const n3 = (v) => { const l = Math.hypot(v[0], v[1], v[2]); return l > 0 ? [v[0] / l, v[1] / l, v[2] / l] : null; };
const x3 = (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
const d3 = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];

/** Taslak düzlemi → { O, U, V, N } (U = taslak x, V = taslak y, N = U × V; sağ el). XZ'de N = −y, YZ'de N = +x. */
export function planeFrame(pl) {
  const p = pl || { type: 'XY' };
  const off = Number(p.offset) || 0;
  if (p.type === 'XZ') return { O: [0, off, 0], U: [1, 0, 0], V: [0, 0, 1], N: [0, -1, 0] };
  if (p.type === 'YZ') return { O: [off, 0, 0], U: [0, 1, 0], V: [0, 0, 1], N: [1, 0, 0] };
  if (p.type === 'custom') {
    const N = n3(p.normal || [0, 0, 1]) || [0, 0, 1];
    let x = p.xdir || [1, 0, 0];
    let U = n3([x[0] - d3(x, N) * N[0], x[1] - d3(x, N) * N[1], x[2] - d3(x, N) * N[2]]);
    if (!U || Math.abs(d3(x, N)) > 0.999 * Math.hypot(...x)) {
      x = Math.abs(N[0]) < 0.9 ? [1, 0, 0] : [0, 1, 0];
      U = n3([x[0] - d3(x, N) * N[0], x[1] - d3(x, N) * N[1], x[2] - d3(x, N) * N[2]]);
    }
    const V = x3(N, U);
    const o = p.origin || [0, 0, 0];
    return { O: [o[0] + off * N[0], o[1] + off * N[1], o[2] + off * N[2]], U, V, N };
  }
  return { O: [0, 0, off], U: [1, 0, 0], V: [0, 1, 0], N: [0, 0, 1] };
}

export function toWorld(F, x, y, z = 0) {
  return [F.O[0] + x * F.U[0] + y * F.V[0] + z * F.N[0], F.O[1] + x * F.U[1] + y * F.V[1] + z * F.N[1], F.O[2] + x * F.U[2] + y * F.V[2] + z * F.N[2]];
}

export function planeLabel(pl) {
  const p = pl || {};
  if (p.type === 'custom') return 'yüz düzlemi';
  return `${p.type || 'XY'}${Number(p.offset) ? ` (${p.type === 'XZ' ? 'y' : p.type === 'YZ' ? 'x' : 'z'} = ${+Number(p.offset).toPrecision(6)})` : ''}`;
}

// ---------------------------------------------------------------------------------------------------------------
// varlık geometrisi
// ---------------------------------------------------------------------------------------------------------------
export function sweepOf(e) { const s = mod360(e.a1 - e.a0); return s < 1e-12 ? 360 : s; }

/** Açık varlığın uç noktaları (kapalı/nokta → null) */
export function ends(e) {
  if (e.type === 'line') return [e.a, e.b];
  if (e.type === 'arc') return [pol(e.c, e.r, e.a0), pol(e.c, e.r, e.a1)];
  if (e.type === 'spline' && !e.closed && e.pts && e.pts.length >= 2) return [e.pts[0], e.pts[e.pts.length - 1]];
  return null;
}

export const isClosedEnt = (e) => e.type === 'circle' || (e.type === 'spline' && e.closed && e.pts && e.pts.length >= 3);

/** Tam çember başına (ya da kiriş toleransına göre) segment sayısı */
export function segCount(r, sweepDeg, tess) {
  const t = tess || TESS_DEFAULT;
  let n;
  if (t.mode === 'tol') {
    const tol = Math.max(1e-12, Number(t.tol) || TESS_DEFAULT.tol);
    const th = tol >= r ? Math.PI / 4 : Math.min(Math.PI / 4, 2 * Math.acos(1 - tol / r));
    n = Math.ceil((sweepDeg * RAD) / Math.max(th, 1e-4) - 1e-9);
  } else {
    n = Math.ceil((Math.max(3, Math.round(Number(t.n) || TESS_DEFAULT.n)) * sweepDeg) / 360 - 1e-9);
  }
  return Math.max(sweepDeg >= 359.999 ? 3 : 1, Math.min(n, 4096));
}

function crSpan(P0, P1, P2, P3, m) {
  const k = (a, b) => Math.max(Math.sqrt(dist(a, b)), 1e-12);
  const t0 = 0, t1 = k(P0, P1), t2 = t1 + k(P1, P2), t3 = t2 + k(P2, P3);
  const out = [];
  for (let i = 1; i < m; i++) {
    const u = t1 + ((t2 - t1) * i) / m;
    const A1 = lerp(P0, P1, (u - t0) / (t1 - t0)), A2 = lerp(P1, P2, (u - t1) / (t2 - t1)), A3 = lerp(P2, P3, (u - t2) / (t3 - t2));
    const B1 = lerp(A1, A2, (u - t0) / (t2 - t0)), B2 = lerp(A2, A3, (u - t1) / (t3 - t1));
    out.push(lerp(B1, B2, (u - t1) / (t2 - t1)));
  }
  return out;
}

function splinePts(pts, closed, tess) {
  const P = pts.map((q) => [Number(q[0]), Number(q[1])]);
  const n = P.length;
  if (n < 2) return P;
  const t = tess || TESS_DEFAULT;
  const get = (i) => {
    if (closed) return P[((i % n) + n) % n];
    if (i < 0) return [2 * P[0][0] - P[1][0], 2 * P[0][1] - P[1][1]];
    if (i >= n) return [2 * P[n - 1][0] - P[n - 2][0], 2 * P[n - 1][1] - P[n - 2][1]];
    return P[i];
  };
  const spans = closed ? n : n - 1;
  const out = [P[0]];
  for (let i = 0; i < spans; i++) {
    const p0 = get(i - 1), p1 = get(i), p2 = get(i + 1), p3 = get(i + 2);
    let m;
    if (n === 2 && !closed) m = 1;
    else if (t.mode === 'tol') {
      const mid = crSpan(p0, p1, p2, p3, 2)[0];
      const dev = dist(mid, lerp(p1, p2, 0.5));
      m = Math.max(1, Math.min(128, Math.ceil(1.3 * Math.sqrt(dev / Math.max(1e-12, Number(t.tol) || TESS_DEFAULT.tol)))));
    } else m = Math.max(2, Math.round((Number(t.n) || TESS_DEFAULT.n) / 8));
    for (const q of crSpan(p0, p1, p2, p3, m)) out.push(q);
    if (!closed || i < spans - 1) out.push(p2);
  }
  return out;
}

/** Varlığın çokgen hâli: açık varlıkta baştan sona (iki uç dahil), kapalı varlıkta tekrar etmeyen halka. */
export function tessEnt(e, tess) {
  if (e.type === 'line') return [e.a.slice(), e.b.slice()];
  if (e.type === 'arc') {
    const sw = sweepOf(e);
    const k = segCount(e.r, sw, tess);
    const out = [];
    for (let i = 0; i <= k; i++) out.push(i === k ? pol(e.c, e.r, e.a1) : pol(e.c, e.r, e.a0 + (sw * i) / k));
    return out;
  }
  if (e.type === 'circle') {
    const k = segCount(e.r, 360, tess);
    return Array.from({ length: k }, (_, i) => pol(e.c, e.r, (360 * i) / k));
  }
  if (e.type === 'spline') return splinePts(e.pts || [], !!e.closed && (e.pts || []).length >= 3, tess);
  if (e.type === 'point') return [e.p.slice()];
  return [];
}

export function entBBox(e) {
  let pts;
  if (e.type === 'arc' || e.type === 'circle') pts = [[e.c[0] - e.r, e.c[1] - e.r], [e.c[0] + e.r, e.c[1] + e.r]];
  else if (e.type === 'spline') pts = splinePts(e.pts || [], !!e.closed, { mode: 'n', n: 32 });
  else if (e.type === 'line') pts = [e.a, e.b];
  else if (e.type === 'point') pts = [e.p];
  else pts = [];
  const mn = [Infinity, Infinity], mx = [-Infinity, -Infinity];
  for (const q of pts) for (let k = 0; k < 2; k++) { mn[k] = Math.min(mn[k], q[k]); mx[k] = Math.max(mx[k], q[k]); }
  return [mn, mx];
}

export function sketchBBox(ents) {
  const mn = [Infinity, Infinity], mx = [-Infinity, -Infinity];
  for (const e of ents || []) {
    const b = entBBox(e);
    for (let k = 0; k < 2; k++) { mn[k] = Math.min(mn[k], b[0][k]); mx[k] = Math.max(mx[k], b[1][k]); }
  }
  return [mn, mx];
}

function sizeOfEnts(ents) {
  const [mn, mx] = sketchBBox(ents);
  const s = Math.max(mx[0] - mn[0], mx[1] - mn[1]);
  return isFinite(s) && s > 0 ? s : 1;
}

/** Uç noktaları birleştirme toleransı */
export function mergeTol(ents) { return Math.max(1e-12, 1e-6 * sizeOfEnts(ents)); }

// ---------------------------------------------------------------------------------------------------------------
// profil çıkarımı: kapalı döngüler, iç içe döngülerden delikli bölgeler (tek–çift kuralı), açık uç / dallanma /
// kesişme tespiti
// ---------------------------------------------------------------------------------------------------------------
function vertexIndex(tol) {
  const pts = [];
  const grid = new Map();
  const cs = tol * 4;
  const key = (ix, iy) => `${ix},${iy}`;
  return {
    pts,
    id(q) {
      const ix = Math.floor(q[0] / cs), iy = Math.floor(q[1] / cs);
      for (let dx = -1; dx <= 1; dx++) for (let dy = -1; dy <= 1; dy++) {
        const c = grid.get(key(ix + dx, iy + dy));
        if (!c) continue;
        for (const k of c) if (Math.abs(pts[k][0] - q[0]) <= tol && Math.abs(pts[k][1] - q[1]) <= tol) return k;
      }
      const k = pts.length;
      pts.push([q[0], q[1]]);
      const kk = key(ix, iy);
      if (grid.has(kk)) grid.get(kk).push(k); else grid.set(kk, [k]);
      return k;
    },
  };
}

function pip(pt, poly) {
  let inside = false;
  for (let i = 0, j = poly.length - 1; i < poly.length; j = i++) {
    const a = poly[i], b = poly[j];
    if ((a[1] > pt[1]) !== (b[1] > pt[1]) && pt[0] < ((b[0] - a[0]) * (pt[1] - a[1])) / (b[1] - a[1]) + a[0]) inside = !inside;
  }
  return inside;
}

export function loopArea(pts) {
  let a = 0;
  for (let i = 0; i < pts.length; i++) { const p = pts[i], q = pts[(i + 1) % pts.length]; a += p[0] * q[1] - q[0] * p[1]; }
  return a / 2;
}

/** Segment kesişimi (uçta değme dahil, tol: uzunluk toleransı) → nokta ya da null */
function segHit(a, b, c, d, tol) {
  const d1 = orient(c, d, a), d2 = orient(c, d, b), d3 = orient(a, b, c), d4 = orient(a, b, d);
  const lab = Math.max(dist(a, b), 1e-300), lcd = Math.max(dist(c, d), 1e-300);
  const e1 = tol * lcd, e2 = tol * lab;
  if (((d1 > e1 && d2 < -e1) || (d1 < -e1 && d2 > e1)) && ((d3 > e2 && d4 < -e2) || (d3 < -e2 && d4 > e2))) {
    const t = d1 / (d1 - d2);
    return lerp(a, b, t);
  }
  // (eşdoğrusallık çağıranda denetlendi) p, q–r segmentinin kutusunda mı?
  const on = (p, q, r, e) => p[0] >= Math.min(q[0], r[0]) - e && p[0] <= Math.max(q[0], r[0]) + e && p[1] >= Math.min(q[1], r[1]) - e && p[1] <= Math.max(q[1], r[1]) + e;
  if (Math.abs(d1) <= e1 && on(a, c, d, tol)) return a;
  if (Math.abs(d2) <= e1 && on(b, c, d, tol)) return b;
  if (Math.abs(d3) <= e2 && on(c, a, b, tol)) return c;
  if (Math.abs(d4) <= e2 && on(d, a, b, tol)) return d;
  return null;
}

/** Döngü kümesindeki kesişmeler: [{p, loops:[i,j]}] (aynı döngüde komşu segmentler hariç) */
function loopCrossings(loops, tol) {
  const segs = [];
  loops.forEach((L, li) => {
    const n = L.pts.length;
    for (let i = 0; i < n; i++) {
      const a = L.pts[i], b = L.pts[(i + 1) % n];
      segs.push({ li, i, n, a, b, x0: Math.min(a[0], b[0]), x1: Math.max(a[0], b[0]), y0: Math.min(a[1], b[1]), y1: Math.max(a[1], b[1]) });
    }
  });
  segs.sort((p, q) => p.x0 - q.x0);
  const out = [];
  const active = [];
  for (const s of segs) {
    for (let k = active.length - 1; k >= 0; k--) if (active[k].x1 < s.x0 - tol) active.splice(k, 1);
    for (const t of active) {
      if (t.y1 < s.y0 - tol || s.y1 < t.y0 - tol) continue;
      if (t.li === s.li) {
        const d = Math.abs(t.i - s.i);
        if (d === 1 || d === s.n - 1 || d === 0) continue;
      }
      const p = segHit(s.a, s.b, t.a, t.b, tol);
      if (p) { out.push({ p, loops: [s.li, t.li] }); if (out.length > 200) return out; }
    }
    active.push(s);
  }
  return out;
}

const AN = new Map();

/**
 * Taslak çözümlemesi (önbellekli; dönen nesne değiştirilmemelidir).
 * @returns {{ loops: {pts, keys, chain:{id,rev}[], ents:string[], area, bad}[], regions: {id, outer, holes, area, bad}[],
 *   openEnds: number[][], branches: number[][], crossings: number[][], tol: number }}
 */
export function analyze(params) {
  const k = JSON.stringify([(params && params.ents) || [], (params && params.tess) || null]);
  let r = AN.get(k);
  if (r) return r;
  r = analyzeRaw(params || {});
  AN.set(k, r);
  if (AN.size > 64) AN.delete(AN.keys().next().value);
  return r;
}

function analyzeRaw(params) {
  const all = params.ents || [];
  const tess = params.tess || TESS_DEFAULT;
  const tol = mergeTol(all);
  const ents = all.filter((e) => e && !e.cons && e.type !== 'point');
  const VI = vertexIndex(tol);
  const loops = [];
  const opens = [];
  const deg = [];
  const adj = [];
  for (const e of ents) {
    if (isClosedEnt(e)) {
      const pts = tessEnt(e, tess);
      if (pts.length >= 3) loops.push({ pts, keys: pts.map(() => e.id), chain: [{ id: e.id, rev: false }], ents: [e.id] });
      continue;
    }
    const en = ends(e);
    if (!en) continue;
    const v0 = VI.id(en[0]), v1 = VI.id(en[1]);
    if (v0 === v1) {
      if (e.type !== 'line') {
        const pts = tessEnt(e, tess);
        pts.pop();
        if (pts.length >= 3) loops.push({ pts, keys: pts.map(() => e.id), chain: [{ id: e.id, rev: false }], ents: [e.id] });
      }
      continue;
    }
    const k = opens.length;
    opens.push({ e, v0, v1 });
    for (const v of [v0, v1]) { deg[v] = (deg[v] || 0) + 1; (adj[v] || (adj[v] = [])).push(k); }
  }
  const openEnds = [], branches = [];
  VI.pts.forEach((p, v) => { if (deg[v] === 1) openEnds.push(p); else if (deg[v] > 2) branches.push(p); });
  const seen = new Uint8Array(opens.length);
  for (let i = 0; i < opens.length; i++) {
    if (seen[i]) continue;
    const o = opens[i];
    if (deg[o.v0] !== 2 || deg[o.v1] !== 2) continue;
    const chain = [];
    let cur = i, from = o.v0, ok = true;
    for (;;) {
      seen[cur] = 1;
      const oc = opens[cur];
      const rev = oc.v0 !== from;
      const to = rev ? oc.v0 : oc.v1;
      chain.push({ k: cur, rev, from, to });
      if (deg[to] !== 2) { ok = false; break; }
      const nx = adj[to][0] === cur ? adj[to][1] : adj[to][0];
      if (nx === i) break;
      if (seen[nx]) { ok = false; break; }
      from = to;
      cur = nx;
    }
    if (!ok) continue;
    const pts = [], keys = [];
    for (const c of chain) {
      const e = opens[c.k].e;
      const P = tessEnt(e, tess);
      if (c.rev) P.reverse();
      P[0] = VI.pts[c.from];
      P[P.length - 1] = VI.pts[c.to];
      for (let j = 0; j + 1 < P.length; j++) { pts.push(P[j]); keys.push(e.id); }
    }
    if (pts.length >= 3) loops.push({ pts, keys, chain: chain.map((c) => ({ id: opens[c.k].e.id, rev: c.rev })), ents: chain.map((c) => opens[c.k].e.id) });
  }
  // dejenere döngüler (alanı ~0) atılır
  const size = sizeOfEnts(all);
  const good = [];
  for (const L of loops) { L.area = loopArea(L.pts); if (Math.abs(L.area) > 1e-9 * size * size) good.push(L); }
  const X = loopCrossings(good, tol);
  const crossings = X.map((x) => x.p);
  for (const x of X) for (const li of x.loops) good[li].bad = true;
  for (const L of good) L.bad = !!L.bad;
  // iç içelik: döngünün bir noktasını içeren döngü sayısı (derinlik), en küçük içeren döngü (ebeveyn)
  const depth = good.map(() => 0), parent = good.map(() => -1);
  good.forEach((L, i) => {
    const tp = lerp(L.pts[0], L.pts[1], 0.5);
    let best = -1;
    good.forEach((M, j) => {
      if (i === j || !pip(tp, M.pts)) return;
      depth[i]++;
      if (best < 0 || Math.abs(M.area) < Math.abs(good[best].area)) best = j;
    });
    parent[i] = best;
  });
  const regions = [];
  good.forEach((L, i) => {
    if (depth[i] % 2) return;
    const holes = [];
    good.forEach((M, j) => { if (parent[j] === i && depth[j] === depth[i] + 1) holes.push(j); });
    const anchor = L.ents.slice().sort((a, b) => idNum(a) - idNum(b))[0];
    regions.push({ id: anchor, outer: i, holes, area: Math.abs(L.area) - holes.reduce((s, j) => s + Math.abs(good[j].area), 0), bad: L.bad || holes.some((j) => good[j].bad) });
  });
  return { loops: good, regions, openEnds, branches, crossings, tol };
}

/**
 * Süpürme yolu: yardımcı varlıklar varsa yalnızca onlar, yoksa noktalar dışındaki tüm varlıklar tek bir zincir
 * oluşturmalıdır (açık ya da kapalı). → { pts:[[x,y]…], closed, ids }
 */
export function pathChain(params) {
  const all = (params.ents || []).filter((e) => e.type !== 'point');
  const cons = all.filter((e) => e.cons);
  const ents = cons.length ? cons : all;
  const tess = params.tess || TESS_DEFAULT;
  if (!ents.length) throw new Error('Yol taslağı boş');
  if (ents.length === 1 && isClosedEnt(ents[0])) return { pts: tessEnt(ents[0], tess), closed: true, ids: [ents[0].id] };
  if (ents.some(isClosedEnt)) throw new Error('Yol taslağında tek bir zincir olmalı (kapalı daire/eğri başka varlıkla birlikte kullanılamaz)');
  const tol = mergeTol(params.ents || []);
  const VI = vertexIndex(tol);
  const items = ents.map((e) => { const en = ends(e); return { e, v0: VI.id(en[0]), v1: VI.id(en[1]) }; });
  const deg = [], adj = [];
  items.forEach((it, k) => { for (const v of [it.v0, it.v1]) { deg[v] = (deg[v] || 0) + 1; (adj[v] || (adj[v] = [])).push(k); } });
  if (deg.some((d) => d > 2)) throw new Error('Yol taslağında dallanma var: yol tek bir zincir olmalı');
  const endsV = [];
  deg.forEach((d, v) => { if (d === 1) endsV.push(v); });
  if (endsV.length !== 0 && endsV.length !== 2) throw new Error('Yol taslağında tek bir zincir olmalı');
  const closed = endsV.length === 0;
  let from = closed ? items[0].v0 : endsV[0];
  let cur = closed ? 0 : adj[from][0];
  const used = new Set();
  const pts = [];
  const ids = [];
  while (cur !== undefined && !used.has(cur)) {
    used.add(cur);
    const it = items[cur];
    const rev = it.v0 !== from;
    const P = tessEnt(it.e, tess);
    if (rev) P.reverse();
    P[0] = VI.pts[from];
    const to = rev ? it.v0 : it.v1;
    P[P.length - 1] = VI.pts[to];
    for (let j = pts.length ? 1 : 0; j < P.length; j++) pts.push(P[j]);
    ids.push(it.e.id);
    from = to;
    cur = (adj[to] || []).find((k) => !used.has(k));
  }
  if (used.size !== items.length) throw new Error('Yol taslağında birbirine bağlı olmayan parçalar var');
  if (closed) pts.pop();
  return { pts, closed, ids };
}

// ---------------------------------------------------------------------------------------------------------------
// kesişim, parametre, uzaklık
// ---------------------------------------------------------------------------------------------------------------
function onArcAng(e, a, eps = 1e-7) {
  if (e.type === 'circle') return true;
  const off = mod360(a - e.a0);
  const sw = sweepOf(e);
  return off <= sw + eps || off >= 360 - eps;
}

function lineCircle(a, b, c, r, segment = true) {
  const d = sub(b, a), f = sub(a, c);
  const A = dot(d, d), B = 2 * dot(f, d), C = dot(f, f) - r * r;
  if (!(A > 0)) return [];
  let disc = B * B - 4 * A * C;
  const scale = Math.max(B * B, Math.abs(4 * A * C), 1e-300);
  if (disc < -1e-12 * scale) return [];
  disc = Math.max(0, disc);
  const s = Math.sqrt(disc);
  const ts = disc <= 1e-14 * scale ? [-B / (2 * A)] : [(-B - s) / (2 * A), (-B + s) / (2 * A)];
  return ts.filter((t) => !segment || (t >= -1e-9 && t <= 1 + 1e-9)).map((t) => lerp(a, b, t));
}

function circleCircle(c1, r1, c2, r2) {
  const d = dist(c1, c2);
  if (!(d > 0) || d > r1 + r2 + 1e-12 * (r1 + r2) || d < Math.abs(r1 - r2) - 1e-12 * (r1 + r2)) return [];
  const a = (r1 * r1 - r2 * r2 + d * d) / (2 * d);
  const h2 = r1 * r1 - a * a;
  const h = h2 > 0 ? Math.sqrt(h2) : 0;
  const u = [(c2[0] - c1[0]) / d, (c2[1] - c1[1]) / d];
  const m = [c1[0] + a * u[0], c1[1] + a * u[1]];
  if (h <= 1e-12 * (r1 + r2)) return [m];
  return [[m[0] - h * u[1], m[1] + h * u[0]], [m[0] + h * u[1], m[1] - h * u[0]]];
}

function lineLine(a, b, c, d, segment = true) {
  const r = sub(b, a), s = sub(d, c);
  const den = crs(r, s);
  if (Math.abs(den) <= 1e-14 * Math.max(dot(r, r), dot(s, s))) return [];
  const t = crs(sub(c, a), s) / den, u = crs(sub(c, a), r) / den;
  if (segment && (t < -1e-9 || t > 1 + 1e-9 || u < -1e-9 || u > 1 + 1e-9)) return [];
  return [lerp(a, b, t)];
}

/** İki varlığın kesişim noktaları (eğriler çokgen hâliyle) */
export function intersectEnts(e1, e2, tess) {
  if (e1.type === 'point' || e2.type === 'point') return [];
  const circ = (e) => e.type === 'arc' || e.type === 'circle';
  if (e1.type === 'spline' || e2.type === 'spline') {
    const P = tessEnt(e1, tess), Q = tessEnt(e2, tess);
    if (isClosedEnt(e1)) P.push(P[0]);
    if (isClosedEnt(e2)) Q.push(Q[0]);
    const out = [];
    for (let i = 0; i + 1 < P.length; i++) for (let j = 0; j + 1 < Q.length; j++) {
      const p = lineLine(P[i], P[i + 1], Q[j], Q[j + 1]);
      if (p.length) out.push(p[0]);
    }
    return out;
  }
  if (e1.type === 'line' && e2.type === 'line') return lineLine(e1.a, e1.b, e2.a, e2.b);
  if (e1.type === 'line' && circ(e2)) return lineCircle(e1.a, e1.b, e2.c, e2.r).filter((p) => onArcAng(e2, angOf(e2.c, p)));
  if (circ(e1) && e2.type === 'line') return intersectEnts(e2, e1, tess);
  if (circ(e1) && circ(e2)) return circleCircle(e1.c, e1.r, e2.c, e2.r).filter((p) => onArcAng(e1, angOf(e1.c, p)) && onArcAng(e2, angOf(e2.c, p)));
  return [];
}

/** Tüm varlık çiftlerinin kesişim noktaları (yakalama için) */
export function allIntersections(ents, tess, limit = 4000) {
  const list = ents.filter((e) => e.type !== 'point').map((e) => ({ e, b: entBBox(e) }));
  const out = [];
  for (let i = 0; i < list.length; i++) {
    for (let j = i + 1; j < list.length; j++) {
      const A = list[i].b, B = list[j].b;
      if (A[0][0] > B[1][0] || B[0][0] > A[1][0] || A[0][1] > B[1][1] || B[0][1] > A[1][1]) continue;
      for (const p of intersectEnts(list[i].e, list[j].e, tess)) { out.push(p); if (out.length >= limit) return out; }
    }
  }
  return out;
}

/** Noktanın varlık üzerindeki parametresi: çizgi 0…1, yay a0'dan derece, daire açı (derece) */
export function paramOf(e, p) {
  if (e.type === 'line') { const d = sub(e.b, e.a); const l2 = dot(d, d) || 1; return dot(sub(p, e.a), d) / l2; }
  if (e.type === 'arc') return mod360(angOf(e.c, p) - e.a0);
  if (e.type === 'circle') return angOf(e.c, p);
  return 0;
}

export function pointAt(e, t) {
  if (e.type === 'line') return lerp(e.a, e.b, t);
  if (e.type === 'arc') return pol(e.c, e.r, e.a0 + t);
  if (e.type === 'circle') return pol(e.c, e.r, t);
  return null;
}

function segDist(p, a, b) {
  const d = sub(b, a), l2 = dot(d, d);
  const t = l2 > 0 ? Math.max(0, Math.min(1, dot(sub(p, a), d) / l2)) : 0;
  return dist(p, lerp(a, b, t));
}

/** Noktanın varlığa uzaklığı (seçim için) */
export function distToEnt(e, p, tess) {
  if (e.type === 'line') return segDist(p, e.a, e.b);
  if (e.type === 'circle') return Math.abs(dist(p, e.c) - e.r);
  if (e.type === 'arc') {
    if (onArcAng(e, angOf(e.c, p), 0)) return Math.abs(dist(p, e.c) - e.r);
    const [s, t] = ends(e);
    return Math.min(dist(p, s), dist(p, t));
  }
  if (e.type === 'point') return dist(p, e.p);
  if (e.type === 'spline') {
    const P = tessEnt(e, tess);
    if (isClosedEnt(e)) P.push(P[0]);
    let m = Infinity;
    for (let i = 0; i + 1 < P.length; i++) m = Math.min(m, segDist(p, P[i], P[i + 1]));
    return m;
  }
  return Infinity;
}

/** Varlığın tümüyle kutu içinde olup olmadığı / kutuyla kesişip kesişmediği */
export function entInBox(e, mn, mx, crossing, tess) {
  const pts = e.type === 'point' ? [e.p] : tessEnt(e, tess);
  const inside = (q) => q[0] >= mn[0] && q[0] <= mx[0] && q[1] >= mn[1] && q[1] <= mx[1];
  if (!crossing) return pts.every(inside);
  if (pts.some(inside)) return true;
  const box = [[mn[0], mn[1]], [mx[0], mn[1]], [mx[0], mx[1]], [mn[0], mx[1]]];
  const P = isClosedEnt(e) ? pts.concat([pts[0]]) : pts;
  for (let i = 0; i + 1 < P.length; i++) for (let k = 0; k < 4; k++) if (lineLine(P[i], P[i + 1], box[k], box[(k + 1) % 4]).length) return true;
  return false;
}

// ---------------------------------------------------------------------------------------------------------------
// oluşturma yardımcıları
// ---------------------------------------------------------------------------------------------------------------
export function entById(sk, id) { return (sk.ents || []).find((e) => e.id === id); }

export function addEnt(sk, e) {
  const used = new Set((sk.ents || []).map((x) => x.id));
  let n = sk.eseq || 0;
  do { n++; } while (used.has(`e${n}`));
  sk.eseq = n;
  const ent = { id: `e${n}`, ...e };
  if (ent.cons === false) delete ent.cons;
  sk.ents.push(ent);
  return ent;
}

export const mkLine = (a, b, cons) => ({ type: 'line', a: [a[0], a[1]], b: [b[0], b[1]], ...(cons ? { cons: true } : {}) });

/** Uç noktalardan ve süpürme açısından yay (S'den E'ye saat yönü tersine) */
export function arcFromEnds(S, E, sweepDeg) {
  const L = dist(S, E);
  if (!(L > 0) || !(sweepDeg > 0) || sweepDeg >= 360) return null;
  const half = sweepDeg / 2;
  const r = L / (2 * Math.sin(half * RAD));
  const h = (L / 2) / Math.tan(half * RAD);
  const d = [(E[0] - S[0]) / L, (E[1] - S[1]) / L];
  const c = [(S[0] + E[0]) / 2 - d[1] * h, (S[1] + E[1]) / 2 + d[0] * h];
  return { c, r, a0: angOf(c, S), a1: angOf(c, E) };
}

/** Üç noktalı yay: p1'den p2'ye, p3'ten geçen */
export function arc3(p1, p2, p3) {
  const ax = p1[0], ay = p1[1], bx = p2[0], by = p2[1], cx = p3[0], cy = p3[1];
  const d = 2 * (ax * (by - cy) + bx * (cy - ay) + cx * (ay - by));
  if (Math.abs(d) < 1e-14 * Math.max(1, dist(p1, p2) ** 2)) return null;
  const a2 = ax * ax + ay * ay, b2 = bx * bx + by * by, c2 = cx * cx + cy * cy;
  const c = [(a2 * (by - cy) + b2 * (cy - ay) + c2 * (ay - by)) / d, (a2 * (cx - bx) + b2 * (ax - cx) + c2 * (bx - ax)) / d];
  const r = dist(c, p1);
  const ccw = orient(p1, p3, p2) > 0;          // p1 → p3 → p2 saat yönü tersi mi?
  return ccw ? { c, r, a0: angOf(c, p1), a1: angOf(c, p2) } : { c, r, a0: angOf(c, p2), a1: angOf(c, p1) };
}

export function rectEnts(p1, p2) {
  const a = [Math.min(p1[0], p2[0]), Math.min(p1[1], p2[1])], b = [Math.max(p1[0], p2[0]), Math.max(p1[1], p2[1])];
  const c = [[a[0], a[1]], [b[0], a[1]], [b[0], b[1]], [a[0], b[1]]];
  return c.map((p, i) => mkLine(p, c[(i + 1) % 4]));
}

export function polygonEnts(c, v, n) {
  const k = Math.max(3, Math.min(64, Math.round(n)));
  const r = dist(c, v), a0 = angOf(c, v);
  const P = Array.from({ length: k }, (_, i) => pol(c, r, a0 + (360 * i) / k));
  return P.map((p, i) => mkLine(p, P[(i + 1) % k]));
}

/** Yuva / oluk (stadyum): p1–p2 merkez çizgisi, r yarıçaplı uç yaylar → [line1, arc2, line2, arc1] */
export function slotEnts(p1, p2, r) {
  const L = dist(p1, p2);
  if (!(r > 0) || !(L > 1e-12)) return [];
  const ang = angOf(p1, p2);
  const nx = -sind(ang), ny = cosd(ang);
  const a1 = [p1[0] - nx * r, p1[1] - ny * r], b1 = [p2[0] - nx * r, p2[1] - ny * r];
  const b2 = [p2[0] + nx * r, p2[1] + ny * r], a2 = [p1[0] + nx * r, p1[1] + ny * r];
  return [
    mkLine(a1, b1),
    { type: 'arc', c: [p2[0], p2[1]], r, a0: mod360(ang - 90), a1: mod360(ang + 90) },
    mkLine(b2, a2),
    { type: 'arc', c: [p1[0], p1[1]], r, a0: mod360(ang + 90), a1: mod360(ang - 90) },
  ];
}

/** Elips: merkez c, yarı eksenler rx / ry, dönüş açısı rotDeg → düzgün kapalı spline (12 nokta, radyal hata < %0.02) */
export function ellipseEnt(c, rx, ry, rotDeg = 0, n = 12) {
  const N = Math.max(8, Math.round(n || 12));
  const ca = cosd(rotDeg), sa = sind(rotDeg);
  const pts = Array.from({ length: N }, (_, i) => {
    const a = (360 * i) / N;
    const x = rx * cosd(a), y = ry * sind(a);
    return [c[0] + x * ca - y * sa, c[1] + x * sa + y * ca];
  });
  return { type: 'spline', pts, closed: true };
}

export function polylineEnts(pts, closed) {
  const P = [];
  for (const q of pts) { const l = P[P.length - 1]; if (!l || dist(l, q) > 0) P.push([Number(q[0]), Number(q[1])]); }
  while (closed && P.length > 2 && dist(P[0], P[P.length - 1]) === 0) P.pop();
  const out = [];
  for (let i = 0; i + 1 < P.length; i++) out.push(mkLine(P[i], P[i + 1]));
  if (closed && P.length > 2) out.push(mkLine(P[P.length - 1], P[0]));
  return out;
}

// ---------------------------------------------------------------------------------------------------------------
// nokta referansları (sürükleme / sayısal düzenleme: çakışık uçlar birlikte taşınır)
// ---------------------------------------------------------------------------------------------------------------
/** p'de (tol içinde) bulunan tüm tutamaklar: [{id, k}] — k: 'a','b' (çizgi), 's','e','c' (yay), 'c' (daire), 'p', ['pt', i] */
export function refsAt(sk, p, tol, { centres = true } = {}) {
  const out = [];
  for (const e of sk.ents) {
    for (const [k, q] of handlesOf(e, centres)) if (dist(q, p) <= tol) out.push({ id: e.id, k });
  }
  return out;
}

export function handlesOf(e, centres = true) {
  if (e.type === 'line') return [['a', e.a], ['b', e.b]];
  if (e.type === 'arc') { const [s, t] = ends(e); return centres ? [['s', s], ['e', t], ['c', e.c]] : [['s', s], ['e', t]]; }
  if (e.type === 'circle') return centres ? [['c', e.c]] : [];
  if (e.type === 'point') return [['p', e.p]];
  if (e.type === 'spline') return (e.pts || []).map((q, i) => [`pt${i}`, q]);
  return [];
}

export function getRef(sk, ref) {
  const e = entById(sk, ref.id);
  if (!e) return null;
  const h = handlesOf(e).find(([k]) => k === ref.k);
  return h ? h[1] : null;
}

/** Tutamağı P'ye taşı. Yay ucu: süpürme açısı korunur; yay merkezi: uçlar korunur (merkez kiriş ortaydikmesine izdüşer). */
export function setRef(sk, ref, P) {
  const e = entById(sk, ref.id);
  if (!e) return;
  const k = ref.k;
  if (e.type === 'line') { if (k === 'a') e.a = [P[0], P[1]]; else if (k === 'b') e.b = [P[0], P[1]]; return; }
  if (e.type === 'point') { e.p = [P[0], P[1]]; return; }
  if (e.type === 'circle') { if (k === 'c') e.c = [P[0], P[1]]; return; }
  if (e.type === 'spline') { const i = Number(String(k).slice(2)); if (e.pts[i]) e.pts[i] = [P[0], P[1]]; return; }
  if (e.type === 'arc') {
    const [S, E] = ends(e);
    if (k === 'c') {
      const M = lerp(S, E, 0.5), d = unit(sub(E, S));
      const nrm = [-d[1], d[0]];
      const h = dot(sub(P, M), nrm);
      const c = [M[0] + nrm[0] * h, M[1] + nrm[1] * h];
      const r = dist(c, S);
      if (r > 0) { e.c = c; e.r = r; e.a0 = angOf(c, S); e.a1 = angOf(c, E); }
      return;
    }
    const sw = sweepOf(e);
    const a = arcFromEnds(k === 's' ? P : S, k === 'e' ? P : E, sw);
    if (a) Object.assign(e, a);
  }
}

/** Çakışık tüm uçları birlikte taşı (bağlantı korunur) */
export function movePoint(sk, from, to, tol) {
  const refs = refsAt(sk, from, tol ?? mergeTol(sk.ents), { centres: false });
  for (const r of refs) setRef(sk, r, to);
  return refs.length;
}

// ---------------------------------------------------------------------------------------------------------------
// köşe yuvarlama, pah
// ---------------------------------------------------------------------------------------------------------------
/** p'ye en yakın, tam iki çizgi/yay ucunun buluştuğu köşe → { p, a:{id,end}, b:{id,end} } */
export function findCorner(sk, p, tol) {
  const mt = mergeTol(sk.ents);
  const refs = [];
  for (const e of sk.ents) {
    if (e.type !== 'line' && e.type !== 'arc') continue;
    const en = ends(e);
    refs.push({ id: e.id, end: 0, p: en[0] }, { id: e.id, end: 1, p: en[1] });
  }
  let best = null;
  const done = new Set();
  for (let i = 0; i < refs.length; i++) {
    if (done.has(i)) continue;
    const grp = [i];
    for (let j = i + 1; j < refs.length; j++) if (dist(refs[i].p, refs[j].p) <= mt) grp.push(j);
    grp.forEach((g) => done.add(g));
    if (grp.length !== 2 || refs[grp[0]].id === refs[grp[1]].id) continue;
    const d = dist(refs[i].p, p);
    if (d <= tol && (!best || d < best.d)) best = { d, p: refs[i].p, a: { id: refs[grp[0]].id, end: refs[grp[0]].end }, b: { id: refs[grp[1]].id, end: refs[grp[1]].end } };
  }
  return best;
}

function offCurves(e, r) {
  if (e.type === 'line') {
    const d = unit(sub(e.b, e.a)), n = [-d[1], d[0]];
    return [1, -1].map((s) => ({ t: 'L', a: [e.a[0] + s * r * n[0], e.a[1] + s * r * n[1]], b: [e.b[0] + s * r * n[0], e.b[1] + s * r * n[1]] }));
  }
  const out = [{ t: 'C', c: e.c, r: e.r + r }];
  if (e.r - r > 1e-12 * e.r) out.push({ t: 'C', c: e.c, r: e.r - r });
  return out;
}

function curveX(o1, o2) {
  if (o1.t === 'L' && o2.t === 'L') return lineLine(o1.a, o1.b, o2.a, o2.b, false);
  if (o1.t === 'L') return lineCircle(o1.a, o1.b, o2.c, o2.r, false);
  if (o2.t === 'L') return lineCircle(o2.a, o2.b, o1.c, o1.r, false);
  return circleCircle(o1.c, o1.r, o2.c, o2.r);
}

function footOn(e, C) {
  if (e.type === 'line') { const d = sub(e.b, e.a); return lerp(e.a, e.b, dot(sub(C, e.a), d) / dot(d, d)); }
  const u = unit(sub(C, e.c));
  return [e.c[0] + e.r * u[0], e.c[1] + e.r * u[1]];
}

/** T, varlığın 'end' ucundan (köşe) uzak ucuna doğru, uçların arasında mı? */
function inside(e, end, T) {
  if (e.type === 'line') {
    const t = paramOf(e, T);
    return t > 1e-9 && t < 1 - 1e-9;
  }
  const off = mod360(angOf(e.c, T) - e.a0);
  const sw = sweepOf(e);
  void end;
  return off > 1e-7 && off < sw - 1e-7;
}

function trimEndTo(e, end, T) {
  if (e.type === 'line') { if (end === 0) e.a = [T[0], T[1]]; else e.b = [T[0], T[1]]; return; }
  if (e.type === 'arc') { const a = angOf(e.c, T); if (end === 0) e.a0 = a; else e.a1 = a; }
}

function minorArc(C, r, T1, T2) {
  let a0 = angOf(C, T1), a1 = angOf(C, T2);
  if (mod360(a1 - a0) > 180) [a0, a1] = [a1, a0];
  return { type: 'arc', c: [C[0], C[1]], r, a0, a1 };
}

/** Köşeye r yarıçaplı teğet yay ekler, komşuları kırpar. → yeni yay */
export function fillet(sk, corner, r) {
  if (!(r > 0)) throw new Error('Yarıçap pozitif olmalı');
  const e1 = entById(sk, corner.a.id), e2 = entById(sk, corner.b.id);
  if (!e1 || !e2) throw new Error('Köşe bulunamadı');
  const V = corner.p;
  let best = null;
  for (const o1 of offCurves(e1, r)) {
    for (const o2 of offCurves(e2, r)) {
      for (const C of curveX(o1, o2)) {
        const T1 = footOn(e1, C), T2 = footOn(e2, C);
        if (Math.abs(dist(C, T1) - r) > 1e-7 * r || Math.abs(dist(C, T2) - r) > 1e-7 * r) continue;
        if (!inside(e1, corner.a.end, T1) || !inside(e2, corner.b.end, T2)) continue;
        if (dist(T1, T2) < 1e-12 * r) continue;
        const s = dist(T1, V) + dist(T2, V);
        if (!best || s < best.s) best = { C, T1, T2, s };
      }
    }
  }
  if (!best) throw new Error('Bu köşeye bu yarıçapta yuvarlama sığmıyor');
  trimEndTo(e1, corner.a.end, best.T1);
  trimEndTo(e2, corner.b.end, best.T2);
  return addEnt(sk, minorArc(best.C, r, best.T1, best.T2));
}

function pointAtDist(e, end, V, d) {
  if (e.type === 'line') {
    const far = end === 0 ? e.b : e.a;
    const L = dist(V, far);
    if (!(d < L - 1e-12 * L)) return null;
    return lerp(V, far, d / L);
  }
  let best = null;
  for (const X of circleCircle(V, d, e.c, e.r)) {
    if (!inside(e, end, X)) continue;
    const off = mod360(angOf(e.c, X) - e.a0);
    const along = end === 0 ? off : sweepOf(e) - off;
    if (!best || along < best.along) best = { X, along };
  }
  return best && best.X;
}

/** Köşeye d mesafeli pah (düz kesme) ekler. → yeni çizgi */
export function chamfer(sk, corner, d) {
  if (!(d > 0)) throw new Error('Pah mesafesi pozitif olmalı');
  const e1 = entById(sk, corner.a.id), e2 = entById(sk, corner.b.id);
  if (!e1 || !e2) throw new Error('Köşe bulunamadı');
  const X1 = pointAtDist(e1, corner.a.end, corner.p, d), X2 = pointAtDist(e2, corner.b.end, corner.p, d);
  if (!X1 || !X2) throw new Error('Pah mesafesi kenarlardan uzun');
  trimEndTo(e1, corner.a.end, X1);
  trimEndTo(e2, corner.b.end, X2);
  return addEnt(sk, mkLine(X1, X2));
}

// ---------------------------------------------------------------------------------------------------------------
// kırpma
// ---------------------------------------------------------------------------------------------------------------
/** p'ye en yakın parçayı (varlığın diğer varlıklarla kesişimleri arasındaki) siler. → 'deleted' | 'trimmed' | 'split' */
export function trim(sk, id, p) {
  const e = entById(sk, id);
  if (!e || e.type === 'point') return null;
  if (e.type === 'spline') throw new Error('Eğri (spline) kırpılamaz; silebilir ya da noktalarını düzenleyebilirsiniz');
  const pts = [];
  for (const o of sk.ents) if (o !== e && o.type !== 'point') for (const X of intersectEnts(e, o, sk.tess)) pts.push(X);
  if (e.type === 'circle') {
    const as = [...new Set(pts.map((X) => Math.round(angOf(e.c, X) * 1e9) / 1e9))].sort((a, b) => a - b);
    if (as.length < 2) { sk.ents = sk.ents.filter((x) => x !== e); return 'deleted'; }
    const aq = angOf(e.c, p);
    let lo = null, hi = null;
    for (const a of as) { if (a < aq) lo = a; if (a > aq && hi === null) hi = a; }
    if (lo === null) lo = as[as.length - 1];
    if (hi === null) hi = as[0];
    const c = e.c, r = e.r;
    for (const k of Object.keys(e)) if (!['id', 'cons'].includes(k)) delete e[k];
    Object.assign(e, { type: 'arc', c, r, a0: hi, a1: lo });
    return 'trimmed';
  }
  const end = e.type === 'line' ? 1 : sweepOf(e);
  const eps = e.type === 'line' ? 1e-9 : 1e-7;
  const ts = pts.map((X) => paramOf(e, X)).map((t) => (e.type === 'arc' && t > end + eps ? (t > 360 - eps ? 0 : t) : t));
  let tq = paramOf(e, p);
  if (e.type === 'arc' && tq > end) tq = tq - end < 360 - tq ? end : 0;      // yayın dışına tıklandı: yakın uca
  tq = Math.max(0, Math.min(end, tq));
  let lo = 0, hi = end;
  for (const t of ts) { if (t < tq - eps && t > lo) lo = t; if (t > tq + eps && t < hi) hi = t; }
  if (lo <= eps && hi >= end - eps) { sk.ents = sk.ents.filter((x) => x !== e); return 'deleted'; }
  const orig = clone(e);
  const setSpan = (x, s0, s1) => {
    if (x.type === 'line') { x.a = pointAt(orig, s0); x.b = pointAt(orig, s1); } else { x.a0 = orig.a0 + s0; x.a1 = orig.a0 + s1; }
  };
  if (lo <= eps) { setSpan(e, hi, end); return 'trimmed'; }
  if (hi >= end - eps) { setSpan(e, 0, lo); return 'trimmed'; }
  setSpan(e, 0, lo);
  const { id: _i, ...rest } = orig;
  void _i;
  const n = addEnt(sk, rest);
  setSpan(n, hi, end);
  return 'split';
}

// ---------------------------------------------------------------------------------------------------------------
// ayna, dönüşüm, ofset
// ---------------------------------------------------------------------------------------------------------------
function mapEnt(e, f, angF, reflect) {
  const o = clone(e);
  if (o.type === 'line') { o.a = f(o.a); o.b = f(o.b); }
  else if (o.type === 'point') o.p = f(o.p);
  else if (o.type === 'circle') o.c = f(o.c);
  else if (o.type === 'spline') o.pts = o.pts.map(f);
  else if (o.type === 'arc') {
    o.c = f(o.c);
    if (reflect) { const a0 = mod360(angF(e.a1)), a1 = mod360(angF(e.a0)); o.a0 = a0; o.a1 = a1; }
    else { o.a0 = mod360(angF(e.a0)); o.a1 = mod360(angF(e.a1)); }
  }
  return o;
}

/** ids varlıklarını axisId çizgisine göre aynala (keep: asılları koru). → yeni/değişen kimlikler */
export function mirror(sk, ids, axisId, keep = true) {
  const ax = entById(sk, axisId);
  if (!ax || ax.type !== 'line') throw new Error('Ayna ekseni bir çizgi olmalı');
  const A = ax.a, u = unit(sub(ax.b, ax.a));
  if (!(u[0] || u[1])) throw new Error('Ayna çizgisinin uzunluğu sıfır');
  const phi = Math.atan2(u[1], u[0]) / RAD;
  const f = (p) => { const v = sub(p, A); const t = dot(v, u); return [A[0] + 2 * t * u[0] - v[0], A[1] + 2 * t * u[1] - v[1]]; };
  const out = [];
  for (const id of ids) {
    if (id === axisId) continue;
    const e = entById(sk, id);
    if (!e) continue;
    const m = mapEnt(e, f, (a) => 2 * phi - a, true);
    if (keep) { const { id: _x, ...rest } = m; void _x; out.push(addEnt(sk, rest).id); } else { Object.assign(e, m); out.push(e.id); }
  }
  return out;
}

/** Öteleme (dx, dy) ve/veya (cx, cy) çevresinde döndürme (derece). copy → kopyalar eklenir. → kimlikler */
export function transformEnts(sk, ids, { dx = 0, dy = 0, rot = 0, cx = 0, cy = 0 } = {}, copy = false) {
  const c = cosd(rot), s = sind(rot);
  const f = (p) => { const x = p[0] - cx, y = p[1] - cy; return [cx + c * x - s * y + dx, cy + s * x + c * y + dy]; };
  const out = [];
  for (const id of ids) {
    const e = entById(sk, id);
    if (!e) continue;
    const m = mapEnt(e, f, (a) => a + rot, false);
    if (copy) { const { id: _x, ...rest } = m; void _x; out.push(addEnt(sk, rest).id); } else { Object.assign(e, m); out.push(e.id); }
  }
  return out;
}

function travOf(e, rev) {
  if (e.type === 'line') return rev ? { k: 'L', S: e.b, E: e.a, cons: e.cons } : { k: 'L', S: e.a, E: e.b, cons: e.cons };
  if (e.type === 'arc') { const [s, t] = ends(e); return { k: 'A', c: e.c, r: e.r, ccw: !rev, S: rev ? t : s, E: rev ? s : t }; }
  if (e.type === 'spline') { const P = e.pts.map((q) => q.slice()); if (rev) P.reverse(); return { k: 'S', pts: P, S: P[0], E: P[P.length - 1] }; }
  return null;
}

function offsetTrav(t, dR, tess) {
  if (t.k === 'L') {
    const d = unit(sub(t.E, t.S)), n = [d[1], -d[0]];
    return { k: 'L', S: [t.S[0] + dR * n[0], t.S[1] + dR * n[1]], E: [t.E[0] + dR * n[0], t.E[1] + dR * n[1]], dir: d };
  }
  if (t.k === 'A') {
    const r = t.r + (t.ccw ? dR : -dR);
    if (!(r > 1e-9 * t.r)) throw new Error('Ofset bir yayın yarıçapını sıfırlıyor: mesafeyi küçültün');
    const u0 = unit(sub(t.S, t.c)), u1 = unit(sub(t.E, t.c));
    return { k: 'A', c: t.c, r, ccw: t.ccw, S: [t.c[0] + r * u0[0], t.c[1] + r * u0[1]], E: [t.c[0] + r * u1[0], t.c[1] + r * u1[1]] };
  }
  // eğri: kontrol noktaları yerel normal boyunca kaydırılır (yaklaşık)
  const P = t.pts, n = P.length;
  const smp = splinePts(P, false, tess || TESS_DEFAULT);
  const out = P.map((q, i) => {
    let j = 0, bd = Infinity;
    smp.forEach((s, k) => { const d = dist(s, q); if (d < bd) { bd = d; j = k; } });
    const a = smp[Math.max(0, j - 1)], b = smp[Math.min(smp.length - 1, j + 1)];
    const d = unit(sub(b, a)), nn = [d[1], -d[0]];
    void i; void n;
    return [q[0] + dR * nn[0], q[1] + dR * nn[1]];
  });
  return { k: 'S', pts: out, S: out[0], E: out[out.length - 1] };
}

function fullX(a, b) {
  const L = (t) => ({ t: 'L', a: t.S, b: t.E });
  const C = (t) => ({ t: 'C', c: t.c, r: t.r });
  const ca = a.k === 'A' ? C(a) : L(a), cb = b.k === 'A' ? C(b) : L(b);
  if (a.k === 'S' || b.k === 'S') return [];
  return curveX(ca, cb);
}

/** entId'nin ait olduğu kapalı döngünün d mesafeli ofsetini ekler (d > 0 dışa, d < 0 içe). → yeni kimlikler */
export function offsetLoop(sk, entId, d) {
  if (!d) throw new Error('Ofset mesafesi sıfır olamaz');
  const an = analyze(sk);
  const L = an.loops.find((l) => l.ents.includes(entId));
  if (!L) throw new Error('Seçilen varlık kapalı bir döngüye ait değil (yardımcı olmayan, kapalı bir profil seçin)');
  if (L.chain.length === 1) {
    const e = entById(sk, L.chain[0].id);
    if (e.type === 'circle') {
      if (!(e.r + d > 0)) throw new Error('Ofset dairenin yarıçapını sıfırlıyor');
      return [addEnt(sk, { type: 'circle', c: e.c.slice(), r: e.r + d }).id];
    }
    if (e.type === 'spline') {
      const s = loopArea(splinePts(e.pts, true, sk.tess)) > 0 ? 1 : -1;
      const P = e.pts.concat([e.pts[0]]);
      const o = offsetTrav({ k: 'S', pts: P }, s * d, sk.tess);
      o.pts.pop();
      return [addEnt(sk, { type: 'spline', pts: o.pts, closed: true }).id];
    }
    if (e.type === 'arc') throw new Error('Tek yaydan oluşan döngü ofsetlenemez');
  }
  const s = L.area > 0 ? 1 : -1;          // saat yönü tersi döngüde dış = yolun sağı
  const tr = L.chain.map((c) => travOf(entById(sk, c.id), c.rev));
  const off = tr.map((t) => offsetTrav(t, s * d, sk.tess));
  const n = off.length;
  const mt = mergeTol(sk.ents);
  const connectors = [];
  for (let i = 0; i < n; i++) {
    const a = off[i], b = off[(i + 1) % n];
    if (dist(a.E, b.S) <= mt * 10) { const m = lerp(a.E, b.S, 0.5); a.E = m; b.S = m; continue; }
    const mid = lerp(a.E, b.S, 0.5);
    const X = fullX(a, b);
    if (!X.length) { connectors.push(mkLine(a.E, b.S)); continue; }
    let best = X[0];
    for (const p of X) if (dist(p, mid) < dist(best, mid)) best = p;
    a.E = best; b.S = best;
  }
  const made = [];
  for (let i = 0; i < n; i++) {
    const o = off[i], t = tr[i];
    if (o.k === 'L') {
      if (dot(sub(o.E, o.S), sub(t.E, t.S)) <= 0) throw new Error('Ofset mesafesi bu döngü için çok büyük');
      made.push(mkLine(o.S, o.E));
    } else if (o.k === 'A') {
      made.push(o.ccw ? { type: 'arc', c: o.c.slice(), r: o.r, a0: angOf(o.c, o.S), a1: angOf(o.c, o.E) } : { type: 'arc', c: o.c.slice(), r: o.r, a0: angOf(o.c, o.E), a1: angOf(o.c, o.S) });
    } else {
      const P = o.pts.slice();
      P[0] = o.S; P[P.length - 1] = o.E;
      made.push({ type: 'spline', pts: P });
    }
  }
  return made.concat(connectors).map((e) => addEnt(sk, e).id);
}

// ---------------------------------------------------------------------------------------------------------------
// içe aktarma: ASCII DXF (LINE, ARC, CIRCLE, LWPOLYLINE, POLYLINE/VERTEX, SPLINE uydurma noktaları)
// ---------------------------------------------------------------------------------------------------------------
function bulgeSeg(P1, P2, b) {
  if (!b || Math.abs(b) < 1e-12) return mkLine(P1, P2);
  const sw = (4 * Math.atan(Math.abs(b))) / RAD;
  const a = b > 0 ? arcFromEnds(P1, P2, sw) : arcFromEnds(P2, P1, sw);
  return a ? { type: 'arc', ...a } : mkLine(P1, P2);
}

/** DXF metni → varlıklar (kimliksiz). scale: birim çarpanı (mm → m için 0.001). */
export function parseDXF(text, scale = 1) {
  const lines = String(text || '').split(/\r?\n/);
  const pairs = [];
  for (let i = 0; i + 1 < lines.length; i += 2) pairs.push([parseInt(lines[i].trim(), 10), lines[i + 1].trim()]);
  let i = 0;
  while (i < pairs.length && !(pairs[i][0] === 2 && pairs[i][1] === 'ENTITIES')) i++;
  if (i >= pairs.length) i = 0;
  const groups = [];
  let cur = null;
  for (; i < pairs.length; i++) {
    const [c, v] = pairs[i];
    if (c === 0) {
      if (cur) groups.push(cur);
      if (v === 'ENDSEC' || v === 'EOF') { cur = null; if (v === 'ENDSEC') break; continue; }
      cur = { type: v, codes: [] };
    } else if (cur) cur.codes.push([c, v]);
  }
  if (cur) groups.push(cur);
  const S = (x) => Number(x) * scale;
  const out = [];
  let poly = null;
  const flushPoly = () => {
    if (!poly) return;
    const V = poly.verts;
    for (let k = 0; k + 1 < V.length; k++) out.push(bulgeSeg(V[k].p, V[k + 1].p, V[k].b));
    if (poly.closed && V.length > 2) out.push(bulgeSeg(V[V.length - 1].p, V[0].p, V[V.length - 1].b));
    poly = null;
  };
  for (const g of groups) {
    const get = (c, d = 0) => { const x = g.codes.find((q) => q[0] === c); return x ? Number(x[1]) : d; };
    const mir = get(230, 1) < 0;               // OCS z = −1 → x aynalı
    const fx = (x) => (mir ? -x : x);
    if (g.type === 'VERTEX' && poly) { poly.verts.push({ p: [S(fx(get(10))), S(get(20))], b: (mir ? -1 : 1) * get(42) }); continue; }
    if (g.type === 'SEQEND') { flushPoly(); continue; }
    if (poly) flushPoly();
    if (g.type === 'LINE') out.push(mkLine([S(get(10)), S(get(20))], [S(get(11)), S(get(21))]));
    else if (g.type === 'CIRCLE') out.push({ type: 'circle', c: [S(fx(get(10))), S(get(20))], r: S(get(40)) });
    else if (g.type === 'ARC') {
      let a0 = get(50), a1 = get(51);
      if (mir) [a0, a1] = [180 - a1, 180 - a0];
      out.push({ type: 'arc', c: [S(fx(get(10))), S(get(20))], r: S(get(40)), a0: mod360(a0), a1: mod360(a1) });
    } else if (g.type === 'LWPOLYLINE') {
      const V = [];
      for (const [c, v] of g.codes) {
        if (c === 10) V.push({ p: [S(fx(Number(v))), 0], b: 0 });
        else if (c === 20 && V.length) V[V.length - 1].p[1] = S(Number(v));
        else if (c === 42 && V.length) V[V.length - 1].b = (mir ? -1 : 1) * Number(v);
      }
      poly = { verts: V, closed: (get(70) & 1) === 1 };
      flushPoly();
    } else if (g.type === 'POLYLINE') {
      poly = { verts: [], closed: (get(70) & 1) === 1 };
    } else if (g.type === 'SPLINE') {
      const fit = [], ctl = [];
      for (const [c, v] of g.codes) {
        if (c === 11) fit.push([S(Number(v)), 0]); else if (c === 21 && fit.length) fit[fit.length - 1][1] = S(Number(v));
        else if (c === 10) ctl.push([S(Number(v)), 0]); else if (c === 20 && ctl.length) ctl[ctl.length - 1][1] = S(Number(v));
      }
      const P = fit.length >= 2 ? fit : ctl;
      if (P.length >= 2) out.push({ type: 'spline', pts: P, closed: (get(70) & 1) === 1 && P.length >= 3 });
    }
  }
  flushPoly();
  return out.filter((e) => e.type !== 'line' || dist(e.a, e.b) > 0);
}

/** Taslağın 3B eğrileri (görüntüleme): [{ pts: [[x,y,z]…], closed, cons, id }] */
export function sketchCurves(params) {
  const F = planeFrame(params.plane);
  const tess = params.tess || TESS_DEFAULT;
  const out = [];
  for (const e of params.ents || []) {
    if (e.type === 'point') { out.push({ id: e.id, pts: [toWorld(F, e.p[0], e.p[1])], point: true, cons: !!e.cons }); continue; }
    const P = tessEnt(e, tess);
    if (P.length < 2) continue;
    out.push({ id: e.id, pts: P.map((q) => toWorld(F, q[0], q[1])), closed: isClosedEnt(e), cons: !!e.cons });
  }
  return out;
}
