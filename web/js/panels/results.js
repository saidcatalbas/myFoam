// Sonuçlar paneli: görselleştirme ve son işlem
import { api } from '../api.js';
import { S, runSteps, waitJob, refreshSummary, refreshMesh, scope, solverInfo, regions, isMultiRegion } from '../store.js';
import { h, btn, icon, iconBtn, section, toast, row, input, select, toggle, vecInput, clear, fmt, empty, modal, tabs } from '../ui.js';
import { Plot } from '../plot.js';
import { scene, loadBoundary, loadSlice, loadGlyphs, loadVtk, marker, pickPoint, applyRange, addLine, refreshTree } from '../scene.js';
import { navigate } from '../actions.js';
import { engSection } from './eng.js';

const R = {
  slice: { on: false, mode: 'slice', axis: 'z', normal: [0, 0, 1], pos: 0.5, edges: false, hidePatches: false },
  glyph: { on: false, max: 2000, scale: 1, onSlice: true },
  autoRange: true, playing: false,
  view: 'none',    // 'none' | 'mesh' | 'field' — Sonuçlar boş açılır, kullanıcı seçer
  region: 'all',   // çok bölgeli (CHT) vakada: 'all' = tüm bölgeler birlikte, ya da tek bölge adı
};

// ---- multi-region (CHT) helpers: which region(s) a request / a scene object uses
const splitRegions = () => regions().filter((r) => r.split).map((r) => r.name);
const multi = () => isMultiRegion() && splitRegions().length > 0;
const firstFluid = () => (regions().find((r) => r.split && r.kind === 'fluid') || regions().find((r) => r.split) || {}).name;
/** Region for requests that need exactly one region (glyphs, postProcess): the selected one, else the first fluid. */
const oneRegion = () => (multi() ? (R.region === 'all' ? firstFluid() : R.region) : '');
const sceneRegions = () => (multi() ? (R.region === 'all' ? { regions: splitRegions() } : { region: R.region }) : {});
const regionArgs = () => (multi() ? ['-region', oneRegion()] : []);

async function fetchFields(t) {
  if (!multi()) return (await api.get('fields', { case: S.case, time: t })).fields[t] || [];
  const regs = R.region === 'all' ? splitRegions() : [R.region];
  const lists = await Promise.all(regs.map((r) => api.get('fields', { case: S.case, time: t, region: r }).then((x) => x.fields[t] || []).catch(() => [])));
  const seen = new Map();
  for (const l of lists) for (const f of l) if (!seen.has(f.name)) seen.set(f.name, f);
  return [...seen.values()].filter((f) => f.name !== 'cellToRegion');
}

const RESULT_MARKERS = ['min', 'max', 'probe'];

/** Sonuçlar'a girerken 3B sahnede görünen her şeyi gizler; çıkarken geri açmak için gizlenenleri döndürür. */
function hideScene() {
  const hidden = [];
  for (const id of scene.v.ids()) {
    const o = scene.v.get(id);
    if (o && o.visible) { scene.v.setVisible(id, false); hidden.push(id); }
  }
  scene.v.clearMarkers();
  scene.v.setLegend({ visible: false });
  refreshTree();
  return hidden;
}

/** Sonuçlar'dan çıkış: kesit/oklar/işaretçiler kalkar, son işlem çıktıları gizlenir, girişte gizlenenler geri açılır. */
function restoreScene(hidden) {
  for (const id of scene.v.ids('slice')) scene.v.remove(id);
  scene.v.remove('slice');
  scene.v.remove('glyphs');
  for (const m of RESULT_MARKERS) scene.v.removeMarker(m);
  for (const id of scene.v.ids('post')) scene.v.setVisible(id, false);
  for (const id of hidden) if (scene.v.has(id) && scene.v.get(id).group !== 'post') scene.v.setVisible(id, true);
  refreshTree();
}

