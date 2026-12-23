// node tests/cad/test_sketch.mjs — taslak (sketch) ve taslak tabanlı özellikler: döngü/bölge bulma (delikler),
// köşe yuvarlama (teğetlik, yarıçap), pah, kırpma, ayna, ofset, DXF / nokta içe aktarma, çekme (delikli, eğimli),
// döndürme (tam/kısmi), süpürme (açık/kapalı yol), loft, Ahmed gövdesi (iki çekmenin kesişimi + tünel), yüz anahtarı
// kararlılığı, değerlendirme önbelleği, silme engeli ve eski model uyumluluğu (nokta listeli çekme).
import { existsSync, readFileSync } from 'node:fs';
import {
  Evaluator, newModel, newNode, toMesh, namedMesh, setFaceName, addTunnel, bounds, legacyToSketch, deleteBlockers, topLevel, parsePoints,
} from '../../web/js/cad/model.js';
import {
  analyze, addEnt, mkLine, rectEnts, polylineEnts, slotEnts, ellipseEnt, findCorner, fillet, chamfer, trim, mirror, offsetLoop, transformEnts, parseDXF,
  ends, entById, sweepOf, angOf, dist, newSketchParams, arc3, pathChain, setRef, refsAt,
} from '../../web/js/cad/sketch.js';
import { triangulateRings } from '../../web/js/cad/kernel.js';

let fails = 0;
const ck = (name, ok, info = '') => { console.log(`${ok ? 'ok  ' : 'FAIL'} ${name} ${info}`); if (!ok) fails++; };
const near = (a, b, tol) => Math.abs(a - b) <= tol;
const mesh = (m) => { const ev = new Evaluator(); const me = namedMesh(m, toMesh(ev.result(m))); return { me, ev }; };
const closed = (me) => me.nOpen === 0 && me.nNonManifold === 0;
const errs = (ev) => [...ev.errors.values()].join(' | ');
const sk = (plane, tess) => { const p = newSketchParams(plane); if (tess) p.tess = tess; return p; };
const add = (p, ...es) => es.flat().map((e) => addEnt(p, e));
const circle = (c, r, cons) => ({ type: 'circle', c, r, ...(cons ? { cons: true } : {}) });
const sketchNode = (m, params, name) => newNode(m, 'sketch', { params, ...(name ? { name } : {}) });
const regionAreas = (me) => {
  const area = {};
  const P = me.positions;
  for (let t = 0; t < me.tris.length / 3; t++) {
    const i = me.tris[3 * t], j = me.tris[3 * t + 1], k = me.tris[3 * t + 2];
    const u = [P[3 * j] - P[3 * i], P[3 * j + 1] - P[3 * i + 1], P[3 * j + 2] - P[3 * i + 2]];
    const v = [P[3 * k] - P[3 * i], P[3 * k + 1] - P[3 * i + 1], P[3 * k + 2] - P[3 * i + 2]];
    const a = Math.hypot(u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0]) / 2;
    const nm = me.regions[me.tags[t]];
    area[nm] = (area[nm] || 0) + a;
  }
  return area;
};
const ngon = (n) => (n / (2 * Math.PI)) * Math.sin((2 * Math.PI) / n);     // düzgün n-gen alanı / daire alanı

// ---------------------------------------------------------------------------------------------------------------
{ // döngü / bölge bulma: dış dikdörtgen + daire delik + delik içinde ada; açık çizgi; yardımcı çizgi; kesişme
  const p = sk();
  add(p, rectEnts([0, 0], [4, 2]), circle([2, 1], 0.8), rectEnts([1.8, 0.8], [2.2, 1.2]));
  add(p, mkLine([5, 0], [6, 1]));                      // açık çizgi
  add(p, mkLine([0, -1], [4, 3], true));               // yardımcı (profili bozmaz)
  const an = analyze(p);
  const outer = an.regions.find((r) => r.holes.length === 1);
  const island = an.regions.find((r) => !r.holes.length);
  ck('regions: outer with hole + island', an.regions.length === 2 && outer && island, JSON.stringify(an.regions.map((r) => [r.id, r.holes.length, +r.area.toFixed(4)])));
  ck('region areas', outer && near(outer.area, 8 - Math.PI * 0.64 * ngon(64), 1e-9) && near(island.area, 0.16, 1e-12), outer && `${outer.area}`);
  ck('open ends reported', an.openEnds.length === 2 && an.branches.length === 0 && an.crossings.length === 0, `open=${an.openEnds.length} br=${an.branches.length} x=${an.crossings.length}`);
  const q = sk();
  add(q, rectEnts([0, 0], [2, 2]), rectEnts([1, 1], [3, 3]));
  const aq = analyze(q);
  ck('crossing loops flagged', aq.crossings.length >= 2 && aq.regions.every((r) => r.bad), `x=${aq.crossings.length}`);
  const b = sk();
  add(b, rectEnts([0, 0], [2, 1]), mkLine([2, 0], [3, -1]));
  const ab = analyze(b);
  ck('branch reported', ab.branches.length === 1 && ab.openEnds.length === 1 && ab.regions.length === 0, `br=${ab.branches.length}`);
  // tolerans içindeki uçlar birleşir (DXF benzeri küçük boşluk)
  const g = sk();
  add(g, mkLine([0, 0], [1, 0]), mkLine([1, 1e-8], [1, 1]), mkLine([1, 1], [0, 1]), mkLine([0, 1], [0, 0]));
  ck('gap within tolerance chains', analyze(g).regions.length === 1);
}

