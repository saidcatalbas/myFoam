// node tests/cad/test_workflow.mjs — CAD paneli kural mantığı: seçime uyan işlemler, yol şeridi durumları, model imzası,
// taslakta seçime uyan kısıt araçları
import { newModel, newNode, toPartition, byId, Evaluator } from '../../web/js/cad/model.js';
import { selectionActions, stepStates, modelSig } from '../../web/js/cad/workflow.js';
import { picksOf, applicableCons, consFromPicks } from '../../web/js/cad/constools.js';

let fails = 0, oks = 0;
const ck = (name, ok, info = '') => { console.log(`${ok ? 'ok  ' : 'FAIL'} ${name} ${info}`); if (!ok) fails++; else oks++; };
const eq = (a, b) => JSON.stringify(a) === JSON.stringify(b);
const same = (name, got, want) => ck(name, eq(got, want), eq(got, want) ? '' : `→ ${JSON.stringify(got)} (beklenen ${JSON.stringify(want)})`);

// ---------------------------------------------------------------------------------------------------------------
// taslakta seçime uyan kısıtlar
// ---------------------------------------------------------------------------------------------------------------
{
  const L1 = { id: 'e1', type: 'line', a: [0, 0], b: [1, 0] };
  const L2 = { id: 'e2', type: 'line', a: [0, 1], b: [1, 2] };
  const L3 = { id: 'e3', type: 'line', a: [0, 3], b: [1, 5] };
  const C1 = { id: 'e4', type: 'circle', c: [0, 0], r: 1 };
  const C2 = { id: 'e5', type: 'arc', c: [3, 0], r: 1, a0: 0, a1: 90 };
  const P1 = { id: 'e6', type: 'point', p: [0, 0] };
  const P2 = { id: 'e7', type: 'point', p: [1, 1] };
  const SP = { id: 'e8', type: 'spline', pts: [[0, 0], [1, 1], [2, 0]] };
  const ap = (...es) => applicableCons(picksOf(es));
  same('kısıt: tek çizgi', ap(L1), ['c_h', 'c_v']);
  same('kısıt: iki çizgi', ap(L1, L2), ['c_h', 'c_v', 'c_par', 'c_perp', 'c_eq']);
  same('kısıt: üç çizgi (dik yok)', ap(L1, L2, L3), ['c_h', 'c_v', 'c_par', 'c_eq']);
  const par = consFromPicks('c_par', picksOf([L1, L2, L3]));
  ck('kısıt: üç çizgide paralel ilk çizgiye bağlı iki kısıt', !!par && par.length === 2 && par.every((c) => c.type === 'parallel' && c.refs[0].e === 'e1'),
    JSON.stringify(par));
  same('kısıt: çizgi + daire', ap(L1, C1), ['c_tan']);
  same('kısıt: iki yay/daire', ap(C1, C2), ['c_tan', 'c_eq', 'c_conc']);
  same('kısıt: nokta + çizgi', ap(P1, L1), ['c_on', 'c_mid']);
  same('kısıt: iki nokta', ap(P1, P2), ['c_h', 'c_v', 'c_coin', 'c_fix']);
  same('kısıt: iki nokta + çizgi', ap(P1, P2, L1), ['c_sym']);
  same('kısıt: tek nokta', ap(P1), ['c_fix']);
  ck('kısıt: spline seçiminde öneri yok', picksOf([L1, SP]) === null);
  same('kısıt: boş seçim', applicableCons(picksOf([])), []);
  const h2 = consFromPicks('c_h', picksOf([L1, L2]));
  ck('kısıt: iki çizgiye yatay tek tek', !!h2 && h2.length === 2 && h2[1].refs[0].e === 'e2');
  const coin = consFromPicks('c_coin', picksOf([P1, P2]));
  ck('kısıt: çakışık nokta başvuruları', !!coin && eq(coin[0].refs, [{ e: 'e6', k: 'p' }, { e: 'e7', k: 'p' }]), JSON.stringify(coin));
}