export default async function render(root) {
  const sc = scope();
  const sm = S.summary;
  if (!S.mesh) await refreshMesh();
  if (!S.mesh || !S.mesh.exists) { root.appendChild(empty('Mesh yok.', 'grid')); return; }
  const tmax = (l) => Math.max(-Infinity, ...(l || []).map(Number).filter((x) => isFinite(x)));
  const procMax = tmax(sm.processorTimes);
  if (sm.processorTimes && sm.processorTimes.length && procMax > tmax(sm.times)) {
    root.appendChild(h('div.warn-box', `Son sonuç (t=${procMax}) yalnızca processor* klasörlerinde; burada gösterilen en son zaman ${sm.times[sm.times.length - 1] || '—'}. Görselleştirmek için birleştirin: `,
      btn('Birleştir', async () => { const j = await runSteps([{ app: 'reconstructPar', args: ['-newTimes'] }], 'reconstructPar'); await waitJob(j.id); await refreshSummary(); navigate('results'); }, { small: true, primary: true })));
  }
  const st = scene.state;
  const times = sm.times;
  if (st.time === 'latest' || !times.includes(st.time)) st.time = times[times.length - 1] || '0';
  if (multi() && R.region !== 'all' && !splitRegions().includes(R.region)) R.region = 'all';
  let flist = await fetchFields(st.time);
  if (!st.field || !flist.some((f) => f.name === st.field)) {
    const pref = multi() ? ['T', 'U', 'p_rgh', 'p'] : ['U', 'p', 'p_rgh', 'T', 'alpha.water', 'k'];
    st.field = (pref.map((p) => flist.find((f) => f.name === p)).find(Boolean) || flist[0] || {}).name || null;
  }
  const isVec = () => { const f = flist.find((x) => x.name === st.field); return f && f.class.includes('Vector'); };

  // ---- view: the 3D scene starts empty; the user picks Mesh or Sonuç
  R.view = 'none'; R.slice.on = false; R.glyph.on = false; R.playing = false;
  const hidden = hideScene();
  const VIEWS = ['none', 'mesh', 'field'];
  const viewBar = tabs([
    { id: 'none', label: 'Boş', icon: 'eyeOff', title: '3B görünümde hiçbir şey gösterme' },
    { id: 'mesh', label: 'Mesh', icon: 'grid', title: 'Sınır yüzeyleri ve mesh kenarları (düz renk)' },
    { id: 'field', label: 'Sonuç (alan)', icon: 'palette', title: 'Seçili alanla renklendirilmiş yüzeyler' },
  ], R.view, (id) => setView(id), 'results-view');
  const markView = () => [...viewBar.children].forEach((c, i) => c.classList.toggle('active', VIEWS[i] === R.view));
  const setView = async (v) => {
    if (v === 'field' && !st.field) { toast('Bu zamanda gösterilecek alan yok', 'warn'); v = 'mesh'; }
    R.view = v; markView(); await update();
  };
  root.appendChild(h('div.stack', h('div.muted', 'Görünüm — 3B görünüm boş açılır; ne göstereceğinizi seçin:'), viewBar));

  // ---- display controls
  const dsec = section('Gösterim', {});
  const timeSel = select(times, st.time, async (v) => { st.time = v; slider.value = times.indexOf(v); await refreshFields(); await update(); });
  const slider = h('input.slider', { type: 'range', min: 0, max: Math.max(0, times.length - 1), value: times.indexOf(st.time) });
  slider.addEventListener('change', async () => { st.time = times[+slider.value]; timeSel.value = st.time; await refreshFields(); await update(); });
  const playBtn = btn('', () => togglePlay(), { icon: 'play', small: true, title: 'Animasyon' });
  const fieldSel = h('span');
  const compSel = h('span');
  const rngMin = input('', () => setRange(), { cls: 'num', placeholder: 'min' });
  const rngMax = input('', () => setRange(), { cls: 'num', placeholder: 'maks' });
  const drawFieldSel = () => {
    clear(fieldSel);
    fieldSel.appendChild(select([['', '— (geometri) —'], ...flist.map((f) => [f.name, `${f.name}  ${f.class.replace('vol', '').replace('Field', '')}`])], st.field || '', async (v) => {
      st.field = v || null; st.range = null; R.autoRange = true; drawComp();
      if (st.field && R.view !== 'field') { R.view = 'field'; markView(); }
      else if (!st.field && R.view === 'field') { R.view = 'mesh'; markView(); }
      await update();
    }));
    drawComp();
  };
  const drawComp = () => {
    clear(compSel);
    if (isVec()) compSel.appendChild(select([['mag', '|büyüklük|'], ['x', 'x'], ['y', 'y'], ['z', 'z']], st.comp, async (v) => { st.comp = v; st.range = null; await update(); }));
  };
  const refreshFields = async () => {
    flist = await fetchFields(st.time);
    if (st.field && !flist.some((f) => f.name === st.field)) st.field = flist[0] ? flist[0].name : null;
    drawFieldSel();
  };
  drawFieldSel();
  const regionRow = multi() ? row('Bölge', select([['all', 'Tüm bölgeler (ortak renk ölçeği)'],
    ...regions().filter((r) => r.split).map((r) => [r.name, `${r.name} (${r.kind === 'solid' ? 'katı' : 'akışkan'})`])], R.region,
  async (v) => { R.region = v; st.range = null; await refreshFields(); await update(); }),
  'Katı–akışkan vakasında her bölgenin ayrı mesh\'i var. "Tüm bölgeler" sıcaklığı katı ve akışkan boyunca tek ölçekle gösterir.') : null;
  dsec.body.append(h('div.form',
    regionRow,
    row('Zaman', h('span.hstack.grow', timeSel, playBtn, iconBtn('refresh', 'Zamanları yenile', async () => { await refreshSummary(); navigate('results'); }))),
    row('', slider),
    row('Alan', h('span.hstack.grow', fieldSel, compSel)),
    row('Düzgün (nokta interpolasyonu)', toggle(st.smooth, async (v) => { st.smooth = v; await update(); }), 'Kapalıyken hücre değerleri düz renkle gösterilir (ParaView "Cell Data").'),
    row('Renk aralığı', h('span.hstack.grow', toggle(R.autoRange, (v) => { R.autoRange = v; if (v) { st.range = null; applyRange(); } }, { title: 'Otomatik' }), rngMin, rngMax)),
  ));
  root.appendChild(dsec);

  // ---- slice
  const b = S.mesh.bounds;
  const ssec = section('Kesit', { open: R.slice.on });
  const posSlider = h('input.slider', { type: 'range', min: 0, max: 1000, value: Math.round(R.slice.pos * 1000) });
  const posLabel = h('span.mono.muted');
  const normIn = vecInput(R.slice.normal, (v) => { R.slice.normal = v.match(/-?[\d.e+-]+/g).map(Number); R.slice.axis = 'custom'; if (R.slice.on) doSlice(); });
  const axisSel = select([['x', 'X normal'], ['y', 'Y normal'], ['z', 'Z normal'], ['custom', 'Özel']], R.slice.axis, (v) => {
    R.slice.axis = v;
    if (v !== 'custom') { R.slice.normal = { x: [1, 0, 0], y: [0, 1, 0], z: [0, 0, 1] }[v]; normIn.setValue(R.slice.normal); }
    if (R.slice.on) doSlice();
  });
  let sliceTimer = null;
  let sliceBusy = false;
  let slicePending = false;
  const sliceCoalesced = async () => {
    if (sliceBusy) { slicePending = true; return; }
    sliceBusy = true;
    try { do { slicePending = false; await doSlice(); } while (slicePending); } finally { sliceBusy = false; }
  };
  posSlider.addEventListener('input', () => {
    R.slice.pos = +posSlider.value / 1000;
    posLabel.textContent = fmt(origin()[R.slice.axis === 'custom' ? 0 : 'xyz'.indexOf(R.slice.axis)]);
    // debounced live preview (a large mesh needs seconds per slice)
    if (R.slice.on) { clearTimeout(sliceTimer); sliceTimer = setTimeout(sliceCoalesced, 250); }
  });
  posSlider.addEventListener('change', () => { clearTimeout(sliceTimer); if (R.slice.on) sliceCoalesced(); });
  const origin = () => {
    const c = [0, 1, 2].map((i) => (b[0][i] + b[1][i]) / 2);
    const n = R.slice.normal;
    const nn = Math.hypot(...n) || 1;
    const half = [0, 1, 2].reduce((a, i) => a + Math.abs(n[i] / nn) * (b[1][i] - b[0][i]) / 2, 0);
    const t = (R.slice.pos - 0.5) * 2 * half * 0.999;
    return c.map((x, i) => x + (n[i] / nn) * t);
  };
  const doSlice = async () => {
    if (!R.slice.on) { for (const id of scene.v.ids('slice')) scene.v.remove(id); scene.v.remove('slice'); refreshTree(); return; }
    await loadSlice({ origin: origin(), normal: R.slice.normal, mode: R.slice.mode, showEdges: R.slice.edges, ...sceneRegions() });
    for (const id of scene.v.ids('patches')) scene.v.setVisible(id, !R.slice.hidePatches && R.view !== 'none');
    if (R.glyph.on && R.glyph.onSlice) doGlyphs();
  };
  ssec.body.append(h('div.form',
    row('Kesit göster', toggle(R.slice.on, (v) => { R.slice.on = v; doSlice(); })),
    row('Tip', select([['slice', 'Düzlem kesiti (interpolasyonlu)'], ['crinkle', 'Hücre kesiti (crinkle, mesh görünür)'], ['clip', 'Kırpma (yarım hacim)']], R.slice.mode, (v) => { R.slice.mode = v; if (R.slice.on) doSlice(); })),
    row('Yön', axisSel),
    row('Normal', normIn),
    row('Konum', h('span.hstack.grow', posSlider, posLabel)),
    row('Mesh kenarları', toggle(R.slice.edges, (v) => { R.slice.edges = v; if (R.slice.on) doSlice(); })),
    row('Sınırları gizle', toggle(R.slice.hidePatches, (v) => { R.slice.hidePatches = v; for (const id of scene.v.ids('patches')) scene.v.setVisible(id, !v && R.view !== 'none'); refreshTree(); })),
  ));
  root.appendChild(ssec);

  // ---- glyphs
  const gsec = section('Vektör okları', { open: R.glyph.on });
  const vecFields = () => flist.filter((f) => f.class.includes('Vector')).map((f) => f.name);
  let gField = vecFields().includes('U') ? 'U' : vecFields()[0];
  const doGlyphs = async () => {
    if (!R.glyph.on || !gField) { scene.v.remove('glyphs'); refreshTree(); return; }
    const p = { field: gField, max: R.glyph.max, scale: R.glyph.scale, region: oneRegion() };
    if (R.glyph.onSlice) { p.origin = origin(); p.normal = R.slice.normal; }
    await loadGlyphs(p);
  };
  gsec.body.append(h('div.form',
    row('Göster', toggle(R.glyph.on, (v) => { R.glyph.on = v; doGlyphs(); })),
    row('Alan', select(vecFields(), gField, (v) => { gField = v; doGlyphs(); })),
    row('Kesit düzleminde', toggle(R.glyph.onSlice, (v) => { R.glyph.onSlice = v; doGlyphs(); }), 'Kapalıysa tüm hacimden rastgele örneklenir.'),
    row('Maks ok sayısı', input(String(R.glyph.max), (v) => { R.glyph.max = Math.max(10, +v || 2000); doGlyphs(); }, { cls: 'num' })),
    row('Ölçek', input(String(R.glyph.scale), (v) => { R.glyph.scale = +v || 1; scene.v.has('glyphs') && scene.v.setGlyphScale('glyphs', (scene.v.get('glyphs') ? 1 : 1) * R.glyph.scale); doGlyphs(); }, { cls: 'num' })),
  ));
  root.appendChild(gsec);

  // ---- OpenFOAM post
  root.appendChild(ofPostSection(() => st.time, vecFields));

  // ---- analysis
  root.appendChild(analysisSection(() => st, () => flist));

  // ---- engineering summary (forces/pressure drop; a CHT case gets the per-region temperature summary instead)
  root.appendChild(multi() ? chtSummarySection(() => st.time) : engSection(() => st.time));

  // ---- export
  root.appendChild(exportSection());

  // coalesced updates: while a (slow, large-mesh) update runs, further requests collapse into ONE follow-up run
  let updRunning = false;
  let updPending = false;
  async function update() {
    if (updRunning) { updPending = true; return; }
    updRunning = true;
    try {
      do { updPending = false; await updateNow(); } while (updPending);
    } finally { updRunning = false; }
  }
  async function updateNow() {
    if (R.view === 'none') {
      for (const id of scene.v.ids('patches')) scene.v.setVisible(id, false);
      scene.v.setLegend({ visible: false });
      refreshTree();
    } else {
      const field = st.field;
      // loadBoundary merges its options into scene.state (=== st): in mesh view it clears the field, so put the
      // selector's field back — unless the user picked another one while it was loading
      const meta = await loadBoundary({ field: R.view === 'field' ? field : null, comp: st.comp, time: st.time, smooth: st.smooth, ...sceneRegions() });
      if (st.field == null && R.view !== 'field') st.field = field;
      for (const id of scene.v.ids('patches')) scene.v.setVisible(id, !R.slice.hidePatches);
      refreshTree();
      if (R.view === 'field' && meta && meta.range && R.autoRange) { rngMin.value = fmt(meta.range[0], 5); rngMax.value = fmt(meta.range[1], 5); }
    }
    if (R.slice.on) await doSlice();
    else if (R.glyph.on) await doGlyphs();
    if (!R.autoRange) applyRange();
  }
  function setRange() {
    const a = Number(rngMin.value);
    const c = Number(rngMax.value);
    if (isFinite(a) && isFinite(c) && c > a) { R.autoRange = false; st.range = [a, c]; applyRange(); }
  }
  async function togglePlay() {
    R.playing = !R.playing;
    if (R.playing && R.view === 'none' && st.field) { R.view = 'field'; markView(); }
    playBtn.replaceChildren(icon(R.playing ? 'pause' : 'play', 15));
    while (R.playing) {
      let i = times.indexOf(st.time) + 1;
      if (i >= times.length) i = 0;
      st.time = times[i];
      timeSel.value = st.time;
      slider.value = i;
      const t0 = performance.now();
      try { await update(); } catch { R.playing = false; }
      await new Promise((r) => setTimeout(r, Math.max(0, 350 - (performance.now() - t0))));
    }
  }
  await update();
  posLabel.textContent = '';
  sc.on('job', (j) => { if (j.case === S.case && j.status === 'done') { /* new times may exist */ } });
  return () => { R.playing = false; sc.dispose(); restoreScene(hidden); };
}

