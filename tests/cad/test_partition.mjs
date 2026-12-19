// node tests/cad/test_partition.mjs — CAD "Böl" (partition): örtüşmeyen gövdeler, bölgeler, iç noktalar, tekil yüz kümesi
import {
  Evaluator, newModel, newNode, byId, toMesh, namedMesh, removeNode, dissolve, topLevel,
  isPartition, regionsOf, regionSurface, toPartition, toSubtract, cloneSubtree, partInfo, pieceId,
} from '../../web/js/cad/model.js';
import { interiorPoint, pointInSolid, lumps } from '../../web/js/cad/kernel.js';

const areaOf = (p) => { let a = 0; const v = p.v; for (let k = 1; k + 1 < v.length; k++) { const u = [v[k][0] - v[0][0], v[k][1] - v[0][1], v[k][2] - v[0][2]], w = [v[k + 1][0] - v[0][0], v[k + 1][1] - v[0][1], v[k + 1][2] - v[0][2]]; a += Math.hypot(u[1] * w[2] - u[2] * w[1], u[2] * w[0] - u[0] * w[2], u[0] * w[1] - u[1] * w[0]); } return a / 2; };
let fails = 0;
const ck = (name, ok, info = '') => { console.log(`${ok ? 'ok  ' : 'FAIL'} ${name} ${info}`); if (!ok) fails++; };
const near = (a, b, rel = 1e-6) => Math.abs(a - b) <= rel * Math.max(1, Math.abs(a), Math.abs(b));
const AX = { tf: { t: [0, 0, 0], r: [0, 90, 0], s: [1, 1, 1] } };      // silindir ekseni → x
const ngonArea = (r, n) => 0.5 * n * r * r * Math.sin((2 * Math.PI) / n);
const ngonPerim = (r, n) => 2 * n * r * Math.sin(Math.PI / n);
const cyl = (m, name, r, h, n = 48, extra = {}) => newNode(m, 'cylinder', { name, params: { r, h, n }, ...AX, ...extra });
const box = (m, name, size, t = [0, 0, 0], extra = {}) => newNode(m, 'box', { name, params: { size }, tf: { t, r: [0, 0, 0], s: [1, 1, 1] }, ...extra });
const part = (m, ids, extra = {}) => newNode(m, 'partition', { children: ids, params: {}, ...extra });
const closed = (polys) => { const me = toMesh(polys); return { ok: me.nOpen === 0 && me.nNonManifold === 0, me }; };