{ // kapak üçgenlemesi: birden çok delik
  const outer = [[0, 0], [10, 0], [10, 6], [0, 6]];
  const hole = (cx, cy, r, n = 24) => Array.from({ length: n }, (_, i) => [cx + r * Math.cos((2 * Math.PI * i) / n), cy + r * Math.sin((2 * Math.PI * i) / n)]);
  const rings = [outer, hole(2, 3, 1), hole(5, 3, 1), hole(8, 3, 1), [[4, 0.5], [6, 0.5], [6, 1], [4, 1]]];
  const tris = triangulateRings(rings);
  const pts = rings.flat();
  let A = 0;
  for (const [i, j, k] of tris) A += ((pts[j][0] - pts[i][0]) * (pts[k][1] - pts[i][1]) - (pts[j][1] - pts[i][1]) * (pts[k][0] - pts[i][0])) / 2;
  const holeA = 3 * 0.5 * 24 * Math.sin((2 * Math.PI) / 24) + 1;
  ck('triangulateRings multi-hole area', near(A, 60 - holeA, 1e-9), `${A} vs ${60 - holeA}`);
}

// ---------------------------------------------------------------------------------------------------------------
{ // köşe yuvarlama: çizgi–çizgi (teğetlik, yarıçap), çizgi–yay
  const p = sk();
  add(p, rectEnts([0, 0], [2, 1]));
  const c = findCorner(p, [2, 1], 0.01);
  const r = 0.3;
  const arc = fillet(p, c, r);
  const e1 = entById(p, c.a.id), e2 = entById(p, c.b.id);
  const [s, t] = ends(arc);
  const touches = (e, q) => ends(e).some((x) => dist(x, q) < 1e-12);
  const tang = (e, T) => { const d = [e.b[0] - e.a[0], e.b[1] - e.a[1]]; return Math.abs((T[0] - arc.c[0]) * d[0] + (T[1] - arc.c[1]) * d[1]) / Math.hypot(...d); };
  ck('fillet radius & centre', near(arc.r, r, 1e-12) && near(arc.c[0], 1.7, 1e-12) && near(arc.c[1], 0.7, 1e-12) && near(sweepOf(arc), 90, 1e-9), JSON.stringify(arc));
  ck('fillet endpoints on trimmed lines', (touches(e1, s) || touches(e1, t)) && (touches(e2, s) || touches(e2, t)));
  ck('fillet tangency', tang(e1, touches(e1, s) ? s : t) < 1e-12 && tang(e2, touches(e2, s) ? s : t) < 1e-12);
  const an = analyze(p);
  ck('filleted rect area', an.regions.length === 1 && near(an.regions[0].area, 2 - (r * r - Math.PI * r * r / 4 * ngon(64) / 1) , 2e-3), `${an.regions[0] && an.regions[0].area}`);
  // çizgi–yay köşesi: "D" biçimi (dik çizgi + sağ yarım daire), köşe (0, 1)
  const q = sk();
  add(q, { type: 'arc', c: [0, 0], r: 1, a0: 270, a1: 90 }, mkLine([0, 1], [0, -1]));
  const c2 = findCorner(q, [0, 1], 0.01);
  const a2 = fillet(q, c2, 0.1);
  const big = q.ents.find((e) => e.type === 'arc' && e.r === 1);
  ck('line–arc fillet tangent', near(dist(a2.c, big.c), 0.9, 1e-9) && near(a2.c[0], 0.1, 1e-9) && near(a2.r, 0.1, 1e-12), JSON.stringify(a2));
  ck('line–arc fillet keeps loop closed', analyze(q).regions.length === 1 && analyze(q).openEnds.length === 0);
  // pah
  const h = sk();
  add(h, rectEnts([0, 0], [1, 1]));
  chamfer(h, findCorner(h, [0, 0], 0.01), 0.2);
  ck('chamfer area', near(analyze(h).regions[0].area, 1 - 0.02, 1e-12), `${analyze(h).regions[0].area}`);
}

{ // kırpma: X kesişimi, ortadan bölme, daireden yay
  const p = sk();
  const [a, b] = add(p, mkLine([0, 0], [2, 2]), mkLine([0, 2], [2, 0]));
  ck('trim end piece', trim(p, a.id, [1.8, 1.8]) === 'trimmed' && near(a.b[0], 1, 1e-12) && near(a.b[1], 1, 1e-12), JSON.stringify(a));
  void b;
  const q = sk();
  const [l] = add(q, mkLine([0, 0], [4, 0]), mkLine([1, -1], [1, 1]), mkLine([3, -1], [3, 1]));
  ck('trim middle splits', trim(q, l.id, [2, 0]) === 'split' && q.ents.length === 4 && near(l.b[0], 1, 1e-12) && q.ents.some((e) => e.type === 'line' && near(e.a[0], 3, 1e-12) && near(e.b[0], 4, 1e-12)));
  const c = sk();
  const [ci] = add(c, circle([0, 0], 1), mkLine([-2, 0], [2, 0]));
  ck('trim circle → arc', trim(c, ci.id, [0, -1]) === 'trimmed' && ci.type === 'arc' && near(sweepOf(ci), 180, 1e-9) && near(ci.a0, 0, 1e-9), JSON.stringify(ci));
  const d = sk();
  const [lone] = add(d, mkLine([0, 0], [1, 0]));
  ck('trim isolated deletes', trim(d, lone.id, [0.5, 0]) === 'deleted' && d.ents.length === 0);
}

