// CAD paneli: primitifler, profil çekme/döndürme, STL içe aktarma, boolean işlemleri (∪ − ∩), dizi,
// dönüşümler, yüzey bölgeleri (yama adları) ve constant/triSurface'e kapalı STL olarak dışa aktarma.
import { api } from '../api.js';
import { S, scope, refreshSummary } from '../store.js';
import { h, btn, icon, iconBtn, section, toast, confirmDialog, promptDialog, input, row, select, toggle, fmt, clear, menu, empty, modal } from '../ui.js';
import { scene, refreshTree, pickPoint } from '../scene.js';
import { navigate } from '../actions.js';
import {
  KINDS, OPS, FACE_LABELS, Evaluator, newModel, newNode, byId, parentOf, topLevel, removeNode, dissolve, regionName,
  facesOf, parsePoints, formatPoints, toMesh, toSTL, word, namedMesh, tagName, faceLabel, setFaceName,
  bounds, addTunnel, scaleMesh, groupOf, GROUP_LABELS, parseTag,
  sketches, sketchUsers, deleteBlockers, legacyToSketch, isSketch, isSketchFeature, sketchRefs,
  isPartition, regionsOf, regionSurface, regionExport, toPartition, toSubtract, cloneSubtree, partInfo, setPart, pieceId, descendants, isInterfaceTag,
  isFillet, placement, filletDefaultName,
} from '../cad/model.js';
import { transform } from '../cad/kernel.js';
import { edgesOf } from '../cad/fillet.js';
import { analyze, planeLabel, sketchCurves, newSketchParams, sketchBBox, tessEnt, isClosedEnt } from '../cad/sketch.js';
import { openSketcher } from '../cad/sketcher.js';
import * as KC from '../cad/constraints.js';
import { t as tx } from '../i18n.js';

const PALETTE = [[0.86, 0.60, 0.28], [0.42, 0.72, 0.62], [0.78, 0.48, 0.70], [0.55, 0.65, 0.92], [0.92, 0.78, 0.38], [0.62, 0.80, 0.40], [0.90, 0.50, 0.45]];
const SEL = [0.25, 0.62, 1.0];
const SKC = [1.0, 0.58, 0.22];       // taslak eğrileri (3B)
const FSEL = [1.0, 0.84, 0.18];      // seçili yüz (sınır adlandırma)
const NAME_PAL = [[0.86, 0.60, 0.28], [0.42, 0.72, 0.62], [0.78, 0.48, 0.70], [0.62, 0.80, 0.40], [0.55, 0.50, 0.85], [0.40, 0.75, 0.85], [0.85, 0.55, 0.60]];
const QUICK_NAMES = ['inlet', 'outlet', 'walls', 'sides', 'symmetry', 'top', 'bottom'];

/** Yama adına göre sabit renk (inlet mavi, outlet kırmızı, duvar gri — Sınır Koşulları paneliyle aynı) */
function nameColor(name) {
  const n = String(name).toLowerCase();
  if (/inlet|inflow|giris/.test(n)) return [0.30, 0.58, 0.96];
  if (/outlet|outflow|cikis/.test(n)) return [0.93, 0.45, 0.38];
  if (/wall|duvar/.test(n)) return [0.70, 0.72, 0.76];
  if (/sym/.test(n)) return [0.55, 0.80, 0.55];
  let hsh = 0;
  for (let i = 0; i < n.length; i++) hsh = (hsh * 31 + n.charCodeAt(i)) >>> 0;
  return NAME_PAL[hsh % NAME_PAL.length];
}
const css = (c) => `rgb(${c.map((x) => Math.round(x * 255)).join(',')})`;
const ECAND = [0.30, 0.36, 0.46];    // radyus kenar seçimi: seçilebilir kenar
const ESEL = [1.0, 0.50, 0.12];      // seçili kenar
/** Yuvarlak sayı (ilk ölçü önerileri için): 0.0437 → 0.04 */
const niceNum = (v) => { if (!(v > 0) || !isFinite(v)) return 1; const e = 10 ** Math.floor(Math.log10(v)); return Math.round(v / e) * e; };
/** Kenarın (iki yüz etiketi) sırasız anahtarı: fillet.js edgesOf ile aynı ("a#b", a < b) */
const pairKey = (e) => (e.a < e.b ? `${e.a}#${e.b}` : `${e.b}#${e.a}`);
const ROLE = { target: [0.95, 0.78, 0.30], union: [0.35, 0.80, 0.45], subtract: [0.95, 0.35, 0.30], intersect: [0.45, 0.62, 1.0], pattern: [0.75, 0.55, 0.95] };
// bölge renkleri: akışkanlar mavi tonları, katılar sıcak tonlar (aynı türden birden çok bölge ayırt edilsin)
const FLUID_PAL = [[0.36, 0.62, 0.94], [0.30, 0.78, 0.86], [0.52, 0.56, 0.95], [0.35, 0.72, 0.70]];
const SOLID_PAL = [[0.84, 0.60, 0.34], [0.72, 0.72, 0.76], [0.88, 0.48, 0.42], [0.78, 0.70, 0.40], [0.70, 0.55, 0.80]];
const KIND_LABEL = { fluid: 'akışkan', solid: 'katı' };
/** Model birimi etiketi: ölçü alanları ve alan / hacim değerleri model biriminde gösterilir (STL her zaman metre yazılır) */
const unitOf = () => (ST.model && ST.model.unit === 'mm' ? 'mm' : 'm');
/** Vakanın çözücüsü çok bölgeli mi? Sunucu dönüştürme gereğine çözücüye bakarak karar verir; panel de aynısını yapar
 *  (constant/regionProperties'i olup çözücüsü başka olan vaka dönüştürme penceresine gider). */
const chtApp = () => /^chtMultiRegion(Simple)?Foam$/.test((S.summary && S.summary.application) || '');
function regionColor(kind, k) { const pal = kind === 'fluid' ? FLUID_PAL : SOLID_PAL; return pal[k % pal.length]; }
const IFACE_COL = [0.74, 0.46, 0.88];      // bölge arayüzleri
/** Bölge kimliği → renk (aynı türden bölgeler sırayla farklı ton alır) */
function regionColors(R) {
  const out = new Map();
  let kf = 0, ks = 0;
  if (R) for (const r of R.regions) out.set(r.id, regionColor(r.kind, r.kind === 'fluid' ? kf++ : ks++));
  return out;
}
const OTHER_GROUPS = ['patches', 'geometry', 'features', 'slice', 'glyphs', 'post', 'sets', 'helpers'];
const ADD = ['box', 'cylinder', 'sphere', 'cone', 'torus', 'tube', 'bend', 'wedge'];

// --- değerlendirme işçisi (Web Worker) ---------------------------------------------------------------
// Ağır modeller (ör. büyük STL + boolean) arayüzü dondurmasın diye hesap işçide yapılır; sonuç ana iş parçacığının
// önbelleğine konur ve doRedraw anında çizer. Worker açılamazsa eşzamanlı çalışmaya düşülür.
const WK = { w: null, id: 0, busy: false, dirty: false, failed: false, sent: new Map(), chipT: null, deb: null, t0: 0, cancelled: null };
let HOOK = null;     // etkin panelin { redraw, chip, ST } geri çağrıları

function wkSpawn() {
  if (WK.failed) return null;
  if (WK.w) return WK.w;
  try {
    const w = new Worker(new URL('../cad/worker.js', import.meta.url), { type: 'module' });
    w.onmessage = (e) => wkDone(e.data);
    w.onerror = () => { WK.failed = true; WK.w = null; WK.busy = false; if (HOOK) { HOOK.chip(null); HOOK.sync(); } };
    WK.w = w; WK.sent.clear();
  } catch { WK.failed = true; WK.w = null; }
  return WK.w;
}

function wkCancel() {
  if (WK.w) { WK.w.terminate(); WK.w = null; }
  WK.busy = false; WK.dirty = false; WK.sent.clear();
  clearTimeout(WK.chipT); clearTimeout(WK.deb);
  WK.cancelled = JSON.stringify(ST.model);
  if (HOOK) HOOK.chip('cancelled');
}

function wkStart() {
  if (!HOOK) return;
  if (WK.busy) { WK.dirty = true; return; }
  const w = wkSpawn();
  if (!w) { HOOK.chip(null); HOOK.sync(); return; }
  WK.busy = true; WK.dirty = false; WK.cancelled = null; WK.t0 = performance.now(); WK.id++;
  clearTimeout(WK.chipT);
  WK.chipT = setTimeout(() => { if (WK.busy && HOOK) HOOK.chip('busy'); }, 300);
  const imports = [];
  for (const [path, d] of ST.ev.imports) if (WK.sent.get(path) !== d.version) { imports.push([path, d]); WK.sent.set(path, d.version); }
  const want = [];
  for (const id of ST.sel) { want.push(id); const n = byId(ST.model, id); if (n && n.children) want.push(...n.children); }
  const rm = ST.ev.resultMemo;
  w.postMessage({ id: WK.id, model: ST.model, imports, have: [...ST.ev.cache.keys()], havePieces: [...ST.ev.pieceCache.keys()], haveResult: rm ? rm.key : null, want });
}

function wkDone(d) {
  WK.busy = false;
  clearTimeout(WK.chipT);
  if (d.error) { WK.failed = true; WK.w = null; if (HOOK) { HOOK.chip(null); HOOK.sync(); } return; }
  ST.ev.inject(d.entries, d.metas, d.resultKey, d.result, d.pieces);
  for (const [k, me] of d.meshes) {
    let polys;
    if (k === 'result') polys = ST.ev.resultMemo && ST.ev.resultMemo.polys;
    else if (k.includes('#')) {       // bölme parçası: anahtar#sıra
      const [kk, ix] = k.split('#');
      const pc = (ST.ev.pieceCache.get(kk) || [])[+ix];
      polys = pc && pc.polys;
    } else polys = ST.ev.cache.get(k);
    if (polys) ST.meshes.set(polys, me);
  }
  ST.cost = performance.now() - WK.t0;
  if (!HOOK) return;
  HOOK.chip(null);
  if (WK.dirty) wkStart(); else HOOK.draw();
}

// panel durumu (panel değiştirip dönünce korunur)
const ST = {
  case: null, name: null, model: null, sel: [], hist: [], fut: [], ev: new Evaluator(), meshes: new WeakMap(),
  faceMode: false, faceSel: [], showOthers: false, saveState: '', lastSaved: '', fitted: false, cost: 0, showSketches: false,
  piece: null,                // seçili bölme parçası (kaynak gövde kimliği) — yalnızca vurgulama için
  pieceHidden: new Set(),     // 3B görünümde gizlenen parçalar (yalnızca görünüm; dışa aktarımı etkilemez)
  partNote: null,             // "Bölgelere ayır" sonrası, parçalar hesaplanınca verilecek bildirim
  ioAck: new Set(),           // giriş / çıkış adı olmadan dışa aktarımı onaylanan akışkan bölgeler
  exported: null,             // son çok bölgeli dışa aktarımın sonucu { name, json, r }
  edgeMode: null,             // kenar seçim kipindeki radyus / pah düğümü
  edgeHover: null,            // imlecin altındaki kenar (anahtar)
  edgeCache: null,            // kenar seçim kipinin çizim verisi (çocuk katısına göre önbellekli)
};

