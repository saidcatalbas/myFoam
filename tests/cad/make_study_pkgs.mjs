// node tests/cad/make_study_pkgs.mjs [çıkış.json] — CAD parametreli Parametrik Çalışma için paketler (çalışma panelinin
// geometri işçisiyle aynı kod: genworker.generate → applyParams → buildPackage).
// three: z eksenli silindir (r = D/2, h 0.1) çevresinde gövdeyi izleyen 3B dış tünel (inlet / outlet / sides +
//        silindir); D = 0.1 taban, 0.05 ve 0.2 varyant. two: aynı silindirin 2B dilimi (T 0.02), D = 0.1 taban, 0.15.
// tests/test_study_cad.py bununla taban vakayı gönderir, çalışmanın geometrilerini yükler, meshler ve çözer.
import { writeFileSync } from 'node:fs';
import { Evaluator, newModel, newNode, addTunnel, bounds } from '../../web/js/cad/model.js';
import { generate } from '../../web/js/cad/genworker.js';

function model(name, twoD) {
  const m = newModel(name);
  m.params = [{ name: 'D', expr: '0.1' }];
  const c = newNode(m, 'cylinder', { name: 'silindir', params: { r: 0.05, h: twoD ? 0.2 : 0.1, n: 32 } });
  c.expr = { 'params.r': 'D/2' };
  const ev = new Evaluator();
  const polys = ev.solid(m, c.id);
  addTunnel(m, [c.id], bounds(polys), twoD ? { twoD: true, T: 0.02, up: 3, down: 6, side: 2, polys }
    : { up: 3, down: 6, side: 2, top: 3, bottom: 3, polys, dim: '3d' });
  return m;
}

/** D değeri için paket (girdi değişmez) */
const pkgFor = (m, D) => generate({ model: m, values: { D }, file: m.name });

const m3 = model('kanal', false);
const m2 = model('kanal2d', true);
const out = {
  three: { model: m3, base: pkgFor(m3, 0.1), variants: { '0.05': pkgFor(m3, 0.05), '0.2': pkgFor(m3, 0.2) } },
  two: { model: m2, base: pkgFor(m2, 0.1), variants: { '0.15': pkgFor(m2, 0.15) } },
};
const text = JSON.stringify(out);
if (process.argv[2]) writeFileSync(process.argv[2], text); else console.log(text);
