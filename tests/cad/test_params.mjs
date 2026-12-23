// node tests/cad/test_params.mjs — model parametreleri ve ifadeler: ayrıştırma (güvenli, Function yok), sıra /
// döngü / bilinmeyen ad, düğüm alanlarına ve taslak ölçülerine uygulama (saf), yeniden adlandırma, kullanım listesi,
// bağı koparma; eski modellerin değişmemesi; gövdeyi izleyen akış alanı
import { Evaluator, newModel, newNode, addTunnel, bounds, stopFollow, tunnelBox } from '../../web/js/cad/model.js';
import { bodyInfo } from '../../web/js/cad/measure.js';
import { newSketchParams, rectEnts, addEnt } from '../../web/js/cad/sketch.js';
import * as KC from '../../web/js/cad/constraints.js';
import { parseExpr, evalExpr, refsOf, validName, resolveParams, applyParams, setExpr, getPath, setPath, usages, renameParam, unbindParam } from '../../web/js/cad/params.js';
import { generate } from '../../web/js/cad/genworker.js';

let fails = 0;
const ck = (name, ok, info = '') => { console.log(`${ok ? 'ok  ' : 'FAIL'} ${name} ${info}`); if (!ok) fails++; };
const near = (a, b, tol) => Math.abs(a - b) <= tol;
const throws = (fn) => { try { fn(); return false; } catch { return true; } };
const ev0 = (s, scope = new Map()) => evalExpr(parseExpr(s), scope);
const volOf = (m, id) => bodyInfo(new Evaluator().solid(m, id)).volume;

// --- ayrıştırma ve hesap
ck('2*pi*0,1', near(ev0('2*pi*0,1'), 0.6283185307, 1e-10), ev0('2*pi*0,1'));
ck('üs sağdan birleşir: 2^3^2 = 512', ev0('2^3^2') === 512);
ck('-2^2 = -4', ev0('-2^2') === -4);
ck('öncelik: 1+2*3 = 7, (1+2)*3 = 9', ev0('1+2*3') === 7 && ev0('(1+2)*3') === 9);
ck('fonksiyon: sqrt(16)+abs(-1) = 5', ev0('sqrt(16)+abs(-1)') === 5);
ck('bilimsel gösterim 1e-3', ev0('1e-3') === 0.001 && ev0('.5') === 0.5);
ck('alert(1) reddedilir', throws(() => ev0('alert(1)')));
ck('a.b reddedilir', throws(() => ev0('a.b', new Map([['a', 1]]))));
ck('1;2 reddedilir', throws(() => ev0('1;2')));
ck('constructor bilinmeyen ad', throws(() => ev0('constructor')));
ck('__proto__ bilinmeyen ad', throws(() => ev0('__proto__')));
ck('boş ifade reddedilir', throws(() => ev0('  ')));
ck('eksik parantez reddedilir', throws(() => ev0('(1+2')));
ck('sıfıra bölme sayı değil', throws(() => ev0('1/0')));
ck('refsOf: D/2 + L*pi → {D, L}', [...refsOf(parseExpr('D/2 + L*pi'))].sort().join(',') === 'D,L');
ck('scope ile hesap', ev0('D/2', new Map([['D', 0.3]])) === 0.15);

// --- ad kuralları
const pm = newModel('p');
pm.params = [{ name: 'D', expr: '0.1' }];
ck('geçerli ad', validName('L_1', pm) === null);
ck('rakamla başlayan ad', typeof validName('1L', pm) === 'string');
ck('ayrılmış ad pi / sin', typeof validName('pi', pm) === 'string' && typeof validName('sin', pm) === 'string');
ck('var olan ad', typeof validName('D', pm) === 'string' && validName('D', pm, 'D') === null);

// --- parametre çözümü
const r1 = resolveParams([{ name: 'R', expr: 'D/2' }, { name: 'D', expr: '0.1' }]);
ck('sıra fark etmez: R = D/2 = 0.05', r1.values.get('R') === 0.05 && !r1.errors.size);
const r2 = resolveParams([{ name: 'A', expr: 'B+1' }, { name: 'B', expr: 'A*2' }, { name: 'C', expr: '3' }]);
ck('döngü: A ve B hatalı, C çözülür', r2.errors.has('A') && r2.errors.has('B') && /döngüsel/i.test(r2.errors.get('A')) && r2.values.get('C') === 3, JSON.stringify([...r2.errors]));
const r3 = resolveParams([{ name: 'A', expr: 'X+1' }, { name: 'B', expr: 'A*2' }]);
ck('bilinmeyen ad ve ona bağlı olan hatalı', r3.errors.has('A') && r3.errors.has('B'), JSON.stringify([...r3.errors]));

