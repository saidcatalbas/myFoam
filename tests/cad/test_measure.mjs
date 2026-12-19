// node tests/cad/test_measure.mjs — ölçüm aracı çekirdeği: mesafe, köşeye yapışma, kenar uzunluğu, yüz alanı ve
// normali, yüzler arası açı, gövde bilgisi (sınır kutusu, hacim, alan), iki gövde arası en kısa boşluk ve süresi
import { Evaluator, newModel, newNode, toMesh } from '../../web/js/cad/model.js';
import { edgesOf } from '../../web/js/cad/fillet.js';
import { distance, snapToVertex, nearestEdge, faceArea, faceAngle, bodyInfo, minGap } from '../../web/js/cad/measure.js';

let fails = 0;
const ck = (name, ok, info = '') => { console.log(`${ok ? 'ok  ' : 'FAIL'} ${name} ${info}`); if (!ok) fails++; };
const near = (a, b, tol) => Math.abs(a - b) <= tol;

/** Tek gövdenin çokgenleri (dünya koordinatlarında) */
function solidOf(kind, params, t = [0, 0, 0], r = [0, 0, 0]) {
  const m = newModel('t');
  const n = newNode(m, kind, { params, tf: { t, r, s: [1, 1, 1] } });
  return new Evaluator().solid(m, n.id);
}

// mesafe
const d0 = distance([0, 0, 0], [3, 4, 0]);
ck('mesafe 3-4-5', d0.d === 5 && d0.dx === 3 && d0.dy === 4 && d0.dz === 0, JSON.stringify(d0));

// gövde bilgisi
const box = solidOf('box', { size: [1, 2, 3] });
const bi = bodyInfo(box);
ck('kutu hacmi 6', near(bi.volume, 6, 1e-9), bi.volume);
ck('kutu alanı 22', near(bi.area, 22, 1e-9), bi.area);
ck('kutu boyutu 1 2 3', bi.size.every((v, i) => near(v, [1, 2, 3][i], 1e-12)) && near(bi.min[0], -0.5, 1e-12) && near(bi.max[2], 1.5, 1e-12), JSON.stringify(bi.size));

// yüz alanı ve normali
const me = toMesh(box);
const xmax = me.regions.findIndex((s) => String(s).endsWith('xmax'));
const fa = faceArea(me, xmax);
ck('xmax yüz alanı 6', near(fa.area, 6, 1e-9), fa.area);
ck('xmax normali +x', fa.normal && near(fa.normal[0], 1, 1e-9) && near(Math.abs(fa.normal[1]) + Math.abs(fa.normal[2]), 0, 1e-9), JSON.stringify(fa.normal));
const cyl = toMesh(solidOf('cylinder', { r: 0.25, h: 1, n: 48 }));
const side = cyl.regions.findIndex((s) => String(s).endsWith('side'));
const fs = faceArea(cyl, side);
ck('silindir yan yüzü düz değil: normal yok', fs.normal === null && fs.area > 0, fs.area);
ck('silindir yan alanı ≈ 2πrh', near(fs.area, 2 * Math.PI * 0.25, 0.01), fs.area);

// açı
ck('dik yüzler 90°', near(faceAngle([1, 0, 0], [0, 1, 0]), 90, 1e-9));
ck('zıt normaller 180°', near(faceAngle([1, 0, 0], [-2, 0, 0]), 180, 1e-9));
ck('45°', near(faceAngle([1, 0, 0], [1, 1, 0]), 45, 1e-9));

// köşeye yapışma
const ub = solidOf('box', { size: [1, 1, 1] });
const ume = toMesh(ub);
let tri = -1;
for (let t = 0; t < ume.tags.length && tri < 0; t++) {
  for (let c = 0; c < 3; c++) {
    const v = ume.tris[3 * t + c];
    if (near(ume.positions[3 * v], 0.5, 1e-12) && near(ume.positions[3 * v + 1], 0.5, 1e-12) && near(ume.positions[3 * v + 2], 0.5, 1e-12)) tri = t;
  }
}
const sv = snapToVertex(ume, tri, [0.49, 0.495, 0.5], 0.02);
ck('köşeye yapışır', sv.every((x) => near(x, 0.5, 1e-12)), JSON.stringify(sv));
const sf = snapToVertex(ume, tri, [0.3, 0.2, 0.5], 0.02);
ck('uzaktaysa nokta olduğu gibi', sf[0] === 0.3 && sf[1] === 0.2, JSON.stringify(sf));

