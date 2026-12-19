// node tests/cad/make_zones.mjs — bölge gövdeli iki dışa aktarma paketi (CAD paneliyle aynı kod yolu: buildPackage).
// three: kutu kanal (inlet / outlet / walls) + içinde x eksenli silindir MRF bölgesi "rotor" (seviye 1) + gözenekli
//        kutu "filtre"; two: 2B tünelde silindir + çevresinde z eksenli MRF bölgesi "rotor" + art izinde inceltme kutusu
//        "iz" (seviye 1). tests/test_cadzones.py bununla /api/cad/export → snappy → topoSet → cellZone hattını sınar.
import { Evaluator, newModel, newNode, addTunnel, bounds, setFaceName, setRole } from '../../web/js/cad/model.js';
import { buildPackage } from '../../web/js/cad/package.js';

const pick = (p) => ({ file: p.file, stl: p.stl, twoD: p.twoD, zones: p.zones, errors: p.errors, warnings: p.warnings, info: p.info });

// --- 3B kanal
const m3 = newModel('kanal');
newNode(m3, 'box', { name: 'kanal', params: { size: [1, 0.4, 0.4] }, split: true, regions: { xmin: 'inlet', xmax: 'outlet', '@all': 'walls' } });
const rot = newNode(m3, 'cylinder', { name: 'rotor', params: { r: 0.12, h: 0.3, n: 32 }, tf: { t: [-0.1, 0, 0], r: [0, 90, 0], s: [1, 1, 1] } });
setRole(m3, rot.id, { kind: 'mrf', rpm: 600, level: 1 });
const fil = newNode(m3, 'box', { name: 'filtre', params: { size: [0.1, 0.3, 0.3] }, tf: { t: [0.3, 0, 0], r: [0, 0, 0], s: [1, 1, 1] } });
setRole(m3, fil.id, { kind: 'porous', dp: 50, U: 1 });
const three = buildPackage(m3, new Evaluator(), { file: 'kanal' });

// --- 2B dış akış
const m2 = newModel('akis2d');
const cyl = newNode(m2, 'cylinder', { name: 'silindir', params: { r: 0.05, h: 0.2, n: 48 } });
setFaceName(m2, `${cyl.id}|side`, 'cylinder');
const bb = bounds(new Evaluator().solid(m2, cyl.id));
addTunnel(m2, [cyl.id], bb, { twoD: true, T: 0.02, up: 3, down: 6, side: 2 });
const r2 = newNode(m2, 'cylinder', { name: 'rotor', params: { r: 0.1, h: 0.2, n: 48 } });
setRole(m2, r2.id, { kind: 'mrf', rpm: 60 });
const iz = newNode(m2, 'box', { name: 'iz', params: { size: [0.3, 0.12, 0.2] }, tf: { t: [0.3, 0, 0], r: [0, 0, 0], s: [1, 1, 1] } });
setRole(m2, iz.id, { kind: 'refine', level: 1 });
const two = buildPackage(m2, new Evaluator(), { file: 'akis2d' });

console.log(JSON.stringify({ three: pick(three), two: pick(two) }));
