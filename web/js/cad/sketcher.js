// myFoam CAD taslak düzenleyicisi: tam ekran 2B çizim alanı (ızgara, yakınlaştırma/kaydırma, yakalama, sürükleme,
// kutu seçimi, geri al/yinele, sayısal özellik düzenleme) ve araçlar: çizgi, yay (3 nokta / merkezden), daire,
// dikdörtgen (2 köşe / merkezden), düzgün çokgen, eğri (spline), nokta, köşe yuvarlama, pah, kırpma, ayna, ofset,
// taşı/kopyala, döndür; nokta listesi ve DXF içe aktarma; geometrik kısıtlar ve ölçüler. Kısıtsız taslakta geometri
// doğrudan düzenlenir, çakışık uçlar birlikte taşınır; kısıtlı taslakta her sürükleme ve düzenlemeden sonra
// constraints.js çözücüsü çalışır. Geometri işlemleri sketch.js'te, çözücü constraints.js'te, ölçü ve simge yerleşimi
// consdraw.js'tedir (DOM'suz, test edilir); burada yalnızca etkileşim var.
import { h, btn, icon, iconBtn, toast, modal, confirmDialog, select, toggle, clear, fmt, row } from '../ui.js';
import * as SK from './sketch.js';
import * as KC from './constraints.js';
import { parseExpr, refsOf, evalExpr } from './params.js';
import { dimGeometry, dimAnchor, glyphAnchors, inferDistType } from './consdraw.js';
import { CONS_TOOLS, patMatch, consOf, picksOf, consFromPicks, applicableCons } from './constools.js';
import { parsePoints } from './model.js';
import { t as tx } from '../i18n.js';

const RAD = Math.PI / 180;
const clone = (o) => JSON.parse(JSON.stringify(o));
const mid = (a, b) => [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2];

const TOOLS = [
  { id: 'select', icon: 'cursor', title: 'Seç ve sürükle (Esc)' },
  { head: 'Çizim' },
  { id: 'line', icon: 'skLine', title: 'Çizgi (L)', key: 'l' },
  { id: 'arc3', icon: 'skArc', title: 'Yay: başlangıç, bitiş, ara nokta (A)', key: 'a' },
  { id: 'arcc', icon: 'skArcC', title: 'Yay: merkez, başlangıç, bitiş' },
  { id: 'circle', icon: 'skCircle', title: 'Daire (C)', key: 'c' },
  { id: 'rect', icon: 'skRect', title: 'Dikdörtgen: iki köşe (R)', key: 'r' },
  { id: 'rectc', icon: 'skRectC', title: 'Dikdörtgen: merkez ve köşe' },
  { id: 'polygon', icon: 'skPoly', title: 'Düzgün çokgen (P)', key: 'p' },
  { id: 'slot', icon: 'skSlot', title: 'Yuva / oluk: iki merkez ve yarıçap' },
  { id: 'ellipse', icon: 'skEllipse', title: 'Elips: merkez, ana eksen ve yan yarıçap' },
  { id: 'spline', icon: 'skSpline', title: 'Eğri (spline): noktalardan geçer (S)', key: 's' },
  { id: 'point', icon: 'skPoint', title: 'Nokta' },
  { head: 'Düzenle' },
  { id: 'fillet', icon: 'skFillet', title: 'Köşe yuvarlama (F)', key: 'f' },
  { id: 'chamfer', icon: 'skChamfer', title: 'Pah' },
  { id: 'trim', icon: 'scissors', title: 'Kırp (T)', key: 't' },
  { id: 'mirror', icon: 'skMirror', title: 'Ayna (M)', key: 'm' },
  { id: 'offset', icon: 'skOffset', title: 'Kapalı döngü ofseti (O)', key: 'o' },
  { id: 'move', icon: 'move', title: 'Taşı / kopyala' },
  { id: 'rotate', icon: 'skRotate', title: 'Döndür' },
  { head: 'Kısıt' },
  { id: 'dim', icon: 'skDim', title: 'Ölçü (D)', key: 'd' },
  { id: 'c_h', icon: 'skCH', title: 'Yatay kısıt (H)', key: 'h' },
  { id: 'c_v', icon: 'skCV', title: 'Dikey kısıt (V)', key: 'v' },
  { id: 'c_coin', icon: 'skCCoin', title: 'Çakışık' },
  { id: 'c_on', icon: 'skCOn', title: 'Eğri üzerinde' },
  { id: 'c_par', icon: 'skCPar', title: 'Paralel' },
  { id: 'c_perp', icon: 'skCPerp', title: 'Dik' },
  { id: 'c_tan', icon: 'skCTan', title: 'Teğet' },
  { id: 'c_eq', icon: 'skCEq', title: 'Eşit uzunluk / yarıçap (E)', key: 'e' },
  { id: 'c_conc', icon: 'skCConc', title: 'Eşmerkezli' },
  { id: 'c_mid', icon: 'skCMid', title: 'Orta nokta' },
  { id: 'c_sym', icon: 'skCSym', title: 'Simetrik' },
  { id: 'c_fix', icon: 'skCFix', title: 'Sabitle' },
];

// kısıt araçlarının tablosu ve seçime uygunluk kuralları constools.js'tedir (DOM'suz, test edilir)
const sameRef = (a, b) => JSON.stringify(a) === JSON.stringify(b);

const HINTS = {
  select: 'Tıkla: seç (Shift: ekle/çıkar) · sürükle: taşı (bağlı uçlar izler) · uç noktayı sürükle: köşeyi taşı · boşlukta sürükle: kutu seçimi (soldan sağa: tamamen içindekiler, sağdan sola: değenler) · çift tık: bağlı zinciri seç',
  line0: 'Çizgi: başlangıç noktasına tıklayın (ya da aşağıya koordinat yazın)',
  line1: 'Çizgi: sonraki nokta (zincir sürer). Başlangıca tıklamak döngüyü kapatır; sağ tık ya da Esc bitirir. Tek sayı = bu uzunlukta, fare yönünde',
  arc30: 'Yay: başlangıç noktası',
  arc31: 'Yay: bitiş noktası',
  arc32: 'Yay: yayın geçtiği bir nokta',
  arcc0: 'Yay: merkez',
  arcc1: 'Yay: başlangıç noktası (yarıçapı belirler; tek sayı = yarıçap)',
  arcc2: 'Yay: bitiş noktası. Fareyi yayın gitmesini istediğiniz yönde döndürün',
  circle0: 'Daire: merkez',
  circle1: 'Daire: çevre üzerinde bir nokta (tek sayı = yarıçap)',
  rect0: 'Dikdörtgen: ilk köşe',
  rect1: 'Dikdörtgen: karşı köşe (@dx dy ile boyut yazılabilir)',
  rectc0: 'Dikdörtgen: merkez',
  rectc1: 'Dikdörtgen: bir köşe',
  polygon0: 'Çokgen: merkez',
  polygon1: 'Çokgen: bir köşe (kenar sayısı sağdaki seçeneklerde; tek sayı = çevrel yarıçap)',
  slot0: 'Yuva / oluk: ilk yay merkezi',
  slot1: 'Yuva / oluk: ikinci yay merkezi (tek sayı = merkezler arası uzaklık)',
  slot2: 'Yuva / oluk: yarıçap için bir nokta (tek sayı = yarıçap)',
  ellipse0: 'Elips: merkez',
  ellipse1: 'Elips: büyük eksen ucu (tek sayı = birinci yarı eksen)',
  ellipse2: 'Elips: küçük eksen genişliği için bir nokta (tek sayı = ikinci yarı eksen)',
  spline0: 'Eğri: ilk nokta',
  spline1: 'Eğri: sonraki noktalar. Çift tık, Enter ya da sağ tık bitirir; ilk noktaya tıklamak eğriyi kapatır',
  point0: 'Nokta: konuma tıklayın',
  fillet0: 'Köşe yuvarlama: iki çizgi/yayın buluştuğu köşeye tıklayın (yarıçap sağda)',
  chamfer0: 'Pah: iki çizgi/yayın buluştuğu köşeye tıklayın (mesafe sağda)',
  trim0: 'Kırp: silinecek parçaya tıklayın (parça, varlığın diğer varlıklarla en yakın kesişimleri arasıdır)',
  mirror0: 'Ayna: aynalanacak varlıkları seçin, sonra ayna ekseni olacak çizgiye tıklayın (Shift+tık: seçime ekle/çıkar)',
  offset0: 'Ofset: kapalı bir döngünün herhangi bir kenarına tıklayın (mesafe sağda: + dışa, − içe)',
  move0: 'Taşı: taşınacak varlıkları seçin, sonra taban noktasına tıklayın (Shift+tık: seçime ekle/çıkar)',
  move1: 'Taşı: hedef noktaya tıklayın (@dx dy yazılabilir)',
  rotate0: 'Döndür: varlıkları seçin, sonra dönme merkezine tıklayın',
  rotate1: 'Döndür: referans noktası',
  rotate2: 'Döndür: hedef açı (referans noktasının gideceği yer)',
  selectc: 'Tıkla: seç · sürükle: taşı (kısıtlar korunur) · kısıt simgesi / ölçü yazısı: tıkla seç, Delete sil · ölçü yazısını sürükle: yerini değiştir · çift tık: ölçü değerini değiştir',
  dim0: 'Ölçü: çizgi (uzunluk), daire (çap), yay (yarıçap), iki nokta (uzaklık), nokta ile çizgi (uzaklık) ya da iki çizgi (açı) seçin',
  dim1: 'Ölçü: ikinci nokta / çizgiyi seçin ya da yazıyı yerleştirmek için boş bir yere tıklayın',
  dim2: 'Ölçü: yazıyı boş bir yere yerleştirin (fare iki noktanın yanındaysa dikey, üstündeyse yatay, çaprazdaysa hizalı ölçü)',
  c_h0: 'Yatay: bir çizgi ya da iki nokta seçin',
  c_v0: 'Dikey: bir çizgi ya da iki nokta seçin',
  c_coin0: 'Çakışık: iki nokta seçin (uç, merkez, nokta ya da orijin)',
  c_on0: 'Eğri üzerinde: bir nokta ve bir çizgi, yay, daire ya da eksen seçin',
  c_par0: 'Paralel: iki çizgi seçin (x/y eksenleri de seçilebilir)',
  c_perp0: 'Dik: iki çizgi seçin (x/y eksenleri de seçilebilir)',
  c_tan0: 'Teğet: bir yay/daire ile bir çizgi ya da iki yay/daire seçin',
  c_eq0: 'Eşit: iki çizgi (uzunluk) ya da iki yay/daire (yarıçap) seçin',
  c_conc0: 'Eşmerkezli: iki yay/daire seçin',
  c_mid0: 'Orta nokta: bir nokta ve bir çizgi seçin',
  c_sym0: 'Simetrik: iki nokta ve simetri ekseni olacak çizgiyi seçin',
  c_fix0: 'Sabitle: yerinde sabitlenecek noktayı seçin (uç, merkez ya da nokta)',
};

const REASON = {
  redundant: 'Bu kısıt yeni bir şey söylemiyor (taslak zaten böyle); eklenmedi',
  conflict: 'Bu kısıt taslaktaki başka kısıtlarla çelişiyor; eklenmedi',
  invalid: 'Bu seçime bu kısıt uygulanamaz',
};

const SNAP_LABEL = { end: 'uç nokta', mid: 'orta nokta', centre: 'merkez', quad: 'çeyrek nokta', int: 'kesişim', grid: 'ızgara', h: 'yatay', v: 'dikey' };
const TYPE_LABEL = { line: 'Çizgi', arc: 'Yay', circle: 'Daire', spline: 'Eğri (spline)', point: 'Nokta' };
const DRAW_TOOLS = ['line', 'arc3', 'arcc', 'circle', 'rect', 'rectc', 'polygon', 'slot', 'ellipse', 'spline', 'point'];
const SEL_TOOLS = ['mirror', 'move', 'rotate'];

/** Sayı ifadesi: "0.5/2", "2*pi*0.1" gibi */
function evalNum(s) {
  const t = String(s ?? '').trim().replace(/,/g, '.').toLowerCase();
  if (!t) return NaN;
  if (!/^[0-9+\-*/().e\spi]+$/.test(t)) return NaN;
  try {
    // eslint-disable-next-line no-new-func
    const v = Function(`"use strict";return (${t.replace(/pi/g, '(Math.PI)')});`)();
    return typeof v === 'number' && isFinite(v) ? v : NaN;
  } catch { return NaN; }
}
const fnum = (v) => (v === undefined || v === null || !isFinite(v) ? '' : String(+(+v).toPrecision(10)));

/**
 * Sayı kutusu. opt.parse(text) → { v, expr } | { err } verilirse (ölçü kutusu) model parametresi adı içeren ifade
 * kabul edilir: kutuda ifade görünür, onChange(v, expr) çağrılır (düz sayıda expr = null).
 */
function numIn(value, onChange, opt = {}) {
  const el = h('input.inp.num.sk-num', { value: opt.expr || fnum(value), spellcheck: false, title: opt.expr ? `${opt.expr} = ${fnum(value)}` : opt.title || '' });
  if (opt.expr) el.classList.add('linked');
  let last = el.value;
  const commit = () => {
    if (el.value === last) return;
    const r = opt.parse ? opt.parse(el.value) : { v: evalNum(el.value), expr: null };
    if (!r || r.err || !isFinite(r.v)) { el.classList.add('invalid'); if (r && r.err) el.title = r.err; return; }
    el.classList.remove('invalid');
    el.classList.toggle('linked', !!r.expr);
    el.value = r.expr || fnum(r.v);
    last = el.value;
    onChange(r.v, r.expr);
  };
  el.addEventListener('change', commit);
  el.addEventListener('keydown', (e) => { if (e.key === 'Enter') { commit(); el.blur(); } });
  return el;
}

function niceStep(raw) {
  const e = 10 ** Math.floor(Math.log10(raw));
  const m = raw / e;
  return (m <= 1 ? 1 : m <= 2 ? 2 : m <= 5 ? 5 : 10) * e;
}

/**
 * Taslak düzenleyicisini açar.
 * @param {object} o
 * @param {object} o.params   taslak parametreleri (kopyası düzenlenir)
 * @param {string} o.name     başlıkta gösterilecek taslak adı
 * @param {number} [o.size]   boş taslakta ilk görünüm boyutu (m)
 * @param {(params:object)=>void} o.onSave  "Tamam" ile çağrılır
 * @param {()=>void} [o.onClose]
 * @param {Map<string, number>} [o.scope]  model parametreleri: ölçü değerine ad içeren ifade yazılabilir (c.expr)
 */