{ // ayna, taşıma/döndürme, ofset, sürükleme (yay ucu, süpürme açısı korunur)
  const p = sk();
  const ax = addEnt(p, mkLine([0, -1], [0, 1], true));
  const [l, ar] = add(p, mkLine([1, 0], [2, 1]), { type: 'arc', c: [1, 0], r: 0.5, a0: 0, a1: 90 });
  const ids = mirror(p, [l.id, ar.id], ax.id, true);
  const ml = entById(p, ids[0]), ma = entById(p, ids[1]);
  ck('mirror line', near(ml.a[0], -1, 1e-12) && near(ml.b[0], -2, 1e-12) && near(ml.b[1], 1, 1e-12));
  ck('mirror arc', near(ma.c[0], -1, 1e-12) && near(ma.a0, 90, 1e-9) && near(ma.a1, 180, 1e-9), JSON.stringify(ma));
  transformEnts(p, [l.id], { rot: 90, cx: 0, cy: 0 });
  ck('rotate line', near(l.a[0], 0, 1e-12) && near(l.a[1], 1, 1e-12) && near(l.b[0], -1, 1e-12) && near(l.b[1], 2, 1e-12), JSON.stringify(l));
  const o = sk();
  const rect = add(o, rectEnts([0, 0], [2, 1]));
  fillet(o, findCorner(o, [2, 1], 0.01), 0.2);
  const made = offsetLoop(o, rect[0].id, 0.1);
  const an = analyze(o);
  const outerR = an.regions.find((r) => r.holes.length === 1);
  const offArc = made.map((id) => entById(o, id)).find((e) => e.type === 'arc');
  ck('offset loop (outward)', made.length === 5 && outerR && offArc && near(offArc.r, 0.3, 1e-12), `made=${made.length} regions=${an.regions.length}`);
  const ring = an.loops[outerR.outer];
  const W = 2.2, H = 1.2, rr = 0.3;
  ck('offset loop area', near(Math.abs(ring.area), W * H - (rr * rr - Math.PI * rr * rr / 4) - (1 - ngon(64)) * Math.PI * rr * rr / 4, 1e-6), `${Math.abs(ring.area)}`);
  const inner = sk();
  const sq = add(inner, rectEnts([0, 0], [1, 1]));
  offsetLoop(inner, sq[1].id, -0.25);
  ck('offset loop (inward)', analyze(inner).regions.some((r) => r.holes.length === 1 && near(r.area, 0.75, 1e-12)));
  // sürükleme: paylaşılan uç birlikte taşınır, yayın süpürme açısı korunur
  const dg = sk();
  add(dg, mkLine([0, 0], [1, 0]), { type: 'arc', c: [1, 0.5], r: 0.5, a0: 270, a1: 90 }, mkLine([1, 1], [0, 1]), mkLine([0, 1], [0, 0]));
  const refs = refsAt(dg, [1, 0], 1e-9, { centres: false });
  for (const rf of refs) setRef(dg, rf, [1.2, 0]);
  const arc = dg.ents.find((e) => e.type === 'arc');
  ck('drag shared point keeps loop', refs.length === 2 && near(sweepOf(arc), 180, 1e-9) && analyze(dg).regions.length === 1, `refs=${refs.length}`);
}

{ // içe aktarma: nokta listesi ve ASCII DXF (LINE, ARC, CIRCLE, LWPOLYLINE + bulge)
  const p = sk();
  add(p, polylineEnts(parsePoints('(0 0) (1 0) (1 0.5) (0.5 0.8) (0 0.5)'), true));
  ck('points import → closed polyline', analyze(p).regions.length === 1 && near(analyze(p).regions[0].area, 0.65, 1e-12));
  const dxf = ['0', 'SECTION', '2', 'ENTITIES',
    '0', 'LWPOLYLINE', '8', '0', '90', '4', '70', '1', '10', '0', '20', '0', '10', '2', '20', '0', '42', '1', '10', '2', '20', '1', '10', '0', '20', '1',
    '0', 'CIRCLE', '8', '0', '10', '0.5', '20', '0.5', '40', '0.2',
    '0', 'LINE', '8', '0', '10', '5', '20', '0', '11', '6', '21', '0',
    '0', 'ARC', '8', '0', '10', '5', '20', '0', '40', '1', '50', '0', '51', '180',
    '0', 'ENDSEC', '0', 'EOF'].join('\n');
  const ents = parseDXF(dxf, 1);
  ck('dxf entity types', ents.length === 7 && ents.filter((e) => e.type === 'arc').length === 2 && ents.some((e) => e.type === 'circle'), ents.map((e) => e.type).join(','));
  const q = sk();
  add(q, ents);
  const aq = analyze(q);
  const half = aq.regions.find((r) => r.holes.length === 1);
  ck('dxf bulge arc + hole region', half && near(half.area, 2 + Math.PI * 0.125 * ngon(64) - Math.PI * 0.04 * ngon(64), 1e-9), `${half && half.area}`);
  ck('dxf mm scale', near(parseDXF(dxf, 0.001)[0].b[0], 0.002, 1e-15));
}

