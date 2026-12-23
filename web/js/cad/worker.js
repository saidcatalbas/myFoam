// CAD değerlendirme işçisi (module Web Worker): ağır boolean + ağ üretimini arayüz iş parçacığının dışında yapar.
// İstek:  { id, model, imports: [[path, data]…], have: [anahtar…], havePieces: [anahtar…], haveResult, want: [düğümId…] }
// Yanıt:  { id, entries: [[anahtar, çokgenler]…], metas, pieces: [[anahtar, [{src, index, polys}…]]…], resultKey, result,
//           meshes: [[anahtar | anahtar#parça | 'result', ağ]…], ms }
// Ana iş parçacığının zaten sahip olduğu anahtarlar (have / havePieces) geri gönderilmez. Bölme düğümlerinde ağ,
// düğümün tamamı için değil her parça için ayrı üretilir (anahtar#parçaSırası).
import { Evaluator, topLevel, toMesh, descendants } from './model.js';
import { edgesOf } from './fillet.js';

const ev = new Evaluator();
const meshCache = new Map();      // polys dizisi → ağ (aynı işçi ömrü boyunca)

function meshOf(polys) {
  let me = meshCache.get(polys);
  if (!me) { me = toMesh(polys); meshCache.set(polys, me); if (meshCache.size > 64) meshCache.delete(meshCache.keys().next().value); }
  return me;
}

function smoothFilletNodes(model, id) {
  const out = new Set();
  const walk = (nid) => {
    const n = (model.nodes || []).find((x) => x.id === nid);
    if (!n) return;
    if (n.kind === 'fillet') out.add(n.id);
    for (const c of n.children || []) walk(c);
  };
  walk(id);
  return out;
}

self.onmessage = (e) => {
  const { id, model, imports, have, havePieces, haveResult, want, wantEdges } = e.data;
  const t0 = performance.now();
  try {
    for (const [path, d] of imports || []) ev.setImport(path, d);
    for (const n of model.nodes) ev.solid(model, n.id);
    ev.result(model);
    const haveSet = new Set(have || []);
    const havePc = new Set(havePieces || []);
    const entries = [], metas = [], meshes = [], pieces = [], edges = [];
    const wantKeys = new Set();
    for (const n of topLevel(model)) if (!n.hidden) wantKeys.add(ev.key(model, n.id));
    for (const idw of want || []) { if (model.nodes.some((x) => x.id === idw)) wantKeys.add(ev.key(model, idw)); }
    for (const n of model.nodes) {
      const k = ev.key(model, n.id);
      if (!haveSet.has(k) && ev.cache.has(k)) { entries.push([k, ev.cache.get(k)]); metas.push([k, ev.meta.get(k) || {}]); haveSet.add(k); }
      else if (haveSet.has(k)) metas.push([k, ev.meta.get(k) || {}]);
      if (n.kind === 'partition' && !havePc.has(k) && ev.pieceCache.has(k)) { pieces.push([k, ev.pieceCache.get(k)]); havePc.add(k); }
    }
    for (const k of wantKeys) {
      if (ev.pieceCache.has(k)) ev.pieceCache.get(k).forEach((p, i) => { if (p.polys.length) meshes.push([`${k}#${i}`, meshOf(p.polys)]); });
      else if (ev.cache.has(k)) meshes.push([k, meshOf(ev.cache.get(k))]);
    }
    // radyus kenar listesi (ana iş parçacığı büyük gövdede duraklamasın diye işçide hazırlanır)
    for (const nid of wantEdges || []) {
      const nd = model.nodes.find((x) => x.id === nid);
      if (!nd) continue;
      const k = ev.key(model, nid);
      const polys = ev.cache.get(k);
      if (polys && polys.length) edges.push([k, edgesOf(polys, { smoothNodes: smoothFilletNodes(model, nid) })]);
    }
    const rk = ev.resultMemo;
    let result = null;
    if (rk && rk.key !== haveResult) { result = rk.polys; meshes.push(['result', meshOf(rk.polys)]); }
    self.postMessage({ id, entries, metas, pieces, resultKey: rk ? rk.key : null, result, meshes, edges, ms: performance.now() - t0 });
  } catch (err) {
    self.postMessage({ id, error: (err && err.message) || String(err) });
  }
};
void descendants;
