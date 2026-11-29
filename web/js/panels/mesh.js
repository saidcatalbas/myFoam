// Mesh paneli: blockMesh, snappyHexMesh, içe aktarma, araçlar, kalite
import { api } from '../api.js';
import { S, loadDict, invalidateDicts, runSteps, waitJob, refreshMesh, refreshSummary, getIn, dictOps, setDict, scope } from '../store.js';
import { h, btn, icon, iconBtn, section, toast, modal, input, row, toggle, select, vecInput, fmt, empty, clear, tabs, parseVec, unq, confirmDialog, promptDialog, menu } from '../ui.js';
import { bindFields } from '../forms.js';
import { addBoxOutline, loadSet, loadBoundary, marker, pickPoint, scene, loadSurface, highlightPatch, refreshTree } from '../scene.js';
import { navigate, diagnoseLog } from '../actions.js';
import { blDesigner, wallAnalysis, gradingCalc, meshReportCard, wallUnits, heightForYplus, countForTransition } from '../blcalc.js';
import { estimateBox, intentChip, postMeshCard } from './mesh-diag-ui.js';

let tab = 'block';
let layersFocus = false;
const SN = 'system/snappyHexMeshDict';
const BM = 'system/blockMeshDict';

export default async function render(root, ctx) {
  const sc = scope();
  const body = h('div.stack');
  const t = tabs([
    { id: 'block', label: 'blockMesh', icon: 'box' },
    { id: 'snappy', label: 'snappyHexMesh', icon: 'cube' },
    { id: 'import', label: 'İçe aktar', icon: 'upload' },
    { id: 'tools', label: 'Araçlar', icon: 'wand' },
    { id: 'quality', label: 'Kalite', icon: 'check' },
  ], tab, (id) => { tab = id; draw(); });
  const repSec = section('Mevcut mesh ve y+ (tahmini)', { open: true });
  repSec.style.display = 'none';
  const drawReport = async () => {
    let rep = null;
    try { rep = await api.get('meshreport', { case: S.case }); } catch { rep = null; }
    if (!rep || !rep.exists) { repSec.style.display = 'none'; return; }
    repSec.style.display = '';
    clear(repSec.body);
    repSec.body.appendChild(meshReportCard(rep, { onU: async (u) => { await api.post('flowref', { case: S.case, U: u }); drawReport(); } }));
  };
  root.append(repSec, t, body);
  drawReport();
  sc.on('mesh', () => drawReport());
  if (ctx.focus && String(ctx.focus).includes('snappy')) { tab = 'snappy'; }
  layersFocus = !!(ctx.focus && String(ctx.focus).includes('layers'));
  const draw = async () => {
    clear(body);
    try {
      if (tab === 'block') await blockTab(body);
      else if (tab === 'snappy') await snappyTab(body);
      else if (tab === 'import') await importTab(body);
      else if (tab === 'tools') await toolsTab(body);
      else await qualityTab(body);
    } catch (e) { body.appendChild(h('div.error-box', e.message)); console.error(e); }
  };
  [...t.children].forEach((c, i) => c.classList.toggle('active', ['block', 'snappy', 'import', 'tools', 'quality'][i] === tab));
  await draw();
  sc.on('mesh', () => { if (tab === 'quality') draw(); });
  return () => { sc.dispose(); clearMeshHelpers(); };
}

/** Mesh adımından çıkınca bu panelin 3B yardımcıları (blockMesh kutusu, iyileştirme/topoSet kutuları, locationInMesh) kalmasın. */
function clearMeshHelpers() {
  if (!scene.v) return;
  for (const id of scene.v.ids()) if (id === 'blockMesh' || id.startsWith('geo:') || id.startsWith('topo:')) scene.v.remove(id);
  scene.v.removeMarker('loc');
  refreshTree();
}

// ---------------------------------------------------------------------------
// helpers
// ---------------------------------------------------------------------------
function nums(s) { return (String(s ?? '').match(/-?\d*\.?\d+(?:e[-+]?\d+)?/gi) || []).map(Number); }

function blockInfo(data) {
  if (!data) return null;
  const verts = [];
  const vtxt = typeof data.vertices === 'string' ? data.vertices : '';
  for (const m of vtxt.matchAll(/\(\s*([^()]+?)\s*\)/g)) {
    const n = nums(m[1]);
    if (n.length === 3) verts.push(n);
  }
  const scale = Number(data.scale ?? data.convertToMeters ?? 1) || 1;
  if (!verts.length) return null;
  const mn = [0, 1, 2].map((i) => Math.min(...verts.map((v) => v[i])) * scale);
  const mx = [0, 1, 2].map((i) => Math.max(...verts.map((v) => v[i])) * scale);
  const blocks = [];
  const btxt = typeof data.blocks === 'string' ? data.blocks : JSON.stringify(data.blocks || '');
  for (const m of btxt.matchAll(/hex\s*\(([^)]*)\)\s*(?:\w+\s*)?\(\s*(\d+)\s+(\d+)\s+(\d+)\s*\)/g)) blocks.push([+m[2], +m[3], +m[4]]);
  const cells = blocks.reduce((a, b) => a + b[0] * b[1] * b[2], 0);
  const gm = btxt.match(/simpleGrading\s*\(\s*([-\d.eE+]+)\s+([-\d.eE+]+)\s+([-\d.eE+]+)\s*\)/);
  const grading = gm ? [+gm[1], +gm[2], +gm[3]] : null;
  return { mn, mx, verts, scale, blocks, cells, nVerts: verts.length, grading };
}

async function surfaceBounds() {
  await refreshSummary();
  const files = (S.summary.surfaces || []).filter((f) => !f.endsWith('.eMesh'));
  let mn = null, mx = null;
  for (const f of files) {
    try {
      const i = await api.get('surface/info', { case: S.case, path: 'constant/triSurface/' + f });
      const [a, b] = i.bounds;
      mn = mn ? mn.map((x, k) => Math.min(x, a[k])) : a.slice();
      mx = mx ? mx.map((x, k) => Math.max(x, b[k])) : b.slice();
    } catch { /* ignore */ }
  }
  return mn ? { mn, mx, files } : null;
}

function vstr(v) { return '(' + v.map((x) => +(+x).toPrecision(7)).join(' ') + ')'; }

/** snappy arka plan kutusu (blockMesh) geometri sınırlarından: dış akışta rüzgar tüneli, iç akışta %2 pay. */
function autoBackground(b, mode) {
  const L = b.mx.map((x, i) => x - b.mn[i]);
  const Lm = Math.max(...L);
  let mn, mx;
  if (mode === 'external') {
    mn = [b.mn[0] - 2 * Lm, b.mn[1] - 1.5 * Lm, b.mn[2] - 1.5 * Lm];
    mx = [b.mx[0] + 5 * Lm, b.mx[1] + 1.5 * Lm, b.mx[2] + 1.5 * Lm];
  } else {
    const f = mode === 'tight' ? 0.1 : 0.02;
    mn = b.mn.map((x, i) => x - f * Math.max(L[i], 1e-3 * Lm));
    mx = b.mx.map((x, i) => x + f * Math.max(L[i], 1e-3 * Lm));
  }
  const V = mx.reduce((a, x, i) => a * Math.max(x - mn[i], 1e-9), 1);
  const size = +Math.max(Lm / 20, Math.cbrt(V / 80000)).toPrecision(2);   // ~80k background cells max
  const cells = mx.map((x, i) => Math.max(1, Math.round((x - mn[i]) / size)));
  const patches = mode !== 'external'
    ? { xmin: ['walls', 'wall'], xmax: ['walls', 'wall'], ymin: ['walls', 'wall'], ymax: ['walls', 'wall'], zmin: ['walls', 'wall'], zmax: ['walls', 'wall'] }
    : { xmin: ['inlet', 'patch'], xmax: ['outlet', 'patch'], ymin: ['sides', 'patch'], ymax: ['sides', 'patch'], zmin: ['sides', 'patch'], zmax: ['sides', 'patch'] };
  return { mn, mx, cells, size, patches };
}

/** snappy sekmesi 3B: geometri yüzeyleri (yarı saydam), arka plan kutusu ve locationInMesh işareti */
async function snappyScene(files, binfo) {
  let added = false;
  for (const f of files) {
    const path = 'constant/triSurface/' + f;
    if (scene.v.ids('geometry').some((id) => id.startsWith(`surf:${path}:`))) continue;
    try { await loadSurface(path); added = true; } catch { /* ignore */ }
  }
  for (const id of scene.v.ids('geometry')) { scene.v.setVisible(id, true); scene.v.setOpacity(id, 0.55); }
  if (binfo) addBoxOutline('blockMesh', binfo.mn, binfo.mx, [0.98, 0.75, 0.2]);
  else if (!(S.summary.dicts || {})[BM]) { scene.v.remove('blockMesh'); refreshTree(); }
  if (added) scene.v.fitView();
}

async function runAndRefresh(steps, title) {
  const j = await runSteps(steps, title);
  const r = await waitJob(j.id);
  if (r.status === 'done') { await refreshMesh(); await loadBoundary({ field: null }); }
  return r;
}

