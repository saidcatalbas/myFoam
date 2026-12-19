// node tests/cad/make_2d.mjs — 2B akış alanı (CAD paneliyle aynı kod yolu): silindir (r 0.05, eksen z) çevresinde 2B dış
// tünel, dilim kalınlığı T 0.02. Tek gövdeli dışa aktarım gövdesini JSON olarak yazar: tests/test_cad_2d.py bununla
// /api/cad/export (twoD) → mesh2d/setup → snappyHexMesh → extrudeMesh → empty hattını gerçek OpenFOAM ile sınar.
import { Evaluator, newModel, newNode, toMesh, namedMesh, addTunnel, bounds, isTwoD, setFaceName } from '../../web/js/cad/model.js';
import { toSTL } from '../../web/js/cad/kernel.js';

const m = newModel('kanal2d');
const cyl = newNode(m, 'cylinder', { name: 'silindir', params: { r: 0.05, h: 0.2, n: 48 } });
setFaceName(m, `${cyl.id}|side`, 'cylinder');
const bb = bounds(new Evaluator().solid(m, cyl.id));
// paylar çapın katı: giriş 3, çıkış 6, yanlar 2 → alan ~1.0 × 0.5
addTunnel(m, [cyl.id], bb, { twoD: true, T: 0.02, up: 3, down: 6, side: 2 });
const me = namedMesh(m, toMesh(new Evaluator().result(m)));
console.log(JSON.stringify({
  stl: toSTL(me, 'kanal2d'), twoD: isTwoD(m), z0: me.bounds[0][2], z1: me.bounds[1][2],
  regions: me.regions, nOpen: me.nOpen, nNonManifold: me.nNonManifold,
}));
