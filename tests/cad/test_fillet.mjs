// node tests/cad/test_fillet.mjs — katılarda 3B radyus / pah: kenar bulma, araç gövdeleri, köşe küresi, model düğümü
import {
  Evaluator, newModel, newNode, toMesh, KINDS, isFillet, tagName, facesOf, cloneSubtree, byId, removeNode, placement,
} from '../../web/js/cad/model.js';
import { edgesOf, applyFillet } from '../../web/js/cad/fillet.js';
import { pointInSolid as K_in, bounds, transform } from '../../web/js/cad/kernel.js';

let fails = 0, oks = 0;
const ck = (name, ok, info = '') => { console.log(`${ok ? 'ok  ' : 'FAIL'} ${name} ${info}`); if (!ok) fails++; else oks++; };
const at = (t, r = [0, 0, 0], s = [1, 1, 1]) => ({ tf: { t, r, s } });
const closed = (polys) => { const me = toMesh(polys); return me.nOpen === 0 && me.nNonManifold === 0; };
const vol = (polys) => toMesh(polys).volume;
const solidOf = (m, id) => new Evaluator().solid(m, id);
const near = (a, b, rel) => Math.abs(a - b) <= rel * Math.abs(b);
const edge = (E, a, b) => E.find((e) => (e.a === a && e.b === b) || (e.a === b && e.b === a));
const pick = (E, a, b, id = 'r1') => { const e = edge(E, a, b); return { id, a: e.a, b: e.b }; };
const tagOf = (e) => `F|${e.id}`;
// köşesi (0,0)'da, merkezi (r,r)'de çeyrek dairenin dışında kalan bölgenin (köşe artığı) ağırlık merkezi uzaklığı
const SPAN = (10 - 3 * Math.PI) / (3 * (4 - Math.PI));

// ---------------------------------------------------------------------------------------------------------------
// kenar bulma
// ---------------------------------------------------------------------------------------------------------------
{
  const m = newModel('t');
  const b = newNode(m, 'box', { params: { size: [1, 1, 1] } });
  const E = edgesOf(solidOf(m, b.id));
  ck('box has 12 edges', E.length === 12, `${E.length}`);
  ck('box edges are convex', E.every((e) => e.convex === true));
  const e = edge(E, `${b.id}|xmax`, `${b.id}|zmax`);
  ck('edge xmax/zmax found, length 1', !!e && Math.abs(e.length - 1) < 1e-12, e && `${e.length}`);
  ck('edge keys are sorted pairs', E.every((x) => x.a < x.b && x.key === `${x.a}#${x.b}`));
}
{
  const m = newModel('t');
  const c = newNode(m, 'cylinder', { params: { r: 0.5, h: 1, n: 48 } });
  const E = edgesOf(solidOf(m, c.id));
  ck('cylinder has 2 edges (side facets share a tag)', E.length === 2, E.map((e) => e.key).join(' '));
  const top = edge(E, `${c.id}|side`, `${c.id}|top`);
  ck('cylinder top rim is a 48-segment loop', top && top.segs.length === 48, top && `${top.segs.length}`);
}