// ---------------------------------------------------------------------------
function ofPostSection(getTime, vecFields) {
  const sec = section('OpenFOAM son işlem (akım çizgisi, eş-yüzey, fonksiyonlar)', { open: false });
  const b = S.mesh.bounds;
  const c = [0, 1, 2].map((i) => (b[0][i] + b[1][i]) / 2);
  const sl = { start: [b[0][0] + (b[1][0] - b[0][0]) * 0.02, b[0][1], c[2]], end: [b[0][0] + (b[1][0] - b[0][0]) * 0.02, b[1][1], c[2]], n: 40, field: 'U' };
  const iso = { field: 'p', value: '0' };
  const runPost = async (name, fo, fields) => {
    await api.post('dict/write', { case: S.case, path: `system/myFoamPost_${name}`, object: `myFoamPost_${name}`, content: { functions: { [name]: fo } } });
    const t = getTime();
    const avail = new Set((S.summary.fields || []).map((f) => f.name));
    const load = [...new Set(fields)].filter((f) => avail.has(f) || !avail.size);
    const j = await runSteps([{ app: 'postProcess', args: ['-dict', `system/myFoamPost_${name}`, '-time', t, '-fields', `(${load.join(' ')})`, ...regionArgs()] }], `postProcess ${name}`);
    const r = await waitJob(j.id);
    if (r.status !== 'done') return;
    const pp = await api.get('pp/list', { case: S.case });
    const files = pp.items.filter((x) => x.kind === 'vtk' && (x.path.startsWith(`postProcessing/${name}/`) || x.path.includes(`/${name}/`)))
      .sort((a, b2) => b2.mtime - a.mtime);
    if (!files.length) { toast('Çıktı bulunamadı (log\'a bakın)', 'warn'); return; }
    const newest = files[0].mtime;
    for (const f of files.filter((x) => newest - x.mtime < 30)) await loadVtk(f.path, { name: `${name}: ${f.file}`, width: 2 });
  };
  const slStart = vecInput(sl.start, (v) => { sl.start = v.match(/-?[\d.e+-]+/g).map(Number); addLine('seedLine', sl.start, sl.end); });
  const slEnd = vecInput(sl.end, (v) => { sl.end = v.match(/-?[\d.e+-]+/g).map(Number); addLine('seedLine', sl.start, sl.end); });
  sec.body.append(
    h('div.form-heading', 'Akım çizgileri (streamLine)'),
    h('div.form',
      row('Tohum çizgisi başlangıç', h('span.hstack.grow', slStart, iconBtn('target', '3B\'den seç', async () => { const hh = await pickPoint('point'); if (hh) { sl.start = hh.point; slStart.setValue(hh.point); addLine('seedLine', sl.start, sl.end); } }))),
      row('Tohum çizgisi bitiş', h('span.hstack.grow', slEnd, iconBtn('target', '3B\'den seç', async () => { const hh = await pickPoint('point'); if (hh) { sl.end = hh.point; slEnd.setValue(hh.point); addLine('seedLine', sl.start, sl.end); } }))),
      row('Tohum sayısı', input(String(sl.n), (v) => { sl.n = Math.max(2, +v || 40); }, { cls: 'num' }))),
    h('div.btn-row.end', btn('Akım çizgisi oluştur', () => runPost('streamLines', {
      type: 'streamLine', libs: '(fieldFunctionObjects)', setFormat: 'vtk', U: sl.field, trackForward: 'true', fields: '(U p)',
      lifeTime: '10000', nSubCycle: '5', cloud: 'particleTracks', bounds: `(${b[0].join(' ')}) (${b[1].join(' ')})`,
      seedSampleSet: { type: 'uniform', axis: 'distance', start: `(${sl.start.join(' ')})`, end: `(${sl.end.join(' ')})`, nPoints: String(sl.n) },
    }, [sl.field, 'U', 'p']), { small: true, icon: 'wind', primary: true })),
    h('div.form-heading', 'Eş-değer yüzeyi (isoSurface)'),
    h('div.form', row('Alan', input(iso.field, (v) => { iso.field = v; })), row('Değer', input(iso.value, (v) => { iso.value = v; }, { cls: 'num' }))),
    h('div.btn-row.end', btn('Eş-yüzey oluştur', () => runPost('isoSurfaces', {
      type: 'surfaces', libs: '(sampling)', surfaceFormat: 'vtk', formatOptions: { vtk: { legacy: 'true', format: 'ascii' } },
      interpolationScheme: 'cellPoint', fields: `(${iso.field} U p)`,
      surfaces: { iso1: { type: 'isoSurface', isoField: iso.field, isoValue: iso.value, interpolate: 'true' } },
    }, [iso.field, 'U', 'p']), { small: true, primary: true })),
  );
  // function runner
  const funcs = S.catalog.POSTPROCESS_FUNCS;
  const fst = { func: 'yPlus', latest: true };
  const NEEDS_SOLVER = ['yPlus', 'wallShearStress', 'turbulenceFields', 'wallHeatFlux', 'R'];
  sec.body.append(h('div.form-heading', 'postProcess fonksiyonları'),
    h('div.form', row('Fonksiyon', h('span.combo', (() => {
      const dl = h('datalist', { id: 'dl-ppf' }, funcs.map((f) => h('option', { value: f })));
      return [input(fst.func, (v) => { fst.func = v; }, { list: 'dl-ppf' }), dl];
    })()), 'Türbülans modeli gerektirenler (yPlus, wallShearStress…) çözücüyle "-postProcess" kipinde çalıştırılır.'),
    row('Yalnızca seçili zaman', toggle(fst.latest, (v) => { fst.latest = v; }))),
    h('div.btn-row.end', btn('Çalıştır', async () => {
      const name = fst.func.split('(')[0];
      const args = ['-func', fst.func, ...regionArgs()];
      if (fst.latest) args.push('-time', getTime());
      const steps = NEEDS_SOLVER.includes(name) ? [{ app: S.summary.application, args: ['-postProcess', ...args] }] : [{ app: 'postProcess', args }];
      const j = await runSteps(steps, `postProcess ${fst.func}`);
      const r = await waitJob(j.id);
      if (r.status === 'done') { toast('Tamamlandı — yeni alanlar alan listesinde', 'ok'); navigate('results'); }
    }, { small: true, icon: 'play' })));
  return sec;
}

