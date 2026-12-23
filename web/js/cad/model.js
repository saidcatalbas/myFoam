// myFoam CAD modeli: parametrik özellik ağacı (primitifler, profil çekme/döndürme, içe aktarma, boolean, dizi)
// ve önbellekli değerlendirme. DOM'dan bağımsızdır (node ile test edilir).
import {
  polygon, union, subtract, intersect, transform, trs, translation, scaling, axisRotation, mul, retag,
  triangulate2d, area2, selfIntersects, toMesh, toSTL, bounds, planeOf, interiorPoint, pointInSolid, outside, insideOrOn, lumps, rebuildCaps,
} from './kernel.js';
import { buildFeature, sketchRefs, featureFaceKeys, isSketchFeature, SKETCH_FEATURES } from './features.js';
import { newSketchParams, polylineEnts, addEnt, mkLine, planeFrame, toWorld } from './sketch.js';
import { applyFillet } from './fillet.js';
import { applyShell } from './shell.js';
import { SHAPE_KINDS, shapePolys } from './shapes.js';

export const KINDS = {
  box: { label: 'Kutu', icon: 'box', faces: ['xmin', 'xmax', 'ymin', 'ymax', 'zmin', 'zmax'] },
  cylinder: { label: 'Silindir', icon: 'cylinder', faces: ['bottom', 'top', 'side'] },
  cone: { label: 'Koni', icon: 'cone', faces: ['bottom', 'top', 'side'] },
  sphere: { label: 'Küre', icon: 'sphere', faces: ['surface'] },
  torus: { label: 'Simit (torus)', icon: 'torus', faces: ['surface'] },
  tube: { label: 'Boru', icon: 'tube', faces: ['bottom', 'top', 'outer', 'inner'] },
  wedge: { label: 'Kama', icon: 'wedge', faces: ['bottom', 'back', 'slope', 'left', 'right'] },
  bend: { label: 'Dirsek', icon: 'tube', faces: ['inlet', 'outlet', 'wall'] },
  naca: { label: 'NACA kanat profili', icon: 'airfoil', faces: ['surface', 'tips'] },
  pipe: { label: 'Düz boru (akış hacmi)', icon: 'pipe', faces: ['inlet', 'outlet', 'wall'] },
  tee: { label: 'T / Y-bağlantı (akış hacmi)', icon: 'tee', faces: ['inlet', 'outlet', 'branch', 'wall'] },
  venturi: { label: 'Venturi / lüle', icon: 'venturi', faces: ['inlet', 'outlet', 'wall'] },
  heatsink: { label: 'Kanatçıklı soğutucu', icon: 'heatsink', faces: ['base', 'fins'] },
  transition: { label: 'Geçiş / difüzör (akış hacmi)', icon: 'transition', faces: ['inlet', 'outlet', 'wall'] },
  manifold: { label: 'Kollektör / dağıtıcı', icon: 'manifold', faces: ['inlet', 'outlet', 'branches', 'wall'] },
  coil: { label: 'Helisel boru (serpantin)', icon: 'coil', faces: ['inlet', 'outlet', 'wall'] },
  extrude: { label: 'Profil çekme', icon: 'extrude', faces: null },
  revolve: { label: 'Döndürme (nokta listesi)', icon: 'revolve', faces: null },
  import: { label: 'STL içe aktarma', icon: 'upload', faces: null },
  boolean: { label: 'Boolean', icon: 'union', faces: [] },
  pattern: { label: 'Dizi', icon: 'pattern', faces: [] },
  fillet: { label: 'Radyus / Pah', icon: 'skFillet', faces: null },
  shell: { label: 'Kabuk (et kalınlığı)', icon: 'shell', faces: ['wall'] },
  mirror: { label: 'Ayna (simetri)', icon: 'mirror', faces: [] },
  partition: { label: 'Bölme (bölgeler)', icon: 'layers', faces: [] },
  sketch: { label: 'Taslak', icon: 'sketch', faces: [] },
  sk_extrude: { label: 'Çekme (taslaktan)', icon: 'extrude', faces: null },
  sk_revolve: { label: 'Döndürme (taslaktan)', icon: 'revolve', faces: null },
  sweep: { label: 'Süpürme', icon: 'sweep', faces: null },
  loft: { label: 'Loft (kesitler arası geçiş)', icon: 'loft', faces: null },
};

export const OPS = { union: 'Birleştir (∪)', subtract: 'Çıkar (−)', intersect: 'Kesiştir (∩)' };

export const FACE_LABELS = {
  xmin: 'x min', xmax: 'x maks', ymin: 'y min', ymax: 'y maks', zmin: 'z min (alt)', zmax: 'z maks (üst)',
  bottom: 'alt kapak', top: 'üst kapak', side: 'yan yüzey', surface: 'yüzey', outer: 'dış yüzey', inner: 'iç yüzey',
  back: 'arka', slope: 'eğik yüz', left: 'sol', right: 'sağ', inlet: 'giriş ucu', outlet: 'çıkış ucu', wall: 'duvar',
  capA: 'başlangıç kapağı', capB: 'bitiş kapağı', start: 'başlangıç kapağı', end: 'bitiş kapağı',
  tips: 'uçlar', branch: 'dal ucu', branches: 'dal uçları', base: 'taban', fins: 'kanatçıklar',
};

export const DEFAULTS = {
  box: { size: [1, 1, 1] },
  cylinder: { r: 0.25, h: 1, n: 48 },
  cone: { r1: 0.3, r2: 0.1, h: 0.6, n: 48 },
  sphere: { r: 0.5, n: 48 },
  torus: { R: 0.5, r: 0.15, n: 48, m: 24 },
  tube: { ro: 0.25, ri: 0.2, h: 1, n: 48 },
  wedge: { size: [1, 0.5, 0.5] },
  bend: { R: 0.15, r: 0.05, angle: 90, n: 48, m: 24, Lin: 0.5, Lout: 0.5 },
  naca: { code: '0012', c: 1, span: 0.5, aoa: 0, te: 0, n: 60 },
  pipe: { D: 0.1, L: 1, n: 48 },
  tee: { D: 0.1, L: 1, d: 0.05, Lb: 0.4, angle: 90, pos: 0.5, branch: 'inlet', n: 48 },
  venturi: { D1: 0.1, d: 0.05, D2: 0.1, L1: 0.2, Lc: 0.135, Lt: 0.05, Ld: 0.19, L2: 0.3, n: 48 },
  heatsink: { W: 0.1, Lx: 0.1, tb: 0.005, nf: 8, tf: 0.002, hf: 0.03 },
  transition: { inShape: 'circle', outShape: 'rect', D1: 0.1, W1: 0.1, H1: 0.1, D2: 0.2, W2: 0.2, H2: 0.15, L: 0.3, Lin: 0.1, Lout: 0.1, dy: 0, dz: 0, n: 48 },
  manifold: { D: 0.1, L: 0.8, d: 0.04, Lb: 0.2, nb: 4, endCap: true, branch: 'outlet', n: 32 },
  coil: { Rc: 0.15, D: 0.03, pitch: 0.06, turns: 3, Lin: 0.1, Lout: 0.1, n: 24, nt: 24 },
  extrude: { pts: [[0, 0], [1, 0], [1, 0.5], [0.5, 0.8], [0, 0.5]], h: 0.3 },
  revolve: { pts: [[0, 0], [0.4, 0], [0.4, 0.2], [0.15, 0.5], [0.15, 1], [0, 1]], n: 48, angle: 360 },
  sketch: newSketchParams(),
  sk_extrude: { sketch: null, regionSel: null, dir: 'normal', d: 0.5, d2: 0.25, draft: 0 },
  sk_revolve: { sketch: null, regionSel: null, axis: 'y', angle: 360, n: 48 },
  sweep: { profile: null, path: null, regionSel: null, align: false },
  loft: { sections: [], smooth: false },
  // kenar: { id: 'r<k>', a, b } = buluşan iki yüzün kaynak etiketi (a: seçimde alanı büyük olan; yüzey adı ondan gelir)
  fillet: { mode: 'round', r: 0.05, seg: 8, edges: [], eseq: 0 },
  shell: { t: 0.01, dir: 'inward', openFaces: [] },
  mirror: { plane: 'XZ', offset: 0, keepOriginal: true },
};

export { SKETCH_FEATURES, isSketchFeature, sketchRefs };
export const isSketch = (n) => !!n && n.kind === 'sketch';
/** Bölme düğümü: çocukları örtüşmeyen ayrı gövdelere (bölgelere) ayırır; tek katı üretmez. */
export const isPartition = (n) => !!n && n.kind === 'partition';
/** Radyus / pah düğümü: tek çocuk gövdenin seçili kenarlarını yuvarlatır ya da pahlar. */
export const isFillet = (n) => !!n && n.kind === 'fillet';
/** Kabuk düğümü: tek çocuk gövdeyi tek tip et kalınlığıyla oyar ya da dıştan sarar. */
export const isShell = (n) => !!n && n.kind === 'shell';
/** Ayna düğümü: tek çocuk gövdeyi seçili düzleme göre aynalar (isteğe bağlı aslıyla birleştirir). */
export const isMirror = (n) => !!n && n.kind === 'mirror';
export const REGION_KINDS = { fluid: 'akışkan', solid: 'katı' };

/** OpenFOAM kelimesi (yama/bölge adı) */
export function word(s) {
  let w = String(s || '').trim().replace(/[^A-Za-z0-9_]+/g, '_').replace(/^_+|_+$/g, '');
  if (!w) w = 'region';
  if (/^[0-9]/.test(w)) w = 'r' + w;
  return w;
}

// ---------------------------------------------------------------------------
// primitives (yerel koordinatlar; tag = yüz anahtarı)
// ---------------------------------------------------------------------------
const P = (v, tag, out) => { const p = polygon(v, tag); if (p) out.push(p); };
const ring = (r, z, n) => Array.from({ length: n }, (_, i) => {
  const a = (2 * Math.PI * i) / n;
  return [r * Math.cos(a), r * Math.sin(a), z];
});

