// node tests/cad/make_regions.mjs [nested|plate] — çok bölgeli dışa aktarım gövdesini (CAD paneliyle aynı kod yolu)
// JSON olarak yazar: tests/test_cad_regions.py bununla /api/cad/export_regions uç noktasını ve mesh hattını sınar.
import { Evaluator, newModel, newNode, toMesh, namedMesh, regionSurface, regionExport, setFaceName } from '../../web/js/cad/model.js';

const which = process.argv[2] || 'nested';
const m = newModel('icice');
let part;
if (which === 'nested') {
  // iç içe iki silindir (eksen x): dışta katı boru, içte akışkan; akışkanın uçları inlet / outlet
  const AX = { tf: { t: [0, 0, 0], r: [0, 90, 0], s: [1, 1, 1] } };
  const outer = newNode(m, 'cylinder', { name: 'boru', params: { r: 0.05, h: 0.4, n: 48 }, ...AX });
  const inner = newNode(m, 'cylinder', { name: 'akiskan', params: { r: 0.03, h: 0.4, n: 48 }, ...AX });
  setFaceName(m, `${inner.id}|bottom`, 'inlet');
  setFaceName(m, `${inner.id}|top`, 'outlet');
  part = newNode(m, 'partition', { children: [outer.id, inner.id], params: {}, parts: { [outer.id]: { kind: 'solid' }, [inner.id]: { kind: 'fluid' } } });
} else {
  // kanal içinde ısıtılan blok: akışkan kutu, içinde katı kutu (tabana oturuyor)
  const duct = newNode(m, 'box', { name: 'hava', params: { size: [0.4, 0.1, 0.1] }, tf: { t: [0, 0, 0], r: [0, 0, 0], s: [1, 1, 1] } });
  const blk = newNode(m, 'box', { name: 'blok', params: { size: [0.08, 0.04, 0.04] }, tf: { t: [0, 0, -0.03], r: [0, 0, 0], s: [1, 1, 1] } });
  setFaceName(m, `${duct.id}|xmin`, 'inlet');
  setFaceName(m, `${duct.id}|xmax`, 'outlet');
  part = newNode(m, 'partition', { children: [duct.id, blk.id], params: {}, parts: { [duct.id]: { kind: 'fluid' }, [blk.id]: { kind: 'solid' } } });
}
const ev = new Evaluator();
const R = regionSurface(m, ev);
const raw = toMesh(R.surface);
const named = namedMesh(m, raw);
const out = regionExport(m, R, named, 'icice');
console.log(JSON.stringify({ ...out, model: m, problems: R.problems, nOpen: raw.nOpen, nNonManifold: raw.nNonManifold, solids: named.regions, partition: part.id }));