// ---------------------------------------------------------------------------
// blockMesh
// ---------------------------------------------------------------------------
async function blockTab(root) {
  const d = await loadDict(BM, true);
  const info = d.exists ? blockInfo(d.data) : null;
  const st = { mn: info ? info.mn : [0, 0, 0], mx: info ? info.mx : [1, 1, 1], cells: info && info.blocks.length === 1 ? info.blocks[0] : [20, 20, 20],
    size: '', two: false, grading: info && info.blocks.length === 1 && info.grading && info.grading.some((g) => g !== 1) ? info.grading : null, patches: { xmin: ['inlet', 'patch'], xmax: ['outlet', 'patch'], ymin: ['lowerWall', 'wall'], ymax: ['upperWall', 'wall'],
      zmin: ['front', 'patch'], zmax: ['back', 'patch'] }, mode: 'external' };
  if (d.exists && Array.isArray(d.data.boundary)) {
    // try to restore face names for single-block boxes
    const faceKey = { '(0 4 7 3)': 'xmin', '(1 2 6 5)': 'xmax', '(0 1 5 4)': 'ymin', '(3 7 6 2)': 'ymax', '(0 3 2 1)': 'zmin', '(4 5 6 7)': 'zmax' };
    for (const b of d.data.boundary) {
      for (const m of String(b.faces || '').matchAll(/\([\d\s]+\)/g)) {
        const k = faceKey[m[0].replace(/\s+/g, ' ')];
        if (k) st.patches[k] = [b.__name__, b.type || 'patch'];
      }
    }
  }
  if (info) {
    root.appendChild(section('Mevcut blockMeshDict', {}, h('div.kv',
      h('span', 'Köşe / blok'), h('span', `${info.nVerts} / ${info.blocks.length}`),
      h('span', 'Sınırlar'), h('span', `${vstr(info.mn)} – ${vstr(info.mx)}`),
      h('span', 'Hücre (yaklaşık)'), h('span', info.cells.toLocaleString(mfLocale())),
      h('span', 'Ölçek'), h('span', String(info.scale))),
    h('div.btn-row', { style: { marginTop: '8px' } },
      btn('Önizle', () => { addBoxOutline('blockMesh', info.mn, info.mx); scene.v.fitView(); }, { small: true, icon: 'eye' }),
      btn('Dosyayı düzenle', () => navigate('files', { file: BM }), { small: true, icon: 'file' }),
      btn('blockMesh çalıştır', () => runAndRefresh([{ app: 'blockMesh' }], 'blockMesh'), { small: true, icon: 'play', primary: true }))));
    if (info.blocks.length > 1) root.appendChild(h('div.info-box', 'Bu sözlük çok bloklu; aşağıdaki kutu oluşturucu dosyanın üzerine tek bloklu bir kutu yazar. Çok bloklu düzenleme için "Dosyayı düzenle"yi kullanın.'));
  }
  const sizeInfo = h('div.muted');
  let touched = !!info;    // sözlük yokken varsayılan 0–1 kutusunu çizme (geometri sanılıyordu)
  if (!info) scene.v.remove('blockMesh');
  const updateInfo = (user = true) => {
    const L = st.mx.map((x, i) => x - st.mn[i]);
    const dx = L.map((l, i) => l / Math.max(1, st.cells[i]));
    const total = st.cells[0] * st.cells[1] * (st.two ? 1 : st.cells[2]);
    sizeInfo.textContent = `Hücre boyutu: ${dx.map((x) => fmt(x, 3)).join(' × ')} m · toplam ≈ ${total.toLocaleString(mfLocale())} hücre · en-boy oranı ${fmt(Math.max(...dx) / Math.max(1e-30, Math.min(...dx)), 3)}`;
    if (user) touched = true;
    if (touched) addBoxOutline('blockMesh', st.mn, st.mx);
  };
  const minIn = vecInput(st.mn, (v) => { st.mn = nums(v); updateInfo(); });
  const maxIn = vecInput(st.mx, (v) => { st.mx = nums(v); updateInfo(); });
  const cellIn = vecInput(st.cells, (v) => { st.cells = nums(v).map((x) => Math.max(1, Math.round(x))); updateInfo(); });
  const sizeIn = input('', (v) => {
    const s = Number(v);
    if (!(s > 0)) return;
    st.cells = st.mx.map((x, i) => Math.max(1, Math.round((x - st.mn[i]) / s)));
    cellIn.setValue(st.cells);
    updateInfo();
  }, { placeholder: 'ör. 0.05', cls: 'num' });
  const modeSel = select([['external', 'Dış akış (rüzgar tüneli: önde 2L, arkada 5L)'], ['tight', 'Sıkı (her yönde %10 pay)'], ['internal', 'İç akış (%2 pay)']], st.mode, (v) => { st.mode = v; });
  const fromGeo = btn('Geometriden hesapla', async () => {
    const b = await surfaceBounds();
    if (!b) { toast('Geometri yok', 'warn'); return; }
    const a = autoBackground(b, st.mode);
    st.mn = a.mn; st.mx = a.mx; st.cells = a.cells; st.patches = a.patches;
    minIn.setValue(st.mn); maxIn.setValue(st.mx); cellIn.setValue(st.cells);
    sizeIn.value = fmt(a.size, 3);
    drawPatches();
    updateInfo();
    scene.v.fitView();
    toast('Kutu geometriye göre ayarlandı (snappy için arka plan)', 'ok');
  }, { small: true, icon: 'wand' });
  const patchBox = h('div');
  const drawPatches = () => {
    clear(patchBox);
    const faces = [['xmin', 'x min (−X)'], ['xmax', 'x max (+X)'], ['ymin', 'y min (−Y)'], ['ymax', 'y max (+Y)'], ['zmin', 'z min (−Z)'], ['zmax', 'z max (+Z)']];
    for (const [k, lab] of faces) {
      const nameIn = input(st.patches[k][0], (v) => { st.patches[k][0] = v.trim() || k; });
      const typeSel = select(['patch', 'wall', 'symmetryPlane', 'empty', 'wedge', 'cyclic'], st.patches[k][1], (v) => { st.patches[k][1] = v; });
      patchBox.appendChild(row(lab, h('span.hstack.grow', nameIn, typeSel)));
    }
  };
  drawPatches();
  const grad = gradingCalc({
    getBox: () => ({ mn: st.mn, mx: st.mx, cells: st.cells }),
    onApply: (g, cells) => {
      st.grading = g;
      if (cells) { st.cells = cells; cellIn.setValue(cells); }
      updateInfo();
      gradInfo.textContent = 'simpleGrading (' + g.map((x) => (typeof x === 'string' ? x : fmt(x, 5))).join(' ') + ') — "Yaz" ile blockMeshDict’e yazılır';
      toast('Kademelendirme hazır; Yaz ile kaydedin', 'ok');
    },
  });
  const gradInfo = h('div.mono.faint', st.grading ? '' : 'Kademelendirme yok (düzgün hücreler)');
  const gsec = section('Duvar kademelendirmesi (ilk hücre → grading)', { open: false },
    h('div.muted', 'Duvara dik yönde ilk hücre kalınlığını verin; hücre büyüme oranı ve blockMesh simpleGrading hesaplanır. Δy₁ için aşağıdaki y+ tasarımcısını kullanın.'),
    grad, gradInfo);
  const bdes = blDesigner({});
  const bsec = section('y+ → ilk hücre (Δy₁) hesaplayıcı', { open: false }, bdes,
    h('div.btn-row.end', btn('Δy₁’i kademelendirmeye aktar', () => {
      const r = bdes.getResult();
      if (!r) return;
      grad.setFirst(r.t1);
      gsec.classList.add('open');
      toast(`Δy₁ = ${fmt(r.t1, 3)} m aktarıldı — duvar yönünü seçin`, 'ok');
    }, { small: true, icon: 'arrow' })));
  const sec = section('Kutu oluşturucu (tek blok)', {},
    h('div.form',
      row('Kutu modu', h('span.hstack.grow', modeSel, fromGeo)),
      row('Min köşe', minIn, null, { unit: 'm' }),
      row('Maks köşe', maxIn, null, { unit: 'm' }),
      row('Hücre sayısı (nx ny nz)', cellIn),
      row('…ya da hücre boyutu', sizeIn, 'Verilen boyuta göre hücre sayılarını hesaplar (snappy arka planı için kübik hücre önerilir).', { unit: 'm' }),
      row('2B (z\'de 1 hücre, ön/arka empty)', toggle(st.two, (v) => {
        st.two = v;
        if (v) { st.patches.zmin = ['frontAndBack', 'empty']; st.patches.zmax = ['frontAndBack', 'empty']; drawPatches(); }
        updateInfo();
      })),
      h('div.form-heading', 'Yüz yamaları (aynı ad = aynı yama)'),
      patchBox,
      sizeInfo),
    h('div.btn-row.end', { style: { marginTop: '8px' } },
      btn('Yaz', () => writeBlock(st), { small: true, icon: 'save' }),
      btn('Yaz + blockMesh', async () => { await writeBlock(st); await runAndRefresh([{ app: 'blockMesh' }], 'blockMesh'); }, { small: true, icon: 'play', primary: true })));
  root.appendChild(sec);
  root.appendChild(gsec);
  root.appendChild(bsec);
  updateInfo(false);
}

async function writeBlock(st) {
  const cells = st.cells.slice();
  if (st.two) cells[2] = 1;
  const patches = {};
  for (const [k, v] of Object.entries(st.patches)) patches[k] = v;
  await api.post('template/dict', { case: S.case, kind: 'blockMeshBox', params: { min: st.mn, max: st.mx, cells, patches, grading: st.grading || [1, 1, 1] } });
  invalidateDicts(BM);
  toast('blockMeshDict yazıldı', 'ok');
}