export function prim(kind, p) {
  if (SHAPE_KINDS.includes(kind)) return shapePolys(kind, p);
  const out = [];
  if (kind === 'box') {
    const [x, y, z] = p.size.map((s) => Math.abs(s) / 2);
    const c = (i) => [i & 1 ? x : -x, i & 2 ? y : -y, i & 4 ? z : -z];
    for (const [ids, tag] of [[[0, 4, 6, 2], 'xmin'], [[1, 3, 7, 5], 'xmax'], [[0, 1, 5, 4], 'ymin'], [[2, 6, 7, 3], 'ymax'],
      [[0, 2, 3, 1], 'zmin'], [[4, 5, 7, 6], 'zmax']]) P(ids.map(c), tag, out);
  } else if (kind === 'cylinder' || kind === 'cone') {
    const n = Math.max(3, Math.round(p.n || 32));
    const r1 = kind === 'cylinder' ? Math.abs(p.r) : Math.abs(p.r1), r2 = kind === 'cylinder' ? Math.abs(p.r) : Math.abs(p.r2);
    const h = Math.abs(p.h) / 2;
    const b = ring(r1, -h, n), t = ring(r2, h, n);
    if (r1 > 0) P(b.slice().reverse(), 'bottom', out);
    if (r2 > 0) P(t, 'top', out);
    for (let i = 0; i < n; i++) {
      const j = (i + 1) % n;
      if (r1 > 0 && r2 > 0) P([b[i], b[j], t[j], t[i]], 'side', out);
      else if (r1 > 0) P([b[i], b[j], [0, 0, h]], 'side', out);
      else if (r2 > 0) P([[0, 0, -h], t[j], t[i]], 'side', out);
    }
  } else if (kind === 'sphere') {
    const n = Math.max(6, Math.round(p.n || 32));
    const m = Math.max(3, Math.round(n / 2));
    const r = Math.abs(p.r);
    const pt = (i, j) => {
      if (j === 0) return [0, 0, r];
      if (j === m) return [0, 0, -r];
      const th = (Math.PI * j) / m, ph = (2 * Math.PI * (i % n)) / n;
      return [r * Math.sin(th) * Math.cos(ph), r * Math.sin(th) * Math.sin(ph), r * Math.cos(th)];
    };
    for (let i = 0; i < n; i++) {
      for (let j = 0; j < m; j++) {
        if (j === 0) P([pt(i, 0), pt(i, 1), pt(i + 1, 1)], 'surface', out);
        else if (j === m - 1) P([pt(i, j), pt(i, m), pt(i + 1, j)], 'surface', out);
        else P([pt(i, j), pt(i, j + 1), pt(i + 1, j + 1), pt(i + 1, j)], 'surface', out);
      }
    }
  } else if (kind === 'torus') {
    const n = Math.max(6, Math.round(p.n || 32)), m = Math.max(3, Math.round(p.m || 16));
    const R = Math.abs(p.R), r = Math.min(Math.abs(p.r), R * 0.999);
    const pt = (i, j) => {
      const u = (2 * Math.PI * (i % n)) / n, v = (2 * Math.PI * (j % m)) / m;
      return [(R + r * Math.cos(v)) * Math.cos(u), (R + r * Math.cos(v)) * Math.sin(u), r * Math.sin(v)];
    };
    for (let i = 0; i < n; i++) for (let j = 0; j < m; j++) P([pt(i, j), pt(i + 1, j), pt(i + 1, j + 1), pt(i, j + 1)], 'surface', out);
  } else if (kind === 'tube') {
    const n = Math.max(3, Math.round(p.n || 32));
    const ro = Math.abs(p.ro), ri = Math.min(Math.abs(p.ri), ro * 0.999), h = Math.abs(p.h) / 2;
    const bo = ring(ro, -h, n), to = ring(ro, h, n), bi = ring(ri, -h, n), ti = ring(ri, h, n);
    for (let i = 0; i < n; i++) {
      const j = (i + 1) % n;
      P([bo[i], bo[j], to[j], to[i]], 'outer', out);
      P([bi[j], bi[i], ti[i], ti[j]], 'inner', out);
      P([to[i], to[j], ti[j], ti[i]], 'top', out);
      P([bo[j], bo[i], bi[i], bi[j]], 'bottom', out);
    }
  } else if (kind === 'wedge') {
    // dik üçgen kesitli prizma: x boyunca uzunluk, y yükseklik, z genişlik (merkezli); eğik yüz +x+y tarafında
    const [lx, ly, lz] = p.size.map((s) => Math.abs(s) / 2);
    const a = [-lx, -ly], b = [lx, -ly], c = [-lx, ly];
    const z0 = -lz, z1 = lz;
    P([[a[0], a[1], z0], [c[0], c[1], z0], [b[0], b[1], z0]], 'left', out);
    P([[a[0], a[1], z1], [b[0], b[1], z1], [c[0], c[1], z1]], 'right', out);
    P([[a[0], a[1], z0], [b[0], b[1], z0], [b[0], b[1], z1], [a[0], a[1], z1]], 'bottom', out);
    P([[b[0], b[1], z0], [c[0], c[1], z0], [c[0], c[1], z1], [b[0], b[1], z1]], 'slope', out);
    P([[c[0], c[1], z0], [a[0], a[1], z0], [a[0], a[1], z1], [c[0], c[1], z1]], 'back', out);
  } else if (kind === 'bend') {
    // boru dirseği: r yarıçaplı daire kesit, z ekseni etrafında R yarıçaplı yay boyunca süpürülür.
    // Giriş ucu (R,0,0) merkezli, y=0 düzleminde; akış +y yönünde. Uç halkaları aynı n'li silindirle birebir örtüşür.
    const n = Math.max(3, Math.round(p.n || 32)), m = Math.max(1, Math.round(p.m || 16));
    const R = Math.abs(p.R), r = Math.min(Math.abs(p.r), R * 0.999);
    const deg = Math.abs(Number(p.angle ?? 90));
    if (!(deg > 0 && deg < 360)) throw new Error('Dirsek açısı 0° ile 360° arasında olmalı (tam halka için Simit kullanın)');
    const ang = (deg * Math.PI) / 180;
    const pt = (i, j) => {
      const v = (2 * Math.PI * (i % n)) / n, u = (ang * j) / m;
      return [(R + r * Math.cos(v)) * Math.cos(u), (R + r * Math.cos(v)) * Math.sin(u), r * Math.sin(v)];
    };
    for (let j = 0; j < m; j++) for (let i = 0; i < n; i++) P([pt(i, j), pt(i, j + 1), pt(i + 1, j + 1), pt(i + 1, j)], 'wall', out);
    // isteğe bağlı düz bölümler: giriş halkasından −y'ye Lin, çıkış halkasından teğet yönde Lout (aynı n ve faz, CSG yok)
    const Lin = Math.max(0, Number(p.Lin) || 0), Lout = Math.max(0, Number(p.Lout) || 0);
    let inRing = (i) => pt(i, 0), outRing = (i) => pt(i, m);
    if (Lin > 0) {
      const q = (i) => { const a = pt(i, 0); return [a[0], a[1] - Lin, a[2]]; };
      for (let i = 0; i < n; i++) P([q(i), pt(i, 0), pt(i + 1, 0), q(i + 1)], 'wall', out);
      inRing = q;
    }
    if (Lout > 0) {
      const tx = -Math.sin(ang) * Lout, ty = Math.cos(ang) * Lout;
      const q = (i) => { const a = pt(i, m); return [a[0] + tx, a[1] + ty, a[2]]; };
      for (let i = 0; i < n; i++) P([pt(i, m), q(i), q(i + 1), pt(i + 1, m)], 'wall', out);
      outRing = q;
    }
    P(Array.from({ length: n }, (_, i) => inRing(i)), 'inlet', out);
    P(Array.from({ length: n }, (_, i) => outRing(n - 1 - i)), 'outlet', out);
  } else if (kind === 'extrude') {
    let pts = cleanProfile(p.pts);
    if (pts.length < 3) throw new Error('Profil en az 3 nokta olmalı');
    if (selfIntersects(pts)) throw new Error('Profil kendini kesiyor');
    const rev = area2(pts) < 0, np = pts.length;
    if (rev) pts = pts.slice().reverse();
    // kenar k (ters çevrilmiş listede) = özgün listedeki kenar (np-2-k) mod np
    const sideKey = (k) => `side${(rev ? (((np - 2 - k) % np) + np) % np : k) + 1}`;
    const h = p.h;
    const z0 = Math.min(0, h), z1 = Math.max(0, h);
    for (const [i, j, k] of triangulate2d(pts)) {
      P([[pts[i][0], pts[i][1], z1], [pts[j][0], pts[j][1], z1], [pts[k][0], pts[k][1], z1]], 'top', out);
      P([[pts[k][0], pts[k][1], z0], [pts[j][0], pts[j][1], z0], [pts[i][0], pts[i][1], z0]], 'bottom', out);
    }
    for (let k = 0; k < pts.length; k++) {
      const a = pts[k], b = pts[(k + 1) % pts.length];
      P([[a[0], a[1], z0], [b[0], b[1], z0], [b[0], b[1], z1], [a[0], a[1], z1]], sideKey(k), out);
    }
  } else if (kind === 'revolve') {
    let pts = cleanProfile(p.pts).map((q) => [Math.max(0, q[0]), q[1]]);
    if (pts.length < 3) throw new Error('Profil en az 3 nokta olmalı');
    if (selfIntersects(pts)) throw new Error('Profil kendini kesiyor');
    const n = Math.max(3, Math.round(p.n || 32));
    const full = !(Number(p.angle) > 0 && Number(p.angle) < 360);
    const ang = full ? 2 * Math.PI : (Number(p.angle) * Math.PI) / 180;
    const nseg = full ? n : Math.max(1, Math.round((n * Number(p.angle)) / 360));
    const keys = pts.map((_, k) => `seg${k + 1}`);
    if (area2(pts) < 0) { pts = pts.slice().reverse(); keys.reverse(); keys.push(keys.shift()); }
    const q = (pt, i) => {
      if (pt[0] === 0) return [0, 0, pt[1]];
      const a = full ? (2 * Math.PI * (i % n)) / n : (ang * i) / nseg;
      return [pt[0] * Math.cos(a), pt[0] * Math.sin(a), pt[1]];
    };
    for (let k = 0; k < pts.length; k++) {
      const a = pts[k], b = pts[(k + 1) % pts.length];
      if (a[0] === 0 && b[0] === 0) continue;
      for (let i = 0; i < nseg; i++) {
        const v = [q(a, i), q(a, i + 1), q(b, i + 1), q(b, i)];
        const vv = v.filter((x, s) => x !== v[(s + 1) % 4] && !(x[0] === v[(s + 1) % 4][0] && x[1] === v[(s + 1) % 4][1] && x[2] === v[(s + 1) % 4][2]));
        if (vv.length >= 3) P(vv, keys[k], out);
      }
    }
    if (!full) {
      // kapaklar: profilin başlangıç ve bitiş açısındaki kopyaları (dışa bakacak şekilde yönlendirilir)
      const tris = triangulate2d(pts);
      for (const [cap, idx, want] of [['capA', 0, [0, -1, 0]], ['capB', nseg, [-Math.sin(ang), Math.cos(ang), 0]]]) {
        for (const [i, j, k] of tris) {
          let v = [q(pts[i], idx), q(pts[j], idx), q(pts[k], idx)];
          const pl = planeOf(v);
          if (pl && dot3(pl.n, want) < 0) v = v.reverse();
          P(v, cap, out);
        }
      }
    }
  } else {
    throw new Error(`bilinmeyen primitif ${kind}`);
  }
  return out;
}

const dot3 = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];

/**
 * Hazır CFD şekillerinin yüz adları (düğüm oluşturulurken regions'a yazılır): akış hacimlerinde inlet / outlet / wall
 * (T-bağlantının dal ucu inlet2 ya da outlet2), kanat profilinde airfoil, soğutucuda base / heatsink. Diğer türlerde boş.
 */
export function presetRegions(kind, p = {}) {
  if (kind === 'naca') return { surface: 'airfoil', tips: 'airfoil' };
  if (kind === 'pipe' || kind === 'venturi' || kind === 'bend' || kind === 'transition' || kind === 'coil') return { inlet: 'inlet', outlet: 'outlet', wall: 'wall' };
  if (kind === 'tee') return { inlet: 'inlet', outlet: 'outlet', branch: p.branch === 'outlet' ? 'outlet2' : 'inlet2', wall: 'wall' };
  if (kind === 'manifold') return { inlet: 'inlet', outlet: 'outlet', branches: p.branch === 'inlet' ? 'inlets' : 'outlets', wall: 'wall' };
  if (kind === 'heatsink') return { base: 'base', fins: 'heatsink' };
  return {};
}

function cleanProfile(raw) {
  const pts = (raw || []).map((q) => [Number(q[0]), Number(q[1])]).filter((q) => isFinite(q[0]) && isFinite(q[1]));
  const out = [];
  for (const q of pts) {
    const l = out[out.length - 1];
    if (!l || l[0] !== q[0] || l[1] !== q[1]) out.push(q);
  }
  while (out.length > 1 && out[0][0] === out[out.length - 1][0] && out[0][1] === out[out.length - 1][1]) out.pop();
  return out;
}

/** "(x y) (x y) …" ya da satır başına "x y" → [[x,y],…] */
export function parsePoints(text) {
  const nums = String(text || '').match(/-?\d*\.?\d+(?:e[-+]?\d+)?/gi) || [];
  const out = [];
  for (let i = 0; i + 1 < nums.length; i += 2) out.push([Number(nums[i]), Number(nums[i + 1])]);
  return out;
}

