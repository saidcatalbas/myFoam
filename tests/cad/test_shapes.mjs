// node tests/cad/test_shapes.mjs — hazır CFD şekilleri: NACA, düz boru, T-bağlantı, venturi/lüle, kanatçıklı soğutucu,
// düz bölümlü dirsek; kapalılık, hacim, yüz adları, geçersiz parametreler; 2B akış alanı (dilim, kapakların yeniden
// kurulması), 2B taslak çekme ve isTwoD
import { Evaluator, newModel, newNode, toMesh, namedMesh, prim, presetRegions, DEFAULTS, addTunnel, bounds, isTwoD, setTwoD, sliceDefault } from '../../web/js/cad/model.js';
import { newSketchParams, rectEnts, addEnt } from '../../web/js/cad/sketch.js';
import { nacaProfile, SHAPE_KINDS } from '../../web/js/cad/shapes.js';
import { area2, selfIntersects } from '../../web/js/cad/kernel.js';

let fails = 0;
const ck = (name, ok, info = '') => { console.log(`${ok ? 'ok  ' : 'FAIL'} ${name} ${info}`); if (!ok) fails++; };
const near = (a, b, rel) => Math.abs(a - b) <= rel * Math.abs(b);
const throws = (fn) => { try { fn(); return false; } catch { return true; } };

/** Tek düğümlü model → adlı ağ (yüzler presetRegions ile adlanır) */
function build(kind, params = {}, extra = {}) {
  const m = newModel('t');
  const p = { ...JSON.parse(JSON.stringify(DEFAULTS[kind] || {})), ...params };
  const n = newNode(m, kind, { params: p, regions: presetRegions(kind, p), ...extra });
  const ev = new Evaluator();
  const me = namedMesh(m, toMesh(ev.result(m)));
  return { m, n, me };
}
const closed = (me) => me.nOpen === 0 && me.nNonManifold === 0;
/** Bir bölgenin köşelerinin eksen aralığı [min, maks] */
function range(me, name, axis) {
  const r = me.regions.indexOf(name);
  let lo = Infinity, hi = -Infinity;
  for (let t = 0; t < me.tags.length; t++) {
    if (me.tags[t] !== r) continue;
    for (let c = 0; c < 3; c++) { const v = me.positions[3 * me.tris[3 * t + c] + axis]; lo = Math.min(lo, v); hi = Math.max(hi, v); }
  }
  return [lo, hi];
}
/** n-gon katsayısı: düzgün n-genin alanı = π r² k */
const kN = (n) => (n / (2 * Math.PI)) * Math.sin((2 * Math.PI) / n);
const ngon = (r, n) => Math.PI * r * r * kN(n);
const sameSet = (a, b) => a.length === b.length && a.every((x) => b.includes(x));

// --- 1. NACA ------------------------------------------------------------------------------------
{
  const pts = nacaProfile('0012', 60);
  const A = area2(pts);
  ck('naca 0012 alanı ≈ 0.6809·t', A > 0 && near(A, 0.6809 * 0.12, 0.02), `${A}`);
  ck('naca uçları tek nokta', pts.filter((q) => q[0] === 0 && q[1] === 0).length === 1 && pts.filter((q) => q[0] === 1 && Math.abs(q[1]) < 1e-12).length === 1);
  for (const code of ['0012', '2412', '4424']) ck(`naca ${code} kendini kesmiyor`, !selfIntersects(nacaProfile(code, 60)));
  const { me } = build('naca');
  ck('naca kapalı', closed(me), `open=${me.nOpen} nm=${me.nNonManifold}`);
  ck('naca hacmi = alan·span', near(me.volume, A * 0.5, 0.02), `${me.volume}`);
  ck('naca yüz adları', sameSet(me.regions, ['airfoil']), me.regions.join(','));
  const k = build('naca', { code: '4424' }).me;
  ck('naca 4424 kapalı', closed(k) && k.volume > 0, `open=${k.nOpen}`);
  const a20 = build('naca', { aoa: 20 }).me;
  ck('naca aoa 20 kapalı', closed(a20) && near(a20.volume, A * 0.5, 0.02));
  const a10 = build('naca', { aoa: 10 }).me;
  let iMin = 0, iMax = 0;
  for (let i = 0; i < a10.positions.length / 3; i++) {
    if (a10.positions[3 * i] < a10.positions[3 * iMin]) iMin = i;
    if (a10.positions[3 * i] > a10.positions[3 * iMax]) iMax = i;
  }
  ck('naca pozitif açı burnu kaldırır', a10.positions[3 * iMin + 1] > 0 && a10.positions[3 * iMax + 1] < 0,
    `burun y=${a10.positions[3 * iMin + 1]} firar y=${a10.positions[3 * iMax + 1]}`);
  const c2 = build('naca', { c: 2, span: 0.3 }).me;
  ck('naca veter ölçeği', near(c2.bounds[1][0] - c2.bounds[0][0], 2, 1e-6) && near(c2.bounds[1][2] - c2.bounds[0][2], 0.3, 1e-6));
  ck('naca geçersiz kod "12" hata', throws(() => prim('naca', { ...DEFAULTS.naca, code: '12' })));
  ck('naca geçersiz kod "0000" hata', throws(() => prim('naca', { ...DEFAULTS.naca, code: '0000' })));
  ck('naca kamber konumsuz "2012" hata', throws(() => prim('naca', { ...DEFAULTS.naca, code: '2012' })));
  ck('naca harfli kod hata', throws(() => prim('naca', { ...DEFAULTS.naca, code: 'ab12' })));
}