{ // 1) iç içe iki silindir (aynı uzunluk, kapaklar aynı düzlemde): halka + iç silindir
  const m = newModel('t');
  const N = 48, L = 0.2, ro = 0.05, ri = 0.03;
  const outer = cyl(m, 'boru', ro, L, N);
  const inner = cyl(m, 'akiskan', ri, L, N);
  const p = part(m, [outer.id, inner.id], { parts: { [outer.id]: { kind: 'solid' }, [inner.id]: { kind: 'fluid' } } });
  const ev = new Evaluator();
  const ps = ev.pieces(m, p.id);
  ck('nested: two pieces', ps.length === 2 && ps[0].src === outer.id && ps[1].src === inner.id, `${ps.length}`);
  const c0 = closed(ps[0].polys), c1 = closed(ps[1].polys);
  ck('nested: annulus closed', c0.ok, `open=${c0.me.nOpen} nm=${c0.me.nNonManifold}`);
  ck('nested: core closed', c1.ok, `open=${c1.me.nOpen} nm=${c1.me.nNonManifold}`);
  const Vo = ngonArea(ro, N) * L, Vi = ngonArea(ri, N) * L;
  ck('nested: annulus volume', near(c0.me.volume, Vo - Vi, 1e-6), `${c0.me.volume} vs ${Vo - Vi}`);
  ck('nested: core volume', near(c1.me.volume, Vi, 1e-6), `${c1.me.volume} vs ${Vi}`);
  ck('nested: no error / note', !ev.errors.size && !ev.notes.get(p.id), `${[...ev.errors.values()]} ${ev.notes.get(p.id) || ''}`);

  const bodies = ev.bodies(m);
  ck('nested: bodies expands the partition', bodies.length === 2 && bodies[0].id === pieceId(p.id, outer.id) && bodies[1].id === pieceId(p.id, inner.id) && bodies[0].node.id === p.id,
    bodies.map((b) => b.id).join(','));

  const rs = regionsOf(m, ev);
  ck('nested: region names + kinds', rs.length === 2 && rs[0].name === 'boru' && rs[0].kind === 'solid' && rs[1].name === 'akiskan' && rs[1].kind === 'fluid', JSON.stringify(rs.map((r) => [r.name, r.kind])));
  ck('nested: annulus has cut faces from the core', rs[0].cut.length > 0 && rs[0].cut.every((q) => q.tag.startsWith(inner.id + '|')), `${rs[0].cut.length}`);
  ck('nested: core has no cut faces', rs[1].cut.length === 0 && rs[1].own.length === rs[1].polys.length);

  const R = regionSurface(m, ev);
  const a = R.regions[0], f = R.regions[1];
  const rad = (q) => Math.hypot(q[1], q[2]);
  ck('nested: seed of the annulus lies in the wall', !!a.point && rad(a.point) > ri && rad(a.point) < ro && Math.abs(a.point[0]) < L / 2, JSON.stringify(a.point));
  ck('nested: seed of the core lies in the core', !!f.point && rad(f.point) < ri * Math.cos(Math.PI / N) && Math.abs(f.point[0]) < L / 2, JSON.stringify(f.point));
  ck('nested: seeds are inside their own piece only', pointInSolid(ps[0].polys, a.point) && !pointInSolid(ps[1].polys, a.point) && pointInSolid(ps[1].polys, f.point) && !pointInSolid(ps[0].polys, f.point));
  ck('nested: wall gap ≈ thickness', a.gap > 0.6 * (ro - ri) && a.gap < 1.05 * (ro - ri), `${a.gap}`);
  ck('nested: core gap ≈ diameter', f.gap > 1.2 * ri && f.gap < 2.05 * ri, `${f.gap}`);
  ck('nested: neighbours', a.neighbours.length === 1 && a.neighbours[0].name === 'akiskan' && f.neighbours.length === 1 && f.neighbours[0].name === 'boru', JSON.stringify([a.neighbours, f.neighbours]));
  const Aint = ngonPerim(ri, N) * L;
  ck('nested: interface area', near(a.neighbours[0].area, Aint, 1e-6) && near(f.neighbours[0].area, Aint, 0.02), `${a.neighbours[0].area} ${f.neighbours[0].area} vs ${Aint}`);

  // tekil yüz kümesi: dış yan + iki tam kapak + iç yan (arayüz yalnızca bir kez)
  const sm = toMesh(R.surface);
  const Aexp = ngonPerim(ro, N) * L + 2 * ngonArea(ro, N) + ngonPerim(ri, N) * L;
  ck('nested: surface area (interface once)', near(sm.area, Aexp, 1e-6), `${sm.area} vs ${Aexp}`);
  ck('nested: surface has no open edge', sm.nOpen === 0, `open=${sm.nOpen}`);
  ck('nested: surface non-manifold only on the two interface rings', sm.nNonManifold === 2 * N, `nm=${sm.nNonManifold}`);
  const nm = namedMesh(m, sm);
  ck('nested: surface patch names (interface is its own solid)', nm.regions.join() === ['akiskan', 'arayuz_boru_akiskan', 'boru'].sort().join() || nm.regions.slice().sort().join() === ['akiskan', 'arayuz_boru_akiskan', 'boru'].join(), nm.regions.join(','));
  ck('nested: interface record', R.interfaces.length === 1 && R.interfaces[0].name === 'arayuz_boru_akiskan' && R.interfaces[0].a === 'boru' && R.interfaces[0].b === 'akiskan' && near(R.interfaces[0].area, Aint, 1e-6), JSON.stringify(R.interfaces));
  ck('nested: hollow flag', R.regions[0].hollow === true && R.regions[1].hollow === false);
  ck('nested: pieces cached flag', ev.hasPieces(m));
  ck('nested: no leftover bodies / problems', !R.others.length && !R.problems.length, JSON.stringify([R.others, R.problems]));

  // adlandırma geometriyi yeniden hesaplatmaz; sıra değişimi hesaplatır
  const k0 = ev.key(m, p.id);
  p.parts[inner.id].name = 'su'; p.parts[inner.id].kind = 'fluid';
  ck('key ignores part names/kinds', ev.key(m, p.id) === k0);
  ck('renamed region', regionsOf(m, ev)[1].name === 'su');
  p.children.reverse();
  ck('key follows the order', ev.key(m, p.id) !== k0);
  const ps2 = ev.pieces(m, p.id);        // [iç, dış]: sonraki (dış) bütün kalır → iç parça boş
  ck('order: later body wins the overlap', ps2[0].src === inner.id && ps2[0].polys.length === 0 && closed(ps2[1].polys).me.volume > 0.999 * Vo, `${ps2[0].polys.length}`);
  ck('order: empty piece noted', /boş/.test(ev.notes.get(p.id) || ''), ev.notes.get(p.id));
  ck('order: empty piece is not a region', regionsOf(m, ev).length === 1);
}