export function formatPoints(pts) { return (pts || []).map((q) => `(${q[0]} ${q[1]})`).join(' '); }

/** Profil düğümlerinin yüz anahtarları (kenar başına). */
export function facesOf(node, importInfo, model) {
  const k = KINDS[node.kind];
  if (k && k.faces) return k.faces;
  if (node.kind === 'extrude') return ['bottom', 'top', ...cleanProfile(node.params.pts).map((_, i) => `side${i + 1}`)];
  if (node.kind === 'revolve') {
    const a = Number(node.params.angle);
    return [...cleanProfile(node.params.pts).map((_, i) => `seg${i + 1}`), ...(a > 0 && a < 360 ? ['capA', 'capB'] : [])];
  }
  if (node.kind === 'import') return (importInfo && importInfo.regions) || [];
  if (isSketchFeature(node)) return model ? featureFaceKeys(model, node) : [];
  if (node.kind === 'fillet') return ((node.params || {}).edges || []).map((e) => e.id);
  return [];
}

// ---------------------------------------------------------------------------
// model
// ---------------------------------------------------------------------------
export function newModel(name = 'model') {
  return { version: 1, name, nodes: [], seq: 0 };
}

export function newNode(model, kind, extra = {}) {
  model.seq = (model.seq || 0) + 1;
  const id = `n${model.seq}`;
  const base = KINDS[kind] ? KINDS[kind].label : kind;
  const used = new Set(model.nodes.map((n) => n.name));
  const stem = word({ box: 'kutu', cylinder: 'silindir', cone: 'koni', sphere: 'kure', torus: 'simit', tube: 'boru', wedge: 'kama',
    extrude: 'profil', revolve: 'donel', bend: 'dirsek', naca: 'naca', pipe: 'boruhacmi', tee: 'tbaglanti', venturi: 'venturi', heatsink: 'sogutucu',
    transition: 'gecis', manifold: 'kollektor', coil: 'serpantin',
    import: 'stl', boolean: 'govde', pattern: 'dizi', partition: 'bolme', fillet: 'radyus', shell: 'kabuk', mirror: 'ayna',
    sketch: 'taslak', sk_extrude: 'cekme', sk_revolve: 'donme', sweep: 'supurme', loft: 'loft' }[kind] || base);
  let i = 1;
  while (used.has(`${stem}${i}`)) i++;
  const node = {
    id, kind, name: `${stem}${i}`, params: JSON.parse(JSON.stringify(DEFAULTS[kind] || {})),
    tf: { t: [0, 0, 0], r: [0, 0, 0], s: [1, 1, 1] }, split: false, regions: {}, hidden: false, ...extra,
  };
  if (kind === 'import') node.split = true;
  if (kind === 'sketch') delete node.split;
  if (kind === 'partition') { delete node.split; delete node.regions; node.parts = node.parts || {}; }
  model.nodes.push(node);
  return node;
}

export function byId(model, id) { return model.nodes.find((n) => n.id === id); }

/** children referans eden düğüm (boolean / dizi) */
export function parentOf(model, id) {
  return model.nodes.find((n) => (n.children || []).includes(id));
}

/** Üst düzey gövdeler (taslaklar gövde değildir, burada yer almaz) */
export function topLevel(model) {
  const used = new Set();
  for (const n of model.nodes) for (const c of n.children || []) used.add(c);
  return model.nodes.filter((n) => !used.has(n.id) && n.kind !== 'sketch');
}

/** Modeldeki taslaklar */
export function sketches(model) { return model.nodes.filter((n) => n.kind === 'sketch'); }

/** Taslağı kullanan özellik düğümleri */
export function sketchUsers(model, sketchId) { return model.nodes.filter((n) => sketchRefs(n).includes(sketchId)); }

/**
 * Silinecek düğümler içinde, silinmeyecek bir özelliğin kullandığı taslak var mı?
 * @returns {{sketch, users}[]} engeller (boşsa silinebilir)
 */
export function deleteBlockers(model, ids) {
  const del = new Set();
  for (const id of ids) { del.add(id); for (const d of descendants(model, id)) del.add(d); }
  const out = [];
  for (const id of del) {
    const n = byId(model, id);
    if (!n || n.kind !== 'sketch') continue;
    const users = sketchUsers(model, id).filter((u) => !del.has(u.id));
    if (users.length) out.push({ sketch: n, users });
  }
  return out;
}

export function descendants(model, id, acc = new Set()) {
  const n = byId(model, id);
  for (const c of (n && n.children) || []) { acc.add(c); descendants(model, c, acc); }
  return acc;
}

/** Düğümü ve (başka yerde kullanılmayan) alt düğümlerini sil */
export function removeNode(model, id) {
  const del = descendants(model, id);
  del.add(id);
  for (const n of model.nodes) if (n.children) n.children = n.children.filter((c) => !del.has(c));
  model.nodes = model.nodes.filter((n) => !del.has(n.id));
  // içi boşalan boolean/diziler de silinir
  for (const n of [...model.nodes]) {
    if (['boolean', 'pattern', 'partition', 'fillet', 'shell', 'mirror'].includes(n.kind) && (!n.children || !n.children.length)) removeNode(model, n.id);
  }
}

/** Boolean / dizi / bölme düğümünü çöz: işlenenler yeniden üst düzeye çıkar */
export function dissolve(model, id) {
  const n = byId(model, id);
  if (!n || !n.children) return;
  const parent = parentOf(model, id);
  if (parent) parent.children.splice(parent.children.indexOf(id), 1, ...n.children);
  model.nodes = model.nodes.filter((x) => x.id !== id);
}

/**
 * Düğümü alt ağacıyla birlikte kopyala (taslaklar paylaşılır, kopyalanmaz). Kopya, kaynağın ebeveynine kaynağın
 * hemen ardına eklenir; bölme düğümünde bölge ayarları (parts) yeni çocuk kimliklerine taşınır. → yeni düğüm kimliği
 */
export function cloneSubtree(model, id) {
  const idMap = {};                       // eski düğüm kimliği → kopyası (bütün alt ağaç)
  const fillets = [];
  const shells = [];
  const rec = (sid) => {
    const src = byId(model, sid);
    const cp = newNode(model, src.kind);
    const newId = cp.id;
    idMap[sid] = newId;
    Object.assign(cp, JSON.parse(JSON.stringify(src)), { id: newId, name: word(src.name + '_k') });
    if (src.children) {
      cp.children = src.children.map((c) => rec(c));
      if (src.parts) {
        cp.parts = {};
        for (const [k, v] of Object.entries(src.parts)) if (idMap[k]) cp.parts[idMap[k]] = JSON.parse(JSON.stringify(v));
      }
    }
    if (cp.kind === 'fillet') fillets.push(cp);
    if (cp.kind === 'shell') shells.push(cp);
    return newId;
  };
  const nid = rec(id);
  // radyus kenarları ve kabuk açık yüzleri alt ağaçtaki yüzlere başvurur: kopyanın yüzlerine taşı
  const remap = (tag) => { const { id: tid, key } = parseTag(tag); return tid && idMap[tid] ? srcTag(idMap[tid], key) : tag; };
  for (const f of fillets) for (const e of (f.params && f.params.edges) || []) { e.a = remap(e.a); e.b = remap(e.b); }
  for (const sh of shells) if (sh.params && Array.isArray(sh.params.openFaces)) sh.params.openFaces = sh.params.openFaces.map(remap);
  // tek çocuklu düğümler (dizi, radyus, kabuk, ayna) yalnız ilk çocuğu işler: kopya onların içine değil yanına gider
  let at = id, par = parentOf(model, id);
  while (par && (par.kind === 'pattern' || par.kind === 'fillet' || par.kind === 'shell' || par.kind === 'mirror')) { at = par.id; par = parentOf(model, par.id); }
  if (par && par.id !== nid) par.children.splice(par.children.indexOf(at) + 1, 0, nid);
  return nid;
}

/** Adlandırma grubu: profil/döndürme gövdelerinde yan yüzler ('@sides') ve kapaklar ('@caps'); '@all' hepsi. */
export function groupOf(node, key) {
  if (node.kind === 'extrude') return /^side\d+$/.test(key) ? '@sides' : '@caps';
  if (node.kind === 'revolve') return /^seg\d+$/.test(key) ? '@sides' : '@caps';
  if (isSketchFeature(node)) return ['top', 'bottom', 'start', 'end'].includes(key) ? '@caps' : '@sides';
  return null;
}

export const GROUP_LABELS = { '@sides': 'Tüm yan yüzler (grup)', '@caps': 'Kapaklar (grup)', '@all': 'Hepsi (aksi belirtilmedikçe)' };

export function regionName(node, key) {
  const rg = node.regions || {};
  const g = groupOf(node, key);
  const over = rg[key] || (g && rg[g]) || rg['@all'];
  if (over && String(over).trim()) return word(over);
  if (node.kind === 'import') return node.split ? word(key) : word(node.name);
  return node.split ? word(`${node.name}_${key}`) : word(node.name);
}

// ---------------------------------------------------------------------------
// kaynak yüz etiketleri: çokgenler "düğümId|yüzAnahtarı" taşır; yama adı ancak dışa aktarırken / gösterirken
// çözülür. Böylece 3B'de tıklanan üçgenin hangi gövdenin hangi yüzü olduğu bilinir ve yeniden adlandırma
// boolean hesabını yeniden yaptırmaz.
// ---------------------------------------------------------------------------
export function srcTag(id, key) { return `${id}|${key}`; }
/** Bölge arayüzü yüzlerinin sözde düğüm kimliği: etiket "@if|<arayüz yama adı>" (bkz. regionSurface) */
export const IFACE = '@if';
export const isInterfaceTag = (tag) => String(tag).startsWith(IFACE + '|');

export function parseTag(tag) {
  const s = String(tag);
  const i = s.indexOf('|');
  return i < 0 ? { id: null, key: s } : { id: s.slice(0, i), key: s.slice(i + 1) };
}

/** Kaynak yüzün yama adı */
export function tagName(model, tag) { return nameOfTag(model, tag, new Set()); }

function nameOfTag(model, tag, seen) {
  const { id, key } = parseTag(tag);
  const n = id && byId(model, id);
  if (n && n.kind === 'fillet') return filletName(model, n, key, seen);
  return n ? regionName(n, key) : word(key);
}

const IO_NAME = /inlet|outlet|giris|cikis/i;

/**
 * Radyus / pah yüzeyinin yama adı: verilmişse kendi adı; verilmemişse kenarın a yüzünün adı (genelde duvar), o
 * giriş/çıkış adlıysa ve b değilse b'nin adı. Böylece kenar yuvarlayınca yeni bir yama doğmaz.
 */
function filletName(model, n, key, seen = new Set()) {
  const rg = n.regions || {};
  const over = rg[key] || rg['@all'];
  if (over && String(over).trim()) return word(over);
  const e = ((n.params || {}).edges || []).find((x) => x.id === key);
  if (!e || seen.has(n.id)) return word(n.name);
  seen.add(n.id);
  const na = nameOfTag(model, e.a, seen), nb = nameOfTag(model, e.b, seen);
  seen.delete(n.id);
  return IO_NAME.test(na) && !IO_NAME.test(nb) ? nb : na;
}

/** Radyus / pah yüzeyinin adı verilmezse alacağı (devralınan) ad */
export function filletDefaultName(model, n, key) {
  const { [key]: _own, '@all': _all, ...rest } = n.regions || {};
  void _own; void _all;
  return filletName(model, { ...n, regions: rest }, key);
}