// ---------------------------------------------------------------------------------------------------------------
// seçime uyan işlemler
// ---------------------------------------------------------------------------------------------------------------
{
  const m = newModel('t');
  const s1 = newNode(m, 'sketch', { params: { plane: { type: 'XY', offset: 0 }, ents: [] } });
  const s2 = newNode(m, 'sketch', { params: { plane: { type: 'XZ', offset: 0 }, ents: [] } });
  const s3 = newNode(m, 'sketch', { params: { plane: { type: 'YZ', offset: 0 }, ents: [] } });
  const a = newNode(m, 'box');
  const b = newNode(m, 'box');
  const c = newNode(m, 'cylinder');
  const d = newNode(m, 'sphere');
  const sub = newNode(m, 'boolean', { op: 'subtract', children: [c.id, d.id] });
  const act = (...ids) => selectionActions(m, ids);
  same('işlem: boş seçim', act(), []);
  same('işlem: bilinmeyen kimlik', act('yok'), []);
  same('işlem: tek taslak', act(s1.id), ['sk_extrude', 'sk_revolve', 'editSketch', 'delete']);
  same('işlem: iki taslak', act(s1.id, s2.id), ['sweep', 'loft', 'delete']);
  same('işlem: üç taslak', act(s1.id, s2.id, s3.id), ['loft', 'delete']);
  same('işlem: tek gövde', act(a.id), ['fillet', 'shell', 'mirror', 'pattern', 'align', 'tunnel', 'duplicate', 'delete']);
  same('işlem: üst düzey çıkarma', act(sub.id), ['fillet', 'shell', 'mirror', 'pattern', 'align', 'tunnel', 'partition', 'duplicate', 'delete']);
  same('işlem: iki üst düzey gövde', act(a.id, b.id), ['union', 'subtract', 'intersect', 'align', 'partition', 'tunnel', 'duplicate', 'delete']);
  same('işlem: farklı düzeyde iki gövde (boolean yok)', act(a.id, c.id), ['duplicate', 'delete']);
  same('işlem: aynı boolean içindeki iki gövde', act(c.id, d.id), ['union', 'subtract', 'intersect', 'align', 'duplicate', 'delete']);
  same('işlem: boolean içindeki tek gövde (akış alanı yok)', act(c.id), ['fillet', 'shell', 'mirror', 'pattern', 'align', 'duplicate', 'delete']);
  same('işlem: taslak + gövde', act(s1.id, a.id), ['duplicate', 'delete']);

  const m2 = newModel('p');
  const x = newNode(m2, 'box');
  const y = newNode(m2, 'cylinder');
  const z = newNode(m2, 'sphere');
  const bo = newNode(m2, 'boolean', { op: 'subtract', children: [x.id, y.id] });
  toPartition(m2, bo.id);
  same('işlem: yalnız bölme', selectionActions(m2, [bo.id]), ['delete']);
  same('işlem: bölme + gövde', selectionActions(m2, [bo.id, z.id]), ['partition', 'delete']);
  same('işlem: bölme içindeki gövde', selectionActions(m2, [x.id]), ['fillet', 'shell', 'mirror', 'pattern', 'align', 'duplicate', 'delete']);
  const sk2 = newNode(m2, 'sketch', { params: { plane: { type: 'XY', offset: 0 }, ents: [] } });
  same('işlem: bölme + taslak (kopya bölmeyi kopyalayamaz)', selectionActions(m2, [bo.id, sk2.id]), ['delete']);
  // görünür bir bölme varken başka bir çıkarma bölmeye çevrilemez (panel reddeder): önerilmez
  const q1 = newNode(m2, 'box'), q2 = newNode(m2, 'cylinder');
  const sub2 = newNode(m2, 'boolean', { op: 'subtract', children: [q1.id, q2.id] });
  same('işlem: görünür bölme varken çıkarma', selectionActions(m2, [sub2.id]), ['fillet', 'shell', 'mirror', 'pattern', 'align', 'tunnel', 'duplicate', 'delete']);
  byId(m2, bo.id).hidden = true;
  same('işlem: bölme gizliyken çıkarma bölmeye çevrilebilir', selectionActions(m2, [sub2.id]), ['fillet', 'shell', 'mirror', 'pattern', 'align', 'tunnel', 'partition', 'duplicate', 'delete']);
}

