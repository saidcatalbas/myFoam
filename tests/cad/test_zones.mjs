// node tests/cad/test_zones.mjs — bölge gövdeleri (inceltme / MRF / gözenekli): rol kuralları, sonuçtan ayrılma,
// MRF ekseni, dışa aktarma paketi (SI, ad çakışması, dönen / dönmeyen yamalar, 2B dilim, hatalar ve uyarılar),
// Adımlar şeridi metni
import {
  Evaluator, newModel, newNode, addTunnel, bounds, isTwoD, ROLE_DEFAULTS, canHaveRole, setRole, isZoneBody, mrfAxis,
  domainBodies, toMesh,
} from '../../web/js/cad/model.js';
import { buildPackage } from '../../web/js/cad/package.js';
import { stepStates, modelSig } from '../../web/js/cad/workflow.js';
import { bodyInfo } from '../../web/js/cad/measure.js';

let fails = 0;
const ck = (name, ok, info = '') => { console.log(`${ok ? 'ok  ' : 'FAIL'} ${name} ${info}`); if (!ok) fails++; };
const near = (a, b, tol) => Math.abs(a - b) <= tol;
const throws = (fn) => { try { fn(); return false; } catch { return true; } };
const solids = (stl) => (stl.match(/^solid .*$/gm) || []);

// --- sonuçtan ayrılma, akış alanı, bodies
{
  const m = newModel('z');
  const b = newNode(m, 'box', { params: { size: [1, 1, 1] } });
  const c = newNode(m, 'cylinder', { params: { r: 0.3, h: 1, n: 32 }, tf: { t: [3, 0, 0], r: [0, 0, 0], s: [1, 1, 1] } });
  setRole(m, c.id, { kind: 'mrf' });
  ck('rol varsayılanları: mrf rpm 1000, level 0, auto', c.role.rpm === 1000 && c.role.level === 0 && c.role.auto === true, JSON.stringify(c.role));
  ck('isZoneBody', isZoneBody(c) && !isZoneBody(b));
  ck('domainBodies bölge gövdesini almaz', JSON.stringify(domainBodies(m)) === JSON.stringify([b.id]));
  const ev = new Evaluator();
  const { bool } = addTunnel(m, domainBodies(m), bounds(ev.solid(m, b.id)), { up: 3, down: 6 });
  const vol = bodyInfo(ev.result(m)).volume;
  ck('result = tünel − kutu (silindir dahil değil)', near(vol, 10 * 5 * 7 - 1, 1e-6), vol);
  const bd = ev.bodies(m);
  ck('bodies bölgeyi zone: true ile verir', bd.some((x) => x.id === c.id && x.zone === true) && bd.some((x) => x.id === bool.id && !x.zone));
  ck('ROLE_DEFAULTS refine level 2', ROLE_DEFAULTS.refine.level === 2);
  // rol kaldırma
  const m2 = JSON.parse(JSON.stringify(m));
  setRole(m2, c.id, null);
  ck('setRole null rolü kaldırır', !('role' in m2.nodes.find((n) => n.id === c.id)));
  // rolün değiştirilmesi modelSig'i değiştirir; rolsüz model imzası eski biçimde
  const ev2 = new Evaluator();
  const s1 = modelSig(m, ev2);
  const m3 = JSON.parse(JSON.stringify(m));
  m3.nodes.find((n) => n.id === c.id).role.rpm = 2000;
  ck('rol değişikliği modelSig\'i değiştirir', modelSig(m3, ev2) !== s1);
  ck('rol katının anahtarını değiştirmez', ev2.key(m, c.id) === ev2.key(m3, c.id));
}

// --- canHaveRole
{
  const m = newModel('c');
  const a = newNode(m, 'box', { params: { size: [1, 1, 1] } });
  const s = newNode(m, 'sphere', { params: { r: 0.2, n: 16 } });
  const u = newNode(m, 'boolean', { op: 'union', children: [a.id, s.id] });
  ck('boolean içindeki çocuk rol alamaz', !canHaveRole(m, s.id) && canHaveRole(m, u.id));
  ck('rol verilemeyen gövdede setRole hata', throws(() => setRole(m, s.id, { kind: 'refine' })));
  const m2 = newModel('p');
  const x = newNode(m2, 'box', { params: { size: [1, 1, 1] } });
  const y = newNode(m2, 'sphere', { params: { r: 0.2, n: 16 } });
  const z = newNode(m2, 'cylinder', { params: { r: 0.1, h: 3, n: 16 } });
  newNode(m2, 'partition', { children: [x.id, y.id] });
  ck('bölme olan modelde rol yok', !canHaveRole(m2, z.id));
  const m3 = newModel('k');
  const sk = newNode(m3, 'sketch', {});
  ck('taslak rol alamaz', !canHaveRole(m3, sk.id));
}