// ---------------------------------------------------------------------------------------------------------------
{ // çekme: delikli bölge (kapalı ağ, hacim %1 içinde), yönler, eğim açısı
  const m = newModel('t');
  const p = sk(undefined, { mode: 'n', n: 128 });
  add(p, rectEnts([0, 0], [2, 1]), circle([0.6, 0.5], 0.3), circle([1.4, 0.5], 0.2));
  const s = sketchNode(m, p);
  const f = newNode(m, 'sk_extrude', { params: { sketch: s.id, dir: 'normal', d: 0.4, draft: 0 } });
  const { me, ev } = mesh(m);
  const V = (2 - Math.PI * (0.09 + 0.04)) * 0.4;
  ck('extrude with holes closed', closed(me) && !ev.errors.size, `open=${me.nOpen} nm=${me.nNonManifold} ${errs(ev)}`);
  ck('extrude with holes volume', near(me.volume, V, 0.01 * V), `${me.volume} vs ${V}`);
  ck('extrude top/bottom', near(me.bounds[0][2], 0, 1e-12) && near(me.bounds[1][2], 0.4, 1e-12));
  ck('sketch not a body', topLevel(m).length === 1 && topLevel(m)[0].id === f.id);
  for (const [dir, z0, z1] of [['reverse', -0.4, 0], ['sym', -0.2, 0.2], ['two', -0.1, 0.4]]) {
    f.params.dir = dir; f.params.d2 = 0.1;
    const r = mesh(m);
    ck(`extrude dir=${dir}`, closed(r.me) && near(r.me.bounds[0][2], z0, 1e-12) && near(r.me.bounds[1][2], z1, 1e-12), `${r.me.bounds[0][2]}..${r.me.bounds[1][2]}`);
  }
  f.params.dir = 'normal';
  f.params.draft = 5;
  const r = mesh(m);
  const t = Math.tan(5 * Math.PI / 180) * 0.4;
  const top = (2 - 2 * t) * (1 - 2 * t) - Math.PI * ((0.3 + t) ** 2 + (0.2 + t) ** 2);
  const Vd = (0.4 / 3) * (2 - Math.PI * 0.13 + top + Math.sqrt((2 - Math.PI * 0.13) * top));
  ck('extrude with draft closed', closed(r.me) && !r.ev.errors.size, `open=${r.me.nOpen} ${errs(r.ev)}`);
  ck('extrude with draft volume', near(r.me.volume, Vd, 0.02 * Vd), `${r.me.volume} vs ~${Vd}`);
  f.params.draft = 60;
  const r2 = mesh(m);
  ck('extrude excessive draft → error', /Eğim/.test(errs(r2.ev)), errs(r2.ev));
  // bölge seçimi
  f.params.draft = 0;
  const p2 = sk();
  add(p2, rectEnts([0, 0], [1, 1]), rectEnts([2, 0], [3, 1]));
  const s2 = sketchNode(m, p2);
  const f2 = newNode(m, 'sk_extrude', { params: { sketch: s2.id, d: 1, regionSel: [analyze(p2).regions[1].id] } });
  const ev2 = new Evaluator();
  const me2 = toMesh(ev2.solid(m, f2.id));
  ck('region subset', near(me2.volume, 1, 1e-12) && near(me2.bounds[0][0], 2, 1e-12), `${me2.volume}`);
}

{ // döndürme: tam ve kısmi (hacim), eksen olarak yardımcı çizgi
  const m = newModel('t');
  const p = sk({ type: 'XZ', offset: 0 });
  add(p, rectEnts([0.5, 0], [1, 0.4]));
  const s = sketchNode(m, p);
  const n = 96;
  const f = newNode(m, 'sk_revolve', { name: 'halka', split: true, params: { sketch: s.id, axis: 'y', angle: 360, n } });
  const V = Math.PI * (1 - 0.25) * 0.4 * ngon(n);
  let { me, ev } = mesh(m);
  ck('revolve full closed', closed(me) && !ev.errors.size, `open=${me.nOpen} ${errs(ev)}`);
  ck('revolve full volume', near(me.volume, V, 1e-9 * V), `${me.volume} vs ${V}`);
  f.params.angle = 90;
  ({ me, ev } = mesh(m));
  const Vq = Math.PI * (1 - 0.25) * 0.4 * ngon(n) / 4;
  ck('revolve partial closed + caps', closed(me) && me.regions.includes('halka_start') && me.regions.includes('halka_end'), me.regions.join(','));
  ck('revolve partial volume', near(me.volume, Vq, 1e-9 * Vq), `${me.volume} vs ${Vq}`);
  // yardımcı çizgi ekseni (x = 2'de dikey), profil ekseni değiyor (kapalı uç)
  const q = sk({ type: 'XY', offset: 0 });
  add(q, polylineEnts([[2, 0], [3, 0], [3, 1], [2, 1]], true));
  const axl = addEnt(q, mkLine([2, -1], [2, 2], true));
  const s2 = sketchNode(m, q);
  const g = newNode(m, 'sk_revolve', { params: { sketch: s2.id, axis: axl.id, angle: 360, n: 64 } });
  const ev2 = new Evaluator();
  const me2 = toMesh(ev2.solid(m, g.id));
  const Vc = Math.PI * 1 * 1 * ngon(64);
  ck('revolve about construction line', me2.nOpen === 0 && near(me2.volume, Vc, 1e-9), `${me2.volume} vs ${Vc} ${errs(ev2)}`);
  // eksenin iki yanına taşan profil → hata
  q.ents[0].a = [1.5, 0]; q.ents[3].b = [1.5, 0];
  const ev3 = new Evaluator();
  ev3.solid(m, g.id);
  ck('revolve crossing axis → error', /iki yanına/.test(errs(ev3)), errs(ev3));
}

{ // süpürme: açık yol (çizgi + yay + çizgi), kapalı yol (simit)
  const m = newModel('t');
  const prof = sk({ type: 'YZ', offset: 0 }, { mode: 'n', n: 64 });
  add(prof, circle([0, 0], 0.05));
  const sp = sketchNode(m, prof, 'kesit');
  const path = sk({ type: 'XY', offset: 0 }, { mode: 'n', n: 128 });
  add(path, mkLine([0, 0], [1, 0]), mkLine([1, 0], [1, 1]));
  fillet(path, findCorner(path, [1, 0], 0.01), 0.3);
  const pn = sketchNode(m, path, 'yol');
  const f = newNode(m, 'sweep', { name: 'boru', split: true, params: { profile: sp.id, path: pn.id } });
  const { me, ev } = mesh(m);
  const L = 0.7 + 0.7 + Math.PI * 0.3 / 2;
  const V = Math.PI * 0.05 * 0.05 * ngon(64) * L;
  ck('sweep open closed mesh', closed(me) && !ev.errors.size, `open=${me.nOpen} nm=${me.nNonManifold} ${errs(ev)}`);
  ck('sweep open volume', near(me.volume, V, 0.01 * V), `${me.volume} vs ${V}`);
  ck('sweep caps', me.regions.includes('boru_start') && me.regions.includes('boru_end'), me.regions.join(','));
  // kapalı yol: R = 0.5 daire, profil XZ düzleminde (0.5, 0) merkezli r = 0.1
  const m2 = newModel('t');
  const pr2 = sk({ type: 'XZ', offset: 0 }, { mode: 'n', n: 48 });
  add(pr2, circle([0.5, 0], 0.1));
  const pa2 = sk({ type: 'XY', offset: 0 }, { mode: 'n', n: 96 });
  add(pa2, circle([0, 0], 0.5));
  const a = sketchNode(m2, pr2), b = sketchNode(m2, pa2);
  newNode(m2, 'sweep', { params: { profile: a.id, path: b.id } });
  const r2 = mesh(m2);
  const Vt = 2 * Math.PI * Math.PI * 0.5 * 0.01;
  ck('sweep closed path (torus)', closed(r2.me) && near(r2.me.volume, Vt, 0.01 * Vt), `open=${r2.me.nOpen} V=${r2.me.volume} vs ${Vt} ${errs(r2.ev)}`);
  ck('path chain closed', pathChain(pa2).closed && !pathChain(path).closed);
  void f;
}

