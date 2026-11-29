// node tests/cad/fuzz_kernel.mjs [n=150] [seed=1] — rastgele primitif/boolean zincirleri; her sonuç kapalı ve manifold olmalı
import { Evaluator, newModel, newNode, toMesh } from '../../web/js/cad/model.js';

const N = Number(process.argv[2] || 150);
let seed = Number(process.argv[3] || 1);
const rnd = () => { seed = (seed * 1664525 + 1013904223) >>> 0; return seed / 4294967296; };
const R = (a, b) => a + (b - a) * rnd();
const pick = (arr) => arr[Math.floor(rnd() * arr.length)];
const KINDS = ['box', 'cylinder', 'cone', 'sphere', 'torus', 'tube', 'wedge', 'extrude', 'revolve'];
const OPS = ['union', 'subtract', 'intersect'];

function randomNode(m) {
  const kind = pick(KINDS);
  const n = newNode(m, kind);
  const p = n.params;
  if (kind === 'box' || kind === 'wedge') p.size = [R(0.2, 1.5), R(0.2, 1.5), R(0.2, 1.5)];
  if (kind === 'cylinder') Object.assign(p, { r: R(0.1, 0.6), h: R(0.2, 1.5), n: pick([12, 24, 32, 48]) });
  if (kind === 'cone') Object.assign(p, { r1: R(0.1, 0.6), r2: pick([0, R(0.05, 0.5)]), h: R(0.2, 1.5), n: pick([12, 24, 32]) });
  if (kind === 'sphere') Object.assign(p, { r: R(0.15, 0.7), n: pick([12, 20, 32]) });
  if (kind === 'torus') Object.assign(p, { R: R(0.3, 0.6), r: R(0.05, 0.2), n: pick([16, 24]), m: pick([8, 12]) });
  if (kind === 'tube') Object.assign(p, { ro: R(0.2, 0.6), ri: R(0.05, 0.18), h: R(0.2, 1.5), n: pick([16, 32]) });
  const grid = rnd() < 0.4;          // bazen ızgara konumları: eş düzlemli / temas eden yüzler
  const t = grid ? [Math.round(R(-2, 2)) * 0.25, Math.round(R(-2, 2)) * 0.25, Math.round(R(-2, 2)) * 0.25] : [R(-0.5, 0.5), R(-0.5, 0.5), R(-0.5, 0.5)];
  const r = rnd() < 0.5 ? [0, 0, 0] : grid ? [pick([0, 90, 180]), pick([0, 90]), pick([0, 45, 90])] : [R(0, 360), R(0, 360), R(0, 360)];
  n.tf = { t, r, s: [1, 1, 1] };
  return n;
}

let fails = 0, empty = 0;
const t0 = performance.now();
let worst = 0;
for (let c = 0; c < N; c++) {
  const m = newModel('f');
  let cur = randomNode(m);
  const nops = 1 + Math.floor(rnd() * 3);
  for (let k = 0; k < nops; k++) {
    const other = randomNode(m);
    cur = newNode(m, 'boolean', { op: pick(OPS), children: [cur.id, other.id] });
  }
  const ev = new Evaluator();
  const s0 = performance.now();
  const polys = ev.result(m);
  const mesh = toMesh(polys);
  const dt = performance.now() - s0;
  worst = Math.max(worst, dt);
  if (!mesh.nTriangles) { empty++; continue; }
  if (mesh.nOpen || mesh.nNonManifold || !(mesh.volume > 0) || ev.errors.size) {
    fails++;
    console.log(`FAIL #${c}: açık=${mesh.nOpen} manifold-dışı=${mesh.nNonManifold} V=${mesh.volume} hata=${[...ev.errors.values()]}`);
    if (process.env.DUMP) console.log(JSON.stringify(m));
  }
}
console.log(`${N} model, ${fails} hatalı, ${empty} boş sonuç, toplam ${((performance.now() - t0) / 1000).toFixed(1)} s, en yavaş ${worst.toFixed(0)} ms`);
process.exit(fails ? 1 : 0);