// ---------------------------------------------------------------------------------------------------------------
// kutu kenarı: radyus ve pah (kesin hacim)
// ---------------------------------------------------------------------------------------------------------------
{
  const m = newModel('t');
  const b = newNode(m, 'box', { params: { size: [1, 1, 1] } });
  const S = solidOf(m, b.id);
  const E = edgesOf(S);
  const r = 0.2, k = 8;
  const R = applyFillet(S, { mode: 'round', r, seg: k, edges: [pick(E, `${b.id}|xmax`, `${b.id}|zmax`)], tagOf });
  ck('box edge round: closed', closed(R.polys));
  const want = 1 - (r * r - 0.5 * r * r * k * Math.sin(Math.PI / 2 / k));
  ck('box edge round: exact volume', Math.abs(vol(R.polys) - want) < 1e-9, `${vol(R.polys)} vs ${want}`);
  ck('box edge round: fillet faces tagged', R.polys.some((p) => p.tag === 'F|r1'));
  ck('box edge round: only known tags', R.polys.every((p) => p.tag === 'F|r1' || p.tag.startsWith(`${b.id}|`)), [...new Set(R.polys.map((p) => p.tag))].join(','));
  ck('box edge round: no notes', R.notes.length === 0 && R.skipped.length === 0, R.notes.join('; '));
  const C = applyFillet(S, { mode: 'chamfer', r: 0.2, edges: [pick(E, `${b.id}|xmax`, `${b.id}|zmax`)], tagOf });
  ck('box edge chamfer: closed', closed(C.polys));
  ck('box edge chamfer: exact volume', Math.abs(vol(C.polys) - (1 - 0.02)) < 1e-9, `${vol(C.polys)}`);
  const all = E.map((e, i) => ({ id: `r${i + 1}`, a: e.a, b: e.b }));
  const A = applyFillet(S, { mode: 'round', r: 0.1, seg: 6, edges: all, tagOf });
  ck('box all 12 edges: closed', closed(A.polys));
  const A2 = applyFillet(S, { mode: 'chamfer', r: 0.1, edges: all, tagOf });
  ck('box all 12 edges chamfer: closed', closed(A2.polys));
}

// ---------------------------------------------------------------------------------------------------------------
// eğri kenarlar: silindir ağzı, delik ağzı (dışbükey kenar, içbükey dönüş), çıkıntı tabanı (içbükey: dolgu)
// ---------------------------------------------------------------------------------------------------------------
{
  const m = newModel('t');
  const c = newNode(m, 'cylinder', { params: { r: 0.5, h: 1, n: 48 } });
  const S = solidOf(m, c.id);
  const r = 0.1;
  const R = applyFillet(S, { mode: 'round', r, seg: 8, edges: [pick(edgesOf(S), `${c.id}|side`, `${c.id}|top`)], tagOf });
  ck('cylinder rim: closed', closed(R.polys));
  const removed = vol(S) - vol(R.polys);
  const want = 2 * Math.PI * (0.5 - SPAN * r) * r * r * (1 - Math.PI / 4);
  ck('cylinder rim: removed volume ≈ analytic', near(removed, want, 0.05), `${removed} vs ${want}`);
}
{
  const m = newModel('t');
  const b = newNode(m, 'box', { params: { size: [1, 1, 0.4] } });
  const h = newNode(m, 'cylinder', { params: { r: 0.2, h: 1, n: 48 } });
  const d = newNode(m, 'boolean', { op: 'subtract', children: [b.id, h.id] });
  const S = solidOf(m, d.id);
  const r = 0.05;
  const R = applyFillet(S, { mode: 'round', r, seg: 8, edges: [pick(edgesOf(S), `${b.id}|zmax`, `${h.id}|side`)], tagOf });
  ck('hole rim: closed', closed(R.polys));
  const removed = vol(S) - vol(R.polys);
  const want = 2 * Math.PI * (0.2 + SPAN * r) * r * r * (1 - Math.PI / 4);
  ck('hole rim: removed volume ≈ analytic (no slivers)', near(removed, want, 0.05), `${removed} vs ${want}`);
}
{
  const m = newModel('t');
  const p = newNode(m, 'box', { params: { size: [1, 1, 0.2] } });
  const c = newNode(m, 'cylinder', { params: { r: 0.2, h: 0.4, n: 48 }, ...at([0, 0, 0.3]) });
  const u = newNode(m, 'boolean', { op: 'union', children: [p.id, c.id] });
  const S = solidOf(m, u.id);
  const E = edgesOf(S);
  const e = edge(E, `${p.id}|zmax`, `${c.id}|side`);
  ck('boss base edge is concave', !!e && e.convex === false, e && String(e.convex));
  const r = 0.05;
  const R = applyFillet(S, { mode: 'round', r, seg: 8, edges: [pick(E, `${p.id}|zmax`, `${c.id}|side`)], tagOf });
  ck('boss base fill: closed', closed(R.polys));
  const added = vol(R.polys) - vol(S);
  const want = 2 * Math.PI * (0.2 + SPAN * r) * r * r * (1 - Math.PI / 4);
  ck('boss base fill: added volume ≈ analytic', near(added, want, 0.05), `${added} vs ${want}`);
  const C = applyFillet(S, { mode: 'chamfer', r, edges: [pick(E, `${p.id}|zmax`, `${c.id}|side`)], tagOf });
  ck('boss base chamfer fill: closed, adds volume', closed(C.polys) && vol(C.polys) > vol(S));
}
{
  // kutu çıkıntının taban köşesi: iki taban (içbükey) kenarı ve dikey (dışbükey) kenar birlikte seçilince de taban
  // dolguları köşede gönyeyle birleşir (dış köşede boşluk kalmaz)
  const m = newModel('t');
  const p = newNode(m, 'box', { params: { size: [1, 1, 0.2] } });
  const q = newNode(m, 'box', { params: { size: [0.4, 0.4, 0.4] }, ...at([0, 0, 0.3]) });
  const u = newNode(m, 'boolean', { op: 'union', children: [p.id, q.id] });
  const S = solidOf(m, u.id);
  const E = edgesOf(S);
  const want = [[`${p.id}|zmax`, `${q.id}|xmax`], [`${p.id}|zmax`, `${q.id}|ymax`], [`${q.id}|xmax`, `${q.id}|ymax`]];
  const R = applyFillet(S, { mode: 'round', r: 0.05, seg: 8, edges: want.map(([a, b], i) => pick(E, a, b, `r${i + 1}`)), tagOf });
  ck('boss corner with vertical edge: closed', closed(R.polys));
  ck('boss corner with vertical edge: base fill mitred at the outer corner', K_in(R.polys, [0.205, 0.205, 0.102]));
}