// --- düğüme uygulama (saf)
{
  const m = newModel('a');
  m.params = [{ name: 'D', expr: '0.2' }, { name: 'L', expr: '1' }];
  const c = newNode(m, 'cylinder', { params: { r: 0.25, h: 1, n: 64 } });
  c.expr = { 'params.r': 'D/2', 'tf.t.0': 'L+0.1' };
  const before = JSON.stringify(m);
  const out = applyParams(m);
  const c2 = out.model.nodes.find((n) => n.id === c.id);
  ck('girdi modeli değişmez', JSON.stringify(m) === before);
  ck('r = D/2 = 0.1', c2.params.r === 0.1, c2.params.r);
  ck('konum x = L+0.1 = 1.1', near(c2.tf.t[0], 1.1, 1e-12), c2.tf.t[0]);
  ck('hacim π·0.01·1', near(volOf(out.model, c.id), Math.PI * 0.01, 0.002 * Math.PI * 0.01), volOf(out.model, c.id));
  ck('hata yok', out.errors.length === 0 && out.conflicts.length === 0);
  // hatalı ifade: değer değişmez, hata listelenir
  out.model.nodes.find((n) => n.id === c.id).expr['params.h'] = 'Q*2';
  const bad = applyParams(out.model);
  const c3 = bad.model.nodes.find((n) => n.id === c.id);
  ck('bilinmeyen ad: değer değişmez, hata var', c3.params.h === 1 && bad.errors.some((e) => e.nodeId === c.id && e.path === 'params.h'), JSON.stringify(bad.errors));

  // setExpr: adsız ifade sayı olarak yazılır, ad içeren saklanır
  const m2 = JSON.parse(JSON.stringify(out.model));
  setExpr(m2, c.id, 'params.h', '2*0.5');
  const c4 = m2.nodes.find((n) => n.id === c.id);
  ck('setExpr düz ifade: değer yazılır, ifade saklanmaz', c4.params.h === 1 && !('params.h' in (c4.expr || {})));
  setExpr(m2, c.id, 'params.h', 'L*3');
  ck('setExpr adlı ifade saklanır', m2.nodes.find((n) => n.id === c.id).expr['params.h'] === 'L*3');
  const app2 = applyParams(m2).model;
  ck('adlı ifade uygulanır: h = 3', app2.nodes.find((n) => n.id === c.id).params.h === 3);
  setExpr(m2, c.id, 'params.r', '0.3');
  ck('düz sayı bağı koparır', m2.nodes.find((n) => n.id === c.id).params.r === 0.3 && !('params.r' in m2.nodes.find((n) => n.id === c.id).expr));

  // kullanım, yeniden adlandırma, bağı koparma
  const m3 = JSON.parse(JSON.stringify(out.model));
  m3.params.push({ name: 'R', expr: 'D/2' });
  const u = usages(m3, 'D');
  ck('usages: düğüm alanı ve parametre', u.some((x) => x.nodeId === c.id && x.path === 'params.r') && u.some((x) => x.param === 'R'), JSON.stringify(u));
  renameParam(m3, 'D', 'Dia');
  const c5 = m3.nodes.find((n) => n.id === c.id);
  ck('renameParam ifadeleri günceller', c5.expr['params.r'] === 'Dia/2' && m3.params.some((p) => p.name === 'Dia') && m3.params.find((p) => p.name === 'R').expr === 'Dia/2');
  ck('renameParam geçersiz adı reddeder', throws(() => renameParam(m3, 'Dia', 'L')));
  const m4 = applyParams(m3).model;
  unbindParam(m4, 'Dia');
  const c6 = m4.nodes.find((n) => n.id === c.id);
  ck('unbindParam: ifade kalkar, değer kalır', !('params.r' in (c6.expr || {})) && c6.params.r === 0.1 && !m4.params.some((p) => p.name === 'Dia'));
  ck('unbindParam: ona bağlı parametre o anki değere döner', m4.params.find((p) => p.name === 'R').expr === '0.1', m4.params.find((p) => p.name === 'R').expr);
}