// --- 2. düz boru --------------------------------------------------------------------------------
{
  const { me, n } = build('pipe');
  ck('boru varsayılan adı', n.name === 'boruhacmi1', n.name);
  ck('boru kapalı', closed(me));
  ck('boru hacmi', near(me.volume, ngon(0.05, 48) * 1, 0.005), `${me.volume}`);
  ck('boru yüz adları', sameSet(me.regions, ['inlet', 'outlet', 'wall']), me.regions.join(','));
  const ri = range(me, 'inlet', 0), ro = range(me, 'outlet', 0);
  ck('boru girişi x=0, çıkışı x=L', Math.abs(ri[0]) < 1e-12 && Math.abs(ri[1]) < 1e-12 && Math.abs(ro[0] - 1) < 1e-12 && Math.abs(ro[1] - 1) < 1e-12);
  ck('boru geçersiz çap hata', throws(() => prim('pipe', { D: 0, L: 1, n: 48 })));
}

// --- 3. venturi / lüle --------------------------------------------------------------------------
{
  const p = DEFAULTS.venturi, n = p.n;
  const fr = (r1, r2, h) => (h / 3) * (ngon(r1, n) + ngon(r2, n) + Math.sqrt(ngon(r1, n) * ngon(r2, n)));
  const V = fr(p.D1 / 2, p.D1 / 2, p.L1) + fr(p.D1 / 2, p.d / 2, p.Lc) + fr(p.d / 2, p.d / 2, p.Lt) + fr(p.d / 2, p.D2 / 2, p.Ld) + fr(p.D2 / 2, p.D2 / 2, p.L2);
  const { me } = build('venturi');
  ck('venturi kapalı', closed(me));
  ck('venturi hacmi', near(me.volume, V, 0.01), `${me.volume} vs ${V}`);
  ck('venturi yüz adları', sameSet(me.regions, ['inlet', 'outlet', 'wall']));
  const L = p.L1 + p.Lc + p.Lt + p.Ld + p.L2;
  ck('venturi çıkışı x=L', Math.abs(range(me, 'outlet', 0)[0] - L) < 1e-9);
  const noz = build('venturi', { D2: p.d, Ld: 0 }).me;
  const Vn = fr(p.D1 / 2, p.D1 / 2, p.L1) + fr(p.D1 / 2, p.d / 2, p.Lc) + fr(p.d / 2, p.d / 2, p.Lt + p.L2);
  ck('lüle (D2=d, Ld=0) kapalı', closed(noz) && near(noz.volume, Vn, 0.01), `${noz.volume} vs ${Vn}`);
  const step = build('venturi', { Ld: 0 }).me;
  ck('ani genişleme (Ld=0) kapalı', closed(step) && step.volume > 0);
  ck('venturi boğaz > giriş hata', throws(() => prim('venturi', { ...p, d: 0.2 })));
}