// ---------------------------------------------------------------------------------------------------------------
// köşeler: üç kenarlı köşede küre, iki kenarlı dışbükey köşede uzatılmış tüpler, iç (girintili) köşede gönye
// ---------------------------------------------------------------------------------------------------------------
{
  const m = newModel('t');
  const b = newNode(m, 'box', { params: { size: [1, 1, 1] } });
  const S = solidOf(m, b.id);
  const E = edgesOf(S);
  const r = 0.2;
  const R = applyFillet(S, { mode: 'round', r, seg: 8, edges: E.map((e, i) => ({ id: `r${i + 1}`, a: e.a, b: e.b })), tagOf });
  const a = 1 - 2 * r;
  const want = a ** 3 + 6 * a * a * r + 3 * Math.PI * r * r * a + (4 / 3) * Math.PI * r ** 3;
  ck('rounded cube: closed', closed(R.polys));
  ck('rounded cube: volume ≈ analytic', near(vol(R.polys), want, 0.01), `${vol(R.polys)} vs ${want}`);
  const M = toMesh(S).bounds[1];
  const d = [1, 1, 1].map((x) => x / Math.sqrt(3));
  const Ec = M.map((x, i) => x - r + r * d[i]);
  ck('rounded cube: sphere at the corner', !K_in(R.polys, Ec.map((x, i) => x + 0.03 * r * d[i])) && K_in(R.polys, Ec.map((x, i) => x - 0.05 * r * d[i])));
  const top = E.filter((e) => e.a === `${b.id}|zmax` || e.b === `${b.id}|zmax`).map((e, i) => ({ id: `r${i + 1}`, a: e.a, b: e.b }));
  const r2 = 0.1, Ak = r2 * r2 - 0.5 * r2 * r2 * 8 * Math.sin(Math.PI / 16);
  const T = applyFillet(S, { mode: 'round', r: r2, seg: 8, edges: top, tagOf });
  const wantT = 4 * Ak - 4 * r2 ** 3 * (5 / 3 - Math.PI / 2);
  ck('top 4 edges: closed', closed(T.polys));
  ck('top 4 edges: removed volume ≈ analytic', near(vol(S) - vol(T.polys), wantT, 0.02), `${vol(S) - vol(T.polys)} vs ${wantT}`);
}
{
  // L profil: iç köşede (1,1) üst kenarların yuvarlatması gönye düzleminde buluşur (köşede keskin çentik kalmaz)
  const m = newModel('t');
  const L = newNode(m, 'extrude', { params: { pts: [[0, 0], [2, 0], [2, 1], [1, 1], [1, 2], [0, 2]], h: 1 } });
  const S = solidOf(m, L.id);
  const E = edgesOf(S).filter((e) => e.a === `${L.id}|top` || e.b === `${L.id}|top`);
  ck('L profile: 6 top edges', E.length === 6, `${E.length}`);
  const R = applyFillet(S, { mode: 'round', r: 0.1, seg: 8, edges: E.map((e, i) => ({ id: `r${i + 1}`, a: e.a, b: e.b })), tagOf });
  ck('L profile: closed', closed(R.polys));
  ck('L profile: inner corner mitred (no notch)', !K_in(R.polys, [0.98, 0.95, 0.99]) && !K_in(R.polys, [0.95, 0.98, 0.99]));
  ck('L profile: material kept', K_in(R.polys, [0.5, 0.5, 0.5]) && K_in(R.polys, [0.9, 0.9, 0.95]));
  // iki ayrı gövdenin birleşimi (üst yüzler farklı etiketli ama eş düzlemli): yine gönye
  const m2 = newModel('t');
  const b1 = newNode(m2, 'box', { params: { size: [2, 1, 1] }, ...at([1, 0.5, 0.5]) });
  const b2 = newNode(m2, 'box', { params: { size: [1, 2, 1] }, ...at([0.5, 1, 0.5]) });
  const u = newNode(m2, 'boolean', { op: 'union', children: [b1.id, b2.id] });
  const S2 = solidOf(m2, u.id);
  const E2 = edgesOf(S2).filter((e) => /zmax/.test(e.a) || /zmax/.test(e.b));
  const R2 = applyFillet(S2, { mode: 'round', r: 0.1, seg: 8, edges: E2.map((e, i) => ({ id: `r${i + 1}`, a: e.a, b: e.b })), tagOf });
  ck('L from two boxes: closed', closed(R2.polys), `${E2.length} edges`);
  ck('L from two boxes: inner corner mitred', !K_in(R2.polys, [0.98, 0.95, 0.99]) && !K_in(R2.polys, [0.95, 0.98, 0.99]));
}