// ---------------------------------------------------------------------------
// snappyHexMesh
// ---------------------------------------------------------------------------
async function snappyTab(root) {
  const d = await loadDict(SN, true);
  if (!d.exists) {
    root.appendChild(snappyWizard());
    return;
  }
  const data = d.data;
  const bm = await loadDict(BM, true);
  const binfo = bm.exists ? blockInfo(bm.data) : null;
  const h0 = binfo && binfo.blocks.length ? Math.max(...[0, 1, 2].map((i) => (binfo.mx[i] - binfo.mn[i]) / binfo.blocks[0][i])) : null;
  const geo = data.geometry || {};
  const cmc = data.castellatedMeshControls || {};
  const geoNames = Object.entries(geo).map(([k, v]) => (v && v.name ? unq(v.name) : k.replace(/\.(stl|obj|vtk|vtp|gz)$/i, '')));
  const geoEntries = Object.entries(geo);
  const surfFiles = geoEntries.filter(([, v]) => ['triSurfaceMesh', 'distributedTriSurfaceMesh', undefined].includes(v && v.type))
    .map(([k, v]) => unq((v && v.file) || k)).filter((f) => (S.summary.surfaces || []).includes(f));

  // steps
  root.appendChild(section('Adımlar', {}, bindFields(SN, data, [
    { k: 'castellatedMesh', label: 'Castellated (hücre inceltme)', type: 'bool' },
    { k: 'snap', label: 'Snap (yüzeye yapıştırma)', type: 'bool' },
    { k: 'addLayers', label: 'Sınır tabakası ekleme', type: 'bool' },
  ]), runBar(binfo, cmc.locationInMesh)));
  root.appendChild(postMeshCard());

  // geometry
  const gsec = section(`Geometri (${geoEntries.length})`, {
    actions: [iconBtn('plus', 'İlkel ekle (kutu/küre/silindir)', (e) => addPrimitiveMenu(e.currentTarget, binfo)),
      iconBtn('eye', 'Kutuları göster', () => showPrimitives(geo))],
  });
  for (const [k, v] of geoEntries) {
    const typ = (v && v.type) || 'triSurfaceMesh';
    const isSurf = typ === 'triSurfaceMesh' || typ === 'distributedTriSurfaceMesh';
    const card = h('div.card', h('div.card-head', icon(isSurf ? 'cube' : typ.includes('phere') ? 'sphere' : typ.includes('ylinder') ? 'cylinder' : 'box', 15),
      h('span.card-title.mono', k), h('span.badge', typ),
      iconBtn('trash', 'Kaldır', async () => {
        if (!await confirmDialog(`'${k}' geometrisi ve ilgili inceltme girdileri kaldırılsın mı?`)) return;
        const nm = v && v.name ? unq(v.name) : k.replace(/\.(stl|obj|vtk|vtp|gz)$/i, '');
        const ops = [{ op: 'delete', path: ['geometry', k] }];
        if (getIn(data, ['castellatedMeshControls', 'refinementSurfaces', nm])) ops.push({ op: 'delete', path: ['castellatedMeshControls', 'refinementSurfaces', nm] });
        if (getIn(data, ['castellatedMeshControls', 'refinementRegions', nm])) ops.push({ op: 'delete', path: ['castellatedMeshControls', 'refinementRegions', nm] });
        await dictOps(SN, ops);
        navigate('mesh');
      })));
    const fields = [{ k: 'name', label: 'Ad (name)', type: 'text' }];
    if (typ === 'box' || typ === 'searchableBox') fields.push({ k: 'min', label: 'Min', type: 'vec' }, { k: 'max', label: 'Maks', type: 'vec' });
    else if (typ.includes('phere')) fields.push({ k: 'centre', label: 'Merkez', type: 'vec' }, { k: 'radius', label: 'Yarıçap', type: 'num' });
    else if (typ.includes('ylinder')) fields.push({ k: 'point1', label: 'Nokta 1', type: 'vec' }, { k: 'point2', label: 'Nokta 2', type: 'vec' }, { k: 'radius', label: 'Yarıçap', type: 'num' });
    else if (typ.includes('late')) fields.push({ k: 'origin', label: 'Köşe', type: 'vec' }, { k: 'span', label: 'Açıklık', type: 'vec' });
    else fields.push({ k: 'file', label: 'Dosya (boşsa anahtar)', type: 'str' });
    card.appendChild(bindFields(SN, data, fields, { base: ['geometry', k] }));
    gsec.body.appendChild(card);
  }
  const missing = (S.summary.surfaces || []).filter((f) => !f.endsWith('.eMesh') && !geo[f]);
  if (missing.length) {
    gsec.body.appendChild(h('div.info-box', `triSurface içinde kullanılmayan yüzeyler: ${missing.join(', ')} `,
      btn('Ekle', async () => {
        const ops = [];
        for (const f of missing) {
          const nm = f.replace(/\.(stl|obj|vtk|vtp|gz)$/i, '').replace(/\./g, '_');
          ops.push({ op: 'set', path: ['geometry', f], value: { type: 'triSurfaceMesh', name: nm } });
          ops.push({ op: 'set', path: ['castellatedMeshControls', 'refinementSurfaces', nm], value: { level: '(2 3)', patchInfo: { type: 'wall' } } });
        }
        await dictOps(SN, ops);
        navigate('mesh');
      }, { small: true, icon: 'plus' })));
  }
  root.appendChild(gsec);

  // refinement surfaces
  const rs = cmc.refinementSurfaces || {};
  const rsec = section('Yüzey inceltme (refinementSurfaces)', { badge: h('span.badge', Object.keys(rs).length + '') });
  if (h0) rsec.body.appendChild(levelTable(h0));
  const estRef = estimateBox();
  rsec.body.appendChild(estRef);
  estRef.update({ fromDict: true });
  for (const [name, v] of Object.entries(rs)) {
    const regs = (v && v.regions) || {};
    const c = h('div.card', h('div.card-head', h('span.card-title.mono', name),
      iconBtn('plus', 'Bölge (region) seviyesi ekle', async () => {
        const rn = await promptDialog('STL bölge (solid) adı', '');
        if (!rn) return;
        await setDict(SN, ['castellatedMeshControls', 'refinementSurfaces', name, 'regions', rn], { level: '(3 4)', patchInfo: { type: 'wall' } });
        navigate('mesh');
      }),
      iconBtn('trash', 'Kaldır', async () => { await setDict(SN, ['castellatedMeshControls', 'refinementSurfaces', name], null); navigate('mesh'); })),
    bindFields(SN, data, [
      { k: 'level', label: 'Seviye (min maks)', type: 'text', help: 'Yüzeyi kesen hücreler en az "min" seviyeye, resolveFeatureAngle\'dan keskin bölgeler "maks" seviyeye inceltilir. Her seviye hücre boyutunu yarıya böler.' },
      { k: 'type', path: ['patchInfo', 'type'], label: 'Yama tipi', type: 'sel', opts: ['wall', 'patch', 'symmetryPlane'] },
      { k: 'faceZone', label: 'faceZone (iç yüzey)', type: 'text', def: '' },
      { k: 'cellZone', label: 'cellZone', type: 'text', def: '' },
      { k: 'cellZoneInside', label: 'cellZoneInside', type: 'sel', opts: ['inside', 'outside', 'insidePoint'], when: (dd) => !!getIn(dd, ['castellatedMeshControls', 'refinementSurfaces', name, 'cellZone']) },
      { k: 'gapLevel', label: 'Dar boşluk seviyesi (gapLevel)', type: 'text', def: '' },
    ], { base: ['castellatedMeshControls', 'refinementSurfaces', name], onChange: () => estRef.update({ fromDict: true }) }));
    for (const rn of Object.keys(regs)) {
      c.appendChild(h('div.form-heading', 'bölge: ' + rn));
      c.appendChild(bindFields(SN, data, [
        { k: 'level', label: 'Seviye', type: 'text' },
        { k: 'type', path: ['patchInfo', 'type'], label: 'Yama tipi', type: 'sel', opts: ['wall', 'patch', 'symmetryPlane'] },
      ], { base: ['castellatedMeshControls', 'refinementSurfaces', name, 'regions', rn] }));
    }
    rsec.body.appendChild(c);
  }
  const notRefined = geoNames.filter((n, i) => !rs[n] && ['triSurfaceMesh', 'distributedTriSurfaceMesh', undefined].includes(geoEntries[i][1]?.type));
  for (const n of notRefined) {
    rsec.body.appendChild(h('div.hstack', h('span.muted.grow', `${n} için yüzey inceltme yok`),
      btn('Ekle', async () => { await setDict(SN, ['castellatedMeshControls', 'refinementSurfaces', n], { level: '(2 3)', patchInfo: { type: 'wall' } }); navigate('mesh'); }, { small: true })));
  }
  root.appendChild(rsec);

  // features
  const feats = Array.isArray(cmc.features) ? cmc.features : [];
  const fsec = section(`Kenar inceltme (features: ${feats.length})`, { open: false, actions: [iconBtn('plus', 'Ekle', async () => {
    const em = (S.summary.surfaces || []).filter((f) => f.endsWith('.eMesh'));
    const list = feats.concat(em.filter((e) => !feats.some((f) => unq(f.file) === e)).map((e) => ({ file: `"${e}"`, level: '3' })));
    if (list.length === feats.length) list.push({ file: '"geometry.eMesh"', level: '3' });
    await setDict(SN, ['castellatedMeshControls', 'features'], list);
    navigate('mesh');
  })] });
  feats.forEach((f, i) => {
    fsec.body.appendChild(h('div.hstack', { style: { marginBottom: '4px' } },
      input(unq(f.file || ''), async (v) => { feats[i].file = `"${v}"`; await setDict(SN, ['castellatedMeshControls', 'features'], feats); }),
      input(f.level || '', async (v) => { feats[i].level = v; await setDict(SN, ['castellatedMeshControls', 'features'], feats); }, { cls: 'num', placeholder: 'seviye' }),
      iconBtn('trash', 'Kaldır', async () => { feats.splice(i, 1); await setDict(SN, ['castellatedMeshControls', 'features'], feats); navigate('mesh'); })));
  });
  if (!feats.length) fsec.body.appendChild(h('div.muted', 'Kenar dosyası (.eMesh) yok. Geometri panelinde surfaceFeatureExtract çalıştırın.'));
  root.appendChild(fsec);

  // refinement regions
  const rr = cmc.refinementRegions || {};
  const rrsec = section(`Bölgesel inceltme (refinementRegions: ${Object.keys(rr).length})`, { open: false });
  for (const [name] of Object.entries(rr)) {
    rrsec.body.appendChild(h('div.card', h('div.card-head', h('span.card-title.mono', name),
      iconBtn('trash', 'Kaldır', async () => { await setDict(SN, ['castellatedMeshControls', 'refinementRegions', name], null); navigate('mesh'); })),
    bindFields(SN, data, [
      { k: 'mode', label: 'Mod', type: 'sel', opts: [['inside', 'içeride'], ['outside', 'dışarıda'], ['distance', 'mesafe']] },
      { k: 'levels', label: 'Seviyeler ((mesafe seviye) ...)', type: 'text', help: 'inside/outside: ((1E15 3)); distance: ((0.1 4) (0.5 3)) — mesafeler büyükten küçüğe değil, küçükten büyüğe.' },
    ], { base: ['castellatedMeshControls', 'refinementRegions', name] })));
  }
  for (const n of geoNames.filter((n) => !rr[n])) {
    rrsec.body.appendChild(h('div.hstack', h('span.muted.grow', n), btn('Bölge inceltme ekle', async () => {
      await setDict(SN, ['castellatedMeshControls', 'refinementRegions', n], { mode: 'inside', levels: '((1E15 3))' });
      navigate('mesh');
    }, { small: true })));
  }
  root.appendChild(rrsec);

  // location
  root.appendChild(locationSection(cmc.locationInMesh, surfFiles));

  // controls
  root.appendChild(section('Castellated ayarları', { open: false }, bindFields(SN, data, [
    { k: 'maxGlobalCells', label: 'Maks toplam hücre', type: 'num', help: 'İnceltme bu sayıya ulaşınca durur.' },
    { k: 'maxLocalCells', label: 'Maks işlemci başına hücre', type: 'num' },
    { k: 'minRefinementCells', label: 'Min inceltme hücresi', type: 'num' },
    { k: 'maxLoadUnbalance', label: 'Yük dengesizliği', type: 'num' },
    { k: 'nCellsBetweenLevels', label: 'Seviyeler arası hücre', type: 'num', help: 'Seviye geçişlerinin yumuşaklığı (1-4). Büyük değer daha yumuşak ama daha çok hücre.' },
    { k: 'resolveFeatureAngle', label: 'Özellik açısı', type: 'num', unit: '°', help: 'Normaller arası açı bunu aşarsa maks seviyeye inceltilir.' },
    { k: 'allowFreeStandingZoneFaces', label: 'Serbest zone yüzlerine izin', type: 'bool' },
    { k: 'planarAngle', label: 'Düzlemsel açı', type: 'num', unit: '°', def: '' },
  ], { base: ['castellatedMeshControls'], onChange: () => estRef.update({ fromDict: true }) })));
  root.appendChild(section('Snap ayarları', { open: false }, bindFields(SN, data, [
    { k: 'nSmoothPatch', label: 'Yama yumuşatma iterasyonu', type: 'num' },
    { k: 'tolerance', label: 'Tolerans', type: 'num', help: 'Noktanın yüzeye çekilme mesafesi (yerel kenar uzunluğu katı).' },
    { k: 'nSolveIter', label: 'Yer değiştirme çözüm iterasyonu', type: 'num' },
    { k: 'nRelaxIter', label: 'Gevşetme iterasyonu', type: 'num' },
    { k: 'nFeatureSnapIter', label: 'Kenar yakalama iterasyonu', type: 'num' },
    { k: 'implicitFeatureSnap', label: 'Örtük kenar yakalama', type: 'bool' },
    { k: 'explicitFeatureSnap', label: 'Açık kenar yakalama (.eMesh)', type: 'bool' },
    { k: 'multiRegionFeatureSnap', label: 'Çok bölgeli kenar yakalama', type: 'bool' },
  ], { base: ['snapControls'] })));
  root.appendChild(blSections(data));
  root.appendChild(layersSection(data));
  root.appendChild(section('Mesh kalitesi (meshQualityControls)', { open: false },
    getIn(data, ['meshQualityControls', '#include']) ? h('div.info-box', `Değerler ${getIn(data, ['meshQualityControls', '#include'])} dosyasından da okunuyor; buradaki girdiler onları geçersiz kılar.`) : null,
    bindFields(SN, data, [
      { k: 'maxNonOrtho', label: 'Maks ortogonalsizlik', type: 'num', unit: '°', def: '65' },
      { k: 'maxBoundarySkewness', label: 'Maks sınır çarpıklığı', type: 'num', def: '20' },
      { k: 'maxInternalSkewness', label: 'Maks iç çarpıklık', type: 'num', def: '4' },
      { k: 'maxConcave', label: 'Maks içbükeylik', type: 'num', unit: '°', def: '80' },
      { k: 'minVol', label: 'Min hacim', type: 'num', def: '1e-13' },
      { k: 'minTetQuality', label: 'Min tet kalitesi', type: 'num', def: '1e-15' },
      { k: 'minArea', label: 'Min alan', type: 'num', def: '-1' },
      { k: 'minTwist', label: 'Min burulma', type: 'num', def: '0.02' },
      { k: 'minDeterminant', label: 'Min determinant', type: 'num', def: '0.001' },
      { k: 'minFaceWeight', label: 'Min yüz ağırlığı', type: 'num', def: '0.05' },
      { k: 'minVolRatio', label: 'Min hacim oranı', type: 'num', def: '0.01' },
      { k: 'minTriangleTwist', label: 'Min üçgen burulması', type: 'num', def: '-1' },
      { k: 'nSmoothScale', label: 'nSmoothScale', type: 'num', def: '4' },
      { k: 'errorReduction', label: 'errorReduction', type: 'num', def: '0.75' },
      { k: 'maxNonOrtho', path: ['relaxed', 'maxNonOrtho'], label: 'Gevşetilmiş maks ortogonalsizlik', type: 'num', def: '75' },
    ], { base: ['meshQualityControls'] })));
  root.appendChild(section('Gelişmiş', { open: false }, bindFields(SN, data, [
    { k: 'mergeTolerance', label: 'Birleştirme toleransı', type: 'num' },
    { k: 'writeFlags', label: 'writeFlags', type: 'text' },
    { k: 'debug', label: 'debug', type: 'num', def: '0' },
  ]), h('div.btn-row', btn('Dosyayı düzenle', () => navigate('files', { file: SN }), { small: true, icon: 'file' }),
    btn('Yeniden oluştur…', async () => {
      if (!await confirmDialog('snappyHexMeshDict silinip sihirbazla yeniden oluşturulsun mu? (eski hali geçmişe yedeklenir)', { danger: true })) return;
      await api.post('file/delete', { case: S.case, path: SN });
      invalidateDicts(SN);
      navigate('mesh');
    }, { small: true, danger: true }))));
  showPrimitives(geo);
  snappyScene(surfFiles, binfo).catch(() => {});
}

