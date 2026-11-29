// node tests/cad/test_kernel.mjs [outdir]  — CAD çekirdeği: kapalılık, hacim, bölge adları; STL dosyalarını yazar
import { writeFileSync, mkdirSync } from 'node:fs';
import { join } from 'node:path';
import { Evaluator, newModel, newNode, toMesh, toSTL, namedMesh, tagName, setFaceName, faceLabel } from '../../web/js/cad/model.js';

const out = process.argv[2];
if (out) mkdirSync(out, { recursive: true });
let fails = 0;
const ngonArea = (r, n) => 0.5 * n * r * r * Math.sin((2 * Math.PI) / n);

function check(name, model, expectV, { tolRel = 2e-3, regions } = {}) {
  const ev = new Evaluator();
  const t0 = performance.now();
  const polys = ev.result(model);
  const m = namedMesh(model, toMesh(polys));
  const ms = (performance.now() - t0).toFixed(0);
  const errs = [];
  if (m.nOpen) errs.push(`${m.nOpen} açık kenar`);
  if (m.nNonManifold) errs.push(`${m.nNonManifold} manifold-dışı kenar`);
  if (expectV != null && Math.abs(m.volume - expectV) > tolRel * Math.abs(expectV) + 1e-12) errs.push(`hacim ${m.volume} ≠ ${expectV}`);
  if (!(m.volume > 0)) errs.push(`hacim negatif/sıfır ${m.volume}`);
  if (regions) for (const r of regions) if (!m.regions.includes(r)) errs.push(`bölge yok: ${r} (${m.regions})`);
  for (const [id, e] of ev.errors) errs.push(`hata ${id}: ${e}`);
  console.log(`${errs.length ? 'FAIL' : 'ok  '} ${name.padEnd(22)} tri=${String(m.nTriangles).padStart(6)} V=${m.volume.toPrecision(7)} ${ms.padStart(4)}ms bölgeler=${m.regions.join(',')} ${errs.join('; ')}`);
  if (errs.length) fails++;
  if (out) writeFileSync(join(out, name + '.stl'), toSTL(m, name));
  return m;
}

const M = () => newModel('t');
const bool = (m, op, ids, extra = {}) => newNode(m, 'boolean', { op, children: ids, ...extra });
const at = (t, r = [0, 0, 0], s = [1, 1, 1]) => ({ tf: { t, r, s } });

// primitives
for (const kind of ['box', 'cylinder', 'cone', 'sphere', 'torus', 'tube', 'wedge', 'extrude', 'revolve']) {
  const m = M();
  const n = newNode(m, kind);
  const p = n.params;
  let V = null;
  if (kind === 'box') V = 1;
  if (kind === 'cylinder') V = ngonArea(p.r, p.n) * p.h;
  if (kind === 'tube') V = (ngonArea(p.ro, p.n) - ngonArea(p.ri, p.n)) * p.h;
  if (kind === 'wedge') V = 0.5 * p.size[0] * p.size[1] * p.size[2];
  if (kind === 'extrude') V = (0.5 + 0.5 * 1 * 0.3) * p.h;
  check('prim_' + kind, m, V, { tolRel: 1e-9 });
}
{ const m = M(); newNode(m, 'sphere', { params: { r: 0.5, n: 96 } }); check('sphere96', m, (4 / 3) * Math.PI * 0.125, { tolRel: 3e-3 }); }
{ const m = M(); newNode(m, 'torus', { params: { R: 0.5, r: 0.15, n: 96, m: 48 } }); check('torus96', m, 2 * Math.PI * Math.PI * 0.5 * 0.15 * 0.15, { tolRel: 6e-3 }); }