export function openSketcher({ params, name, size = 1, onSave, onClose, scope = null }) {
  const S = {
    sk: clone(params),
    hist: [], fut: [], ver: 0,
    tool: 'select', sel: new Set(), hover: null, hoverV: null, hiRegion: null,
    mouse: [0, 0], mouseS: [0, 0], snap: null, draft: [], arcAcc: 0, arcPrev: null,
    drag: null, box: null, raf: 0, inside: false, alt: false, shift: false,
    opts: { cons: false, grid: true, obj: true, sides: 6, r: 0, d: 0, off: 0, keep: true, copy: false, dx: 0, dy: 0, rot: 90, cx: 0, cy: 0, auto: true, showCons: true },
    snapCache: null, anCache: null,
    // kısıtlar: seçili / üstüne gelinen kısıt, araç seçimleri, çizilen simge ve ölçü yazılarının ekran kutuları
    csel: new Set(), chover: null, pick: [], hoverPick: null, hits: [], dofC: null, draftSnap: [], vbox: null,
  };
  if (!S.sk.ents) S.sk.ents = [];
  if (!S.sk.tess) S.sk.tess = { ...SK.TESS_DEFAULT };
  const V = { s: 100, ox: 0, oy: 0, w: 800, h: 600, dpr: 1 };
  const startJson = JSON.stringify(S.sk);
  const sz = (() => { const [mn, mx] = SK.sketchBBox(S.sk.ents); const d = Math.max(mx[0] - mn[0], mx[1] - mn[1]); return isFinite(d) && d > 0 ? d : size; })();
  const nice = niceStep(sz * 0.05);
  Object.assign(S.opts, { r: nice, d: nice, off: nice, dx: nice * 10, dy: 0 });

  // --- DOM ------------------------------------------------------------------------------------------
  const cv = h('canvas.sk-canvas');
  const ctx = cv.getContext('2d');
  const wrap = h('div.sk-canvas-wrap', cv);
  const toolBtns = new Map();
  const toolbar = h('div.sk-tools');
  // araç ipucu: düğmenin üstüne gelince hemen açılır (ad + kısayol + aracın ilk adım yönergesi)
  const tip = h('div.sk-tip');
  const tipFor = (b, title, hint) => {
    b.setAttribute('aria-label', title);
    b.addEventListener('mouseenter', () => {
      clear(tip);
      tip.append(h('div.sk-tip-title', title), hint ? h('div.sk-tip-hint', hint) : null);
      const r = b.getBoundingClientRect();
      tip.style.left = `${r.right + 8}px`;
      tip.style.top = `${r.top}px`;
      tip.classList.add('on');
    });
    b.addEventListener('mouseleave', () => tip.classList.remove('on'));
    b.addEventListener('mousedown', () => tip.classList.remove('on'));
  };
  for (const t of TOOLS) {
    if (t.head) { toolbar.appendChild(h('div.sk-tool-head', t.head)); continue; }
    const b = h('button.sk-tool', { type: 'button', onclick: () => chooseTool(t.id) }, icon(t.icon, 18));
    tipFor(b, t.title, HINTS[`${t.id}0`] || HINTS[t.id] || '');
    toolBtns.set(t.id, b);
    toolbar.appendChild(b);
  }
  toolbar.appendChild(h('div.sk-tool-head', 'Seçili'));
  const consB = h('button.sk-tool', { type: 'button', onclick: () => toggleCons() }, icon('skCons', 18));
  tipFor(consB, 'Yardımcı yap / normal yap (X)', 'Yardımcı varlıklar profile girmez; döndürme ekseni, süpürme yolu ya da kılavuz çizgi olarak kullanılır');
  const delB = h('button.sk-tool', { type: 'button', onclick: () => delSel() }, icon('trash', 18));
  tipFor(delB, 'Sil (Delete)', 'Seçili varlıkları ve onlara bağlı kısıtları siler');
  toolbar.append(consB, delB);

  const side = h('div.sk-side');
  const hintEl = h('span.sk-hint');
  const snapEl = h('span.sk-snap');
  const dofEl = h('span.sk-dof');
  const xEl = h('span.mono'), yEl = h('span.mono'), gridEl = h('span.mono');
  const coordIn = h('input.inp.sk-coord-in', { placeholder: 'x y   ·   @dx dy   ·   @uzunluk<açı   ·   uzunluk', spellcheck: false, title: 'Bir sonraki noktayı yazın ve Enter\'a basın' });
  coordIn.addEventListener('keydown', (e) => {
    if (e.key === 'Enter') { e.preventDefault(); typedPoint(coordIn.value); }
    else if (e.key === 'Escape') { e.preventDefault(); coordIn.blur(); }
  });
  const status = h('div.sk-status', hintEl, dofEl, snapEl,
    h('span.sk-xy', h('span.faint', 'x'), xEl, h('span.faint', 'y'), yEl), h('span.sk-xy', h('span.faint', 'ızgara'), gridEl), coordIn);
  const undoB = iconBtn('undo', 'Geri al (Ctrl+Z)', () => undo());
  const redoB = iconBtn('redo', 'Yinele (Ctrl+Y)', () => redo());
  const gridT = toggle(S.opts.grid, (v) => { S.opts.grid = v; render(); }, { title: 'Izgaraya yakala (G)' });
  const objT = toggle(S.opts.obj, (v) => { S.opts.obj = v; render(); }, { title: 'Uç / orta / merkez / kesişim noktalarına yakala' });
  const autoT = toggle(S.opts.auto, (v) => { S.opts.auto = v; }, { title: 'Çizerken yatay/dikey çizgi, dikdörtgen, merkeze bağlanan uç ve köşe yuvarlama kısıtlarını kendiliğinden ekle' });
  const showT = toggle(S.opts.showCons, (v) => { S.opts.showCons = v; render(); }, { title: 'Geometrik kısıt simgelerini göster (ölçüler her zaman görünür)' });
  const dxfIn = h('input', { type: 'file', accept: '.dxf,.DXF', style: { display: 'none' } });
  dxfIn.addEventListener('change', async () => {
    const f = dxfIn.files && dxfIn.files[0];
    dxfIn.value = '';
    if (f) dxfDialog(await f.text(), f.name);
  });
  const head = h('div.sk-head',
    icon('sketch', 18), h('b', name || ''), h('span.faint', SK.planeLabel(S.sk.plane)),
    h('span.sk-head-sep'), undoB, redoB, iconBtn('fit', 'Sığdır (Home)', () => fit()),
    h('span.sk-head-sep'), h('label.sk-tog', gridT, h('span', 'Izgara yakalama')), h('label.sk-tog', objT, h('span', 'Nesne yakalama')),
    h('span.sk-head-sep'), h('label.sk-tog', autoT, h('span', 'Otomatik kısıt')), h('label.sk-tog', showT, h('span', 'Kısıtları göster')),
    h('span.sk-head-sep'), btn('Noktalar…', () => pointsDialog(), { small: true, icon: 'plus', title: '"(x y) (x y) …" nokta listesinden çoklu çizgi ekle' }),
    btn('DXF…', () => dxfIn.click(), { small: true, icon: 'upload', title: 'ASCII DXF dosyasından LINE, ARC, CIRCLE, LWPOLYLINE, POLYLINE, SPLINE' }), dxfIn,
    h('span.grow'),
    btn('Vazgeç', () => cancel(), { small: true }),
    btn('Tamam', () => finish(), { small: true, primary: true, icon: 'check', title: 'Taslağı kaydet ve kapat' }));
  const root = h('div.sk-overlay', h('div.sk-win', head, h('div.sk-body', toolbar, wrap, side), status), tip);
  root.sketch = () => clone(S.sk);       // tanılama / arayüz testi için salt okunur kopya
  document.body.appendChild(root);

  const css = getComputedStyle(document.documentElement);
  const col = (k, d) => (css.getPropertyValue(k) || '').trim() || d;
  const C = {
    bg: col('--sk-bg', col('--bg', '#FCFBF9')),
    text: col('--text', '#161614'),
    dim: col('--text-dim', '#57534E'),
    faint: col('--text-faint', '#87827A'),
    accent: col('--accent', '#0F5C6E'),
    danger: col('--danger', '#B42318'),
    warn: col('--warn', '#946200'),
    ok: col('--ok', '#1E6B47'),
    border: col('--border', '#E2DDD4'),
    cons: col('--sk-cons', '#57534E'),
    dimc: col('--sk-dim', '#0F5C6E'),
    sel: col('--sk-sel', '#B8501A'),
    ref: col('--sk-ref', 'rgba(15, 92, 110, 0.50)'),
    reg: col('--sk-region', 'rgba(15, 92, 110, 0.09)'),
    regHi: col('--sk-region-hi', 'rgba(15, 92, 110, 0.22)'),
    regBad: col('--sk-region-bad', 'rgba(180, 35, 24, 0.14)'),
  };

  // --- yardımcılar ------------------------------------------------------------------------------------
  const W2S = (p) => [V.ox + p[0] * V.s, V.oy - p[1] * V.s];
  const S2W = (x, y) => [(x - V.ox) / V.s, (V.oy - y) / V.s];
  const tolW = () => 7 / V.s;
  const gridStep = () => niceStep(14 / V.s);
  const ents = () => S.sk.ents;
  const ent = (id) => SK.entById(S.sk, id);
  const analysis = () => {
    if (S.anCache && S.anCache.ver === S.ver) return S.anCache.an;
    let an;
    try { an = SK.analyze(S.sk); } catch (e) { an = { loops: [], regions: [], openEnds: [], branches: [], crossings: [], err: e.message }; }
    S.anCache = { ver: S.ver, an };
    return an;
  };

  // --- kısıt yardımcıları ------------------------------------------------------------------------------
  const hasK = () => KC.hasConstraints(S.sk);
  const consList = () => S.sk.constraints || [];
  const consById = (id) => consList().find((c) => c.id === id);
  /** Serbestlik analizi (sürükleme sırasında son sonuç kullanılır) */
  function dofInfo() {
    if (!hasK()) return null;
    if (S.dofC && (S.dofC.ver === S.ver || S.drag)) return S.dofC.res;
    let res;
    try { res = KC.analyzeDof(S.sk); } catch { res = { status: 'skipped', dof: NaN, redundant: [], conflicts: [], fullEnts: new Set() }; }
    S.dofC = { ver: S.ver, res };
    return res;
  }
  /** Ölçü yazısının taslaktaki yeri (pos, dayanak noktasına göre kaydırmadır) / imleç yerinden pos */
  const labelAt = (c) => { const a = Array.isArray(c.pos) && dimAnchor(S.sk, c); return a ? [a[0] + c.pos[0], a[1] + c.pos[1]] : null; };
  const posFrom = (c, w) => { const a = dimAnchor(S.sk, c); return a ? [w[0] - a[0], w[1] - a[1]] : null; };
  const badCons = () => { const d = dofInfo(); return new Set(d ? [...d.conflicts, ...d.redundant] : []); };
  const dofClass = (d) => (!d ? '' : d.status === 'full' ? 'full' : d.status === 'over' ? 'over' : '');
  function dofText(d, short = false) {
    if (!d) return short ? '' : 'Kısıt yok: geometri doğrudan düzenlenir';
    if (d.status === 'full') return 'Tam tanımlı';
    if (d.status === 'over') return short ? 'Aşırı kısıtlı' : 'Aşırı kısıtlı: kırmızı kısıtları silin ya da ölçüyü referans ölçüye çevirin';
    if (d.status === 'skipped') return short ? '' : 'Taslak büyük: tanımlılık analizi yapılmadı';
    return `${d.dof} serbestlik derecesi kaldı`;
  }
  /** Kısıt adı (+ ölçü değeri) — uyarı metinleri için */
  function blockers(ids, conflicts = []) {
    const set = new Set(ids);
    const list = consList().filter((c) => (conflicts || []).includes(c.id) || KC.constraintRefsEnts(c).some((e) => set.has(e)));
    return list.slice(0, 5).map((c) => KC.constraintLabel(c, tx)).join(', ') || '—';
  }
  /** Kısıtı S.sk'ye ekle (mutate içinde çağrılır); addConstraint sonucunu döndürür */
  function addCons(c) {
    const r = KC.addConstraint(S.sk, c);
    if (r.ok) S.sk = r.params;
    return r;
  }
  /** Elle kısıt ekle (tek geri alma adımı); eklenemeyenler için uyarı. Dönüş: eklenen sayısı */
  function applyCons(list) {
    let bad = null, n = 0;
    mutate(() => { for (const c of list) { const r = addCons(c); if (r.ok) n++; else bad = bad || r; } });
    if (bad) toast(bad.reason === 'conflict' && bad.conflicts && bad.conflicts.length ? `${REASON.conflict}: ${blockers([], bad.conflicts)}` : REASON[bad.reason] || REASON.invalid, 'warn', 4500);
    return n;
  }
  /** Otomatik kısıtlar (mutate içinde): eklenemeyen sessizce atlanır */
  const autoCons = (list) => { if (S.opts.auto) for (const c of list) addCons(c); };
  /**
   * Kısıtlı taslakta düzenlenmiş kopyayı çöz: düzenlenen varlıklar yazıldığı gibi kalır (bütün tutamakları ve
   * yarıçapları), gerisi kısıtlara uyar. Kısıtlarla sağlanamıyorsa engelleyenleri söyleyen hata atar (mutate geri alır).
   */
  function solveEdit(trial, ids) {
    if (!KC.hasConstraints(trial)) return trial;
    const drag = [], radii = [];
    for (const id of ids) {
      const e = SK.entById(trial, id);
      if (!e) continue;
      for (const [k, p] of SK.handlesOf(e, true)) drag.push({ ref: { e: id, k }, to: p.slice() });
      if (e.type === 'circle' || e.type === 'arc') radii.push([id, e.r]);
    }
    const r = KC.solve(trial, { drag, weights: Object.fromEntries(ids.map((id) => [id, 1e3])) });
    const tol = 10 * SK.mergeTol(trial.ents);
    const ok = r.ok
      && drag.every((d) => { const q = KC.refPoint(r.params.ents, d.ref); return q && SK.dist(q, d.to) <= tol; })
      && radii.every(([id, rr]) => { const e = SK.entById(r.params, id); return e && Math.abs(e.r - rr) <= tol; });
    if (!ok) throw new Error(`Kısıtlar bu değişikliğe izin vermiyor. İlgili kısıtlar: ${blockers(ids, r.conflicts)}`);
    return r.params;
  }
  /**
   * Taşı / döndür / ayna: kopyasız işlem kısıtlı taslakta çözülür. Önce kısıt yönleri yeni geometriden yenilenir
   * (180° döndürme / ayna onları çevirir); aynada eksen de dönüşümü görmüş sayılır (axis).
   */
  function xform(ids, fn, copy, { mirrored = false, axis = null } = {}) {
    const made = fn();
    if (!copy && hasK()) {
      KC.afterTransform(S.sk, axis ? [...made, axis] : made, { mirrored });
      S.sk = solveEdit(S.sk, ids);
    }
    return made;
  }
  /** Ölçü kutusu metni: düz sayı ya da model parametresi adı içeren ifade → { v, expr } | { err } */
  function parseDim(text) {
    const t = String(text ?? '').trim();
    try {
      const a = parseExpr(t);
      if (!refsOf(a).size) return { v: evalExpr(a), expr: null };
      if (!scope) return { err: 'Bu taslakta parametre kullanılamaz' };
      return { v: evalExpr(a, scope), expr: t };
    } catch (e) { return { err: e.message }; }
  }
  /**
   * Sürülen ölçünün değerini değiştir; çözülemezse uyarır ve hiçbir şey değişmez. expr: ölçünün model parametresi
   * ifadesi (null → ifade silinir: düz sayı bağı koparır).
   */
  function setDim(id, v, expr = null) {
    const c = consById(id);
    if (!c) return false;
    if (!KC.validValue(c, v)) { toast('Geçersiz değer: uzunluk, yarıçap ve çap sıfırdan büyük, açı 0° ile 180° arasında olmalı', 'warn', 4500); drawSide(); return false; }
    let next = S.sk;
    if (Math.abs(v - c.value) > 0) {
      const r = KC.setValue(S.sk, id, v);
      if (!r.ok) { toast(`Bu değerle taslak çözülemiyor: ${blockers([], r.conflicts)}`, 'warn', 5000); drawSide(); return false; }
      next = r.params;
    }
    const withExpr = { ...next, constraints: (next.constraints || []).map((q) => {
      if (q.id !== id) return q;
      const o = { ...q };
      if (expr) o.expr = expr; else delete o.expr;
      return o;
    }) };
    mutate(() => { S.sk = withExpr; });
    return true;
  }
  function delCons(ids) {
    const del = new Set(ids);
    mutate(() => { S.sk.constraints = consList().filter((c) => !del.has(c.id)); });
    for (const id of ids) S.csel.delete(id);
    drawSide();
    render();
  }
  /** Sabitlenmiş tutamak mı (sayısal düzenlemede uyarı için) */
  const isFixed = (id, k) => consList().some((c) => c.type === 'fix' && c.refs[0] && c.refs[0].e === id && c.refs[0].k === k);
  const fixWarn = () => toast('Sabitlenmiş nokta taşınamaz; önce "Sabit" kısıtını silin', 'warn', 4000);

  function changed(light = false) {
    S.ver++;
    S.snapCache = null;
    for (const id of [...S.sel]) if (!ent(id)) S.sel.delete(id);
    for (const id of [...S.csel]) if (!consById(id)) S.csel.delete(id);
    if (!light) drawSide();
    render();
  }

  /** Değişikliği geri alınabilir yap. fn hata atarsa durum geri yüklenir ve uyarı gösterilir. */
  function mutate(fn) {
    const before = JSON.stringify(S.sk);
    let r;
    try { r = fn(); if (S.sk.constraints) KC.prune(S.sk); } catch (e) { S.sk = JSON.parse(before); toast(e.message || String(e), 'warn', 5000); changed(); return undefined; }
    if (JSON.stringify(S.sk) !== before) { S.hist.push(before); if (S.hist.length > 300) S.hist.shift(); S.fut = []; }
    changed();
    return r === undefined ? true : r;
  }
  function undo() {
    if (!S.hist.length) return;
    S.fut.push(JSON.stringify(S.sk));
    S.sk = JSON.parse(S.hist.pop());
    S.draft = []; S.draftSnap = []; S.pick = []; S.hoverPick = null;
    closeValueBox();
    changed();
  }
  function redo() {
    if (!S.fut.length) return;
    S.hist.push(JSON.stringify(S.sk));
    S.sk = JSON.parse(S.fut.pop());
    S.draft = []; S.draftSnap = []; S.pick = []; S.hoverPick = null;
    closeValueBox();
    changed();
  }
  const addNew = (e) => SK.addEnt(S.sk, S.opts.cons ? { ...e, cons: true } : e);

  function setTool(t) {
    S.tool = t;
    S.draft = [];
    S.draftSnap = [];
    S.pick = []; S.hoverPick = null;
    closeValueBox();
    S.arcAcc = 0; S.arcPrev = null;
    for (const [id, b] of toolBtns) b.classList.toggle('on', id === t);
    drawSide();
    updateStatus();
    render();
  }

  /** Araç düğmesi / kısayolu: kısıt aracında seçim uygunsa kısıt hemen uygulanır, değilse araç seçilir */
  function chooseTool(id) {
    if (CONS_TOOLS[id] && S.tool === 'select' && S.sel.size && fromSelection(id)) return;
    setTool(id);
  }
  /** Seçili varlıklardan kısıt (birden çok çizgiye yatay/dikey tek tek; eşit/paralel/eşmerkezli ilkine bağlanır) */
  function fromSelection(tool) {
    const list = consFromPicks(tool, selPicks());
    if (!list) return false;
    applyCons(list);
    return true;
  }
  /** Seçili varlıkların kısıt seçimleri (kısıt alamayan varlık varsa null) */
  function selPicks() { return picksOf([...S.sel].map((id) => ent(id)).filter(Boolean)); }

  /** Kısıt / ölçü aracında imlecin altındaki seçilebilir şey: tutamak (merkez dahil), orijin, varlık, x/y ekseni */
  function pickAt(w, { axes = true } = {}) {
    const tl = tolW() * 1.2;
    let best = null;
    for (const e of ents()) {
      for (const [k, p] of SK.handlesOf(e, true)) {
        const d = SK.dist(p, w);
        if (d < tl && (!best || d < best.d - 1e-12)) best = { d, ref: { e: e.id, k }, p };
      }
    }
    if (best) return { kind: 'P', ref: best.ref, p: best.p.slice() };
    if (SK.dist(w, [0, 0]) < tl) return { kind: 'P', ref: { o: 'origin' }, p: [0, 0] };
    const id = hitEnt(w, (e) => e.type !== 'spline');
    if (id) {
      const e = ent(id);
      if (e.type === 'point') return { kind: 'P', ref: { e: id, k: 'p' }, p: e.p.slice() };
      return { kind: e.type === 'line' ? 'L' : 'C', ref: { e: id } };
    }
    if (axes && Math.abs(w[1]) < tolW()) return { kind: 'L', ref: { o: 'x' } };
    if (axes && Math.abs(w[0]) < tolW()) return { kind: 'L', ref: { o: 'y' } };
    return null;
  }

  /** Ölçü aracında seçimlerden ölçü (pos: yazının yeri; iki noktada türü belirler) */
  function dimOf(P, pos) {
    const [a, b] = P;
    if (!a) return null;
    if (P.length === 1) {
      if (a.kind === 'L' && a.ref.e) return { type: 'length', refs: [a.ref] };
      if (a.kind === 'C') return { type: ent(a.ref.e) && ent(a.ref.e).type === 'circle' ? 'diameter' : 'radius', refs: [a.ref] };
      return null;
    }
    if (a.kind === 'P' && b.kind === 'P') return { type: inferDistType(a.p, b.p, pos), refs: [a.ref, b.ref] };
    if (a.kind === 'L' && b.kind === 'L') return { type: 'angle', refs: [a.ref, b.ref] };
    if (a.kind === 'P' || b.kind === 'P') { const [pt, cv] = a.kind === 'P' ? [a, b] : [b, a]; return { type: 'distance', refs: [pt.ref, cv.ref] }; }
    return null;
  }
  /** İkinci seçim ilkine uyuyor mu (nokta: hepsi; çizgi: nokta ya da çizgi; yay/daire: nokta) */
  const dimPairOk = (a, q) => a.kind === 'P' || q.kind === 'P' || (a.kind === 'L' && q.kind === 'L');

  function placeDim(pos) {
    const c = dimOf(S.pick, pos);
    S.pick = [];
    if (!c) return;
    const off = posFrom(c, pos);
    if (off) c.pos = off;
    let r = { ok: false, reason: 'invalid' };
    mutate(() => { r = addCons(c); });
    if (r.ok) { openValueBox(r.id); return; }
    if (r.reason === 'invalid') { toast('Bu seçimden ölçü oluşturulamaz (ör. çakışık iki nokta arasında uzaklık)', 'warn', 4000); return; }
    confirmDialog('Bu ölçü taslağı aşırı kısıtlar: değeri zaten belli ya da başka kısıtlarla çelişiyor. Referans ölçü (yalnız gösterilen, taslağı sürmeyen) olarak eklensin mi?', { ok: 'Referans ölçü ekle' })
      .then((yes) => { if (yes) mutate(() => { addCons({ ...c, driving: false }); }); });
  }

  /** Ölçü değer kutusu: Enter uygular, Esc ölçülen değeri bırakır */
  function openValueBox(id) {
    closeValueBox();
    const c = consById(id);
    if (!c || !(KC.CTYPES[c.type] || {}).dim) return;
    if (c.driving === false) { toast('Referans ölçü taslağı sürmez; değeri taslaktan ölçülür', 'info', 3500); return; }
    const g = dimGeometry(S.sk, c, 1 / V.s);
    const at = g && g.at ? W2S(g.at) : S.mouseS;
    const inp = h('input.inp.sk-vbox', { value: c.expr || fnum(c.value), spellcheck: false, title: 'Enter: uygula · Esc: ölçülen değer kalsın' });
    inp.style.left = `${Math.round(Math.max(4, Math.min(V.w - 110, at[0] - 52)))}px`;
    inp.style.top = `${Math.round(Math.max(4, Math.min(V.h - 30, at[1] - 13)))}px`;
    inp.addEventListener('keydown', (e) => {
      e.stopPropagation();
      if (e.key === 'Enter') {
        e.preventDefault();
        const r = parseDim(inp.value);
        if (r.err || !isFinite(r.v)) { inp.classList.add('invalid'); if (r.err) inp.title = r.err; return; }
        closeValueBox();
        if (Math.abs(r.v - c.value) > 0 || (r.expr || null) !== (c.expr || null)) setDim(id, r.v, r.expr);
      } else if (e.key === 'Escape') { e.preventDefault(); closeValueBox(); }
    });
    inp.addEventListener('blur', () => { if (S.vbox === inp) closeValueBox(); });
    wrap.appendChild(inp);
    S.vbox = inp;
    inp.focus();
    inp.select();
  }
  function closeValueBox() { const b = S.vbox; S.vbox = null; if (b) b.remove(); }

  /** Ekran noktasındaki kısıt simgesi / ölçü yazısı */
  function hitCons(sp) {
    for (let i = S.hits.length - 1; i >= 0; i--) {
      const q = S.hits[i];
      if (sp[0] >= q.x - 2 && sp[0] <= q.x + q.w + 2 && sp[1] >= q.y - 2 && sp[1] <= q.y + q.h + 2) return q;
    }
    return null;
  }

  // --- yakalama --------------------------------------------------------------------------------------
  function snapData(excl) {
    const key = `${S.ver}|${[...excl].join(',')}`;
    if (S.snapCache && S.snapCache.key === key) return S.snapCache.pts;
    const pts = [];
    const list = ents().filter((e) => !excl.has(e.id));
    for (const e of list) {
      if (e.type === 'line') pts.push({ p: e.a, t: 'end' }, { p: e.b, t: 'end' }, { p: mid(e.a, e.b), t: 'mid' });
      else if (e.type === 'arc') {
        const [s, t] = SK.ends(e);
        pts.push({ p: s, t: 'end' }, { p: t, t: 'end' }, { p: SK.pol(e.c, e.r, e.a0 + SK.sweepOf(e) / 2), t: 'mid' }, { p: e.c, t: 'centre', ref: { e: e.id, k: 'c' } });
      } else if (e.type === 'circle') {
        pts.push({ p: e.c, t: 'centre', ref: { e: e.id, k: 'c' } });
        for (const a of [0, 90, 180, 270]) pts.push({ p: SK.pol(e.c, e.r, a), t: 'quad' });
      } else if (e.type === 'point') pts.push({ p: e.p, t: 'end' });
      else if (e.type === 'spline') for (const q of e.pts || []) pts.push({ p: q, t: 'end' });
    }
    if (list.length <= 400) for (const p of SK.allIntersections(list, S.sk.tess, 3000)) pts.push({ p, t: 'int' });
    // yüz düzleminden yansıtılan referans kenarların köşeleri ve orta noktaları da yakalanır
    for (const seg of S.sk.refEdges || []) {
      if (seg && seg.length === 2) pts.push({ p: seg[0], t: 'end' }, { p: seg[1], t: 'end' }, { p: mid(seg[0], seg[1]), t: 'mid' });
    }
    S.snapCache = { key, pts };
    return pts;
  }

  /** Ekran noktası → yakalanmış dünya noktası { p, t } */
  function snapAt(sp, excl = new Set()) {
    const raw = S2W(sp[0], sp[1]);
    if (S.alt) return { p: raw, t: null };
    if (S.opts.obj) {
      const tl = 10 / V.s;
      let best = null;
      const cand = snapData(excl).concat(S.draft.map((p) => ({ p, t: 'end' })));
      for (const c of cand) {
        const d = SK.dist(c.p, raw) * (c.t === 'mid' || c.t === 'quad' ? 1.25 : 1);
        if (d < tl && (!best || d < best.d)) best = { d, p: c.p.slice(), t: c.t, ref: c.ref };
      }
      if (best) return { p: best.p, t: best.t, ref: best.ref };
    }
    const st = gridStep();
    const g = (v) => (S.opts.grid ? Math.round(v / st) * st : v);
    if (S.tool === 'line' && S.draft.length) {
      const L = S.draft[S.draft.length - 1];
      const ls = W2S(L);
      if (Math.abs(sp[1] - ls[1]) < 8) return { p: [g(raw[0]), L[1]], t: 'h' };
      if (Math.abs(sp[0] - ls[0]) < 8) return { p: [L[0], g(raw[1])], t: 'v' };
    }
    if (S.opts.grid) return { p: [g(raw[0]), g(raw[1])], t: 'grid' };
    return { p: raw, t: null };
  }

  function hitEnt(w, filter) {
    const tl = tolW();
    let best = null;
    for (const e of ents()) {
      if (filter && !filter(e)) continue;
      const d = SK.distToEnt(e, w, S.sk.tess);
      if (d < tl && (!best || d < best.d)) best = { d, id: e.id };
    }
    return best && best.id;
  }

  /** İmlecin altındaki tutamak: uç noktalar (çakışık tüm uçlar birlikte), yay/daire merkezi, eğri noktası */
  function hitHandle(w) {
    const tl = tolW() * 1.2;
    let best = null;
    for (const e of ents()) {
      for (const [k, p] of SK.handlesOf(e, true)) {
        const d = SK.dist(p, w);
        if (d < tl && (!best || d < best.d - 1e-12 || (Math.abs(d - best.d) < 1e-12 && k !== 'c'))) best = { d, p, id: e.id, k };
      }
    }
    if (!best) return null;
    if (best.k === 'c') return { p: best.p, refs: [{ id: best.id, k: 'c' }] };
    const refs = SK.refsAt(S.sk, best.p, SK.mergeTol(ents()), { centres: false });
    return { p: best.p, refs: refs.length ? refs : [{ id: best.id, k: best.k }] };
  }

  // --- görünüm ---------------------------------------------------------------------------------------
  function resize() {
    const r = wrap.getBoundingClientRect();
    const dpr = window.devicePixelRatio || 1;
    const w = Math.max(50, Math.floor(r.width)), hh = Math.max(50, Math.floor(r.height));
    if (V.w && V.h) { V.ox += (w - V.w) / 2; V.oy += (hh - V.h) / 2; }
    V.w = w; V.h = hh; V.dpr = dpr;
    cv.width = Math.round(w * dpr); cv.height = Math.round(hh * dpr);
    cv.style.width = w + 'px'; cv.style.height = hh + 'px';
    render();
  }

  function fit() {
    let [mn, mx] = SK.sketchBBox(ents());
    for (const seg of S.sk.refEdges || []) {
      for (const p of seg || []) {
        mn = [Math.min(mn[0], p[0]), Math.min(mn[1], p[1])];
        mx = [Math.max(mx[0], p[0]), Math.max(mx[1], p[1])];
      }
    }
    if (!isFinite(mn[0])) { mn = [-size / 2, -size / 2]; mx = [size / 2, size / 2]; }
    for (const c of consList()) {     // ölçü yazıları da görünsün
      const p = labelAt(c);
      if (p) { mn = [Math.min(mn[0], p[0]), Math.min(mn[1], p[1])]; mx = [Math.max(mx[0], p[0]), Math.max(mx[1], p[1])]; }
    }
    const dx = Math.max(mx[0] - mn[0], 1e-9), dy = Math.max(mx[1] - mn[1], 1e-9);
    const span = Math.max(dx, dy) * 1e-3;
    V.s = Math.min((V.w - 80) / Math.max(dx, span), (V.h - 80) / Math.max(dy, span));
    if (!isFinite(V.s) || V.s <= 0) V.s = 100;
    const c = mid(mn, mx);
    V.ox = V.w / 2 - c[0] * V.s;
    V.oy = V.h / 2 + c[1] * V.s;
    render();
  }

  function render() {
    if (S.raf) return;
    S.raf = requestAnimationFrame(() => { S.raf = 0; draw(); });
  }

  // --- çizim -----------------------------------------------------------------------------------------
  function pathEnt(e) {
    ctx.beginPath();
    if (e.type === 'line') { const a = W2S(e.a), b = W2S(e.b); ctx.moveTo(a[0], a[1]); ctx.lineTo(b[0], b[1]); }
    else if (e.type === 'arc') {
      const c = W2S(e.c);
      if (SK.sweepOf(e) >= 360) ctx.arc(c[0], c[1], e.r * V.s, 0, 2 * Math.PI);
      else ctx.arc(c[0], c[1], e.r * V.s, -e.a0 * RAD, -e.a1 * RAD, true);
    } else if (e.type === 'circle') { const c = W2S(e.c); ctx.arc(c[0], c[1], e.r * V.s, 0, 2 * Math.PI); }
    else if (e.type === 'spline') {
      const P = SK.tessEnt(e, { mode: 'n', n: 256 });
      P.forEach((q, i) => { const s = W2S(q); if (i) ctx.lineTo(s[0], s[1]); else ctx.moveTo(s[0], s[1]); });
      if (SK.isClosedEnt(e)) ctx.closePath();
    }
  }

  function strokeEnt(e, color, width, dash) {
    if (e.type === 'point') {
      const p = W2S(e.p);
      ctx.strokeStyle = color; ctx.lineWidth = Math.max(1.5, width - 0.5); ctx.setLineDash([]);
      ctx.beginPath(); ctx.moveTo(p[0] - 5, p[1] - 5); ctx.lineTo(p[0] + 5, p[1] + 5); ctx.moveTo(p[0] - 5, p[1] + 5); ctx.lineTo(p[0] + 5, p[1] - 5); ctx.stroke();
      return;
    }
    pathEnt(e);
    ctx.strokeStyle = color; ctx.lineWidth = width; ctx.setLineDash(dash || []);
    ctx.stroke();
    ctx.setLineDash([]);
  }

  function polyPath(P, closed) {
    P.forEach((q, i) => { const s = W2S(q); if (i) ctx.lineTo(s[0], s[1]); else ctx.moveTo(s[0], s[1]); });
    if (closed) ctx.closePath();
  }

  function drawGrid() {
    const st = gridStep();
    const e10 = 10 ** Math.floor(Math.log10(st) + 1e-9);
    const mant = Math.round(st / e10);
    const every = mant === 2 ? 5 : mant === 5 ? 2 : 10;
    const [x0, y1] = S2W(0, 0), [x1, y0] = S2W(V.w, V.h);
    ctx.lineWidth = 1;
    for (const major of [false, true]) {
      ctx.strokeStyle = major ? C.border : C.border;
      ctx.globalAlpha = major ? 0.9 : 0.35;
      ctx.beginPath();
      for (let i = Math.floor(x0 / st); i * st <= x1; i++) {
        if ((i % every === 0) !== major) continue;
        const x = Math.round(V.ox + i * st * V.s) + 0.5;
        ctx.moveTo(x, 0); ctx.lineTo(x, V.h);
      }
      for (let j = Math.floor(y0 / st); j * st <= y1; j++) {
        if ((j % every === 0) !== major) continue;
        const y = Math.round(V.oy - j * st * V.s) + 0.5;
        ctx.moveTo(0, y); ctx.lineTo(V.w, y);
      }
      ctx.stroke();
    }
    ctx.globalAlpha = 1;
    // eksenler: x sıcak kırmızı, y orman yeşili
    ctx.lineWidth = 1.2;
    ctx.strokeStyle = 'rgba(180, 58, 46, 0.55)';
    ctx.beginPath(); ctx.moveTo(0, Math.round(V.oy) + 0.5); ctx.lineTo(V.w, Math.round(V.oy) + 0.5); ctx.stroke();
    ctx.strokeStyle = 'rgba(30, 122, 78, 0.55)';
    ctx.beginPath(); ctx.moveTo(Math.round(V.ox) + 0.5, 0); ctx.lineTo(Math.round(V.ox) + 0.5, V.h); ctx.stroke();
  }

  function marker(p, t, color) {
    const s = W2S(p);
    ctx.strokeStyle = color; ctx.fillStyle = color; ctx.lineWidth = 1.6; ctx.setLineDash([]);
    ctx.beginPath();
    if (t === 'end') ctx.rect(s[0] - 5, s[1] - 5, 10, 10);
    else if (t === 'mid') { ctx.moveTo(s[0], s[1] - 6); ctx.lineTo(s[0] + 6, s[1] + 5); ctx.lineTo(s[0] - 6, s[1] + 5); ctx.closePath(); }
    else if (t === 'centre') ctx.arc(s[0], s[1], 6, 0, 2 * Math.PI);
    else if (t === 'quad') { ctx.moveTo(s[0], s[1] - 6); ctx.lineTo(s[0] + 6, s[1]); ctx.lineTo(s[0], s[1] + 6); ctx.lineTo(s[0] - 6, s[1]); ctx.closePath(); }
    else if (t === 'int') { ctx.moveTo(s[0] - 6, s[1] - 6); ctx.lineTo(s[0] + 6, s[1] + 6); ctx.moveTo(s[0] - 6, s[1] + 6); ctx.lineTo(s[0] + 6, s[1] - 6); }
    else { ctx.moveTo(s[0] - 4, s[1]); ctx.lineTo(s[0] + 4, s[1]); ctx.moveTo(s[0], s[1] - 4); ctx.lineTo(s[0], s[1] + 4); }
    ctx.stroke();
  }

  function label(p, text, dy = 18) {
    const s = W2S(p);
    ctx.font = '12px ' + (col('--mono', 'monospace'));
    const w = ctx.measureText(text).width;
    ctx.fillStyle = C.bg;
    ctx.fillRect(s[0] + 12, s[1] + dy - 13, w + 10, 18);
    ctx.strokeStyle = C.border;
    ctx.lineWidth = 1;
    ctx.strokeRect(s[0] + 12.5, s[1] + dy - 12.5, w + 9, 17);
    ctx.fillStyle = C.text;
    ctx.fillText(text, s[0] + 17, s[1] + dy);
  }

  /** Önizleme varlıkları (araç sürerken) */
  function previewEnts() {
    const m = S.snap ? S.snap.p : S.mouse;
    const D = S.draft;
    const out = [];
    const t = S.tool;
    if (t === 'line' && D.length) out.push(SK.mkLine(D[D.length - 1], m));
    else if (t === 'arc3') {
      if (D.length === 1) out.push(SK.mkLine(D[0], m));
      else if (D.length === 2) { const a = SK.arc3(D[0], D[1], m); if (a) out.push({ type: 'arc', ...a }); else out.push(SK.mkLine(D[0], D[1])); }
    } else if (t === 'arcc') {
      if (D.length === 1) out.push({ type: 'circle', c: D[0], r: SK.dist(D[0], m), _guide: true }, SK.mkLine(D[0], m));
      else if (D.length === 2) { const a = arcCentre(D[0], D[1], m); if (a) out.push(a); }
    } else if (t === 'circle' && D.length === 1) out.push({ type: 'circle', c: D[0], r: SK.dist(D[0], m) });
    else if (t === 'rect' && D.length === 1) out.push(...SK.rectEnts(D[0], m));
    else if (t === 'rectc' && D.length === 1) { const v = [m[0] - D[0][0], m[1] - D[0][1]]; out.push(...SK.rectEnts([D[0][0] - v[0], D[0][1] - v[1]], m)); }
    else if (t === 'polygon' && D.length === 1 && SK.dist(D[0], m) > 0) out.push(...SK.polygonEnts(D[0], m, S.opts.sides));
    else if (t === 'slot') {
      if (D.length === 1) out.push({ ...SK.mkLine(D[0], m), _guide: true });
      else if (D.length === 2) {
        const r = perpDist(D[0], D[1], m);
        out.push({ ...SK.mkLine(D[0], D[1]), _guide: true });
        if (r > 1e-12) out.push(...SK.slotEnts(D[0], D[1], r));
      }
    } else if (t === 'ellipse') {
      if (D.length === 1) out.push({ ...SK.mkLine(D[0], m), _guide: true });
      else if (D.length === 2) {
        const rx = SK.dist(D[0], D[1]), ry = perpDist(D[0], D[1], m);
        out.push({ ...SK.mkLine(D[0], D[1]), _guide: true });
        if (rx > 1e-12 && ry > 1e-12) out.push(SK.ellipseEnt(D[0], rx, ry, SK.angOf(D[0], D[1])));
      }
    }
    else if (t === 'spline' && D.length) out.push({ type: 'spline', pts: D.concat([m]), closed: false });
    return out;
  }

  /** m noktasının a–b doğrusuna dik uzaklığı (0'sa b'ye uzaklığı) */
  function perpDist(a, b, m) {
    const dx = b[0] - a[0], dy = b[1] - a[1], l = Math.hypot(dx, dy);
    if (!(l > 1e-12)) return SK.dist(a, m);
    const d = Math.abs(((m[0] - a[0]) * dy - (m[1] - a[1]) * dx) / l);
    return d > 1e-12 ? d : SK.dist(b, m);
  }

  function arcCentre(c, s, m) {
    const r = SK.dist(c, s);
    if (!(r > 0) || SK.dist(c, m) === 0) return null;
    const a0 = SK.angOf(c, s), a1 = SK.angOf(c, m);
    if (Math.abs(SK.mod360(a1 - a0)) < 1e-9) return null;
    return S.arcAcc >= 0 ? { type: 'arc', c: c.slice(), r, a0, a1 } : { type: 'arc', c: c.slice(), r, a0: a1, a1: a0 };
  }

  /** Taşı / döndür / ayna önizlemesi: seçili varlıkların dönüşmüş hayaletleri */
  function ghostEnts() {
    const ids = [...S.sel];
    if (!ids.length) return [];
    const tmp = { ents: clone(ids.map(ent).filter(Boolean)), eseq: 0, tess: S.sk.tess };
    const m = S.snap ? S.snap.p : S.mouse;
    try {
      if (S.tool === 'move' && S.draft.length === 1) SK.transformEnts(tmp, ids, { dx: m[0] - S.draft[0][0], dy: m[1] - S.draft[0][1] });
      else if (S.tool === 'rotate' && S.draft.length === 2) {
        const c = S.draft[0];
        SK.transformEnts(tmp, ids, { rot: SK.angOf(c, m) - SK.angOf(c, S.draft[1]), cx: c[0], cy: c[1] });
      } else if (S.tool === 'mirror' && S.hover && !S.sel.has(S.hover) && ent(S.hover) && ent(S.hover).type === 'line' && !S.shift) {
        tmp.ents.push(clone(ent(S.hover)));
        SK.mirror(tmp, ids, S.hover, false);
        tmp.ents = tmp.ents.filter((e) => e.id !== S.hover);
      } else return [];
    } catch { return []; }
    return tmp.ents;
  }

  /** Kırpma önizlemesi: imlecin altındaki silinecek parça (çokgen) */
  function trimPiece(e, p) {
    if (!e || e.type === 'point' || e.type === 'spline') return null;
    const xs = [];
    for (const o of ents()) if (o !== e && o.type !== 'point') for (const X of SK.intersectEnts(e, o, S.sk.tess)) xs.push(X);
    const arcPts = (c, r, from, sw) => { const n = Math.max(2, Math.ceil(sw / 4)); return Array.from({ length: n + 1 }, (_, i) => SK.pol(c, r, from + (sw * i) / n)); };
    if (e.type === 'line') {
      const ts = [0, 1, ...xs.map((X) => SK.paramOf(e, X)).filter((t) => t > 1e-9 && t < 1 - 1e-9)].sort((a, b) => a - b);
      const tq = Math.max(0, Math.min(1, SK.paramOf(e, p)));
      for (let i = 0; i + 1 < ts.length; i++) if (tq >= ts[i] && tq <= ts[i + 1]) return [SK.pointAt(e, ts[i]), SK.pointAt(e, ts[i + 1])];
      return null;
    }
    if (e.type === 'arc') {
      const sw = SK.sweepOf(e);
      const ts = [0, sw, ...xs.map((X) => SK.paramOf(e, X)).filter((t) => t > 1e-9 && t < sw - 1e-9)].sort((a, b) => a - b);
      let tq = SK.paramOf(e, p);
      if (tq > sw) tq = tq - sw < 360 - tq ? sw : 0;
      for (let i = 0; i + 1 < ts.length; i++) if (tq >= ts[i] && tq <= ts[i + 1]) return arcPts(e.c, e.r, e.a0 + ts[i], ts[i + 1] - ts[i]);
      return null;
    }
    const as = [...new Set(xs.map((X) => Math.round(SK.angOf(e.c, X) * 1e9) / 1e9))].sort((a, b) => a - b);
    if (as.length < 2) return arcPts(e.c, e.r, 0, 360);
    const aq = SK.angOf(e.c, p);
    for (let i = 0; i < as.length; i++) {
      const a = as[i], b = i + 1 < as.length ? as[i + 1] : as[0] + 360;
      const q = aq < a ? aq + 360 : aq;
      if (q >= a && q <= b) return arcPts(e.c, e.r, a, b - a);
    }
    return null;
  }

  /** Ölçü çizimi (consdraw.dimGeometry sonucu); id verilirse yazı kutusu tıklama için kaydedilir */
  function drawDim(g, colr, id) {
    ctx.strokeStyle = colr; ctx.fillStyle = colr; ctx.lineWidth = 1; ctx.setLineDash([]);
    ctx.beginPath();
    for (const [a, b] of g.lines) { const p = W2S(a), q = W2S(b); ctx.moveTo(p[0], p[1]); ctx.lineTo(q[0], q[1]); }
    for (const A of g.arcs) {
      const c = W2S(A.c), s = W2S(SK.pol(A.c, A.r, A.a0));
      ctx.moveTo(s[0], s[1]);
      ctx.arc(c[0], c[1], A.r * V.s, -A.a0 * RAD, -A.a1 * RAD, true);
    }
    ctx.stroke();
    for (const ar of g.arrows) {
      const t = W2S(ar.p), d = [ar.d[0], -ar.d[1]];          // ekranda y ters
      const b = [t[0] - d[0] * 9, t[1] - d[1] * 9], n = [-d[1] * 3.2, d[0] * 3.2];
      ctx.beginPath(); ctx.moveTo(t[0], t[1]); ctx.lineTo(b[0] + n[0], b[1] + n[1]); ctx.lineTo(b[0] - n[0], b[1] - n[1]); ctx.closePath(); ctx.fill();
    }
    if (!g.at) return;
    const s = W2S(g.at);
    ctx.font = '12px ' + col('--mono', 'monospace');
    const w = ctx.measureText(g.text).width + 8;
    ctx.globalAlpha = 0.85; ctx.fillStyle = C.bg; ctx.fillRect(s[0] - w / 2, s[1] - 9, w, 18); ctx.globalAlpha = 1;
    ctx.fillStyle = colr; ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
    ctx.fillText(g.text, s[0], s[1] + 1);
    ctx.textAlign = 'left'; ctx.textBaseline = 'alphabetic';
    if (id) S.hits.push({ id, x: s[0] - w / 2, y: s[1] - 9, w, h: 18, dim: true });
  }

  /** Ölçüler ve geometrik kısıt simgeleri (simgeler bağlandıkları noktanın sağ üstünde, aynı noktadakiler yan yana) */
  function drawCons(bad) {
    S.hits = [];
    const list = consList();
    if (!list.length) return;
    const px = 1 / V.s;
    for (const c of list) {
      if (!(KC.CTYPES[c.type] || {}).dim) continue;
      const g = dimGeometry(S.sk, c, px);
      if (!g) continue;
      const on = S.csel.has(c.id) || S.chover === c.id;
      drawDim(g, on ? C.sel : bad.has(c.id) ? C.danger : c.driving === false ? C.faint : C.dimc, c.id);
    }
    if (!S.opts.showCons) return;
    const slots = new Map();
    ctx.font = '11px ' + col('--mono', 'monospace');
    ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
    for (const c of list) {
      const T = KC.CTYPES[c.type];
      if (!T || T.dim) continue;
      for (const a of glyphAnchors(S.sk, c)) {
        const s = W2S(a);
        const key = `${Math.round(s[0] / 6)},${Math.round(s[1] / 6)}`;
        const n = slots.get(key) || 0;
        slots.set(key, n + 1);
        const x = Math.round(s[0] + 7 + n * 17), y = Math.round(s[1] - 23);
        const on = S.csel.has(c.id) || S.chover === c.id;
        const fg = on ? C.sel : bad.has(c.id) ? C.danger : C.cons;
        ctx.globalAlpha = 0.85; ctx.fillStyle = C.bg; ctx.fillRect(x, y, 15, 15); ctx.globalAlpha = 1;
        ctx.strokeStyle = fg; ctx.lineWidth = 1; ctx.strokeRect(x + 0.5, y + 0.5, 14, 14);
        ctx.fillStyle = fg; ctx.fillText(T.sym, x + 7.5, y + 8);
        S.hits.push({ id: c.id, x, y, w: 15, h: 15 });
      }
    }
    ctx.textAlign = 'left'; ctx.textBaseline = 'alphabetic';
  }

  function draw() {
    const dpr = V.dpr;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.fillStyle = C.bg;
    ctx.fillRect(0, 0, V.w, V.h);
    drawGrid();
    // gövde yüzü düzleminde açılan taslakta o yüzün yansıtılan kenarları (yakalanabilir kılavuz)
    if (S.sk.refEdges && S.sk.refEdges.length) {
      ctx.strokeStyle = C.ref;
      ctx.lineWidth = 1.25;
      ctx.setLineDash([5, 4]);
      ctx.beginPath();
      for (const seg of S.sk.refEdges) {
        if (!seg || seg.length !== 2) continue;
        const a = W2S(seg[0]), b = W2S(seg[1]);
        ctx.moveTo(a[0], a[1]); ctx.lineTo(b[0], b[1]);
      }
      ctx.stroke();
      ctx.setLineDash([]);
    }
    const an = analysis();
    // bölgeler (tek–çift dolgu)
    an.regions.forEach((rg, i) => {
      ctx.beginPath();
      polyPath(an.loops[rg.outer].pts, true);
      for (const hI of rg.holes) polyPath(an.loops[hI].pts, true);
      ctx.fillStyle = rg.bad ? C.regBad : (S.hiRegion === rg.id ? C.regHi : C.reg);
      ctx.fill('evenodd');
      void i;
    });
    // varlıklar (kısıtlı taslakta: tam tanımlılar yeşil, çelişen kısıtların varlıkları kırmızı)
    const selC = C.sel;
    const dof = dofInfo();
    const bad = badCons();
    const badEnts = new Set();
    for (const c of consList()) if (bad.has(c.id)) for (const id of KC.constraintRefsEnts(c)) badEnts.add(id);
    const hk = S.chover && consById(S.chover);
    const hiEnts = new Set(hk ? KC.constraintRefsEnts(hk) : []);
    for (const q of S.pick.concat(S.hoverPick ? [S.hoverPick] : [])) if (q.kind !== 'P' && q.ref.e) hiEnts.add(q.ref.e);
    for (const e of ents()) {
      const sel = S.sel.has(e.id);
      const hov = S.hover === e.id || hiEnts.has(e.id);
      const c = sel ? selC : badEnts.has(e.id) ? C.danger : dof && dof.fullEnts.has(e.id) ? C.ok : e.cons ? C.cons : C.text;
      strokeEnt(e, hov && !sel ? C.accent : c, sel ? 2.6 : hov ? 2.4 : 1.6, e.cons ? [7, 5] : null);
    }
    // uç noktalar
    ctx.fillStyle = C.dim;
    for (const e of ents()) {
      const en = SK.ends(e);
      if (!en) continue;
      for (const q of en) { const s = W2S(q); ctx.fillRect(s[0] - 2, s[1] - 2, 4, 4); }
    }
    // sorunlar: açık uç (kırmızı halka), dallanma (turuncu halka), kesişme (kırmızı ×)
    ctx.lineWidth = 2;
    for (const p of an.openEnds) { const s = W2S(p); ctx.strokeStyle = C.danger; ctx.beginPath(); ctx.arc(s[0], s[1], 7, 0, 2 * Math.PI); ctx.stroke(); }
    for (const p of an.branches) { const s = W2S(p); ctx.strokeStyle = C.warn; ctx.beginPath(); ctx.arc(s[0], s[1], 8, 0, 2 * Math.PI); ctx.stroke(); }
    for (const p of an.crossings) {
      const s = W2S(p);
      ctx.strokeStyle = C.danger; ctx.beginPath(); ctx.moveTo(s[0] - 6, s[1] - 6); ctx.lineTo(s[0] + 6, s[1] + 6); ctx.moveTo(s[0] - 6, s[1] + 6); ctx.lineTo(s[0] + 6, s[1] - 6); ctx.stroke();
    }
    // seçili varlıkların tutamakları
    for (const id of S.sel) {
      const e = ent(id);
      if (!e) continue;
      for (const [k, q] of SK.handlesOf(e, true)) {
        const s = W2S(q);
        ctx.fillStyle = C.bg; ctx.strokeStyle = selC; ctx.lineWidth = 1.5;
        if (k === 'c') { ctx.beginPath(); ctx.arc(s[0], s[1], 4, 0, 2 * Math.PI); ctx.fill(); ctx.stroke(); }
        else { ctx.fillRect(s[0] - 4, s[1] - 4, 8, 8); ctx.strokeRect(s[0] - 4, s[1] - 4, 8, 8); }
      }
    }
    if (S.hoverV && S.tool === 'select' && !S.drag) {
      const s = W2S(S.hoverV.p);
      ctx.strokeStyle = C.accent; ctx.lineWidth = 2; ctx.beginPath(); ctx.arc(s[0], s[1], 7, 0, 2 * Math.PI); ctx.stroke();
    }
    drawCons(bad);
    // kısıt / ölçü aracı seçimleri: noktalar halka, eksenler kalın
    for (const q of S.pick.concat(S.hoverPick && S.inside ? [S.hoverPick] : [])) {
      ctx.strokeStyle = S.pick.includes(q) ? selC : C.accent; ctx.lineWidth = 2;
      if (q.kind === 'P') { const s = W2S(q.p); ctx.beginPath(); ctx.arc(s[0], s[1], 7, 0, 2 * Math.PI); ctx.stroke(); }
      else if (q.ref.o) {
        ctx.beginPath();
        if (q.ref.o === 'x') { ctx.moveTo(0, V.oy); ctx.lineTo(V.w, V.oy); } else { ctx.moveTo(V.ox, 0); ctx.lineTo(V.ox, V.h); }
        ctx.stroke();
      }
    }
    if (S.tool === 'dim' && S.pick.length && S.inside) {   // ölçü önizlemesi: yazı imleçte
      const c = dimOf(S.pick, S.mouse);
      if (c) {
        const g = dimGeometry(S.sk, { ...c, pos: posFrom(c, S.mouse), value: KC.measure(S.sk, c) }, 1 / V.s);
        if (g) drawDim(g, C.accent, null);
      }
    }
    // araç önizlemesi
    if (S.inside || S.draft.length) {
      for (const e of previewEnts()) strokeEnt(e, C.accent, 1.6, e._guide ? [3, 4] : [6, 4]);
      for (const e of ghostEnts()) strokeEnt(e, C.accent, 1.8, [5, 4]);
      for (const q of S.draft) marker(q, 'end', C.accent);
      const m = S.snap ? S.snap.p : S.mouse;
      const D = S.draft;
      if (D.length && ['line', 'circle', 'polygon', 'arcc', 'rect', 'rectc', 'slot', 'ellipse', 'move'].includes(S.tool)) {
        const a = D[D.length - 1];
        if (S.tool === 'rect' || S.tool === 'rectc') label(m, `${fmt(Math.abs(m[0] - a[0]) * (S.tool === 'rectc' ? 2 : 1), 5)} × ${fmt(Math.abs(m[1] - a[1]) * (S.tool === 'rectc' ? 2 : 1), 5)}`);
        else if (S.tool === 'arcc' && D.length === 2) label(m, `${fmt(SK.mod360((S.arcAcc >= 0 ? 1 : -1) * (SK.angOf(D[0], m) - SK.angOf(D[0], D[1]))), 5)}°`);
        else if (S.tool === 'slot' && D.length === 2) label(m, `R ${fmt(perpDist(D[0], D[1], m), 5)}`);
        else if (S.tool === 'ellipse' && D.length === 2) label(m, `${fmt(SK.dist(D[0], D[1]), 5)} × ${fmt(perpDist(D[0], D[1], m), 5)}`);
        else label(m, `${fmt(SK.dist(a, m), 5)}   ${fmt(SK.angOf(a, m), 4)}°`);
      }
      if (S.tool === 'rotate' && D.length === 2) label(m, `${fmt(SK.mod360(SK.angOf(D[0], m) - SK.angOf(D[0], D[1])), 5)}°`);
      if ((S.tool === 'fillet' || S.tool === 'chamfer') && S.inside) {
        const c = SK.findCorner(S.sk, S.mouse, tolW() * 1.6);
        if (c) { const s = W2S(c.p); ctx.strokeStyle = C.accent; ctx.lineWidth = 2; ctx.beginPath(); ctx.arc(s[0], s[1], 9, 0, 2 * Math.PI); ctx.stroke(); }
      }
      if (S.tool === 'trim' && S.hover) {
        const P = trimPiece(ent(S.hover), S.mouse);
        if (P) { ctx.beginPath(); polyPath(P, false); ctx.strokeStyle = C.danger; ctx.lineWidth = 3.5; ctx.stroke(); }
      }
      if (S.snap && S.snap.t && S.inside) {
        marker(S.snap.p, S.snap.t, S.snap.t === 'grid' ? C.dim : C.sel);
        if ((S.snap.t === 'h' || S.snap.t === 'v') && D.length) {
          const a = W2S(D[D.length - 1]), b = W2S(S.snap.p);
          ctx.strokeStyle = C.ok; ctx.lineWidth = 1; ctx.setLineDash([2, 4]);
          ctx.beginPath(); ctx.moveTo(a[0], a[1]); ctx.lineTo(b[0], b[1]); ctx.stroke(); ctx.setLineDash([]);
        }
      }
    }
    // kutu seçimi
    if (S.drag && S.drag.type === 'box' && S.drag.moved) {
      const a = S.drag.sp, b = S.mouseS;
      const crossing = b[0] < a[0];
      ctx.fillStyle = crossing ? 'rgba(63,185,80,0.10)' : 'rgba(59,158,255,0.10)';
      ctx.strokeStyle = crossing ? C.ok : C.accent;
      ctx.lineWidth = 1; ctx.setLineDash(crossing ? [5, 4] : []);
      ctx.fillRect(Math.min(a[0], b[0]), Math.min(a[1], b[1]), Math.abs(b[0] - a[0]), Math.abs(b[1] - a[1]));
      ctx.strokeRect(Math.min(a[0], b[0]) + 0.5, Math.min(a[1], b[1]) + 0.5, Math.abs(b[0] - a[0]), Math.abs(b[1] - a[1]));
      ctx.setLineDash([]);
    }
  }

  // --- durum çubuğu ---------------------------------------------------------------------------------
  function updateStatus() {
    const stage = S.tool === 'select' ? '' : String(S.tool === 'line' || S.tool === 'spline' ? Math.min(S.draft.length, 1) : S.draft.length);
    let key = S.tool === 'select' ? 'select' : `${S.tool}${stage}`;
    if (S.tool === 'arc3') key = `arc3${S.draft.length}`;
    if (SEL_TOOLS.includes(S.tool) && !S.sel.size) key = `${S.tool}0`;
    if (['fillet', 'chamfer', 'trim', 'offset', 'mirror', 'point'].includes(S.tool) || CONS_TOOLS[S.tool]) key = `${S.tool}0`;
    if (S.tool === 'dim') key = `dim${Math.min(S.pick.length, 2)}`;
    if (S.tool === 'select' && hasK()) key = 'selectc';
    hintEl.textContent = HINTS[key] || HINTS[`${S.tool}0`] || '';
    const dof = dofInfo();
    dofEl.textContent = dofText(dof, true);
    dofEl.className = `sk-dof ${dofClass(dof)}`;
    const m = S.snap ? S.snap.p : S.mouse;
    xEl.textContent = fmt(m[0], 6);
    yEl.textContent = fmt(m[1], 6);
    gridEl.textContent = fmt(gridStep(), 3);
    snapEl.textContent = S.snap && S.snap.t && S.inside ? SNAP_LABEL[S.snap.t] || '' : '';
  }

  // --- araç tıklamaları ------------------------------------------------------------------------------
  function toggleSel(id) {
    if (!id) return;
    if (S.sel.has(id)) S.sel.delete(id); else S.sel.add(id);
    drawSide();
    render();
  }

  function clickPoint(p, ev = {}, snap = null) {
    const t = S.tool;
    const D = S.draft;
    const same = (a, b) => SK.dist(a, b) <= 1e-12 * Math.max(1, Math.abs(a[0]) + Math.abs(a[1]));
    if (t === 'line') {
      if (!D.length) { D.push(p); S.draftSnap = [snap]; return; }
      const last = D[D.length - 1];
      if (same(last, p)) return;
      const s0 = S.draftSnap[D.length - 1];
      mutate(() => {
        const ln = addNew(SK.mkLine(last, p));
        // otomatik kısıt: yatay/dikey yakalama, merkeze yakalanan uç
        const auto = [];
        if (snap && (snap.t === 'h' || snap.t === 'v')) auto.push({ type: snap.t === 'h' ? 'horizontal' : 'vertical', refs: [{ e: ln.id }] });
        if (s0 && s0.t === 'centre' && s0.ref) auto.push({ type: 'coincident', refs: [{ e: ln.id, k: 'a' }, s0.ref] });
        if (snap && snap.t === 'centre' && snap.ref) auto.push({ type: 'coincident', refs: [{ e: ln.id, k: 'b' }, snap.ref] });
        autoCons(auto);
      });
      if (D.length >= 2 && SK.dist(p, D[0]) <= SK.mergeTol(ents())) { S.draft = []; S.draftSnap = []; return; }
      D.push(p);
      S.draftSnap.push(snap);
      return;
    }
    if (t === 'arc3') {
      if (D.length < 2) { if (!D.length || !same(D[0], p)) D.push(p); return; }
      const a = SK.arc3(D[0], D[1], p);
      if (!a) { toast('Üç nokta aynı doğru üzerinde: yay çizilemez', 'warn'); return; }
      mutate(() => addNew({ type: 'arc', ...a }));
      S.draft = [];
      return;
    }
    if (t === 'arcc') {
      if (D.length < 2) { if (!D.length || !same(D[0], p)) { D.push(p); S.arcAcc = 0; S.arcPrev = null; } return; }
      const a = arcCentre(D[0], D[1], p);
      if (!a) return;
      mutate(() => addNew(a));
      S.draft = [];
      return;
    }
    if (t === 'circle' || t === 'polygon' || t === 'rect' || t === 'rectc') {
      if (!D.length) { D.push(p); return; }
      const c = D[0];
      if (same(c, p)) return;
      if (t === 'circle') mutate(() => addNew({ type: 'circle', c: c.slice(), r: SK.dist(c, p) }));
      else if (t === 'polygon') mutate(() => SK.polygonEnts(c, p, S.opts.sides).forEach(addNew));
      else if (t === 'rect') {
        if (Math.abs(p[0] - c[0]) < 1e-12 || Math.abs(p[1] - c[1]) < 1e-12) { toast('Dikdörtgenin genişliği ya da yüksekliği sıfır', 'warn'); return; }
        mutate(() => autoRect(SK.rectEnts(c, p).map(addNew)));
      } else {
        const v = [p[0] - c[0], p[1] - c[1]];
        if (Math.abs(v[0]) < 1e-12 || Math.abs(v[1]) < 1e-12) { toast('Dikdörtgenin genişliği ya da yüksekliği sıfır', 'warn'); return; }
        mutate(() => autoRect(SK.rectEnts([c[0] - v[0], c[1] - v[1]], p).map(addNew)));
      }
      S.draft = [];
      return;
    }
    if (t === 'slot') {
      if (D.length < 2) { if (!D.length || !same(D[0], p)) D.push(p); return; }
      const r = perpDist(D[0], D[1], p);
      if (!(r > 1e-12)) { toast('Yuva yarıçapı sıfır olamaz', 'warn'); return; }
      mutate(() => {
        const made = SK.slotEnts(D[0], D[1], r).map(addNew);
        if (made.length === 4) {
          const [l1, a2, l2, a1] = made;
          autoCons([
            { type: 'parallel', refs: [{ e: l1.id }, { e: l2.id }] },
            { type: 'equal', refs: [{ e: a1.id }, { e: a2.id }] },
            { type: 'tangent', refs: [{ e: l1.id }, { e: a2.id }] },
            { type: 'tangent', refs: [{ e: l2.id }, { e: a2.id }] },
            { type: 'tangent', refs: [{ e: l2.id }, { e: a1.id }] },
            { type: 'tangent', refs: [{ e: l1.id }, { e: a1.id }] },
          ]);
        }
      });
      S.draft = [];
      return;
    }
    if (t === 'ellipse') {
      if (D.length < 2) { if (!D.length || !same(D[0], p)) D.push(p); return; }
      const rx = SK.dist(D[0], D[1]), ry = perpDist(D[0], D[1], p);
      if (!(rx > 1e-12 && ry > 1e-12)) { toast('Elips yarı eksenleri sıfır olamaz', 'warn'); return; }
      mutate(() => addNew(SK.ellipseEnt(D[0], rx, ry, SK.angOf(D[0], D[1]))));
      S.draft = [];
      return;
    }
    if (t === 'spline') {
      if (D.length >= 3 && SK.dist(p, D[0]) <= Math.max(SK.mergeTol(ents()), 1e-12)) { finishSpline(true); return; }
      if (D.length && same(D[D.length - 1], p)) return;
      D.push(p);
      return;
    }
    if (t === 'point') { mutate(() => addNew({ type: 'point', p: p.slice() })); return; }
    if (t === 'move' || t === 'rotate') {
      if (ev.shiftKey || !S.sel.size) { toggleSel(hitEnt(S.mouse)); return; }
      D.push(p);
      const ids = [...S.sel];
      if (t === 'move' && D.length === 2) {
        const made = mutate(() => xform(ids, () => SK.transformEnts(S.sk, ids, { dx: D[1][0] - D[0][0], dy: D[1][1] - D[0][1] }, S.opts.copy), S.opts.copy));
        if (Array.isArray(made) && S.opts.copy) { S.sel = new Set(made); drawSide(); }
        S.draft = [];
      } else if (t === 'rotate' && D.length === 3) {
        const c = D[0];
        const made = mutate(() => xform(ids, () => SK.transformEnts(S.sk, ids, { rot: SK.angOf(c, D[2]) - SK.angOf(c, D[1]), cx: c[0], cy: c[1] }, S.opts.copy), S.opts.copy));
        if (Array.isArray(made) && S.opts.copy) { S.sel = new Set(made); drawSide(); }
        S.draft = [];
      } else if (t === 'rotate' && D.length === 2 && same(D[0], D[1])) D.pop();
    }
  }

  /** Dikdörtgenin kenarlarına yatay/dikey (otomatik kısıt) */
  function autoRect(lines) {
    autoCons(lines.map((ln) => ({ type: Math.abs(ln.a[1] - ln.b[1]) <= Math.abs(ln.a[0] - ln.b[0]) ? 'horizontal' : 'vertical', refs: [{ e: ln.id }] })));
  }

  function finishSpline(closed) {
    const D = S.draft;
    if (D.length >= 2) mutate(() => addNew({ type: 'spline', pts: D.map((q) => q.slice()), closed: !!closed && D.length >= 3 }));
    S.draft = [];
    render();
  }

  /** Sağ tık / Esc / Enter: zinciri bitir ya da yarım işlemi bırak */
  function finishOrCancel(enter = false) {
    if (S.vbox) { closeValueBox(); return true; }
    if (S.pick.length) { S.pick = []; updateStatus(); render(); return true; }
    if (S.tool === 'spline' && S.draft.length >= 2) { finishSpline(false); return true; }
    if (S.draft.length) { S.draft = []; updateStatus(); render(); return true; }
    if (enter) return false;
    return false;
  }

  function clickTool(ev) {
    const t = S.tool;
    const w = S.mouse;
    if (t === 'fillet' || t === 'chamfer') {
      const c = SK.findCorner(S.sk, w, tolW() * 1.6);
      if (!c) { toast('Burada tam iki çizgi/yayın buluştuğu bir köşe yok', 'warn', 2500); return; }
      const made = mutate(() => {
        const before = clone(S.sk);
        const m = t === 'fillet' ? SK.fillet(S.sk, c, S.opts.r) : SK.chamfer(S.sk, c, S.opts.d);
        KC.keepCorner(before, S.sk, c);       // köşeye bağlı ölçüler "sanal köşe" noktasına taşınır
        if (t === 'fillet' && m && m.id) autoCons([c.a.id, c.b.id].map((id) => ({ type: 'tangent', refs: [{ e: id }, { e: m.id }] })));
        return m;
      });
      if (made && made.id) { S.sel = new Set([made.id]); drawSide(); }
      return;
    }
    if (t === 'trim') {
      const id = hitEnt(w);
      if (!id) return;
      mutate(() => { const before = clone(S.sk); const r = SK.trim(S.sk, id, w); KC.afterTrim(before, S.sk, id); return r; });
      S.hover = null;
      return;
    }
    if (CONS_TOOLS[t]) {
      const q = pickAt(w);
      if (!q || S.pick.some((x) => sameRef(x.ref, q.ref))) return;
      const m = patMatch(t, [...S.pick, q].map((x) => x.kind));
      if (m === 'no') { toast(HINTS[`${t}0`], 'info', 3000); return; }
      S.pick.push(q);
      if (m === 'full') { const list = [consOf(t, S.pick)]; S.pick = []; applyCons(list); }
      return;
    }
    if (t === 'dim') {
      const hk = hitCons(S.mouseS);
      if (hk && hk.dim) { S.pick = []; openValueBox(hk.id); return; }
      const P = S.pick;
      const q = pickAt(w, { axes: P.length === 1 });
      if (q && P.length < 2) {
        if (P.some((x) => sameRef(x.ref, q.ref))) return;
        if (P.length && !dimPairOk(P[0], q)) { toast('Bu ikisi arasında ölçü yok: nokta–nokta, nokta–çizgi, nokta–daire ya da çizgi–çizgi seçin', 'info', 3500); return; }
        if (!P.length && q.ref.o && q.kind !== 'P') return;
        P.push(q);
        return;
      }
      if (!q && P.length) { placeDim(w); return; }
      if (q && P.length >= 2) toast('Ölçüyü yerleştirmek için boş bir yere tıklayın', 'info', 2000);
      return;
    }
    if (t === 'offset') {
      const id = hitEnt(w, (e) => !e.cons);
      if (!id) return;
      const made = mutate(() => SK.offsetLoop(S.sk, id, S.opts.off));
      if (Array.isArray(made)) { S.sel = new Set(made); drawSide(); }
      return;
    }
    if (t === 'mirror') {
      const id = hitEnt(w);
      if (!id) { if (!ev.shiftKey) { S.sel.clear(); drawSide(); render(); } return; }
      const e = ent(id);
      if (ev.shiftKey || !S.sel.size || S.sel.has(id) || e.type !== 'line') { toggleSel(id); return; }
      const ids = [...S.sel];
      const made = mutate(() => xform(ids, () => SK.mirror(S.sk, ids, id, S.opts.keep), S.opts.keep, { mirrored: true, axis: id }));
      if (Array.isArray(made)) { S.sel = new Set(made); drawSide(); render(); }
    }
  }

  function typedPoint(text) {
    const s = String(text || '').trim();
    if (!s) return;
    const D = S.draft;
    const last = D.length ? D[D.length - 1] : null;
    let p = null;
    let m;
    if ((m = /^@\s*([^<]+)<\s*(.+)$/.exec(s))) {
      const L = evalNum(m[1]), A = evalNum(m[2]);
      if (isFinite(L) && isFinite(A)) { const b = last || [0, 0]; p = [b[0] + L * SK.cosd(A), b[1] + L * SK.sind(A)]; }
    } else {
      const rel = s.startsWith('@');
      const parts = s.replace(/^@/, '').trim().split(/[\s;]+|,\s+/).filter(Boolean);
      if (parts.length === 2) {
        const x = evalNum(parts[0]), y = evalNum(parts[1]);
        if (isFinite(x) && isFinite(y)) { const b = rel ? (last || [0, 0]) : [0, 0]; p = [b[0] + x, b[1] + y]; }
      } else if (parts.length === 1 && last) {
        const L = evalNum(parts[0]);
        let dir = [S.mouse[0] - last[0], S.mouse[1] - last[1]];
        if (!(Math.hypot(dir[0], dir[1]) > 0)) dir = [1, 0];          // imleç noktanın üstündeyse +x yönü
        const l = Math.hypot(dir[0], dir[1]);
        if (isFinite(L)) p = [last[0] + (L * dir[0]) / l, last[1] + (L * dir[1]) / l];
      }
    }
    if (!p) { toast('Koordinat anlaşılamadı. Örnekler: "0.5 0.2", "@0.1 0", "@0.25<30", ya da tek sayı (uzunluk / yarıçap)', 'warn', 6000); return; }
    if (!DRAW_TOOLS.includes(S.tool) && !(SEL_TOOLS.includes(S.tool) && S.tool !== 'mirror' && S.sel.size)) setTool('line');
    clickPoint(p);
    coordIn.value = '';
    updateStatus();
    render();
  }

  // --- seçim işlemleri --------------------------------------------------------------------------------
  function delSel() {
    if (!S.sel.size) return;
    const del = new Set(S.sel);
    mutate(() => { S.sk.ents = S.sk.ents.filter((e) => !del.has(e.id)); });
    S.sel.clear();
    drawSide();
  }

  function toggleCons() {
    if (!S.sel.size) { S.opts.cons = !S.opts.cons; drawSide(); toast(S.opts.cons ? 'Yeni varlıklar yardımcı olarak çizilecek' : 'Yeni varlıklar normal çizilecek', 'info', 2000); return; }
    const list = [...S.sel].map(ent).filter(Boolean);
    const on = !list.every((e) => e.cons);
    mutate(() => { for (const e of list) { if (on) e.cons = true; else delete e.cons; } });
  }

  function chainOf(id) {
    const tol = SK.mergeTol(ents());
    const out = new Set([id]);
    const q = [id];
    while (q.length) {
      const e = ent(q.pop());
      const en = e && SK.ends(e);
      if (!en) continue;
      for (const o of ents()) {
        if (out.has(o.id)) continue;
        const eo = SK.ends(o);
        if (eo && en.some((a) => eo.some((b) => SK.dist(a, b) <= tol))) { out.add(o.id); q.push(o.id); }
      }
    }
    return out;
  }

  /** Varlığın sayısal düzenlemesi: uçları değişince çakışık komşu uçlar da taşınır (bağlantı korunur). */
  function editEnt(id, fn) {
    mutate(() => {
      const e = ent(id);
      if (!e) return;
      const tol = SK.mergeTol(ents());
      const before = SK.handlesOf(e, false).map(([k, p]) => ({ k, others: SK.refsAt(S.sk, p, tol, { centres: false }).filter((r) => r.id !== e.id) }));
      fn(e);
      const after = new Map(SK.handlesOf(e, false));
      for (const b of before) { const q = after.get(b.k); if (q) for (const r of b.others) SK.setRef(S.sk, r, q); }
      if (hasK()) S.sk = solveEdit(S.sk, [id]);   // kısıtlı taslak: düzenlenen varlık yazıldığı gibi, gerisi uyar
    });
  }

  // --- yan panel ------------------------------------------------------------------------------------
  function sec(title, ...kids) { return h('div.sk-sec', h('div.sk-sec-title', title), ...kids); }
  const vec2 = (p, onSet) => h('span.sk-vec', numIn(p[0], (v) => onSet([v, p[1]]), { title: 'x' }), numIn(p[1], (v) => onSet([p[0], v]), { title: 'y' }));

  function drawSide() {
    const keepScroll = side.scrollTop;
    clear(side);
    // araç seçenekleri
    const t = S.tool;
    const opt = [];
    if (DRAW_TOOLS.includes(t)) opt.push(row('Yardımcı olarak çiz', toggle(S.opts.cons, (v) => { S.opts.cons = v; }), 'Yardımcı varlıklar profile girmez; döndürme ekseni ya da süpürme yolu olarak kullanılabilir (X)'));
    if (t === 'polygon') opt.push(row('Kenar sayısı', numIn(S.opts.sides, (v) => { S.opts.sides = Math.max(3, Math.min(64, Math.round(v))); drawSide(); render(); })));
    if (t === 'fillet') opt.push(row('Yarıçap', numIn(S.opts.r, (v) => { S.opts.r = Math.abs(v); }), null, { unit: 'm' }));
    if (t === 'chamfer') opt.push(row('Mesafe', numIn(S.opts.d, (v) => { S.opts.d = Math.abs(v); }), 'Köşeden her iki kenar boyunca', { unit: 'm' }));
    if (t === 'offset') opt.push(row('Mesafe', numIn(S.opts.off, (v) => { S.opts.off = v; }), 'Pozitif: döngünün dışına, negatif: içine', { unit: 'm' }));
    if (t === 'mirror') opt.push(row('Asılları koru', toggle(S.opts.keep, (v) => { S.opts.keep = v; }), 'Kapalıysa varlıklar aynalanıp yerinden taşınır'));
    if (t === 'move' || t === 'rotate') {
      opt.push(row('Kopyala', toggle(S.opts.copy, (v) => { S.opts.copy = v; }), 'Açıkken asıllar yerinde kalır, kopyalar eklenir'));
      if (t === 'move') {
        opt.push(row('Öteleme (dx dy)', vec2([S.opts.dx, S.opts.dy], (v) => { S.opts.dx = v[0]; S.opts.dy = v[1]; drawSide(); }), null, { unit: 'm' }));
        opt.push(h('div.btn-row', btn('Seçiliyi ötele', () => applyNumeric(), { small: true, disabled: !S.sel.size })));
      } else {
        opt.push(row('Açı', numIn(S.opts.rot, (v) => { S.opts.rot = v; }), 'Saat yönü tersine pozitif', { unit: '°' }));
        opt.push(row('Merkez (x y)', vec2([S.opts.cx, S.opts.cy], (v) => { S.opts.cx = v[0]; S.opts.cy = v[1]; drawSide(); }), null, { unit: 'm' }));
        opt.push(h('div.btn-row', btn('Seçiliyi döndür', () => applyNumeric(), { small: true, disabled: !S.sel.size })));
      }
    }
    const toolTitle = (TOOLS.find((x) => x && x.id === t) || {}).title || '';
    side.appendChild(sec('Araç', h('div.sk-tool-name', toolTitle), ...(opt.length ? [h('div.form', ...opt)] : [])));
    if (S.sk.refEdges && S.sk.refEdges.length) {
      side.appendChild(sec('Yüz referansı',
        h('div.faint', `Seçili gövde yüzünden ${S.sk.refEdges.length} referans kenar yansıtıldı (köşelere ve orta noktalara yakalanır).`),
        h('div.btn-row',
          btn('Yardımcı çizgiye kopyala', () => mutate(() => {
            for (const seg of S.sk.refEdges) if (seg && seg.length === 2) SK.addEnt(S.sk, SK.mkLine(seg[0], seg[1], true));
          }), { small: true, title: 'Yansıtılan yüz kenarlarını ölçü/kısıt bağlanabilen yardımcı çizgilere çevirir' }),
          btn('Referansı temizle', () => mutate(() => { delete S.sk.refEdges; }), { small: true, ghost: true }))));
    }

    // seçim
    const ids = [...S.sel].filter((id) => ent(id));
    const sb = h('div.form');
    if (!ids.length) sb.appendChild(h('div.muted', 'Seçili varlık yok. Düzenlemek için bir varlığa tıklayın.'));
    else if (ids.length > 1) {
      sb.appendChild(h('div.kv', h('span', 'Seçili varlık'), h('span', String(ids.length))));
      sb.appendChild(h('div.btn-row',
        btn('Yardımcı yap / kaldır', () => toggleCons(), { small: true, icon: 'skCons' }),
        btn('Sil', () => delSel(), { small: true, icon: 'trash', danger: true })));
    } else {
      const e = ent(ids[0]);
      sb.appendChild(h('div.kv', h('span', 'Kimlik'), h('span', e.id), h('span', 'Tür'), h('span', TYPE_LABEL[e.type] || e.type)));
      const set = (fn) => editEnt(e.id, fn);
      // sabitlenmiş tutamağın koordinatı değişmez; uzunluk / yarıçap / çap alanları o büyüklüğü süren ölçüyü değiştirir
      const setAt = (k, fn) => (v) => { if (isFixed(e.id, k)) { fixWarn(); drawSide(); return; } set((x) => fn(x, v)); };
      const gLen = KC.governing(S.sk, e.id, 'length');
      const gRad = KC.governing(S.sk, e.id, 'radius');
      const setR = (r) => { if (!(r > 0)) return; if (gRad) setDim(gRad.id, gRad.type === 'diameter' ? 2 * r : r); else set((x) => { x.r = r; }); };
      const dimTip = 'Bu büyüklüğü bir ölçü sürüyor: değer ölçüye yazılır ve taslak yeniden çözülür';
      if (e.type === 'line') {
        const L = SK.dist(e.a, e.b), A = SK.angOf(e.a, e.b);
        sb.append(
          row('Başlangıç (x y)', vec2(e.a, setAt('a', (x, v) => { x.a = v; })), null, { unit: 'm' }),
          row('Bitiş (x y)', vec2(e.b, setAt('b', (x, v) => { x.b = v; })), null, { unit: 'm' }),
          row('Uzunluk', numIn(L, (v) => { if (!(v > 0)) return; if (gLen) setDim(gLen.id, v); else set((x) => { x.b = [x.a[0] + v * SK.cosd(A), x.a[1] + v * SK.sind(A)]; }); }), gLen ? dimTip : 'Başlangıç sabit kalır', { unit: 'm' }),
          row('Açı', numIn(A, (v) => set((x) => { x.b = [x.a[0] + L * SK.cosd(v), x.a[1] + L * SK.sind(v)]; })), 'x ekseninden saat yönü tersine; başlangıç sabit', { unit: '°' }));
      } else if (e.type === 'arc') {
        sb.append(
          row('Merkez (x y)', vec2(e.c, setAt('c', (x, v) => { x.c = v; })), 'Yay bütünüyle taşınır', { unit: 'm' }),
          row('Yarıçap', numIn(e.r, setR), gRad ? dimTip : null, { unit: 'm' }),
          row('Başlangıç açısı', numIn(e.a0, (v) => set((x) => { x.a0 = SK.mod360(v); })), null, { unit: '°' }),
          row('Bitiş açısı', numIn(e.a1, (v) => set((x) => { x.a1 = SK.mod360(v); })), 'Yay başlangıçtan bitişe saat yönü tersine gider', { unit: '°' }),
          h('div.kv', h('span', 'Süpürme açısı'), h('span', `${fmt(SK.sweepOf(e), 6)}°`)));
      } else if (e.type === 'circle') {
        sb.append(
          row('Merkez (x y)', vec2(e.c, setAt('c', (x, v) => { x.c = v; })), null, { unit: 'm' }),
          row('Yarıçap', numIn(e.r, setR), gRad ? dimTip : null, { unit: 'm' }),
          row('Çap', numIn(2 * e.r, (v) => setR(v / 2)), gRad ? dimTip : null, { unit: 'm' }));
      } else if (e.type === 'point') {
        sb.append(row('Konum (x y)', vec2(e.p, setAt('p', (x, v) => { x.p = v; })), null, { unit: 'm' }));
      } else if (e.type === 'spline') {
        const ta = h('textarea.inp.sk-pts', { rows: 4, spellcheck: false }, (e.pts || []).map((q) => `(${fnum(q[0])} ${fnum(q[1])})`).join(' '));
        ta.addEventListener('change', () => {
          const P = parsePoints(ta.value);
          if (P.length < 2) { toast('Eğri için en az 2 nokta gerekli', 'warn'); return; }
          set((x) => { x.pts = P; if (P.length < 3) x.closed = false; });
        });
        sb.append(row('Noktalar (x y)…', ta, 'Eğri bu noktalardan geçer'),
          row('Kapalı', toggle(!!e.closed, (v) => set((x) => { x.closed = v && x.pts.length >= 3; }))));
      }
      sb.append(
        row('Yardımcı', toggle(!!e.cons, (v) => set((x) => { if (v) x.cons = true; else delete x.cons; })), 'Profile girmez; eksen / yol / kılavuz olarak kullanılır'),
        h('div.btn-row', btn('Sil', () => delSel(), { small: true, icon: 'trash', danger: true })));
    }
    // seçime uygulanabilen kısıtlar adlarıyla (araç simgesini bilmeden): Kimlik / sayı satırının hemen altında
    const can = ids.length ? applicableCons(selPicks()) : [];
    if (can.length) {
      sb.insertBefore(h('div.sk-cons-add', h('span.faint', 'Kısıt ekle:'),
        ...can.map((id) => btn(CONS_TOOLS[id].label, () => { if (!fromSelection(id)) toast(REASON.invalid, 'warn'); },
          { small: true, ghost: true, title: HINTS[`${id}0`] || '' }))), sb.children[1] || null);
    }
    side.appendChild(sec('Seçim', sb));

    // kısıtlar: tanımlılık, liste (tek varlık seçiliyse onunkiler), ölçü değeri, silme
    if (hasK() || CONS_TOOLS[t] || t === 'dim') {
      const dof = dofInfo();
      const kb = h('div.stack');
      kb.appendChild(h('div.sk-dofline', { class: dofClass(dof) }, dofText(dof)));
      const one = ids.length === 1 ? ids[0] : null;
      const list = consList().filter((c) => !one || KC.constraintRefsEnts(c).includes(one));
      const bad = badCons();
      if (list.length) {
        const cl = h('div.sk-list.sk-clist');
        for (const c of list.slice(0, 400)) {
          const T = KC.CTYPES[c.type] || { label: c.type, sym: '?' };
          const unit = c.type === 'angle' ? '°' : '';
          const val = !T.dim ? null
            : c.driving === false ? h('span.mono.faint', `(${fnum(+KC.measure(S.sk, c).toPrecision(6))}${unit})`)
              : h('span.sk-cval', numIn(c.value, (v, expr) => setDim(c.id, v, expr), { title: scope && scope.size ? 'Ölçü değeri: ifade ya da model parametresi yazılabilir (0.5/2, 2*pi*0.1, D/2)' : 'Ölçü değeri (ifade yazılabilir: 0.5/2, 2*pi*0.1)', expr: c.expr || null, parse: parseDim }), unit ? h('span.faint', unit) : null);
          const r = h('div.sk-li', { class: `${S.csel.has(c.id) ? 'sel' : ''} ${bad.has(c.id) ? 'bad' : ''}` },
            h('span.sk-csym', T.sym), h('span', T.label), T.dim && c.driving === false ? h('span.badge', 'referans') : null,
            h('span.grow'), val,
            iconBtn('trash', 'Kısıtı sil', () => delCons([c.id]), { size: 14 }));
          r.addEventListener('click', (ev) => {
            if (ev.target.closest('input,button')) return;
            if (ev.shiftKey || ev.ctrlKey) { if (S.csel.has(c.id)) S.csel.delete(c.id); else S.csel.add(c.id); } else S.csel = new Set([c.id]);
            drawSide(); render();
          });
          r.addEventListener('mouseenter', () => { S.chover = c.id; render(); });
          r.addEventListener('mouseleave', () => { S.chover = null; render(); });
          cl.appendChild(r);
        }
        kb.appendChild(cl);
      } else kb.appendChild(h('div.muted', one ? 'Seçili varlığa bağlı kısıt yok.' : 'Kısıt yok. Araç çubuğundaki kısıt ve ölçü araçlarıyla ekleyin.'));
      if (S.csel.size) kb.appendChild(h('div.btn-row', btn('Seçili kısıtları sil', () => delCons([...S.csel]), { small: true, icon: 'trash', danger: true })));
      side.appendChild(sec('Kısıtlar', kb));
    }

    // profil durumu
    const an = analysis();
    const pb = h('div.stack');
    const nCons = ents().filter((e) => e.cons).length;
    pb.appendChild(h('div.kv',
      h('span', 'Kapalı bölge'), h('span', String(an.regions.length)),
      h('span', 'Döngü'), h('span', String(an.loops.length)),
      h('span', 'Varlık'), h('span', String(ents().length - nCons)),
      h('span', 'Yardımcı varlık'), h('span', String(nCons))));
    if (an.err) pb.appendChild(h('div.error-box', an.err));
    if (an.openEnds.length) pb.appendChild(h('div.warn-box', 'Açık uç var: profil kapanmıyor (kırmızı halkalar). Uçları birleştirin ya da açık çizgileri yardımcı yapın.'));
    if (an.branches.length) pb.appendChild(h('div.warn-box', 'Dallanma: bir noktada ikiden çok kenar buluşuyor (turuncu halkalar). Fazla kenarı kırpın ya da yardımcı yapın.'));
    if (an.crossings.length) pb.appendChild(h('div.error-box', 'Kenarlar kesişiyor: profil kendini kesiyor (kırmızı ×). Kırp aracıyla fazlalıkları silin.'));
    if (!an.regions.length && !an.openEnds.length && ents().length) pb.appendChild(h('div.info-box', 'Kapalı bölge yok. Çekme / döndürme için kapalı bir profil çizin; süpürme yolu ve eksenler açık olabilir.'));
    for (const rg of an.regions) {
      const r = h('div.sk-region', { class: rg.bad ? 'bad' : '' },
        h('span.mono', rg.id), h('span.grow'),
        rg.holes.length ? h('span.faint', 'delik') : null, rg.holes.length ? h('span.mono', String(rg.holes.length)) : null,
        h('span.faint', 'Alan [m²]'), h('span.mono', fmt(rg.area, 5)));
      r.addEventListener('mouseenter', () => { S.hiRegion = rg.id; render(); });
      r.addEventListener('mouseleave', () => { S.hiRegion = null; render(); });
      pb.appendChild(r);
    }
    side.appendChild(sec('Profil', pb));

    // çözünürlük
    const ts = S.sk.tess || SK.TESS_DEFAULT;
    const setT = (fn) => mutate(() => { S.sk.tess = { ...SK.TESS_DEFAULT, ...(S.sk.tess || {}) }; fn(S.sk.tess); });
    side.appendChild(sec('Eğri çözünürlüğü',
      h('div.form',
        row('Yöntem', select([['n', 'Tam çember başına segment'], ['tol', 'Kiriş toleransı']], ts.mode || 'n', (v) => setT((x) => { x.mode = v; }))),
        ts.mode === 'tol'
          ? row('Tolerans', numIn(ts.tol, (v) => { if (v > 0) setT((x) => { x.tol = v; }); }), 'Yay ile kirişi arasındaki en büyük uzaklık', { unit: 'm' })
          : row('Segment', numIn(ts.n, (v) => { if (v >= 3) setT((x) => { x.n = Math.round(v); }); }), 'Tam çember bu kadar kenarla çokgenleşir; yaylar açılarıyla orantılı'),
        h('div.faint', 'Geometri tam saklanır; çokgenleştirme yalnızca katı oluşturulurken uygulanır.'))));

    // varlık listesi
    const lst = h('div.sk-list');
    for (const e of ents().slice(0, 400)) {
      const r = h('div.sk-li', { class: S.sel.has(e.id) ? 'sel' : '' },
        h('span.mono', e.id), h('span', TYPE_LABEL[e.type] || e.type), e.cons ? h('span.badge', 'yardımcı') : null);
      r.addEventListener('click', (ev) => { if (ev.shiftKey || ev.ctrlKey) toggleSel(e.id); else { S.sel = new Set([e.id]); drawSide(); render(); } });
      r.addEventListener('mouseenter', () => { S.hover = e.id; render(); });
      r.addEventListener('mouseleave', () => { S.hover = null; render(); });
      lst.appendChild(r);
    }
    side.appendChild(sec('Varlıklar', h('div.faint', 'Kimlikler, katının yan yüz adlarında kullanılır (ör. çekme1_e3).'), lst));
    side.scrollTop = keepScroll;
    undoB.disabled = !S.hist.length;
    redoB.disabled = !S.fut.length;
  }

  function applyNumeric() {
    const ids = [...S.sel];
    if (!ids.length) return;
    const o = S.opts;
    const tr = S.tool === 'move' ? { dx: o.dx, dy: o.dy } : { rot: o.rot, cx: o.cx, cy: o.cy };
    const made = mutate(() => xform(ids, () => SK.transformEnts(S.sk, ids, tr, o.copy), o.copy));
    if (Array.isArray(made) && o.copy) { S.sel = new Set(made); drawSide(); }
  }

  // --- içe aktarma ------------------------------------------------------------------------------------
  function addImported(list) {
    if (!list.length) { toast('Eklenecek varlık bulunamadı', 'warn'); return; }
    const made = mutate(() => list.map((e) => addNew(e).id));
    if (Array.isArray(made)) { S.sel = new Set(made); drawSide(); fit(); }
  }

  function pointsDialog() {
    const ta = h('textarea.inp.sk-pts', { rows: 6, spellcheck: false, placeholder: '(0 0) (1 0) (1 0.5) (0 0.5)' });
    let closed = true;
    modal({
      title: 'Noktalardan çoklu çizgi',
      body: h('div.form',
        h('div.faint', '"(x y) (x y) …" biçiminde nokta listesi (eski profil biçimi). Ardışık noktalar çizgiyle birleştirilir.'),
        ta,
        row('Kapalı (son nokta ilkine bağlanır)', toggle(closed, (v) => { closed = v; }))),
      actions: [{ label: 'Vazgeç' }, { label: 'Ekle', primary: true, onClick: () => {
        const P = parsePoints(ta.value);
        if (P.length < 2) { toast('En az 2 nokta gerekli', 'warn'); return false; }
        addImported(SK.polylineEnts(P, closed && P.length >= 3));
        return true;
      } }],
    });
  }

  function dxfDialog(text, fname) {
    let scale = 1;
    let list = [];
    try { list = SK.parseDXF(text, 1); } catch (e) { toast(e.message, 'error'); return; }
    if (!list.length) { toast('DXF dosyasında desteklenen varlık bulunamadı (LINE, ARC, CIRCLE, LWPOLYLINE, POLYLINE, SPLINE; ASCII)', 'warn', 6000); return; }
    const [mn, mx] = SK.sketchBBox(list);
    modal({
      title: 'DXF içe aktar',
      body: h('div.form',
        h('div.kv', h('span', 'Dosya'), h('span', fname), h('span', 'Varlık'), h('span', String(list.length)),
          h('span', 'Boyut (dosya biriminde)'), h('span', `${fmt(mx[0] - mn[0], 5)} × ${fmt(mx[1] - mn[1], 5)}`)),
        row('Dosyanın birimi', select([['1', 'metre (m)'], ['0.001', 'milimetre (mm)'], ['0.01', 'santimetre (cm)'], ['0.0254', 'inç (in)']], '1', (v) => { scale = Number(v); }),
          'Taslak metre cinsindendir; değerler bu çarpanla ölçeklenir')),
      actions: [{ label: 'Vazgeç' }, { label: 'İçe aktar', primary: true, onClick: () => { addImported(SK.parseDXF(text, scale)); return true; } }],
    });
  }

  // --- kapatma ------------------------------------------------------------------------------------------
  function close() {
    closeValueBox();
    window.removeEventListener('keydown', onKey, true);
    window.removeEventListener('keyup', onKeyUp, true);
    ro.disconnect();
    if (S.raf) cancelAnimationFrame(S.raf);
    root.remove();
    onClose && onClose();
  }
  function finish() {
    const an = analysis();
    try { onSave && onSave(clone(S.sk)); } catch (e) { toast(e.message, 'error'); return; }
    if (an.crossings.length) toast('Taslak kaydedildi, ancak profil kendini kesiyor: katı oluşturulamayabilir', 'warn', 5000);
    close();
  }
  async function cancel() {
    if (JSON.stringify(S.sk) !== startJson && !await confirmDialog('Taslaktaki değişiklikler kaydedilmeden kapatılsın mı?', { ok: 'Kaydetmeden kapat', danger: true })) return;
    close();
  }

  // --- fare -------------------------------------------------------------------------------------------
  const spOf = (ev) => { const r = cv.getBoundingClientRect(); return [ev.clientX - r.left, ev.clientY - r.top]; };

  cv.addEventListener('contextmenu', (e) => e.preventDefault());
  // değer kutusu bu tıklamayla açıldıysa tıklamanın varsayılan işi odağı kutudan almasın
  cv.addEventListener('mousedown', (e) => { if (S.vbox) e.preventDefault(); });
  cv.addEventListener('pointerenter', () => { S.inside = true; render(); });
  cv.addEventListener('pointerleave', () => { S.inside = false; S.hover = null; S.hoverV = null; updateStatus(); render(); });
  cv.addEventListener('wheel', (ev) => {
    ev.preventDefault();
    const sp = spOf(ev);
    const w = S2W(sp[0], sp[1]);
    const f = Math.exp(-Math.sign(ev.deltaY) * Math.min(Math.abs(ev.deltaY), 120) / 120 * 0.2);
    V.s = Math.min(1e9, Math.max(1e-6, V.s * f));
    V.ox = sp[0] - w[0] * V.s;
    V.oy = sp[1] + w[1] * V.s;
    S.snapCache = null;
    updateStatus();
    render();
  }, { passive: false });

  cv.addEventListener('pointerdown', (ev) => {
    try { cv.setPointerCapture(ev.pointerId); } catch { /* yapay olay */ }
    if (S.vbox) closeValueBox();       // başka yere tıklamak açık değer kutusunu kapatır (değer değişmez)
    if (document.activeElement && document.activeElement !== document.body && side.contains(document.activeElement)) document.activeElement.blur();
    const sp = spOf(ev);
    S.mouseS = sp; S.mouse = S2W(sp[0], sp[1]); S.shift = ev.shiftKey; S.alt = ev.altKey;
    if (ev.button === 1 || ev.button === 2) { S.drag = { type: 'pan', sp, ox: V.ox, oy: V.oy, moved: false, button: ev.button }; return; }
    if (ev.button !== 0) return;
    const t = S.tool;
    if (t === 'select') {
      const hk = hitCons(sp);           // kısıt simgesi / ölçü yazısı
      if (hk) {
        if (ev.shiftKey || ev.ctrlKey) { if (S.csel.has(hk.id)) S.csel.delete(hk.id); else S.csel.add(hk.id); }
        else { S.csel = new Set([hk.id]); S.sel.clear(); }
        if (hk.dim) S.drag = { type: 'label', sp, id: hk.id, before: JSON.stringify(S.sk), moved: false };
        drawSide(); render();
        return;
      }
      const hd = hitHandle(S.mouse);
      if (hd) {
        S.drag = { type: 'handle', sp, refs: hd.refs, p0: hd.p.slice(), before: JSON.stringify(S.sk), moved: false, excl: new Set(hd.refs.map((r) => r.id)), owner: hd.refs[0].id, shift: ev.shiftKey, cons: hasK() };
        return;
      }
      const id = hitEnt(S.mouse);
      if (id) {
        const was = S.sel.has(id);
        if (ev.shiftKey || ev.ctrlKey) { toggleSel(id); return; }
        if (!was) { S.sel = new Set([id]); S.csel.clear(); drawSide(); }
        const ids = [...S.sel];
        const tol = SK.mergeTol(ents());
        const follow = [];
        for (const sid of ids) {
          const e = ent(sid);
          for (const [, p] of SK.handlesOf(e, false)) for (const r of SK.refsAt(S.sk, p, tol, { centres: false })) if (!S.sel.has(r.id)) follow.push({ r, p0: p.slice() });
        }
        const g = snapAt(sp, new Set(ids));
        S.drag = { type: 'move', sp, ids, follow, base: g.p, before: JSON.stringify(S.sk), snap0: clone(S.sk.ents), moved: false, clickId: id, was, cons: hasK() };
        render();
        return;
      }
      S.drag = { type: 'box', sp, moved: false, shift: ev.shiftKey || ev.ctrlKey };
      return;
    }
    if (DRAW_TOOLS.includes(t) || ((t === 'move' || t === 'rotate') && S.sel.size && !ev.shiftKey)) {
      const g = S.snap && S.inside ? S.snap : snapAt(sp);
      clickPoint(g.p.slice(), ev, g);
    } else if (t === 'move' || t === 'rotate') clickPoint(null, ev);
    else clickTool(ev);
    updateStatus();
    render();
  });

  cv.addEventListener('pointermove', (ev) => {
    const sp = spOf(ev);
    S.mouseS = sp; S.mouse = S2W(sp[0], sp[1]); S.shift = ev.shiftKey; S.alt = ev.altKey;
    S.inside = true;
    const d = S.drag;
    if (d) {
      const moved = Math.hypot(sp[0] - d.sp[0], sp[1] - d.sp[1]) > 3;
      if (d.type === 'pan') {
        if (moved) d.moved = true;
        V.ox = d.ox + sp[0] - d.sp[0]; V.oy = d.oy + sp[1] - d.sp[1];
        S.snapCache = null;
      } else if (d.type === 'handle') {
        if (moved) d.moved = true;
        if (d.moved) {
          const g = snapAt(sp, d.excl);
          S.snap = g;
          if (d.cons) {     // kısıtlı taslak: son geçerli çözümden imlece doğru çöz; çözüm yoksa yerinde kal
            if (!d.start) d.start = JSON.parse(d.before);      // çakışıklık grupları sürükleme başındaki taslaktan
            const r = KC.solve(S.sk, { drag: d.refs.map((q) => ({ ref: { e: q.id, k: q.k }, to: g.p })), joinFrom: d.start });
            if (r.ok) S.sk = r.params;
          } else {
            S.sk = JSON.parse(d.before);
            for (const r of d.refs) SK.setRef(S.sk, r, g.p);
          }
          changed(true);
        }
      } else if (d.type === 'move') {
        if (moved) d.moved = true;
        if (d.moved) {
          const g = snapAt(sp, new Set(d.ids));
          S.snap = g;
          const dx = g.p[0] - d.base[0], dy = g.p[1] - d.base[1];
          if (d.cons) {     // seçili varlıkların bütün tutamakları ötelenmiş yerlerine; bağlı uçlar çözücüyle izler
            const drag = [];
            for (const e0 of d.snap0) if (d.ids.includes(e0.id)) for (const [k, p] of SK.handlesOf(e0, true)) drag.push({ ref: { e: e0.id, k }, to: [p[0] + dx, p[1] + dy] });
            if (!d.start) d.start = JSON.parse(d.before);
            const r = KC.solve(S.sk, { drag, joinFrom: d.start });
            if (r.ok) S.sk = r.params;
          } else {
            S.sk.ents = clone(d.snap0);
            SK.transformEnts(S.sk, d.ids, { dx, dy });
            for (const f of d.follow) SK.setRef(S.sk, f.r, [f.p0[0] + dx, f.p0[1] + dy]);
          }
          changed(true);
        }
      } else if (d.type === 'label') {
        if (moved) d.moved = true;
        const c = d.moved && consById(d.id);
        const off = c && posFrom(c, S.mouse);
        if (off) { c.pos = off; changed(true); }
      } else if (d.type === 'box') {
        if (moved) d.moved = true;
      }
      updateStatus();
      render();
      return;
    }
    const t = S.tool;
    if (t === 'arcc' && S.draft.length === 2) {
      const a = SK.angOf(S.draft[0], S.mouse);
      if (S.arcPrev === null) S.arcPrev = SK.angOf(S.draft[0], S.draft[1]);
      let da = a - S.arcPrev;
      if (da > 180) da -= 360; else if (da < -180) da += 360;
      S.arcAcc += da;
      S.arcPrev = a;
    }
    S.snap = DRAW_TOOLS.includes(t) || ((t === 'move' || t === 'rotate') && S.sel.size) ? snapAt(sp) : null;
    S.hover = t === 'select' || ['trim', 'offset', 'mirror'].includes(t) || ((t === 'move' || t === 'rotate') && (!S.sel.size || ev.shiftKey)) ? hitEnt(S.mouse) : null;
    S.hoverV = t === 'select' ? hitHandle(S.mouse) : null;
    if (S.hoverV) S.hover = null;
    const hk = t === 'select' || t === 'dim' ? hitCons(sp) : null;
    S.chover = hk ? hk.id : null;
    if (hk) { S.hover = null; S.hoverV = null; }
    S.hoverPick = !hk && (CONS_TOOLS[t] || t === 'dim') ? pickAt(S.mouse, { axes: t !== 'dim' || S.pick.length === 1 }) : null;
    cv.style.cursor = t === 'select' ? (hk && hk.dim ? 'move' : S.hoverV ? 'move' : S.hover || hk ? 'pointer' : 'default') : hk ? 'pointer' : 'crosshair';
    updateStatus();
    render();
  });

  cv.addEventListener('pointerup', (ev) => {
    const d = S.drag;
    S.drag = null;
    if (!d) return;
    const sp = spOf(ev);
    if (d.type === 'pan') {
      if (!d.moved && d.button === 2) finishOrCancel();
    } else if (d.type === 'handle' || d.type === 'move' || d.type === 'label') {
      if (d.type === 'label' && !d.moved) { /* tıklama: seçim zaten yapıldı */ } else if (d.moved) {
        if (JSON.stringify(S.sk) !== d.before) { S.hist.push(d.before); if (S.hist.length > 300) S.hist.shift(); S.fut = []; }
        changed();
      } else if (d.type === 'handle') {
        if (d.shift) toggleSel(d.owner); else { S.sel = new Set([d.owner]); drawSide(); }
      } else if (d.was && S.sel.size > 1) { S.sel = new Set([d.clickId]); drawSide(); }
      S.snap = null;
    } else if (d.type === 'box') {
      if (!d.moved) { if (!d.shift && (S.sel.size || S.csel.size)) { S.sel.clear(); S.csel.clear(); drawSide(); } }
      else {
        const a = S2W(d.sp[0], d.sp[1]), b = S2W(sp[0], sp[1]);
        const crossing = sp[0] < d.sp[0];
        const mn = [Math.min(a[0], b[0]), Math.min(a[1], b[1])], mx = [Math.max(a[0], b[0]), Math.max(a[1], b[1])];
        const hit = ents().filter((e) => SK.entInBox(e, mn, mx, crossing, S.sk.tess)).map((e) => e.id);
        if (!d.shift) { S.sel = new Set(hit); S.csel.clear(); } else for (const id of hit) S.sel.add(id);
        drawSide();
      }
    }
    updateStatus();
    render();
  });

  cv.addEventListener('dblclick', () => {
    if (S.tool === 'spline') { finishSpline(false); return; }
    if (S.tool === 'select') {
      const hk = hitCons(S.mouseS);
      if (hk) { if (hk.dim) openValueBox(hk.id); return; }
      const id = hitEnt(S.mouse);
      if (id) { S.sel = chainOf(id); drawSide(); render(); }
    }
  });

  // --- klavye -----------------------------------------------------------------------------------------
  function onKeyUp(e) { S.alt = e.altKey; S.shift = e.shiftKey; }
  function onKey(e) {
    if (document.querySelector('.modal-back')) return;
    const tgt = e.target;
    if (tgt && tgt.closest && tgt.closest('input,textarea,select')) return;
    S.alt = e.altKey; S.shift = e.shiftKey;
    const k = e.key.toLowerCase();
    const ctrl = e.ctrlKey || e.metaKey;
    let used = true;
    if (ctrl && k === 'z' && !e.shiftKey) undo();
    else if (ctrl && (k === 'y' || (k === 'z' && e.shiftKey))) redo();
    else if (ctrl && k === 'a') { S.sel = new Set(ents().map((x) => x.id)); drawSide(); render(); }
    else if (ctrl) used = false;
    else if (k === 'escape') {
      if (S.drag) { if (S.drag.before) { S.sk = JSON.parse(S.drag.before); changed(); } S.drag = null; }
      else if (!finishOrCancel()) { if (S.tool !== 'select') setTool('select'); else if (S.sel.size || S.csel.size) { S.sel.clear(); S.csel.clear(); drawSide(); render(); } }
    } else if (k === 'enter') finishOrCancel(true);
    else if (k === 'delete' || k === 'backspace') { if (S.csel.size) delCons([...S.csel]); if (S.sel.size) delSel(); }
    else if (k === 'home') fit();
    else if (k === 'x') toggleCons();
    else if (k === 'g') { S.opts.grid = !S.opts.grid; gridT.classList.toggle('on', S.opts.grid); render(); }
    else if (e.key === 'Alt' || e.key === 'Shift') used = false;
    else {
      const t = TOOLS.find((x) => x && x.key === k);
      if (t) chooseTool(t.id); else used = false;
    }
    if (used) e.preventDefault();
    e.stopPropagation();
    updateStatus();
    render();
  }
  window.addEventListener('keydown', onKey, true);
  window.addEventListener('keyup', onKeyUp, true);

  const ro = new ResizeObserver(() => resize());
  ro.observe(wrap);
  resize();
  setTool('select');
  fit();
  return { close, root };
}