{ // 2) iç silindir dıştan uzun: taşan uçlar akışkanın dış yüzeyi, ortası arayüz
  const m = newModel('t');
  const N = 32, ro = 0.05, ri = 0.03;
  const outer = cyl(m, 'boru', ro, 0.2, N);
  const inner = cyl(m, 'akis', ri, 0.3, N, { split: true, regions: { bottom: 'inlet', top: 'outlet' } });
  const p = part(m, [outer.id, inner.id]);
  const ev = new Evaluator();
  const ps = ev.pieces(m, p.id);
  ck('long core: both closed', closed(ps[0].polys).ok && closed(ps[1].polys).ok);
  const R = regionSurface(m, ev);
  ck('long core: inlet/outlet named piece defaults to fluid', R.regions[1].kind === 'fluid' && R.regions[0].kind === 'solid', JSON.stringify(R.regions.map((r) => r.kind)));
  const sm = toMesh(R.surface);
  const Aexp = ngonPerim(ro, N) * 0.2 + 2 * (ngonArea(ro, N) - ngonArea(ri, N)) + ngonPerim(ri, N) * 0.3 + 2 * ngonArea(ri, N);
  ck('long core: surface area', near(sm.area, Aexp, 1e-6), `${sm.area} vs ${Aexp}`);
  // yüzey uyumlu: iç silindirin yan yüzleri dış gövdenin kapak düzlemlerinde bölünür; açık kenar kalmaz, yalnızca
  // arayüzün iki ucundaki halkalarda üç yüz birleşir (2N kenar)
  ck('long core: surface conformal (no open edge)', sm.nOpen === 0, `open=${sm.nOpen}`);
  ck('long core: non-manifold only on the two interface rings', sm.nNonManifold === 2 * N, `nm=${sm.nNonManifold}`);
  ck('long core: free + contact of the core', near(R.regions[1].contact.reduce((t, q) => t + areaOf(q), 0), ngonPerim(ri, N) * 0.2, 1e-6)
    && R.regions[0].contact.length === 0 && R.regions[1].free.length > 0 && R.regions[0].free.length > 0);
  const names = namedMesh(m, sm).regions;
  ck('long core: patch names kept', ['inlet', 'outlet', 'boru'].every((x) => names.includes(x)), names.join(','));
  ck('long core: interface area = inner side inside the wall', near(R.regions[0].neighbours[0].area, ngonPerim(ri, N) * 0.2, 1e-6), `${R.regions[0].neighbours[0].area}`);
}

{ // 3) üç gövde: kanal ⊃ blok ⊃ ısıtıcı → hacimler toplamı = kanal
  const m = newModel('t');
  const ch = box(m, 'kanal', [1, 0.4, 0.4], [0, 0, 0], { split: true, regions: { xmin: 'inlet', xmax: 'outlet' } });
  const bl = box(m, 'blok', [0.2, 0.2, 0.2]);
  const ht = box(m, 'isitici', [0.05, 0.05, 0.05]);
  const p = part(m, [ch.id, bl.id, ht.id]);
  const ev = new Evaluator();
  const ps = ev.pieces(m, p.id);
  const vols = ps.map((x) => closed(x.polys).me.volume);
  ck('three: all closed', ps.every((x) => closed(x.polys).ok));
  ck('three: volumes', near(vols[0], 0.16 - 0.008, 1e-9) && near(vols[1], 0.008 - 0.000125, 1e-9) && near(vols[2], 0.000125, 1e-9), vols.join(' '));
  const R = regionSurface(m, ev);
  ck('three: kinds (inlet/outlet → fluid)', R.regions.map((r) => r.kind).join() === 'fluid,solid,solid', R.regions.map((r) => r.kind).join());
  ck('three: neighbour chain', R.regions[0].neighbours.map((n) => n.name).join() === 'blok' && R.regions[1].neighbours.map((n) => n.name).sort().join() === 'isitici,kanal'
    && R.regions[2].neighbours.map((n) => n.name).join() === 'blok', JSON.stringify(R.regions.map((r) => r.neighbours.map((n) => n.name))));
  for (const r of R.regions) ck(`three: seed of ${r.name}`, ps.every((x, i) => pointInSolid(x.polys, r.point) === (i === r.index)), JSON.stringify(r.point));
  ck('three: channel gap is the clearance around the block', R.regions[0].gap > 0.05 && R.regions[0].gap <= 0.4 + 1e-9, `${R.regions[0].gap}`);
  const sm = toMesh(R.surface);
  ck('three: surface area', near(sm.area, (2 * 0.16 + 4 * 0.4) + 6 * 0.04 + 6 * 0.0025, 1e-9), `${sm.area}`);
}