// --- 4. kanatçıklı soğutucu ---------------------------------------------------------------------
{
  const p = DEFAULTS.heatsink;
  const V = p.W * p.Lx * p.tb + p.nf * p.tf * p.hf * p.Lx;
  const { me, n } = build('heatsink');
  ck('soğutucu varsayılan adı', n.name === 'sogutucu1', n.name);
  ck('soğutucu kapalı', closed(me), `open=${me.nOpen} nm=${me.nNonManifold}`);
  ck('soğutucu hacmi tam', near(me.volume, V, 1e-9), `${me.volume} vs ${V}`);
  ck('soğutucu yüz adları', sameSet(me.regions, ['base', 'heatsink']), me.regions.join(','));
  const zb = range(me, 'base', 2);
  ck('taban z=0', zb[0] === 0 && zb[1] === 0, zb.join(','));
  ck('soğutucu yüksekliği tb+hf', near(me.bounds[1][2], p.tb + p.hf, 1e-9));
  const one = build('heatsink', { nf: 1 }).me;
  ck('tek kanatçık kapalı', closed(one) && near(one.volume, p.W * p.Lx * p.tb + p.tf * p.hf * p.Lx, 1e-9));
  ck('kanatçıklar sığmıyor hata', throws(() => prim('heatsink', { ...p, nf: 50, tf: 0.002 })));
}

// --- 5. hazır yüz adları ------------------------------------------------------------------------
{
  ck('presetRegions naca', JSON.stringify(presetRegions('naca', DEFAULTS.naca)) === JSON.stringify({ surface: 'airfoil', tips: 'airfoil' }));
  for (const k of ['pipe', 'venturi', 'bend']) {
    ck(`presetRegions ${k}`, JSON.stringify(presetRegions(k, DEFAULTS[k])) === JSON.stringify({ inlet: 'inlet', outlet: 'outlet', wall: 'wall' }));
  }
  ck('presetRegions heatsink', JSON.stringify(presetRegions('heatsink', DEFAULTS.heatsink)) === JSON.stringify({ base: 'base', fins: 'heatsink' }));
  ck('presetRegions kutu boş', JSON.stringify(presetRegions('box', DEFAULTS.box)) === '{}');
  ck('SHAPE_KINDS', ['naca', 'pipe', 'venturi', 'heatsink'].every((k) => SHAPE_KINDS.includes(k)));
}

// --- 6. T-bağlantı ------------------------------------------------------------------------------
{
  const p = DEFAULTS.tee, n = p.n;
  const { me, n: node } = build('tee');
  ck('t varsayılan adı', node.name === 'tbaglanti1', node.name);
  ck('t kapalı', closed(me), `open=${me.nOpen} nm=${me.nNonManifold}`);
  const lo = ngon(p.D / 2, n) * p.L, hi = lo + ngon(p.d / 2, n) * p.Lb;
  ck('t hacmi ana boru ile toplam arasında', me.volume > lo && me.volume < hi, `${lo} < ${me.volume} < ${hi}`);
  ck('t yüz adları', sameSet(me.regions, ['inlet', 'outlet', 'inlet2', 'wall']), me.regions.join(','));
  const yb = range(me, 'inlet2', 1);
  ck('dal ucu y=Lb', Math.abs(yb[0] - p.Lb) < 1e-9 && Math.abs(yb[1] - p.Lb) < 1e-9, yb.join(','));
  const xb = range(me, 'inlet2', 0);
  ck('dal x=L/2 merkezli', Math.abs((xb[0] + xb[1]) / 2 - p.L / 2) < 1e-9);
  ck('presetRegions tee çıkış dalı', presetRegions('tee', { ...p, branch: 'outlet' }).branch === 'outlet2' && presetRegions('tee', p).branch === 'inlet2');
  const eq = build('tee', { d: p.D }).me;
  ck('t eşit çaplar (d = D) kapalı', closed(eq) && eq.volume > lo, `open=${eq.nOpen} nm=${eq.nNonManifold} V=${eq.volume}`);
  ck('t dal çapı > ana çap hata', throws(() => prim('tee', { ...p, d: 0.2 })));
  ck('t dal ana borudan çıkmıyor hata', throws(() => prim('tee', { ...p, Lb: 0.04 })));
}