// ---------------------------------------------------------------------------------------------------------------
// model imzası
// ---------------------------------------------------------------------------------------------------------------
{
  // imza yalnız dışa aktarılan yüzeyi etkileyenlerden kurulur: görünür üst düzey gövdelerin anahtarları, adlar, birim
  const m = newModel('t');
  const a = newNode(m, 'box');
  const s = newNode(m, 'sketch', { params: { plane: { type: 'XY', offset: 0 }, ents: [] } });
  const g = newNode(m, 'sphere', { hidden: true });
  const ev = new Evaluator();
  const sg = (mm = m) => modelSig(mm, ev);
  const sig0 = sg();
  ck('imza: 8 haneli onaltılı', /^[0-9a-f]{8}$/.test(sig0), sig0);
  ck('imza: aynı model aynı imza', sg(JSON.parse(JSON.stringify(m))) === sig0);
  m.exported = { file: 'model', sig: sig0 };
  ck('imza: exported sayılmaz', sg() === sig0);
  m.exportFile = 'baska_ad';
  ck('imza: dosya adı sayılmaz (ilk gönderimden sonra geri al)', sg() === sig0);
  s.hidden = true;
  ck('imza: taslak görünürlüğü sayılmaz', sg() === sig0);
  s.name = 'yeni_ad';
  newNode(m, 'sketch', { params: { plane: { type: 'XZ', offset: 0 }, ents: [] } });
  ck('imza: kullanılmayan taslak eklemek / adlandırmak sayılmaz', sg() === sig0);
  g.params.r = 5;
  ck('imza: gizli gövdeyi düzenlemek sayılmaz', sg() === sig0);
  a.regions = { 'x min': 'inlet' };
  const sigN = sg();
  ck('imza: yüz adı değişince değişir', sigN !== sig0);
  a.name = 'blok';
  ck('imza: gövde adı (adsız yüzlerin yaması) değişince değişir', sg() !== sigN);
  const sigU = sg();
  m.unit = 'mm';
  ck('imza: birim değişince değişir', sg() !== sigU);
  delete m.unit;
  a.hidden = true;
  ck('imza: gövde gizlenince değişir', sg() !== sigU);
  delete a.hidden;
  a.params.size = [2, 1, 1];
  ck('imza: boyut değişince değişir', sg() !== sigU);
  const imp = newNode(m, 'import', { params: { path: 'constant/triSurface/x.stl' } });
  ev.setImport('constant/triSurface/x.stl', { points: [], tris: [], version: 1 });
  const sigI = sg();
  ev.setImport('constant/triSurface/x.stl', { points: [], tris: [], version: 2 });
  ck('imza: içe aktarılan dosya değişince değişir', sg() !== sigI, imp.id);
}