/** "kutu1 · x min" gibi okunur yüz etiketi */
export function faceLabel(model, tag) {
  const { id, key } = parseTag(tag);
  if (id === IFACE) return `arayüz · ${key}`;
  const n = id && byId(model, id);
  if (n && n.kind === 'fillet') return `${n.name} · ${(n.params || {}).mode === 'chamfer' ? 'pah' : 'radyus'} ${key}`;
  if (n && n.kind === 'shell') return `${n.name} · ${(n.params || {}).dir === 'outward' ? 'dış kabuk' : 'iç kabuk'}`;
  return `${n ? n.name : '?'} · ${FACE_LABELS[key] || key}`;
}

/** Kaynak yüze ad ver (boş ad → varsayılana dön) */
export function setFaceName(model, tag, name) {
  const { id, key } = parseTag(tag);
  const n = id && byId(model, id);
  if (!n) return;
  n.regions = n.regions || {};
  if (name && String(name).trim()) n.regions[key] = word(name);
  else delete n.regions[key];
}

/** toMesh sonucu (bölge = kaynak yüz) → yama adlarına göre gruplanmış ağ. faceTags/faceOf kaynak yüzleri korur. */
export function namedMesh(model, me) {
  const names = [];
  const idx = new Map();
  const map = new Int32Array(me.regions.length);
  me.regions.forEach((tag, r) => {
    const nm = tagName(model, tag);
    if (!idx.has(nm)) { idx.set(nm, names.length); names.push(nm); }
    map[r] = idx.get(nm);
  });
  const tags = new Int32Array(me.tags.length);
  for (let t = 0; t < tags.length; t++) tags[t] = map[me.tags[t]];
  return { ...me, regions: names, tags, faceTags: me.regions, faceOf: me.tags };
}

function nodeMatrix(n) {
  const tf = n.tf || {};
  return trs(tf.t || [0, 0, 0], tf.r || [0, 0, 0], tf.s || [1, 1, 1]);
}

/**
 * Düğümün katısını (Evaluator.solid) dünya koordinatlarına taşıyan matris: bütün üst düğümlerin dönüşümleri
 * (en dıştaki önce). Üst düzey düğümde null (birim).
 */
export function placement(model, id) {
  let M = null;
  for (let p = parentOf(model, id), guard = 0; p && guard < 1000; p = parentOf(model, p.id), guard++) M = M ? mul(nodeMatrix(p), M) : nodeMatrix(p);
  return M;
}

// ---------------------------------------------------------------------------
// evaluation (memoized by subtree hash)
// ---------------------------------------------------------------------------
function hash(s) {
  let h1 = 0x811c9dc5, h2 = 0x01000193;
  for (let i = 0; i < s.length; i++) {
    const c = s.charCodeAt(i);
    h1 = Math.imul(h1 ^ c, 16777619);
    h2 = Math.imul(h2 + c, 2246822519) ^ (h2 >>> 13);
  }
  return (h1 >>> 0).toString(36) + (h2 >>> 0).toString(36) + s.length.toString(36);
}

export class Evaluator {
  constructor() {
    this.cache = new Map(); this.imports = new Map(); this.errors = new Map(); this.notes = new Map(); this.meta = new Map(); this.resultMemo = null;
    this.pieceCache = new Map();      // bölme düğümü anahtarı → [{ src, index, polys }]
    this.regionMemo = null;
  }

  /** import düğümleri için: path → {points: [[x,y,z]…], tris: [[i,j,k]…], regionIds, regions, version} */
  setImport(path, data) { this.imports.set(path, data); }

  key(model, id, seen = new Set()) {
    const n = byId(model, id);
    if (!n) return 'missing';
    if (seen.has(id)) throw new Error('döngüsel referans');
    seen.add(id);
    // adlar geometriyi değiştirmez (etiketler kaynak yüz kimliğidir) → yeniden adlandırma önbelleği bozmaz;
    // ifadeler de girmez (değer düğümde yazılıdır, params.js); bölge rolü katıyı değiştirmez (sonuç anahtarı
    // bölge gövdelerini ayrıca dışlar, workflow.modelSig rolü ayrıca sayar)
    const { hidden, color, name, regions, split, parts, expr, role, ...rest } = n;
    void hidden; void color; void name; void regions; void split; void parts; void expr; void role;
    const ch = (n.children || []).map((c) => this.key(model, c, new Set(seen)));
    const imp = n.kind === 'import' ? (this.imports.get(n.params.path) || {}).version : '';
    // taslak tabanlı özellik: başvurulan taslakların geometrisi anahtara girer (taslak düzenlenince yeniden hesaplanır);
    // kısıtlar/ölçüler girmez — ölçü değişince çözücü varlıkları zaten günceller, ölçü yazısını taşımak katıyı bozmaz
    const sk = sketchRefs(n).map((sid) => {
      const s = byId(model, sid);
      if (!s || s.kind !== 'sketch') return 'missing';
      const { constraints, kseq, ...geo } = s.params || {};
      void constraints; void kseq;
      return JSON.stringify(geo);
    });
    return hash(JSON.stringify(rest) + '|' + ch.join(',') + '|' + imp + (sk.length ? '|' + sk.join('|') : ''));
  }

  _applyMeta(id, k) {
    const m = this.meta.get(k);
    if (m && m.error) this.errors.set(id, m.error); else this.errors.delete(id);
    if (m && m.note) this.notes.set(id, m.note); else this.notes.delete(id);
  }

  /** Düğümün dünya koordinatlarındaki çokgenleri */
  solid(model, id) {
    const k = this.key(model, id);
    if (this.cache.has(k)) { const v = this.cache.get(k); this.cache.delete(k); this.cache.set(k, v); this._applyMeta(id, k); return v; }
    const n = byId(model, id);
    let polys;
    this._note = null;
    this._pieces = null;
    this._fitted = null;
    try {
      polys = this._compute(model, n);
      this.meta.set(k, { note: this._note, ...(n && n.kind === 'boolean' && this._fitted ? { fitted: this._fitted } : {}) });
    } catch (e) {
      this.meta.set(k, { error: e.message || String(e) });
      polys = [];
      this._pieces = null;
    }
    this.cache.set(k, polys);
    if (n && n.kind === 'partition') this.pieceCache.set(k, this._pieces || []);
    this._pieces = null;
    this._applyMeta(id, k);
    while (this.cache.size > 400) { const old = this.cache.keys().next().value; this.cache.delete(old); this.meta.delete(old); this.pieceCache.delete(old); }
    return polys;
  }

  /**
   * Bölme düğümünün parçaları: çocuk i'den, listede ondan SONRA gelen bütün çocuklar çıkarılır (kesişen hacim
   * sonraki gövdenindir; son çocuk bütün kalır). Parçalar örtüşmez; ortak yüzeyleri bölge arayüzleridir.
   * @returns {{src: string, index: number, polys: object[]}[]}
   */
  pieces(model, id) {
    const n = byId(model, id);
    if (!n || n.kind !== 'partition') return [];
    const k = this.key(model, id);
    this.solid(model, id);
    if (!this.pieceCache.has(k)) { this.cache.delete(k); this.solid(model, id); }
    return this.pieceCache.get(k) || [];
  }

  /** Tüm düğümler (ve sonuç) önbellekte mi? (evet → doRedraw anında, eşzamanlı çalışabilir) */
  /** Bütün bölme düğümlerinin parçaları önbellekte mi (bölge tablosu / renkleri hesap yapmadan çizilebilir mi)? */
  hasPieces(model) {
    try {
      for (const n of model.nodes) if (n.kind === 'partition' && !this.pieceCache.has(this.key(model, n.id))) return false;
      return true;
    } catch { return false; }
  }

  isCached(model) {
    try {
      for (const n of model.nodes) {
        const k = this.key(model, n.id);
        if (!this.cache.has(k) || (n.kind === 'partition' && !this.pieceCache.has(k))) return false;
      }
      return !!this.resultMemoFor(model);
    } catch { return false; }
  }

  /**
   * Görünen sonuç güncel mi: görünür üst düzey düğümler (bölmelerde parçalarıyla) ve birleşim önbellekte.
   * isCached'den farkı: gizli gövdeler ve kullanılmayan taslaklar sonucu etkilemez, hafif modelde hiç hesaplanmazlar.
   * result: false → birleşim aranmaz (panelin çok bölgeli yolu birleşimi hiç hesaplamaz; bölgeler parçalardan kurulur).
   */
  isReady(model, { result = true } = {}) {
    try {
      for (const n of topLevel(model)) {
        if (n.hidden) continue;
        const k = this.key(model, n.id);
        if (!this.cache.has(k) || (n.kind === 'partition' && !this.pieceCache.has(k))) return false;
      }
      return !result || !!this.resultMemoFor(model);
    } catch { return false; }
  }

  /** Çalışan (worker) tarafından hesaplanmış girdileri içeri al. */
  inject(entries, metas, resultKey, result, pieces) {
    for (const [k, polys] of entries) this.cache.set(k, polys);
    for (const [k, m] of metas) this.meta.set(k, m);
    for (const [k, ps] of pieces || []) this.pieceCache.set(k, ps);
    if (resultKey && result) this.resultMemo = { key: resultKey, polys: result };
  }

  /** Worker'ın geri göndereceği paket: model düğümlerinin önbellek girdileri (bölme düğümlerinin parçalarıyla). */
  exportEntries(model) {
    const entries = [], metas = [], pieces = [];
    for (const n of model.nodes) {
      const k = this.key(model, n.id);
      if (!this.cache.has(k)) continue;
      entries.push([k, this.cache.get(k)]);
      metas.push([k, this.meta.get(k) || {}]);
      if (n.kind === 'partition' && this.pieceCache.has(k)) pieces.push([k, this.pieceCache.get(k)]);
    }
    return { entries, metas, pieces };
  }

  /**
   * İzleyen tünel: çıkarma boolean'ının ilk çocuğu follow'lu kutuysa, kutu öteki çocukların o anki sınır kutusundan
   * tunnelBox ile uydurulur (yüz etiketleri aynı: düğüm kimliği değişmez). Dönüş { kids, fitted } ya da null.
   */
  _followKids(model, n) {
    const ch = n.children || [];
    const t0 = byId(model, ch[0]);
    if (n.op !== 'subtract' || ch.length < 2 || !t0 || t0.kind !== 'box' || !t0.follow) return null;
    const rest = ch.slice(1).map((c) => this.solid(model, c));
    const all = [].concat(...rest);
    if (!all.length) return null;
    const { lo, hi, tangentGround } = tunnelBox(bounds(all), { ...t0.follow, polys: all });
    const size = hi.map((x, i) => x - lo[i]), t = hi.map((x, i) => (x + lo[i]) / 2);
    const fitted = { ...t0, params: { ...t0.params, size }, tf: { t, r: [0, 0, 0], s: [1, 1, 1] } };
    const note = tangentGround ? 'Gövdenin alt yüzü düz değil: 3B zemine teğet temas mesh kalitesini düşürebilir — "Zemin aralığı" ekleyebilirsiniz.' : null;
    return { kids: [this._compute(model, fitted), ...rest], fitted: { size, t }, note };
  }