{ // 4) yalnızca temas eden gövdeler (kesişim yok): parçalar aynen kalır, komşuluk temastan bulunur
  const m = newModel('t');
  const board = box(m, 'kart', [0.1, 0.1, 0.01], [0, 0, 0.005]);
  const chip = box(m, 'cip', [0.03, 0.03, 0.01], [0, 0, 0.015]);
  const p = part(m, [board.id, chip.id]);
  const ev = new Evaluator();
  const ps = ev.pieces(m, p.id);
  ck('touching: volumes unchanged', near(closed(ps[0].polys).me.volume, 1e-4, 1e-9) && near(closed(ps[1].polys).me.volume, 9e-6, 1e-9));
  const R = regionSurface(m, ev);
  ck('touching: neighbours found by contact', R.regions[1].neighbours.length === 1 && R.regions[1].neighbours[0].name === 'kart', JSON.stringify(R.regions.map((r) => r.neighbours)));
  ck('touching: contact area (both sides agree)', near(R.regions[1].neighbours[0].area, 9e-4, 1e-6) && near(R.regions[0].neighbours[0].area, 9e-4, 1e-6), `${R.regions[0].neighbours[0].area} ${R.regions[1].neighbours[0].area}`);
  {
    const sm = toMesh(R.surface);
    ck('touching: interface once in the surface', near(sm.area, 2 * 0.01 + 4 * 0.1 * 0.01 + 2 * 9e-4 + 4 * 0.03 * 0.01 - 9e-4, 1e-9) && sm.nOpen === 0, `${sm.area} open=${sm.nOpen} nm=${sm.nNonManifold}`);
    ck('touching: contact belongs to the later body', near(R.regions[1].contact.reduce((t, q) => t + areaOf(q), 0), 9e-4, 1e-9) && R.regions[0].contact.length === 0);
  }
  ck('touching: seeds inside', pointInSolid(ps[0].polys, R.regions[0].point) && pointInSolid(ps[1].polys, R.regions[1].point));
}

{ // 5) çıkarma (subtract) düğümünü bölmeye çevir; çöz; sil; kopyala
  const m = newModel('t');
  const a = cyl(m, 'dis', 0.05, 0.2), b = cyl(m, 'ic', 0.03, 0.2);
  const s = newNode(m, 'boolean', { op: 'subtract', children: [a.id, b.id], name: 'dis_fark' });
  s.params = {};
  const ev = new Evaluator();
  const sub = closed(ev.solid(m, s.id)).me.volume;
  const p = toPartition(m, s.id);
  ck('convert: same node becomes a partition', p && p.id === s.id && isPartition(byId(m, s.id)) && p.children.join() === [a.id, b.id].join());
  const ps = ev.pieces(m, p.id);
  ck('convert: first piece = former subtract result', near(closed(ps[0].polys).me.volume, sub, 1e-9));
  ck('convert: tool kept as a body', near(closed(ps[1].polys).me.volume, ngonArea(0.03, 48) * 0.2, 1e-6));
  ck('convert: top level unchanged', topLevel(m).length === 1 && topLevel(m)[0].id === p.id);
  ck('convert: only subtract booleans', toPartition(m, a.id) === null);

  p.parts = { [a.id]: { name: 'cidar', kind: 'solid' }, [b.id]: { name: 'su', kind: 'fluid' } };
  const cp = cloneSubtree(m, p.id);
  const cn = byId(m, cp);
  ck('clone: children are new nodes', cn.children.length === 2 && cn.children.every((c) => ![a.id, b.id].includes(c) && byId(m, c)));
  ck('clone: parts follow the new children', partInfo(m, cn, cn.children[0]).name === 'cidar' && partInfo(m, cn, cn.children[1]).kind === 'fluid' && !cn.parts[a.id], JSON.stringify(cn.parts));
  removeNode(m, cp);
  ck('clone removed', !byId(m, cp) && topLevel(m).length === 1);

  removeNode(m, b.id);
  ck('one child left: still a partition with one region', isPartition(byId(m, p.id)) && regionsOf(m, new Evaluator()).length === 1);
  dissolve(m, p.id);
  ck('dissolve: child back at top level', !byId(m, p.id) && topLevel(m).map((n) => n.id).join() === a.id);
}