// ---------------------------------------------------------------------------
function analysisSection(getSt, getFlist) {
  const sec = section('Analiz (istatistik, prob, çizgi grafiği)', { open: false });
  const out = h('div.stack');
  sec.body.appendChild(h('div.btn-row',
    btn('Alan istatistikleri', async () => {
      const st = getSt();
      if (!st.field) return;
      if (multi() && R.region === 'all') { await regionStats(out, st); return; }
      const r = await api.get('field/stats', { case: S.case, time: st.time, field: st.field, comp: st.comp, region: oneRegion() });
      clear(out);
      out.append(h('div.stat-grid',
        h('div.stat', h('div.v', fmt(r.min, 5)), h('div.l', 'min')), h('div.stat', h('div.v', fmt(r.max, 5)), h('div.l', 'maks')),
        h('div.stat', h('div.v', fmt(r.mean, 5)), h('div.l', 'ortalama (hücre)')), r.nan ? h('div.stat', h('div.v', String(r.nan)), h('div.l', 'NaN')) : null),
      h('div.btn-row',
        btn(`Min konumu (${r.minAt.near ? r.minAt.near.patch : ''})`, () => marker('min', r.minAt.location, `min ${st.field} = ${fmt(r.min)}`, 'var(--info)', true), { small: true, icon: 'pin' }),
        btn(`Maks konumu (${r.maxAt.near ? r.maxAt.near.patch : ''})`, () => marker('max', r.maxAt.location, `maks ${st.field} = ${fmt(r.max)}`, 'var(--danger)', true), { small: true, icon: 'pin' })),
      h('table.tbl', h('tr', h('th', 'Yama'), h('th', 'Alan [m²]'), h('th', 'Alan-ort.'), h('th', 'min'), h('th', 'maks'), r.class && r.class.startsWith('surface') ? h('th', 'Toplam debi') : null),
        r.patches.map((p) => h('tr', h('td.mono', p.patch), h('td.num', fmt(p.area, 4)), h('td.num', fmt(p.areaAvg, 5)), h('td.num', fmt(p.min, 4)), h('td.num', fmt(p.max, 4)), r.class && r.class.startsWith('surface') ? h('td.num', fmt(p.sum, 6)) : null))));
    }, { small: true, icon: 'list' }),
    btn('Nokta sorgula', async () => {
      const hit = await pickPoint('probe', 'Değerini görmek istediğiniz noktaya tıklayın');
      if (!hit) return;
      const fl = getFlist().map((f) => f.name).slice(0, 12);
      const r = await api.get('probe', { case: S.case, time: getSt().time, point: hit.point.join(','), fields: fl.join(','), region: multi() && R.region !== 'all' ? R.region : '' });
      marker('probe', hit.point, 'prob', 'var(--accent)');
      clear(out);
      out.append(h('div.kv', h('span', 'Nokta'), h('span', `(${hit.point.map((x) => fmt(x, 5)).join(' ')})`),
        ...(r.region ? [h('span', 'Bölge'), h('span.mono', r.region)] : []),
        h('span', 'Hücre'), h('span', `${r.cell} (merkez uzaklığı ${fmt(r.distance, 3)} m)`),
        ...Object.entries(r.values).flatMap(([k, v]) => [h('span', k), h('span', Array.isArray(v) ? `(${v.map((x) => fmt(x, 5)).join(' ')})` : fmt(v, 6))])));
    }, { small: true, icon: 'target' }),
    btn('Çizgi grafiği', () => linePlotDialog(getSt, getFlist), { small: true, icon: 'chart' }),
  ), out);
  return sec;
}