// --- mrfAxis
{
  const m = newModel('a');
  const c = newNode(m, 'cylinder', { params: { r: 0.2, h: 1, n: 24 }, tf: { t: [1, 2, 3], r: [90, 0, 0], s: [1, 1, 1] } });
  setRole(m, c.id, { kind: 'mrf' });
  const ax = mrfAxis(m, new Evaluator(), c.id);
  ck('mrfAxis: x çevresinde 90° → ±y', near(Math.abs(ax.axis[1]), 1, 1e-9) && near(Math.hypot(...ax.axis), 1, 1e-12), JSON.stringify(ax));
  ck('mrfAxis: origin konum', ax.origin.every((v, i) => near(v, [1, 2, 3][i], 1e-12)));
  c.role.auto = false; c.role.axis = [1, 0, 0]; c.role.origin = [0, 0, 5];
  const ax2 = mrfAxis(m, new Evaluator(), c.id);
  ck('auto false: rol değerleri', ax2.axis[0] === 1 && ax2.origin[2] === 5);
  const k = newNode(m, 'box', { params: { size: [2, 2, 2] }, tf: { t: [5, 0, 0], r: [0, 0, 0], s: [1, 1, 1] } });
  setRole(m, k.id, { kind: 'mrf' });
  const ax3 = mrfAxis(m, new Evaluator(), k.id);
  ck('kutu: z ekseni, sınır kutusu merkezi', ax3.axis[2] === 1 && near(ax3.origin[0], 5, 1e-12));
}

// --- paket: MRF dönen / dönmeyen yamalar
{
  const m = newModel('kanal');
  const ch = newNode(m, 'box', { name: 'kanal', params: { size: [4, 1, 1] }, split: true, regions: { xmin: 'inlet', xmax: 'outlet', '@all': 'walls' } });
  const imp = newNode(m, 'box', { name: 'pervane', params: { size: [0.3, 0.3, 0.3] }, regions: { '@all': 'blade' } });
  const sub = newNode(m, 'boolean', { op: 'subtract', children: [ch.id, imp.id] });
  sub.params = {};
  const fan = newNode(m, 'cylinder', { name: 'fan', params: { r: 0.4, h: 2, n: 32 } });
  setRole(m, fan.id, { kind: 'mrf' });
  const ev = new Evaluator();
  const pk = buildPackage(m, ev, { file: 'kanal' });
  ck('paket: hata yok', pk.errors.length === 0, JSON.stringify(pk.errors));
  const z = pk.zones[0];
  ck('zones[0] mrf, ad fan', z && z.kind === 'mrf' && z.name === 'fan' && z.file === 'fan.stl', JSON.stringify(z && { kind: z.kind, name: z.name, file: z.file }));
  ck('omega = 1000·2π/60', near(z.mrf.omega, 1000 * 2 * Math.PI / 60, 1e-9));
  ck('blade dönen, walls / inlet / outlet dönmeyen', z.mrf.rotating.includes('blade') && z.mrf.nonRotating.includes('walls') && z.mrf.nonRotating.includes('inlet') && !z.mrf.rotating.includes('walls'), JSON.stringify(z.mrf));
  ck('bölge STL tek solid fan', solids(z.stl).length === 1 && solids(z.stl)[0] === 'solid fan');
  ck('ana STL bölgeyi içermez', !/solid fan/.test(pk.stl) && /solid walls/.test(pk.stl));
  ck('paket bilgisi', pk.file === 'kanal' && pk.info.nOpen === 0 && pk.twoD === null);
  ck('gizli bölge gövdesi yok: hiddenZones boş', Array.isArray(pk.hiddenZones) && pk.hiddenZones.length === 0, JSON.stringify(pk.hiddenZones));
  // gizli bölge gövdesi gönderilmez ama adıyla bildirilir (panel göndermeden önce sorar: vakadaki MRF girdisi silinirdi)
  fan.hidden = true;
  const ph = buildPackage(m, new Evaluator(), { file: 'kanal' });
  ck('gizli bölge gövdesi pakete girmez', ph.zones.length === 0 && ph.errors.length === 0, JSON.stringify(ph.errors));
  ck('gizli bölge gövdesi hiddenZones\'ta adı ve türüyle', JSON.stringify(ph.hiddenZones) === JSON.stringify([{ name: 'fan', kind: 'mrf' }]), JSON.stringify(ph.hiddenZones));
  fan.hidden = false;
}