{ // 6) gizli bölme bölge vermez; bölme dışındaki görünür gövdeler raporlanır
  const m = newModel('t');
  const a = box(m, 'a', [1, 1, 1]), b = box(m, 'b', [0.5, 0.5, 0.5]);
  const p = part(m, [a.id, b.id]);
  const loose = box(m, 'serbest', [0.2, 0.2, 0.2], [3, 0, 0]);
  const ev = new Evaluator();
  ck('others listed', regionSurface(m, ev).others.join() === 'serbest');
  loose.hidden = true;
  ck('hidden other ignored', regionSurface(m, ev).others.length === 0);
  p.hidden = true;
  ck('hidden partition: no regions', regionsOf(m, ev).length === 0 && ev.bodies(m).length === 0);
  p.hidden = false;
  // aynı ad iki kez verilirse bölge adları yine de tekil
  p.parts = { [a.id]: { name: 'x' }, [b.id]: { name: 'x' } };
  const names = regionsOf(m, ev).map((r) => r.name);
  ck('unique region names', new Set(names).size === 2 && names[0] === 'x', names.join());
  // result(): tek parça dışa aktarım hâlâ tüm hacmin birleşimi
  const me = toMesh(ev.result(m));
  ck('result() = union of the children', near(me.volume, 1, 1e-9) && me.nOpen === 0, `${me.volume}`);
}

{ // 6b) sonuç hazır mı: gizli gövde ve kullanılmayan taslak sonucu etkilemez (hafif modelde yalnız görünenler hesaplanır)
  const m = newModel('t');
  const sk = newNode(m, 'sketch', { name: 'taslak', plane: 'XY', entities: [] });
  const gizli = box(m, 'gizli', [1, 1, 1], [5, 0, 0], { hidden: true });
  const a = box(m, 'a', [1, 1, 1]);
  const p = part(m, [cyl(m, 'dis', 0.05, 0.2).id, cyl(m, 'ic', 0.03, 0.2).id]);
  const ev = new Evaluator();
  ck('ready: nothing computed → not ready', !ev.isReady(m));
  ev.bodies(m); ev.result(m);                            // panelin hafif model yolu: yalnız görünen üst düzey gövdeler
  ck('ready: visible bodies + result computed → ready', ev.isReady(m));
  ck('ready: isCached still wants hidden body and sketch', !ev.isCached(m), `${sk.id} ${gizli.id}`);
  a.params.size = [2, 1, 1];
  ck('ready: edited visible body → not ready', !ev.isReady(m));
  ev.bodies(m); ev.result(m);
  ck('ready: recomputed → ready', ev.isReady(m));
  const ev2 = new Evaluator();
  ev2.solid(m, a.id); ev2.solid(m, p.id); ev2.result(m);
  ev2.pieceCache.clear();
  ck('ready: partition without pieces → not ready', !ev2.isReady(m));
  // panelin çok bölgeli yolu birleşimi (result) hiç hesaplamaz: yalnız gövdeler + bölge yüzeyi
  const m3 = newModel('t');
  part(m3, [cyl(m3, 'dis', 0.05, 0.2).id, cyl(m3, 'ic', 0.03, 0.2).id], { parts: {} });
  const ev3 = new Evaluator();
  ev3.bodies(m3); regionSurface(m3, ev3);
  ck('ready: region path (no union) → ready without result', ev3.isReady(m3, { result: false }));
  ck('ready: region path → full readiness still wants the union', !ev3.isReady(m3));
  byId(m3, m3.nodes[0].id).params.r = 0.06;
  ck('ready: region path edited → not ready', !ev3.isReady(m3, { result: false }));
}