/** locationInMesh: nokta girişi, akışkan bölgesi (iç/dış), otomatik bulma, 3B'de yüzeye tıklayarak yerleştirme
 *  ve noktanın nerede olduğunu söyleyen kontrol satırı. */
function locationSection(loc, files) {
  const st = { mode: null, last: null };
  const status = h('div.loc-status');
  const locIn = vecInput(loc, (v) => setLoc(v, false));
  const modeSel = select([['external', 'Geometrinin DIŞI (dış akış: gövde etrafı)'], ['internal', 'Geometrinin İÇİ (iç akış: boru / kanal içi)']], 'external', (v) => { st.mode = v; api.post('mesh/intent', { case: S.case, mode: v }).catch(() => {}); if (st.last) drawStatus(st.last); });
  async function setLoc(v, pulse) {
    await setDict(SN, ['castellatedMeshControls', 'locationInMesh'], v);
    locIn.setValue(v);
    marker('loc', nums(v), 'locationInMesh', 'var(--ok)', pulse);
    await check(v);
  }
  async function check(v) {
    if (!v || nums(v).length !== 3) { clear(status); status.append(h('div.warn-box', 'locationInMesh tanımlı değil.')); return; }
    try { st.last = await api.post('locate/check', { case: S.case, point: nums(v) }); } catch (e) { clear(status); status.append(h('div.error-box', e.message)); return; }
    if (st.mode === null) { st.mode = st.last.intent || (st.last.inside.length ? 'internal' : 'external'); modeSel.value = st.mode; }
    drawStatus(st.last);
  }
  const line = (kind, text) => h('div.loc-line', h('span.badge', { class: kind }, { ok: '✓', warn: '!', error: '✗', info: 'i' }[kind]), h('span', text));
  function drawStatus(r) {
    clear(status);
    const inside = r.inside.length > 0;
    const want = st.mode === 'internal';
    status.append(line(inside === want ? 'ok' : 'warn', inside
      ? `Nokta geometrinin İÇİNDE (${r.inside.join(', ')}): snappy yüzeyin içindeki hacmi tutar, dışını siler.`
      : 'Nokta geometrinin DIŞINDA: snappy gövdenin etrafındaki hacmi tutar, gövdenin içini siler.'));
    if (inside !== want) status.append(line('error', `Seçili akışkan bölgesiyle (${want ? 'iç' : 'dış'} akış) uyuşmuyor — "Otomatik bul" ya da "3B'de yüzeye tıkla" ile yeniden yerleştirin.`));
    if (r.inBox === false) status.append(line('error', `Arka plan kutusunun (${r.boxSource}) dışında: snappyHexMesh "not inside the mesh" hatası verir.`));
    else if (r.inBox === null) status.append(line('warn', 'blockMeshDict yok: arka plan kutusu tanımlı değil (blockMesh sekmesi ya da sihirbaz oluşturur).'));
    else status.append(line('ok', `Arka plan kutusunun (${r.boxSource}) içinde.`));
    if (r.dist != null) {
      const near = r.h0 && r.dist < 0.5 * r.h0;
      status.append(line(near ? 'warn' : 'info', `En yakın yüzeye ${fmt(r.dist, 3)} m${r.h0 ? ` (arka plan hücresi ${fmt(r.h0, 3)} m)` : ''}${near ? ' — çok yakın: inceltmeden sonra duvar hücresine düşebilir; biraz uzaklaştırın.' : ''}`));
    }
    if (r.onFace) status.append(line('warn', 'Nokta bir arka plan hücre yüzüne denk geliyor; snappy bunu reddedebilir. Değeri biraz değiştirin.'));
    const open = Object.entries(r.closed || {}).filter(([, c]) => !c).map(([f]) => f);
    if (open.length) status.append(line('warn', `${open.join(', ')} kapalı değil: içi/dışı ayrımı güvenilmez (CAD panelinden ya da Geometri panelindeki onarım araçlarıyla kapatın).`));
  }
  const auto = async () => {
    const r = await api.post('locate', { case: S.case, mode: st.mode || 'external' });
    await setLoc(vstr(r.location), true);
    toast(`locationInMesh = ${vstr(r.location)}`, 'ok');
  };
  const pick = async () => {
    await snappyScene(files, null);
    const mode = st.mode || 'external';
    const hit = await pickPoint('location', mode === 'internal'
      ? 'Geometrinin bir yüzeyine tıklayın: nokta, tıkladığınız duvarın arkasındaki iç hacmin ortasına konur (Esc: iptal)'
      : 'Geometrinin bir yüzeyine tıklayın: nokta, yüzeyle arka plan kutusu arasındaki akışkan bölgesine konur (Esc: iptal)');
    if (!hit) return;
    const cam = scene.v.getCamera();
    const dir = cam.projection === 'perspective' ? hit.point.map((x, i) => x - cam.position[i]) : cam.target.map((x, i) => x - cam.position[i]);
    const r = await api.post('locate', { case: S.case, mode, pick: { point: hit.point, dir } });
    await setLoc(vstr(r.location), true);
    toast(`locationInMesh = ${vstr(r.location)} (${mode === 'internal' ? 'iç hacim' : 'dış bölge'})`, 'ok');
  };
  const sec = section('locationInMesh (tutulacak bölge)', {},
    h('div.form',
      h('div.row', { dataset: { focus: 'snappy:locationInMesh' } }, h('span.row-label', 'Nokta (x y z)'), h('span.row-ctl', locIn)),
      row('Akışkan bölgesi', modeSel, 'snappyHexMesh bu noktanın bulunduğu bölgeyi tutar, geri kalanını siler.')),
    status,
    h('div.btn-row',
      btn('Otomatik bul', auto, { small: true, icon: 'wand', title: 'Seçili akışkan bölgesinde duvarlardan en uzak noktayı bulur' }),
      btn('3B\'de yüzeye tıkla', pick, { small: true, icon: 'target', primary: true, title: 'Geometride bir yüzeye tıklayın; nokta otomatik olarak doğru tarafa yerleştirilir' }),
      btn('Göster', async () => {
        const p = [...locIn.querySelectorAll('input')].map((e) => Number(e.value));
        if (p.length !== 3 || p.some((x) => !isFinite(x))) return;
        await snappyScene(files, null);
        marker('loc', p, 'locationInMesh', 'var(--ok)', true);
        if (scene.v.setRotationCenter) scene.v.setRotationCenter(p);
      }, { small: true, icon: 'eye' })));
  if (loc) { marker('loc', nums(loc), 'locationInMesh', 'var(--ok)'); check(loc); } else check(null);
  return sec;
}

function runBar(binfo, loc) {
  const st = { features: true, parallel: false, np: Math.min(S.env.settings.default_np || 4, 4) };
  const est = estimateBox();
  est.update({ fromDict: true });
  return h('div.stack', { style: { marginTop: '8px' } },
    intentChip(loc),
    est,
    h('div.hstack',
      h('span.muted', 'surfaceFeatureExtract'), toggle(st.features, (v) => { st.features = v; }),
      h('span.muted', 'Paralel'), toggle(st.parallel, (v) => { st.parallel = v; }),
      input(String(st.np), (v) => { st.np = parseInt(v, 10) || 2; }, { type: 'number', cls: 'num', placeholder: 'np' })),
    h('div.faint', 'Paralel yalnızca ~500 bin+ hücrede kazandırır; küçük meshlerde seri daha hızlı.'),
    h('div.btn-row',
      btn('Mesh oluştur', async () => {
        const steps = [];
        if (st.features && S.summary.dicts['system/surfaceFeatureExtractDict']) steps.push({ app: 'surfaceFeatureExtract' });
        steps.push({ app: 'blockMesh' });
        if (st.parallel && st.np > 1) {
          steps.push({ app: 'decomposePar', args: ['-force', '-copyZero'], np: st.np });
          steps.push({ app: 'snappyHexMesh', args: ['-overwrite'], parallel: true, np: st.np });
          steps.push({ app: 'reconstructParMesh', args: ['-constant'] });
        } else {
          steps.push({ app: 'snappyHexMesh', args: ['-overwrite'] });
        }
        steps.push({ app: 'checkMesh', args: ['-writeSets', 'vtk'], allowFail: true });
        const r = await runAndRefresh(steps, 'snappyHexMesh mesh');
        if (r.status === 'done') toast('Mesh hazır. Kalite sekmesine bakın.', 'ok');
      }, { primary: true, icon: 'play', small: true }),
      btn('Yalnızca castellated (hızlı önizleme)', async () => {
        await runAndRefresh([{ app: 'blockMesh' }, { app: 'snappyHexMesh', args: ['-overwrite', '-dry-run'], allowFail: true },
        ], 'snappy dry-run');
      }, { small: true, title: 'snappyHexMesh -dry-run: ayarları ve geometriyi kontrol eder' }),
      binfo ? null : h('span.warn-box', 'blockMeshDict yok — arka plan mesh için blockMesh sekmesini kullanın.')));
}