{ // loft: kare → daire, iki eşit kare (hacim kesin)
  const m = newModel('t');
  const a = sk({ type: 'XY', offset: 0 }), b = sk({ type: 'XY', offset: 1 });
  add(a, rectEnts([-0.5, -0.5], [0.5, 0.5]));
  add(b, circle([0, 0], 0.4));
  const sa = sketchNode(m, a), sb = sketchNode(m, b);
  newNode(m, 'loft', { name: 'gecis', split: true, params: { sections: [sa.id, sb.id] } });
  const { me, ev } = mesh(m);
  ck('loft square→circle closed', closed(me) && !ev.errors.size, `open=${me.nOpen} nm=${me.nNonManifold} ${errs(ev)}`);
  ck('loft volume plausible', me.volume > Math.PI * 0.16 && me.volume < 1, `${me.volume}`);
  ck('loft caps', me.regions.includes('gecis_start') && me.regions.includes('gecis_end'), me.regions.join(','));
  const m2 = newModel('t');
  const c = sk({ type: 'XY', offset: 0 }), d = sk({ type: 'XY', offset: 2 }), e = sk({ type: 'XY', offset: 3 });
  add(c, rectEnts([0, 0], [1, 1])); add(d, polylineEnts([[1, 1], [0, 1], [0, 0], [1, 0]], true)); add(e, rectEnts([0.25, 0.25], [0.75, 0.75]));
  const ids = [c, d, e].map((x) => sketchNode(m2, x).id);
  newNode(m2, 'loft', { params: { sections: ids } });
  const r2 = mesh(m2);
  const V2 = 2 + (1 / 3) * (1 + 0.25 + 0.5);
  ck('loft prism + frustum (3 sections, reversed loop)', closed(r2.me) && near(r2.me.volume, V2, 1e-9), `V=${r2.me.volume} vs ${V2} open=${r2.me.nOpen} ${errs(r2.ev)}`);
}

// ---------------------------------------------------------------------------------------------------------------
{ // Ahmed gövdesi: yan profil (XZ, ön üst/alt köşeler R = 0.1) ∩ üst görünüş (XY, ön köşeler R = 0.1), sonra tünelden çıkar
  const m = newModel('ahmed');
  const R = 0.1, L = 1.044, Hh = 0.288, W = 0.389, z0 = 0.05;
  const side = sk({ type: 'XZ', offset: 0 }, { mode: 'n', n: 64 });
  add(side, polylineEnts([[0, z0], [L, z0], [L, z0 + 0.1845], [0.822, z0 + Hh], [0, z0 + Hh]], true));
  fillet(side, findCorner(side, [0, z0], 1e-6), R);
  fillet(side, findCorner(side, [0, z0 + Hh], 1e-6), R);
  const top = sk({ type: 'XY', offset: z0 }, { mode: 'n', n: 64 });
  add(top, rectEnts([0, -W / 2], [L, W / 2]));
  fillet(top, findCorner(top, [0, -W / 2], 1e-6), R);
  fillet(top, findCorner(top, [0, W / 2], 1e-6), R);
  const s1 = sketchNode(m, side, 'yan'), s2 = sketchNode(m, top, 'ust');
  const e1 = newNode(m, 'sk_extrude', { name: 'yan_cekme', params: { sketch: s1.id, dir: 'sym', d: W } });
  const e2 = newNode(m, 'sk_extrude', { name: 'ust_cekme', params: { sketch: s2.id, dir: 'normal', d: Hh } });
  const body = newNode(m, 'boolean', { name: 'ahmed', op: 'intersect', children: [e1.id, e2.id], params: {} });
  const ev = new Evaluator();
  const bm = toMesh(ev.solid(m, body.id));
  // analitik hacim (ç-gen yaklaşık): x ∈ [0, R]'de iki yuvarlatma kesiti, sonra prizma + arka eğim
  const shrink = (x) => R - Math.sqrt(Math.max(0, R * R - (R - x) ** 2));
  let Vn = 0;
  const N = 20000;
  for (let i = 0; i < N; i++) { const x = (i + 0.5) * R / N; Vn += (Hh - 2 * shrink(x)) * (W - 2 * shrink(x)) * R / N; }
  Vn += Hh * W * (0.822 - R) + W * (L - 0.822) * (Hh + 0.1845) / 2;
  ck('ahmed body closed', bm.nOpen === 0 && bm.nNonManifold === 0 && !ev.errors.size, `open=${bm.nOpen} nm=${bm.nNonManifold} ${errs(ev)}`);
  ck('ahmed body volume', near(bm.volume, Vn, 0.005 * Vn), `${bm.volume} vs ${Vn}`);
  ck('ahmed body bounds', near(bm.bounds[0][0], 0, 1e-9) && near(bm.bounds[1][0], L, 1e-9) && near(bm.bounds[0][1], -W / 2, 1e-9) && near(bm.bounds[1][1], W / 2, 1e-9) && near(bm.bounds[0][2], z0, 1e-9) && near(bm.bounds[1][2], z0 + Hh, 1e-9),
    JSON.stringify(bm.bounds));
  // dört ön kenar yuvarlatılmış: x = 0'da yalnızca R'den uzak düz ön yüz kalır, köşe noktaları gövdenin dışında
  const P = bm.positions;
  let cornerHit = false;
  for (let i = 0; i < P.length / 3; i++) {
    const x = P[3 * i], y = P[3 * i + 1], z = P[3 * i + 2];
    if (x < 1e-9 && (Math.abs(Math.abs(y) - W / 2) < 1e-6 || Math.abs(z - z0) < 1e-6 || Math.abs(z - z0 - Hh) < 1e-6)) cornerHit = true;
  }
  ck('ahmed four rounded front edges', !cornerHit);
  const { bool } = addTunnel(m, [body.id], bounds(ev.solid(m, body.id)), { up: 2, down: 4, side: 2, top: 2, ground: false });
  const ev2 = new Evaluator();
  const tm = namedMesh(m, toMesh(ev2.result(m)));
  const tb = ev2.solid(m, bool.children[0]);
  const Vbox = toMesh(tb).volume;
  ck('ahmed in tunnel closed', closed(tm) && !ev2.errors.size, `open=${tm.nOpen} nm=${tm.nNonManifold} ${errs(ev2)}`);
  ck('ahmed in tunnel volume', near(tm.volume, Vbox - bm.volume, 1e-6 * Vbox), `${tm.volume} vs ${Vbox - bm.volume}`);
  ck('ahmed patches', ['inlet', 'outlet', 'sides'].every((r) => tm.regions.includes(r)), tm.regions.join(','));
}