function linePlotDialog(getSt, getFlist) {
  const b = S.mesh.bounds;
  const c = [0, 1, 2].map((i) => (b[0][i] + b[1][i]) / 2);
  const st = { a: [b[0][0], c[1], c[2]], b: [b[1][0], c[1], c[2]], n: 200, fields: getFlist().map((f) => f.name).filter((x) => ['U', 'p', 'T', 'k', 'p_rgh', 'alpha.water'].includes(x)).join(',') || 'U' };
  const box = h('div.plot-box.tall');
  const aIn = vecInput(st.a, (v) => { st.a = v.match(/-?[\d.e+-]+/g).map(Number); });
  const bIn = vecInput(st.b, (v) => { st.b = v.match(/-?[\d.e+-]+/g).map(Number); });
  let plot = null;
  const body = h('div.stack', h('div.form',
    row('Başlangıç', aIn), row('Bitiş', bIn), row('Nokta sayısı', input(String(st.n), (v) => { st.n = +v || 200; }, { cls: 'num' })),
    row('Alanlar', input(st.fields, (v) => { st.fields = v; }))), box);
  const draw = async () => {
    const r = await api.get('lineplot', { case: S.case, time: getSt().time, start: st.a.join(','), end: st.b.join(','), n: st.n, fields: st.fields,
      region: multi() && R.region !== 'all' ? R.region : '' });
    addLine('lineplot', st.a, st.b, [1, 0.4, 0.8]);
    if (!plot) plot = new Plot(box, { title: `Çizgi boyunca (t=${getSt().time})`, xLabel: 'mesafe [m]', yLabel: 'değer' });
    // a field missing in one region (e.g. U in a solid) comes back as null there: those samples are left out
    plot.setSeries(Object.entries(r.fields).map(([k, v]) => {
      const keep = (_, i) => r.inside[i] && v[i] !== null;
      return { name: k, x: r.s.filter(keep), y: v.filter(keep) };
    }));
  };
  modal({ title: 'Çizgi grafiği (en yakın hücre değeri)', body, wide: true, onClose: () => plot && plot.dispose(),
    actions: [{ label: 'Kapat' }, { label: 'Çiz', primary: true, onClick: async () => { await draw(); return false; } }] });
}

