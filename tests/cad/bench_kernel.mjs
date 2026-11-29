// node tests/cad/bench_kernel.mjs — boolean performans bütçeleri (bbox ön süzgeci + tembel ağaç + dengeli düzlem seçimi).
// Hacim/kapalılık da doğrulanır; bütçe aşılırsa hata verir (CI'da yavaş makineler için çarpan: BENCH_SLACK).
import { Evaluator, newModel, newNode, toMesh, namedMesh } from '../../web/js/cad/model.js';

const slack = Number(process.env.BENCH_SLACK || 1);
let fails = 0;
const bool = (m, op, ids) => newNode(m, 'boolean', { op, children: ids });

function uvSphere(nu, nv, r) {
  const points = [[0, 0, r]], tris = [];
  for (let j = 1; j < nv; j++) for (let i = 0; i < nu; i++) { const th = Math.PI * j / nv, ph = 2 * Math.PI * i / nu; points.push([r * Math.sin(th) * Math.cos(ph), r * Math.sin(th) * Math.sin(ph), r * Math.cos(th)]); }
  points.push([0, 0, -r]);
  const id = (i, j) => 1 + (j - 1) * nu + (i % nu);
  for (let i = 0; i < nu; i++) tris.push([0, id(i, 1), id(i + 1, 1)]);
  for (let j = 1; j < nv - 1; j++) for (let i = 0; i < nu; i++) { tris.push([id(i, j), id(i, j + 1), id(i + 1, j + 1)]); tris.push([id(i, j), id(i + 1, j + 1), id(i + 1, j)]); }
  for (let i = 0; i < nu; i++) tris.push([id(i, nv - 1), points.length - 1, id(i + 1, nv - 1)]);
  return { points, tris, regionIds: null, regions: ['surface'], version: 1 };
}

function run(name, m, ev, budgetMs, expV, tolRel) {
  const t0 = performance.now();
  const me = namedMesh(m, toMesh(ev.result(m)));
  const ms = performance.now() - t0;
  const errs = [];
  if (me.nOpen || me.nNonManifold) errs.push(`açık=${me.nOpen} nm=${me.nNonManifold}`);
  if (expV != null && Math.abs(me.volume - expV) > tolRel * expV) errs.push(`hacim ${me.volume} ≠ ${expV}`);
  if (ms > budgetMs * slack) errs.push(`süre ${ms.toFixed(0)} ms > bütçe ${budgetMs * slack} ms`);
  for (const [, e] of ev.errors) errs.push(e);
  console.log(`${errs.length ? 'FAIL' : 'ok  '} ${name.padEnd(34)} ${ms.toFixed(0).padStart(6)} ms (bütçe ${budgetMs})  tri=${me.nTriangles} ${errs.join('; ')}`);
  if (errs.length) fails++;
}

// 1. analitik küre, tünelden çıkarılır (eski: n=64 0.46 s, n=128 5.5 s, n=192 34 s)
for (const [n, budget] of [[64, 1500], [128, 4000], [192, 9000]]) {
  const m = newModel('t');
  const t = newNode(m, 'box', { params: { size: [10, 4, 4] } });
  const s = newNode(m, 'sphere', { params: { r: 0.5, n } });
  bool(m, 'subtract', [t.id, s.id]);
  run(`tünel − küre n=${n}`, m, new Evaluator(), budget, 160 - (4 / 3) * Math.PI * 0.125, 2e-3);
}

// 2. içe aktarılan STL (üçgen küre) tünelden çıkarılır (eski: 9.8k → 5.1 s, 19k → 16.7 s)
for (const [nu, nv, budget] of [[100, 50, 3000], [140, 70, 6000], [245, 123, 20000]]) {
  const m = newModel('t');
  const t = newNode(m, 'box', { params: { size: [10, 4, 4] } });
  const s = newNode(m, 'import', { params: { path: 'x.stl' }, split: false });
  const ev = new Evaluator();
  const d = uvSphere(nu, nv, 0.5);
  ev.setImport('x.stl', d);
  bool(m, 'subtract', [t.id, s.id]);
  run(`tünel − STL (${d.tris.length} üçgen)`, m, ev, budget, 160 - (4 / 3) * Math.PI * 0.125, 3e-3);
}

// 2b. hibrit kırpma: STL (büyük) ∪/−/∩ üstüne binen kutu (x ∈ [0.4, 1.6], küre r=0.5): kesişim = küresel kapak
// (h=0.1) hacmi π h² (3r − h) / 3. Eski yol: 60k üçgen birleşim > 100 s.
{
  const Vs = (4 / 3) * Math.PI * 0.125, Vb = 1.2 * 2 * 2, Vc = Math.PI * 0.01 * (1.5 - 0.1) / 3;
  for (const [nu, nv, budget] of [[100, 50, 4000], [245, 123, 5000]]) {
    for (const [op, rev, exp] of [['union', false, Vs + Vb - Vc], ['subtract', false, Vs - Vc], ['subtract', true, Vb - Vc], ['intersect', false, Vc]]) {
      const m = newModel('t');
      const imp = newNode(m, 'import', { params: { path: 'x.stl' }, split: false });
      const box = newNode(m, 'box', { params: { size: [1.2, 2, 2] }, tf: { t: [1.0, 0, 0], r: [0, 0, 0], s: [1, 1, 1] } });
      bool(m, op, rev ? [box.id, imp.id] : [imp.id, box.id]);
      const ev = new Evaluator();
      const d = uvSphere(nu, nv, 0.5);
      ev.setImport('x.stl', d);
      run(`hibrit ${rev ? 'kutu − STL' : 'STL ' + op + ' kutu'} (${d.tris.length})`, m, ev, budget, exp, op === 'intersect' ? 1e-2 : 2e-3);   // kapak küçük: çokyüzlü yaklaşım hatası göreli büyür
    }
  }
}

// 3. yoğun ama dışbükey olmayan gövde: delikli levha (plate − 40 delik)
{
  const m = newModel('t');
  const plate = newNode(m, 'box', { params: { size: [4, 4, 0.2] } });
  const hole = newNode(m, 'cylinder', { params: { r: 0.08, h: 1, n: 24 }, tf: { t: [-1.5, -1.5, 0], r: [0, 0, 0], s: [1, 1, 1] } });
  const pat = newNode(m, 'pattern', { params: { mode: 'linear', count: 7, step: [0.5, 0, 0] }, children: [hole.id] });
  bool(m, 'subtract', [plate.id, pat.id]);
  run('plaka − 7 delik', m, new Evaluator(), 2000, null, 0);
}

console.log(fails ? `${fails} HATA` : 'TÜM BENCH BÜTÇELERİ TUTTU');
process.exit(fails ? 1 : 0);