{ // yüz anahtarı kararlılığı: taslak düzenlenince (köşe yuvarlama, uç taşıma) ad korunur; önbellek yenilenir
  const m = newModel('t');
  const p = sk();
  const [b, r, t, l] = add(p, rectEnts([0, 0], [2, 1]));
  void t; void l;
  const s = sketchNode(m, p);
  const f = newNode(m, 'sk_extrude', { name: 'k', params: { sketch: s.id, d: 0.5 } });
  setFaceName(m, `${f.id}|${r.id}`, 'inlet');
  setFaceName(m, `${f.id}|top`, 'ust');
  const ev = new Evaluator();
  const me1 = namedMesh(m, toMesh(ev.result(m)));
  const a1 = regionAreas(me1);
  ck('named face before edit', near(a1.inlet, 0.5, 1e-12) && near(a1.ust, 2, 1e-12), JSON.stringify(a1));
  fillet(p, findCorner(p, [2, 1], 0.01), 0.25);     // r'yi kırpar, yeni yay ekler
  const me2 = namedMesh(m, toMesh(ev.result(m)));      // aynı Evaluator: anahtar taslak içeriğini içerir
  const a2 = regionAreas(me2);
  ck('named face after fillet', near(a2.inlet, 0.75 * 0.5, 1e-12) && me2.regions.includes('ust'), JSON.stringify(a2));
  ck('memo invalidated by sketch edit', !near(me1.volume, me2.volume, 1e-9), `${me1.volume} → ${me2.volume}`);
  for (const rf of refsAt(p, [2, 0], 1e-9, { centres: false })) setRef(p, rf, [3, 0]);
  const a3 = regionAreas(namedMesh(m, toMesh(ev.result(m))));
  ck('named face after moving a vertex', near(a3.inlet, Math.hypot(1, 0.75) * 0.5, 1e-9) && b.id === 'e1', JSON.stringify(a3));
  // silme engeli
  ck('delete blocker for used sketch', deleteBlockers(m, [s.id]).length === 1 && deleteBlockers(m, [s.id, f.id]).length === 0);
  // grup adlandırma (@sides / @caps) taslak özelliğinde çalışır
  const m3 = newModel('t');
  const q = sk(); add(q, circle([0, 0], 0.5));
  const s3 = sketchNode(m3, q);
  newNode(m3, 'sk_extrude', { split: true, params: { sketch: s3.id, d: 1 }, regions: { '@sides': 'wall', '@caps': 'ends' } });
  const me3 = mesh(m3).me;
  ck('groups on sketch feature', me3.regions.length === 2 && me3.regions.includes('wall') && me3.regions.includes('ends'), me3.regions.join(','));
}

{ // birleşim / çıkarma / kesişim: mevcut boolean düğümüyle (hedef önce, özellik sonra)
  const m = newModel('t');
  const box = newNode(m, 'box', { params: { size: [2, 2, 2] } });
  const p = sk({ type: 'XY', offset: -1 });
  add(p, circle([0, 0], 0.5));
  const s = sketchNode(m, p);
  const f = newNode(m, 'sk_extrude', { params: { sketch: s.id, d: 2 } });
  newNode(m, 'boolean', { op: 'subtract', children: [box.id, f.id], params: {} });
  const { me, ev } = mesh(m);
  const V = 8 - Math.PI * 0.25 * ngon(64) * 2;
  ck('cut through box', closed(me) && near(me.volume, V, 1e-9) && !ev.errors.size, `${me.volume} vs ${V} ${errs(ev)}`);
}