// kenar
const E = edgesOf(ub);
const ed = nearestEdge(E, [0.51, 0.51, 0], 0.05);
ck('kutu kenarı bulunur, uzunluk 1', ed && near(ed.length, 1, 1e-9), ed && ed.length);
ck('kenardan uzak nokta: kenar yok', nearestEdge(E, [0, 0, 0], 0.05) === null);

// boşluk
const A = solidOf('box', { size: [1, 1, 1] }, [0.5, 0.5, 0.5]);
const g1 = minGap(A, solidOf('box', { size: [1, 1, 1] }, [2, 0.5, 0.5]));
ck('0.5 aralıklı kutular', !g1.intersect && near(g1.d, 0.5, 1e-9), JSON.stringify(g1));
ck('uç noktalar yüzlerde', g1.pa && near(g1.pa[0], 1, 1e-9) && near(g1.pb[0], 1.5, 1e-9), JSON.stringify([g1.pa, g1.pb]));
const g2 = minGap(A, solidOf('box', { size: [1, 1, 1] }, [1, 0.5, 0.5]));
ck('kesişen kutular', g2.intersect === true, JSON.stringify(g2));
const g3 = minGap(A, solidOf('box', { size: [1, 1, 1] }, [1.5, 0.5, 0.5]));
ck('dokunan kutular: boşluk 0, kesişmiyor', !g3.intersect && near(g3.d, 0, 1e-9), JSON.stringify(g3));
const g4 = minGap(A, solidOf('box', { size: [0.2, 0.2, 0.2] }, [0.5, 0.5, 0.5]));
ck('içteki kutu: kesişiyor sayılır', g4.intersect === true, JSON.stringify(g4));
const g5 = minGap(solidOf('box', { size: [4, 0.2, 0.2] }), solidOf('box', { size: [0.2, 4, 0.2] }));
ck('çapraz kirişler: kesişiyor', g5.intersect === true, JSON.stringify(g5));
{
  // bölme parçaları gibi: kutudan çıkarılmış silindir ile silindirin kendisi ortak yüzeyde değer, kesişmez
  const m = newModel('t');
  const bx = newNode(m, 'box', { params: { size: [1, 1, 1] } });
  const cy = newNode(m, 'cylinder', { params: { r: 0.25, h: 1, n: 32 } });
  const cy2 = newNode(m, 'cylinder', { params: { r: 0.25, h: 1, n: 32 } });
  const bo = newNode(m, 'boolean', { op: 'subtract', children: [bx.id, cy.id] });
  const ev = new Evaluator();
  const gp = minGap(ev.solid(m, bo.id), ev.solid(m, cy2.id));
  ck('delikli kutu ve deliği dolduran silindir: değer, kesişmez', !gp.intersect && near(gp.d, 0, 1e-9), JSON.stringify(gp.intersect || gp.d));
}
const g6 = minGap(solidOf('sphere', { r: 0.5, n: 48 }), solidOf('sphere', { r: 0.5, n: 48 }, [1.5, 0, 0]));
ck('küreler arası boşluk ≈ 0.5', !g6.intersect && near(g6.d, 0.5, 0.01), JSON.stringify(g6.d));

// süre
let t0 = performance.now();
minGap(solidOf('sphere', { r: 0.5, n: 48 }), solidOf('sphere', { r: 0.5, n: 48 }, [1.2, 0.3, 0]));
let ms = performance.now() - t0;
ck('48 segmentli küreler < 1000 ms', ms < 1000, `${ms.toFixed(0)} ms`);
const S1 = solidOf('sphere', { r: 0.5, n: 320 }), S2 = solidOf('sphere', { r: 0.5, n: 320 }, [1.5, 0.2, 0.1]);
t0 = performance.now();
const gb = minGap(S1, S2);
ms = performance.now() - t0;
ck('~100 bin üçgenlik gövdeler < 1000 ms', ms < 1000, `${ms.toFixed(0)} ms, d = ${gb.d}`);
ck('büyük kürelerde boşluk doğru', near(gb.d, Math.hypot(1.5, 0.2, 0.1) - 1, 0.005), gb.d);

console.log(fails ? `${fails} FAIL` : 'hepsi geçti');
process.exit(fails ? 1 : 0);