// ---------------------------------------------------------------------------------------------------------------
// eğri yüzde kenar: dirsek ağzı (gönyedeki kesit iki yüz düzlemi üzerinde kalmalı), çapraz delik ağzı, T boru tabanı
// (sonuç her zaman kapalı; işlenemeyen kenar notla atlanır)
// ---------------------------------------------------------------------------------------------------------------
{
  let okBend = 0, okAll = 0, total = 0, done = 0;
  const info = [];
  for (const n of [24, 48]) for (const r of [0.02, 0.05]) for (const mode of ['round', 'chamfer']) {
    for (const kind of ['bendIn', 'cylHole', 'pipeT']) {
      const m = newModel('t');
      let S, re;
      if (kind === 'bendIn') {
        S = solidOf(m, newNode(m, 'bend', { params: { R: 1, r: 0.3, angle: 90, n, m: Math.round(n / 2) } }).id);
        re = /inlet/;
      } else {
        const a = newNode(m, 'cylinder', { params: { r: 0.5, h: 3, n }, ...at([0, 0, 0], [0, 90, 0]) });
        const b = newNode(m, 'cylinder', { params: { r: kind === 'pipeT' ? 0.3 : 0.2, h: kind === 'pipeT' ? 1.5 : 2, n }, ...at([0, 0, kind === 'pipeT' ? 0.75 : 0]) });
        S = solidOf(m, newNode(m, 'boolean', { op: kind === 'pipeT' ? 'union' : 'subtract', children: [a.id, b.id] }).id);
        re = /n1\|side#n2\|side/;
      }
      const e = edgesOf(S).find((x) => re.test(x.key));
      const R = applyFillet(S, { mode, r, seg: 8, edges: [{ id: 'r1', a: e.a, b: e.b }], tagOf });
      total++;
      const c = closed(R.polys);
      if (c) okAll++; else info.push(`${kind} n=${n} r=${r} ${mode}`);
      if (!R.skipped.length) done++;
      if (kind === 'bendIn' && c && !R.skipped.length && vol(R.polys) < vol(S) - 1e-9) okBend++;
      if (!c || (R.skipped.length && !R.notes.length)) info.push(`note? ${kind} ${R.notes.join('; ')}`);
    }
  }
  ck('curved faces: every result closed (or edge skipped)', okAll === total, `${okAll}/${total} ${info.slice(0, 4).join(' | ')}`);
  // eğri-eğri kenarların bir kısmı kapalı yapılamıyor ve notla atlanıyor (bilinen sınırlama): yarısından çoğu işlenmeli
  ck('bend inlet rim: mostly rounded / chamfered, closed, material removed', okBend >= 4, `${okBend}/8`);
  ck('curved faces: at least half of the edges processed', done >= total * 0.5, `${done}/${total}`);
}