// ---------------------------------------------------------------------------------------------------------------
// yol şeridi durumları
// ---------------------------------------------------------------------------------------------------------------
{
  const st = (info) => Object.fromEntries(stepStates(info).map((x) => [x.id, x]));
  const base = { bodies: 1, closed: true, nOpen: 0, nNonManifold: 0, patches: ['kutu1'], multi: null, exported: null, sig: 'aaaa0000', surfaces: [] };
  const states = (o) => { const s = st(o); return ['geo', 'domain', 'names', 'mesh'].map((k) => s[k].state); };
  same('adım: dört adım sırayla', stepStates(base).map((x) => x.id), ['geo', 'domain', 'names', 'mesh']);
  same('adım: boş model', states({ ...base, bodies: 0, patches: [] }), ['todo', 'todo', 'todo', 'todo']);
  same('adım: adsız kapalı gövde', states(base), ['ok', 'opt', 'opt', 'todo']);
  same('adım: inlet + outlet', states({ ...base, patches: ['inlet', 'outlet', 'sides', 'arac'] }), ['ok', 'ok', 'ok', 'todo']);
  const two = st({ ...base, twoD: true });
  ck('adım: 2B model geometri metninde', two.geo.state === 'ok' && /· 2B$/.test(two.geo.text), two.geo.text);
  ck('adım: 3B model 2B yazmaz', !/2B/.test(st(base).geo.text));
  const open = st({ ...base, closed: false, nOpen: 4, nNonManifold: 1 });
  ck('adım: açık yüzey uyarısı', open.geo.state === 'warn' && /4/.test(open.geo.text) && /1/.test(open.geo.text), open.geo.text);
  const openReg = st({ ...base, closed: false, multi: { regions: 2, noIO: [], blockers: 0 } });
  ck('adım: açık bölge (kenar sayısı yok) Sonuç\'a yönlendirir', openReg.geo.state === 'warn' && /Sonuç/.test(openReg.geo.text), openReg.geo.text);
  same('adım: gönderimden sonra değişti', st({ ...base, exported: { file: 'model', sig: 'bbbb0000' }, surfaces: ['model.stl'] }).mesh.state, 'warn');
  same('adım: dosya triSurface\'te yok', st({ ...base, exported: { file: 'model', sig: 'aaaa0000' }, surfaces: ['baska.stl'] }).mesh.state, 'warn');
  const ok = st({ ...base, exported: { file: 'model', sig: 'aaaa0000' }, surfaces: ['model.stl', 'eski.stl', 'model.eMesh', 'zemin.obj'] });
  ck('adım: güncel gönderim', ok.mesh.state === 'ok' && /model\.stl/.test(ok.mesh.text), ok.mesh.text);
  same('adım: mesh\'e girecek başka yüzeyler', ok.mesh.others, ['eski.stl', 'zemin.obj']);
  const multi = st({ ...base, multi: { regions: 2, noIO: ['su'], blockers: 0 }, patches: ['duvar'] });
  ck('adım: çok bölge alan ok', multi.domain.state === 'ok' && /2/.test(multi.domain.text), multi.domain.text);
  same('adım: çok bölgede giriş/çıkışı adsız akışkan', multi.names.state, 'warn');
  same('adım: çok bölge engel', st({ ...base, multi: { regions: 2, noIO: [], blockers: 1 }, exported: { file: 'model', sig: 'aaaa0000' }, surfaces: ['model.stl'] }).mesh.state, 'warn');
  // kayıt yokken (1.11.0'da dışa aktarılmış model) panelin kendi dosyası "başka yüzey" sayılmaz
  const old = st({ ...base, file: 'model', surfaces: ['model.stl', 'eski.stl'] });
  same('adım: kayıtsız, kendi dosyası başka yüzey değil', old.mesh.others, ['eski.stl']);
  ck('adım: kayıtsız ama dosya var → güncelliği bilinmiyor', old.mesh.state === 'todo' && /model\.stl/.test(old.mesh.text), old.mesh.text);
  ck('adım: kayıt ve dosya yok → gönderilmedi', /gönderilmedi/.test(st({ ...base, file: 'model' }).mesh.text));
  // boş sonuç, hepsi gizli, çok bölgede bölge sayısı
  const empty = st({ ...base, nTriangles: 0, patches: [] });
  ck('adım: boş sonuç uyarı', empty.geo.state === 'warn' && /boş/.test(empty.geo.text), empty.geo.text);
  ck('adım: yama yokken metin tireyle başlamaz', !/^\s*—/.test(empty.names.text), empty.names.text);
  const hid = st({ ...base, bodies: 0, hiddenOnly: true });
  ck('adım: bütün gövdeler gizli', hid.geo.state === 'todo' && /gizli/.test(hid.geo.text), hid.geo.text);
  const mr = st({ ...base, bodies: 3, multi: { regions: 3, noIO: [], blockers: 0 } });
  ck('adım: çok bölgede bölge sayısı', /3 bölge/.test(mr.geo.text), mr.geo.text);
  // 2B kayıt uyuşmazlığı: başka gönderim 2B kaydını ezdiyse uyarı, eşleşiyorsa ok
  const stale2d = st({ ...base, twoD: true, twoDFile: 'baska.stl', exported: { file: 'model', sig: 'aaaa0000' }, surfaces: ['model.stl'] });
  ck('adım: 2B kayıt başka dosyaya ait → uyarı', stale2d.mesh.state === 'warn' && /2B kaydı/.test(stale2d.mesh.text), stale2d.mesh.text);
  const ok2d = st({ ...base, twoD: true, twoDFile: 'model.stl', exported: { file: 'model', sig: 'aaaa0000' }, surfaces: ['model.stl'] });
  ck('adım: 2B kayıt güncel → ok', ok2d.mesh.state === 'ok', ok2d.mesh.text);
}

console.log(`\n${oks} ok, ${fails} FAIL`);
if (fails) process.exit(1);