  _compute(model, n) {
    const M = nodeMatrix(n);
    if (n.kind === 'boolean') {
      const fk = this._followKids(model, n);
      const kids = fk ? fk.kids : (n.children || []).map((c) => this.solid(model, c));
      // çocukların solid() çağrıları _fitted'ı değiştirir: bu düğümünkü çocuklardan sonra yazılır
      this._fitted = fk ? fk.fitted : null;
      if (!kids.length) return [];
      let acc = kids[0];
      const notes = fk && fk.note ? [fk.note] : [];
      (n.children || []).slice(1).forEach((cid, ix) => {
        const b = kids[ix + 1];
        const cn = byId(model, cid);
        const nm = cn ? cn.name : '?';
        if (!acc.length && n.op !== 'union') notes.push(`Hedef boş olduğundan "${nm}" işlenemedi`);
        else if (!b.length) notes.push(`"${nm}" boş (hesaplanamadı ya da geometrisi yok)`);
        const disjoint = acc.length && b.length && !boxesOverlap(bounds(acc), bounds(b));
        if (disjoint && n.op === 'subtract') notes.push(`"${nm}" hedefle kesişmiyor: çıkarma etkisiz`);
        else if (disjoint && n.op === 'intersect') notes.push(`"${nm}" hedefle kesişmiyor: kesişim boş`);
        if (n.op === 'subtract') acc = subtract(acc, b);
        else if (n.op === 'intersect') acc = intersect(acc, b);
        else acc = union(acc, b);
      });
      // 2B akış alanı (tabanı 2B işaretli çıkarma): back / front kapakları yan yüzlerin kenarlarından yeniden kurulur
      const base = byId(model, (n.children || [])[0]);
      if (n.op === 'subtract' && acc.length && kids[0].length && base && (twoDFlag(base) || [...descendants(model, base.id)].some((d) => twoDFlag(byId(model, d))))) {
        const bz = bounds(kids[0]);
        acc = rebuildCaps(acc, bz[0][2], bz[1][2]);
      }
      if (!acc.length && !notes.length) notes.push('Sonuç boş: gövdeler tamamen birbirini siliyor');
      else if (!acc.length) notes.push('Sonuç boş');
      if (notes.length) this._note = notes.join('; ');
      return transform(acc, M);
    }
    if (n.kind === 'partition') {
      const ids = n.children || [];
      const kids = ids.map((c) => this.solid(model, c));
      const notes = [];
      const pieces = ids.map((cid, i) => {
        const cn = byId(model, cid);
        const nm = cn ? cn.name : '?';
        let acc = kids[i];
        if (!acc.length) notes.push(`"${nm}" boş (hesaplanamadı ya da geometrisi yok)`);
        for (let j = i + 1; j < ids.length && acc.length; j++) if (kids[j].length) acc = subtract(acc, kids[j]);
        if (kids[i].length && !acc.length) notes.push(`"${nm}" tümüyle sonraki gövdelerin içinde kalıyor: bu bölge boş (sırayı değiştirin)`);
        return { src: cid, index: i, polys: transform(acc, M) };
      });
      if (notes.length) this._note = notes.join('; ');
      this._pieces = pieces;
      return [].concat(...pieces.map((p) => p.polys));
    }
    if (n.kind === 'pattern') {
      const src = this.solid(model, (n.children || [])[0]);
      this._note = null;           // alt gövdenin notu bu düğüme sızmasın
      if (!src.length) return [];
      const p = n.params || {};
      const cnt = Math.max(1, Math.min(500, Math.round(p.count || 2)));
      let acc = src;
      for (let i = 1; i < cnt; i++) {
        let T;
        if (p.mode === 'polar') {
          const tot = Number(p.angle ?? 360);
          const step = Math.abs(Math.abs(tot) - 360) < 1e-9 ? tot / cnt : tot / Math.max(1, cnt - 1);
          T = axisRotation(axisVec(p.axis), step * i, p.centre || [0, 0, 0]);
        } else {
          const s = p.step || [1, 0, 0];
          T = translation([s[0] * i, s[1] * i, s[2] * i]);
        }
        acc = union(acc, transform(src, T));
      }
      return transform(acc, M);
    }
    if (n.kind === 'fillet') {
      const src = this.solid(model, (n.children || [])[0]);
      this._note = null;           // alt gövdenin notu radyus düğümüne sızmasın
      if (!src.length) return [];
      const p = n.params || {};
      const r = Number(p.r);
      // geçersiz ölçü: gövde kaybolmasın (dışa aktarmadan düşmesin), olduğu gibi geçer
      if (!(r > 0) || !isFinite(r)) { this._note = 'Yarıçap / pah mesafesi sıfırdan büyük olmalı'; return transform(src, M); }
      const edges = (p.edges || []).filter((e) => e && e.id && e.a && e.b);
      if (!edges.length) { this._note = 'Kenar seçilmedi: gövde olduğu gibi kalıyor'; return transform(src, M); }
      const R = applyFillet(src, {
        mode: p.mode === 'chamfer' ? 'chamfer' : 'round', r, seg: Math.max(1, Math.min(64, Math.round(Number(p.seg) || 8))),
        edges, tagOf: (e) => srcTag(n.id, e.id),
      });
      if (R.notes.length) this._note = R.notes.join('; ');
      return transform(R.polys, M);
    }
    if (n.kind === 'shell') {
      const src = this.solid(model, (n.children || [])[0]);
      this._note = null;
      if (!src.length) return [];
      const p = n.params || {};
      const R = applyShell(src, {
        t: Number(p.t), dir: p.dir === 'outward' ? 'outward' : 'inward',
        openFaces: Array.isArray(p.openFaces) ? p.openFaces : [],
        wallTag: srcTag(n.id, 'wall'),
      });
      if (R.note) this._note = R.note;
      return transform(R.polys, M);
    }
    if (n.kind === 'mirror') {
      const src = this.solid(model, (n.children || [])[0]);
      this._note = null;
      if (!src.length) return [];
      const p = n.params || {};
      const pl = p.plane || 'XZ';
      const off = Number(p.offset) || 0;
      const ax = pl === 'XY' ? 2 : pl === 'YZ' ? 0 : 1;
      const s = [1, 1, 1]; s[ax] = -1;
      const tr = [0, 0, 0]; tr[ax] = 2 * off;
      const mir = transform(src, mul(translation(tr), scaling(s)));
      const acc = p.keepOriginal !== false ? union(src, mir) : mir;
      return transform(acc, M);
    }
    let local;
    if (n.kind === 'sketch') return [];
    if (isSketchFeature(n)) {
      const r = buildFeature(model, n);
      if (r.note) this._note = r.note;
      local = retag(r.polys, (key) => srcTag(n.id, key));
      return transform(local, M);
    }
    if (n.kind === 'import') {
      const d = this.imports.get(n.params.path);
      if (!d) throw new Error(`STL yüklenmedi: ${n.params.path}`);
      local = [];
      const names = d.regions || [];
      for (let t = 0; t < d.tris.length; t++) {
        const [i, j, k] = d.tris[t];
        const pg = polygon([d.points[i], d.points[j], d.points[k]], names[d.regionIds ? d.regionIds[t] : 0] || 'surface');
        if (pg) local.push(pg);
      }
    } else {
      local = prim(n.kind, n.params || {});
    }
    local = retag(local, (key) => srcTag(n.id, key));
    return transform(local, M);
  }

  /** Görünür üst düzey gövdeler (her biri ayrı ağ). Bölme düğümü her parçası için ayrı bir gövde verir (piece dolu). */
  bodies(model) {
    const out = [];
    for (const n of topLevel(model)) {
      if (n.hidden) continue;
      if (n.kind === 'partition') {
        for (const p of this.pieces(model, n.id)) if (p.polys.length) out.push({ node: n, id: pieceId(n.id, p.src), piece: p, polys: p.polys });
      } else out.push({ node: n, id: n.id, polys: this.solid(model, n.id), ...(isZoneBody(n) ? { zone: true } : {}) });
    }
    return out;
  }

  /** Düğümün tek katı karşılığı: bölme düğümünde çocukların birleşimi (parçaların toplam hacmi), diğerlerinde katının kendisi. */
  whole(model, id) {
    const n = byId(model, id);
    if (!n || n.kind !== 'partition') return this.solid(model, id);
    const k = this.key(model, id) + '|u';
    if (this.cache.has(k)) return this.cache.get(k);
    let acc = [];
    for (const c of n.children || []) acc = union(acc, this.solid(model, c));
    acc = transform(acc, nodeMatrix(n));
    this.cache.set(k, acc);
    return acc;
  }

  /** Dışa aktarılacak tek katı: görünür üst düzey gövdelerin birleşimi */
  resultMemoFor(model) {
    const key = resultBodies(model).map((n) => this.key(model, n.id)).join('+');
    return this.resultMemo && this.resultMemo.key === key ? this.resultMemo : null;
  }

  /** Dışa aktarılan ana yüzey: bölge gövdeleri (inceltme / MRF / gözenekli) girmez, ayrı STL olurlar (package.js) */
  result(model) {
    const key = resultBodies(model).map((n) => this.key(model, n.id)).join('+');
    if (this.resultMemo && this.resultMemo.key === key) return this.resultMemo.polys;
    let acc = [];
    for (const n of resultBodies(model)) acc = union(acc, this.whole(model, n.id));
    this.resultMemo = { key, polys: acc };
    return acc;
  }
}

// ---------------------------------------------------------------------------
// bölgeler (çok bölgeli model): bölme düğümlerinin parçaları
// ---------------------------------------------------------------------------
/** Parçanın sahne / gövde kimliği */
export function pieceId(nodeId, src) { return `${nodeId}~${src}`; }

/** Parçanın bölge ayarı: { name, kind } (ad verilmediyse kaynak gövdenin adı; tür verilmediyse null) */
export function partInfo(model, node, src) {
  const ch = byId(model, src);
  const p = (node.parts || {})[src] || {};
  const kind = p.kind === 'fluid' || p.kind === 'solid' ? p.kind : null;
  return { name: word(p.name || (ch ? ch.name : src)), kind };
}

/** Parça ayarını değiştir (yalnızca verilen alanlar) */
export function setPart(model, nodeId, src, patch) {
  const n = byId(model, nodeId);
  if (!n || n.kind !== 'partition') return;
  n.parts = n.parts || {};
  const cur = { ...(n.parts[src] || {}) };
  for (const [k, v] of Object.entries(patch)) {
    if (v === null || v === undefined || v === '') delete cur[k];
    else cur[k] = k === 'name' ? word(v) : v;
  }
  n.parts[src] = cur;
}

/** Çıkarma (subtract) boolean'ını bölmeye çevir: hedef oyulmuş hâliyle, araçlar da ayrı gövde olarak kalır. */
export function toPartition(model, id) {
  const n = byId(model, id);
  if (!n || n.kind !== 'boolean' || n.op !== 'subtract' || parentOf(model, id)) return null;
  n.kind = 'partition';
  delete n.op; delete n.split; delete n.regions;
  n.params = {};
  n.parts = n.parts || {};
  reSuffix(model, n, 'fark', 'bolme');      // "boru_fark" artık bir fark değil: "boru_bolme"
  return n;
}

/** Kendiliğinden verilmiş "<ad>_<from>" düğüm adını "<ad>_<to>" yap (kullanıcının verdiği adlara dokunulmaz) */
function reSuffix(model, n, from, to) {
  const m = new RegExp(`^(.*)_${from}\\d*$`).exec(n.name || '');
  if (!m) return;
  const used = new Set(model.nodes.filter((x) => x !== n).map((x) => x.name));
  let name = `${m[1]}_${to}`;
  for (let i = 2; used.has(name); i++) name = `${m[1]}_${to}${i}`;
  n.name = name;
}

/** Bölmeyi yeniden çıkarma boolean'ına çevir (ilk gövde hedef, diğerleri araç). */
export function toSubtract(model, id) {
  const n = byId(model, id);
  if (!n || n.kind !== 'partition') return null;
  n.kind = 'boolean';
  n.op = 'subtract';
  n.split = false;
  n.regions = {};
  delete n.parts;
  reSuffix(model, n, 'bolme', 'fark');
  return n;
}

const RESERVED_REGION = new Set(['region0', 'polyMesh', 'triSurface', 'fluid_', 'solid_']);

/**
 * Görünür üst düzey bölme düğümlerinin dolu parçaları = bölgeler.
 * own: parçanın kendi gövdesinden gelen yüzler (dışa aktarılan tekil yüz kümesi), cut: sonraki gövdelerin oyduğu
 * yüzler (her zaman arayüz; aynı yüzey o gövdenin own kümesinde zaten vardır).
 * Tür verilmemişse: inlet/outlet adlı yüzü olan parça akışkan, diğerleri katı sayılır.
 */