// ---------------------------------------------------------------------------------------------------------------
// ölçü denetimi
// ---------------------------------------------------------------------------------------------------------------
{
  const m = newModel('t');
  const b = newNode(m, 'box', { params: { size: [1, 1, 0.05] } });
  const S = solidOf(m, b.id);
  const R = applyFillet(S, { mode: 'round', r: 0.2, seg: 8, edges: [pick(edgesOf(S), `${b.id}|xmax`, `${b.id}|zmax`)], tagOf });
  ck('radius larger than the face: edge skipped', R.skipped.length === 1 && R.skipped[0] === 'r1', R.skipped.join(','));
  ck('radius larger than the face: body kept', Math.abs(vol(R.polys) - vol(S)) < 1e-12 && closed(R.polys));
  ck('radius larger than the face: note', R.notes.length === 1, R.notes.join('; '));
  const M = applyFillet(S, { mode: 'round', r: 0.02, seg: 8, edges: [{ id: 'r1', a: `${b.id}|xmax`, b: 'nX|nope' }], tagOf });
  ck('missing edge: skipped with a note, body kept', M.skipped[0] === 'r1' && M.notes.length === 1 && Math.abs(vol(M.polys) - vol(S)) < 1e-12, M.notes.join('; '));
}

// ---------------------------------------------------------------------------------------------------------------
// model düğümü (Radyus / Pah)
// ---------------------------------------------------------------------------------------------------------------
{
  const m = newModel('t');
  const b = newNode(m, 'box', { params: { size: [1, 1, 1] } });
  const f = newNode(m, 'fillet', { children: [b.id] });
  ck('fillet node: name stem and defaults', /^radyus\d+$/.test(f.name) && f.params.mode === 'round' && Array.isArray(f.params.edges) && f.params.edges.length === 0, `${f.name} ${JSON.stringify(f.params)}`);
  ck('fillet kind registered', !!KINDS.fillet && isFillet(f) && !isFillet(b));
  const ev = new Evaluator();
  ck('fillet without edges: body unchanged', Math.abs(vol(ev.solid(m, f.id)) - 1) < 1e-12 && closed(ev.solid(m, f.id)));
  f.params = { ...f.params, r: 0.2, seg: 8, edges: [{ id: 'r1', a: `${b.id}|xmax`, b: `${b.id}|zmax` }], eseq: 1 };
  const want = 1 - (0.04 - 0.5 * 0.04 * 8 * Math.sin(Math.PI / 16));
  ck('fillet node: volume', Math.abs(vol(ev.solid(m, f.id)) - want) < 1e-9, `${vol(ev.solid(m, f.id))}`);
  ck('fillet node: no note', !ev.notes.get(f.id) && !ev.errors.get(f.id), ev.notes.get(f.id));
  b.params.size = [1, 2, 1];             // kenar (x maks ↔ z maks) y boyunca: boyu 2 olur
  const want2 = 2 - 2 * (0.04 - 0.5 * 0.04 * 8 * Math.sin(Math.PI / 16));
  ck('fillet node: parametric (box resized, same edge)', Math.abs(vol(ev.solid(m, f.id)) - want2) < 1e-9, `${vol(ev.solid(m, f.id))} vs ${want2}`);
  f.tf = { t: [5, 0, 0], r: [0, 0, 0], s: [1, 1, 1] };
  ck('fillet node: own transform applied', bounds(ev.solid(m, f.id))[0][0] > 3.9);
  f.tf = { t: [0, 0, 0], r: [0, 0, 0], s: [1, 1, 1] };
  // yüz adları: kenar yüzeyi komşu yüzün adını alır (giriş/çıkış adlıysa diğer yüzün)
  const tagF = `${f.id}|r1`;
  ck('fillet face inherits neighbour name', tagName(m, tagF) === tagName(m, `${b.id}|xmax`), tagName(m, tagF));
  b.regions = { xmax: 'inlet', zmax: 'walls' };
  ck('fillet face avoids inlet/outlet name', tagName(m, tagF) === 'walls', tagName(m, tagF));
  f.regions = { r1: 'yuvarlak' };
  ck('fillet face explicit name', tagName(m, tagF) === 'yuvarlak');
  ck('fillet faces listed', JSON.stringify(facesOf(f, null, m)) === '["r1"]', JSON.stringify(facesOf(f, null, m)));
  // kenar bulunamadı
  f.params = { ...f.params, edges: [{ id: 'r1', a: `${b.id}|xmax`, b: `${b.id}|zmax` }, { id: 'r2', a: `${b.id}|xmin`, b: 'nX|zz' }] };
  ev.solid(m, f.id);
  ck('fillet node: note for a missing edge', /r2/.test(ev.notes.get(f.id) || ''), ev.notes.get(f.id));
  // ölçü sıfır → gövde kaybolmaz (dışa aktarmadan düşmesin): olduğu gibi geçer, not düşülür
  f.params = { ...f.params, r: 0 };
  const z = ev.solid(m, f.id);
  ck('fillet node: zero size keeps the body', !ev.errors.get(f.id) && closed(z) && Math.abs(vol(z) - vol(ev.solid(m, b.id))) < 1e-12, `${vol(z)}`);
  ck('fillet node: zero size gives a note', /sıfırdan büyük/.test(ev.notes.get(f.id) || ''), ev.notes.get(f.id));
}
{
  // kopyalama: kenar etiketleri kopyanın düğümlerine taşınır; silme: içi boşalan radyus düğümü de silinir
  const m = newModel('t');
  const b = newNode(m, 'box', { params: { size: [1, 1, 1] } });
  const f = newNode(m, 'fillet', { children: [b.id] });
  f.params = { ...f.params, r: 0.1, edges: [{ id: 'r1', a: `${b.id}|xmax`, b: `${b.id}|zmax` }], eseq: 1 };
  const cid = cloneSubtree(m, f.id);
  const cf = byId(m, cid), cb = byId(m, cf.children[0]);
  ck('clone remaps edge tags', cf.params.edges[0].a === `${cb.id}|xmax` && cf.params.edges[0].b === `${cb.id}|zmax`, JSON.stringify(cf.params.edges));
  const ev = new Evaluator();
  ck('clone evaluates like the original', Math.abs(vol(ev.solid(m, cid)) - vol(ev.solid(m, f.id))) < 1e-12 && !ev.notes.get(cid));
  removeNode(m, cb.id);
  ck('empty fillet node removed', !byId(m, cid));
  // radyusun (tek çocuklu) içindeki gövdeyi kopyalamak: kopya radyusun ikinci çocuğu olup kaybolmamalı, yanına gitmeli
  const bk = cloneSubtree(m, b.id);
  ck('copy of a fillet child is not added to the fillet', f.children.length === 1 && !f.children.includes(bk), JSON.stringify(f.children));
  const pat = newNode(m, 'pattern', { children: [newNode(m, 'box', { params: { size: [1, 1, 1] } }).id] });
  const pk = cloneSubtree(m, pat.children[0]);
  ck('copy of a pattern child is not added to the pattern', pat.children.length === 1 && !pat.children.includes(pk), JSON.stringify(pat.children));
  m.nodes = m.nodes.filter((x) => x.id !== bk && x.id !== pk && x.id !== pat.id && x.id !== (pat.children[0]));
  // yerleşim: radyus düğümü bir boolean içinde, ikisi de taşınmış → çocuk katısını dünyaya taşıyan matris
  const g = newNode(m, 'boolean', { op: 'union', children: [f.id], ...at([0, 0, 3]) });
  f.tf = { t: [1, 0, 0], r: [0, 0, 0], s: [1, 1, 1] };
  const W = placement(m, b.id);
  const bb = bounds(transform(ev.solid(m, b.id), W));
  ck('placement of the child', Math.abs(bb[0][0] - 0.5) < 1e-12 && Math.abs(bb[0][2] - 2.5) < 1e-12, JSON.stringify(bb));
  ck('placement of a top-level node is identity', placement(m, g.id) === null);
}