{ // box - cylinder (through hole)
  const m = M();
  const b = newNode(m, 'box');
  const c = newNode(m, 'cylinder', { params: { r: 0.25, h: 2, n: 48 } });
  bool(m, 'subtract', [b.id, c.id]);
  check('box_minus_cyl', m, 1 - ngonArea(0.25, 48), { tolRel: 1e-9, regions: ['kutu1', 'silindir1'] });
}
{ // union of two overlapping boxes
  const m = M();
  const a = newNode(m, 'box');
  const b = newNode(m, 'box', at([0.5, 0.5, 0.5]));
  bool(m, 'union', [a.id, b.id]);
  check('box_union_box', m, 2 - 0.125, { tolRel: 1e-9 });
}
{ // touching boxes (shared face)
  const m = M();
  const a = newNode(m, 'box');
  const b = newNode(m, 'box', at([1, 0, 0]));
  bool(m, 'union', [a.id, b.id]);
  check('box_touch_union', m, 2, { tolRel: 1e-9 });
}
{ // intersect sphere & box
  const m = M();
  const a = newNode(m, 'sphere', { params: { r: 0.6, n: 64 } });
  const b = newNode(m, 'box');
  bool(m, 'intersect', [a.id, b.id]);
  check('sphere_and_box', m, null);
}
{ // T-pipe fluid volume
  const m = M();
  const c1 = newNode(m, 'cylinder', { name: 'ana', params: { r: 0.2, h: 2, n: 48 } });
  const c2 = newNode(m, 'cylinder', { name: 'kol', params: { r: 0.12, h: 1, n: 48 }, ...at([0, 0.5, 0], [90, 0, 0]) });
  bool(m, 'union', [c1.id, c2.id]);
  check('tee_fluid', m, null, { regions: ['ana', 'kol'] });
}
{ // split regions + rename
  const m = M();
  newNode(m, 'cylinder', { name: 'boru', split: true, regions: { bottom: 'inlet', top: 'outlet', side: 'wall' } });
  check('cyl_regions', m, null, { regions: ['inlet', 'outlet', 'wall'] });
}
{ // rotated / scaled / mirrored
  const m = M();
  newNode(m, 'cone', at([1, 2, 3], [30, 45, 60], [1, -2, 0.5]));
  check('cone_tf_mirror', m, null);
}
{ // polar array of holes in a disk
  const m = M();
  const disk = newNode(m, 'cylinder', { params: { r: 1, h: 0.2, n: 96 } });
  const hole = newNode(m, 'cylinder', { params: { r: 0.1, h: 1, n: 24 }, ...at([0.6, 0, 0]) });
  const pat = newNode(m, 'pattern', { params: { mode: 'polar', count: 8, angle: 360, axis: 'z', centre: [0, 0, 0] }, children: [hole.id] });
  bool(m, 'subtract', [disk.id, pat.id]);
  check('disk_8_holes', m, (ngonArea(1, 96) - 8 * ngonArea(0.1, 24)) * 0.2, { tolRel: 1e-6 });
}
{ // linear array of fins
  const m = M();
  const plate = newNode(m, 'box', { params: { size: [3, 1, 0.1] } });
  const fin = newNode(m, 'box', { params: { size: [0.05, 1, 0.5] }, ...at([-1.2, 0, 0.3]) });
  const pat = newNode(m, 'pattern', { params: { mode: 'linear', count: 7, step: [0.4, 0, 0] }, children: [fin.id] });
  bool(m, 'union', [plate.id, pat.id]);
  check('heat_sink', m, 3 * 1 * 0.1 + 7 * 0.05 * 1 * 0.5, { tolRel: 1e-6 });
}
{ // hollow hemisphere (nested booleans)
  const m = M();
  const a = newNode(m, 'sphere', { params: { r: 1, n: 48 } });
  const b = newNode(m, 'sphere', { params: { r: 0.8, n: 48 } });
  const s = bool(m, 'subtract', [a.id, b.id]);
  const cut = newNode(m, 'box', { params: { size: [3, 3, 3] }, ...at([0, 0, 1.5]) });
  bool(m, 'subtract', [s.id, cut.id]);
  check('hollow_hemisphere', m, null);
}
{ // coplanar pocket flush with top face
  const m = M();
  const a = newNode(m, 'box');
  const b = newNode(m, 'box', { params: { size: [0.5, 0.5, 0.5] }, ...at([0, 0, 0.25]) });
  bool(m, 'subtract', [a.id, b.id]);
  check('pocket_flush', m, 1 - 0.125, { tolRel: 1e-9 });
}
{ // revolve nozzle
  const m = M();
  newNode(m, 'revolve', { name: 'nozul', split: true, params: { pts: [[0, 0], [0.3, 0], [0.3, 0.2], [0.1, 0.6], [0.1, 1], [0, 1]], n: 64 } });
  check('revolve_nozzle', m, null, { regions: ['nozul_seg1', 'nozul_seg5'] });
}
{ // clockwise L profile with named side
  const m = M();
  newNode(m, 'extrude', { name: 'L', split: true, params: { pts: [[0, 0], [0, 1], [0.3, 1], [0.3, 0.3], [1, 0.3], [1, 0]], h: 0.2 }, regions: { side1: 'inlet' } });
  check('extrude_L_cw', m, (0.3 * 1 + 0.7 * 0.3) * 0.2, { tolRel: 1e-9, regions: ['inlet', 'L_top', 'L_bottom'] });
}
{ // many successive ops
  const m = M();
  let cur = newNode(m, 'box', { params: { size: [2, 2, 0.5] } });
  for (let i = 0; i < 6; i++) {
    const c = newNode(m, 'cylinder', { params: { r: 0.15, h: 1, n: 32 }, ...at([-0.75 + 0.3 * i, 0.2 * Math.sin(i), 0]) });
    cur = bool(m, 'subtract', [cur.id, c.id]);
  }
  const s = newNode(m, 'sphere', { params: { r: 0.5, n: 40 }, ...at([0.6, -0.6, 0.25]) });
  bool(m, 'union', [cur.id, s.id]);
  check('stress_8_ops', m, null);
}
{ // small model (mm scale) — tolerance scaling
  const m = M();
  const a = newNode(m, 'box', { params: { size: [0.002, 0.002, 0.002] } });
  const c = newNode(m, 'cylinder', { params: { r: 0.0005, h: 0.004, n: 32 }, ...at([0, 0, 0], [0, 90, 0]) });
  bool(m, 'subtract', [a.id, c.id]);
  check('mm_scale', m, 8e-9 - ngonArea(0.0005, 32) * 0.002, { tolRel: 1e-6 });
}
{ // naming faces of a boolean result by their source face (what clicking a face in 3D does)
  const m = M();
  const dom = newNode(m, 'box', { name: 'kanal', params: { size: [2, 0.5, 0.5] } });
  const obs = newNode(m, 'cylinder', { name: 'engel', params: { r: 0.1, h: 1, n: 32 } });
  bool(m, 'subtract', [dom.id, obs.id]);
  const ev = new Evaluator();
  const polys = ev.result(m);
  const raw = toMesh(polys);
  const errs = [];
  if (raw.regions.length !== 6 + 1) errs.push(`kaynak yüz sayısı ${raw.regions.length} (6 kutu yüzü + silindir yanı bekleniyordu)`);
  const xmin = raw.regions.find((t) => t.endsWith('|xmin'));
  const xmax = raw.regions.find((t) => t.endsWith('|xmax'));
  if (faceLabel(m, xmin) !== 'kanal · x min') errs.push(`etiket: ${faceLabel(m, xmin)}`);
  setFaceName(m, xmin, 'inlet');
  setFaceName(m, xmax, 'outlet');
  for (const t of raw.regions.filter((x) => /\|y|\|z/.test(x))) setFaceName(m, t, 'walls');
  const nm = namedMesh(m, raw);
  for (const r of ['inlet', 'outlet', 'walls', 'engel']) if (!nm.regions.includes(r)) errs.push(`bölge yok: ${r} (${nm.regions})`);
  if (nm.regions.length !== 4) errs.push(`yama sayısı ${nm.regions.length}: ${nm.regions}`);
  if (tagName(m, xmin) !== 'inlet') errs.push('tagName');
  const before = ev.solid(m, m.nodes[2].id);
  setFaceName(m, xmin, 'giris');
  if (ev.solid(m, m.nodes[2].id) !== before) errs.push('yeniden adlandırma boolean önbelleğini bozdu');
  setFaceName(m, xmin, '');
  if (tagName(m, xmin) !== 'kanal') errs.push(`boş ad varsayılana dönmeli: ${tagName(m, xmin)}`);
  const stl = toSTL(namedMesh(m, raw), 'x');
  if (!/solid outlet/.test(stl) || !/solid walls/.test(stl)) errs.push('STL adlı solid içermiyor');
  console.log(`${errs.length ? 'FAIL' : 'ok  '} ${'face_naming'.padEnd(22)} yamalar=${nm.regions.join(',')} ${errs.join('; ')}`);
  if (errs.length) fails++;
}
console.log(fails ? `${fails} BAŞARISIZ` : 'TÜM CAD TESTLERİ GEÇTİ');
process.exit(fails ? 1 : 0);