// ---------------------------------------------------------------------------------------------------------------
{ // eski model uyumluluğu: ahmed.json (nokta listeli çekme + kutu + boolean) aynen değerlendirilir
  const AHMED = { version: 1, name: 'ahmed', seq: 3, nodes: [
    { id: 'n1', kind: 'extrude', name: 'ahmed', params: { pts: [[0.1, 0], [1.044, 0], [1.044, 0.1845], [0.822, 0.288], [0.1, 0.288], [0.08049, 0.28608], [0.06173, 0.28039], [0.04444, 0.27115], [0.02929, 0.25871], [0.01685, 0.24356], [0.00761, 0.22627], [0.00192, 0.20751], [0, 0.18799999999999997], [0, 0.1], [0.00192, 0.08049], [0.00761, 0.06173], [0.01685, 0.04444], [0.02929, 0.02929], [0.04444, 0.01685], [0.06173, 0.00761], [0.08049, 0.00192]], h: 0.389 },
      tf: { t: [0, 0.1945, 0.05], r: [90, 0, 0], s: [1, 1, 1] }, split: false, regions: {}, hidden: false },
    { id: 'n2', kind: 'box', name: 'tunel', params: { size: [7.300000000000001, 2.4, 1.15] }, tf: { t: [1.55, 0, 0.575], r: [0, 0, 0], s: [1, 1, 1] }, split: true,
      regions: { xmin: 'inlet', xmax: 'outlet', zmin: 'ground', ymin: 'sides', ymax: 'sides', zmax: 'sides' }, hidden: false },
    { id: 'n3', kind: 'boolean', name: 'akis_alani', params: {}, tf: { t: [0, 0, 0], r: [0, 0, 0], s: [1, 1, 1] }, split: false, regions: {}, hidden: false, op: 'subtract', children: ['n2', 'n1'] },
  ] };
  // taban çizgisi (değişiklikten önceki kodla ölçüldü): 92 üçgen, 50 nokta, V = 20.03721616912898
  const BASE = { nT: 92, nP: 50, V: 20.03721616912898, Vbody: 0.1107838308710001 };
  const models = [['embedded', AHMED]];
  const real = 'C:/Users/saidc/mf-sandbox/demo/myFoam/cases/ahmed/cad/ahmed.json';
  if (existsSync(real)) models.push(['sandbox file', JSON.parse(readFileSync(real, 'utf8'))]);
  for (const [label, mdl] of models) {
    const { me, ev } = mesh(JSON.parse(JSON.stringify(mdl)));
    ck(`old ahmed.json (${label}) unchanged`, me.nTriangles === BASE.nT && me.nPoints === BASE.nP && me.volume === BASE.V && closed(me) && !ev.errors.size, `tri=${me.nTriangles} V=${me.volume}`);
  }
  // "Taslak düzenleyicide aç": dönüşüm aynı geometriyi verir, düğüm kimliği ve boolean yeri korunur
  const m = JSON.parse(JSON.stringify(AHMED));
  m.nodes[0].regions = { side13: 'burun', top: 'yan_yuz' };
  const { sketch, node } = legacyToSketch(m, 'n1');
  ck('legacy → sketch plane XZ', sketch.params.plane.type === 'XZ' && near(sketch.params.plane.offset, 0.1945, 1e-12) && sketch.params.ents.length === 21, JSON.stringify(sketch.params.plane));
  ck('legacy → feature in place', node.id === 'n1' && node.kind === 'sk_extrude' && m.nodes.find((x) => x.id === 'n3').children.includes('n1') && node.regions.e13 === 'burun');
  const ev = new Evaluator();
  const body = toMesh(ev.solid(m, 'n1'));
  ck('legacy → same body volume', near(body.volume, BASE.Vbody, 1e-12) && body.nOpen === 0, `${body.volume} vs ${BASE.Vbody} ${errs(ev)}`);
  const all = namedMesh(m, toMesh(ev.result(m)));
  ck('legacy → same result volume', closed(all) && near(all.volume, BASE.V, 1e-9) && all.regions.includes('burun') && all.regions.includes('yan_yuz'), `${all.volume} ${all.regions}`);
  // döndürme dönüşümü (kısmi, kapaklı)
  const m2 = newModel('t');
  const rv = newNode(m2, 'revolve', { params: { pts: [[0, 0], [1, 0], [1, 1], [0, 1]], n: 64, angle: 90 }, tf: { t: [0, 0, 0.5], r: [0, 0, 0], s: [1, 1, 1] }, regions: { capA: 'giris' } });
  const v0 = mesh(JSON.parse(JSON.stringify(m2))).me.volume;
  legacyToSketch(m2, rv.id);
  const r2 = mesh(m2);
  ck('legacy revolve → same volume', near(r2.me.volume, v0, 1e-12) && closed(r2.me) && r2.me.regions.includes('giris'), `${r2.me.volume} vs ${v0} ${r2.me.regions}`);
  const arc = arc3([1, 0], [-1, 0], [0, 1]);
  ck('arc3 through point', near(arc.r, 1, 1e-12) && near(arc.a0, 0, 1e-12) && near(angOf(arc.c, [-1, 0]), 180, 1e-12));
}

// ---------------------------------------------------------------------------------------------------------------
{ // etkileşim hızı: 200 varlıklı taslak (sürükleme sırasında her karede analyze + çekme yeniden hesaplanır)
  const p = sk('XY');
  for (let i = 0; i < 10; i++) for (let j = 0; j < 4; j++) {
    const x = i * 1.2, y = j * 1.2;
    const r = rectEnts([x, y], [x + 1, y + 1]);
    add(p, r);
    fillet(p, findCorner(p, [x + 1, y + 1], 0.01), 0.2);
  }
  ck('perf sketch has 200 entities', p.ents.length === 200, String(p.ents.length));
  let t0 = performance.now();
  for (let k = 0; k < 10; k++) { p.ents[0].a[0] += 1e-6 * (k % 2 ? -1 : 1); analyze(p); }  // her seferinde içerik değişir → önbellek yok
  const tA = (performance.now() - t0) / 10;
  ck('analyze 200 entities < 30 ms', tA < 30 && analyze(p).regions.length === 40, `${tA.toFixed(1)} ms, ${analyze(p).regions.length} bölge`);
  const m = newModel('perf');
  const s = sketchNode(m, p);
  newNode(m, 'sk_extrude', { params: { sketch: s.id, d: 0.5 } });
  t0 = performance.now();
  const { me } = mesh(m);
  const tE = performance.now() - t0;
  ck('extrude 40 filleted regions < 500 ms', closed(me) && tE < 500, `${tE.toFixed(0)} ms tri=${me.nTriangles}`);
}