// --- 7. düz bölümlü dirsek ----------------------------------------------------------------------
{
  const old = { R: 0.5, r: 0.1, angle: 90, n: 48, m: 24 };
  ck('dirsek Lin=Lout=0 eski geometri', JSON.stringify(prim('bend', { ...old, Lin: 0, Lout: 0 })) === JSON.stringify(prim('bend', old)));
  const p = DEFAULTS.bend;
  ck('dirsek varsayılanı boru çapında', p.r === 0.05 && p.R === 0.15 && p.Lin === 0.5 && p.Lout === 0.5);
  const { me } = build('bend');
  ck('dirsek + düz bölümler kapalı', closed(me), `open=${me.nOpen} nm=${me.nNonManifold}`);
  const V = ngon(p.r, p.n) * (p.R * Math.PI / 2 + p.Lin + p.Lout);
  ck('dirsek + düz bölümler hacmi', near(me.volume, V, 0.01), `${me.volume} vs ${V}`);
  const iy = range(me, 'inlet', 1), ix = range(me, 'inlet', 0);
  ck('dirsek girişi (R, −Lin, 0)', Math.abs(iy[0] + p.Lin) < 1e-9 && Math.abs(iy[1] + p.Lin) < 1e-9 && Math.abs((ix[0] + ix[1]) / 2 - p.R) < 1e-9, `${ix} ${iy}`);
  const ox = range(me, 'outlet', 0);
  ck('dirsek çıkışı x = −Lout (90°)', Math.abs(ox[0] + p.Lout) < 1e-9 && Math.abs(ox[1] + p.Lout) < 1e-9, `${ox}`);
  ck('dirsek yüz adları', sameSet(me.regions, ['inlet', 'outlet', 'wall']));
  ck('SHAPE_KINDS tee', SHAPE_KINDS.includes('tee'));
}