// --- taslak ölçüsü
{
  const m = newModel('s');
  m.params = [{ name: 'W', expr: '0.3' }];
  const sk = newNode(m, 'sketch', { params: newSketchParams({ type: 'XY', offset: 0 }) });
  for (const e of rectEnts([0, 0], [0.2, 0.1])) addEnt(sk.params, e);
  const hl = sk.params.ents.find((e) => e.type === 'line' && Math.abs(e.a[1] - e.b[1]) < 1e-12);
  const add = KC.addConstraint(sk.params, { type: 'length', refs: [{ e: hl.id }], value: 0.2 });
  ck('taslağa uzunluk ölçüsü eklendi', add.ok, JSON.stringify(add.reason || ''));
  sk.params = add.params;
  const cid = add.id;
  sk.params.constraints.find((c) => c.id === cid).expr = 'W';
  const out = applyParams(m);
  const ps = out.model.nodes.find((n) => n.id === sk.id).params;
  const ln = ps.ents.find((e) => e.id === hl.id);
  ck('ölçü W = 0.3 uygulanır', near(Math.hypot(ln.b[0] - ln.a[0], ln.b[1] - ln.a[1]), 0.3, 1e-9) && ps.constraints.find((c) => c.id === cid).value === 0.3);
  ck('ölçünün ifadesi korunur', ps.constraints.find((c) => c.id === cid).expr === 'W');
  const m0 = JSON.parse(JSON.stringify(out.model));
  m0.params[0].expr = '0';
  const bad = applyParams(m0);
  const ps2 = bad.model.nodes.find((n) => n.id === sk.id).params;
  ck('W = 0 çelişki: taslak değişmez', bad.conflicts.some((x) => x.sketchId === sk.id && x.cid === cid) && JSON.stringify(ps2) === JSON.stringify(out.model.nodes.find((n) => n.id === sk.id).params));
  ck('usages taslak ölçüsünü listeler', usages(out.model, 'W').some((x) => x.sketchId === sk.id && x.cid === cid));
}

// --- eski model değişmez
{
  const m = newModel('eski');
  const b = newNode(m, 'box', { params: { size: [1, 1, 1] } });
  const c = newNode(m, 'cylinder', { params: { r: 0.2, h: 2, n: 32 } });
  const bo = newNode(m, 'boolean', { op: 'subtract', children: [b.id, c.id] });
  const k0 = new Evaluator().key(m, bo.id);
  const out = applyParams(m);
  ck('eski model: JSON aynı', JSON.stringify(out.model) === JSON.stringify(m));
  ck('eski model: ev.key aynı', new Evaluator().key(out.model, bo.id) === k0);
  // ifade geometriyi değiştirmez (değer düğümde yazılı): yalnız ifade eklemek önbelleği bozmamalı
  const m2 = JSON.parse(JSON.stringify(m));
  m2.nodes.find((n) => n.id === c.id).expr = { 'params.r': '0.2' };
  ck('ifade ev.key\'i değiştirmez', new Evaluator().key(m2, bo.id) === k0);
}