{ // 7) işçi paketi: parçalar da taşınır, ana iş parçacığı yeniden hesaplamaz
  const m = newModel('t');
  const a = cyl(m, 'dis', 0.05, 0.2), b = cyl(m, 'ic', 0.03, 0.2);
  const p = part(m, [a.id, b.id]);
  const w = new Evaluator();
  for (const n of m.nodes) w.solid(m, n.id);
  w.result(m);
  const pack = JSON.parse(JSON.stringify(w.exportEntries(m)));        // yapısal kopya (postMessage)
  ck('worker pack carries pieces', Array.isArray(pack.pieces) && pack.pieces.length === 1 && pack.pieces[0][1].length === 2);
  const main = new Evaluator();
  ck('main: not cached before inject', !main.isCached(m));
  main.inject(pack.entries, pack.metas, w.resultMemo.key, JSON.parse(JSON.stringify(w.resultMemo.polys)), pack.pieces);
  ck('main: cached after inject', main.isCached(m));
  let computed = 0;
  const orig = main._compute.bind(main);
  main._compute = (...args) => { computed++; return orig(...args); };
  const ps = main.pieces(m, p.id);
  ck('main: pieces without recompute', computed === 0 && ps.length === 2 && ps[0].polys.length > 0, `computed=${computed}`);
}

{ // 8) interiorPoint: içbükey (L) gövde ve boş girdi
  const m = newModel('t');
  const L = newNode(m, 'extrude', { name: 'L', params: { pts: [[0, 0], [1, 0], [1, 0.2], [0.2, 0.2], [0.2, 1], [0, 1]], h: 0.2 } });
  const ev = new Evaluator();
  const polys = ev.solid(m, L.id);
  const ip = interiorPoint(polys);
  ck('L: interior point inside', !!ip && pointInSolid(polys, ip.point), JSON.stringify(ip));
  ck('L: clearance ≈ half the arm thickness', ip.clearance > 0.05 && ip.clearance <= 0.1 + 1e-9, `${ip.clearance}`);
  ck('empty solid → null', interiorPoint([]) === null);
}

{ // adlar ve tür uyarısı: "<ad>_fark" bölmeye çevrilince "<ad>_bolme" olur; kullanıcının verdiği ada dokunulmaz;
  // hiçbir bölge akışkan değilse (türler elle seçilmiş olsa bile) bu söylenir
  const m = newModel('t');
  const a = cyl(m, 'silindir1', 0.05, 0.2), b = cyl(m, 'silindir2', 0.03, 0.2);
  const s = newNode(m, 'boolean', { op: 'subtract', name: 'silindir1_fark', children: [a.id, b.id] });
  box(m, 'silindir1_bolme', [0.01, 0.01, 0.01], [1, 1, 1]);        // ad çakışması: sıradaki boş ad alınmalı
  const p = toPartition(m, s.id);
  ck('names: auto name follows the node kind', p.name === 'silindir1_bolme2', p.name);
  p.parts = { [a.id]: { kind: 'solid' }, [b.id]: { kind: 'solid' } };
  const ev = new Evaluator();
  const R = regionSurface(m, ev);
  ck('kinds: all solid (chosen by hand) is reported', R.problems.some((x) => /akışkan değil/.test(x)), JSON.stringify(R.problems));
  p.parts[b.id].kind = 'fluid';
  const R2 = regionSurface(m, new Evaluator());
  ck('kinds: one fluid → no such problem', !R2.problems.some((x) => /akışkan değil/.test(x)), JSON.stringify(R2.problems));
  toSubtract(m, p.id);
  ck('names: back to a subtract', byId(m, s.id).name === 'silindir1_fark', byId(m, s.id).name);
  const m2 = newModel('t');
  const c = cyl(m2, 'x', 0.05, 0.2), d = cyl(m2, 'y', 0.03, 0.2);
  const s2 = newNode(m2, 'boolean', { op: 'subtract', name: 'cidar', children: [c.id, d.id] });
  ck('names: a user name is kept', toPartition(m2, s2.id).name === 'cidar');
}

