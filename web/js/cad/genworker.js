// Parametrik Çalışma geometri işçisi (module Web Worker): CAD parametresinin her değer birleşimi için modeli yeniden
// üretir ve *Mesh'e gönder* ile aynı paketi (package.js buildPackage) döndürür. Arayüz iş parçacığı paketi
// /api/study/geometry'ye yükler (panels/study.js).
// İstek:  { id, model, values: { ad: sayı }, imports: [[yol, veri]…], file }
// Yanıt:  { id, pkg: { file, stl, twoD, zones, info, errors, warnings } } | { id, error }
// İçe aktarılan yüzeyler işçi ömrü boyunca saklanır (ilk istekte gönderilir); her istek yeni Evaluator kullanır.
import { Evaluator, byId } from './model.js';
import { applyParams, fmtNum } from './params.js';
import { buildPackage } from './package.js';

const IMPORTS = new Map();

/**
 * Saf üretim (node ile test edilir): modelin kopyasında parametre değerlerini yazar, ifadeleri uygular, yeni
 * değerlendiriciyle paketi kurar. Parametre / ifade / taslak çelişkisi ya da düğüm hatası Error fırlatır; paketin kendi
 * hataları (pkg.errors) çağırana kalır. Girdi değişmez.
 */
export function generate({ model, values = {}, imports = [], file }) {
  const m = JSON.parse(JSON.stringify(model));
  const params = m.params || [];
  for (const [name, v] of Object.entries(values)) {
    const p = params.find((q) => q.name === name);
    if (!p) throw new Error(`Modelde '${name}' parametresi yok`);
    if (typeof v !== 'number' || !isFinite(v)) throw new Error(`${name}: değer sayı değil`);
    p.expr = fmtNum(v);
  }
  const r = applyParams(m);
  const nodeName = (id) => (byId(r.model, id) || {}).name || id;
  if (r.errors.length) {
    const e = r.errors[0];
    throw new Error(e.param ? `${e.param}: ${e.msg}` : `${nodeName(e.nodeId)}: ${e.msg}`);
  }
  if (r.conflicts.length) throw new Error(`${nodeName(r.conflicts[0].sketchId)}: taslak ölçüsü bu değerle çözülemiyor (kısıtlar çelişiyor)`);
  const ev = new Evaluator();
  for (const [path, d] of imports) ev.setImport(path, d);
  for (const [path, d] of IMPORTS) if (!ev.imports.has(path)) ev.setImport(path, d);
  const pkg = buildPackage(r.model, ev, { file });
  if (ev.errors.size) {
    const [id, msg] = ev.errors.entries().next().value;
    throw new Error(`${nodeName(id)}: ${msg}`);
  }
  return {
    file: pkg.file, stl: pkg.stl, twoD: pkg.twoD, info: pkg.info, errors: pkg.errors, warnings: pkg.warnings,
    zones: pkg.zones.map(({ node, ...z }) => z),
  };
}

if (typeof WorkerGlobalScope !== 'undefined' && self instanceof WorkerGlobalScope) {
  self.onmessage = (e) => {
    const { id, model, values, imports, file } = e.data;
    try {
      for (const [path, d] of imports || []) IMPORTS.set(path, d);
      self.postMessage({ id, pkg: generate({ model, values, file }) });
    } catch (err) {
      self.postMessage({ id, error: (err && err.message) || String(err) });
    }
  };
}