// ---------------------------------------------------------------------------------------------------------------
{ // 1.13.0: slotEnts, ellipseEnt, sweep align, delikli loft ve yumuşak loft
  // Slot (yarık): L = 2, r = 0.5 → alan = 2*(2*0.5) + π*0.25 = 2 + 0.7854
  const ps = sk('XY', { mode: 'n', n: 64 });
  add(ps, slotEnts([0, 0], [2, 0], 0.5));
  const as = analyze(ps);
  const As = 2 * 1 + Math.PI * 0.25;
  ck('slotEnts kapalı bölge ve alan', as.regions.length === 1 && near(Math.abs(as.regions[0].area), As, 0.01 * As), `${as.regions[0]?.area} vs ${As}`);

  // Elips: rx = 1, ry = 0.4, 30° dönük → alan ≈ π*0.4
  const pe = sk('XY');
  add(pe, ellipseEnt([1, 2], 1, 0.4, 30, 48));
  const ae = analyze(pe);
  const Ae = Math.PI * 0.4;
  ck('ellipseEnt kapalı bölge ve alan', ae.regions.length === 1 && near(Math.abs(ae.regions[0].area), Ae, 0.02 * Ae), `${ae.regions[0]?.area} vs ${Ae}`);

  // Süpürme otomatik hizalama (align: true): XY düzlemindeki uzak daire eğri XY yol boyunca taşınır
  const ms = newModel('sw');
  const pr = sk({ type: 'XY', offset: 0 }, { mode: 'n', n: 32 });
  add(pr, circle([5, 5], 0.05));
  const pa = sk({ type: 'XY', offset: 0 }, { mode: 'n', n: 64 });
  add(pa, mkLine([0, 0], [1, 0]), mkLine([1, 0], [1, 1]));
  fillet(pa, findCorner(pa, [1, 0], 0.01), 0.3);
  const spr = sketchNode(ms, pr), spa = sketchNode(ms, pa);
  const sw = newNode(ms, 'sweep', { params: { profile: spr.id, path: spa.id, align: true } });
  const rsw = mesh(ms);
  const Lsw = 0.7 + 0.7 + Math.PI * 0.3 / 2;
  const Vsw = Math.PI * 0.05 * 0.05 * ngon(32) * Lsw;
  ck('sweep align=true: kapalı, hacim doğru, diklik uyarısı yok', closed(rsw.me) && near(rsw.me.volume, Vsw, 0.02 * Vsw) && !rsw.ev.notes.get(sw.id),
    `open=${rsw.me.nOpen} V=${rsw.me.volume} vs ${Vsw} note=${rsw.ev.notes.get(sw.id)}`);

  // Delikli loft (dış kare + iç kare delik → kesik içi boş piramit)
  const ml = newModel('lh');
  const la = sk({ type: 'XY', offset: 0 }), lb = sk({ type: 'XY', offset: 1 });
  add(la, rectEnts([-1, -1], [1, 1]), rectEnts([-0.5, -0.5], [0.5, 0.5]));
  add(lb, rectEnts([-0.8, -0.8], [0.8, 0.8]), rectEnts([-0.3, -0.3], [0.3, 0.3]));
  const sla = sketchNode(ml, la), slb = sketchNode(ml, lb);
  newNode(ml, 'loft', { params: { sections: [sla.id, slb.id] } });
  const rlh = mesh(ml);
  const Vout = (1 / 3) * (4 + 2.56 + Math.sqrt(4 * 2.56));
  const Vin = (1 / 3) * (1 + 0.36 + Math.sqrt(1 * 0.36));
  ck('loft delikli: kapalı ve hacim = V_dış − V_iç', closed(rlh.me) && near(rlh.me.volume, Vout - Vin, 0.02 * (Vout - Vin)),
    `open=${rlh.me.nOpen} V=${rlh.me.volume} vs ${Vout - Vin} ${errs(rlh.ev)}`);

  // Yumuşak (smooth) loft: 3 kesit
  const msm = newModel('ls');
  const s1 = sk({ type: 'XY', offset: 0 }), s2 = sk({ type: 'XY', offset: 1 }), s3 = sk({ type: 'XY', offset: 2 });
  add(s1, circle([0, 0], 0.3)); add(s2, circle([0, 0], 0.6)); add(s3, circle([0, 0], 0.3));
  const ids = [s1, s2, s3].map((x) => sketchNode(msm, x).id);
  const lLin = newNode(msm, 'loft', { params: { sections: ids, smooth: false } });
  const rLin = mesh(msm);
  lLin.params.smooth = true;
  const rSm = mesh(msm);
  ck('loft smooth=true: kapalı, daha fazla üçgen ve hacim > doğrusal', closed(rSm.me) && rSm.me.nTriangles > rLin.me.nTriangles && rSm.me.volume > rLin.me.volume,
    `tri=${rSm.me.nTriangles}>${rLin.me.nTriangles} V=${rSm.me.volume}>${rLin.me.volume}`);
}

console.log(fails ? `${fails} HATA` : 'TÜM TASLAK TESTLERİ GEÇTİ');
process.exit(fails ? 1 : 0);