{ // kanal + kapakları kanal duvarıyla aynı düzlemde iki boru: üç yüzün buluştuğu arayüz kenarları T-birleşim bırakmamalı
  const VZ = (t) => ({ tf: { t, r: [0, 0, 0], s: [1, 1, 1] } });
  for (const count of [2, 8]) {
    const m = newModel('t');
    const air = box(m, 'hava', [0.1 * count + 0.2, 0.1, 0.1]);
    const tubes = [...Array(count)].map((_, i) => newNode(m, 'cylinder', { name: `boru${i + 1}`, params: { r: 0.02, h: 0.1, n: 48 }, ...VZ([0.1 * (i - (count - 1) / 2), 0, 0]) }));
    part(m, [air.id, ...tubes.map((t) => t.id)]);
    const R = regionSurface(m, new Evaluator());
    const sm = toMesh(R.surface);
    ck(`flush tubes (${count}): region surface has no open edge`, sm.nOpen === 0 && sm.tol === 1e-6, `open=${sm.nOpen} tol=${sm.tol}`);
    ck(`flush tubes (${count}): every region closed, no blocker`, R.regions.every((r) => closed(r.polys).ok) && !R.blockers.length, JSON.stringify(R.blockers));
    ck(`flush tubes (${count}): interfaces`, R.interfaces.length === count && R.interfaces.every((q) => near(q.area, ngonPerim(0.02, 48) * 0.1, 1e-6)), R.interfaces.map((q) => q.area).join(','));
    // en ince yer: borunun kanal duvarına uzaklığı (0.1 - 0.04) / 2; tohumun durduğu ferah yer değil
    const g = R.regions.find((r) => r.name === 'hava');
    ck(`flush tubes (${count}): gap of the duct is the tube-to-wall distance`, g.gap > 0.029 && g.gap < 0.0305 && g.clearance * 2 > g.gap, `${g.gap} (seed ${2 * g.clearance})`);
  }
}

{ // en ince yer: 0.5 mm kanatçıklı soğutucu, 1 mm saclı blok; duvar kalınlığı tekdüze olan boruda değişmez
  const m = newModel('t');
  const air = box(m, 'hava', [0.2, 0.1, 0.06], [0, 0, 0.03]);
  const base = box(m, 'taban', [0.08, 0.06, 0.008], [0, 0, 0.004]);
  const fin = box(m, 'kanat', [0.08, 0.0005, 0.03], [0, -0.024, 0.023]);
  const pat = newNode(m, 'pattern', { name: 'kanatlar', children: [fin.id], params: { mode: 'linear', count: 5, step: [0, 0.012, 0], axis: 'z', angle: 360, centre: [0, 0, 0] } });
  const sink = newNode(m, 'boolean', { name: 'sogutucu', op: 'union', children: [base.id, pat.id], params: {} });
  part(m, [air.id, sink.id]);
  const R = regionSurface(m, new Evaluator());
  const s = R.regions.find((r) => r.name === 'sogutucu');
  ck('thin: heat sink gap is the fin thickness', near(s.gap, 0.0005, 1e-3) && 2 * s.clearance > 0.007, `${s.gap} (seed ${2 * s.clearance})`);
  ck('thin: heat sink is one lump, no blocker', s.lumps === 1 && !R.blockers.length, `${s.lumps} ${JSON.stringify(R.blockers)}`);
  const m2 = newModel('t');
  const o = cyl(m2, 'boru', 0.022, 0.1), i2 = cyl(m2, 'su', 0.02, 0.1);
  part(m2, [o.id, i2.id]);
  const R2 = regionSurface(m2, new Evaluator());
  const w = R2.regions.find((r) => r.name === 'boru');
  ck('thin: pipe wall 2 mm', w.gap > 0.0019 && w.gap <= 0.002 + 1e-9 && w.lumps === 1, `${w.gap}`);
}