export default async function render(root, ctx) {
  const sc = scope();
  // kenar seçim kipinin imleç dinleyicisi (syncHover); openInitial → resetView bunu aşağıdaki kurulumdan önce okur
  let offHover = null;
  if (ST.case !== S.case) {
    Object.assign(ST, { case: S.case, name: null, model: null, sel: [], hist: [], fut: [], ev: new Evaluator(), fitted: false, faceMode: false, faceSel: [],
      piece: null, pieceHidden: new Set(), partNote: null, ioAck: new Set(), exported: null, edgeMode: null, edgeHover: null, edgeCache: null });
  }
  await refreshSummary().catch(() => {});
  if (!ST.model) await openInitial();

  // --- layout -------------------------------------------------------------------------------
  const status = h('span.faint.cad-save');
  const chipBox = h('span.hstack');
  const modelSel = h('span');
  const head = h('div.cad-bar',
    icon('cad', 15), modelSel,
    iconBtn('plus', 'Yeni model', () => newModelDialog()),
    iconBtn('dots', 'Model işlemleri', (e) => menu(e.currentTarget, [
      { label: 'Yeniden adlandır…', onClick: () => renameModel() },
      { label: 'Kopyasını oluştur…', icon: 'copy', onClick: () => copyModel() },
      { label: 'Kaydet noktası oluştur…', icon: 'save', onClick: () => checkpoint() },
      { label: 'Sürümler (geri yükle)…', icon: 'refresh', onClick: () => versionsDialog() },
      { label: 'JSON olarak indir', icon: 'download', onClick: () => window.open(api.downloadUrl(S.case, `cad/${ST.name}.json`)) },
      '-',
      { label: 'Modeli sil', icon: 'trash', danger: true, onClick: () => deleteModel() },
    ])),
    h('span.grow'),
    chipBox,
    iconBtn('undo', 'Geri al (Ctrl+Z)', () => undo()),
    iconBtn('redo', 'Yinele (Ctrl+Y)', () => redo()),
    status);
  const addRow = h('div.cad-tools',
    ...ADD.map((k) => btn(KINDS[k].label, () => add(k), { small: true, icon: KINDS[k].icon })),
    btn('STL…', () => importDialog(), { small: true, icon: 'upload', title: 'constant/triSurface içindeki bir yüzeyi gövde olarak al' }));
  const skRow = h('div.cad-tools',
    btn('Taslak…', (e) => sketchMenu(e.currentTarget), { small: true, icon: 'sketch', title: 'Bir düzlemde 2B taslak çizin: çizgi, yay, daire, dikdörtgen, eğri, köşe yuvarlama, kırpma, ofset…' }),
    btn('Çek', () => addFeature('sk_extrude'), { small: true, icon: 'extrude', title: 'Seçili taslağın kapalı bölgelerini düzleme dik çeker (delikler korunur)' }),
    btn('Döndürerek', () => addFeature('sk_revolve'), { small: true, icon: 'revolve', title: 'Taslak bölgesini taslağın x / y ekseni ya da bir yardımcı çizgi etrafında döndürür' }),
    btn('Süpür', () => addFeature('sweep'), { small: true, icon: 'sweep', title: 'Profil taslağını başka bir taslaktaki yol boyunca süpürür (önce profil, sonra yol taslağını Ctrl+tık ile seçin)' }),
    btn('Loft', () => addFeature('loft'), { small: true, icon: 'loft', title: 'İki ya da daha çok kesit taslağı arasında geçiş katısı (kesitleri sırayla Ctrl+tık ile seçin)' }),
    btn('Nokta listesinden…', (e) => menu(e.currentTarget, [
      { label: 'Profil çek', icon: 'extrude', onClick: () => add('extrude') },
      { label: 'Profil döndür', icon: 'revolve', onClick: () => add('revolve') },
    ]), { small: true, ghost: true, title: 'Eski yöntem: profil noktalarını "(x y) (x y) …" metni olarak girin' }));
  const opRow = h('div.cad-tools',
    btn('∪ Birleştir', () => boolOp('union'), { small: true, title: 'Seçili gövdeleri birleştir (Ctrl+tık ile çoklu seçim)' }),
    btn('− Çıkar', () => boolOp('subtract'), { small: true, title: 'İlk seçilenden diğerlerini çıkar' }),
    btn('∩ Kesiştir', () => boolOp('intersect'), { small: true, title: 'Seçili gövdelerin ortak hacmi' }),
    btn('Bölgelere ayır…', () => partitionDialog(), { small: true, icon: 'layers',
      title: 'Seçili gövdeleri birbirini kesmeyen ayrı bölgelere ayırır (çok bölgeli / eşlenik ısı transferi modeli): her gövde akışkan ya da katı bir mesh bölgesi olur, ortak yüzeyler arayüze dönüşür. Bir "Çıkar" düğümü seçiliyse çıkarılan gövde de korunur.' }),
    btn('Akış alanı…', () => tunnelDialog(), { small: true, icon: 'box', title: 'Seçili gövdeyi tünel/kanal kutusuyla çevreleyip çıkarır (inlet/outlet/sides yamaları hazır)' }),
    btn('Dizi', () => patternOp(), { small: true, icon: 'pattern', title: 'Doğrusal ya da dairesel kopya dizisi' }),
    btn('Radyus / Pah', () => filletOp(), { small: true, icon: 'skFillet', title: 'Seçili gövdenin kenarlarını 3B görünümde seçip yuvarlatın (radyus) ya da pahlayın' }),
    btn('Kopyala', () => duplicate(), { small: true, icon: 'copy', title: 'Ctrl+D' }),
    btn('Sil', () => delSelected(), { small: true, icon: 'trash', title: 'Delete' }));
  const selInfo = h('div.faint');
  const tree = h('div.cad-tree');
  const props = h('div.stack');
  const result = h('div.stack');
  const exportBox = h('div.stack');
  const bndBox = h('div.stack');
  const faceBtn = h('span');
  const treeSec = section('Model ağacı', { actions: [
    iconBtn('fit', 'Modele sığdır', () => fit()),
    iconBtn('palette', 'Sınırları renklendir ve yüz seçerek adlandır', () => setFaceMode(!ST.faceMode)),
    iconBtn('eye', 'Sahnedeki diğer nesneleri göster/gizle', () => { ST.showOthers = !ST.showOthers; othersVisible(ST.showOthers); }),
    iconBtn('sketch', 'Tüm taslakları 3B görünümde göster/gizle (kullanılmayan ve seçili taslaklar her zaman görünür)', () => { ST.showSketches = !ST.showSketches; redraw(); }),
  ] }, h('div.stack', addRow, skRow, opRow, selInfo, tree));
  const bndSec = section('Sınırlar (yüzey adları → snappy yamaları)', {}, faceBtn, bndBox);
  const propSec = section('Özellikler', {}, props);
  const resSec = section('Sonuç', {}, result);
  const expSec = section('Dışa aktar (snappyHexMesh için STL)', {}, exportBox);
  root.append(head, treeSec, bndSec, propSec, resSec, expSec,
    section('Kullanım', { open: false }, h('div.info-box',
      'Gövde ekleyin, Özellikler bölümünde boyut / konum / dönüş girin (sayı alanlarında ↑↓ ile artırma, Shift ×10; "0.5/2", "2*pi*0.1" gibi ifadeler geçerli). ',
      'Boolean için gövdeleri ağaçta ya da 3B görünümde Ctrl+tık ile seçin: Çıkar işleminde ilk seçilen hedef, diğerleri araçtır. ',
      'İşlenenler boolean düğümünün altında saklanır ve her zaman düzenlenebilir (parametrik). Seçili boolean\'ın işlenenleri saydam gösterilir. ',
      'Sınırları adlandırmak için Sınırlar bölümünde "Yüz seçerek adlandır"a basın, 3B görünümde yüzlere tıklayın (Ctrl+tık: birden çok) ve ad verin (ör. inlet, outlet, walls). ',
      'Aynı adı taşıyan yüzler STL\'de tek solid, snappyHexMesh\'te tek yama olur ve yama adı tam olarak bu ad olur. ',
      'Kısayollar: Ctrl+Z / Ctrl+Y, Delete, Ctrl+D, Esc (seçimi bırak / yüz seçiminden çık). ',
      'Çok bölgeli model (ör. boru cidarı + içindeki akışkan): gövdeleri seçip "Bölgelere ayır…"a basın. Gövdeler birbirini kesmeyen bölgelere ayrılır; kesişen hacim listede altta olan gövdeye verilir. Her bölgenin türünü (akışkan / katı) seçin, sonra Dışa aktar bölümündeki "Çok bölgeli olarak dışa aktar" ile yüzeyi, bölge listesini ve bölge noktalarını tek adımda vakaya yazın. ',
      'Taslaklar: "Taslak…" ile bir düzlem (XY, XZ, YZ ya da bir gövde yüzü) seçip düzenleyicide çizin; sonra taslağı seçip Çek / Döndürerek / Süpür / Loft ile katı oluşturun. Taslak değişince katı kendiliğinden güncellenir; yan yüzler taslak varlık kimliğiyle (e1, e2…) adlandırılır.')));

  // --- scene ----------------------------------------------------------------------------------
  const hiddenOthers = [];
  const faceObjs = new Map();       // sahne nesnesi → kaynak yüz etiketi (yüz seçim kipinde)
  let saveT = null, rT = null, lastResult = null, lastNamed = null;
  othersVisible(ST.showOthers);
  const offPick = scene.v.on('pick', (hit, ev) => {
    if (scene.pickMode) return;
    const multi = !!(ev && (ev.ctrlKey || ev.metaKey || ev.shiftKey));
    if (ST.edgeMode) {
      const key = edgeAt(hit);
      if (key) toggleEdge(key);
      return;
    }
    if (ST.faceMode) {
      const tag = hit && hit.id ? faceObjs.get(hit.id) : null;
      if (!tag) { if (!multi) setFaceSel([]); return; }
      setFaceSel(multi ? (ST.faceSel.includes(tag) ? ST.faceSel.filter((x) => x !== tag) : [...ST.faceSel, tag]) : [tag]);
      return;
    }
    if (!hit || !hit.id || !hit.id.startsWith('cad')) { if (!multi) setSel([]); return; }
    // bölme parçası "cad:<bölme>~<gövde>": bölme düğümü seçilir, tıklanan parça bölge tablosunda vurgulanır
    const [id, pc] = hit.id.split(':')[1].split('~');
    if (multi) setSel(ST.sel.includes(id) ? ST.sel.filter((x) => x !== id) : [...ST.sel, id]);
    else setSel([id], pc || null);
  });
  // imleç izleme yalnız kenar seçim kipinde (dinleyici varken görüntüleyici her fare hareketinde seçim hesaplar)
  const onHover = (hit) => {
    if (!ST.edgeMode || scene.pickMode) return;
    const key = edgeAt(hit);
    if (key === ST.edgeHover) return;
    ST.edgeHover = key;
    drawEdgeHover();
  };
  const onKey = (e) => {
    const t = e.target;
    if (S.panel !== 'cad' || (t && t.closest && t.closest('input,textarea,select,.ed-root,.modal'))) return;
    if (document.querySelector('.modal-back') || document.querySelector('.sk-overlay')) return;
    const k = e.key.toLowerCase();
    if ((e.ctrlKey || e.metaKey) && k === 'z' && !e.shiftKey) { e.preventDefault(); undo(); }
    else if ((e.ctrlKey || e.metaKey) && (k === 'y' || (k === 'z' && e.shiftKey))) { e.preventDefault(); redo(); }
    else if ((e.ctrlKey || e.metaKey) && k === 'd') { e.preventDefault(); duplicate(); }
    else if (k === 'delete' && !ST.faceMode && !ST.edgeMode) { e.preventDefault(); delSelected(); }
    else if (k === 'escape') {
      if (ST.edgeMode) setEdgeMode(null);
      else if (ST.faceMode) { if (ST.faceSel.length) setFaceSel([]); else setFaceMode(false); } else setSel([]);
    }
  };
  document.addEventListener('keydown', onKey);
  sc.on('files-changed', () => refreshSummary().catch(() => {}));

  drawAll();
  if (!ST.fitted) { setTimeout(fit, 60); ST.fitted = true; }

  HOOK = { chip, sync: () => doRedraw(), draw: () => doRedraw() };
  if (WK.busy) chip('busy');
  return () => {
    HOOK = null;
    sc.dispose();
    offPick();
    if (offHover) { offHover(); offHover = null; }
    document.removeEventListener('keydown', onKey);
    flushSave();
    scene.v.clear('cad');
    for (const id of hiddenOthers) if (scene.v.has(id)) scene.v.setVisible(id, true);
    refreshTree();
  };

  // =============================================================================================
  // model files
  // =============================================================================================
  async function openInitial() {
    let list = [];
    try { list = (await api.get('cad/list', { case: S.case })).models; } catch { list = []; }
    const last = localStorage.getItem('myfoam.cad.' + S.case);
    const name = list.find((m) => m.name === last) ? last : (list[0] && list[0].name);
    if (name) await loadModel(name);
    else { ST.name = 'model'; ST.model = newModel('model'); ST.lastSaved = JSON.stringify(ST.model); resetView(); }
  }

  /** Modele özgü görünüm durumu: düğüm kimlikleri her modelde n1'den başlar, başka modele taşınmamalı */
  function resetView() {
    ST.edgeMode = null;
    ST.edgeHover = null;
    ST.edgeCache = null;
    syncHover();
    ST.piece = null;
    ST.pieceHidden = new Set();
    ST.partNote = null;
    ST.ioAck = new Set();
  }

  async function loadModel(name) {
    const r = await api.get('cad/model', { case: S.case, name });
    ST.name = name;
    ST.model = r.model;
    if (!ST.model.nodes) ST.model.nodes = [];
    ST.sel = [];
    ST.faceSel = [];
    ST.hist = [];
    ST.fut = [];
    resetView();
    ST.lastSaved = JSON.stringify(ST.model);
    ST.fitted = false;
    localStorage.setItem('myfoam.cad.' + S.case, name);
    await loadImports();
  }

  async function loadImports() {
    for (const n of ST.model.nodes) {
      if (n.kind !== 'import' || !n.params.path) continue;
      if (ST.ev.imports.has(n.params.path)) continue;
      try {
        const d = await api.get('cad/surface', { case: S.case, path: n.params.path });
        ST.ev.setImport(n.params.path, d);
      } catch (e) { toast(`${n.params.path}: ${e.message}`, 'error'); }
    }
  }

  async function drawModelSel() {
    let list = [];
    try { list = (await api.get('cad/list', { case: S.case })).models.map((m) => m.name); } catch { /* ignore */ }
    if (!list.includes(ST.name)) list.unshift(ST.name);
    clear(modelSel);
    modelSel.appendChild(select(list.map((n) => [n, n]), ST.name, async (v) => {
      flushSave();
      await loadModel(v);
      drawAll();
      fit();
    }));
  }

  async function newModelDialog() {
    const n = await promptDialog('Yeni CAD modelinin adı (dışa aktarılan STL de bu adı alır):', 'model' + (Date.now() % 1000));
    if (!n) return;
    flushSave();
    ST.name = word(n);
    ST.model = newModel(ST.name);
    ST.sel = []; ST.faceSel = []; ST.hist = []; ST.fut = [];
    resetView();
    ST.lastSaved = '';
    scheduleSave();
    localStorage.setItem('myfoam.cad.' + S.case, ST.name);
    drawAll();
  }

  async function renameModel() {
    const n = await promptDialog('Yeni ad:', ST.name);
    if (!n || word(n) === ST.name) return;
    const old = ST.name;
    ST.name = word(n);
    ST.model.name = ST.name;
    await api.post('cad/save', { case: S.case, name: ST.name, model: ST.model });
    await api.post('cad/delete', { case: S.case, name: old });
    ST.lastSaved = JSON.stringify(ST.model);
    localStorage.setItem('myfoam.cad.' + S.case, ST.name);
    drawModelSel();
  }

  async function copyModel() {
    const n = await promptDialog('Kopyanın adı:', ST.name + '_kopya');
    if (!n) return;
    flushSave();
    ST.name = word(n);
    ST.model = JSON.parse(JSON.stringify(ST.model));
    ST.model.name = ST.name;
    await api.post('cad/save', { case: S.case, name: ST.name, model: ST.model });
    ST.lastSaved = JSON.stringify(ST.model);
    localStorage.setItem('myfoam.cad.' + S.case, ST.name);
    drawModelSel();
  }

  async function deleteModel() {
    if (!await confirmDialog(`"${ST.name}" CAD modeli silinsin mi? (dışa aktarılmış STL dosyası silinmez)`, { danger: true, ok: 'Sil' })) return;
    await api.post('cad/delete', { case: S.case, name: ST.name });
    ST.model = null;
    ST.saveState = '';
    await openInitial();
    drawAll();
  }

  // =============================================================================================
  // history / saving
  // =============================================================================================
  // (saveT: see top)
  function commit(fn, { redraw: rd = true } = {}) {
    const before = JSON.stringify(ST.model);
    fn(ST.model);
    const after = JSON.stringify(ST.model);
    if (before === after) return;
    ST.sel = ST.sel.filter((id) => byId(ST.model, id));       // silinen / çözülen düğüm seçimde kalmasın
    ST.hist.push(before);
    if (ST.hist.length > 200) ST.hist.shift();
    ST.fut = [];
    scheduleSave();
    if (rd) drawAll(false);
  }
  function undo() {
    if (!ST.hist.length) { toast('Geri alınacak işlem yok', 'info', 1500); return; }
    ST.fut.push(JSON.stringify(ST.model));
    ST.model = JSON.parse(ST.hist.pop());
    ST.sel = ST.sel.filter((id) => byId(ST.model, id));
    scheduleSave();
    drawAll(false);
  }
  function redo() {
    if (!ST.fut.length) return;
    ST.hist.push(JSON.stringify(ST.model));
    ST.model = JSON.parse(ST.fut.pop());
    ST.sel = ST.sel.filter((id) => byId(ST.model, id));
    scheduleSave();
    drawAll(false);
  }
  function scheduleSave() {
    setStatus('kaydedilmedi…');
    clearTimeout(saveT);
    saveT = setTimeout(save, 700);
  }
  function flushSave() {
    if (saveT) { clearTimeout(saveT); saveT = null; save(); }
  }
  async function save() {
    saveT = null;
    const txt = JSON.stringify(ST.model);
    if (txt === ST.lastSaved) { setStatus('kaydedildi'); return; }
    if (!ST.model.nodes.length && !ST.lastSaved) { setStatus(''); return; }
    setStatus('kaydediliyor…');
    try {
      await api.post('cad/save', { case: S.case, name: ST.name, model: ST.model });
      ST.lastSaved = txt;
      localStorage.setItem('myfoam.cad.' + S.case, ST.name);
      setStatus('kaydedildi');
    } catch (e) { setStatus('KAYDEDİLEMEDİ: ' + e.message); }
  }
  function setStatus(t) { ST.saveState = t; status.textContent = t ? `· ${t}` : ''; }

  // =============================================================================================
  // operations
  // =============================================================================================
  function centerHint() {
    // yeni gövde: seçili gövdenin yanına değil, orijine; ilk gövdede kamera sığdırılır
    return [0, 0, 0];
  }
  function add(kind) {
    let node;
    commit((m) => { node = newNode(m, kind); node.tf.t = centerHint(); });
    setSel([node.id]);
    if (ST.model.nodes.length === 1) fit();
  }

  // ---------------------------------------------------------------------------------------------
  // taslaklar ve taslak tabanlı özellikler
  // ---------------------------------------------------------------------------------------------
  function modelSize() {
    const me = lastNamed;
    if (!me || !me.nTriangles) return 1;
    const [mn, mx] = me.bounds;
    return Math.max(mx[0] - mn[0], mx[1] - mn[1], mx[2] - mn[2]) || 1;
  }

  function sketchMenu(anchor) {
    menu(anchor, [
      { label: 'XY düzlemi (üstten, normal +z)', icon: 'sketch', onClick: () => newSketch({ type: 'XY', offset: 0 }) },
      { label: 'XZ düzlemi (önden, normal −y)', icon: 'sketch', onClick: () => newSketch({ type: 'XZ', offset: 0 }) },
      { label: 'YZ düzlemi (yandan, normal +x)', icon: 'sketch', onClick: () => newSketch({ type: 'YZ', offset: 0 }) },
      '-',
      { label: 'Bir gövde yüzünün düzleminde…', icon: 'target', onClick: () => faceSketch() },
    ]);
  }

  function newSketch(plane) {
    let node;
    commit((m) => { node = newNode(m, 'sketch', { params: newSketchParams(plane) }); });
    setSel([node.id]);
    editSketch(node.id);
  }

  /** 3B görünümde tıklanan düz yüzün düzleminde taslak (yüz dışa bakan normali taslak normali olur). */
  async function faceSketch() {
    if (ST.faceMode) setFaceMode(false);
    const hit = await pickPoint('point', '3B görünümde taslak düzlemi olacak düz bir gövde yüzüne tıklayın (Esc: iptal)');
    if (!hit) return;
    const parts = String(hit.id || '').split(':');
    // bölme parçalarının sahne kimliği cad:<bölme>~<gövde>: üçgen numarası o parçanın çizilen mesh'ine aittir
    const key = parts[0] === 'cad' ? (parts[1] || '') : '';
    const [nid, src] = key.split('~');
    const node = key ? byId(ST.model, nid) : null;
    const body = src ? ST.ev.bodies(ST.model).find((b) => b.id === key) : null;
    if (!node || isSketch(node) || !(hit.triangle >= 0) || (src && !body)) { toast('Bir gövdenin yüzüne tıklayın', 'warn'); return; }
    const me = meshOf(body ? body.polys : ST.ev.solid(ST.model, node.id));
    const P = me.positions, T = me.tris;
    const tri = (k) => [0, 1, 2].map((c) => { const v = T[3 * k + c]; return [P[3 * v], P[3 * v + 1], P[3 * v + 2]]; });
    const sub3 = (a, b) => [a[0] - b[0], a[1] - b[1], a[2] - b[2]];
    const crs3 = (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
    const dot3 = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
    const t0 = tri(hit.triangle);
    const n0 = crs3(sub3(t0[1], t0[0]), sub3(t0[2], t0[0]));
    const l0 = Math.hypot(...n0);
    if (!(l0 > 0)) { toast('Bu üçgenin normali belirlenemedi', 'warn'); return; }
    const N = n0.map((x) => x / l0);
    const size = Math.max(...me.bounds[1].map((x, i) => x - me.bounds[0][i])) || 1;
    const tag = me.tags[hit.triangle];
    let A = 0, planar = true;
    const cen = [0, 0, 0];
    for (let k = 0; k < me.tags.length; k++) {
      if (me.tags[k] !== tag) continue;
      const q = tri(k);
      const nk = crs3(sub3(q[1], q[0]), sub3(q[2], q[0]));
      const a = Math.hypot(...nk) / 2;
      if (!(a > 0)) continue;
      if (dot3(nk, N) / (2 * a) < 1 - 1e-6 || Math.abs(dot3(sub3(q[0], t0[0]), N)) > 1e-6 * size) { planar = false; continue; }
      A += a;
      for (let c = 0; c < 3; c++) cen[c] += (a * (q[0][c] + q[1][c] + q[2][c])) / 3;
    }
    const O = A > 0 ? cen.map((x) => x / A) : hit.point.slice();
    const clean = (v) => v.map((x) => (Math.abs(x) < 1e-12 * size ? 0 : +x.toPrecision(12)));
    const ax = (i) => Math.abs(Math.abs(N[i]) - 1) < 1e-9;
    let plane;
    if (ax(2) && N[2] > 0) plane = { type: 'XY', offset: clean([O[2]])[0] };
    else if (ax(1) && N[1] < 0) plane = { type: 'XZ', offset: clean([O[1]])[0] };
    else if (ax(0) && N[0] > 0) plane = { type: 'YZ', offset: clean([O[0]])[0] };
    else {
      const k = [0, 1, 2].reduce((b, i) => (Math.abs(N[i]) < Math.abs(N[b]) - 1e-9 ? i : b), 0);
      const X = [0, 0, 0]; X[k] = 1;
      const xd = sub3(X, N.map((x) => x * N[k]));
      const lx = Math.hypot(...xd);
      plane = { type: 'custom', origin: clean(O), normal: clean(N), xdir: clean(xd.map((x) => x / lx)), offset: 0, ref: me.regions[tag] };
    }
    if (!planar) toast('Seçilen yüz tam düz değil: tıklanan üçgenin düzlemi kullanıldı', 'warn', 5000);
    newSketch(plane);
  }

  function editSketch(id) {
    const n = byId(ST.model, id);
    if (!n || !isSketch(n)) return;
    openSketcher({
      params: n.params, name: n.name, size: modelSize(),
      onSave: (p) => commit((m) => { const x = byId(m, id); if (x) x.params = p; }),
    });
  }

  function addFeature(kind) {
    const m = ST.model;
    const all = sketches(m);
    if (!all.length) { toast('Önce bir taslak oluşturun ("Taslak…" düğmesi), sonra taslağı seçip bu işlemi uygulayın.', 'warn', 5000); return; }
    const picked = ST.sel.map((id) => byId(m, id)).filter(isSketch);
    const unused = all.filter((s) => !sketchUsers(m, s.id).length);
    const first = picked[0] || unused[unused.length - 1] || all[all.length - 1];
    const params = {};
    let size = 1;
    try { const [mn, mx] = sketchBBox(first.params.ents); size = Math.max(mx[0] - mn[0], mx[1] - mn[1]); if (!(size > 0) || !isFinite(size)) size = 1; } catch { size = 1; }
    const nice = (v) => { const e = 10 ** Math.floor(Math.log10(v)); return Math.round(v / e) * e; };
    if (kind === 'sk_extrude') Object.assign(params, { sketch: first.id, d: nice(size * 0.5) });
    else if (kind === 'sk_revolve') {
      const cons = (first.params.ents || []).find((e) => e.cons && e.type === 'line');
      Object.assign(params, { sketch: first.id, axis: cons ? cons.id : 'y' });
    } else if (kind === 'sweep') {
      const prof = picked[0] || first;
      const path = picked[1] || all.find((s) => s.id !== prof.id) || null;
      Object.assign(params, { profile: prof.id, path: path ? path.id : null });
    } else if (kind === 'loft') {
      Object.assign(params, { sections: picked.length >= 2 ? picked.map((s) => s.id) : picked.map((s) => s.id) });
      if (picked.length < 2) toast('Loft için kesit taslaklarını Özellikler bölümünden sırayla ekleyin (ya da önce Ctrl+tık ile seçin).', 'info', 5000);
    }
    let node;
    commit((mm) => { node = newNode(mm, kind); Object.assign(node.params, params); });
    setSel([node.id]);
    if (ST.model.nodes.filter((x) => !isSketch(x)).length === 1) setTimeout(fit, 50);
  }

  function convertLegacy(id) {
    let res = null;
    try { commit((m) => { res = legacyToSketch(m, id); }); } catch (e) { toast(e.message, 'error'); return; }
    if (!res) return;
    setSel([id]);
    toast('Nokta listesi düzenlenebilir bir taslağa dönüştürüldü; gövde artık bu taslaktan oluşturuluyor (Ctrl+Z ile geri alınabilir).', 'ok', 6000);
    editSketch(res.sketch.id);
  }

  /** Taslak tabanlı özelliği mevcut bir gövdeyle birleştir / ondan çıkar / kesiştir (boolean düğümü: hedef önce). */
  function featureBoolean(featId, targetId, op) {
    const f = byId(ST.model, featId), tgt = byId(ST.model, targetId);
    if (!f || !tgt || !noPartition([targetId])) return;
    let node;
    commit((m) => {
      node = newNode(m, 'boolean', { op, children: [targetId, featId] });
      node.params = {};
      node.name = word(`${tgt.name}_${{ union: 'birlesim', subtract: 'fark', intersect: 'kesisim' }[op]}`);
    });
    setSel([node.id]);
  }

  async function importDialog() {
    await refreshSummary().catch(() => {});
    const files = (S.summary.surfaces || []).filter((f) => /\.(stl|stla|stlb|obj|vtk|vtp)(\.gz)?$/i.test(f));
    if (!files.length) { toast('constant/triSurface içinde yüzey yok. Önce Geometri panelinden yükleyin.', 'warn'); return; }
    menu(document.activeElement && document.activeElement.closest('.cad-tools') ? document.activeElement : addRow, files.map((f) => ({
      label: f, onClick: async () => {
        const path = 'constant/triSurface/' + f;
        try {
          const d = await api.get('cad/surface', { case: S.case, path });
          ST.ev.setImport(path, d);
          if (d.tris.length > 20000) toast(`${f}: ${d.tris.length.toLocaleString(mfLocale())} üçgen — boolean işlemleri yavaş olabilir`, 'warn', 7000);
          let node;
          commit((m) => { node = newNode(m, 'import', { name: word(f.split('.')[0]), params: { path } }); });
          setSel([node.id]);
          fit();
        } catch (e) { toast(e.message, 'error'); }
      },
    })));
  }

  function isBody(id) { const n = byId(ST.model, id); return !!n && !isSketch(n); }

  /** Bölme düğümü tek katı değildir: boolean / dizi / akış alanı işlemlerine girmez. */
  function noPartition(ids) {
    if (!ids.some((id) => isPartition(byId(ST.model, id)))) return true;
    toast('Bölme düğümü tek bir katı değildir; bu işleme giremez. Gövdelerini kullanmak için önce satır menüsünden "Bölmeyi çöz"ü seçin.', 'warn', 6000);
    return false;
  }

  // ---------------------------------------------------------------------------------------------
  // bölgelere ayırma (çok bölgeli model)
  // ---------------------------------------------------------------------------------------------
  /** Gövdenin yüzlerinde inlet/outlet adı varsa akışkan, yoksa katı varsayılır (kullanıcı pencerede değiştirir). */
  function guessKind(id) {
    const sub = descendants(ST.model, id);
    sub.add(id);
    for (const sid of sub) {
      const n = byId(ST.model, sid);
      if (!n) continue;
      if (/akis|akış|fluid|hava|su$|^su|air|water|gaz/i.test(n.name) && sid === id) return 'fluid';
      for (const v of Object.values(n.regions || {})) if (/^(inlet|outlet|giris|cikis)/i.test(String(v))) return 'fluid';
    }
    return 'solid';
  }

  /**
   * "Bölgelere ayır" penceresi. Seçim: (a) iki ya da daha çok üst düzey gövde → yeni bölme düğümü,
   * (b) tek bir üst düzey "Çıkar" düğümü → aynı düğüm bölmeye çevrilir (araç gövdeler de korunur),
   * (c) bir bölme düğümü (+ başka gövdeler) → seçili gövdeler o bölmeye eklenir.
   */
  function partitionDialog(fromId) {
    const m = ST.model;
    const picked = (fromId ? [].concat(fromId) : ST.sel).filter(isBody);
    const tops = picked.filter((id) => !parentOf(m, id));
    if (tops.length !== picked.length) { toast('Bölgelere ayırmak için üst düzey gövdeleri seçin (bir işlemin içindeki gövdeyi önce "Üst düzeye çıkar").', 'warn', 6000); return; }
    const parts = tops.filter((id) => isPartition(byId(m, id)));
    const subs = tops.filter((id) => { const n = byId(m, id); return n.kind === 'boolean' && n.op === 'subtract'; });
    let mode, target = null, ids;
    if (parts.length === 1 && tops.length > 1) { mode = 'add'; target = parts[0]; ids = [...byId(m, target).children, ...tops.filter((id) => id !== target)]; }
    else if (parts.length) { toast(parts.length > 1 ? 'Birden çok bölme düğümü seçili: tek bir bölme seçin.' : 'Bu düğüm zaten bölgelere ayrılmış: türleri Özellikler bölümünden değiştirin, yeni gövde eklemek için bölmeyle birlikte o gövdeyi de seçin.', 'info', 6000); return; }
    else if (tops.length === 1 && subs.length === 1) { mode = 'convert'; target = tops[0]; ids = byId(m, target).children.slice(); }
    else if (tops.length >= 2) { mode = 'new'; ids = tops.slice(); }
    else {
      toast('Bölgelere ayırmak için en az iki gövde (ağaçta ya da 3B görünümde Ctrl+tık) ya da bir "Çıkar" düğümü seçin.', 'warn', 6000);
      return;
    }
    // İkinci bir bölme birincisiyle örtüşürdü (bölgeler yalnızca kendi bölmesinde ayrılır): seçilen gövdeler mevcut bölmeye eklenir
    const existing = topLevel(m).filter((x) => isPartition(x) && !x.hidden);
    if (mode === 'new' && existing.length === 1) { mode = 'add'; target = existing[0].id; ids = [...existing[0].children, ...tops]; }
    else if ((mode === 'new' || mode === 'convert') && existing.length) {
      toast('Modelde zaten bölme düğümleri var: bölgeler tek bir bölmede toplanmalıdır. Gövdeleri mevcut bölmeye ekleyin (bölme → Özellikler → "Gövde ekle") ya da öbür bölmeleri gizleyin.', 'warn', 9000);
      return;
    }
    const old = target ? (byId(m, target).parts || {}) : {};
    const UL = m.unit === 'mm' ? 'mm' : 'm';
    const volOf = (id) => { try { return meshOf(ST.ev.solid(m, id)).volume; } catch { return null; } };
    const rows = ids.map((id) => {
      const n = byId(m, id);
      const o = old[id] || {};
      return { id, body: n.name, name: o.name || n.name, kind: o.kind || guessKind(id), vol: volOf(id) };
    });
    // yeni bölme: büyük gövde üstte başlar (içindeki küçük gövdeler onu oyar). İçteki gövde üstte kalsaydı tümüyle silinirdi.
    if (mode === 'new') rows.sort((a, b) => (b.vol ?? 0) - (a.vol ?? 0));
    // çıkarma düğümü: çıkarılan boşluk çoğunlukla akış hacmidir (boru içi). Adlardan tür çıkmıyorsa araç gövdeler akışkan başlar.
    if (mode === 'convert' && !Object.keys(old).length && !rows.some((r) => r.kind === 'fluid')) rows.slice(1).forEach((r) => { r.kind = 'fluid'; });
    const list = h('div.stack.cad-parts');
    const draw = () => {
      clear(list);
      rows.forEach((r, i) => {
        list.appendChild(h('div.cad-part',
          h('span.cad-role', String(i + 1)),
          input(r.name, (v) => { r.name = word(v); }, { cls: 'mono', title: 'Bölge adı (OpenFOAM bölge klasörünün adı olur)' }),
          select([['fluid', 'akışkan'], ['solid', 'katı']], r.kind, (v) => { r.kind = v; draw(); }),
          iconBtn('chevU', 'Yukarı (önceliği düşür: bu gövde alttakiler tarafından oyulur)', () => { if (i > 0) { [rows[i - 1], rows[i]] = [rows[i], rows[i - 1]]; draw(); } }, { size: 13 }),
          iconBtn('chevD', 'Aşağı (önceliği yükselt: bu gövde bütün kalır)', () => { if (i < rows.length - 1) { [rows[i], rows[i + 1]] = [rows[i + 1], rows[i]]; draw(); } }, { size: 13 })));
        list.appendChild(h('div.faint.cad-part-sub', r.vol != null ? `${r.body} · hacim ${fmt(r.vol, 4)} ${UL}³` : r.body));
      });
      if (!rows.some((r) => r.kind === 'fluid')) {
        list.appendChild(h('div.warn-box', 'Hiçbir bölge akışkan değil: yalnızca katılarda ısı iletimi çözülür. İçinden akış geçen gövdenin türünü "akışkan" yapın.'));
      }
    };
    draw();
    const body = h('div.stack',
      h('div.info-box',
        'Seçili gövdeler birbirini kesmeyen ayrı bölgelere ayrılır. Her bölge kendi mesh bölgesi (akışkan ya da katı) olur; ',
        'bölgelerin ortak yüzeyleri ısı geçişinin hesaplandığı arayüzlere dönüşür.'),
      h('div.form-heading', 'Bölgeler (sıra önemli)'),
      list,
      h('div.faint', 'Kesişen hacim listede ALTTA olan gövdeye verilir: en alttaki gövde bütün kalır, üsttekiler ondan oyulur. ',
        'Örnek: boru cidarı (üstte, katı) ve içinden geçen akış hacmi (altta, akışkan). Yalnızca birbirine değen gövdeler (ör. kart üstünde çip) olduğu gibi kalır.'),
      mode === 'convert' ? h('div.faint', '"Çıkar" düğümü bölmeye çevrilir: hedef gövde oyulmuş hâliyle kalır, çıkarılan gövdeler de ayrı bölge olarak korunur.') : null);
    modal({ title: 'Bölgelere ayır (çok bölgeli model)', body, actions: [{ label: 'Vazgeç' }, { label: 'Bölgelere ayır', primary: true, onClick: () => {
      const names = rows.map((r) => word(r.name));
      if (new Set(names).size !== names.length) { toast('Bölge adları birbirinden farklı olmalı', 'warn'); return false; }
      let node;
      commit((mm) => {
        if (mode === 'new') {
          node = newNode(mm, 'partition', { children: rows.map((r) => r.id) });
          node.params = {};
        } else {
          node = mode === 'convert' ? toPartition(mm, target) : byId(mm, target);
          node.children = rows.map((r) => r.id);
        }
        node.parts = {};
        // ad gövde adıyla aynıysa saklanmaz: gövde sonradan yeniden adlandırılırsa bölge adı da onu izler
        for (const r of rows) { const nm = word(r.name); node.parts[r.id] = nm === byId(mm, r.id).name ? { kind: r.kind } : { name: nm, kind: r.kind }; }
      });
      ST.partNote = { id: node.id, rows: rows.map((r) => ({ id: r.id, name: word(r.name), kind: r.kind })) };   // parçalar hesaplanınca bildirilir (partNote)
      setSel([node.id]);
      return true;
    } }] });
  }

  /** Giriş / çıkış adı taşıyan dış yüzü olmayan akışkan bölgelerin adları (bütün dış yüzleri tek duvar yaması olur) */
  function fluidsWithoutIO(R) {
    const out = [];
    for (const r of R.regions) {
      if (r.kind !== 'fluid' || !r.free.length) continue;
      const names = new Set(r.free.map((q) => tagName(ST.model, q.tag)));
      if (![...names].some((x) => /inlet|outlet|giris|cikis/i.test(x))) out.push(r.name);
    }
    return out;
  }

  /** "Bölgelere ayır" sonrası bildirim: parçalar hesaplanınca kaç bölgenin oluştuğunu söyler; boş kalan gövde varsa uyarır */
  function partNote(R) {
    const pn = ST.partNote;
    if (!pn || !R) return;
    ST.partNote = null;
    const got = new Set(R.regions.filter((r) => r.node.id === pn.id).map((r) => r.src));
    const empty = pn.rows.filter((r) => !got.has(r.id));
    if (empty.length) {
      toast(`${empty.map((r) => r.name).join(', ')} boş kaldı: tümüyle listede altındaki gövdenin içinde. Özellikler → "Mesh bölgeleri" listesinde sırayı değiştirin (içteki gövde altta olmalı).`, 'warn', 12000);
      return;
    }
    // model bu hâliyle dışa aktarılamıyorsa "oluşturuldu, sıradaki adım dışa aktarım" demek yanıltır
    if (R.blockers.length) { toast(`Bölgeler oluşturuldu ama model bu hâliyle dışa aktarılamaz: ${R.blockers[0]}`, 'warn', 14000); return; }
    const list = pn.rows.map((r) => `${r.name} (${KIND_LABEL[r.kind]})`).join(', ');
    const io = fluidsWithoutIO(R).length;
    toast(io ? `${pn.rows.length} bölge oluşturuldu: ${list}. Önce akışkanın giriş / çıkış yüzlerine Sınırlar bölümünde "Yüz seçerek adlandır" ile inlet ve outlet adını verin; sonra Dışa aktar bölümünde "Çok bölgeli olarak dışa aktar".`
      : `${pn.rows.length} bölge oluşturuldu: ${list}. Sıradaki adım: Dışa aktar bölümünde "Çok bölgeli olarak dışa aktar".`, 'ok', 10000);
  }

  /** Bölmenin çocuğu bir işlemle sarılınca bölgenin adı ve türü yeni düğüme geçer (yoksa akışkan bölge sessizce katı olurdu) */
  function keepRegion(m, par, oldId, newId) {
    if (!par || !isPartition(par)) return;
    const pi = partInfo(m, par, oldId);
    par.parts = par.parts || {};
    par.parts[newId] = pi.kind ? { name: pi.name, kind: pi.kind } : { name: pi.name };
  }

  function boolOp(op) {
    const ids = ST.sel.filter(isBody);
    if (!noPartition(ids)) return;
    if (ids.length < 2) { toast('Boolean için en az iki gövde seçin (ağaçta ya da 3B görünümde Ctrl+tık).', 'warn'); return; }
    // yalnızca üst düzey gövdeler ya da aynı ebeveynin çocukları
    const parents = new Set(ids.map((id) => (parentOf(ST.model, id) || {}).id || ''));
    if (parents.size > 1) { toast('Seçili gövdeler aynı düzeyde olmalı', 'warn'); return; }
    let node;
    commit((m) => {
      const par = parentOf(m, ids[0]);
      node = newNode(m, 'boolean', { op, children: ids.slice() });
      node.params = {};
      if (par) {
        const i = par.children.indexOf(ids[0]);
        par.children = par.children.filter((c) => !ids.includes(c));
        par.children.splice(Math.min(i, par.children.length), 0, node.id);
        keepRegion(m, par, ids[0], node.id);
      }
      const first = byId(m, ids[0]);
      node.name = word(`${first.name}_${{ union: 'birlesim', subtract: 'fark', intersect: 'kesisim' }[op]}`);
    });
    setSel([node.id]);
  }

  function tunnelDialog() {
    const ids = ST.sel.filter((id) => isBody(id) && !parentOf(ST.model, id));
    if (!noPartition(ids)) return;
    if (!ids.length) { toast('Önce çevrelenecek üst düzey gövde(ler)i seçin (ağaçta ya da 3B görünümde).', 'warn'); return; }
    const o = { mode: 'external', up: 3, down: 6, side: 2, top: 3, bottom: 3, ground: false, symmetry: false, offset: 0.1 };
    const k = (label, key, help) => row(label, num(o[key], (v) => { o[key] = Math.max(0, v); }), help, { unit: '×' });
    const dyn = h('div.form');
    const body2 = () => {
      clear(dyn);
      if (o.mode === 'external') {
        dyn.append(
          k('Giriş payı', 'up', 'Gövdenin önünde, gövde boyu (x) katı olarak'),
          k('Çıkış payı', 'down', 'Gövdenin arkasında, gövde boyu katı (art iz için ≥ 5)'),
          k('Yan pay', 'side', 'Her yanda, gövde genişliği (y) katı'),
          k('Üst pay', 'top', 'Gövde yüksekliği (z) katı'),
          k('Alt pay', 'bottom', 'Zemin yoksa gövde yüksekliği katı'),
          row('Zemin (ground)', toggle(o.ground, (v) => { o.ground = v; }), 'Açıkken kutunun tabanı gövdenin en altındadır ve "ground" yamasıdır (yol/zemin)'),
          row('Simetri düzlemi', toggle(o.symmetry, (v) => { o.symmetry = v; }), 'Yarım model: kutu gövdenin y orta düzleminden başlar, o yüz "symmetry" olur'));
      } else {
        dyn.append(k('Pay', 'offset', 'Tüm yönlerde, en büyük gövde boyutunun katı'), h('div.faint', 'Yan/üst/alt yüzler "walls" olur.'));
      }
    };
    const body = h('div.form',
      row('Tür', select([['external', 'Dış akış (araç, kanat… çevresinde)'], ['internal', 'İç akış (gövdeyi ince bir kutuyla sar)']], o.mode, (v) => { o.mode = v; body2(); })),
      h('div.faint', 'Akış +x yönündedir. Kutu x min = inlet, x maks = outlet olur; gövde yüzeyleri kendi adlarını korur.'),
      h('div.faint', 'Gövde katı olarak da çözülecekse (ör. boru cidarı ve içindeki akışkan: eşlenik ısı transferi) bunun yerine gövdeleri seçip "Bölgelere ayır…" kullanın.'));
    body2();
    body.appendChild(dyn);
    modal({ title: 'Akış alanı oluştur', body, actions: [{ label: 'Vazgeç' }, { label: 'Oluştur', primary: true, onClick: () => {
      const polys = [];
      for (const id of ids) polys.push(...ST.ev.solid(ST.model, id));
      if (!polys.length) { toast('Seçili gövde boş', 'warn'); return false; }
      const bb = bounds(polys);
      let made;
      commit((m) => { made = addTunnel(m, ids, bb, o).bool; });
      setSel([made.id]);
      fit();
      toast('Akış alanı oluşturuldu. Yama adları: inlet, outlet, ' + (o.mode === 'internal' ? 'walls' : 'sides (kaymalı uzak alan)') + (o.ground ? ', ground' : '') + (o.symmetry ? ', symmetry' : '')
        + '. Mesh sihirbazı bunu iç akış olarak meshler.', 'ok', 6000);
    } }] });
  }

  async function checkpoint() {
    const v = await promptDialog('Kaydet noktası adı (sürüm listesinde görünür):', 'nokta');
    if (!v) return;
    try {
      await api.post('cad/save', { case: S.case, name: ST.name, model: ST.model, checkpoint: true, label: v });
      ST.lastSaved = JSON.stringify(ST.model);
      setStatus('kaydedildi');
      toast(`"${v}" kaydet noktası oluşturuldu`, 'ok', 2500);
    } catch (e) { toast(e.message, 'error'); }
  }

  async function versionsDialog() {
    flushSave();
    let vs = [];
    try { vs = (await api.get('cad/history', { case: S.case, name: ST.name })).versions; } catch (e) { toast(e.message, 'error'); return; }
    if (!vs.length) { toast('Henüz sürüm yok (5 dakikada bir otomatik, ya da "Kaydet noktası oluştur")', 'info', 4000); return; }
    const box = h('div.stack');
    let dlg;
    for (const v of vs) {
      box.appendChild(h('div.hstack',
        h('span.grow', new Date(v.time * 1000).toLocaleString(mfLocale()), v.label ? h('b', ' · ' + v.label) : (v.checkpoint ? ' · kaydet noktası' : '')),
        btn('Geri yükle', async () => {
          try {
            const r = await api.get('cad/history_model', { case: S.case, name: ST.name, id: v.id });
            const nm = JSON.parse(JSON.stringify(r.model));
            commit((m) => { for (const kk of Object.keys(m)) delete m[kk]; Object.assign(m, nm); });
            ST.sel = [];
            resetView();
            await loadImports();
            drawAll();
            fit();
            toast('Sürüm geri yüklendi (Ctrl+Z ile geri alınabilir)', 'ok', 3000);
            dlg.close();
          } catch (e) { toast(e.message, 'error'); }
        }, { small: true })));
    }
    dlg = modal({ title: `Sürümler: ${ST.name} (son ${vs.length})`, body: box, actions: [{ label: 'Kapat' }] });
  }

  function patternOp() {
    const ids = ST.sel.filter(isBody);
    if (!noPartition(ids)) return;
    if (ids.length !== 1) { toast('Dizi için tek gövde seçin', 'warn'); return; }
    let node;
    commit((m) => {
      const par = parentOf(m, ids[0]);
      node = newNode(m, 'pattern', { children: [ids[0]] });
      node.params = { mode: 'linear', count: 3, step: [1.5, 0, 0], axis: 'z', angle: 360, centre: [0, 0, 0] };
      if (par) { par.children.splice(par.children.indexOf(ids[0]), 1, node.id); keepRegion(m, par, ids[0], node.id); }
    });
    setSel([node.id]);
  }

  // ---------------------------------------------------------------------------------------------
  // radyus / pah: seçili gövde yeni düğüme sarılır, kenarları 3B görünümde tıklanarak seçilir
  // ---------------------------------------------------------------------------------------------
  function filletOp() {
    const ids = ST.sel.filter(isBody);
    if (!noPartition(ids)) return;
    if (ids.length !== 1) { toast('Radyus / pah için tek gövde seçin', 'warn'); return; }
    const r = niceNum(bodySize(ids[0]) * 0.05);
    let node;
    commit((m) => {
      const par = parentOf(m, ids[0]);
      node = newNode(m, 'fillet', { children: [ids[0]] });
      node.params = { mode: 'round', r, seg: 8, edges: [], eseq: 0 };
      if (par) { par.children.splice(par.children.indexOf(ids[0]), 1, node.id); keepRegion(m, par, ids[0], node.id); }
    });
    ST.edgeMode = node.id;
    setSel([node.id]);
    toast('3B görünümde yuvarlatılacak kenarlara tıklayın (yeniden tıklamak seçimden çıkarır). Esc: kenar seçimini bitir', 'info', 6000);
  }

  function syncHover() {
    if (ST.edgeMode && !offHover) offHover = scene.v.on('hover', onHover);
    else if (!ST.edgeMode && offHover) { offHover(); offHover = null; }
  }

  function setEdgeMode(id) {
    if (id && ST.faceMode) { ST.faceMode = false; ST.faceSel = []; drawBoundaries(); }
    ST.edgeMode = id || null;
    ST.edgeHover = null;
    syncHover();
    drawProps();
    redraw();
    if (id) toast('3B görünümde kenarlara tıklayın (yeniden tıklamak seçimden çıkarır). Esc: bitir', 'info', 4000);
  }

  /** Noktayı 3×4 matrisle taşı (render içindeki yardımcılar return'den sonra: fonksiyon bildirimi olmalı) */
  function xfPt(M, p) {
    return M ? [M[0] * p[0] + M[1] * p[1] + M[2] * p[2] + M[3], M[4] * p[0] + M[5] * p[1] + M[6] * p[2] + M[7], M[8] * p[0] + M[9] * p[1] + M[10] * p[2] + M[11]] : p;
  }

  /**
   * Radyus düğümünün çocuğunun kenarları (dünya koordinatlarında) ve düğümün sonucu. Önbellek çocuk katısına
   * (Evaluator önbelleğindeki dizi) ve yerleşim matrisine bağlıdır.
   * @returns {{E: object[], byKey: Map, segs: {key, p, q}[], size: number}|null}
   */
  function edgeData(n) {
    if (!n || !isFillet(n)) return null;
    const c = (n.children || [])[0];
    if (!c || !byId(ST.model, c)) return null;
    let src;
    try { src = ST.ev.solid(ST.model, c); } catch { return null; }
    const W = placement(ST.model, c);
    const wkey = JSON.stringify(W);
    const C = ST.edgeCache;
    if (C && C.src === src && C.wkey === wkey) return C;
    const E = edgesOf(src);
    const byKey = new Map(), segs = [];
    for (const e of E) {
      const l = e.segs.map((s) => ({ key: e.key, p: xfPt(W, s.p), q: xfPt(W, s.q) }));
      byKey.set(e.key, l);
      segs.push(...l);
    }
    let size = 1;
    if (src.length) { const b = bounds(W ? transform(src, W) : src); size = Math.max(b[1][0] - b[0][0], b[1][1] - b[0][1], b[1][2] - b[0][2]) || 1; }
    ST.edgeCache = { src, wkey, E, byKey, segs, size };
    return ST.edgeCache;
  }

  /** Tıklanan / imlecin altındaki kenarın anahtarı: kenar çizgisi ya da (yüzeye tıklandıysa) en yakın kenar */
  function edgeAt(hit) {
    if (!hit || !hit.id || !ST.edgeMode) return null;
    const D = edgeData(byId(ST.model, ST.edgeMode));
    if (!D) return null;
    if (hit.id === 'cadX:cand' || hit.id === 'cadX:sel') {
      const arr = hit.id === 'cadX:cand' ? D.cand : D.chosen;
      return (arr && arr[hit.index]) || null;
    }
    if (hit.id !== 'cadX:body' || !hit.point) return null;
    const n = byId(ST.model, ST.edgeMode);
    const tol = Math.max(2.5 * Math.abs(Number(n.params.r) || 0), 0.02 * D.size);
    let best = null, bd = tol;
    const X = hit.point;
    for (const s of D.segs) {
      const d = [s.q[0] - s.p[0], s.q[1] - s.p[1], s.q[2] - s.p[2]];
      const L2 = d[0] * d[0] + d[1] * d[1] + d[2] * d[2] || 1e-300;
      const t = Math.max(0, Math.min(1, ((X[0] - s.p[0]) * d[0] + (X[1] - s.p[1]) * d[1] + (X[2] - s.p[2]) * d[2]) / L2));
      const dist = Math.hypot(s.p[0] + d[0] * t - X[0], s.p[1] + d[1] * t - X[1], s.p[2] + d[2] * t - X[2]);
      if (dist < bd) { bd = dist; best = s.key; }
    }
    return best;
  }

  /** Kenarı seçime ekle / seçimden çıkar. Yeni kenarın a yüzü alanı büyük olandır (yüzey adı ondan gelir). */
  function toggleEdge(key) {
    const fid = ST.edgeMode;
    const D = edgeData(byId(ST.model, fid));
    const E = D && D.E.find((x) => x.key === key);
    if (!E) return;
    commit((m) => {
      const x = byId(m, fid);
      const p = x.params;
      p.edges = p.edges || [];
      const i = p.edges.findIndex((e) => pairKey(e) === key);
      if (i >= 0) { const [old] = p.edges.splice(i, 1); if (x.regions) delete x.regions[old.id]; return; }
      addEdges(p, [E]);
    });
  }

  /** Kenarları ekle (kimlik r<k>, k = sıradaki numara; silinmiş kimlik yeniden kullanılmaz) */
  function addEdges(p, list) {
    p.edges = p.edges || [];
    let k = Math.max(p.eseq || 0, ...p.edges.map((e) => +(/^r(\d+)$/.exec(e.id) || [0, 0])[1]));
    const have = new Set(p.edges.map(pairKey));
    for (const E of list) {
      if (have.has(E.key)) continue;
      const big = (E.area[E.a] || 0) >= (E.area[E.b] || 0);
      p.edges.push({ id: `r${++k}`, a: big ? E.a : E.b, b: big ? E.b : E.a });
      have.add(E.key);
    }
    p.eseq = k;
  }

  function edgeLabel(e) { return `${faceLabel(ST.model, e.a)} ↔ ${faceLabel(ST.model, e.b)}`; }

  function drawEdgeHover() {
    const D = ST.edgeMode && edgeData(byId(ST.model, ST.edgeMode));
    const l = D && ST.edgeHover ? D.byKey.get(ST.edgeHover) : null;
    if (!l || !l.length) { if (scene.v.has('cadX:hov')) scene.v.remove('cadX:hov'); return; }
    const pos = [];
    for (const s of l) pos.push(...s.p, ...s.q);
    scene.v.addLines('cadX:hov', { positions: new Float32Array(pos), indices: Uint32Array.from({ length: pos.length / 3 }, (_, i) => i),
      color: FSEL, width: 5, group: 'cad', pickable: false, name: 'kenar (imleç)' });
  }

  /** Kenar seçim kipi: radyus düğümünün sonucu (tıklamada örtücü) + çocuğun bütün keskin kenarları (seçililer turuncu) */
  function drawEdgeMode(n) {
    const m = ST.model;
    const D = edgeData(n);
    if (!D) return;
    try {
      const res = ST.ev.solid(m, n.id);
      const W = placement(m, n.id);
      if (res.length) addBody('cadX:body', meshOf(W ? transformMemo(res, W) : res), PALETTE[0], { name: `${n.name} (sonuç)` });
    } catch { /* hesap hatası özelliklerde gösterilir */ }
    const chosen = new Set(((n.params || {}).edges || []).map(pairKey));
    for (const sel of [false, true]) {
      const pos = [], keys = [];
      for (const s of D.segs) {
        if (chosen.has(s.key) !== sel) continue;
        pos.push(...s.p, ...s.q);
        keys.push(s.key);
      }
      if (sel) D.chosen = keys; else D.cand = keys;
      if (!keys.length) continue;
      scene.v.addLines(sel ? 'cadX:sel' : 'cadX:cand', { positions: new Float32Array(pos), indices: Uint32Array.from({ length: pos.length / 3 }, (_, i) => i),
        color: sel ? ESEL : ECAND, width: sel ? 4 : 2.2, group: 'cad', pickable: true, name: sel ? `${n.name}: seçili kenarlar` : `${n.name}: kenarlar` });
    }
    drawEdgeHover();
  }

  /** transform sonucunu önbellekle (aynı katı + aynı matris → aynı dizi; meshOf önbelleği tutsun) */
  function transformMemo(polys, W) {
    const k = JSON.stringify(W);
    const C = ST.edgeResMemo;
    if (C && C.polys === polys && C.k === k) return C.out;
    const out = transform(polys, W);
    ST.edgeResMemo = { polys, k, out };
    return out;
  }

  function duplicate() {
    let ids = ST.sel.filter((id) => byId(ST.model, id));
    if (ids.some((id) => isPartition(byId(ST.model, id)))) {
      // kopya bölme aslıyla örtüşür ve bölgeler yalnızca kendi bölmesinde ayrılır: çoğaltılmaz
      toast('Bölme düğümü çoğaltılamaz: bölgeler tek bir bölmede toplanmalıdır. İçindeki gövdeyi çoğaltıp bölmeye "Gövde ekle" ile ekleyin.', 'warn', 8000);
      ids = ids.filter((id) => !isPartition(byId(ST.model, id)));
    }
    if (!ids.length) return;
    const created = [];
    commit((m) => {
      for (const id of ids) {
        const nid = cloneSubtree(m, id);
        const n = byId(m, nid);
        // kopyayı biraz kaydır ki görünsün
        const sz = bodySize(id);
        n.tf = n.tf || { t: [0, 0, 0], r: [0, 0, 0], s: [1, 1, 1] };
        n.tf.t = [n.tf.t[0] + sz * 0.6, n.tf.t[1], n.tf.t[2]];
        created.push(nid);
      }
    });
    setSel(created);
  }

  async function delSelected() {
    const ids = ST.sel.filter((id) => byId(ST.model, id));
    if (!ids.length) return;
    const bl = deleteBlockers(ST.model, ids);
    if (bl.length) {
      for (const b of bl) toast(`"${b.sketch.name}" taslağı silinemez: ${b.users.map((u) => u.name).join(', ')} bu taslağı kullanıyor. Önce o özellikleri silin ya da başka bir taslağa bağlayın.`, 'error', 7000);
      return;
    }
    commit((m) => { for (const id of ids) if (byId(m, id)) removeNode(m, id); });
    setSel([]);
  }

  function bodySize(id) {
    try {
      const p = ST.ev.solid(ST.model, id);
      if (!p.length) return 1;
      let mn = [Infinity, Infinity, Infinity], mx = [-Infinity, -Infinity, -Infinity];
      for (const q of p) for (const v of q.v) for (let k = 0; k < 3; k++) { mn[k] = Math.min(mn[k], v[k]); mx[k] = Math.max(mx[k], v[k]); }
      return Math.max(mx[0] - mn[0], mx[1] - mn[1], mx[2] - mn[2]) || 1;
    } catch { return 1; }
  }

  function setSel(ids, piece = null) {
    ST.sel = ids.filter((id) => byId(ST.model, id));
    if (ST.edgeMode && !(ST.sel.length === 1 && ST.sel[0] === ST.edgeMode)) { ST.edgeMode = null; ST.edgeHover = null; syncHover(); }
    ST.piece = ST.sel.length === 1 && isPartition(byId(ST.model, ST.sel[0])) ? piece : null;
    drawTree();
    drawProps();
    redraw();
  }

  // =============================================================================================
  // drawing
  // =============================================================================================
  function drawAll(full = true) {
    if (full) drawModelSel();
    drawTree();
    drawProps();
    redraw();
  }

  function drawTree() {
    clear(tree);
    const m = ST.model;
    selInfo.textContent = ST.sel.length > 1 ? `${ST.sel.length} gövde seçili (sıra: ${ST.sel.map((id) => byId(m, id)).filter(Boolean).map((n) => n.name).join(' → ')})` : '';
    if (!m.nodes.length) {
      tree.appendChild(empty('Model boş. Yukarıdan bir gövde ekleyin.', 'cad'));
      return;
    }
    let regNow = [];
    if (m.nodes.some(isPartition) && ST.ev.hasPieces(m)) { try { regNow = regionsOf(m, ST.ev); } catch { regNow = []; } }
    const rowOf = (n, depth, role) => {
      const err = ST.ev.errors.get(n.id);
      const note = ST.ev.notes.get(n.id);
      const r = h('div.cad-row', { class: (ST.sel.includes(n.id) ? 'sel ' : '') + (n.hidden ? 'off' : ''), style: { paddingLeft: 6 + depth * 16 + 'px' }, title: err || note || '' },
        n.kind === 'boolean' ? h('span.cad-op', { union: '∪', subtract: '−', intersect: '∩' }[n.op] || '?') : icon(KINDS[n.kind] ? KINDS[n.kind].icon : 'cube', 14),
        h('span.grow.cad-name', n.name),
        isSketch(n) ? h('span.cad-plane', planeLabel(n.params.plane)) : null,
        isPartition(n) ? (() => {
          const all = (n.children || []).length;
          const real = ST.ev.hasPieces(m) ? regNow.filter((x) => x.node.id === n.id).length : all;
          return h('span.cad-role', { class: real < all ? 'warn' : '', title: real < all ? 'Bazı gövdeler boş kaldı (tümüyle altlarındaki gövdenin içinde): Özellikler bölümünde sırayı değiştirin' : '' },
            real < all ? `${real} / ${all} bölge` : `${all} bölge`);
        })() : null,
        role && role.region ? h('span.cad-role', { class: 'cad-kind-' + role.kind, title: `Bölge: ${role.region}` }, KIND_LABEL[role.kind]) : null,
        role && !role.region ? h('span.cad-role', role) : null,
        err ? h('span.badge.error', 'hata') : null,
        !err && ST.ev.notes.get(n.id) ? h('span.badge.warn', { title: ST.ev.notes.get(n.id) }, '⚠') : null,
        isSketch(n) ? h('button.eye', { type: 'button', title: 'Taslağı düzenle', onclick: (e) => { e.stopPropagation(); editSketch(n.id); } }, icon('sketch', 13)) : null,
        depth === 0 ? h('button.eye', { type: 'button', title: isSketch(n) ? (n.hidden ? 'Taslağı 3B görünümde göster' : 'Taslağı 3B görünümde gizle') : (n.hidden ? 'Göster (dışa aktarıma dahil)' : 'Gizle (dışa aktarılmaz)'), onclick: (e) => {
          e.stopPropagation();
          commit((mm) => { const x = byId(mm, n.id); x.hidden = !x.hidden; });
        } }, icon(n.hidden ? 'eyeOff' : 'eye', 13)) : null,
        h('button.eye', { type: 'button', title: 'İşlemler', onclick: (e) => { e.stopPropagation(); rowMenu(e.currentTarget, n); } }, icon('dots', 13)));
      r.addEventListener('click', (e) => {
        if (e.ctrlKey || e.metaKey || e.shiftKey) setSel(ST.sel.includes(n.id) ? ST.sel.filter((x) => x !== n.id) : [...ST.sel, n.id]);
        else setSel([n.id]);
      });
      r.addEventListener('dblclick', () => (isSketch(n) ? editSketch(n.id) : rename(n)));
      tree.appendChild(r);
      (n.children || []).forEach((c, i) => {
        const ch = byId(m, c);
        if (!ch) return;
        let rl = null;
        if (n.kind === 'boolean') rl = i === 0 ? 'hedef' : ({ union: '+ ekle', subtract: '− araç', intersect: '∩ araç' }[n.op]);
        if (n.kind === 'pattern' || isFillet(n)) rl = 'kaynak';
        if (isPartition(n)) { const rg = regNow.find((x) => x.node.id === n.id && x.src === c); rl = rg ? { region: rg.name, kind: rg.kind } : 'boş'; }
        rowOf(ch, depth + 1, rl);
      });
    };
    for (const n of topLevel(m)) rowOf(n, 0, null);
    const sks = sketches(m);
    if (sks.length) {
      tree.appendChild(h('div.cad-group', 'Taslaklar'));
      for (const sk of sks) rowOf(sk, 0, null);
    }
  }

  function rowMenu(anchor, n) {
    const isTop = !parentOf(ST.model, n.id);
    const par = parentOf(ST.model, n.id);
    menu(anchor, [
      isSketch(n) ? { label: 'Taslağı düzenle…', icon: 'sketch', onClick: () => editSketch(n.id) } : null,
      isSketch(n) ? { label: 'Bu taslaktan çek', icon: 'extrude', onClick: () => { setSel([n.id]); addFeature('sk_extrude'); } } : null,
      isSketch(n) ? { label: 'Bu taslaktan döndür', icon: 'revolve', onClick: () => { setSel([n.id]); addFeature('sk_revolve'); } } : null,
      n.kind === 'extrude' || n.kind === 'revolve' ? { label: 'Taslak düzenleyicide aç (taslağa dönüştür)…', icon: 'sketch', onClick: () => convertLegacy(n.id) } : null,
      { label: 'Yeniden adlandır…', onClick: () => rename(n) },
      { label: 'Kopyala', icon: 'copy', onClick: () => { setSel([n.id]); duplicate(); } },
      { label: 'Odaklan', icon: 'fit', onClick: () => fit([n.id]) },
      n.kind === 'boolean' && n.op === 'subtract' && isTop ? { label: 'Bölgelere ayır (çıkarılan gövdeyi koru)…', icon: 'layers', onClick: () => partitionDialog(n.id) } : null,
      isPartition(n) ? { label: 'Çıkarma işlemine çevir (tek katı)', onClick: () => { commit((m) => toSubtract(m, n.id)); setSel([n.id]); } } : null,
      isFillet(n) ? { label: 'Kenar seç (3B görünümde)', icon: 'target', onClick: () => { setSel([n.id]); setEdgeMode(n.id); } } : null,
      n.children ? { label: n.kind === 'boolean' ? 'Boolean\'ı çöz (işlenenleri ayır)' : isPartition(n) ? 'Bölmeyi çöz (gövdeleri ayır)' : isFillet(n) ? 'Radyusu kaldır (gövdeyi geri al)' : 'Diziyi çöz', onClick: () => { commit((m) => dissolve(m, n.id)); setSel(n.children.slice()); } } : null,
      !isTop ? { label: 'Üst düzeye çıkar (işlemden ayır)', onClick: () => {
        commit((m) => {
          const p = byId(m, par.id);
          p.children = p.children.filter((c) => c !== n.id);
          if (!p.children.length) removeNode(m, p.id);
        });
        setSel([n.id]);
      } } : null,
      '-',
      { label: 'Sil', icon: 'trash', danger: true, onClick: () => { setSel([n.id]); delSelected(); } },
    ].filter(Boolean));
  }

  async function rename(n) {
    const v = await promptDialog('Ad (yama adlarında; bölge adı ayrıca verilmediyse onda da kullanılır):', n.name);
    if (!v) return;
    commit((m) => { byId(m, n.id).name = word(v); });
  }

  // ---------------------------------------------------------------------------------------------
  // properties
  // ---------------------------------------------------------------------------------------------
  function drawProps() {
    clear(props);
    const ids = ST.sel.filter((id) => byId(ST.model, id));
    if (!ids.length) { props.appendChild(h('div.muted', 'Düzenlemek için ağaçtan ya da 3B görünümden bir gövde seçin.')); return; }
    if (ids.length > 1) {
      props.appendChild(h('div.muted', `${ids.length} gövde seçili. Boolean işlemi yapabilir, kopyalayabilir ya da silebilirsiniz.`));
      if (ids.every((id) => !parentOf(ST.model, id)) && !ids.some((id) => isPartition(byId(ST.model, id)))) {
        props.appendChild(h('div.info-box', 'Gövdeler ayrı mesh bölgeleri (akışkan / katı) olacaksa birleştirmek ya da çıkarmak yerine bölgelere ayırın: hiçbir gövde silinmez, ortak yüzeyler arayüz olur. ',
          btn('Bölgelere ayır…', () => partitionDialog(), { small: true, icon: 'layers', cls: 'box-btn' })));
      }
      return;
    }
    const n = byId(ST.model, ids[0]);
    const set = (fn) => commit((m) => fn(byId(m, n.id)));
    const f = h('div.form');
    f.appendChild(row('Ad', input(n.name, (v) => set((x) => { x.name = word(v); })), 'Bölge (yama) adları bu addan türetilir'));
    const P = n.params || {};
    const numRow = (label, key, help, unit = unitOf(), opt = {}) => f.appendChild(row(label, num(P[key] ?? (key === 'angle' ? 360 : P[key]), (v) => set((x) => { x.params[key] = opt.int ? Math.max(opt.min ?? 1, Math.round(v)) : v; }), opt), help, { unit }));
    if (isSketch(n)) {
      sketchProps(n, f, set);
      props.appendChild(f);
      return;
    }
    if (n.kind === 'box') {
      f.appendChild(row('Boyut (dx dy dz)', vec3(P.size, (v) => set((x) => { x.params.size = v.map(Math.abs); })), null, { unit: unitOf() }));
    } else if (n.kind === 'cylinder') {
      numRow('Yarıçap', 'r'); numRow('Yükseklik', 'h'); numRow('Segment', 'n', 'Çevredeki yüz sayısı (pürüzsüzlük)', '', { int: true, min: 3 });
    } else if (n.kind === 'cone') {
      numRow('Alt yarıçap', 'r1'); numRow('Üst yarıçap', 'r2', '0 → sivri koni'); numRow('Yükseklik', 'h'); numRow('Segment', 'n', null, '', { int: true, min: 3 });
    } else if (n.kind === 'sphere') {
      numRow('Yarıçap', 'r'); numRow('Segment', 'n', 'Boylam sayısı (enlem = yarısı)', '', { int: true, min: 6 });
    } else if (n.kind === 'torus') {
      numRow('Ana yarıçap R', 'R'); numRow('Kesit yarıçapı r', 'r'); numRow('Segment (ana)', 'n', null, '', { int: true, min: 6 }); numRow('Segment (kesit)', 'm', null, '', { int: true, min: 3 });
    } else if (n.kind === 'tube') {
      numRow('Dış yarıçap', 'ro'); numRow('İç yarıçap', 'ri'); numRow('Yükseklik', 'h'); numRow('Segment', 'n', null, '', { int: true, min: 3 });
    } else if (n.kind === 'bend') {
      numRow('Eğrilik yarıçapı R', 'R', 'Merkez çizgisinin dönüş yarıçapı (R > r)'); numRow('Boru yarıçapı r', 'r');
      numRow('Açı', 'angle', '90 → dik dirsek', '°');
      numRow('Segment (çevre)', 'n', 'Bağlanacak silindirin segment sayısıyla AYNI olursa birleşim yerinde artık yüz kalmaz', '', { int: true, min: 3 });
      numRow('Segment (yay)', 'm', 'Yay boyunca dilim sayısı', '', { int: true, min: 1 });
      f.appendChild(h('div.faint', 'Giriş ucu (R 0 0) merkezli, y=0 düzleminde; akış +y yönünde döner. Silindiri ucuna "Y" ekseniyle yerleştirin.'));
    } else if (n.kind === 'wedge') {
      f.appendChild(row('Boyut (x y z)', vec3(P.size, (v) => set((x) => { x.params.size = v.map(Math.abs); })), 'Dik üçgen kesit x–y düzleminde, z kalınlık', { unit: unitOf() }));
    } else if (n.kind === 'extrude' || n.kind === 'revolve') {
      const ta = h('textarea.inp.cad-pts', { rows: 3, spellcheck: false }, formatPoints(P.pts));
      ta.addEventListener('change', () => {
        const pts = parsePoints(ta.value);
        if (pts.length < 3) { toast('En az 3 nokta gerekli', 'warn'); return; }
        set((x) => { x.params.pts = pts; });
      });
      f.appendChild(row(n.kind === 'extrude' ? 'Profil (x y)…' : 'Profil (r z)…', ta,
        n.kind === 'extrude' ? 'x–y düzleminde kapalı profil noktaları, ör. (0 0) (1 0) (1 0.5) (0 0.5). Kenarlar sırayla side1, side2… yüzleridir.'
          : 'z ekseni etrafında döndürülecek (r z) noktaları; r ≥ 0. Eksen üzerindeki noktalar (r=0) kapalı uç verir. Kenarlar seg1, seg2… yüzleridir.'));
      f.appendChild(h('div.cad-profile', profileSvg(P.pts, n.kind === 'revolve')));
      f.appendChild(h('div.btn-row', btn('Taslak düzenleyicide aç…', () => convertLegacy(n.id), { small: true, icon: 'sketch',
        title: 'Nokta listesini düzenlenebilir bir taslağa ve taslaktan çekme/döndürme özelliğine dönüştürür; geometri ve yüz adları korunur' })));
      if (n.kind === 'extrude') numRow('Çekme yüksekliği (z)', 'h');
      else { numRow('Segment', 'n', null, '', { int: true, min: 3 }); numRow('Döndürme açısı', 'angle', '360 = tam devir; daha küçük açı kapaklı (capA/capB) dilim verir — dirsek/kanal kıvrımları için', '°'); }
    } else if (isSketchFeature(n)) {
      featureProps(n, f, set, numRow);
    } else if (n.kind === 'import') {
      const files = (S.summary.surfaces || []).filter((x) => /\.(stl|stla|stlb|obj|vtk|vtp)(\.gz)?$/i.test(x));
      f.appendChild(row('Dosya', select(files.map((x) => ['constant/triSurface/' + x, x]), P.path, async (v) => {
        try { ST.ev.setImport(v, await api.get('cad/surface', { case: S.case, path: v })); } catch (e) { toast(e.message, 'error'); return; }
        set((x) => { x.params.path = v; });
      })));
      const d = ST.ev.imports.get(P.path);
      if (d) f.appendChild(h('div.faint', `${d.tris.length.toLocaleString(mfLocale())} üçgen · bölgeler: ${d.regions.join(', ')}`));
    } else if (n.kind === 'boolean') {
      f.appendChild(row('İşlem', select(Object.entries(OPS), n.op, (v) => set((x) => { x.op = v; }))));
      const lst = h('div.stack.cad-operands');
      (n.children || []).forEach((c, i) => {
        const ch = byId(ST.model, c);
        if (!ch) return;
        lst.appendChild(h('div.hstack',
          h('span.cad-role', i === 0 ? 'hedef' : 'araç'), h('span.grow.mono', ch.name),
          iconBtn('chevD', 'Aşağı', () => set((x) => { const a = x.children; if (i < a.length - 1) [a[i], a[i + 1]] = [a[i + 1], a[i]]; }), { size: 13 }),
          i > 0 ? iconBtn('arrow', 'Hedef yap', () => set((x) => { const a = x.children; a.unshift(a.splice(i, 1)[0]); }), { size: 13 }) : null));
      });
      f.appendChild(row('İşlenenler', lst, 'Çıkar işleminde ilk gövde hedef, diğerleri araçtır. Sıra önemli.'));
      if (n.op === 'subtract' && !parentOf(ST.model, n.id)) {
        f.appendChild(h('div.info-box',
          'Çıkar işlemi tek bir katı bırakır: çıkarılan (araç) gövde modelden silinir. Araç gövde de ayrı bir bölge olarak kalsın istiyorsanız ',
          '(ör. boru cidarı katı, içi akışkan: çok bölgeli / eşlenik ısı transferi modeli) bu düğümü bölgelere ayırın.'));
        f.appendChild(h('div.btn-row', btn('Bölgelere ayır…', () => partitionDialog(n.id), { small: true, primary: true, icon: 'layers',
          title: 'Hedef gövde oyulmuş hâliyle kalır, çıkarılan gövdeler de ayrı bölge olur; ortak yüzeyleri bölge arayüzüdür' })));
      }
    } else if (isPartition(n)) {
      partitionProps(n, f, set);
    } else if (isFillet(n)) {
      filletProps(n, f, set, numRow);
    } else if (n.kind === 'pattern') {
      f.appendChild(row('Dizi tipi', select([['linear', 'Doğrusal'], ['polar', 'Dairesel']], P.mode, (v) => set((x) => { x.params.mode = v; }))));
      numRow('Adet (kaynak dahil)', 'count', null, '', { int: true, min: 1 });
      if (P.mode === 'polar') {
        f.appendChild(row('Eksen', select([['x', 'x'], ['y', 'y'], ['z', 'z']], P.axis || 'z', (v) => set((x) => { x.params.axis = v; }))));
        numRow('Toplam açı', 'angle', '360 → tam çevre eşit aralıklı', '°');
        f.appendChild(row('Merkez', vec3(P.centre || [0, 0, 0], (v) => set((x) => { x.params.centre = v; })), null, { unit: unitOf() }));
      } else {
        f.appendChild(row('Adım (dx dy dz)', vec3(P.step || [1, 0, 0], (v) => set((x) => { x.params.step = v; })), 'Ardışık kopyalar arası öteleme', { unit: unitOf() }));
      }
    }
    props.appendChild(f);

    // transform
    const tf = n.tf || { t: [0, 0, 0], r: [0, 0, 0], s: [1, 1, 1] };
    const tfForm = h('div.form',
      h('div.form-heading', n.kind === 'boolean' || n.kind === 'pattern' || isPartition(n) || isFillet(n) ? 'Dönüşüm (sonuca uygulanır, orijine göre)' : 'Konum ve yön'),
      row(n.kind === 'extrude' || n.kind === 'revolve' || n.kind === 'import' || isSketchFeature(n) ? 'Öteleme' : 'Merkez', vec3(tf.t, (v) => set((x) => { x.tf.t = v; })), null, { unit: unitOf() }),
      row('Döndürme (x y z)', vec3(tf.r, (v) => set((x) => { x.tf.r = v; }), { step: 15 }), 'Derece; önce x, sonra y, sonra z ekseni etrafında', { unit: '°' }),
      row('Ölçek (x y z)', vec3(tf.s, (v) => set((x) => { x.tf.s = v.map((a) => (a === 0 ? 1 : a)); }), { step: 0.1 }), 'Negatif değer aynalar (ör. y = −1 → xz düzlemine göre ayna)'),
      h('div.btn-row',
        ['cylinder', 'cone', 'tube', 'torus', 'revolve', 'extrude'].includes(n.kind) ? h('span.faint', 'Eksen:') : null,
        ...(['cylinder', 'cone', 'tube', 'torus', 'revolve', 'extrude'].includes(n.kind) ? [
          btn('X', () => set((x) => { x.tf.r = [0, 90, 0]; }), { small: true, title: 'Ekseni x yönüne çevir' }),
          btn('Y', () => set((x) => { x.tf.r = [-90, 0, 0]; }), { small: true, title: 'Ekseni y yönüne çevir' }),
          btn('Z', () => set((x) => { x.tf.r = [0, 0, 0]; }), { small: true, title: 'Ekseni z yönüne çevir' })] : []),
        btn('Ayna…', (e) => menu(e.currentTarget, ['x', 'y', 'z'].map((a, i) => ({ label: `${a} ekseninde ayna (${a} → −${a})`, onClick: () => set((x) => { x.tf.s[i] = -x.tf.s[i]; }) }))), { small: true }),
        btn('Dönüşümü sıfırla', () => set((x) => { x.tf = { t: [0, 0, 0], r: [0, 0, 0], s: [1, 1, 1] }; }), { small: true, ghost: true })));
    props.appendChild(tfForm);
    if (n.kind === 'box' && !tf.r.some((a) => a % 360) && tf.s.every((a) => a === 1)) {
      const half = P.size.map((s) => Math.abs(s) / 2);
      const mn = tf.t.map((c, i) => c - half[i]), mx = tf.t.map((c, i) => c + half[i]);
      props.appendChild(h('div.form',
        row('Min köşe', vec3(mn, (v) => set((x) => { const M = mx; x.params.size = v.map((a, i) => Math.abs(M[i] - a)); x.tf.t = v.map((a, i) => (a + M[i]) / 2); })), 'Kutuyu köşe koordinatlarıyla tanımlayın (ör. akış alanı)', { unit: unitOf() }),
        row('Maks köşe', vec3(mx, (v) => set((x) => { const N = mn; x.params.size = v.map((a, i) => Math.abs(a - N[i])); x.tf.t = v.map((a, i) => (a + N[i]) / 2); })), null, { unit: unitOf() })));
    }

    // regions
    if (!['boolean', 'pattern', 'partition'].includes(n.kind)) {
      const faces = facesOf(n, ST.ev.imports.get(P.path), ST.model);
      const rg = h('div.form', h('div.form-heading', 'Yüzey bölgeleri (snappy yama adları)'),
        h('div.faint', isFillet(n) ? 'Ad verilmezse radyus / pah yüzeyi komşu yüzün adını alır (giriş / çıkış adlı yüzü atlar).'
          : 'Daha kolayı: Sınırlar bölümünde "Yüz seçerek adlandır"a basıp yüzlere 3B görünümde tıklayın.'),
        isFillet(n) ? null : row(n.kind === 'import' ? 'Dosyadaki bölgeleri koru' : 'Her yüzey ayrı bölge', toggle(n.split, (v) => set((x) => { x.split = v; })),
          n.kind === 'import' ? 'Kapalıysa tüm yüzey gövde adını alır' : 'Açıkken her yüzey ad_yüz biçiminde ayrı bölge olur; aşağıdan tek tek yeniden adlandırılabilir (ör. inlet, outlet)'));
      // grup adlandırma (profil / döndürme): tüm yan yüzler ve kapaklar tek adla
      if (n.kind === 'extrude' || n.kind === 'revolve' || isSketchFeature(n)) {
        for (const g of ['@sides', '@caps']) {
          rg.appendChild(row(GROUP_LABELS[g], input((n.regions || {})[g] || '', (v) => set((x) => {
            x.regions = x.regions || {};
            if (v.trim()) x.regions[g] = word(v); else delete x.regions[g];
          }), { placeholder: 'ör. ' + (g === '@sides' ? 'wing' : 'frontAndBack') }), 'Tek tek verilen ad bunun önüne geçer', { cls: 'cad-face' }));
        }
      }
      rg.appendChild(row('Hepsine aynı ad ver', input((n.regions || {})['@all'] || '', (v) => set((x) => {
        x.regions = x.regions || {};
        if (v.trim()) x.regions['@all'] = word(v); else delete x.regions['@all'];
      }), { placeholder: 'ör. walls' }), 'Tüm yüzleri tek yamaya toplar (tek tek / grup adı verilenler hariç)', { cls: 'cad-face' }));
      if (faces.length <= 40) {
        for (const key of faces) {
          const def = isFillet(n) ? filletDefaultName(ST.model, n, key) : (() => { const t = { ...n, regions: {} }; return regionName(t, key); })();
          const lbl = isFillet(n) ? `${P.mode === 'chamfer' ? 'Pah' : 'Radyus'} yüzeyi (${key})` : isSketchFeature(n) && /^e\d+$/.test(key) ? `Yan yüz (${key})` : FACE_LABELS[key] || key;
          rg.appendChild(row(lbl, input((n.regions || {})[key] || '', (v) => set((x) => {
            x.regions = x.regions || {};
            if (v.trim()) x.regions[key] = word(v); else delete x.regions[key];
          }), { placeholder: def }), null, { cls: 'cad-face' }));
        }
      } else {
        rg.appendChild(h('div.faint', `${faces.length} yüz — tek tek adlandırma için "Yüz seçerek adlandır" (komşu/grup seçimiyle) ya da yukarıdaki grup adlarını kullanın.`));
      }
      props.appendChild(rg);
    }
    const err = ST.ev.errors.get(n.id);
    if (err) props.appendChild(h('div.error-box', err));
    else if (ST.ev.notes.get(n.id)) props.appendChild(h('div.warn-box', '⚠ ' + ST.ev.notes.get(n.id)));
  }

  /** Radyus / pah düğümü: tür, ölçü, segment, seçili kenarlar ve kenar seçim kipi. */
  function filletProps(n, f, set, numRow) {
    const P = n.params || {};
    const ch = P.mode === 'chamfer';
    f.appendChild(row('Tür', select([['round', 'Radyus (yuvarlatma)'], ['chamfer', 'Pah (düz kesim)']], ch ? 'chamfer' : 'round', (v) => set((x) => { x.params.mode = v; }))));
    numRow(ch ? 'Pah mesafesi' : 'Yarıçap', 'r', ch ? 'Kenardan iki yüz boyunca eşit geri çekilme' : 'Yuvarlatma yarıçapı (komşu yüzden büyük olamaz)');
    if (!ch) numRow('Segment', 'seg', '90°lik kenarın yayındaki yüz sayısı (pürüzsüzlük)', '', { int: true, min: 1 });
    const D = edgeData(n);
    const have = new Map(D ? D.E.map((e) => [e.key, e]) : []);
    const lst = h('div.stack.cad-operands');
    for (const e of P.edges || []) {
      const E = have.get(pairKey(e));
      const kind = !D ? '' : !E ? 'bulunamadı' : E.convex === true ? 'dış kenar' : E.convex === false ? 'iç kenar (dolgu)' : 'karışık';
      lst.appendChild(h('div.hstack',
        h('span.cad-role', { class: E || !D ? '' : 'warn', title: E ? (E.convex === false ? 'İç köşe: malzeme eklenir' : 'Dış köşe: malzemeden kesilir') : 'Bu iki yüz artık buluşmuyor (gövde değişmiş olabilir)' }, e.id),
        h('span.grow.mono', { title: edgeLabel(e) }, edgeLabel(e)),
        kind ? h('span.faint', kind) : null,
        iconBtn('x', 'Kenarı çıkar', () => set((x) => {
          x.params.edges = (x.params.edges || []).filter((y) => y.id !== e.id);
          if (x.regions) delete x.regions[e.id];
        }), { size: 13 })));
    }
    f.appendChild(row(`Kenarlar (${(P.edges || []).length})`, lst, 'Aynı iki yüzün buluştuğu bütün kenar parçaları (ör. dizi kopyaları) birlikte işlenir'));
    const on = ST.edgeMode === n.id;
    f.appendChild(h('div.btn-row',
      btn(on ? 'Kenar seçimini bitir' : 'Kenar seç', () => setEdgeMode(on ? null : n.id), { small: true, primary: !on, icon: on ? 'check' : 'target', title: '3B görünümde kenarlara tıklayın (Esc: bitir)' }),
      btn('Tüm kenarlar', () => { if (D) set((x) => addEdges(x.params, D.E)); }, { small: true, title: 'Gövdenin bütün keskin kenarlarını seç' }),
      btn('Temizle', () => set((x) => { for (const e of x.params.edges || []) if (x.regions) delete x.regions[e.id]; x.params.edges = []; }), { small: true, ghost: true })));
    if (on) f.appendChild(h('div.info-box', 'Kenar seçimi açık: 3B görünümde gri kenarlara tıklayın (seçililer turuncu; yeniden tıklamak çıkarır). ',
      'Gösterilen gövde radyusun sonucudur; kenar çizgileri işlenmemiş gövdeninkilerdir. Esc ya da "Kenar seçimini bitir" ile çıkın.'));
    if (D && !D.E.length) f.appendChild(h('div.faint', 'Bu gövdede keskin kenar bulunamadı (ör. küre).'));
  }

  /** Bölme düğümü: bölge tablosu (ad, tür, sıra, görünürlük), gövde ekleme, çözme. */
  function partitionProps(n, f, set) {
    const m = ST.model;
    let R = null;
    if (ST.ev.hasPieces(m)) { try { R = regionSurface(m, ST.ev); } catch { R = null; } }
    if (!R) ST.propsPending = true;        // hesap bitince (doRedraw) özellikler yeniden çizilir
    const pcs = R ? new Map(ST.ev.pieces(m, n.id).map((p) => [p.src, p])) : new Map();
    const rcol = regionColors(R);
    const U = m.unit === 'mm' ? 'mm' : 'm';
    const lst = h('div.stack.cad-parts');
    (n.children || []).forEach((c, i) => {
      const ch = byId(m, c);
      if (!ch) return;
      const info = partInfo(m, n, c);
      const rg = R && R.regions.find((x) => x.node.id === n.id && x.src === c);
      const kind = rg ? rg.kind : (info.kind || 'solid');
      const pid = pieceId(n.id, c);
      const col = rcol.get(pid) || [0.5, 0.5, 0.5];
      const pc = pcs.get(c);
      const me = pc && pc.polys.length ? meshOf(pc.polys) : null;
      const hid = ST.pieceHidden.has(pid);
      lst.appendChild(h('div.cad-part', { class: ST.piece === c ? 'sel' : '' },
        h('span.cad-swatch', { style: { background: css(col) } }),
        input(info.name, (v) => set((x) => setPart({ nodes: [x] }, x.id, c, { name: v === ch.name ? null : v })), { cls: 'mono' }),
        select([['fluid', 'akışkan'], ['solid', 'katı']], kind, (v) => set((x) => setPart({ nodes: [x] }, x.id, c, { kind: v }))),
        iconBtn('chevU', 'Yukarı (bu gövde alttakiler tarafından oyulur)', () => set((x) => { const a = x.children; if (i > 0) [a[i - 1], a[i]] = [a[i], a[i - 1]]; }), { size: 13 }),
        iconBtn('chevD', 'Aşağı (bu gövde bütün kalır, üsttekileri oyar)', () => set((x) => { const a = x.children; if (i < a.length - 1) [a[i], a[i + 1]] = [a[i + 1], a[i]]; }), { size: 13 }),
        iconBtn(hid ? 'eyeOff' : 'eye', hid ? 'Bu bölgeyi 3B görünümde göster' : 'Bu bölgeyi 3B görünümde gizle (yalnızca görünüm; dışa aktarımı etkilemez)', () => {
          if (hid) ST.pieceHidden.delete(pid); else ST.pieceHidden.add(pid);
          drawProps(); redraw();
        }, { size: 13 }),
        iconBtn('target', 'Kaynak gövdeyi seç (boyutlarını düzenlemek için)', () => setSel([c]), { size: 13 })));
      const sub = [];
      if (!R) sub.push('hesaplanıyor…');
      else if (!rg) sub.push('boş: bu gövde tümüyle alttaki gövdelerin içinde kalıyor');
      else {
        if (me) sub.push(`hacim ${fmt(me.volume, 4)} ${U}³`);
        if (rg.gap > 0) sub.push(`en dar yer ≈ ${fmt(rg.gap, 3)} ${U}`);
        sub.push(rg.neighbours.length ? `komşu: ${rg.neighbours.map((q) => `${q.name} (${fmt(q.area, 3)} ${U}²)`).join(', ')}` : 'hiçbir bölgeye değmiyor');
      }
      lst.appendChild(h('div.faint.cad-part-sub', { class: rg ? '' : 'warn' }, `${ch.name} → ${sub.join(' · ')}`));
    });
    f.appendChild(h('div.form-heading', 'Mesh bölgeleri (sıra önemli)'));
    f.appendChild(lst);
    f.appendChild(h('div.faint', 'Kesişen hacim listede ALTTA olan gövdeye verilir (alttaki bütün kalır, üsttekiler oyulur). Ad, OpenFOAM bölge klasörünün adıdır.'));
    const free = topLevel(m).filter((x) => x.id !== n.id && !isPartition(x));
    if (free.length) {
      f.appendChild(row('Gövde ekle', select([['', 'Bölgeye dönüştürülecek gövde…'], ...free.map((x) => [x.id, x.name])], '', (v) => {
        if (!v) return;
        commit((mm) => { const x = byId(mm, n.id); x.children.push(v); x.parts = x.parts || {}; x.parts[v] = { kind: guessKind(v) }; });
      }), 'Seçilen üst düzey gövde listenin sonuna eklenir (bütün kalır, diğerleri ondan oyulur)'));
    }
    if (R) {
      for (const p of R.problems) f.appendChild(h(R.blockers.includes(p) ? 'div.error-box' : 'div.warn-box', p));
      const lonely = R.regions.filter((x) => x.node.id === n.id && !x.neighbours.length);
      if (R.regions.length > 1 && lonely.length) f.appendChild(h('div.warn-box', `${lonely.map((x) => x.name).join(', ')}: başka hiçbir bölgeye değmiyor; bu bölge(ler) ile diğerleri arasında ısı geçişi olmaz.`));
    }
    f.appendChild(h('div.btn-row',
      btn('Bölmeyi çöz', () => { const kids = n.children.slice(); commit((mm) => dissolve(mm, n.id)); setSel(kids); }, { small: true, title: 'Gövdeler oyulmamış özgün hâlleriyle üst düzeye döner' }),
      btn('Çıkarma işlemine çevir', () => { commit((mm) => toSubtract(mm, n.id)); setSel([n.id]); }, { small: true, ghost: true, title: 'İlk gövde hedef, diğerleri araç olur: tek katı kalır' })));
    f.appendChild(h('div.faint', 'Dışa aktarım: aşağıdaki "Dışa aktar" bölümünde "Çok bölgeli olarak dışa aktar" yüzeyi, bölge listesini ve her bölgenin iç noktasını vakaya yazar.'));
  }

  function sketchProps(n, f, set) {
    const P = n.params;
    const pl = P.plane || { type: 'XY', offset: 0 };
    const types = [['XY', 'XY (normal +z)'], ['XZ', 'XZ (normal −y)'], ['YZ', 'YZ (normal +x)']];
    if (pl.type === 'custom') types.push(['custom', 'Gövde yüzü düzlemi']);
    f.appendChild(row('Düzlem', select(types, pl.type || 'XY', (v) => set((x) => {
      const o = x.params.plane || {};
      x.params.plane = v === 'custom' ? o : { type: v, offset: Number(o.offset) || 0 };
    }))));
    f.appendChild(row(pl.type === 'custom' ? 'Normal boyunca kaydırma' : 'Düzlem konumu', num(pl.offset || 0, (v) => set((x) => { x.params.plane.offset = v; })),
      'XY: z, XZ: y, YZ: x koordinatı; yüz düzleminde normal yönünde kaydırma', { unit: unitOf() }));
    if (pl.type === 'custom') {
      f.appendChild(row('Başlangıç noktası', vec3(pl.origin, (v) => set((x) => { x.params.plane.origin = v; })), 'Taslağın (0, 0) noktası', { unit: unitOf() }));
      f.appendChild(row('Normal', vec3(pl.normal, (v) => set((x) => { x.params.plane.normal = v; })), 'Çekme "normal yönünde" bu yöne gider'));
      f.appendChild(row('Taslak x yönü', vec3(pl.xdir, (v) => set((x) => { x.params.plane.xdir = v; })), 'Normale dik olmalı; değilse izdüşümü alınır'));
    }
    f.appendChild(h('div.btn-row', btn('Taslağı düzenle…', () => editSketch(n.id), { primary: true, icon: 'sketch', title: 'Çift tık da düzenleyiciyi açar' })));
    let an = null;
    try { an = analyze(P); } catch { an = null; }
    const ents = P.ents || [];
    const nCons = ents.filter((e) => e.cons).length;
    f.appendChild(h('div.kv',
      h('span', 'Varlık'), h('span', String(ents.length - nCons)),
      h('span', 'Yardımcı varlık'), h('span', String(nCons)),
      h('span', 'Kapalı bölge'), h('span', String(an ? an.regions.length : 0))));
    if (KC.hasConstraints(P)) sketchDims(P, f, set);
    if (an && an.openEnds.length) f.appendChild(h('div.warn-box', 'Açık uç var: profil kapanmıyor. Çekme ve döndürme yalnızca kapalı bölgeleri kullanır.'));
    if (an && an.crossings.length) f.appendChild(h('div.error-box', 'Taslak kenarları kesişiyor: profil kendini kesiyor.'));
    if (ents.length) f.appendChild(h('div.cad-profile', sketchSvg(P)));
    const ts = P.tess || {};
    f.appendChild(row('Eğri çözünürlüğü', select([['n', 'Tam çember başına segment'], ['tol', 'Kiriş toleransı']], ts.mode || 'n',
      (v) => set((x) => { x.params.tess = { ...(x.params.tess || {}), mode: v }; })), 'Yay, daire ve eğriler katı oluşturulurken bu ayarla çokgenleştirilir'));
    if (ts.mode === 'tol') f.appendChild(row('Kiriş toleransı', num(ts.tol ?? 0.001, (v) => { if (v > 0) set((x) => { x.params.tess = { ...(x.params.tess || {}), tol: v }; }); }), 'Yay ile kirişi arasındaki en büyük uzaklık', { unit: unitOf() }));
    else f.appendChild(row('Segment (tam çember)', num(ts.n ?? 64, (v) => set((x) => { x.params.tess = { ...(x.params.tess || {}), n: Math.max(3, Math.round(v)) }; }), { int: true })));
    const users = sketchUsers(ST.model, n.id);
    const ul = h('div.cad-sklist');
    if (!users.length) ul.appendChild(h('div.muted', 'Bu taslak henüz bir katıda kullanılmıyor.'));
    for (const u of users) ul.appendChild(h('div.hstack', icon(KINDS[u.kind].icon, 13), h('span.grow', u.name), btn('Seç', () => setSel([u.id]), { small: true, ghost: true })));
    f.appendChild(row('Kullanan özellikler', ul, 'Kullanılan bir taslak silinemez'));
    f.appendChild(h('div.btn-row',
      btn('Çek', () => addFeature('sk_extrude'), { small: true, icon: 'extrude' }),
      btn('Döndürerek', () => addFeature('sk_revolve'), { small: true, icon: 'revolve' })));
  }

  /** Taslak kısıtlarının özeti: tanımlılık ve süren ölçüler (değişince taslak yeniden çözülür, katılar güncellenir) */
  function sketchDims(P, f, set) {
    let d = null;
    try { d = KC.analyzeDof(P); } catch { d = null; }
    const st = !d || d.status === 'skipped' ? 'Taslak büyük: tanımlılık analizi yapılmadı'
      : d.status === 'full' ? 'Tam tanımlı' : d.status === 'over' ? 'Aşırı kısıtlı' : `${d.dof} serbestlik derecesi kaldı`;
    const cls = d && d.status === 'full' ? 'span.cad-dof.full' : d && d.status === 'over' ? 'span.cad-dof.over' : 'span.cad-dof';
    f.appendChild(h('div.kv', h('span', 'Kısıt'), h('span', String(P.constraints.length)), h('span', 'Tanımlılık'), h(cls, st)));
    const dims = P.constraints.filter((c) => KC.CTYPES[c.type]?.dim && c.driving !== false);
    if (!dims.length) return;
    const setDim = (c, v) => {
      if (!KC.validValue(c, v)) { toast('Geçersiz değer: uzunluk, yarıçap ve çap sıfırdan büyük, açı 0° ile 180° arasında olmalı', 'warn', 4500); drawProps(); return; }
      const r = KC.setValue(P, c.id, v);
      if (!r.ok) {
        const names = P.constraints.filter((q) => (r.conflicts || []).includes(q.id)).map((q) => KC.constraintLabel(q, tx)).join(', ');
        toast(`Bu değerle taslak çözülemiyor: ${names || KC.constraintLabel(c, tx)}`, 'warn', 5000);
        drawProps();
        return;
      }
      set((x) => { x.params = r.params; });
    };
    const box = h('div.cad-dims');
    for (const c of dims) {
      box.appendChild(h('div.cad-dimrow', h('span.cad-dimsym', KC.CTYPES[c.type].sym), h('span.grow', KC.CTYPES[c.type].label),
        h('span.mono.faint', KC.constraintRefsEnts(c).join(', ')), num(c.value, (v) => setDim(c, v)),
        h('span.faint.cad-dimunit', c.type === 'angle' ? '°' : unitOf())));
    }
    f.appendChild(row('Ölçüler', box, 'Taslağı süren ölçüler; değiştirince taslak yeniden çözülür ve onu kullanan katılar güncellenir. Kısıt eklemek için taslağı düzenleyin.'));
  }

  function featureProps(n, f, set, numRow) {
    const m = ST.model;
    const P = n.params;
    const sks = sketches(m);
    const skSel = (label, key, help) => {
      const cur = P[key];
      const opts = sks.map((x) => [x.id, x.name]);
      if (!cur || !byId(m, cur)) opts.unshift(['', '— taslak seçin —']);
      f.appendChild(row(label, h('span.hstack.grow',
        select(opts, cur && byId(m, cur) ? cur : '', (v) => set((x) => { x.params[key] = v || null; if (key !== 'path') x.params.regionSel = null; })),
        cur && byId(m, cur) ? iconBtn('sketch', 'Taslağı düzenle', () => editSketch(cur), { size: 14 }) : null), help));
    };
    const regionPick = (skId) => {
      const sk = byId(m, skId);
      if (!sk) return;
      let an;
      try { an = analyze(sk.params); } catch { return; }
      if (an.regions.length < 2) return;
      const sel = P.regionSel;
      const box = h('div.cad-skchecks');
      for (const rg of an.regions) {
        const cb = h('input', { type: 'checkbox', checked: !sel || sel.includes(rg.id) });
        cb.addEventListener('change', () => set((x) => {
          const cur = new Set(x.params.regionSel || an.regions.map((q) => q.id));
          if (cb.checked) cur.add(rg.id); else cur.delete(rg.id);
          const arr = an.regions.map((q) => q.id).filter((id) => cur.has(id));
          x.params.regionSel = arr.length === an.regions.length ? null : arr;
        }));
        box.appendChild(h('label.cad-skcheck', cb, h('span.mono', rg.id), h('span.faint', 'Alan [m²]'), h('span.mono', fmt(rg.area, 4)),
          rg.holes.length ? h('span.faint', 'delik') : null, rg.holes.length ? h('span.mono', String(rg.holes.length)) : null));
      }
      f.appendChild(row('Bölgeler', box, 'Taslaktaki kapalı bölgelerden hangileri kullanılsın (bölge kimliği: dış sınırındaki en küçük numaralı varlık)'));
    };
    if (n.kind === 'sk_extrude') {
      skSel('Taslak', 'sketch');
      regionPick(P.sketch);
      f.appendChild(row('Yön', select([['normal', 'Normal yönünde'], ['reverse', 'Ters yönde'], ['sym', 'Simetrik (iki yana yarı yarıya)'], ['two', 'İki yöne ayrı mesafe']], P.dir || 'normal',
        (v) => set((x) => { x.params.dir = v; })), 'Taslak normali: XY → +z, XZ → −y, YZ → +x, yüz düzleminde yüzün dış normali'));
      numRow(P.dir === 'sym' ? 'Toplam kalınlık' : 'Mesafe', 'd');
      if (P.dir === 'two') numRow('Ters yöndeki mesafe', 'd2');
      numRow('Eğim açısı (draft)', 'draft', 'Pozitif: kesit ilerledikçe daralır; negatif: genişler; 0: düz çekme', '°');
    } else if (n.kind === 'sk_revolve') {
      skSel('Taslak', 'sketch');
      regionPick(P.sketch);
      const sk = byId(m, P.sketch);
      const axes = [['x', 'Taslağın x ekseni'], ['y', 'Taslağın y ekseni']];
      for (const e of (sk && sk.params.ents) || []) if (e.type === 'line' && e.cons) axes.push([e.id, `Yardımcı çizgi ${e.id}`]);
      f.appendChild(row('Eksen', select(axes, P.axis || 'y', (v) => set((x) => { x.params.axis = v; })), 'Profil eksenin yalnızca bir yanında olmalı; eksen üzerindeki kenarlar kapalı uç verir'));
      numRow('Döndürme açısı', 'angle', '360 = tam devir; daha küçük açı başlangıç/bitiş kapaklı dilim verir', '°');
      numRow('Segment (tam devir)', 'n', null, '', { int: true, min: 3 });
    } else if (n.kind === 'sweep') {
      skSel('Profil taslağı', 'profile', 'Süpürülecek kesit (kapalı bölge); yolun başlangıcına dik ve orada olmalı');
      regionPick(P.profile);
      skSel('Yol taslağı', 'path', 'Yardımcı varlıklar varsa yalnızca onlar, yoksa tüm varlıklar tek bir açık ya da kapalı zincir oluşturmalı');
      f.appendChild(h('div.faint', 'Profil yolun başına taşınmaz: profil taslağını yolun başlangıç noktasında, yola dik bir düzleme çizin. Kesit yol boyunca en az dönen çerçeveyle taşınır.'));
    } else if (n.kind === 'loft') {
      const secs = P.sections || [];
      const lst = h('div.cad-sklist');
      secs.forEach((id, i) => {
        const s0 = byId(m, id);
        lst.appendChild(h('div.hstack',
          h('span.cad-role', String(i + 1)), h('span.grow.mono', s0 ? s0.name : id),
          iconBtn('chevD', 'Aşağı', () => set((x) => { const a = x.params.sections; if (i < a.length - 1) [a[i], a[i + 1]] = [a[i + 1], a[i]]; }), { size: 13 }),
          iconBtn('x', 'Kesiti çıkar', () => set((x) => { x.params.sections.splice(i, 1); }), { size: 13 })));
      });
      const avail = sks.filter((x) => !secs.includes(x.id));
      if (avail.length) lst.appendChild(select([['', 'Kesit ekle…'], ...avail.map((x) => [x.id, x.name])], '', (v) => { if (v) set((x) => { x.params.sections = [...(x.params.sections || []), v]; }); }));
      f.appendChild(row('Kesitler (sırayla)', lst, 'Her kesit taslağı tek bir kapalı döngü içermeli (delik yok). Ardışık kesitler düz yüzlerle bağlanır.'));
    }
    const par = parentOf(m, n.id);
    if (par) {
      f.appendChild(h('div.info-box', h('span', 'Bu özellik bir boolean işleminin parçası:'), ' ', h('b', par.name)));
      f.appendChild(h('div.btn-row', btn('Boolean düğümünü seç', () => setSel([par.id]), { small: true })));
    } else {
      const targets = topLevel(m).filter((x) => x.id !== n.id && !isPartition(x));      // bölme işlem hedefi olamaz (bölgeler kaybolurdu)
      if (targets.length) {
        let op = 'union', tgt = targets[0].id;
        f.appendChild(h('div.form-heading', 'Mevcut gövdeyle işlem'));
        f.appendChild(row('İşlem', select([['union', 'Birleştir (ekle)'], ['subtract', 'Gövdeden çıkar (kes)'], ['intersect', 'Kesiştir (ortak hacim)']], op, (v) => { op = v; })));
        f.appendChild(row('Hedef gövde', select(targets.map((x) => [x.id, x.name]), tgt, (v) => { tgt = v; }), 'Sonuç bir boolean düğümü olur (hedef önce, bu özellik araç); sonradan çözülebilir'));
        f.appendChild(h('div.btn-row', btn('Uygula', () => featureBoolean(n.id, tgt, op), { small: true, primary: true, icon: 'check' })));
      }
    }
  }

  // ---------------------------------------------------------------------------------------------
  // 3D + result
  // ---------------------------------------------------------------------------------------------
  // (rT: see top)
  function redraw() {
    clearTimeout(rT);
    rT = setTimeout(requestDraw, 16);
  }

  // Hafif modeller eşzamanlı çizilir (anında); önbellekte olmayan ağır işler işçiye gider (250 ms gecikmeli).
  function requestDraw() {
    if (WK.failed || ST.ev.isCached(ST.model)) { if (!WK.busy) chip(null); doRedraw(); return; }
    let heavy = ST.cost > 150;
    if (!heavy) {
      let tr = 0;
      for (const [, d] of ST.ev.imports) tr += d.tris ? d.tris.length : 0;
      heavy = tr > 3000;
    }
    if (!heavy) { const t0 = performance.now(); doRedraw(); ST.cost = Math.max(ST.cost * 0.5, performance.now() - t0); return; }
    if (WK.cancelled && WK.cancelled === JSON.stringify(ST.model)) { chip('cancelled'); return; }
    clearTimeout(WK.deb);
    WK.deb = setTimeout(wkStart, 234);
  }

  function chip(state) {
    clear(chipBox);
    if (!state) return;
    if (state === 'busy') chipBox.append(h('span.badge.warn', 'Hesaplanıyor…'), btn('İptal', () => wkCancel(), { small: true, ghost: true }));
    else chipBox.append(h('span.badge.error', 'Hesaplama iptal edildi'), btn('Yeniden hesapla', () => { WK.cancelled = null; wkStart(); }, { small: true, ghost: true }));
  }


  function meshOf(polys) {
    let me = ST.meshes.get(polys);
    if (!me) { me = toMesh(polys); ST.meshes.set(polys, me); }
    return me;
  }

  function addBody(id, me, color, o = {}) {
    if (!me.nTriangles) return;
    const pos = Float32Array.from(me.positions);
    scene.v.addMesh(id, { positions: pos, indices: me.tris, color, name: o.name || id, group: 'cad', colorBy: 'solid', representation: 'surface', opacity: o.opacity ?? 1, pickable: o.pickable !== false });
    if (me.featureEdges.length) {
      scene.v.addLines(id.replace(/^cad/, 'cadE'), { positions: pos, indices: me.featureEdges, color: o.ghost ? color : (o.sel ? SEL : [0.12, 0.13, 0.15]), width: o.ghost ? 1 : (o.sel ? 2 : 1.3), group: 'cad', pickable: false, name: (o.name || id) + ' kenarlar', opacity: o.ghost ? 0.7 : 1 });
    }
  }

  function doRedraw() {
    const m = ST.model;
    const t0 = performance.now();
    const keep = new Set();
    const before = new Set(scene.v.ids('cad'));
    scene.v.clear('cad');
    let bodies = [];
    try { bodies = ST.ev.bodies(m); } catch (e) { toast(e.message, 'error'); }
    const R = regionData();
    const rmap = new Map(R ? R.regions.map((r) => [r.id, r]) : []);
    const rcol = regionColors(R);
    // kenar seçim kipi (radyus / pah düğümü seçili): diğer gövdeler soluk ve tıklanamaz
    const fn = ST.edgeMode ? byId(m, ST.edgeMode) : null;
    const edgeOn = !!fn && isFillet(fn) && ST.sel.length === 1 && ST.sel[0] === fn.id && !ST.faceMode;
    if (ST.edgeMode && !edgeOn) { ST.edgeMode = null; ST.edgeHover = null; }
    syncHover();
    if (edgeOn) {
      bodies.forEach((b, i) => {
        if (b.node.id === fn.id || (b.piece && ST.pieceHidden.has(b.id))) return;
        addBody(`cad:${b.id}`, meshOf(b.polys), PALETTE[i % PALETTE.length], { name: b.node.name, opacity: 0.14, pickable: false, ghost: true });
      });
      drawEdgeMode(fn);
      drawSketches(m);
      refreshTree();
      drawResult(performance.now() - t0);
      drawTree();
      const sig = JSON.stringify([...ST.ev.errors, ...ST.ev.notes]);
      if (sig !== ST.noteSig || ST.propsPending) { ST.noteSig = sig; ST.propsPending = false; drawProps(); }
      partNote(R);
      return;
    }
    if (ST.faceMode) {
      // yüz seçim kipi: her kaynak yüz ayrı nesne, yama adının rengiyle; seçili yüzler sarı.
      // Bölme parçalarında yalnızca gerçek dış sınır yüzleri seçilebilir; arayüzler ayrı (mor) çizilir.
      faceObjs.clear();
      for (const b of bodies) {
        if (!b.piece) { addFaces(b.node.id, b.node.name, meshOf(b.polys)); continue; }
        const rg = rmap.get(b.id);
        if (!rg || ST.pieceHidden.has(b.id)) continue;
        addFaces(b.id, rg.name, meshOf(rg.free));
        if (rg.contact.length) addInterface(b.id, meshOf(rg.contact));
      }
      refreshTree();
      drawResult(performance.now() - t0);
      if (ST.propsPending) { ST.propsPending = false; drawProps(); }
      partNote(R);
      return;
    }
    // seçili gövde başka bir gövdenin içindeyse (ör. borunun içindeki akışkan silindiri) dıştaki yarı saydam çizilir
    const meshes = bodies.map((b) => meshOf(b.polys));
    const selBox = bodies.map((b, i) => (!b.piece && ST.sel.includes(b.node.id) && meshes[i].nTriangles ? meshes[i].bounds : null)).filter(Boolean);
    const holdsSel = (me) => me.nTriangles > 0 && selBox.some((sb) => sb[0].every((x, k) => x >= me.bounds[0][k] - 1e-9) && sb[1].every((x, k) => x <= me.bounds[1][k] + 1e-9));
    bodies.forEach((b, i) => {
      const me = meshes[i];
      const sel = ST.sel.includes(b.node.id);
      keep.add(b.node.id);
      if (b.piece) {
        // bölge: türüne göre renk; içinden başka gövde oyulmuşsa yarı saydam (içteki bölge görünsün)
        if (ST.pieceHidden.has(b.id)) return;
        const rg = rmap.get(b.id);
        const pick = sel && ST.piece === b.piece.src;
        const nm = !rg ? b.node.name : rg.kind === 'fluid' ? `${rg.name} (akışkan)` : `${rg.name} (katı)`;
        addBody(`cad:${b.id}`, me, pick ? SEL : (rcol.get(b.id) || PALETTE[i % PALETTE.length]), { name: nm, sel, opacity: rg && rg.hollow && !pick ? 0.42 : 1 });
        return;
      }
      addBody(`cad:${b.node.id}`, me, sel ? SEL : (b.node.color || PALETTE[i % PALETTE.length]), { name: b.node.name, sel,
        opacity: sel && ST.sel.length === 1 && b.node.children ? 0.5 : (!sel && holdsSel(me) ? 0.35 : 1) });
    });
    // seçili düğümün işlenenleri / seçili alt düğüm: saydam "hayalet"
    for (const id of ST.sel) {
      const n = byId(m, id);
      if (!n) continue;
      if (!keep.has(id)) {
        const me = meshOf(isPartition(n) ? ST.ev.whole(m, id) : ST.ev.solid(m, id));
        addBody(`cad:${id}`, me, SEL, { name: n.name, opacity: 0.45, ghost: true });
      }
      if (n.children && ST.sel.length === 1 && !isPartition(n)) {
        n.children.forEach((c, i) => {
          const cn = byId(m, c);
          if (!cn) return;
          const role = n.kind === 'pattern' ? 'pattern' : i === 0 ? 'target' : n.op;
          addBody(`cad:${c}:g`, meshOf(ST.ev.solid(m, c)), ROLE[role] || ROLE.union, { name: `${cn.name} (işlenen)`, opacity: 0.22, ghost: true });
        });
      }
    }
    drawSketches(m);
    if (before.size !== scene.v.ids('cad').length) refreshTree(); else refreshTree();
    drawResult(performance.now() - t0);
    drawTree();
    const sig = JSON.stringify([...ST.ev.errors, ...ST.ev.notes]);
    if (sig !== ST.noteSig || ST.propsPending) { ST.noteSig = sig; ST.propsPending = false; drawProps(); }
    partNote(R);
  }

  /** Görünür bölme düğümlerinin bölge verisi (yoksa null). Parçalar önbellekteyse hesap gerektirmez. */
  function regionData() {
    const m = ST.model;
    if (!m || !topLevel(m).some((n) => isPartition(n) && !n.hidden)) return null;
    try { return regionSurface(m, ST.ev); } catch (e) { console.warn(e); return null; }
  }

  /** Taslak eğrileri (3B): seçili taslaklar, seçili özelliğin taslakları ve henüz kullanılmayan taslaklar; "tümü" açıksa hepsi */
  function drawSketches(m) {
    const show = new Set();
    for (const id of ST.sel) {
      const n = byId(m, id);
      if (!n) continue;
      if (isSketch(n)) show.add(n.id);
      for (const r of sketchRefs(n)) show.add(r);
    }
    for (const sk of sketches(m)) {
      const forced = show.has(sk.id);
      if (!forced && (sk.hidden || (!ST.showSketches && sketchUsers(m, sk.id).length))) continue;
      let curves;
      try { curves = sketchCurves(sk.params); } catch { continue; }
      const sel = ST.sel.includes(sk.id);
      for (const cons of [false, true]) {
        const pos = [], offs = [0];
        for (const c of curves) {
          if (c.point || c.cons !== cons) continue;
          const P = c.closed ? c.pts.concat([c.pts[0]]) : c.pts;
          for (const q of P) pos.push(q[0], q[1], q[2]);
          offs.push(pos.length / 3);
        }
        if (pos.length < 6) continue;
        scene.v.addLines(`cadS:${sk.id}${cons ? ':c' : ''}`, { positions: new Float32Array(pos), polylines: new Uint32Array(offs), color: sel ? SEL : SKC,
          width: cons ? 1 : (sel ? 2.6 : 1.8), opacity: cons ? 0.55 : 1, group: 'cad', name: sk.name, pickable: true });
      }
    }
  }

  function addFaces(base, bodyName, me) {
    if (!me.nTriangles) return;
    const P = me.positions;
    for (let r = 0; r < me.regions.length; r++) {
      const tag = me.regions[r];
      const remap = new Map();
      const pos = [];
      const ind = [];
      for (let t = 0; t < me.tags.length; t++) {
        if (me.tags[t] !== r) continue;
        for (let c = 0; c < 3; c++) {
          const v = me.tris[3 * t + c];
          let j = remap.get(v);
          if (j === undefined) { j = remap.size; remap.set(v, j); pos.push(P[3 * v], P[3 * v + 1], P[3 * v + 2]); }
          ind.push(j);
        }
      }
      if (!ind.length) continue;
      const name = tagName(ST.model, tag);
      const id = `cad:${base}:f${r}`;
      scene.v.addMesh(id, { positions: Float32Array.from(pos), indices: Uint32Array.from(ind), color: ST.faceSel.includes(tag) ? FSEL : nameColor(name),
        name: `${faceLabel(ST.model, tag)} → ${name}`, group: 'cad', colorBy: 'solid', representation: 'surface' });
      faceObjs.set(id, tag);
    }
    if (me.featureEdges.length) {
      scene.v.addLines(`cadE:${base}`, { positions: Float32Array.from(P), indices: me.featureEdges, color: [0.08, 0.09, 0.11], width: 1.4, group: 'cad', pickable: false, name: `${bodyName} kenarlar` });
    }
  }

  /** Bölge arayüzü (yüz seçim kipinde): seçilemez, ayrı renkte. */
  function addInterface(base, me) {
    if (!me.nTriangles) return;
    scene.v.addMesh(`cad:${base}:if`, { positions: Float32Array.from(me.positions), indices: me.tris, color: IFACE_COL, name: 'bölge arayüzü',
      group: 'cad', colorBy: 'solid', representation: 'surface', pickable: false });
  }

  function setFaceMode(on) {
    ST.faceMode = !!on;
    if (on && ST.edgeMode) { ST.edgeMode = null; ST.edgeHover = null; syncHover(); drawProps(); }
    if (!on) ST.faceSel = [];
    bndSec.classList.add('open');
    drawBoundaries();
    redraw();
    if (on) toast('3B görünümde bir yüze tıklayın (Ctrl+tık: birden çok yüz), sonra Sınırlar bölümünden ad verin. Esc: çıkış', 'info', 5000);
  }

  /** Seçili yüzlerle aynı gövde + aynı gruptaki ('@sides' / '@caps') tüm yüzleri seç. */
  function selectGroup() {
    const present = lastResult ? lastResult.regions : [];
    const out = new Set(ST.faceSel);
    for (const t of ST.faceSel) {
      const { id, key } = parseTag(t);
      const n = byId(ST.model, id);
      const g = n && groupOf(n, key);
      if (!g) { toast('Bu yüzün grubu yok (yalnızca profil/döndürme gövdeleri)', 'info', 2500); continue; }
      for (const t2 of present) { const q = parseTag(t2); if (q.id === id && groupOf(n, q.key) === g) out.add(t2); }
    }
    setFaceSel([...out]);
  }

  /** Seçili yüzlerden komşu üçgenlere, normaller arası açı eşik altında kaldıkça yayıl (düz/yumuşak yüzeyleri toplar). */
  function selectNeighbors(deg = 30) {
    const me = lastNamed;
    if (!me || !ST.faceSel.length) return;
    const nT = me.tris.length / 3, P = me.positions;
    const nor = new Float64Array(nT * 3);
    for (let t = 0; t < nT; t++) {
      const i = me.tris[3 * t], j = me.tris[3 * t + 1], k = me.tris[3 * t + 2];
      const ax = P[3 * j] - P[3 * i], ay = P[3 * j + 1] - P[3 * i + 1], az = P[3 * j + 2] - P[3 * i + 2];
      const bx = P[3 * k] - P[3 * i], by = P[3 * k + 1] - P[3 * i + 1], bz = P[3 * k + 2] - P[3 * i + 2];
      let x = ay * bz - az * by, y = az * bx - ax * bz, z = ax * by - ay * bx;
      const l = Math.hypot(x, y, z) || 1;
      nor[3 * t] = x / l; nor[3 * t + 1] = y / l; nor[3 * t + 2] = z / l;
    }
    const edge = new Map();
    const ek = (a, b) => (a < b ? a * 4294967296 + b : b * 4294967296 + a);
    for (let t = 0; t < nT; t++) {
      for (let c = 0; c < 3; c++) {
        const key = ek(me.tris[3 * t + c], me.tris[3 * t + (c + 1) % 3]);
        const l = edge.get(key);
        if (l) l.push(t); else edge.set(key, [t]);
      }
    }
    const sel = new Set(ST.faceSel);
    const seen = new Uint8Array(nT);
    const q = [];
    for (let t = 0; t < nT; t++) if (sel.has(me.faceTags[me.faceOf[t]])) { seen[t] = 1; q.push(t); }
    const cosT = Math.cos((deg * Math.PI) / 180);
    while (q.length) {
      const t = q.pop();
      for (let c = 0; c < 3; c++) {
        for (const u of edge.get(ek(me.tris[3 * t + c], me.tris[3 * t + (c + 1) % 3])) || []) {
          if (seen[u]) continue;
          if (nor[3 * t] * nor[3 * u] + nor[3 * t + 1] * nor[3 * u + 1] + nor[3 * t + 2] * nor[3 * u + 2] >= cosT) { seen[u] = 1; q.push(u); }
        }
      }
    }
    const out = new Set(ST.faceSel);
    for (let t = 0; t < nT; t++) if (seen[t]) out.add(me.faceTags[me.faceOf[t]]);
    setFaceSel([...out]);
  }

  function setFaceSel(tags) {
    ST.faceSel = tags;
    redraw();
    drawBoundaries();
  }

  /** Seçili yüzlere (ya da verilen yüzlere) ad ver; boş ad → varsayılan */
  function nameFaces(name, tags = ST.faceSel) {
    if (!tags.length) return;
    commit((m) => { for (const t of tags) setFaceName(m, t, name); });
    if (name) toast(`${tags.length} yüz → ${word(name)}`, 'ok', 2000);
  }

  function drawBoundaries() {
    clear(faceBtn);
    clear(bndBox);
    faceBtn.appendChild(h('div.btn-row',
      btn(ST.faceMode ? 'Yüz seçimini bitir' : 'Yüz seçerek adlandır', () => setFaceMode(!ST.faceMode),
        { small: true, primary: !ST.faceMode, icon: ST.faceMode ? 'check' : 'target', title: '3B görünümde yüzlere tıklayıp yama adı verin' })));
    const me = lastNamed;
    if (ST.faceMode) {
      if (!ST.faceSel.length) {
        bndBox.appendChild(h('div.info-box', '3B görünümde bir yüze tıklayın. Ctrl+tık ile birden çok yüz seçip hepsine aynı adı verebilirsiniz (ör. dört yan yüz → walls). Aşağıdaki listede bir ada tıklamak o yamanın bütün yüzlerini seçer.'));
      } else {
        const names = [...new Set(ST.faceSel.map((t) => tagName(ST.model, t)))];
        const labels = ST.faceSel.map((t) => faceLabel(ST.model, t));
        const nameIn = input(names.length === 1 ? names[0] : '', () => {}, { placeholder: 'yama adı, ör. inlet' });
        const apply = () => { const v = nameIn.value.trim(); if (v) nameFaces(v); };
        nameIn.addEventListener('keydown', (e) => {
          if (e.key === 'Enter') { e.preventDefault(); apply(); } else if (e.key === 'Escape') { e.preventDefault(); nameIn.blur(); setFaceSel([]); }
        });
        bndBox.appendChild(h('div.cad-facesel',
          h('div', h('b', `${ST.faceSel.length} yüz seçili: `), h('span.faint', labels.slice(0, 6).join(', ') + (labels.length > 6 ? ` … (+${labels.length - 6})` : ''))),
          h('div.hstack', nameIn, btn('Ad ver', apply, { small: true, primary: true, icon: 'check' })),
          h('div.btn-row',
            btn('Aynı gruptaki tüm yüzleri seç', () => selectGroup(), { small: true, ghost: true, title: 'Profil/döndürme gövdelerinde tüm yan yüzler ya da kapaklar' }),
            btn('Komşu yüzleri seç (açı < 30°)', () => selectNeighbors(30), { small: true, ghost: true, title: 'Seçili yüzlerden kenar boyunca, normalleri 30 dereceden az dönen komşu yüzlere yayılır' })),
          h('div.btn-row', ...QUICK_NAMES.map((q) => btn(q, () => nameFaces(q), { small: true, ghost: true })),
            btn('Varsayılana dön', () => nameFaces(''), { small: true, ghost: true, title: 'Gövde adını (ya da gövde_yüz) kullan' }))));
        setTimeout(() => { if (document.activeElement === document.body || !document.activeElement) nameIn.focus(); }, 0);
      }
    }
    if (!me || !me.nTriangles) { bndBox.appendChild(h('div.muted', 'Model boş.')); return; }
    // ad → yüzler / alan
    const groups = me.regions.map((nm) => ({ name: nm, tags: new Set(), area: 0 }));
    const P = me.positions;
    for (let t = 0; t < me.tags.length; t++) {
      const g = groups[me.tags[t]];
      g.tags.add(me.faceTags[me.faceOf[t]]);
      const i = me.tris[3 * t], j = me.tris[3 * t + 1], k = me.tris[3 * t + 2];
      const ax = P[3 * j] - P[3 * i], ay = P[3 * j + 1] - P[3 * i + 1], az = P[3 * j + 2] - P[3 * i + 2];
      const bx = P[3 * k] - P[3 * i], by = P[3 * k + 1] - P[3 * i + 1], bz = P[3 * k + 2] - P[3 * i + 2];
      g.area += 0.5 * Math.hypot(ay * bz - az * by, az * bx - ax * bz, ax * by - ay * bx);
    }
    const tbl = h('table.tbl.cad-bnd', h('tr', h('th', ''), h('th', 'Yama adı'), h('th', 'Yüz'), h('th', 'Yüz alanı'), h('th', '')));
    for (const g of groups) {
      const tags = [...g.tags];
      if (tags.length && tags.every(isInterfaceTag)) {
        // bölge arayüzü: ad verilemez, mesh bölgelere ayrılınca iki yanda eşlenmiş yamalara dönüşür
        tbl.appendChild(h('tr.cad-if', { title: 'Bölge arayüzü: mesh bölgelere ayrıldığında iki tarafta birbirine eşlenmiş (mappedWall) yamalara dönüşür; ısı bu yüzeyden geçer. Ad verilemez.' },
          h('td', h('span.cad-swatch', { style: { background: css(IFACE_COL) } })),
          h('td.mono', g.name, ' ', h('span.cad-role', 'arayüz')),
          h('td.num', ''),
          h('td.num', fmt(g.area, 3) + ` ${unitOf()}²`),
          h('td', '')));
        continue;
      }
      const selAll = ST.faceMode && tags.length && tags.every((t) => ST.faceSel.includes(t));
      const tr = h('tr', { class: selAll ? 'sel' : '', title: tags.map((t) => faceLabel(ST.model, t)).join('\n') },
        h('td', h('span.cad-swatch', { style: { background: css(nameColor(g.name)) } })),
        h('td.mono', g.name),
        h('td.num', String(tags.length)),
        h('td.num', fmt(g.area, 3) + ` ${unitOf()}²`),
        h('td', iconBtn('file', 'Bu yamayı yeniden adlandır', async (e) => {
          e.stopPropagation();
          const v = await promptDialog(`"${g.name}" yamasının yeni adı (${tags.length} yüz):`, g.name);
          if (v && word(v) !== g.name) nameFaces(v, tags);
        }, { size: 13 })));
      tr.addEventListener('click', () => { ST.faceMode = true; setFaceSel(tags); });
      tbl.appendChild(tr);
    }
    bndBox.appendChild(tbl);
    if (!ST.faceMode) bndBox.appendChild(h('div.faint', 'Bir satıra tıklayınca o yamanın yüzleri 3B görünümde seçilir.'));
  }

  function fit(ids) {
    const list = ids ? scene.v.ids('cad').filter((x) => ids.some((id) => x.startsWith(`cad:${id}`) || x.startsWith(`cadS:${id}`))) : scene.v.ids('cad');
    if (list.length) scene.v.fitView(list);
  }

  function othersVisible(on) {
    if (!on) {
      for (const g of OTHER_GROUPS) {
        for (const id of scene.v.ids(g)) {
          const o = scene.v.get(id);
          if (o && o.visible) { scene.v.setVisible(id, false); if (!hiddenOthers.includes(id)) hiddenOthers.push(id); }
        }
      }
    } else {
      for (const id of hiddenOthers.splice(0)) if (scene.v.has(id)) scene.v.setVisible(id, true);
    }
    refreshTree();
  }

  // (lastResult: see top)
  /** Gizli üst düzey gövdeler dışa aktarılmaz: adlarını ve "hepsini göster"i veren satır (yoksa null) */
  function hiddenNote() {
    const hid = topLevel(ST.model).filter((n) => n.hidden && !isSketch(n));
    if (!hid.length) return null;
    return h('div.faint', `Gizli gövdeler dışa aktarılmaz: ${hid.map((n) => n.name).join(', ')}. `,
      btn('Hepsini göster', () => commit((mm) => { for (const n of topLevel(mm)) if (!isSketch(n)) n.hidden = false; }), { small: true, ghost: true }));
  }

  /** Çok bölgeli dışa aktarımdan sonraki "sıradaki adım" kutusu (model değişmediği sürece yeniden çizimlerde de gösterilir) */
  function afterExport(r) {
    return [
      h('div.ok-box', r.converted ? `Vaka çok bölgeli (CHT) vakaya dönüştürüldü: çözücü ${r.solver}. ` : null,
        `${r.path} hazır; bölgeler ve bölge noktaları vakaya kaydedildi. Sıradaki adım mesh: sihirbaz bölgeleri tanır, mesh'ten sonra bölgelere ayırma adımlarını kendiliğinden ekler.`),
      r.removedRegions && r.removedRegions.length ? h('div.faint', `Modelde artık bulunmayan bölgeler listeden çıkarıldı: ${r.removedRegions.join(', ')} (dosyaları duruyor).`) : null,
      r.snappyStale ? h('div.warn-box', 'Yüzey adları değişti: mevcut snappyHexMeshDict eski adlarla yazılmış. Mesh panelinde "Sihirbazla yeniden oluştur" ile yenileyin.')
        : (r.hasMesh ? h('div.info-box', 'Vakadaki mesh önceki modele ait: mesh\'i yeniden oluşturun.') : null),
      r.removedTopoSet ? h('div.faint', 'system/topoSetDict içindeki hücre bölgesi (cellZone) tanımları kaldırıldı: bölgeler artık CAD modelinden geliyor (dosyanın eski hali Dosyalar panelindeki geçmişte durur).') : null,
      h('div.btn-row',
        btn('snappyHexMesh sihirbazı', () => navigate('mesh', 'snappy'), { small: true, icon: 'grid', primary: true }),
        btn('Çok Bölge (CHT) paneli', () => navigate('regions'), { small: true, icon: 'layers', title: 'Malzeme, başlangıç sıcaklığı ve ısı kaynağı bölge bölge buradan seçilir' }),
        btn('Geometri paneli', () => navigate('geometry'), { small: true, icon: 'cube' })),
    ].filter(Boolean);
  }

  /** Vakadaki bölge türü CAD modelindekinden farklı (Çok Bölge (CHT) panelinde değiştirilmiş) → 'case' | 'model' | null */
  function kindDialog(diff) {
    return new Promise((resolve) => {
      let done = false;
      const fin = (v) => { if (!done) { done = true; resolve(v); } };
      const body = h('div.stack',
        h('div.warn-box', 'Bölge türü vakada ve CAD modelinde farklı (tür, Çok Bölge (CHT) panelinde değiştirilmiş):'),
        h('ul', ...diff.map((d) => h('li', `${d.r.name}: vakada ${KIND_LABEL[d.was]}, CAD modelinde ${KIND_LABEL[d.r.kind]}`))),
        h('div.faint', 'Bir bölgenin türü değişirse sözlükleri yeniden yazılır: malzeme, başlangıç sıcaklığı ve ısı kaynağı varsayılana döner.'));
      modal({ title: 'Bölge türü uyuşmuyor', body, onClose: () => fin(null), actions: [
        { label: 'Vazgeç', onClick: () => fin(null) },
        { label: 'CAD modelindeki türü yaz', onClick: () => fin('model') },
        { label: 'Vakadaki türü koru', primary: true, onClick: () => fin('case') }] });
    });
  }

  function drawResult(ms) {
    clear(result);
    clear(exportBox);
    const m = ST.model;
    const tops = topLevel(m).filter((n) => !n.hidden);
    if (!tops.length) {
      lastNamed = null;
      drawBoundaries();
      result.appendChild(h('div.muted', 'Görünür gövde yok.')); exportBox.appendChild(h('div.muted', 'Dışa aktarılacak gövde yok.'));
      return;
    }
    const t0 = performance.now();
    const R = regionData();
    if (R && R.regions.length >= 2) { drawRegionResult(m, R, ms); return; }
    const polys = ST.ev.result(m);
    const raw = meshOf(polys);
    const me = namedMesh(m, raw);      // kaynak yüzler → yama adları
    lastResult = raw;
    lastNamed = me;
    if (ST.faceSel.length) {
      const present = new Set(raw.regions);
      const keep = ST.faceSel.filter((t) => present.has(t));
      if (keep.length !== ST.faceSel.length) ST.faceSel = keep;
    }
    drawBoundaries();
    const tm = ms + performance.now() - t0;
    const [mn, mx] = me.bounds;
    const closed = me.nOpen === 0 && me.nNonManifold === 0;
    const U = m.unit === 'mm' ? 'mm' : 'm';
    const uf = m.unit === 'mm' ? 0.001 : 1;
    result.appendChild(h('div.kv',
      h('span', 'Gövde'), h('span', `${tops.length} üst düzey gövde${tops.length > 1 ? ' (dışa aktarımda birleştirilir)' : ''}`),
      h('span', 'Üçgen / nokta'), h('span', `${me.nTriangles.toLocaleString(mfLocale())} / ${me.nPoints.toLocaleString(mfLocale())}`),
      h('span', 'Kapalılık'), h('span', closed ? h('span.badge.ok', 'kapalı, manifold ✓') : h('span.badge.error', `${me.nOpen} açık, ${me.nNonManifold} manifold-dışı kenar`)),
      h('span', 'Hacim / alan'), h('span', `${fmt(me.volume, 5)} ${U}³ / ${fmt(me.area, 5)} ${U}²`),
      h('span', 'Sınır kutusu'), h('span', `(${mn.map((x) => fmt(x, 4)).join(' ')}) – (${mx.map((x) => fmt(x, 4)).join(' ')})`),
      h('span', 'Boyut'), h('span', mx.map((x, i) => fmt(x - mn[i], 4)).join(' × ') + ' ' + U),
      h('span', 'Yamalar'), h('span', me.regions.join(', ')),
      h('span', 'Süre'), h('span', `${tm.toFixed(0)} ms`)));
    if (R) for (const pr of R.problems) result.appendChild(h(R.blockers.includes(pr) ? 'div.error-box' : 'div.warn-box', pr));
    if (!closed) result.appendChild(h('div.warn-box', 'Sonuç tam kapalı değil (çok ince/teğet kesişimler olabilir). snappyHexMesh çoğu durumda yine çalışır; sorun olursa gövdeleri biraz kaydırın ya da segment sayısını değiştirin.'));
    if (uf === 1 && Math.max(...mx.map((x, i) => x - mn[i])) > 50) result.appendChild(h('div.warn-box', 'Boyutlar büyük: OpenFOAM metre kullanır. Milimetre ile çizdiyseniz aşağıda "Model birimi"ni mm yapın (dışa aktarımda ×0.001 uygulanır).'));

    // export
    if (ST.exportFor !== ST.name) { ST.exportFor = ST.name; ST.exportFile = m.exportFile || ST.name || 'model'; }
    const st = { get file() { return ST.exportFile; }, set file(v) { ST.exportFile = v; } };
    const fileIn = input(st.file, (v) => { st.file = word(v); fileIn.value = st.file; });
    exportBox.append(
      h('div.form', row('Model birimi', select([['m', 'metre (m)'], ['mm', 'milimetre (mm) → STL ×0.001 ile metreye çevrilir']], m.unit || 'm', (v) => commit((mm) => { mm.unit = v; })), 'STL her zaman metre olarak yazılır (OpenFOAM SI)'),
        row('Dosya adı', h('span.hstack.grow', fileIn, h('span.faint', '.stl')), 'constant/triSurface/<ad>.stl olarak yazılır (varsa yedeklenip üzerine yazılır)')),
      h('div.faint', `Yamalar (ayrı solid → snappy yamaları): ${me.regions.join(', ')}`),
      tops.length > 1 ? h('div.faint', 'Not: görünür üst düzey gövdeler dışa aktarımda tek STL içinde birleştirilir. Her gövdeyi ayrı dosyaya yazmak için "Gövdeleri ayrı yaz" düğmesini kullanın (ör. araç ayrı, tünel ayrı).') : null,
      tops.length > 1 && !tops.some(isPartition) ? h('div.info-box',
        'Gövdeler ayrı mesh bölgeleri olacaksa (ör. akışkan + katı: eşlenik ısı transferi) birleştirmek yerine bölgelere ayırın: ortak yüzeyler arayüz olur, bölge noktaları kendiliğinden hesaplanır. ',
        btn('Bölgelere ayır…', () => partitionDialog(tops.map((x) => x.id)), { small: true, icon: 'layers', cls: 'box-btn' })) : null,
      tops.length === 1 && tops[0].kind === 'boolean' && tops[0].op === 'subtract' ? h('div.info-box',
        'Çıkarılan gövde de ayrı bir mesh bölgesi olacaksa (ör. borunun içindeki akışkan: eşlenik ısı transferi) çıkarma işlemini bölgelere ayırın. ',
        btn('Bölgelere ayır…', () => partitionDialog(tops[0].id), { small: true, icon: 'layers', cls: 'box-btn' })) : null,
      tops.some(isPartition) ? h('div.warn-box', 'Bölme düğümü tek bölge veriyor (bir gövde boş kaldı ya da bölmede tek gövde var): çok bölgeli dışa aktarım yapılamaz. Bölmeyi seçip Özellikler → "Mesh bölgeleri" listesinde sırayı düzeltin (içteki gövde altta olmalı). Aşağıdaki düğme tek parça STL yazar.') : null,
      hiddenNote(),
      h('div.btn-row',
        btn('triSurface\'e kaydet', async () => {
          if (WK.busy || !ST.ev.isCached(ST.model) || lastNamed !== me) { toast('Model değişti ve sonuç henüz güncellenmedi: hesaplama bitince yeniden deneyin.', 'warn', 7000); return; }
          const fname = word(st.file);
          const stl = toSTL(scaleMesh(me, uf), fname);
          commit((mm) => { mm.exportFile = fname; }, { redraw: false });
          const r = await api.post('cad/export', { case: S.case, name: ST.name, file: fname, stl, model: ST.model });
          ST.lastSaved = JSON.stringify(ST.model);
          setStatus('kaydedildi');
          await refreshSummary().catch(() => {});
          const inf = r.info;
          toast(`${r.path} yazıldı: ${inf.nTriangles.toLocaleString(mfLocale())} üçgen, ${inf.closed ? 'kapalı ✓' : `${inf.openEdges} açık kenar`}, bölgeler: ${inf.regions.map((x) => x.name).join(', ')}`, inf.closed ? 'ok' : 'warn', 9000);
          clear(after);
          after.append(h('div.ok-box', `${r.path} hazır. `),
            h('div.btn-row',
              btn('snappyHexMesh sihirbazı', () => navigate('mesh', 'snappy'), { small: true, icon: 'grid', primary: true }),
              btn('Geometri paneli', () => navigate('geometry'), { small: true, icon: 'cube' })));
        }, { primary: true, icon: 'save' }),
        tops.length > 1 ? btn('Gövdeleri ayrı yaz', async () => {
          if (WK.busy || !ST.ev.isCached(ST.model) || lastNamed !== me) { toast('Model değişti ve sonuç henüz güncellenmedi: hesaplama bitince yeniden deneyin.', 'warn', 7000); return; }
          const fname = word(st.file);
          const parts = tops.map((nd) => {
            const mm = namedMesh(m, meshOf(ST.ev.whole(m, nd.id)));
            return { file: `${fname}_${nd.name}`, stl: toSTL(scaleMesh(mm, uf), word(nd.name)) };
          });
          const r = await api.post('cad/export_parts', { case: S.case, name: ST.name, parts, model: ST.model });
          ST.lastSaved = JSON.stringify(ST.model);
          await refreshSummary().catch(() => {});
          toast(`${r.files.length} dosya yazıldı: ${r.files.map((x) => x.file).join(', ')}`, 'ok', 7000);
          clear(after);
          after.append(h('div.ok-box', `${r.files.length} dosya constant/triSurface içinde hazır. Aynı klasördeki eski birleşik STL de mesh'e girer: gerekmiyorsa Geometri panelinden silin.`),
            h('div.btn-row',
              btn('snappyHexMesh sihirbazı', () => navigate('mesh', 'snappy'), { small: true, icon: 'grid', primary: true }),
              btn('Geometri paneli', () => navigate('geometry'), { small: true, icon: 'cube' })));
        }, { icon: 'save', title: 'Her üst düzey gövde constant/triSurface/<ad>_<gövde>.stl olarak ayrı yazılır' }) : null,
        btn('STL indir', () => {
          const blob = new Blob([toSTL(scaleMesh(me, uf), word(st.file))], { type: 'model/stl' });
          const a = h('a', { href: URL.createObjectURL(blob), download: word(st.file) + '.stl' });
          a.click();
        }, { icon: 'download' })));
    const after = h('div.stack');
    exportBox.appendChild(after);
  }

  /**
   * Çok bölgeli model (bölme düğümü, ≥ 2 bölge): sonuç özeti bölge tablosu + arayüzlerdir; dışa aktarım tek adımda
   * yüzeyi (arayüzler tek kopya), bölge listesini ve bölge noktalarını vakaya yazar.
   */
  function drawRegionResult(m, R, ms) {
    const t0 = performance.now();
    const raw = meshOf(R.surface);
    const me = namedMesh(m, raw);
    lastResult = raw;
    lastNamed = me;
    if (ST.faceSel.length) {
      const present = new Set(raw.regions);
      const keep = ST.faceSel.filter((t) => present.has(t));
      if (keep.length !== ST.faceSel.length) ST.faceSel = keep;
    }
    drawBoundaries();
    const U = m.unit === 'mm' ? 'mm' : 'm';
    const uf = m.unit === 'mm' ? 0.001 : 1;
    const rcol = regionColors(R);
    const [mn, mx] = me.bounds;
    const nf = R.regions.filter((r) => r.kind === 'fluid').length, ns = R.regions.length - nf;
    const open = [];
    const tbl = h('table.tbl.cad-bnd.cad-reg', h('tr', h('th', ''), h('th', 'Bölge'), h('th', 'Tür'), h('th', 'Hacim'), h('th', 'En dar yer')));
    for (const r of R.regions) {
      const pm = meshOf(r.polys);
      if (pm.nOpen || pm.nNonManifold) open.push(r.name);
      const tr = h('tr', { class: ST.sel.includes(r.node.id) && ST.piece === r.src ? 'sel' : '',
        title: r.neighbours.length ? `Komşu bölgeler: ${r.neighbours.map((q) => q.name).join(', ')}` : 'Hiçbir bölgeye değmiyor' },
        h('td', h('span.cad-swatch', { style: { background: css(rcol.get(r.id) || [0.5, 0.5, 0.5]) } })),
        h('td.mono', r.name),
        h('td', r.kind === 'fluid' ? 'akışkan' : 'katı'),
        h('td.num', `${fmt(pm.volume, 4)} ${U}³`),
        h('td.num', r.gap > 0 ? `${fmt(r.gap, 3)} ${U}` : '–'));
      tr.addEventListener('click', () => setSel([r.node.id], r.src));
      tbl.appendChild(tr);
    }
    const patchNames = me.regions.filter((nm, i) => !isInterfaceTag(raw.regions[firstTagOf(me, i)]));
    const tm = ms + performance.now() - t0;
    const ok = raw.nOpen === 0 && !open.length;
    result.appendChild(h('div.kv',
      h('span', 'Model'), h('span', `çok bölgeli: ${nf} akışkan, ${ns} katı bölge`),
      h('span', 'Üçgen / nokta'), h('span', `${me.nTriangles.toLocaleString(mfLocale())} / ${me.nPoints.toLocaleString(mfLocale())}`),
      h('span', 'Kapalılık'), h('span', ok ? h('span.badge.ok', 'bütün bölgeler kapalı ✓') : h('span.badge.error', open.length ? `kapalı olmayan bölge: ${open.join(', ')}` : `${raw.nOpen} açık kenar`)),
      h('span', 'Arayüzler'), h('span', R.interfaces.length ? R.interfaces.map((q) => `${q.a} ↔ ${q.b} (${fmt(q.area, 3)} ${U}²)`).join(', ') : 'yok'),
      h('span', 'Sınır kutusu'), h('span', `(${mn.map((x) => fmt(x, 4)).join(' ')}) – (${mx.map((x) => fmt(x, 4)).join(' ')})`),
      h('span', 'Boyut'), h('span', mx.map((x, i) => fmt(x - mn[i], 4)).join(' × ') + ' ' + U),
      h('span', 'Yamalar'), h('span', patchNames.join(', ') || '–'),
      h('span', 'Süre'), h('span', `${tm.toFixed(0)} ms`)));
    result.appendChild(tbl);
    result.appendChild(h('div.faint', 'Bir satıra tıklayınca o bölge 3B görünümde vurgulanır. "En dar yer", bölgenin en ince yerindeki kalınlıktır (duvar, kanatçık ya da iki yüzey arasındaki aralık): mesh bu aralığa en az 4 hücre sığdıracak incelikte olmalıdır (sihirbaz inceltme seviyesini buna göre önerir).'));
    if (!R.interfaces.length) result.appendChild(h('div.warn-box', 'Bölgeler birbirine değmiyor: aralarında arayüz oluşmaz, ısı geçişi hesaplanmaz. Gövdeleri temas edecek ya da iç içe olacak biçimde yerleştirin.'));
    if (open.length) result.appendChild(h('div.warn-box', `Kapalı olmayan bölge var (${open.join(', ')}): çok ince / teğet kesişimler olabilir. Gövdeleri biraz kaydırın ya da segment sayılarını eşitleyin.`));
    for (const pr of R.problems) result.appendChild(h(R.blockers.includes(pr) ? 'div.error-box' : 'div.warn-box', pr));
    if (R.others.length) result.appendChild(h('div.warn-box', `Bölme dışında kalan gövdeler çok bölgeli dışa aktarıma girmez: ${R.others.join(', ')}. Bölge olacaklarsa bölmeyi seçip Özellikler → "Gövde ekle" ile ekleyin; gerekmiyorlarsa gizleyin.`));
    const noIO = fluidsWithoutIO(R);
    for (const r of R.regions) {
      if (noIO.includes(r.name)) {
        result.appendChild(h('div.info-box', `"${r.name}" akışkan bölgesinin giriş / çıkış yüzleri adlandırılmamış. Akış olacaksa Sınırlar bölümünde "Yüz seçerek adlandır" ile uç yüzlere inlet ve outlet adını verin (kapalı bir hacimse gerekmez).`));
      }
    }
    if (uf === 1 && Math.max(...mx.map((x, i) => x - mn[i])) > 50) result.appendChild(h('div.warn-box', 'Boyutlar büyük: OpenFOAM metre kullanır. Milimetre ile çizdiyseniz aşağıda "Model birimi"ni mm yapın (dışa aktarımda ×0.001 uygulanır).'));

    // dışa aktarım
    if (ST.exportFor !== ST.name) { ST.exportFor = ST.name; ST.exportFile = m.exportFile || ST.name || 'model'; }
    const st = { get file() { return ST.exportFile; }, set file(v) { ST.exportFile = v; } };
    const fileIn = input(st.file, (v) => { st.file = word(v); fileIn.value = st.file; });
    const after = h('div.stack');
    const convInfo = chtApp() ? null
      : h('div.info-box', 'Bu vaka tek bölgeli. Dışa aktarırken vaka çok bölgeli (eşlenik ısı transferi) vakaya dönüştürülür; önce onayınız istenir ve bir anlık görüntü alınır.');
    // Tıklama, bekleyen yeniden hesaplama Sonuç bölümünü yenilemeden gelebilir (ağır model, açık onay penceresi):
    // eski yüzey / bölge noktaları yeni model kaydıyla birlikte yazılmamalı
    const stale = () => WK.busy || !ST.ev.isCached(ST.model) || regionData() !== R;
    const staleStop = () => { if (!stale()) return false; toast('Model değişti ve sonuç henüz güncellenmedi: hesaplama bitince yeniden deneyin.', 'warn', 7000); return true; };
    const doExport = async () => {
      if (staleStop()) return;
      if (R.blockers.length) { toast(`Bu model çok bölgeli olarak dışa aktarılamaz: ${R.blockers[0]}`, 'error', 12000); return; }
      const fname = word(st.file);
      // giriş / çıkış adı olmayan akışkan: bütün dış yüzleri tek duvar yaması olur → bir kez sor
      const noIO = fluidsWithoutIO(R).filter((x) => !ST.ioAck.has(x));
      if (noIO.length) {
        if (!await confirmDialog(`${noIO.map((x) => `"${x}"`).join(', ')} akışkan bölgesinde giriş / çıkış yüzü adlandırılmamış: bölgenin bütün dış yüzleri tek bir duvar yaması olur ve akış tanımlanamaz (kapalı bir hacimse sorun değildir). Yine de dışa aktarılsın mı?`, { ok: 'Yine de dışa aktar' })) return;
        for (const x of noIO) ST.ioAck.add(x);
        if (staleStop()) return;
      }
      let convert = null;
      const kindFix = new Map();
      if (!chtApp()) {      // her tıklamada güncel durum: ilk dışa aktarım vakayı dönüştürmüş olabilir
        convert = await convertDialog(R);
        if (!convert || staleStop()) return;
      } else {
        // tür Çok Bölge (CHT) panelinde değiştirilmiş olabilir: sessizce geri çevirme (malzeme / kaynak ayarı da sıfırlanırdı)
        const now = await api.get('cht', { case: S.case }).catch(() => null);
        if (staleStop()) return;
        const diff = R.regions.map((r) => ({ r, was: now ? (now.regions.find((x) => x.name === r.name) || {}).kind : null })).filter((d) => d.was && d.was !== d.r.kind);
        if (diff.length) {
          const pick = await kindDialog(diff);
          if (!pick || staleStop()) return;
          if (pick === 'case') {
            for (const d of diff) kindFix.set(d.r.name, d.was);
            commit((mm) => { for (const d of diff) setPart(mm, d.r.node.id, d.r.src, { kind: d.was }); }, { redraw: false });
          }
        }
      }
      const pay = regionExport(m, R, me, fname, (polys) => meshOf(polys).volume);
      for (const x of pay.regions) if (kindFix.has(x.name)) x.kind = kindFix.get(x.name);
      commit((mm) => { mm.exportFile = fname; }, { redraw: false });
      const r = await api.post('cad/export_regions', { case: S.case, name: ST.name, file: fname, model: ST.model, convert, ...pay });
      ST.lastSaved = JSON.stringify(ST.model);
      setStatus('kaydedildi');
      await refreshSummary().catch(() => {});
      const list = pay.regions.map((x) => `${x.name} (${KIND_LABEL[x.kind]})`).join(', ');
      toast(`${r.path} yazıldı. Bölgeler: ${list}`, 'ok', 9000);
      if (convInfo) convInfo.style.display = 'none';
      ST.exported = { name: ST.name, json: ST.lastSaved, r };
      clear(after);
      after.append(...afterExport(r));
      if (kindFix.size) drawAll(false);        // ağaçtaki tür etiketleri ve renkler düzeltilen türe göre yenilensin
    };
    exportBox.append(
      h('div.form', row('Model birimi', select([['m', 'metre (m)'], ['mm', 'milimetre (mm) → STL ×0.001 ile metreye çevrilir']], m.unit || 'm', (v) => commit((mm) => { mm.unit = v; })), 'STL her zaman metre olarak yazılır (OpenFOAM SI)'),
        row('Dosya adı', h('span.hstack.grow', fileIn, h('span.faint', '.stl')), 'constant/triSurface/<ad>.stl olarak yazılır (varsa yedeklenip üzerine yazılır)')),
      h('div.faint', 'Tek bir STL yazılır: her yama ayrı solid, bölgeler arası her arayüz yalnızca bir kez. Bölge adları, türleri ve her bölgenin iç noktası vakaya kaydedilir; snappyHexMesh hacmi bu noktalarla bölgelere ayırır.'),
      convInfo,
      h('div.btn-row',
        btn('Çok bölgeli olarak dışa aktar', doExport, { primary: true, icon: 'layers', title: 'Yüzeyi constant/triSurface içine yazar, bölge listesini ve bölge noktalarını vakaya kaydeder' }),
        btn('STL indir', () => {
          const blob = new Blob([toSTL(scaleMesh(me, uf), word(st.file))], { type: 'model/stl' });
          const a = h('a', { href: URL.createObjectURL(blob), download: word(st.file) + '.stl' });
          a.click();
        }, { icon: 'download' })),
      hiddenNote(),
      after);
    // model son dışa aktarımdan beri değişmediyse "sıradaki adım" kutusu yeniden çizimlerde de kalır
    if (ST.exported && ST.exported.name === ST.name && ST.exported.json === JSON.stringify(ST.model)) after.append(...afterExport(ST.exported.r));
  }

  /** Tek bölgeli vakayı çok bölgeliye dönüştürme onayı → { solver, simType, model } | null */
  function convertDialog(R) {
    return new Promise((resolve) => {
      const app = (S.summary && S.summary.application) || '?';
      const o = { solver: /pimple|piso|ico|inter|rhoPimple|buoyantPimple|chtMultiRegionFoam/i.test(app) ? 'chtMultiRegionFoam' : 'chtMultiRegionSimpleFoam', flow: 'RAS' };
      let done = false;
      const fin = (v) => { if (!done) { done = true; resolve(v); } };
      const hasFluid = R.regions.some((r) => r.kind === 'fluid');
      // tek bölgeli çözümün zaman dizinleri çok bölgeli vakada okunamaz: dönüştürürken silinir (anlık görüntüde kalır)
      const times = [...((S.summary && S.summary.times) || []), ...((S.summary && S.summary.processorTimes) || []).map((t) => `processor*/${t}`)]
        .filter((t) => Number(String(t).split('/').pop()) !== 0);
      const body = h('div.stack',
        h('div.info-box', `Bu vaka şu an tek bölgeli (${app}). Bölgeli geometri ancak çok bölgeli (eşlenik ısı transferi, CHT) bir vakada kullanılabilir.`),
        h('div', 'Dönüştürme şunları yapar:'),
        h('ul.cad-ul',
          h('li', 'Çözücü çok bölgeli çözücü olur; her bölge için ayrı sözlükler (malzeme, şemalar, çözücü ayarları) yazılır.'),
          h('li', 'Tek bölgeli sınır koşulu / alan dosyaları (0/U, 0/p …) ve tek bölgeli malzeme sözlükleri kaldırılır: sınır koşulları mesh bölgelere ayrıldıktan sonra bölge bölge kurulur.'),
          h('li', 'Öncesinde vakanın anlık görüntüsü alınır; "Anlık Görüntüler" bölümünden geri dönebilirsiniz. Mesh ve geometri dosyalarına dokunulmaz.')),
        times.length ? h('div.warn-box', `Vakada tek bölgeli çözüm sonuçları var (${times.slice(0, 6).join(', ')}${times.length > 6 ? ' …' : ''}). Dönüştürürken bu zaman dizinleri ve processor* klasörleri silinir.`) : null,
        h('div.form',
          row('Çözücü', select([['chtMultiRegionSimpleFoam', 'chtMultiRegionSimpleFoam (kararlı hâl)'], ['chtMultiRegionFoam', 'chtMultiRegionFoam (zamana bağlı)']], o.solver, (v) => { o.solver = v; })),
          hasFluid ? row('Akış', select([['RAS', 'türbülanslı (k-ω SST)'], ['laminar', 'laminer']], o.flow, (v) => { o.flow = v; }), 'Akışkan bölgelerin türbülans modeli; sonradan Fizik panelinden değiştirilebilir') : null));
      modal({ title: 'Vakayı çok bölgeli vakaya dönüştür', body, onClose: () => fin(null), actions: [
        { label: 'Vazgeç', onClick: () => fin(null) },
        { label: 'Dönüştür ve dışa aktar', primary: true, onClick: () => fin({ solver: o.solver, simType: o.flow, model: o.flow === 'RAS' ? 'kOmegaSST' : null, clearResults: times.length > 0 }) }] });
    });
  }
  void lastResult;
}

/** Adlandırılmış ağda i. yamanın ilk kaynak etiketinin dizini (yama → kaynak yüz) */
function firstTagOf(me, i) {
  for (let t = 0; t < me.tags.length; t++) if (me.tags[t] === i) return me.faceOf[t];
  return 0;
}

// -------------------------------------------------------------------------------------------------
// small widgets
// -------------------------------------------------------------------------------------------------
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

function stepFor(v, base) {
  if (base) return base;
  const a = Math.abs(v);
  if (!a) return 0.01;
  return 10 ** (Math.floor(Math.log10(a)) - 1);
}

/** Sayı girişi: ifade kabul eder, ↑/↓ ile artırır (Shift ×10, Alt ÷10). */
function num(value, onChange, opt = {}) {
  const el = h('input.inp.num', { value: fnum(value), spellcheck: false });
  let last = el.value;
  const commit = () => {
    if (el.value === last) return;
    const v = evalNum(el.value);
    if (!isFinite(v)) { el.classList.add('bad'); return; }
    el.classList.remove('bad');
    el.value = fnum(v);
    last = el.value;
    onChange(v);
  };
  el.addEventListener('change', commit);
  el.addEventListener('keydown', (e) => {
    if (e.key === 'Enter') { commit(); el.blur(); return; }
    if (e.key === 'ArrowUp' || e.key === 'ArrowDown') {
      e.preventDefault();
      const cur = evalNum(el.value);
      const v0 = isFinite(cur) ? cur : 0;
      let st = stepFor(v0, opt.step);
      if (opt.int) st = 1;
      if (e.shiftKey) st *= 10;
      if (e.altKey) st /= 10;
      el.value = fnum(+(v0 + (e.key === 'ArrowUp' ? st : -st)).toPrecision(12));
      commit();
    }
  });
  return el;
}

function vec3(v, onChange, opt = {}) {
  const cur = (v || [0, 0, 0]).slice();
  const wrap = h('span.cad-vec');
  ['x', 'y', 'z'].forEach((a, i) => {
    const e = num(cur[i], (x) => { cur[i] = x; onChange(cur.slice()); }, opt);
    e.placeholder = a;
    e.title = a;
    wrap.appendChild(e);
  });
  return wrap;
}

function profileSvg(pts, revolve) {
  const ns = 'http://www.w3.org/2000/svg';
  const svg = document.createElementNS(ns, 'svg');
  const W = 220, H = 120, pad = 10;
  svg.setAttribute('viewBox', `0 0 ${W} ${H}`);
  svg.setAttribute('width', W);
  svg.setAttribute('height', H);
  if (!pts || pts.length < 2) return svg;
  const xs = pts.map((p) => p[0]).concat(revolve ? [0] : []), ys = pts.map((p) => p[1]);
  const x0 = Math.min(...xs), x1 = Math.max(...xs), y0 = Math.min(...ys), y1 = Math.max(...ys);
  const s = Math.min((W - 2 * pad) / Math.max(x1 - x0, 1e-12), (H - 2 * pad) / Math.max(y1 - y0, 1e-12));
  const X = (x) => pad + (x - x0) * s, Y = (y) => H - pad - (y - y0) * s;
  if (revolve) {
    const ax = document.createElementNS(ns, 'line');
    ax.setAttribute('x1', X(0)); ax.setAttribute('x2', X(0)); ax.setAttribute('y1', 2); ax.setAttribute('y2', H - 2);
    ax.setAttribute('stroke', 'currentColor'); ax.setAttribute('stroke-dasharray', '4 3'); ax.setAttribute('opacity', '0.5');
    svg.appendChild(ax);
  }
  const pg = document.createElementNS(ns, 'polygon');
  pg.setAttribute('points', pts.map((p) => `${X(p[0]).toFixed(1)},${Y(p[1]).toFixed(1)}`).join(' '));
  pg.setAttribute('fill', 'var(--accent-soft)');
  pg.setAttribute('stroke', 'var(--accent)');
  pg.setAttribute('stroke-width', '1.5');
  svg.appendChild(pg);
  pts.forEach((p, i) => {
    const c = document.createElementNS(ns, 'circle');
    c.setAttribute('cx', X(p[0])); c.setAttribute('cy', Y(p[1])); c.setAttribute('r', 2.5);
    c.setAttribute('fill', i === 0 ? 'var(--warn)' : 'var(--accent)');
    svg.appendChild(c);
  });
  return svg;
}

/** Taslağın küçük önizlemesi: kapalı bölgeler dolu, yardımcı varlıklar kesikli */
function sketchSvg(params) {
  const ns = 'http://www.w3.org/2000/svg';
  const svg = document.createElementNS(ns, 'svg');
  const W = 260, H = 130, pad = 8;
  svg.setAttribute('viewBox', `0 0 ${W} ${H}`);
  svg.setAttribute('width', W);
  svg.setAttribute('height', H);
  svg.setAttribute('class', 'cad-skthumb');
  const ents = params.ents || [];
  if (!ents.length) return svg;
  const [mn, mx] = sketchBBox(ents);
  const s = Math.min((W - 2 * pad) / Math.max(mx[0] - mn[0], 1e-12), (H - 2 * pad) / Math.max(mx[1] - mn[1], 1e-12));
  const ox = (W - (mx[0] - mn[0]) * s) / 2, oy = (H - (mx[1] - mn[1]) * s) / 2;
  const X = (x) => (ox + (x - mn[0]) * s).toFixed(1), Y = (y) => (H - oy - (y - mn[1]) * s).toFixed(1);
  const d = (P, closed) => P.map((q, i) => `${i ? 'L' : 'M'}${X(q[0])} ${Y(q[1])}`).join('') + (closed ? 'Z' : '');
  let an = null;
  try { an = analyze(params); } catch { an = null; }
  if (an) {
    for (const rg of an.regions) {
      const p = document.createElementNS(ns, 'path');
      p.setAttribute('d', [rg.outer, ...rg.holes].map((i) => d(an.loops[i].pts, true)).join(''));
      p.setAttribute('fill', rg.bad ? 'var(--danger-soft)' : 'var(--accent-soft)');
      p.setAttribute('fill-rule', 'evenodd');
      svg.appendChild(p);
    }
  }
  for (const e of ents) {
    if (e.type === 'point') continue;
    const p = document.createElementNS(ns, 'path');
    p.setAttribute('d', d(tessEnt(e, { mode: 'n', n: 64 }), isClosedEnt(e)));
    p.setAttribute('fill', 'none');
    p.setAttribute('stroke', e.cons ? 'var(--text-faint)' : 'var(--accent)');
    p.setAttribute('stroke-width', e.cons ? '1' : '1.5');
    if (e.cons) p.setAttribute('stroke-dasharray', '4 3');
    svg.appendChild(p);
  }
  return svg;
}