export function regionsOf(model, ev) {
  const out = [];
  const used = new Set();
  for (const n of topLevel(model)) {
    if (n.hidden || n.kind !== 'partition') continue;
    for (const p of ev.pieces(model, n.id)) {
      if (!p.polys.length) continue;
      const sub = descendants(model, p.src);
      sub.add(p.src);
      const own = [], cut = [];
      for (const q of p.polys) (sub.has(parseTag(q.tag).id) ? own : cut).push(q);
      const info = partInfo(model, n, p.src);
      let name = info.name;
      if (RESERVED_REGION.has(name) || name.length > 60) name = word('bolge_' + name).slice(0, 60);
      for (let i = 2; used.has(name.toLowerCase()); i++) name = `${info.name.slice(0, 56)}_${i}`;      // "Su" / "su": aynı klasör
      used.add(name.toLowerCase());
      let kind = info.kind;
      if (!kind) kind = own.some((q) => /^(inlet|outlet|giris|cikis)/i.test(tagName(model, q.tag))) ? 'fluid' : 'solid';
      out.push({ id: pieceId(n.id, p.src), node: n, src: p.src, index: p.index, name, kind, kindSet: !!info.kind, polys: p.polys, own, cut,
        hollow: cut.length > 0 });
    }
  }
  return out;
}

function polyArea(p) {
  const v = p.v;
  let a = 0;
  for (let k = 1; k + 1 < v.length; k++) {
    const ux = v[k][0] - v[0][0], uy = v[k][1] - v[0][1], uz = v[k][2] - v[0][2];
    const wx = v[k + 1][0] - v[0][0], wy = v[k + 1][1] - v[0][1], wz = v[k + 1][2] - v[0][2];
    a += Math.hypot(uy * wz - uz * wy, uz * wx - ux * wz, ux * wy - uy * wx);
  }
  return a / 2;
}

/**
 * Çok bölgeli dışa aktarım verisi.
 *  surface : bütün bölgelerin sınır yüzleri; her yüzey YALNIZCA BİR kez bulunur (arayüzler dahil) ve yüzler bölge
 *            sınırları boyunca bölünmüştür (uyumlu). Arayüz yüzleri "@if|arayuz_<a>_<b>" etiketini taşır (ayrı bir
 *            STL solid'i olur; ad bilerek <a>_to_<b> değildir: o adları snappyHexMesh kendisi üretir).
 *            snappyHexMesh bu yüzeylerle hacmi bölgelere ayırır (locationsInMesh).
 *  regions : [{ id, name, kind, kindSet, src, index, node, polys, hollow, point, gap, neighbours: [{name, kind, area}],
 *              free: çokgen[], contact: çokgen[] }]
 *            point = bölgenin içinde duvarlardan uzak tohum noktası, gap = bölgenin en ince yerindeki kalınlık
 *            (duvar / kanal; mesh çözünürlüğü buna göre seçilir), clearance = tohumun duvarlara uzaklığı,
 *            neighbours = ortak yüzeyi olan bölgeler ve ortak alan (kesin),
 *            free = bu bölgenin gövdesinden gelen ve hiçbir bölgeye değmeyen yüzler (gerçek dış sınır; kaynak etiketli),
 *            contact = bu bölgenin gövdesinden gelen arayüz yüzleri (arayüz etiketli),
 *            hollow = içinden başka bir gövde oyulmuş (3B'de yarı saydam çizilir).
 *  interfaces : [{ name, a, b, area }] (a: listede üstteki, b: alttaki bölge adı)
 *  others  : bölme dışında kalan görünür üst düzey gövdelerin adları (çok bölgeli dışa aktarıma girmezler)
 *  problems: kullanıcıya gösterilecek uyarılar; blockers: bunlardan dışa aktarımı durduranlar (mesh bu modelle
 *            doğru bölgelere ayrılamaz: tohumu olmayan / parçalanmış bölge, birden çok bölme)
 */
export function regionSurface(model, ev) {
  const sig = topLevel(model).filter((n) => !n.hidden).map((n) => `${n.id}:${ev.key(model, n.id)}:${JSON.stringify(n.parts || null)}:${n.name}`).join('+')
    + '|' + model.nodes.map((n) => `${n.name}:${JSON.stringify(n.regions || null)}:${n.split ? 1 : 0}`).join(',');
  if (ev.regionMemo && ev.regionMemo.sig === sig) return ev.regionMemo.value;
  const regs = regionsOf(model, ev);
  const others = topLevel(model).filter((n) => !n.hidden && n.kind !== 'partition').map((n) => n.name);
  const problems = [], blockers = [];
  const block = (t) => { problems.push(t); blockers.push(t); };
  const surface = [];
  const N = regs.length;
  const nb = regs.map(() => new Map());         // komşu bölge dizini → ortak alan
  const add = (i, j, a) => { if (a > 0) { nb[i].set(j, (nb[i].get(j) || 0) + a); nb[j].set(i, (nb[j].get(i) || 0) + a); } };
  const free = regs.map(() => []), contact = regs.map(() => []);
  const interfaces = [];
  // Bölgeler yalnızca kendi bölmesinin içinde birbirinden oyulur: iki ayrı bölmenin bölgeleri örtüşebilir
  const partNodes = [...new Set(regs.map((r) => r.node))];
  if (partNodes.length > 1) {
    block(`Birden çok bölme düğümü görünür (${partNodes.map((n) => n.name).join(', ')}): bölgeler yalnızca kendi bölmesinin içinde birbirinden ayrılır, farklı bölmelerin bölgeleri üst üste binebilir. Bütün gövdeleri tek bölmede toplayın (bölme → Özellikler → "Gövde ekle") ya da diğer bölmeyi gizleyin.`);
  }
  // Her bölgenin KENDİ gövdesinden gelen yüzleri (oyuk yüzleri sonraki gövdenin yüzeyidir, onda zaten vardır)
  // gövdelerin OYULMAMIŞ hâllerine göre sınıflanır: oyulmuş parçanın içbükey ağacı yerine küçük, basit ağaçlar.
  // Sonraki (öncelikli) gövdeye yapışık yüz onundur; önceki gövdelerden, yüzün ötesindeki hacmin sahibi en alttaki
  // (dizini en büyük) olandır: bu yüzden öncekiler sondan başa taranır.
  // Geometri (yüzlerin sınıflanması, tohumlar, hacim sayısı) adlardan ve türlerden bağımsızdır: ayrı saklanır,
  // bölgeyi yeniden adlandırmak ya da akışkan / katı yapmak hiçbir geometri hesabı yaptırmaz.
  const gsig = partNodes.map((n) => `${n.id}:${ev.key(model, n.id)}`).join('+') + '|' + regs.map((r) => r.id).join(',');
  let geo = ev.regionGeo && ev.regionGeo.sig === gsig ? ev.regionGeo.value : null;
  if (!geo) {
    geo = { free: regs.map(() => []), touch: regs.map(() => []), ip: [], lumps: [] };       // touch[i] = [{ j, polys, area }]
    const origMemo = new Map();
    const orig = (j) => {
      if (!origMemo.has(j)) origMemo.set(j, transform(ev.solid(model, regs[j].src), nodeMatrix(regs[j].node)));
      return origMemo.get(j);
    };
    const same = (i, j) => regs[i].node === regs[j].node;
    for (let i = N - 1; i >= 0; i--) {
      let own = regs[i].own;
      for (let j = i + 1; j < N && own.length; j++) if (same(i, j)) own = outside(own, orig(j));
      for (let j = i - 1; j >= 0 && own.length; j--) {
        if (!same(i, j)) continue;
        const on = insideOrOn(own, orig(j));
        if (!on.length) continue;
        let a = 0;
        for (const q of on) a += polyArea(q);
        own = outside(own, orig(j));
        if (a > 0) geo.touch[i].push({ j, polys: on, area: a });
      }
      geo.free[i] = own;
    }
    regs.forEach((r, i) => { geo.ip[i] = interiorPoint(r.polys); geo.lumps[i] = lumps(r.polys); });
    ev.regionGeo = { sig: gsig, value: geo };
  }
  const usedIf = new Set();
  for (let i = N - 1; i >= 0; i--) {
    free[i] = geo.free[i];
    for (const t of geo.touch[i]) {
      add(i, t.j, t.area);
      const base = word(`arayuz_${regs[t.j].name}_${regs[i].name}`);
      let nm = base;
      for (let k = 2; usedIf.has(nm); k++) nm = `${base}_${k}`;       // (a | b_c) ile (a_b | c) aynı adı üretir
      usedIf.add(nm);
      interfaces.push({ name: nm, a: regs[t.j].name, b: regs[i].name, area: t.area });
      const tag = srcTag(IFACE, nm);
      for (const q of t.polys) contact[i].push({ v: q.v, n: q.n, w: q.w, tag });
    }
  }
  const regions = regs.map((r, i) => {
    for (const q of free[i]) surface.push(q);
    for (const q of contact[i]) surface.push(q);
    const ip = geo.ip[i];
    if (!ip) block(`"${r.name}" bölgesinin içinde nokta bulunamadı (gövde kapalı değil ya da çok ince)`);
    // sonraki gövdeler bölgeyi birbirine değmeyen parçalara bölmüşse tek tohum yalnızca birini doldurur
    const nl = geo.lumps[i];
    if (nl > 1) block(`"${r.name}" bölgesi birbirine değmeyen ${nl} ayrı hacimden oluşuyor (listede altındaki gövde onu ikiye bölüyor). Bölge noktası bunlardan yalnızca birine konabilir; diğeri mesh'te kaybolur. Her hacmi ayrı bir gövde olarak modelleyin ya da bölen gövdeyi kısaltın.`);
    return { id: r.id, name: r.name, kind: r.kind, kindSet: r.kindSet, src: r.src, index: r.index, node: r.node, polys: r.polys,
      hollow: r.hollow, point: ip ? ip.point : null, gap: ip ? ip.thin : 0, clearance: ip ? ip.clearance : 0, lumps: nl,
      free: free[i], contact: contact[i] };
  });
  regions.forEach((r, i) => {
    r.neighbours = [...nb[i].entries()].map(([j, a]) => ({ name: regions[j].name, kind: regions[j].kind, area: a }))
      .sort((a, b) => b.area - a.area);
  });
  if (regions.length && !regions.some((r) => r.kind === 'fluid')) {
    problems.push('Hiçbir bölge akışkan değil: yalnızca katılarda ısı iletimi çözülür. İçinden akış geçen bölgenin türünü "akışkan" yapın (bölme düğümü → Özellikler → Mesh bölgeleri).');
  }
  interfaces.reverse();
  const value = { regions, surface, interfaces, others, problems, blockers };
  ev.regionMemo = { sig, value };
  return value;
}

function boxesOverlap(a, b) {
  const tol = 1e-9 * Math.max(1e-12, ...a[1].map((x, i) => x - a[0][i]), ...b[1].map((x, i) => x - b[0][i]));
  for (let k = 0; k < 3; k++) if (a[0][k] > b[1][k] + tol || b[0][k] > a[1][k] + tol) return false;
  return true;
}

function axisVec(a) {
  if (Array.isArray(a)) return a;
  return { x: [1, 0, 0], y: [0, 1, 0], z: [0, 0, 1] }[a || 'z'] || [0, 0, 1];
}

/**
 * Akış alanı (tünel) oluştur: seçili üst düzey gövdelerin sınır kutusuna göre bir kutu ekler ve gövdeleri ondan çıkarır.
 * Akış +x yönündedir. Kutu adı "tunel", yüzeyleri: xmin=inlet, xmax=outlet, kalanlar walls / symmetry / ground.
 * Dış akış: yukarı/aşağı akış gövde boyunun (L, x), yan/üst gövde genişliği (W, y) ve yüksekliğinin (H, z) katı.
 * İç akış: tüm yönlerde L'nin `offset` katı kadar tek tip pay.
 * opts: { mode:'external'|'internal', up, down, side, top, bottom, ground, symmetry, offset }
 * @returns {{tunnel, bool}} oluşturulan düğümler (commit içinde çağrılmalıdır)
 */