// --- 8. 2B akış alanı ve 2B taslak çekme --------------------------------------------------------
{
  const solidBB = (m, id) => { const ev = new Evaluator(); return bounds(ev.solid(m, id)); };
  // NACA 0012 (span 0.5) + 2B dış tünel, T 0.05, paylar veterin 10 / 20 / 10 katı
  const m = newModel('t');
  const nc = newNode(m, 'naca', { params: { ...DEFAULTS.naca }, regions: presetRegions('naca', DEFAULTS.naca) });
  const bb = solidBB(m, nc.id);
  const { tunnel, bool } = addTunnel(m, [nc.id], bb, { twoD: true, T: 0.05, up: 10, down: 20, side: 10 });
  const tb = solidBB(m, tunnel.id);
  ck('2B tünel işaretli', tunnel.twoD === true && isTwoD(m));
  ck('2B tünel y yarı yüksekliği ≥ 10c', tb[1][1] >= 10 && tb[0][1] <= -10, `${tb[0][1]}…${tb[1][1]}`);
  ck('2B tünel x payları veter katı', near(tb[0][0], -10, 1e-9) && near(tb[1][0], 21, 1e-9), `${tb[0][0]}…${tb[1][0]}`);
  ck('2B tünel z dilimi', near(tb[0][2], -0.025, 1e-9) && near(tb[1][2], 0.025, 1e-9), `${tb[0][2]}…${tb[1][2]}`);
  const me = namedMesh(m, toMesh(new Evaluator().result(m)));
  ck('2B akış alanı kapalı', closed(me), `open=${me.nOpen} nm=${me.nNonManifold}`);
  ck('2B akış alanı yüz adları', sameSet(me.regions, ['inlet', 'outlet', 'sides', 'back', 'front', 'airfoil']), me.regions.join(','));
  ck('2B bool adı', /^akis_alani_/.test(bool.name));
  // zemin: alt yüzü düz olmayan gövde (kanat, silindir) zemine yalnız bir çizgide değer, yüzey kapanmaz →
  // aralıksız hata; zemin aralığıyla (gövde boyu katı) zemin gövdenin altından o kadar aşağıda, yüzey kapalı
  const m2 = newModel('t');
  const n2 = newNode(m2, 'naca', { params: { ...DEFAULTS.naca }, regions: presetRegions('naca', DEFAULTS.naca) });
  const p2 = new Evaluator().solid(m2, n2.id);
  const bb2 = bounds(p2);
  ck('2B zemin eğri alt yüze değemez (aralık yok) hata', throws(() => addTunnel(m2, [n2.id], bb2, { twoD: true, T: 0.05, ground: true, polys: p2 })));
  const t2 = addTunnel(m2, [n2.id], bb2, { twoD: true, T: 0.05, ground: true, gap: 0.1, polys: p2 }).tunnel;
  ck('2B zemin aralığı: ymin = gövde altı − 0,1·veter', near(solidBB(m2, t2.id)[0][1], bb2[0][1] - 0.1, 1e-9) && t2.regions.ymin === 'ground',
    `${solidBB(m2, t2.id)[0][1]}`);
  const me2 = namedMesh(m2, toMesh(new Evaluator().result(m2)));
  ck('2B zemin aralıklı NACA kapalı', closed(me2) && me2.regions.includes('ground'), `open=${me2.nOpen} nm=${me2.nNonManifold}`);
  // düz tabanlı gövde zemine oturur (aralık gerekmez): ymin = gövde altı, yüzey kapalı
  const m2b = newModel('t');
  const n2b = newNode(m2b, 'box', { params: { size: [1, 0.2, 0.2] } });
  const p2b = new Evaluator().solid(m2b, n2b.id);
  const bb2b = bounds(p2b);
  const t2b = addTunnel(m2b, [n2b.id], bb2b, { twoD: true, T: 0.05, ground: true, polys: p2b }).tunnel;
  const me2b = namedMesh(m2b, toMesh(new Evaluator().result(m2b)));
  ck('2B zemin düz tabana oturur, kapalı', near(solidBB(m2b, t2b.id)[0][1], bb2b[0][1], 1e-9) && closed(me2b), `open=${me2b.nOpen} nm=${me2b.nNonManifold}`);
  // iki gövde: biri düz tabanlı, öbürü eğri ve aynı yükseklikte → eğri olan zemine çizgide değer: hata
  const m2c = newModel('t');
  const b2c = newNode(m2c, 'box', { params: { size: [1, 0.2, 0.2] } });
  const c2c = newNode(m2c, 'cylinder', { params: { r: 0.1, h: 0.2, n: 7 } });
  c2c.tf = { t: [3, -0.1 - bounds(new Evaluator().solid(m2c, c2c.id))[0][1], 0], r: [0, 0, 0], s: [1, 1, 1] };
  const p2c = [...new Evaluator().solid(m2c, b2c.id), ...new Evaluator().solid(m2c, c2c.id)];
  const bb2c = bounds(p2c);
  ck('2B zemin: eğri ikinci gövde aynı tabanda hata', Math.abs(bounds(new Evaluator().solid(m2c, c2c.id))[0][1] - bb2c[0][1]) < 1e-9
    && throws(() => addTunnel(m2c, [b2c.id, c2c.id], bb2c, { twoD: true, T: 0.05, ground: true, polys: p2c })));
  const m3 = newModel('t');
  const n3 = newNode(m3, 'naca', { params: { ...DEFAULTS.naca } });
  const bb3 = solidBB(m3, n3.id);
  const t3 = addTunnel(m3, [n3.id], bb3, { twoD: true, T: 0.05, symmetry: true }).tunnel;
  ck('2B simetri ymin = gövde ortası', near(solidBB(m3, t3.id)[0][1], (bb3[0][1] + bb3[1][1]) / 2, 1e-9) && t3.regions.ymin === 'symmetry');
  // varsayılan dilim kalınlığı: 2 anlamlı basamağa aşağı yuvarlanır, gövde yüksekliğinin yarısını hiç aşmaz
  ck('varsayılan dilim kalınlığı sınırı aşmaz', [[10, 0.25], [1, 0.25], [100, 0.0333], [0.3, 7], [1, 1]].every(([l, hz]) => {
    const t = sliceDefault(l, hz);
    return t > 0 && t <= hz / 2 && t <= 0.05 * l + 1e-15 && t >= 0.9 * Math.min(0.05 * l, hz / 2);
  }), `${sliceDefault(10, 0.25)}`);
  ck('2B zemin + simetri hata', throws(() => addTunnel(newModel('t'), [n3.id], bb3, { twoD: true, T: 0.05, ground: true, symmetry: true })));
  const m4 = newModel('t');
  const n4 = newNode(m4, 'naca', { params: { ...DEFAULTS.naca, span: 0.05 } });
  ck('2B gövde dilimden kısa hata', throws(() => addTunnel(m4, [n4.id], solidBB(m4, n4.id), { twoD: true, T: 0.05 })));
  // 2B iç akış: y yüzleri walls
  const m5 = newModel('t');
  const n5 = newNode(m5, 'box', { params: { size: [1, 0.2, 0.2] } });
  const t5 = addTunnel(m5, [n5.id], solidBB(m5, n5.id), { twoD: true, T: 0.05, mode: 'internal', offset: 0.1 }).tunnel;
  ck('2B iç akış yüzleri', t5.regions.ymin === 'walls' && t5.regions.zmin === 'back' && t5.regions.zmax === 'front' && t5.regions.xmin === 'inlet');
  // 3B dış akış: ince gövdede yan/üst/alt paylar en az L/4 ile
  const m6 = newModel('t');
  const n6 = newNode(m6, 'box', { params: { size: [1, 0.02, 0.02] } });
  const t6 = addTunnel(m6, [n6.id], solidBB(m6, n6.id), { side: 2, top: 2, bottom: 2 }).tunnel;
  const b6 = solidBB(m6, t6.id);
  ck('3B ince gövde yan payı 2·L/4', near(b6[1][1], 0.01 + 0.5, 1e-9) && near(b6[1][2], 0.01 + 0.5, 1e-9), `${b6[1][1]} ${b6[1][2]}`);
  ck('3B tünel 2B değil', !t6.twoD && !isTwoD(m6));
  // isTwoD: gizlenince ya da bölme eklenince false
  tunnel.hidden = false; bool.hidden = true;
  ck('isTwoD gizli akış alanında false', !isTwoD(m));
  bool.hidden = false;
  const extra = newNode(m, 'box', { params: { size: [0.1, 0.1, 0.1] } });
  ck('isTwoD 3B gövde de görünürken false', !isTwoD(m));
  extra.hidden = true;
  ck('isTwoD yeniden true', isTwoD(m));
  newNode(m, 'partition', { children: [] });
  ck('isTwoD bölme varken false', !isTwoD(m));
}
{
  // XY taslak + 2B çekme: simetrik T, kapaklar back (z<0) / front
  const m = newModel('t');
  const p = newSketchParams({ type: 'XY', offset: 0 });
  rectEnts([0, 0], [2, 1]).forEach((e) => addEnt(p, e));
  const s = newNode(m, 'sketch', { params: p });
  const f = newNode(m, 'sk_extrude', { params: { ...DEFAULTS.sk_extrude, sketch: s.id } });
  setTwoD(m, f.id, true, 0.04);
  ck('setTwoD parametreleri', f.params.twoD === true && f.params.dir === 'sym' && f.params.d === 0.04);
  const me = namedMesh(m, toMesh(new Evaluator().result(m)));
  ck('2B çekme kapalı', closed(me));
  ck('2B çekme z aralığı', near(me.bounds[0][2], -0.02, 1e-9) && near(me.bounds[1][2], 0.02, 1e-9));
  ck('2B çekme kapak adları', near(range(me, 'back', 2)[1], -0.02, 1e-9) && near(range(me, 'front', 2)[0], 0.02, 1e-9), me.regions.join(','));
  ck('isTwoD taslak çekmede', isTwoD(m));
  setTwoD(m, f.id, false);
  ck('setTwoD kapatınca adlar silinir', !f.params.twoD && !f.regions.back && f.regions.top === undefined && f.regions.bottom === undefined && !isTwoD(m));
  const m2 = newModel('t');
  const p2 = newSketchParams({ type: 'XZ', offset: 0 });
  rectEnts([0, 0], [2, 1]).forEach((e) => addEnt(p2, e));
  const s2 = newNode(m2, 'sketch', { params: p2 });
  const f2 = newNode(m2, 'sk_extrude', { params: { ...DEFAULTS.sk_extrude, sketch: s2.id } });
  ck('XZ taslakta setTwoD hata', throws(() => setTwoD(m2, f2.id, true, 0.04)));
}
{
  // 2B kapaklar yeniden kurulur: hacim = (alan alanı − profil alanı) · T; kamberli, açılı profilde de kapalı
  const A = area2(nacaProfile('0012', 60));
  for (const [np, label] of [[{}, '0012'], [{ code: '4412', aoa: 15 }, '4412 aoa 15'], [{ code: '0012', n: 200 }, '0012 n 200']]) {
    const m = newModel('t');
    const nc = newNode(m, 'naca', { params: { ...DEFAULTS.naca, ...np }, regions: presetRegions('naca', DEFAULTS.naca) });
    const bb = bounds(new Evaluator().solid(m, nc.id));
    const { tunnel } = addTunnel(m, [nc.id], bb, { twoD: true, T: 0.05, up: 10, down: 20, side: 10 });
    const me = namedMesh(m, toMesh(new Evaluator().result(m)));
    const tb = bounds(new Evaluator().solid(m, tunnel.id));
    const Vt = (tb[1][0] - tb[0][0]) * (tb[1][1] - tb[0][1]) * 0.05;
    const Va = (np.code === '4412' ? area2(nacaProfile('4412', 60)) : A) * 0.05;
    ck(`2B ${label} kapalı`, closed(me), `open=${me.nOpen} nm=${me.nNonManifold}`);
    ck(`2B ${label} hacim`, near(me.volume, Vt - Va, 1e-6), `${me.volume} vs ${Vt - Va}`);
  }
  // 2B taslak kanal (back / front kapaklı) − içinden geçen profil
  const m = newModel('t');
  const p = newSketchParams({ type: 'XY', offset: 0 });
  rectEnts([-1, -0.5], [3, 0.5]).forEach((e) => addEnt(p, e));
  const s = newNode(m, 'sketch', { params: p });
  const ch = newNode(m, 'sk_extrude', { params: { ...DEFAULTS.sk_extrude, sketch: s.id } });
  setTwoD(m, ch.id, true, 0.04);
  const nc = newNode(m, 'naca', { params: { ...DEFAULTS.naca }, regions: presetRegions('naca', DEFAULTS.naca) });
  newNode(m, 'boolean', { op: 'subtract', children: [ch.id, nc.id] });
  const me = namedMesh(m, toMesh(new Evaluator().result(m)));
  ck('2B kanal − profil kapalı', closed(me), `open=${me.nOpen} nm=${me.nNonManifold}`);
  ck('2B kanal − profil hacmi', near(me.volume, (4 * 1 - A) * 0.04, 1e-6), `${me.volume}`);
  ck('2B kanal − profil yüz adları', ['back', 'front', 'airfoil'].every((r) => me.regions.includes(r)), me.regions.join(','));
  ck('isTwoD kanal − profil', isTwoD(m));
}