/** Field statistics of every region (multi-region, 'Tüm bölgeler'). */
async function regionStats(out, st) {
  const rows = await Promise.all(splitRegions().map((r) => api.get('field/stats', { case: S.case, time: st.time, field: st.field, comp: st.comp, region: r })
    .then((x) => [r, x]).catch(() => [r, null])));
  clear(out);
  const ok = rows.filter(([, x]) => x);
  if (!ok.length) { out.appendChild(h('div.faint', `${st.field} hiçbir bölgede yok`)); return; }
  const lo = ok.reduce((a, b) => (b[1].min < a[1].min ? b : a));
  const hi = ok.reduce((a, b) => (b[1].max > a[1].max ? b : a));
  out.append(
    h('table.tbl', h('tr', h('th', 'Bölge'), h('th', 'min'), h('th', 'maks'), h('th', 'ortalama (hücre)')),
      ok.map(([r, x]) => h('tr', h('td.mono', r), h('td.num', fmt(x.min, 5)), h('td.num', fmt(x.max, 5)), h('td.num', fmt(x.mean, 5))))),
    h('div.btn-row',
      btn(`Min konumu (${lo[0]})`, () => marker('min', lo[1].minAt.location, `min ${st.field} = ${fmt(lo[1].min)} (${lo[0]})`, 'var(--info)', true), { small: true, icon: 'pin' }),
      btn(`Maks konumu (${hi[0]})`, () => marker('max', hi[1].maxAt.location, `maks ${st.field} = ${fmt(hi[1].max)} (${hi[0]})`, 'var(--danger)', true), { small: true, icon: 'pin' })));
}