function levelTable(h0) {
  const t = h('table.tbl', h('tr', h('th', 'Seviye'), h('th', 'Hücre boyutu'), h('th', 'Seviye'), h('th', 'Hücre boyutu')));
  for (let L = 0; L <= 8; L += 2) {
    t.appendChild(h('tr', h('td', String(L)), h('td.num', fmt(h0 / 2 ** L, 3) + ' m'), h('td', String(L + 1)), h('td.num', fmt(h0 / 2 ** (L + 1), 3) + ' m')));
  }
  return h('div', { style: { marginBottom: '8px' } }, h('div.faint', `Arka plan hücresi h₀ ≈ ${fmt(h0, 3)} m`), t);
}

function addPrimitiveMenu(anchor, binfo) {
  const c = binfo ? binfo.mn.map((x, i) => (x + binfo.mx[i]) / 2) : [0, 0, 0];
  const s = binfo ? Math.max(...binfo.mx.map((x, i) => x - binfo.mn[i])) / 8 : 0.1;
  const add = async (name, v, levels = '((1E15 3))') => {
    await dictOps(SN, [{ op: 'set', path: ['geometry', name], value: v },
      { op: 'set', path: ['castellatedMeshControls', 'refinementRegions', name], value: { mode: 'inside', levels } }]);
    navigate('mesh');
  };
  menu(anchor, [
    { label: 'Kutu (searchableBox)', icon: 'box', onClick: () => add('refBox', { type: 'box', min: vstr(c.map((x) => x - s)), max: vstr(c.map((x) => x + s)) }) },
    { label: 'Küre (searchableSphere)', icon: 'sphere', onClick: () => add('refSphere', { type: 'sphere', centre: vstr(c), radius: String(+s.toPrecision(4)) }) },
    { label: 'Silindir (searchableCylinder)', icon: 'cylinder', onClick: () => add('refCylinder', { type: 'cylinder', point1: vstr([c[0] - s, c[1], c[2]]), point2: vstr([c[0] + s, c[1], c[2]]), radius: String(+(s / 2).toPrecision(4)) }) },
  ]);
}

function showPrimitives(geo) {
  scene.v.clear('helpers');
  for (const [k, v] of Object.entries(geo || {})) {
    if (v && (v.type === 'box' || v.type === 'searchableBox') && v.min && v.max) addBoxOutline('geo:' + k, nums(v.min), nums(v.max), [0.3, 0.85, 0.95]);
  }
}

function layersSection(data) {
  const base = ['addLayersControls'];
  const layers = getIn(data, ['addLayersControls', 'layers'], {}) || {};
  const sec = section('Sınır tabakaları (addLayersControls)', { open: false, cls: '' });
  sec.dataset.focus = 'snappy:layers';
  const rel = String(getIn(data, ['addLayersControls', 'relativeSizes'], 'true'));
  sec.body.appendChild(bindFields(SN, data, [
    { k: 'relativeSizes', label: 'Göreli boyutlar', type: 'bool', help: 'true: kalınlıklar yerel hücre boyutuna oranla; false: metre cinsinden mutlak.' },
    { k: 'expansionRatio', label: 'Genişleme oranı', type: 'num' },
    { k: 'finalLayerThickness', label: 'Son katman kalınlığı', type: 'num', help: 'En dıştaki katman (göreli veya mutlak). firstLayerThickness ile birlikte kullanmayın.' },
    { k: 'firstLayerThickness', label: 'İlk katman kalınlığı', type: 'num', def: '', help: 'y+ hedefi için mutlak boyutla (relativeSizes false) kullanın.' },
    { k: 'thickness', label: 'Toplam kalınlık', type: 'num', def: '' },
    { k: 'minThickness', label: 'Min kalınlık', type: 'num' },
    { k: 'nGrow', label: 'nGrow', type: 'num' },
    { k: 'featureAngle', label: 'Özellik açısı', type: 'num', unit: '°', help: 'Bu açıdan keskin köşelerde katman durdurulur. Kapsama düşükse 120-180 deneyin.' },
    { k: 'slipFeatureAngle', label: 'Kayma açısı', type: 'num', unit: '°' },
    { k: 'nRelaxIter', label: 'Gevşetme iterasyonu', type: 'num' },
    { k: 'nSmoothSurfaceNormals', label: 'Yüzey normali yumuşatma', type: 'num' },
    { k: 'nSmoothNormals', label: 'İç normal yumuşatma', type: 'num' },
    { k: 'nSmoothThickness', label: 'Kalınlık yumuşatma', type: 'num' },
    { k: 'maxFaceThicknessRatio', label: 'Maks yüz/kalınlık oranı', type: 'num' },
    { k: 'maxThicknessToMedialRatio', label: 'Maks kalınlık/medial oran', type: 'num' },
    { k: 'minMedialAxisAngle', label: 'Min medial açı', type: 'num', unit: '°' },
    { k: 'nBufferCellsNoExtrude', label: 'Tampon hücre', type: 'num' },
    { k: 'nLayerIter', label: 'Katman iterasyonu', type: 'num' },
    { k: 'nRelaxedIter', label: 'Gevşetilmiş iterasyon', type: 'num', def: '20' },
  ], { base }));
  sec.body.appendChild(h('div.form-heading', 'Yama başına katman sayısı'));
  for (const [k] of Object.entries(layers)) {
    sec.body.appendChild(h('div.hstack', { style: { marginBottom: '3px' } }, h('span.mono.grow', k),
      input(getIn(layers, [k, 'nSurfaceLayers'], ''), (v) => setDict(SN, ['addLayersControls', 'layers', k, 'nSurfaceLayers'], v), { cls: 'num', placeholder: 'katman' }),
      iconBtn('trash', 'Kaldır', async () => { await setDict(SN, ['addLayersControls', 'layers', k], null); navigate('mesh'); })));
  }
  const rs = Object.keys(getIn(data, ['castellatedMeshControls', 'refinementSurfaces'], {}) || {});
  const cand = rs.filter((n) => !layers[n] && !layers[`"${n}.*"`]);
  if (cand.length) {
    sec.body.appendChild(h('div.btn-row', cand.map((n) => btn(`+ ${n}`, async () => {
      await setDict(SN, ['addLayersControls', 'layers', `"${n}.*"`], { nSurfaceLayers: '5' });
      navigate('mesh');
    }, { small: true }))));
  }
  void rel;
  return sec;
}

function blSections(data) {
  const wrap = h('div.stack');
  let des = null;
  const dsec = section('Sınır tabakası / y+ tasarımcısı', { open: layersFocus, cls: 'bl-sec' });
  dsec.dataset.focus = 'snappy:layers';
  des = blDesigner({ snappy: data, onApplied: () => navigate('mesh', 'snappy:layers') });
  dsec.body.appendChild(des);
  const wsec = section('Mevcut mesh: duvar ilk hücreleri ve y+', { open: layersFocus });
  wsec.body.appendChild(h('div.muted', 'Mesh’teki gerçek ilk hücre kalınlıkları, tahmini y+ ve çözümden ölçülen y+. Ölçülen y+ hedeften farklıysa önerilen Δy₁ tasarımcıya aktarılabilir.'));
  wsec.body.appendChild(wallAnalysis({ auto: layersFocus, onPick: (t1) => { des.setFirstLayer(t1); dsec.classList.add('open'); dsec.scrollIntoView({ behavior: 'smooth' }); } }));
  wrap.append(dsec, wsec);
  if (layersFocus) setTimeout(() => dsec.scrollIntoView({ behavior: 'smooth' }), 200);
  layersFocus = false;
  return wrap;
}

const IO_RE = /inlet|outlet|inflow|outflow|giris|cikis|farfield|atmosphere/i;
// far-field faces of a CAD flow domain (Akış alanı: tünel − gövde): not walls, no layers, background resolution
const FAR_RE = /^(sides?|top|bottom|farfield|freestream|symmetry)$/i;