// ---------------------------------------------------------------------------------------------------------------
// 1.13.0: dar ortak yüz çakışması + zincirlenmiş radyusta smoothNodes teğet dikiş gizleme
// ---------------------------------------------------------------------------------------------------------------
{
  const m = newModel('nf');
  // x kalınlığı 0.1 olan ince levha; sol ve sağ üst kenarlara r=0.06 (toplam 0.12 > 0.10) → ikisi de tooBig ile atlanır
  const b = newNode(m, 'box', { params: { size: [0.1, 1, 1] } });
  const S = solidOf(m, b.id);
  const E = edgesOf(S);
  const e1 = pick(E, `${b.id}|xmin`, `${b.id}|zmax`);
  const e2 = pick(E, `${b.id}|xmax`, `${b.id}|zmax`);
  const R = applyFillet(S, { mode: 'round', r: 0.06, seg: 6, edges: [{ ...e1, id: 'r1' }, { ...e2, id: 'r2' }], tagOf });
  ck('narrow shared face collision: both edges skipped', R.skipped.length === 2 && closed(R.polys) && Math.abs(vol(R.polys) - vol(S)) < 1e-12, JSON.stringify(R.skipped));
  // r=0.04 (toplam 0.08 < 0.10) → ikisi de uygulanır
  const R2 = applyFillet(S, { mode: 'round', r: 0.04, seg: 6, edges: [{ ...e1, id: 'r1' }, { ...e2, id: 'r2' }], tagOf });
  ck('narrow shared face fits when 2r < width', R2.skipped.length === 0 && closed(R2.polys) && vol(R2.polys) < vol(S), JSON.stringify(R2.skipped));

  // smoothNodes: radyus sonrası pürüzsüz teğet dikiş kenarları atlanır
  const m2 = newModel('sm');
  const b2 = newNode(m2, 'box', { params: { size: [1, 1, 1] } });
  const f2 = newNode(m2, 'fillet', { children: [b2.id], params: { mode: 'round', r: 0.15, seg: 8, edges: [{ id: 'r1', a: `${b2.id}|xmax`, b: `${b2.id}|zmax` }], eseq: 1 } });
  const S2 = solidOf(m2, f2.id);
  const allE = edgesOf(S2);
  const smoothE = edgesOf(S2, { smoothNodes: new Set([f2.id]) });
  ck('smoothNodes hides tangent seams of round fillet', smoothE.length < allE.length && !smoothE.some((e) => (e.a === `${f2.id}|r1` && e.b === `${b2.id}|xmax`) || (e.b === `${f2.id}|r1` && e.a === `${b2.id}|xmax`)),
    `${smoothE.length} < ${allE.length}`);
}

console.log(`\nok=${oks} fail=${fails}`);
process.exit(fails ? 1 : 0);