/**
 * 2B akış alanı diyaloğunun varsayılan dilim kalınlığı: min(xy boyunun %5'i, z yüksekliğinin yarısı), iki anlamlı
 * basamağa AŞAĞI yuvarlanır (yukarı yuvarlamak addTunnel'ın H ≥ 2T sınırını aşabilirdi).
 */
export function sliceDefault(Lxy, Hz) {
  const t = Math.min(0.05 * Lxy, Hz / 2);
  if (!(t > 0) || !Number.isFinite(t)) return 0;
  const e = 10 ** (Math.floor(Math.log10(t)) - 1);
  const r = Math.floor(t / e * (1 + 1e-12)) * e;
  return +(r > t ? r - e : r).toPrecision(2);
}

/** Düzlem (eksen ax = val) üstündeki 2B poligon içinde mi (u, v diğer iki eksen) */
function inPoly2D(pu, pv, v, uAx, vAx, tol) {
  let inside = false;
  for (let i = 0, j = v.length - 1; i < v.length; j = i++) {
    const au = v[j][uAx], av = v[j][vAx], du = v[i][uAx] - au, dv = v[i][vAx] - av, l2 = du * du + dv * dv;
    const t = l2 ? Math.max(0, Math.min(1, ((pu - au) * du + (pv - av) * dv) / l2)) : 0;
    if (Math.hypot(au + t * du - pu, av + t * dv - pv) <= tol) return true;
    if ((av > pv) !== (v[i][vAx] > pv) && pu < au + ((pv - av) * du) / dv) inside = !inside;
  }
  return inside;
}

/**
 * Gövdeler (axis = val) tabanına yalnız düz yüzlerle mi değiyor (axis = 1 → y = y0, 2B; axis = 2 → z = z0, 3B):
 * tabandaki her köşe, tamamı tabanda olan bir poligonun içinde ya da kenarında olmalı. Eğri alt yüzün en alt çizgisi
 * (kanat, silindir, küre) zemine teğet değer ve yüzey kapanmaz.
 */
export function flatBase(polys, val, tol, axis = 1) {
  const uAx = axis === 2 ? 0 : 0, vAx = axis === 2 ? 1 : 2;
  const flat = [], low = [];
  for (const p of polys) {
    const at = p.v.map((q) => Math.abs(q[axis] - val) <= tol);
    if (at.every(Boolean)) flat.push(p.v);
    else p.v.forEach((q, i) => { if (at[i]) low.push(q); });
  }
  return low.every((q) => flat.some((v) => inPoly2D(q[uAx], q[vAx], v, uAx, vAx, tol)));
}

/** Akış alanı payları (izleyen tünelin follow alanında saklananlar) */
const FOLLOW_KEYS = ['mode', 'up', 'down', 'side', 'top', 'bottom', 'ground', 'symmetry', 'offset', 'twoD', 'T', 'gap'];
const TUNNEL_DEFAULTS = { mode: 'external', up: 3, down: 6, side: 2, top: 3, bottom: 3, ground: false, symmetry: false, offset: 0.1, twoD: false, T: 0, gap: 0 };

/**
 * Akış alanı kutusu: gövdelerin sınır kutusu bb = [mn, mx] ve paylardan { lo, hi, regions }. opts.polys verilirse 2B
 * zeminde gövde tabanının düz olduğu denetlenir. addTunnel ve izleyen tünel (değerlendirici) aynı kuralı kullanır.
 */
export function tunnelBox(bb, opts = {}) {
  const o = { ...TUNNEL_DEFAULTS, ...opts };
  const [mn, mx] = bb;
  const L = Math.max(mx[0] - mn[0], 1e-9), W = Math.max(mx[1] - mn[1], 1e-9), H = Math.max(mx[2] - mn[2], 1e-9);
  let lo, hi;
  const regions = {};
  if (o.twoD) {
    // 2B (XY, kalınlık z): gövdelerin z ortasında T kalınlığında dilim; dış akışta paylar x boyunun (veter) katı,
    // y yukarı yöndür (zemin / simetri alt kenarda); z yüzleri back / front (mesh adımında empty olur)
    const T = Number(o.T);
    if (!(T > 0)) throw new Error('Dilim kalınlığı pozitif olmalı');
    if (o.ground && o.symmetry) throw new Error('2B akış alanında zemin ve simetri birlikte seçilemez (ikisi de alt kenardır)');
    if (H < 2 * T) throw new Error("Gövde dilimi boydan boya kesmiyor: gövdeyi z'de uzatın ya da dilim kalınlığını küçültün");
    const zc = (mn[2] + mx[2]) / 2;
    if (o.mode === 'internal') {
      const d = o.offset * Math.max(L, W);
      lo = [mn[0] - d, mn[1] - d, zc - T / 2];
      hi = [mx[0] + d, mx[1] + d, zc + T / 2];
      regions.xmin = 'inlet'; regions.xmax = 'outlet'; regions.ymin = 'walls'; regions.ymax = 'walls';
    } else {
      const yc = (mn[1] + mx[1]) / 2;
      const gap = Number(o.gap) || 0;
      if (gap < 0) throw new Error('Zemin aralığı negatif olamaz');
      // eğri alt yüz (kanat, silindir) zemine yalnız bir çizgide değer: BSP o teğet çizgiyi kapatamaz → aralık iste
      if (o.ground && gap === 0 && o.polys && !flatBase(o.polys, mn[1], 1e-9 * Math.max(L, W, H))) {
        throw new Error('Gövdenin alt yüzü düz değil: zemine yalnız bir çizgide değer ve yüzey kapanmaz. "Zemin aralığı"nı sıfırdan büyük yapın (ör. 0,1: gövde boyunun %10\'u kadar boşluk).');
      }
      lo = [mn[0] - o.up * L, o.ground ? mn[1] - gap * L : o.symmetry ? yc : mn[1] - o.side * L, zc - T / 2];
      hi = [mx[0] + o.down * L, mx[1] + o.side * L, zc + T / 2];
      regions.xmin = 'inlet'; regions.xmax = 'outlet';
      regions.ymin = o.ground ? 'ground' : o.symmetry ? 'symmetry' : 'sides';
      regions.ymax = 'sides';
    }
    regions.zmin = 'back'; regions.zmax = 'front';
  } else if (o.mode === 'internal') {
    const d = o.offset * Math.max(L, W, H);
    lo = [mn[0] - d, mn[1] - d, mn[2] - d];
    hi = [mx[0] + d, mx[1] + d, mx[2] + d];
    regions.xmin = 'inlet'; regions.xmax = 'outlet';
    for (const k of ['ymin', 'ymax', 'zmin', 'zmax']) regions[k] = 'walls';
  } else {
    const yc = (mn[1] + mx[1]) / 2;
    const gap = Number(o.gap) || 0;
    if (gap < 0) throw new Error('Zemin aralığı negatif olamaz');
    // 3B zeminde eğri alt yüz teğet temas uyarısı (2B'den farklı olarak 3B kapalı kalabilir; not olarak bildirilir)
    const tangentGround = !!(o.ground && gap === 0 && o.polys && !flatBase(o.polys, mn[2], 1e-9 * Math.max(L, W, H), 2));
    // ince gövdede (kanat, levha) yan / üst / alt paylar en az boyun dörtte biri sayılır
    const Wm = Math.max(W, L / 4), Hm = Math.max(H, L / 4);
    lo = [mn[0] - o.up * L, o.symmetry ? yc : mn[1] - o.side * Wm, o.ground ? mn[2] - gap * L : mn[2] - o.bottom * Hm];
    hi = [mx[0] + o.down * L, mx[1] + o.side * Wm, mx[2] + o.top * Hm];
    // far-field faces of a wind tunnel are NOT no-slip walls: "sides" → patch → slip wall role (templates.guess_role)
    regions.xmin = 'inlet'; regions.xmax = 'outlet';
    regions.ymin = o.symmetry ? 'symmetry' : 'sides';
    regions.ymax = 'sides';
    regions.zmin = o.ground ? 'ground' : 'sides';
    regions.zmax = 'sides';
    return { lo, hi, regions, tangentGround };
  }
  return { lo, hi, regions, tangentGround: false };
}

/**
 * Seçili gövdelerin çevresine akış alanı: kutu (tunel) − gövdeler. Yeni tünel paylarını follow alanında saklar:
 * değerlendirici boyutunu ve konumunu her seferinde gövdelerin o anki sınır kutusundan uydurur (gövdeyi izler).
 */
export function addTunnel(model, ids, bb, opts = {}) {
  const o = { ...TUNNEL_DEFAULTS, ...opts };
  const { lo, hi, regions } = tunnelBox(bb, o);
  const follow = {};
  for (const k of FOLLOW_KEYS) follow[k] = o[k];
  const tunnel = newNode(model, 'box', {
    name: 'tunel', params: { size: hi.map((x, i) => x - lo[i]) }, split: true, regions,
    tf: { t: hi.map((x, i) => (x + lo[i]) / 2), r: [0, 0, 0], s: [1, 1, 1] },
    ...(o.twoD ? { twoD: true } : {}), follow,
  });
  // aynı ad (tunel) varsa newNode "tunel1" yapar
  const first = byId(model, ids[0]);
  const bool = newNode(model, 'boolean', { op: 'subtract', children: [tunnel.id, ...ids] });
  bool.params = {};
  bool.name = word(`akis_alani_${first ? first.name : ''}`);
  return { tunnel, bool };
}

/**
 * Gövdeyi izlemeyi kapat: tünel uydurulmuş boyutta ve konumda sabitlenir (fitted = ev.meta'daki { size, t }), follow
 * silinir. Modeli değiştirir; tüneli döndürür.
 */
export function stopFollow(model, boolId, fitted) {
  const b = byId(model, boolId);
  const t = b && byId(model, (b.children || [])[0]);
  if (!t || !t.follow) return null;
  if (fitted && Array.isArray(fitted.size) && Array.isArray(fitted.t)) {
    t.params = { ...t.params, size: fitted.size.slice() };
    t.tf = { ...t.tf, t: fitted.t.slice(), r: [0, 0, 0], s: [1, 1, 1] };
  }
  delete t.follow;
  return t;
}

// ---------------------------------------------------------------------------
// bölge gövdeleri: inceltme / MRF / gözenekli (mesh'te cellZone; ana yüzeye girmez)
// ---------------------------------------------------------------------------
export const ROLE_KINDS = ['refine', 'mrf', 'porous'];
export const ROLE_DEFAULTS = {
  refine: { level: 2 },
  mrf: { rpm: 1000, level: 0, auto: true },
  porous: { dir: [1, 0, 0], dp: 100, U: 1, L: null, model: 'inertial', aniso: 1000, rho: 1.2, level: 0 },
};

/** Düğüm bölge gövdesi mi (geçerli rolü var) */
export function isZoneBody(n) { return !!(n && n.role && ROLE_KINDS.includes(n.role.kind)); }

/** Ana yüzeye giren gövdeler: görünür, bölge gövdesi olmayan üst düzey düğümler */
function resultBodies(model) { return topLevel(model).filter((n) => !n.hidden && !isZoneBody(n)); }

/** Akış alanı (tünel) seçimsiz kurulurken çevrelenecek gövdeler: görünür üst düzey, bölge gövdesi değil */
export function domainBodies(model) { return resultBodies(model).map((n) => n.id); }