{ // listede alttaki gövde bölgeyi ikiye bölüyor: tek tohum yalnızca bir hacmi doldurur → engel
  const run = (build) => { const m = newModel('t'); part(m, build(m)); return regionSurface(m, new Evaluator()); };
  const R = run((m) => [box(m, 'akis', [0.4, 0.1, 0.1]).id, box(m, 'plaka', [0.02, 0.12, 0.12]).id]);
  ck('lumps: duct cut through by a plate → 2 volumes, blocker', R.regions[0].lumps === 2 && R.blockers.some((x) => /"akis".*2 ayrı hacim/.test(x)), JSON.stringify(R.blockers));
  ck('lumps: the blocker is also listed as a problem', R.blockers.every((x) => R.problems.includes(x)));
  const R2 = run((m) => [box(m, 'cubuk', [0.02, 0.02, 0.3]).id, box(m, 'hava', [0.4, 0.1, 0.1]).id]);
  ck('lumps: bar through a duct (duct last) → bar in 2 volumes', R2.regions[0].lumps === 2 && R2.blockers.length === 1, JSON.stringify(R2.blockers));
  const R3 = run((m) => [box(m, 'hava', [1, 1, 1]).id, box(m, 'blok', [0.3, 0.3, 0.3]).id]);
  ck('lumps: block floating in air (hollow) is one volume', R3.regions.every((r) => r.lumps === 1) && !R3.blockers.length, JSON.stringify(R3.blockers));
  const R4 = run((m) => [cyl(m, 'boru', 0.05, 0.2).id, cyl(m, 'su', 0.03, 0.3).id]);
  ck('lumps: pipe wall around a longer core (annulus) is one volume', R4.regions.every((r) => r.lumps === 1) && !R4.blockers.length, JSON.stringify(R4.blockers));
  ck('lumps: two separate boxes counted directly', lumps([...new Evaluator().solid(...(() => { const m = newModel('t'); const a = box(m, 'a', [1, 1, 1]); return [m, a.id]; })()),
    ...new Evaluator().solid(...(() => { const m = newModel('t'); const a = box(m, 'a', [1, 1, 1], [3, 0, 0]); return [m, a.id]; })())]) === 2);
}

{ // iki bölme düğümü: bölgeler yalnızca kendi bölmesinde ayrılır → engel; biri gizlenince kalkar
  const m = newModel('t');
  const p1 = part(m, [box(m, 'hava', [2, 1, 1]).id, box(m, 'blok1', [0.3, 0.3, 0.3], [-0.5, 0, 0]).id]);
  const p2 = part(m, [box(m, 'blok2', [0.9, 0.9, 0.9], [0.4, 0, 0]).id, box(m, 'isitici', [0.1, 0.1, 0.1], [0.4, 0, 0]).id]);
  const R = regionSurface(m, new Evaluator());
  ck('two partitions: blocker', R.blockers.some((x) => /Birden çok bölme/.test(x)) && R.regions.length === 4, JSON.stringify(R.blockers));
  byId(m, p2.id).hidden = true;
  const R2 = regionSurface(m, new Evaluator());
  ck('two partitions: hiding one clears it', !R2.blockers.length && R2.regions.length === 2, JSON.stringify(R2.blockers));
  void p1;
}

{ // yalnızca büyük / küçük harfle ayrışan bölge adları aynı klasöre düşer: ikincisi _2 alır; arayüz adları tekildir
  const m = newModel('t');
  const a = box(m, 'Su', [1, 1, 1]), b = box(m, 'su', [0.3, 0.3, 0.3]);
  part(m, [a.id, b.id]);
  const R = regionSurface(m, new Evaluator());
  ck('names: case-insensitive unique', R.regions.map((r) => r.name).join(',') === 'Su,su_2', R.regions.map((r) => r.name).join(','));
  const m2 = newModel('t');
  const ids = [box(m2, 'a', [1, 1, 1]).id, box(m2, 'b_c', [0.3, 0.3, 0.3], [-0.2, 0, 0]).id];
  const m3 = newModel('t');
  const x = box(m3, 'a', [1, 1, 1]), y = box(m3, 'a_b', [1, 1, 1], [1, 0, 0]), z = box(m3, 'b_c', [0.3, 0.3, 0.3], [-0.2, 0, 0]), w = box(m3, 'c', [0.3, 0.3, 0.3], [1.2, 0, 0]);
  part(m3, [x.id, y.id, z.id, w.id]);
  const R3 = regionSurface(m3, new Evaluator());
  const nm = R3.interfaces.map((q) => q.name);
  ck('names: interface names unique', new Set(nm).size === nm.length && nm.length === 3, nm.join(','));
  void ids;
}

console.log(fails ? `${fails} HATA` : 'TÜM BÖLME TESTLERİ GEÇTİ');
process.exit(fails ? 1 : 0);