function snappyWizard() {
  const hasBM = !!(S.summary.dicts && S.summary.dicts[BM]);
  const st = { level: '(2 3)', feature: '3', layers: '3', mode: 'external', box: true, bg: !hasBM, U: '', L: '', yp: '', force: false };
  const files = (S.summary.surfaces || []).filter((f) => !f.endsWith('.eMesh'));
  snappyScene(files, null).catch(() => {});
  const regionInfo = h('div');
  const openBox = h('div');
  const est = estimateBox();
  const ypBox = h('div.faint');
  let infosCache = null;
  const getInfos = async () => {
    if (infosCache) return infosCache;
    const out = [];
    for (const f of files) {
      let i = null;
      try { i = await api.get('surface/info', { case: S.case, path: 'constant/triSurface/' + f }); } catch { i = null; }
      out.push([f, i]);
    }
    infosCache = out;
    return out;
  };
  const boundsOf = (infos) => {
    let b = null;
    for (const [, i] of infos) if (i) b = b ? [b[0].map((x, k) => Math.min(x, i.bounds[0][k])), b[1].map((x, k) => Math.max(x, i.bounds[1][k]))] : i.bounds;
    return b;
  };
  /** arka plan kutusu: yeni oluşturulacaksa autoBackground, varsa blockMeshDict */
  const bgFor = async (bounds) => {
    if (!hasBM && st.bg && bounds) { const a = autoBackground({ mn: bounds[0], mx: bounds[1] }, st.mode); return { mn: a.mn, mx: a.mx, cells: a.cells, h0: a.size }; }
    if (hasBM) {
      try {
        const bi = blockInfo((await loadDict(BM, true)).data);
        if (bi && bi.blocks.length) return { mn: bi.mn, mx: bi.mx, cells: bi.blocks[0], h0: Math.max(...[0, 1, 2].map((i) => (bi.mx[i] - bi.mn[i]) / bi.blocks[0][i])) };
      } catch { /* ignore */ }
    }
    return null;
  };
  /** iz bölgesi inceltme kutusu: seviye = yüzey min seviyesi − 1 (ilk mesh hızlı kalsın; tahmin kutusu artışı gösterir) */
  const wakeFor = (bounds) => {
    const lv = nums(st.level);
    const L = Math.max(...bounds[1].map((x, i) => x - bounds[0][i]));
    const mn = [bounds[0][0] - 0.3 * L, bounds[0][1] - 0.3 * L, bounds[0][2] - 0.3 * L];
    const mx = [bounds[1][0] + 2 * L, bounds[1][1] + 0.3 * L, bounds[1][2] + 0.3 * L];
    return { mn, mx, level: Math.max(1, (lv[0] || 1) - 1) };
  };
  /** hedef y+ ve hız verildiyse mutlak ilk katman kalınlığı + katman sayısı (son katman yerel hücre boyutuna yaklaşsın) */
  const ypPlan = async () => {
    const yp = +st.yp, U = +st.U;
    if (!(yp > 0) || !(U > 0)) return null;
    const b = boundsOf(await getInfos());
    if (!b) return null;
    const span = b[1].map((x, i) => x - b[0][i]);
    const L = +st.L > 0 ? +st.L : (st.mode === 'internal' ? Math.min(...span.filter((x) => x > 1e-9)) : Math.max(...span));
    const w = wallUnits({ U, L, nu: 1.5e-5, flow: st.mode === 'internal' ? 'internal' : 'external' });
    const t1 = heightForYplus(yp, w);
    const bg = await bgFor(b);
    const lv = nums(st.level);
    const hcell = bg ? bg.h0 / 2 ** (lv[0] || 0) : null;
    const r = 1.2;
    const N = hcell ? Math.min(12, countForTransition(t1, r, 0.4 * hcell)) : Math.max(1, +st.layers || 3);   // son katman ≈ 0.4·hücre: snappy'nin güvenle çıkarabildiği değer
    return { t1, N, r, L, hcell, yp, U, tooBig: hcell ? t1 > 0.8 * hcell : false };
  };
  const refresh = async () => {
    const b = boundsOf(await getInfos());
    if (!b) return;
    const lv = nums(st.level);
    const bg = await bgFor(b);
    const plan = await ypPlan();
    const regions = st.box && st.mode === 'external' ? [wakeFor(b)] : [];
    est.update({ files, level: [lv[0] || 0, lv[1] ?? lv[0] ?? 0], feature: +st.feature || 0, nBetween: 3, layers: plan ? plan.N : (+st.layers || 0), mode: st.mode,
      bg: bg ? { mn: bg.mn, mx: bg.mx, cells: bg.cells } : undefined, regions });
    clear(ypBox);
    if (plan) {
      ypBox.append(h('div', `Hedef y+ ≈ ${plan.yp} (U = ${plan.U} m/s, L = ${fmt(plan.L, 3)} m, ν = 1.5e-5): ilk katman Δy₁ = ${fmt(plan.t1, 3)} m, ${plan.N} katman, büyüme oranı ${plan.r}`
        + (plan.hcell ? ` (duvar hücresi ${fmt(plan.hcell, 3)} m; son katman ≈ 0.4 hücre)` : '') + '. Mutlak boyutlar (relativeSizes false) yazılır.'));
      if (plan.tooBig) ypBox.append(h('div.warn-box', 'İlk katman duvar hücresinden büyük: yüzey seviyesini artırın ya da hedef y+ değerini yükseltin; aksi halde katman çöker.'));
    }
  };
  // çok bölgeli STL'lerin bölge adlarını göster (CAD'de verilen adlar = yama adları) + kapalılık / normal yönü kontrolü
  (async () => {
    const rows = [];
    const infos = await getInfos();
    for (const [f, i] of infos) if (i && (i.regions || []).length > 1) rows.push(`${f}: ${i.regions.map((r) => r.name).join(', ')}`);
    if (rows.length) regionInfo.append(h('div.info-box', h('b', 'Yamalar (STL bölgeleri, adlarıyla): '), rows.join(' · '),
      h('div.faint', 'inlet/outlet adlı olanlar "patch", diğerleri "wall" olur. Adları CAD panelindeki Sınırlar bölümünden değiştirebilirsiniz.')));
    const open = infos.filter(([, i]) => i && !i.closed).map(([f]) => f);
    const inv = infos.filter(([, i]) => i && i.inverted).map(([f]) => f);
    if (open.length) {
      openBox.append(h('div.error-box', h('b', 'Kapalı olmayan yüzey: '), open.join(', ') + '. İçi/dışı ayrımı güvenilmez; snappyHexMesh sızıntı yapıp tüm kutuyu meshleyebilir.',
        h('div.btn-row', btn('Onar (Geometri paneli)', () => navigate('geometry'), { small: true, icon: 'wand' }),
          h('span.muted', 'Yine de devam et'), toggle(st.force, (v) => { st.force = v; }))));
    }
    if (inv.length) openBox.append(h('div.warn-box', h('b', 'Normaller içe bakıyor: '), inv.join(', ') + ' (negatif hacim). Yüzey ters çevrilmiş görünüyor; Geometri panelinde normalleri çevirmeniz önerilir.'));
    // kapalı ve inlet + outlet yüzeyli STL = akışkan hacminin kendisi (ör. CAD "Akış alanı": tünel − gövde) → içi tutulur
    const domains = infos.filter(([, i]) => i && i.closed && ['inlet', 'outlet'].every((n) => (i.regions || []).some((r) => r.name === n))).map(([f]) => f);
    if (domains.length && st.mode !== 'internal') {
      st.mode = 'internal';
      modeSel.value = 'internal';
      regionInfo.append(h('div.info-box', `${domains.join(', ')} kapalı bir akış alanı (inlet/outlet yüzeyleri var): akışkan geometrinin İÇİNDE, bu yüzden "İç akış" seçildi. `
        + 'Uzak alan yüzleri (sides/symmetry, inlet, outlet) arka plan çözünürlüğünde kalır; gövde yüzeyleri inceltilir ve katman alır.'));
    }
    refresh();
  })();
  const chg = (k) => (v) => { st[k] = v; refresh(); };
  const modeSel = select([['external', 'Dış akış — gövdenin etrafı tutulur'], ['internal', 'İç akış — geometrinin içi tutulur (boru, kanal, CAD akış alanı)']], st.mode, chg('mode'));
  const sec = section('snappyHexMeshDict sihirbazı', {},
    files.length ? h('div.info-box', `Geometri: ${files.join(', ')}`) : h('div.warn-box', 'constant/triSurface içinde geometri yok. Önce Geometri panelinden STL yükleyin ya da CAD panelinde çizin.'),
    regionInfo,
    openBox,
    h('div.form',
      row('Akış tipi (tutulacak bölge)', modeSel,
        'locationInMesh bu seçime göre otomatik konur; sonra snappyHexMesh sekmesinde 3B görünümde yüzeye tıklayarak değiştirebilirsiniz.'),
      row('Yüzey seviyesi (min maks)', input(st.level, chg('level'))),
      row('Kenar seviyesi', input(st.feature, chg('feature'), { cls: 'num' })),
      row('Sınır tabakası sayısı (0 = yok)', input(st.layers, chg('layers'), { cls: 'num' }), 'Hedef y+ girilirse katman sayısı otomatik hesaplanır.'),
      row('Hedef y+ (boş = göreli katman)', select([['', 'Kapalı (göreli katman kalınlığı)'], ['1', 'y+ ≈ 1 (duvarı çöz)'], ['30', 'y+ ≈ 30 (duvar fonksiyonu)'], ['100', 'y+ ≈ 100']], st.yp, chg('yp')),
        'Seçilirse ilk katman kalınlığı akış hızından düz levha/kanal korelasyonuyla hesaplanıp mutlak boyutla yazılır (firstLayerThickness).'),
      row('Akış hızı (hedef y+ için)', input(st.U, chg('U'), { cls: 'num', placeholder: 'm/s' })),
      row('Referans uzunluk', input(st.L, chg('L'), { cls: 'num', placeholder: 'boş = geometriden' }), 'Dış akışta gövde boyu, iç akışta kanal çapı (en küçük boyut) alınır.'),
      row('İz bölgesi inceltme kutusu (dış akış)', toggle(st.box, chg('box')), 'Gövdenin arkasında (2 boy) yüzey min seviyesinin bir altıyla inceltilir. Daha ince iz için kutuyu snappyHexMesh sekmesindeki bölge inceltmesinden yükseltin.'),
      hasBM ? null : row('Arka plan kutusunu (blockMesh) da oluştur', toggle(st.bg, chg('bg')),
        'blockMeshDict yok. Açıkken geometriyi saran kutu otomatik yazılır (dış akışta rüzgar tüneli, iç akışta %2 pay).')),
    est, ypBox,
    h('div.btn-row.end', btn('Oluştur', async () => {
      if (!files.length) { toast('Geometri yok', 'warn'); return; }
      const infos = await getInfos();
      const openFiles = infos.filter(([, i]) => i && !i.closed).map(([f]) => f);
      if (openFiles.length && !st.force) { toast(`${openFiles.join(', ')} kapalı değil: onarın ya da "Yine de devam et"i açın`, 'error', 8000); openBox.scrollIntoView({ behavior: 'smooth' }); return; }
      const geometry = [];
      const refinementSurfaces = {};
      const features = [];
      const layers = {};
      const regions = {};
      const bounds = boundsOf(infos);
      const plan = await ypPlan();
      // arka plan kutusu (yoksa oluştur); yama adları CAD bölge adlarıyla çakışmasın
      let bgPatches = [];
      if (!hasBM && st.bg && bounds) {
        const a = autoBackground({ mn: bounds[0], mx: bounds[1] }, st.mode);
        if (st.mode !== 'external') for (const k of Object.keys(a.patches)) a.patches[k] = ['background', 'wall'];   // snappy hepsini siler
        await api.post('template/dict', { case: S.case, kind: 'blockMeshBox', params: { min: a.mn, max: a.mx, cells: a.cells, patches: a.patches, grading: [1, 1, 1] } });
        invalidateDicts(BM);
        bgPatches = [...new Set(Object.values(a.patches).map((p) => p[0]))];
      } else if (hasBM) {
        try { bgPatches = ((await loadDict(BM, true)).data.boundary || []).map((b) => b.__name__).filter(Boolean); } catch { bgPatches = []; }
      }
      // aynı bölge adı birden çok dosyada (ya da arka plan kutusunda) varsa snappy'nin varsayılan "<geometri>_<bölge>" adı kalır
      const regCount = {};
      for (const [, i] of infos) for (const r of ((i && i.regions) || [])) regCount[r.name] = (regCount[r.name] || 0) + 1;
      for (const p of bgPatches) regCount[p] = (regCount[p] || 0) + 1;
      const nL = plan ? plan.N : (+st.layers > 0 ? st.layers : null);
      for (const [f, i] of infos) {
        const nm = f.replace(/\.(stl|obj|vtk|vtp|gz)$/gi, '').replace(/\./g, '_');
        const g = { file: f, type: 'triSurfaceMesh', name: nm };
        refinementSurfaces[nm] = { level: st.level, patchInfo: { type: 'wall' } };
        // düzgün (keskin kenarsız) yüzeyde boş .eMesh üretilir ve OpenFOAM uyarısı verir: kenar girdisi yalnızca keskin kenar varsa eklenir
        if (!i || (i.featureEdgeLength || 0) > 0) features.push({ file: `"${f.replace(/\.(stl|obj|vtk|vtp)(\.gz)?$/i, '')}.eMesh"`, level: st.feature });
        const regs = ((i && i.regions) || []).map((r) => r.name);
        if (regs.length > 1) {
          // çok bölgeli STL (ör. CAD panelinden): her bölge kendi adıyla yama olur (model_inlet değil, inlet)
          const rename = {};
          const rs = {};
          const domain = regs.some((r) => FAR_RE.test(r));   // CAD flow domain (tunnel − body): far-field faces stay coarse
          for (const r of regs) {
            const patch = regCount[r] > 1 ? `${nm}_${r}` : r;
            if (patch === r) rename[r] = { name: r };
            if (FAR_RE.test(r)) rs[r] = { level: '(0 0)', patchInfo: { type: /^symmetry$/i.test(r) ? 'symmetry' : 'patch' } };
            else if (IO_RE.test(r)) rs[r] = { level: domain ? '(0 0)' : st.level, patchInfo: { type: 'patch' } };
            else if (nL) layers[patch] = { nSurfaceLayers: nL };
          }
          if (Object.keys(rename).length) g.regions = rename;
          if (Object.keys(rs).length) refinementSurfaces[nm].regions = rs;
        } else if (nL) {
          layers[`"${nm}.*"`] = { nSurfaceLayers: nL };
        }
        geometry.push(g);
      }
      if (st.box && bounds && st.mode === 'external') {
        const wk = wakeFor(bounds);
        geometry.push({ name: 'wakeBox', type: 'box', min: vstr(wk.mn), max: vstr(wk.mx) });
        regions.wakeBox = { mode: 'inside', levels: `((1E15 ${wk.level}))` };
      }
      let location = null;
      let chk = null;
      try { const r = await api.post('locate', { case: S.case, mode: st.mode, files }); location = r.location; chk = r.check; } catch (e) { toast('locationInMesh bulunamadı: ' + e.message + ' — snappyHexMesh sekmesinde 3B görünümde yüzeye tıklayarak seçin', 'warn', 9000); }
      const layerParams = plan ? { relativeSizes: 'false', firstLayerThickness: +plan.t1.toPrecision(4), expansionRatio: plan.r,
        finalLayerThickness: null, thickness: null, minThickness: +(0.1 * plan.t1).toPrecision(3) } : undefined;
      await api.post('template/dict', { case: S.case, kind: 'snappy', params: { geometry, refinementSurfaces, location: location || [0, 0, 0], features, regions, layers, addLayers: +nL > 0, layerParams } });
      await api.post('template/dict', { case: S.case, kind: 'surfaceFeatureExtract', params: { files, angle: 150 } });
      await api.post('mesh/intent', { case: S.case, mode: st.mode }).catch(() => {});
      invalidateDicts(SN);
      await refreshSummary();
      const where = chk ? (chk.inside.length ? 'geometrinin içinde (iç akış)' : 'geometrinin dışında (dış akış)') : '';
      toast(`snappyHexMeshDict oluşturuldu${!hasBM && st.bg ? ' (+ arka plan blockMeshDict)' : ''}. locationInMesh = ${location ? vstr(location) : '—'} ${where}`, location ? 'ok' : 'warn', 8000);
      navigate('mesh', 'snappy:locationInMesh');
    }, { primary: true, icon: 'wand' })));
  return sec;
}