/** Gövde rol alabilir mi: üst düzey, taslak değil, modelde bölme yok (bölgeli / CHT modelde bölge gövdesi yok) */
export function canHaveRole(model, id) {
  const n = byId(model, id);
  if (!n || isSketch(n) || n.kind === 'partition' || parentOf(model, id)) return false;
  return !model.nodes.some((x) => x.kind === 'partition');
}

/** Rol ver (eksik alanlar varsayılanlardan) ya da kaldır (role = null). Modeli değiştirir. */
export function setRole(model, id, role) {
  const n = byId(model, id);
  if (!n) throw new Error('Düğüm yok');
  if (!role) { delete n.role; return n; }
  if (!ROLE_KINDS.includes(role.kind)) throw new Error('Geçersiz bölge rolü');
  if (!canHaveRole(model, id)) throw new Error('Bölge rolü yalnız bölmesiz modelde üst düzey gövdeye verilebilir');
  n.role = { kind: role.kind, ...JSON.parse(JSON.stringify(ROLE_DEFAULTS[role.kind])), ...role };
  return n;
}

const applyM = (M, p) => [0, 1, 2].map((r) => M[4 * r] * p[0] + M[4 * r + 1] * p[1] + M[4 * r + 2] * p[2] + M[4 * r + 3]);
const applyD = (M, d) => {
  const v = [0, 1, 2].map((r) => M[4 * r] * d[0] + M[4 * r + 1] * d[1] + M[4 * r + 2] * d[2]);
  const l = Math.hypot(...v) || 1;
  return v.map((x) => x / l);
};

/**
 * Dönen bölgenin ekseni ve merkezi (model birimi): silindir / koni / nokta listeli döndürme → dönüşümün yerel z'si ve
 * konumu; taslaktan döndürme → döndürme ekseni; başka gövde → [0,0,1] ve sınır kutusu merkezi. role.auto === false
 * ise rolün axis / origin değerleri.
 */
export function mrfAxis(model, ev, id) {
  const n = byId(model, id);
  const r = (n && n.role) || {};
  if (r.auto === false && Array.isArray(r.axis) && Array.isArray(r.origin)) {
    const l = Math.hypot(...r.axis) || 1;
    return { axis: r.axis.map((x) => x / l), origin: r.origin.slice() };
  }
  const M = nodeMatrix(n || {});
  if (n && ['cylinder', 'cone', 'revolve', 'tube'].includes(n.kind)) return { axis: applyD(M, [0, 0, 1]), origin: applyM(M, [0, 0, 0]) };
  if (n && n.kind === 'sk_revolve') {
    const sk = byId(model, (n.params || {}).sketch);
    if (sk && sk.params) {
      const F = planeFrame(sk.params.plane);
      let A = [0, 0], D = [0, 1];
      const ax = n.params.axis;
      if (ax === 'x') D = [1, 0];
      else if (ax && ax !== 'y') {
        const e = (sk.params.ents || []).find((q) => q.id === ax);
        if (e && e.type === 'line') { const L = Math.hypot(e.b[0] - e.a[0], e.b[1] - e.a[1]) || 1; A = e.a; D = [(e.b[0] - e.a[0]) / L, (e.b[1] - e.a[1]) / L]; }
      }
      const Aw = toWorld(F, A[0], A[1]);
      const Dw = [0, 1, 2].map((k) => F.U[k] * D[0] + F.V[k] * D[1]);
      return { axis: applyD(M, Dw), origin: applyM(M, Aw) };
    }
  }
  const polys = ev.solid(model, id);
  const [mn, mx] = polys.length ? bounds(polys) : [[0, 0, 0], [0, 0, 0]];
  return { axis: [0, 0, 1], origin: mn.map((v, i) => (v + mx[i]) / 2) };
}

/** Düğüm 2B işaretli mi (2B akış alanı tüneli ya da 2B taslak çekme) */
const twoDFlag = (n) => !!n && (n.twoD === true || !!(n.params && n.params.twoD));

/**
 * Model 2B mi: görünür her üst düzey gövdenin kendisi ya da alt ağacı 2B işaretli ve görünür bölme yok.
 * (Görünür 3B bir gövde de varsa model 2B sayılmaz: dışa aktarılan yüzeyin z aralığı dilim olmaz.)
 */
export function isTwoD(model) {
  const top = topLevel(model).filter((n) => !n.hidden && !isZoneBody(n));
  if (!top.length || top.some(isPartition)) return false;
  return top.every((n) => twoDFlag(n) || [...descendants(model, n.id)].some((id) => twoDFlag(byId(model, id))));
}

/**
 * Taslaktan çekmeyi 2B akış alanı yapar ya da geri alır: simetrik T kalınlık, eğimsiz; kapaklar back (−z) / front (+z).
 * Yalnız normali ±z olan taslakta. Kapatınca twoD ve hâlâ back / front olan kapak adları silinir.
 */
export function setTwoD(model, id, on, T) {
  const n = byId(model, id);
  if (!n || n.kind !== 'sk_extrude') throw new Error('2B seçeneği yalnız taslaktan çekmede var');
  const rg = n.regions || (n.regions = {});
  if (on) {
    const sk = byId(model, n.params.sketch);
    if (!sk) throw new Error('Önce bir taslak seçin');
    const N = planeFrame(sk.params.plane).N;
    if (Math.abs(N[2]) < 1 - 1e-9) throw new Error('2B için taslak XY düzleminde (normali ±z) olmalı');
    const t = Number(T);
    if (!(t > 0)) throw new Error('Dilim kalınlığı pozitif olmalı');
    n.params.twoD = true; n.params.dir = 'sym'; n.params.d = t; n.params.draft = 0;
    rg.bottom = N[2] > 0 ? 'back' : 'front';
    rg.top = N[2] > 0 ? 'front' : 'back';
  } else {
    delete n.params.twoD;
    for (const k of ['bottom', 'top']) if (rg[k] === 'back' || rg[k] === 'front') delete rg[k];
  }
  return n;
}

/**
 * Eski (nokta listeli) profil çekme / döndürme düğümünü taslak + taslak tabanlı özelliğe çevirir (yalnızca kullanıcı
 * isteyince). Düğüm kimliği korunur (boolean içindeki yeri değişmez); yüz adları yeni anahtarlara taşınır
 * (sideK / segK → eK, capA/capB → start/end). Geometri aynı kalır. → { sketch, node }
 */
export function legacyToSketch(model, id) {
  const n = byId(model, id);
  if (!n || (n.kind !== 'extrude' && n.kind !== 'revolve')) throw new Error('Yalnızca nokta listeli profil çekme / döndürme dönüştürülebilir');
  let pts = cleanProfile(n.params.pts);
  if (n.kind === 'revolve') pts = pts.map((q) => [Math.max(0, q[0]), q[1]]);
  if (pts.length < 3) throw new Error('Profil en az 3 nokta olmalı');
  const tf = n.tf || { t: [0, 0, 0], r: [0, 0, 0], s: [1, 1, 1] };
  const unitScale = (tf.s || [1, 1, 1]).every((x) => Math.abs(x - 1) < 1e-12);
  const lu = [1, 0, 0], lv = n.kind === 'extrude' ? [0, 1, 0] : [0, 0, 1];
  let plane, shift = [0, 0], keepTf = false;
  if (unitScale) {
    const M = trs(tf.t || [0, 0, 0], tf.r || [0, 0, 0], [1, 1, 1]);
    const ap = (v) => [0, 1, 2].map((i) => M[4 * i] * v[0] + M[4 * i + 1] * v[1] + M[4 * i + 2] * v[2]);
    const O = [M[3], M[7], M[11]];
    const U = ap(lu), V = ap(lv);
    const near = (a, b) => a.every((x, i) => Math.abs(x - b[i]) < 1e-12);
    const std = [['XY', [1, 0, 0], [0, 1, 0], 2], ['XZ', [1, 0, 0], [0, 0, 1], 1], ['YZ', [0, 1, 0], [0, 0, 1], 0]]
      .find(([, u, v]) => near(U, u) && near(V, v));
    if (std) {
      plane = { type: std[0], offset: O[std[3]] };
      shift = [dot3(O, std[1]), dot3(O, std[2])];
    } else {
      plane = { type: 'custom', origin: O, normal: [U[1] * V[2] - U[2] * V[1], U[2] * V[0] - U[0] * V[2], U[0] * V[1] - U[1] * V[0]], xdir: U, offset: 0 };
    }
  } else {
    plane = { type: n.kind === 'extrude' ? 'XY' : 'XZ', offset: 0 };
    keepTf = true;
  }
  const params = newSketchParams(plane);
  for (const e of polylineEnts(pts.map((q) => [q[0] + shift[0], q[1] + shift[1]]), true)) addEnt(params, e);
  let axis = 'y';
  if (n.kind === 'revolve' && (shift[0] || shift[1])) axis = addEnt(params, mkLine([shift[0], shift[1]], [shift[0], shift[1] + 1], true)).id;
  const sk = newNode(model, 'sketch', { name: word(`${n.name}_taslak`), params });
  const old = n.regions || {};
  const regions = {};
  for (const [k, v] of Object.entries(old)) {
    const m = /^(?:side|seg)(\d+)$/.exec(k);
    regions[m ? `e${m[1]}` : ({ capA: 'start', capB: 'end' }[k] || k)] = v;
  }
  if (n.kind === 'extrude') {
    const h = Number(n.params.h) || 0;
    n.kind = 'sk_extrude';
    n.params = { sketch: sk.id, regionSel: null, dir: h >= 0 ? 'normal' : 'reverse', d: Math.abs(h), d2: 0, draft: 0 };
  } else {
    n.kind = 'sk_revolve';
    n.params = { sketch: sk.id, regionSel: null, axis, angle: n.params.angle ?? 360, n: n.params.n ?? 48 };
  }
  n.regions = regions;
  n.tf = keepTf ? JSON.parse(JSON.stringify(tf)) : { t: [0, 0, 0], r: [0, 0, 0], s: [1, 1, 1] };
  return { sketch: sk, node: n };
}

/**
 * Çok bölgeli dışa aktarımın sunucuya giden hali (POST /api/cad/export_regions gövdesinin model kısmı), metre cinsinden:
 *   regions    : [{ name, kind, point, gap, volume, patches }]   point = bölge noktası (locationsInMesh),
 *                gap = en dar yerdeki kalınlık (mesh çözünürlüğü buna göre seçilir), patches = bölgenin kendi dış yamaları
 *   interfaces : [{ name, a, b, area }]
 *   stl        : tek ASCII STL (her yama ayrı solid, her arayüz bir kez)
 * R = regionSurface(model, ev), named = namedMesh(model, toMesh(R.surface)); volumeOf(polys) verilmezse toMesh ile hesaplanır.
 */
export function regionExport(model, R, named, stem, volumeOf) {
  const uf = model.unit === 'mm' ? 0.001 : 1;
  const vol = volumeOf || ((polys) => toMesh(polys).volume);
  return {
    stl: toSTL(scaleMesh(named, uf), word(stem)),
    regions: R.regions.map((r) => ({
      name: r.name, kind: r.kind, point: r.point ? r.point.map((x) => +(x * uf).toPrecision(9)) : null, gap: r.gap * uf,
      volume: vol(r.polys) * uf ** 3, patches: [...new Set(r.free.map((q) => tagName(model, q.tag)))] })),
    interfaces: R.interfaces.map((q) => ({ name: q.name, a: q.a, b: q.b, area: q.area * uf * uf })),
  };
}

/** Dışa aktarma ölçeği: model mm ise 0.001 ile çarpılmış kopya ağ (m cinsinden STL). */
export function scaleMesh(me, f) {
  if (!f || f === 1) return me;
  const positions = Float64Array.from(me.positions, (x) => x * f);
  return { ...me, positions, bounds: me.bounds ? me.bounds.map((v) => v.map((x) => x * f)) : me.bounds };
}

export { toMesh, toSTL, bounds, mul, interiorPoint, pointInSolid };