// --- gövdeyi izleyen akış alanı
{
  const span = (polys, i) => { const b = bounds(polys); return b[1][i] - b[0][i]; };
  const mk = (follow) => {
    const m = newModel('f');
    m.params = [{ name: 'S', expr: '1' }];
    const b = newNode(m, 'box', { params: { size: [1, 1, 1] } });
    b.expr = { 'params.size.0': 'S' };
    const ev = new Evaluator();
    const bb = bounds(ev.solid(m, b.id));
    const { tunnel, bool } = addTunnel(m, [b.id], bb, { up: 3, down: 6, polys: ev.solid(m, b.id), dim: '3d' });
    if (!follow) delete tunnel.follow;
    return { m, b, tunnel, bool };
  };
  const A = mk(true);
  ck('yeni tünel follow saklar (polys ve dim yok)', A.tunnel.follow && A.tunnel.follow.up === 3 && A.tunnel.follow.down === 6 && !('polys' in A.tunnel.follow) && !('dim' in A.tunnel.follow), JSON.stringify(A.tunnel.follow));
  const ev = new Evaluator();
  ck('izleyen tünel: başta x boyu 10', near(span(ev.solid(A.m, A.bool.id), 0), 10, 1e-9), span(ev.solid(A.m, A.bool.id), 0));
  A.m.params[0].expr = '2';
  const A2 = applyParams(A.m).model;
  const r2 = ev.solid(A2, A.bool.id);
  ck('gövde 2 katı: x boyu (1+3+6)·2 = 20', near(span(r2, 0), 20, 1e-9), span(r2, 0));
  const fit = ev.meta.get(ev.key(A2, A.bool.id)).fitted;
  ck('ev.meta fitted boyut ve konum', fit && near(fit.size[0], 20, 1e-9) && near(fit.t[0], 3, 1e-9), JSON.stringify(fit));
  ck('tünelin kayıtlı boyutu değişmez', A2.nodes.find((n) => n.id === A.tunnel.id).params.size[0] === 10);
  const B = mk(false);
  B.m.params[0].expr = '2';
  const B2 = applyParams(B.m).model;
  ck('izlemeyen tünel sabit: x boyu 10', near(span(new Evaluator().solid(B2, B.bool.id), 0), 10, 1e-9));
  // izleyen alanı içeren başka boolean, çocuğun uydurmasını kendine almaz
  const extra = newNode(A2, 'sphere', { params: { r: 0.1 } });
  const u = newNode(A2, 'boolean', { op: 'union', children: [extra.id, A.bool.id] });
  const ev3 = new Evaluator();
  ev3.solid(A2, u.id);
  ck('dış boolean fitted taşımaz', !ev3.meta.get(ev3.key(A2, u.id)).fitted && !!ev3.meta.get(ev3.key(A2, A.bool.id)).fitted);
  A2.nodes = A2.nodes.filter((n) => n.id !== u.id && n.id !== extra.id);
  // tunnelBox addTunnel ile aynı kural
  const tb = tunnelBox([[0, 0, 0], [1, 1, 1]], { up: 3, down: 6 });
  ck('tunnelBox: lo/hi ve yama adları', near(tb.lo[0], -3, 1e-12) && near(tb.hi[0], 7, 1e-12) && tb.regions.xmin === 'inlet');
  // stopFollow
  stopFollow(A2, A.bool.id, fit);
  const tn = A2.nodes.find((n) => n.id === A.tunnel.id);
  ck('stopFollow: follow yok, boyut uydurulmuş boyut', !tn.follow && near(tn.params.size[0], 20, 1e-12) && near(tn.tf.t[0], fit.t[0], 1e-12));
  ck('stopFollow sonrası sonuç aynı', near(span(new Evaluator().solid(A2, A.bool.id), 0), 20, 1e-9));
  // 2B izleyen tünel: dilim kalınlığı T değişmez
  const m = newModel('f2');
  m.params = [{ name: 'S', expr: '1' }];
  const b = newNode(m, 'box', { params: { size: [1, 0.5, 1] } });
  b.expr = { 'params.size.0': 'S' };
  const e2 = new Evaluator();
  const { bool } = addTunnel(m, [b.id], bounds(e2.solid(m, b.id)), { twoD: true, T: 0.02, up: 3, down: 6, side: 2 });
  m.params[0].expr = '3';
  const m3 = applyParams(m).model;
  const r3 = e2.solid(m3, bool.id);
  ck('2B izleyen: x boyu 30, z kalınlığı 0.02', near(span(r3, 0), 30, 1e-9) && near(span(r3, 2), 0.02, 1e-12), `${span(r3, 0)} ${span(r3, 2)}`);
  // izleyen tünelde zemin kuralı: hata boolean'ın hatası olur
  const mg = newModel('g');
  const cy = newNode(mg, 'cylinder', { params: { r: 0.25, h: 1, n: 32 } });
  const eg = new Evaluator();
  const { bool: bg, tunnel: tg } = addTunnel(mg, [cy.id], bounds(eg.solid(mg, cy.id)), { twoD: true, T: 0.02, ground: true, gap: 0.1 });
  tg.follow.gap = 0;
  eg.solid(mg, bg.id);
  ck('izleyen 2B zeminde eğri taban: düğüm hatası', /alt yüzü düz değil/.test(eg.errors.get(bg.id) || ''), eg.errors.get(bg.id));
}