// --- mm: SI dönüşümü
{
  const m = newModel('mm');
  m.unit = 'mm';
  newNode(m, 'box', { params: { size: [400, 100, 100] } });
  const c = newNode(m, 'cylinder', { name: 'rotor', params: { r: 20, h: 50, n: 24 }, tf: { t: [100, 0, 0], r: [0, 0, 0], s: [1, 1, 1] } });
  setRole(m, c.id, { kind: 'mrf' });
  const p = newNode(m, 'box', { name: 'filtre', params: { size: [50, 10, 10] }, tf: { t: [-100, 0, 0], r: [0, 0, 0], s: [1, 1, 1] } });
  setRole(m, p.id, { kind: 'porous' });
  const pk = buildPackage(m, new Evaluator(), { file: 'mm' });
  const zr = pk.zones.find((z) => z.name === 'rotor'), zp = pk.zones.find((z) => z.name === 'filtre');
  ck('mm: MRF origin SI', zr && zr.mrf.origin.every((v, i) => near(v, [0.1, 0, 0][i], 1e-12)), JSON.stringify(zr && zr.mrf.origin));
  ck('mm: gözenekli L SI (gövde boyu)', zp && near(zp.porous.L, 0.05, 1e-12), JSON.stringify(zp && zp.porous));
  ck('gözenekli e1 = dir, e3 ⟂ e1', zp && zp.porous.e1[0] === 1 && near(zp.porous.e3[0], 0, 1e-12) && near(Math.hypot(...zp.porous.e3), 1, 1e-12));
  ck('gözenekli varsayılanlar', zp && zp.porous.dp === 100 && zp.porous.U === 1 && zp.porous.model === 'inertial' && zp.porous.aniso === 1000 && zp.porous.rho === 1.2);
  const xs = [...zr.stl.matchAll(/vertex (\S+)/g)].map((q) => Number(q[1]));
  ck('mm: bölge STL SI', Math.max(...xs) <= 0.12 + 1e-9 && Math.min(...xs) >= 0.08 - 1e-9, `${Math.min(...xs)} ${Math.max(...xs)}`);
}

// --- ad çakışması
{
  const m = newModel('ad');
  newNode(m, 'box', { name: 'govde', params: { size: [1, 1, 1] }, split: true, regions: { xmin: 'inlet' } });
  const r = newNode(m, 'sphere', { name: 'inlet', params: { r: 0.2, n: 16 }, tf: { t: [3, 0, 0], r: [0, 0, 0], s: [1, 1, 1] } });
  setRole(m, r.id, { kind: 'refine' });
  const pk = buildPackage(m, new Evaluator(), { file: 'ad' });
  ck('ad çakışması: inlet_zone', pk.zones[0] && pk.zones[0].name === 'inlet_zone' && pk.zones[0].file === 'inlet_zone.stl', JSON.stringify(pk.zones.map((z) => z.name)));
  ck('refine level 2', pk.zones[0].level === 2 && !pk.zones[0].mrf && !pk.zones[0].porous);
}

// --- 2B
{
  const mk = (h) => {
    const m = newModel('2b');
    const b = newNode(m, 'box', { params: { size: [1, 0.5, 1] } });
    const ev = new Evaluator();
    addTunnel(m, [b.id], bounds(ev.solid(m, b.id)), { twoD: true, T: 0.02, up: 3, down: 6, side: 2 });
    const c = newNode(m, 'cylinder', { name: 'iz', params: { r: 0.2, h, n: 24 }, tf: { t: [2, 0, 0], r: [0, 0, 0], s: [1, 1, 1] } });
    setRole(m, c.id, { kind: 'refine' });
    return { m, ev, c };
  };
  const A = mk(1);
  ck('2B: bölge gövdesi isTwoD\'yi bozmaz', isTwoD(A.m));
  const pk = buildPackage(A.m, A.ev, { file: 'iki' });
  ck('2B paket: hata yok, twoD var', pk.errors.length === 0 && pk.twoD && near(pk.twoD.z1 - pk.twoD.z0, 0.02, 1e-12), JSON.stringify([pk.errors, pk.twoD]));
  const zs = [...pk.zones[0].stl.matchAll(/vertex \S+ \S+ (\S+)/g)].map((q) => Number(q[1]));
  ck('2B: bölge STL z aralığı = dilim', near(Math.min(...zs), pk.twoD.z0, 1e-9) && near(Math.max(...zs), pk.twoD.z1, 1e-9), `${Math.min(...zs)} ${Math.max(...zs)}`);
  const B = mk(0.01);
  const pb = buildPackage(B.m, B.ev, { file: 'iki' });
  ck('2B: kısa bölge gövdesi hata', pb.errors.some((e) => /dilimi boydan boya kesmiyor/.test(e) && /iz/.test(e)), JSON.stringify(pb.errors));
  const C = mk(1);
  setRole(C.m, C.c.id, { kind: 'mrf' });
  C.c.tf.r = [90, 0, 0];
  C.c.params.h = 0.3;
  C.c.params.r = 0.6;
  const pc = buildPackage(C.m, C.ev, { file: 'iki' });
  ck('2B: MRF ekseni z değil → hata', pc.errors.some((e) => /ekseni z olmalı/.test(e)), JSON.stringify(pc.errors));
}