// ---------------------------------------------------------------------------
// import
// ---------------------------------------------------------------------------
async function importTab(root) {
  const cat = S.catalog.MESH_IMPORTERS.filter((m) => S.env.apps.includes(m.app));
  const st = { file: null, app: null, scale: '', extra: '' };
  const fileInp = h('input', { type: 'file', style: { display: 'none' } });
  const info = h('div.muted', 'Desteklenen: ' + [...new Set(cat.flatMap((m) => m.ext))].join(' '));
  const appSel = h('div');
  const drop = h('div.drop', icon('upload', 22), h('div', h('b', 'Mesh dosyası seçin / sürükleyin')), info, fileInp);
  drop.addEventListener('click', () => fileInp.click());
  drop.addEventListener('dragover', (e) => { e.preventDefault(); drop.classList.add('over'); });
  drop.addEventListener('dragleave', () => drop.classList.remove('over'));
  drop.addEventListener('drop', (e) => { e.preventDefault(); drop.classList.remove('over'); choose(e.dataTransfer.files[0]); });
  fileInp.addEventListener('change', () => choose(fileInp.files[0]));
  const prog = h('div.progress', { style: { display: 'none' } }, h('div', { style: { width: '0%' } }));
  function choose(f) {
    if (!f) return;
    st.file = f;
    const ext = '.' + f.name.split('.').pop().toLowerCase();
    const opts = cat.filter((m) => m.ext.includes(ext));
    st.app = (opts[0] || cat[0]).app;
    clear(appSel);
    appSel.appendChild(h('div.form',
      row('Dosya', h('span.mono', `${f.name} (${(f.size / 1048576).toFixed(1)} MB)`)),
      row('Dönüştürücü', select((opts.length ? opts : cat).map((m) => [m.app, `${m.app} — ${m.label}`]), st.app, (v) => { st.app = v; })),
      row('Ölçek (-scale)', input(st.scale, (v) => { st.scale = v; }, { cls: 'num', placeholder: 'ör. 0.001 (mm → m)' }), 'Yalnızca bazı dönüştürücüler -scale destekler; desteklemiyorsa içe aktarma sonrası Araçlar → transformPoints kullanın.'),
      row('Ek argümanlar', input(st.extra, (v) => { st.extra = v; }, { placeholder: 'ör. -2D 0.1  (fluentMeshToFoam)' }))));
    appSel.appendChild(h('div.btn-row.end', btn('Yükle ve dönüştür', doImport, { primary: true, icon: 'play' })));
    if (ext === '.msh') appSel.appendChild(h('div.info-box', '.msh hem Gmsh hem Fluent formatı olabilir. Gmsh dosyaları "$MeshFormat" ile başlar → gmshToFoam; Fluent ASCII → fluentMeshToFoam; Fluent poli/binary → fluent3DMeshToFoam.'));
  }
  async function doImport() {
    const name = st.file.name.replace(/[^\w.\-]+/g, '_');
    prog.style.display = 'block';
    await api.upload(S.case, 'import/' + name, st.file, (p) => { prog.firstChild.style.width = (p * 100).toFixed(0) + '%'; });
    const m = cat.find((x) => x.app === st.app);
    const fileArg = 'import/' + name;
    const args = m.args.map((a) => a.replace('{file}', fileArg).replace('{stem}', fileArg.replace(/\.[^.]+$/, '')));
    if (st.scale && m.scale) args.unshift(m.scale, st.scale);
    if (st.extra.trim()) args.push(...st.extra.trim().split(/\s+/));
    const steps = [{ app: st.app, args }];
    if (st.scale && !m.scale) steps.push({ app: 'transformPoints', args: ['-scale', `(${st.scale} ${st.scale} ${st.scale})`] });
    steps.push({ app: 'checkMesh', allowFail: true });
    const r = await runAndRefresh(steps, `İçe aktar ${name}`);
    prog.style.display = 'none';
    if (r.status === 'done') toast('Mesh içe aktarıldı. Sınır Koşulları panelinde yamaların rollerini atayın.', 'ok', 7000);
  }
  root.append(section('Mesh içe aktar', {}, drop, prog, appSel),
    h('div.info-box', 'İçe aktarılan mesh constant/polyMesh içine yazılır (mevcut mesh değişir). Yama tipleri çoğunlukla "patch" gelir; duvarları Sınır Koşulları panelinde "wall" yapmayı unutmayın.'));
}