// --- 9. 1.13.0 yeni CFD şekilleri ve iyileştirmeler ----------------------------------------------
{
  // NACA sonlu firar kenarı kalınlığı (te)
  const ptsSharp = nacaProfile('0012', 60, 0);
  const ptsBlunt = nacaProfile('0012', 60, 0.5);
  ck('naca sonlu firar kenarı daha fazla nokta ve kendini kesmiyor', ptsBlunt.length > ptsSharp.length && !selfIntersects(ptsBlunt));
  const tePts = ptsBlunt.filter((q) => Math.abs(q[0] - 1) < 1e-9);
  const teGap = Math.max(...tePts.map((q) => q[1])) - Math.min(...tePts.map((q) => q[1]));
  ck('naca sonlu firar kenarı kalınlığı ≈ 0.005·c', near(teGap, 0.005, 0.05), `${teGap}`);
  const mb = build('naca', { code: '2412', te: 0.4 }).me;
  const ms = build('naca', { code: '2412', te: 0 }).me;
  ck('naca sonlu firar kenarı kapalı ve hacim > keskin', closed(mb) && mb.volume > ms.volume, `${mb.volume} vs ${ms.volume}`);

  // venturi sıfır kalınlıklı flanş reddi
  ck('venturi L1=0 Lc=0 D1≠d hata', throws(() => prim('venturi', { ...DEFAULTS.venturi, L1: 0, Lc: 0, D1: 0.1, d: 0.05 })));
  ck('venturi Ld=0 L2=0 D2≠d hata', throws(() => prim('venturi', { ...DEFAULTS.venturi, Ld: 0, L2: 0, D2: 0.1, d: 0.05 })));

  // bend angle >= 360 reddi
  ck('bend angle=360 hata', throws(() => prim('bend', { R: 0.2, r: 0.05, angle: 360, n: 24, m: 24 })));

  // eğik Y-bağlantı (tee angle + pos)
  const y45 = build('tee', { angle: 45, pos: 0.35 }).me;
  const y135 = build('tee', { angle: 135, pos: 0.65 }).me;
  ck('tee Y-bağlantı 45° kapalı', closed(y45) && sameSet(y45.regions, ['inlet', 'outlet', 'inlet2', 'wall']), `open=${y45.nOpen}`);
  ck('tee Y-bağlantı 135° kapalı', closed(y135) && y135.volume > 0, `open=${y135.nOpen}`);
  ck('tee geçersiz açı hata', throws(() => prim('tee', { ...DEFAULTS.tee, angle: 10 })));

  // kanal geçişi / difüzör (transition): daire→dikdörtgen, dikdörtgen→dikdörtgen, daire→daire, eksantrik
  const tCR = build('transition', { inShape: 'circle', D1: 0.1, outShape: 'rect', W2: 0.14, H2: 0.08, L: 0.25, Lin: 0.05, Lout: 0.05 }).me;
  ck('transition daire→dikdörtgen kapalı', closed(tCR) && sameSet(tCR.regions, ['inlet', 'outlet', 'wall']), `open=${tCR.nOpen} reg=${tCR.regions}`);
  const tRR = build('transition', { inShape: 'rect', W1: 0.1, H1: 0.1, outShape: 'rect', W2: 0.2, H2: 0.2, L: 0.3, Lin: 0, Lout: 0 }).me;
  const Vrr = (0.3 / 3) * (0.01 + 0.04 + 0.02);
  ck('transition dikdörtgen→dikdörtgen hacim kesin', closed(tRR) && near(tRR.volume, Vrr, 1e-4), `${tRR.volume} vs ${Vrr}`);
  const tEcc = build('transition', { inShape: 'circle', D1: 0.1, outShape: 'circle', D2: 0.16, L: 0.2, dy: 0.04, dz: -0.02 }).me;
  ck('transition eksantrik daire→daire kapalı', closed(tEcc) && tEcc.volume > 0);

  // manifold (kollektör): kapaklı ve açık çıkışlı
  const mf1 = build('manifold', { D: 0.08, L: 0.6, nb: 4, d: 0.03, Lb: 0.1, endCap: true }).me;
  ck('manifold kapaklı kapalı ve yüz adları', closed(mf1) && sameSet(mf1.regions, ['inlet', 'wall', 'outlets']), mf1.regions.join(','));
  const mf2 = build('manifold', { D: 0.08, L: 0.6, nb: 3, d: 0.03, Lb: 0.1, endCap: false }).me;
  ck('manifold açık çıkışlı kapalı ve yüz adları', closed(mf2) && sameSet(mf2.regions, ['inlet', 'outlet', 'wall', 'outlets']), mf2.regions.join(','));

  // sarmal boru (coil)
  const cp = { Rc: 0.08, D: 0.02, pitch: 0.04, turns: 2, Lin: 0.05, Lout: 0.05, n: 20, nt: 24 };
  const mc = build('coil', cp).me;
  const Lhel = cp.turns * Math.hypot(2 * Math.PI * cp.Rc, cp.pitch) + cp.Lin + cp.Lout;
  const Vc = ngon(cp.D / 2, cp.n) * Lhel;
  ck('coil kapalı', closed(mc) && sameSet(mc.regions, ['inlet', 'outlet', 'wall']), `open=${mc.nOpen} nm=${mc.nNonManifold}`);
  ck('coil hacmi ≈ kesit·boy', near(mc.volume, Vc, 0.03), `${mc.volume} vs ${Vc}`);

  // 3B zemin aralığı (gap) ve teğet temas notu
  const mg = newModel('g3');
  const sp = newNode(mg, 'sphere', { params: { r: 0.5, n: 24 } });
  const evg = new Evaluator();
  const bbg = bounds(evg.solid(mg, sp.id));
  const { tunnel: tg, bool: bg } = addTunnel(mg, [sp.id], bbg, { ground: true, gap: 0.2 });
  ck('3B zemin gap: zmin = gövde altı − gap·L', near(bounds(evg.solid(mg, tg.id))[0][2], bbg[0][2] - 0.2, 1e-9));
  tg.follow.gap = 0;
  evg.solid(mg, bg.id);
  ck('3B zeminde eğri gövde gap=0 → teğet uyarısı notu', /teğet/.test(evg.notes.get(bg.id) || ''), evg.notes.get(bg.id));
}

console.log(fails ? `\n${fails} FAIL` : '\nhepsi geçti');
process.exit(fails ? 1 : 0);