// --- açık bölge gövdesi, kesişen bölge gövdeleri, bölmeli model
{
  const m = newModel('h');
  newNode(m, 'box', { params: { size: [1, 1, 1] } });
  const im = newNode(m, 'import', { name: 'acik', params: { path: 'constant/triSurface/acik.stl' } });
  setRole(m, im.id, { kind: 'refine' });
  const ev = new Evaluator();
  ev.setImport('constant/triSurface/acik.stl', { points: [[3, 0, 0], [4, 0, 0], [3, 1, 0], [3, 0, 1]], tris: [[0, 1, 2], [0, 2, 3]], regions: ['acik'], version: 1 });
  const pk = buildPackage(m, ev, { file: 'h' });
  ck('açık bölge gövdesi → hata', pk.errors.some((e) => /kapalı değil/.test(e) && /acik/.test(e)), JSON.stringify(pk.errors));
  const m2 = newModel('k');
  newNode(m2, 'box', { params: { size: [1, 1, 1] } });
  const a = newNode(m2, 'sphere', { name: 'ilk', params: { r: 0.5, n: 16 }, tf: { t: [3, 0, 0], r: [0, 0, 0], s: [1, 1, 1] } });
  const b = newNode(m2, 'sphere', { name: 'ikinci', params: { r: 0.5, n: 16 }, tf: { t: [3.5, 0, 0], r: [0, 0, 0], s: [1, 1, 1] } });
  setRole(m2, a.id, { kind: 'refine' });
  setRole(m2, b.id, { kind: 'refine', level: 3 });
  const p2 = buildPackage(m2, new Evaluator(), { file: 'k' });
  ck('kesişen bölge gövdeleri → uyarı', p2.errors.length === 0 && p2.warnings.some((w) => /ilk/.test(w) && /ikinci/.test(w)), JSON.stringify(p2.warnings));
  const m3 = newModel('b');
  const x = newNode(m3, 'box', { params: { size: [1, 1, 1] } });
  const y = newNode(m3, 'sphere', { params: { r: 0.2, n: 16 } });
  const z = newNode(m3, 'cylinder', { params: { r: 0.1, h: 3, n: 16 }, tf: { t: [5, 0, 0], r: [0, 0, 0], s: [1, 1, 1] } });
  z.role = { kind: 'refine', level: 2 };
  newNode(m3, 'partition', { children: [x.id, y.id] });
  const p3 = buildPackage(m3, new Evaluator(), { file: 'b' });
  ck('bölmeli modelde rol → hata', p3.errors.some((e) => /bölme olan modelde/i.test(e)), JSON.stringify(p3.errors));
}

// --- Adımlar şeridi
{
  const st = stepStates({ bodies: 1, closed: true, zones: 1, patches: ['inlet', 'outlet'], nTriangles: 10 });
  ck('adım metni: +1 bölge', st[0].text === '1 gövde · kapalı · +1 bölge', st[0].text);
  const st2 = stepStates({ bodies: 1, closed: true, zones: 2, twoD: true, patches: [], nTriangles: 10 });
  ck('2B adım metni', st2[0].text === '1 gövde · kapalı · 2B · +2 bölge', st2[0].text);
  const st3 = stepStates({ bodies: 1, closed: true, zones: 1, patches: [], nTriangles: 10, file: 'model', surfaces: ['model.stl', 'fan.stl', 'fan_2d.stl', 'eski.stl'], zoneFiles: ['fan.stl', 'fan_2d.stl'] });
  ck('others bölge dosyalarını içermez', JSON.stringify(st3[3].others) === JSON.stringify(['eski.stl']), JSON.stringify(st3[3].others));
}

console.log(fails ? `${fails} FAIL` : 'hepsi geçti');
process.exit(fails ? 1 : 0);