// ---------------------------------------------------------------------------
// tools
// ---------------------------------------------------------------------------
async function toolsTab(root) {
  const patches = (S.mesh && S.mesh.patches) || [];
  const pnames = patches.map((p) => p.name);
  // checkMesh
  const cm = { allGeometry: true, allTopology: true, writeSets: true };
  root.appendChild(section('checkMesh', {},
    h('div.hstack', h('span.muted', '-allGeometry'), toggle(cm.allGeometry, (v) => { cm.allGeometry = v; }),
      h('span.muted', '-allTopology'), toggle(cm.allTopology, (v) => { cm.allTopology = v; }),
      h('span.muted', 'kümeleri yaz'), toggle(cm.writeSets, (v) => { cm.writeSets = v; })),
    h('div.btn-row', { style: { marginTop: '6px' } }, btn('checkMesh çalıştır', async () => {
      const args = [];
      if (cm.allGeometry) args.push('-allGeometry');
      if (cm.allTopology) args.push('-allTopology');
      if (cm.writeSets) args.push('-writeSets', 'vtk');
      const j = await runSteps([{ app: 'checkMesh', args, allowFail: true }], 'checkMesh');
      await waitJob(j.id);
      tab = 'quality';
      navigate('mesh');
    }, { primary: true, small: true, icon: 'play' }))));
  // transform
  const tr = { scale: '(1 1 1)', translate: '(0 0 0)', rpy: '(0 0 0)' };
  root.appendChild(section('Mesh dönüştür (transformPoints)', { open: false }, h('div.form',
    row('Ölçek', vecInput(tr.scale, (v) => { tr.scale = v; })),
    row('Öteleme', vecInput(tr.translate, (v) => { tr.translate = v; })),
    row('Döndürme (roll pitch yaw °)', vecInput(tr.rpy, (v) => { tr.rpy = v; }))),
  h('div.btn-row.end', btn('Uygula', async () => {
    const steps = [];
    if (!parseVec(tr.scale).every((x) => +x === 1)) steps.push({ app: 'transformPoints', args: ['-scale', tr.scale] });
    if (!parseVec(tr.rpy).every((x) => +x === 0)) steps.push({ app: 'transformPoints', args: ['-rollPitchYaw', tr.rpy] });
    if (!parseVec(tr.translate).every((x) => +x === 0)) steps.push({ app: 'transformPoints', args: ['-translate', tr.translate] });
    if (!steps.length) return;
    await runAndRefresh(steps, 'transformPoints');
  }, { small: true, primary: true }))));
  // renumber / refine
  root.appendChild(section('Optimizasyon ve inceltme', { open: false }, h('div.btn-row',
    btn('renumberMesh -overwrite', () => runAndRefresh([{ app: 'renumberMesh', args: ['-overwrite'] }], 'renumberMesh'), { small: true, title: 'Bant genişliğini azaltır, çözücüyü hızlandırır' }),
    btn('refineMesh -overwrite (tümü)', async () => { if (await confirmDialog('Tüm hücreler her yönde ikiye bölünecek (hücre sayısı ×8). Devam?')) runAndRefresh([{ app: 'refineMesh', args: ['-overwrite', '-all'] }], 'refineMesh'); }, { small: true }),
    btn('improveMeshQuality', () => runAndRefresh([{ app: 'improveMeshQuality' }], 'improveMeshQuality'), { small: true }))));
  // createPatch
  const cp = { name: 'newPatch', type: 'patch', src: [] };
  const srcBox = h('div.btn-row');
  for (const p of pnames) {
    const b = h('button.btn.sm', { type: 'button' }, p);
    b.addEventListener('click', () => { const i = cp.src.indexOf(p); if (i < 0) cp.src.push(p); else cp.src.splice(i, 1); b.classList.toggle('primary', i < 0); });
    srcBox.appendChild(b);
  }
  root.appendChild(section('Yamaları birleştir / yeniden adlandır (createPatch)', { open: false }, h('div.form',
    row('Yeni yama adı', input(cp.name, (v) => { cp.name = v; })),
    row('Tip', select(['patch', 'wall', 'symmetryPlane', 'empty', 'wedge'], cp.type, (v) => { cp.type = v; })),
    row('Kaynak yamalar', srcBox)),
  h('div.btn-row.end', btn('Uygula', async () => {
    if (!cp.src.length) { toast('Kaynak yama seçin', 'warn'); return; }
    await api.post('template/dict', { case: S.case, kind: 'createPatch', params: { patches: [{ name: cp.name, patchInfo: { type: cp.type }, constructFrom: 'patches', patches: `(${cp.src.join(' ')})` }] } });
    await runAndRefresh([{ app: 'createPatch', args: ['-overwrite'] }], 'createPatch');
  }, { small: true, primary: true }))));
  // topoSet
  const ts = { name: 'zone1', min: '(0 0 0)', max: '(1 1 1)', zone: true };
  root.appendChild(section('Hücre kümesi / bölgesi (topoSet)', { open: false }, h('div.form',
    row('Ad', input(ts.name, (v) => { ts.name = v; })),
    row('Kutu min', vecInput(ts.min, (v) => { ts.min = v; })),
    row('Kutu maks', vecInput(ts.max, (v) => { ts.max = v; })),
    row('cellZone da oluştur', toggle(ts.zone, (v) => { ts.zone = v; }), 'MRF, gözeneklilik (porosity) ve fvOptions için cellZone gerekir.')),
  h('div.btn-row.end', btn('Oluştur', async () => {
    const actions = [{ name: ts.name, type: 'cellSet', action: 'new', source: 'boxToCell', box: `${ts.min} ${ts.max}` }];
    if (ts.zone) actions.push({ name: ts.name, type: 'cellZoneSet', action: 'new', source: 'setToCellZone', set: ts.name });
    await api.post('template/dict', { case: S.case, kind: 'topoSet', params: { actions } });
    await runAndRefresh([{ app: 'topoSet' }], 'topoSet');
  }, { small: true, primary: true }), btn('Önizle', () => addBoxOutline('topo:' + ts.name, nums(ts.min), nums(ts.max), [0.9, 0.4, 0.9]), { small: true }))));
  // extrude 2D
  const ex = { patch: pnames[0] || 'front', exposed: 'back', thickness: '0.01', layers: '1', wedge: false, angle: '5' };
  root.appendChild(section('2B / eksenel ekstrüzyon (extrudeMesh)', { open: false }, h('div.form',
    row('Kaynak yama', select(pnames, ex.patch, (v) => { ex.patch = v; })),
    row('Açığa çıkan yama adı', input(ex.exposed, (v) => { ex.exposed = v; })),
    row('Kama (eksenel simetrik)', toggle(ex.wedge, (v) => { ex.wedge = v; })),
    row('Kalınlık / açı', input(ex.thickness, (v) => { ex.thickness = v; ex.angle = v; }, { cls: 'num' }), 'Lineer: kalınlık [m]; kama: toplam açı [°]'),
    row('Katman', input(ex.layers, (v) => { ex.layers = v; }, { cls: 'num' }))),
  h('div.btn-row.end', btn('Ekstrüde et', async () => {
    const content = { constructFrom: 'patch', sourceCase: '"$FOAM_CASE"', sourcePatches: `(${ex.patch})`, exposedPatchName: ex.exposed,
      flipNormals: 'false', nLayers: ex.layers, expansionRatio: '1.0', mergeFaces: 'false', mergeTol: '0' };
    if (ex.wedge) Object.assign(content, { extrudeModel: 'wedge', sectorCoeffs: { axisPt: '(0 0 0)', axis: '(1 0 0)', angle: ex.angle } });
    else Object.assign(content, { extrudeModel: 'linearNormal', linearNormalCoeffs: { thickness: ex.thickness } });
    await api.post('template/dict', { case: S.case, kind: 'extrudeMesh', params: { content } });
    await runAndRefresh([{ app: 'extrudeMesh' }], 'extrudeMesh');
  }, { small: true, primary: true }))));
  // cfMesh
  if (S.env.apps.includes('cartesianMesh')) {
    const files = (S.summary.surfaces || []).filter((f) => /\.(stl|fms|ftr|obj)$/i.test(f));
    const cf = { surface: files[0] || '', max: '0.1', boundary: '0.05', min: '', app: 'cartesianMesh' };
    root.appendChild(section('cfMesh (cartesianMesh / tetMesh / pMesh)', { open: false }, h('div.form',
      row('Mesher', select([['cartesianMesh', 'cartesianMesh (hex-dominant)'], ['tetMesh', 'tetMesh (tetra)'], ['pMesh', 'pMesh (polihedral)'], ['cartesian2DMesh', 'cartesian2DMesh']], cf.app, (v) => { cf.app = v; })),
      row('Yüzey dosyası', select(files, cf.surface, (v) => { cf.surface = v; })),
      row('Maks hücre boyutu', input(cf.max, (v) => { cf.max = v; }, { cls: 'num' }), null, { unit: 'm' }),
      row('Sınır hücre boyutu', input(cf.boundary, (v) => { cf.boundary = v; }, { cls: 'num' }), null, { unit: 'm' }),
      row('Min hücre boyutu', input(cf.min, (v) => { cf.min = v; }, { cls: 'num', placeholder: 'opsiyonel' }), null, { unit: 'm' })),
    h('div.muted', 'cfMesh, domain sınırını yüzeyin kendisi olarak alır (iç akış). Dış akış için kutu + nesneyi tek bir kapalı STL\'de birleştirin.'),
    h('div.btn-row.end', btn('Mesh oluştur', async () => {
      const content = { surfaceFile: `"constant/triSurface/${cf.surface}"`, maxCellSize: cf.max, boundaryCellSize: cf.boundary };
      if (cf.min) content.minCellSize = cf.min;
      await api.post('template/dict', { case: S.case, kind: 'meshDict', params: { content } });
      await runAndRefresh([{ app: cf.app }, { app: 'checkMesh', allowFail: true }], cf.app);
    }, { small: true, primary: true }))));
  } else {
    root.appendChild(h('div.info-box', 'cfMesh (cartesianMesh / tetMesh / pMesh) bu çalışma ortamında kurulu değil; hex-dominant mesh için snappyHexMesh sihirbazını ya da blockMesh kullanın.'));
  }
  // generic app runner
  const ga = { app: 'checkMesh', args: '' };
  root.appendChild(section('Herhangi bir OpenFOAM uygulaması', { open: false }, h('div.form',
    row('Uygulama', select(S.env.apps, ga.app, (v) => { ga.app = v; })),
    row('Argümanlar', input(ga.args, (v) => { ga.args = v; }, { placeholder: '-overwrite -latestTime ...' }))),
  h('div.btn-row.end', btn('Çalıştır', () => runAndRefresh([{ app: ga.app, args: ga.args.trim() ? ga.args.trim().split(/\s+/) : [] }], ga.app), { small: true, primary: true, icon: 'play' }))));
}

// ---------------------------------------------------------------------------
// quality
// ---------------------------------------------------------------------------
async function qualityTab(root) {
  const m = S.mesh || await refreshMesh();
  if (!m || !m.exists) {
    root.appendChild(empty('Mesh yok. blockMesh / snappyHexMesh çalıştırın ya da mesh içe aktarın.', 'grid'));
    return;
  }
  const [mn, mx] = m.bounds;
  root.appendChild(h('div.stat-grid',
    stat(m.nCells.toLocaleString(mfLocale()), 'hücre'), stat(m.nFaces.toLocaleString(mfLocale()), 'yüz'), stat(m.nPoints.toLocaleString(mfLocale()), 'nokta'),
    stat(m.patches.length, 'yama'), stat(m.is2D ? '2B' : '3B', 'boyut'),
    stat(`${m.faceSizes.quad}/${m.faceSizes.tri}/${m.faceSizes.poly}`, 'dörtgen/üçgen/poli yüz')));
  root.appendChild(h('div.muted', `Sınırlar: (${mn.map((x) => fmt(x)).join(' ')}) – (${mx.map((x) => fmt(x)).join(' ')})  ·  boyut ${mx.map((x, i) => fmt(x - mn[i])).join(' × ')} m`));
  const t = h('table.tbl', h('tr', h('th', 'Yama'), h('th', 'Tip'), h('th', 'Yüz'), h('th', '')));
  for (const p of m.patches) {
    t.appendChild(h('tr', h('td.mono', p.name), h('td', h('span.badge', p.type)), h('td.num', p.nFaces.toLocaleString(mfLocale())),
      h('td', iconBtn('target', 'Vurgula', () => highlightPatch(p.name)))));
  }
  root.appendChild(section('Yamalar', {}, t));
  const ysec = section('Duvar ilk hücreleri ve y+ (tahmini / ölçülen)', { open: true });
  ysec.body.appendChild(wallAnalysis({ auto: true }));
  root.appendChild(ysec);
  const cm = await api.get('checkmesh', { case: S.case });
  const csec = section('checkMesh raporu', {
    actions: [btn('Çalıştır', async () => {
      const j = await runSteps([{ app: 'checkMesh', args: ['-allGeometry', '-allTopology', '-writeSets', 'vtk'], allowFail: true }], 'checkMesh');
      await waitJob(j.id);
      await refreshMesh();
      navigate('mesh');
    }, { small: true, icon: 'play' })],
  });
  if (!cm.exists) csec.body.appendChild(h('div.muted', 'checkMesh henüz çalıştırılmadı.'));
  else {
    const s = cm.parsed.stats;
    if (!cm.fresh) csec.body.appendChild(h('div.warn-box', 'Bu rapor mevcut mesh\'ten eski. Yeniden çalıştırın.'));
    csec.body.appendChild(h('div.stat-grid',
      stat(cm.parsed.ok === true ? 'OK' : cm.parsed.ok === false ? `${cm.parsed.nFailed} hata` : '?', 'sonuç', cm.parsed.ok ? 'ok' : 'bad'),
      stat(s.maxNonOrtho != null ? fmt(s.maxNonOrtho, 3) + '°' : '—', 'maks ortogonalsizlik', s.maxNonOrtho > 70 ? 'bad' : ''),
      stat(s.avgNonOrtho != null ? fmt(s.avgNonOrtho, 3) + '°' : '—', 'ort. ortogonalsizlik'),
      stat(s.maxSkewness != null ? fmt(s.maxSkewness, 3) : '—', 'maks çarpıklık', s.maxSkewness > 4 ? 'bad' : ''),
      stat(s.maxAspectRatio != null ? fmt(s.maxAspectRatio, 3) : '—', 'maks en-boy'),
      stat(s.minVolume != null ? fmt(s.minVolume, 3) : '—', 'min hacim', s.minVolume <= 0 ? 'bad' : ''),
      stat(`${s.hex ?? 0}/${s.prism ?? 0}/${s.tet ?? 0}/${s.poly ?? 0}`, 'hex/prizma/tet/poli')));
    const { renderIssues } = await import('./diagnostics.js');
    csec.body.appendChild(renderIssues(cm.issues));
    csec.body.appendChild(h('div.btn-row', btn('Log\'u aç', () => navigate('files', { file: cm.log }), { small: true, icon: 'file' })));
  }
  root.appendChild(csec);
  if (m.sets && m.sets.length) {
    const ssec = section(`Hücre/yüz kümeleri (${m.sets.length})`, {});
    for (const s of m.sets) {
      ssec.body.appendChild(h('div.hstack', icon('alert', 14), h('span.mono.grow', s),
        btn('3B\'de göster', () => loadSet(s), { small: true, icon: 'eye' })));
    }
    ssec.body.appendChild(h('div.muted', 'checkMesh sorunlu hücre/yüzleri buraya yazar. Kırmızı ile gösterilir; sınırlar yarı saydam yapılır.'));
    root.appendChild(ssec);
  }
}

function stat(v, l, cls = '') {
  return h('div.stat', h('div.v', { style: cls === 'bad' ? { color: 'var(--danger)' } : cls === 'ok' ? { color: 'var(--ok)' } : null }, String(v)), h('div.l', l));
}