// --- Parametrik Çalışma geometri üretimi (genworker.generate: değerleri kopyaya yaz, uygula, paketle)
{
  const m = newModel('kanal');
  m.params = [{ name: 'D', expr: '0.1' }, { name: 'L', expr: '10*D' }];
  const c = newNode(m, 'cylinder', { name: 'silindir', params: { r: 0.05, h: 0.1, n: 24 } });
  c.expr = { 'params.r': 'D/2' };
  const ev = new Evaluator();
  addTunnel(m, [c.id], bounds(ev.solid(m, c.id)), { up: 3, down: 6, side: 2, top: 3, bottom: 3, polys: ev.solid(m, c.id), dim: '3d' });
  const before = JSON.stringify(m);
  const pkg = generate({ model: m, values: { D: 0.2 }, file: 'kanal' });
  const xs = pkg.stl.match(/vertex\s+(\S+)/g).map((v) => Number(v.split(/\s+/)[1]));
  const span = Math.max(...xs) - Math.min(...xs);
  ck('üretim: D = 0.2 → x boyu 10·D = 2', near(span, 2, 1e-9), span);
  ck('üretim: dosya adı, yüzler, hata yok', pkg.file === 'kanal' && pkg.info.patches.includes('silindir') && !pkg.errors.length && pkg.info.nOpen === 0,
    JSON.stringify({ f: pkg.file, p: pkg.info.patches, e: pkg.errors }));
  ck('üretim girdiyi değiştirmez', JSON.stringify(m) === before);
  ck('üretim: bölge düğümü bilgisi pakete girmez (node yok)', pkg.zones.every((z) => !('node' in z)));
  let e = null;
  try { generate({ model: m, values: { Yok: 1 }, file: 'kanal' }); } catch (x) { e = x.message; }
  ck('üretim: bilinmeyen parametre adı hata', /Yok/.test(e || ''), e);
  e = null;
  try { generate({ model: m, values: { D: NaN }, file: 'kanal' }); } catch (x) { e = x.message; }
  ck('üretim: sayı olmayan değer hata', /sayı değil/.test(e || ''), e);
  // D = 0: silindir kaybolur → yüz listesinde yok (sunucu put_geometry yüz adı farkıyla reddeder)
  const z = generate({ model: m, values: { D: 0 }, file: 'kanal' });
  ck('üretim: D = 0 → silindir yüzü yok', !z.info.patches.includes('silindir'), z.info.patches);
}

// --- 1.13.0: setPath dizi koruması + applyParams/setExpr int/min/abs kuralları
{
  const m = newModel('rules');
  m.params = [{ name: 'N', expr: '12.6' }, { name: 'S', expr: '-2.5' }, { name: 'BadN', expr: '1' }];
  const c = newNode(m, 'cylinder', { params: { r: 0.2, h: 1, n: 16 } });
  const b = newNode(m, 'box', { params: { size: [1, 1, 1] } });
  ck('getPath dizi length reddedilir', getPath(c, 'tf.t.length') === undefined);
  ck('setPath dizi length reddedilir', throws(() => setPath(c, 'tf.t.length', 5)));
  ck('setPath dizi taşma reddedilir', throws(() => setPath(c, 'tf.t.9', 5)));
  c.expr = { 'params.n': 'N' };
  b.expr = { 'params.size.0': 'S' };
  const r = applyParams(m);
  ck('applyParams int yuvarlar (12.6 → 13)', r.model.nodes.find((x) => x.id === c.id).params.n === 13 && !r.errors.length);
  ck('applyParams abs uygular (-2.5 → 2.5)', r.model.nodes.find((x) => x.id === b.id).params.size[0] === 2.5);
  // parametre sonradan min altına düşerse applyParams hata yazar, alan değişmez
  m.params[0].expr = '1';
  const r2 = applyParams(m);
  ck('applyParams min altı hata, değer korunur', r2.errors.some((e) => e.nodeId === c.id && e.path === 'params.n') && r2.model.nodes.find((x) => x.id === c.id).params.n === 16);
  ck('setExpr min altı reddeder ve ifadeyi yazmaz', throws(() => setExpr(m, c.id, 'params.n', 'BadN')) && c.expr['params.n'] === 'N');
}

console.log(fails ? `${fails} FAIL` : 'hepsi geçti');
process.exit(fails ? 1 : 0);