/** CHT: temperature per region (instead of the force/pressure-drop summary of single-region cases). */
function chtSummarySection(getTime) {
  const sec = section('Bölge sıcaklık özeti', { open: true });
  const out = h('div.stack');
  const run = async () => {
    const t = getTime();
    const rows = await Promise.all(regions().filter((r) => r.split).map((r) => api.get('field/stats', { case: S.case, time: t, field: 'T', region: r.name })
      .then((x) => [r, x]).catch(() => [r, null])));
    clear(out);
    out.appendChild(h('table.tbl', h('tr', h('th', 'Bölge'), h('th', 'Tür'), h('th', 'T min [K]'), h('th', 'T maks [K]'), h('th', 'T ort. [K]'), h('th', 'ΔT [K]')),
      rows.map(([r, x]) => h('tr', h('td.mono', r.name), h('td', r.kind === 'solid' ? 'katı' : 'akışkan'),
        h('td.num', x ? fmt(x.min, 5) : '—'), h('td.num', x ? fmt(x.max, 5) : '—'), h('td.num', x ? fmt(x.mean, 5) : '—'),
        h('td.num', x ? fmt(x.max - x.min, 4) : '—')))));
    out.appendChild(h('div.faint', `t = ${t}. Ortalama, hücre değerlerinin ağırlıksız ortalamasıdır. Yüzeylerden geçen ısı için postProcess fonksiyonu "wallHeatFlux" kullanılabilir (seçili bölgede çalışır).`));
  };
  sec.body.append(h('div.btn-row', btn('Hesapla', run, { small: true, icon: 'list' })), out);
  run().catch(() => {});
  return sec;
}

function exportSection() {
  const sec = section('Dışa aktar', { open: false });
  sec.body.append(h('div.btn-row',
    btn('VTK (son zaman)', () => runSteps([{ app: 'foamToVTK', args: ['-latestTime'] }], 'foamToVTK'), { small: true }),
    btn('VTK (tüm zamanlar)', () => runSteps([{ app: 'foamToVTK' }], 'foamToVTK'), { small: true }),
    btn('EnSight', () => runSteps([{ app: 'foamToEnsight' }], 'foamToEnsight'), { small: true }),
    btn('Ekran görüntüsü', async () => {
      const blob = await scene.v.screenshot({ scale: 2 });
      h('a', { href: URL.createObjectURL(blob), download: `myFoam-${Date.now()}.png` }).click();
    }, { small: true, icon: 'camera' }),
    btn('Sonuçları zip indir', () => window.open(api.zipUrl(S.case, 'results')), { small: true, icon: 'download' })),
  h('div.muted', 'VTK/EnSight çıktıları vaka klasöründe VTK/ ve EnSight/ altına yazılır; Windows\'taki ParaView ile açılabilir (Vaka → Explorer\'da aç).'));
  return sec;
}
