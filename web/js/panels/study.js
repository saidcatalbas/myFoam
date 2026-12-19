// Parametrik çalışma ve mesh bağımsızlığı (GCI): tanım, çalıştırma, ilerleme, sıralanabilir sonuç tablosu, CSV,
// parametreye göre grafik, varyantı etkin vaka olarak açma. Mantık sunucuda: server/study.py, server/ext_study.py.
import { api } from '../api.js';
import { S, openCase, scope } from '../store.js';
import { h, btn, iconBtn, section, toast, row, input, select, toggle, clear, badge, fmt, confirmDialog, modal, vecInput } from '../ui.js';
import { Plot } from '../plot.js';

// panel state survives re-renders (keyed by the open case)
const UI = { case: null, dir: null, editor: null, cols: null, sort: { key: null, dir: 1 }, plotX: null, plotY: null, gci: { metric: null, probe: null } };

const STATUS = {
  pending: ['bekliyor', ''], running: ['çalışıyor', 'info'], done: ['tamam', 'ok'], failed: ['başarısız', 'error'],
  stopped: ['durduruldu', 'warn'], interrupted: ['yarıda kaldı', 'warn'], idle: ['hazır', ''],
};
const KIND_OPTS = [
  ['bc', 'Sınır koşulu değeri (0/ alanı, yama)'],
  ['nu', 'Viskozite (ν / μ)'],
  ['chtPower', 'CHT ısı kaynağı gücü [W]'],
  ['mesh', 'Mesh hücre çarpanı (blockMesh)'],
  ['dict', 'Herhangi bir sözlük girdisi (dosya + anahtar yolu)'],
  ['cad', 'CAD parametresi (geometri)'],
];
const MODE_OPTS = [['number', 'sayı (son sayı değişir, birim korunur)'], ['magnitude', 'vektör büyüklüğü (yön korunur)'],
  ['x', 'vektörün x bileşeni'], ['y', 'vektörün y bileşeni'], ['z', 'vektörün z bileşeni'], ['raw', 'ham metin (değerin tamamı)']];
const LEVEL = { ok: 'ok-box', warn: 'warn-box', error: 'error-box', info: 'info-box' };

// ---- CAD parametresi: her değer birleşiminin geometrisi tarayıcıda üretilir (cad/genworker.js) ve yüklenir
// (/api/study/geometry). Üretim panelden bağımsız sürer; görünüm GEN.listeners ile güncellenir.
const GEN = { dir: null, running: false, done: 0, total: 0, label: '', error: null, cancel: false, uploaded: new Set(), listeners: new Set() };
const genNotify = () => GEN.listeners.forEach((f) => { try { f(); } catch (e) { console.warn(e); } });
/** Varyantların beklediği, henüz yüklenmemiş geometriler */
const missingGeoms = (st) => {
  const need = new Set((st.variants || []).map((v) => v.geom).filter(Boolean));
  return (st.geometries || []).filter((g) => need.has(g.id) && !g.ready);
};

const num = (x, d = 5) => (x == null || (typeof x === 'number' && !isFinite(x)) ? '—' : (typeof x === 'number' ? fmt(x, d) : String(x)));
const statusBadge = (s) => badge((STATUS[s] || [s])[0], (STATUS[s] || [])[1] || '');

export default async function render(root, ctx) {
  const sc = scope();
  if (UI.case !== S.case) Object.assign(UI, { case: S.case, dir: null, editor: null, cols: null, plotX: null, plotY: null, gci: { metric: null, probe: null } });
  let list;
  try {
    list = await api.get('study/list', { case: S.case });
  } catch (e) {
    root.appendChild(h('div.error-box', e.message));
    return undefined;
  }
  const studies = list.studies;
  const isVariant = Boolean(list.variantOf);
  if (UI.dir && !studies.some((s) => s.dir === UI.dir)) UI.dir = null;
  if (!UI.dir) UI.dir = (list.variantOf && list.variantOf.study) || (studies[0] && studies[0].dir) || null;

  if (!isVariant) {
    ctx.head.append(
      btn('Parametrik', () => { UI.editor = newEditor('param'); ctx.rerender(); }, { small: true, icon: 'plus', title: 'Yeni parametrik çalışma' }),
      btn('Mesh bağımsızlığı', () => { UI.editor = newEditor('gci'); ctx.rerender(); }, { small: true, icon: 'grid', title: 'Yeni mesh bağımsızlığı (GCI) çalışması' }));
  }

  const disposers = [];
  if (UI.editor) {
    root.appendChild(await editorView(UI.editor, ctx));
  } else if (!studies.length) {
    root.appendChild(h('div.info-box',
      'Parametrik çalışma: açık vakanın bir ya da birkaç değerini (giriş hızı, viskozite, CHT ısı gücü, mesh yoğunluğu ya da herhangi bir sözlük girdisi) bir değer listesiyle değiştirip her varyantı ayrı bir vaka olarak çözer ve sonuçları tek tabloda toplar. ',
      'Mesh bağımsızlığı: sistematik olarak inceltilmiş en az üç mesh üretip çözer ve Celik ve ark. (2008) yöntemiyle ızgara yakınsama indeksini (GCI) hesaplar. ',
      'Varyantlar vakanın yanındaki bir çalışma klasörüne kopyalanır; açık vakanız değişmez.'));
    root.appendChild(isVariant ? h('div.muted', 'Bu vaka bir çalışma varyantı; yeni çalışmayı temel vaka üzerinde tanımlayın.')
      : h('div.btn-row',
        btn('Yeni parametrik çalışma', () => { UI.editor = newEditor('param'); ctx.rerender(); }, { primary: true, icon: 'plus' }),
        btn('Yeni mesh bağımsızlığı (GCI)', () => { UI.editor = newEditor('gci'); ctx.rerender(); }, { icon: 'grid' })));
  }
  if (UI.dir && !UI.editor) {
    if (studies.length > 1) {
      root.appendChild(h('div.form', row('Çalışma', select(studies.map((s) => [s.dir, `${s.name} · ${s.kind === 'gci' ? 'GCI' : 'parametrik'} · ${s.nDone}/${s.nVariants}`]),
        UI.dir, (v) => { UI.dir = v; ctx.rerender(); }))));
    }
    const view = h('div.stack.study-view');
    root.appendChild(view);
    disposers.push(await studyView(view, ctx, list.variantOf));
  }
  return () => { disposers.forEach((d) => d && d()); sc.dispose(); };
}

// =====================================================================================================================
// study view
// =====================================================================================================================
async function studyView(root, ctx, variantOf) {
  let st;
  let plot = null;
  let gplot = null;
  let timer = null;
  let lastDone = -1;
  const headBox = h('div.stack');
  const ctlBox = h('div.stack');
  const tableBox = h('div.stack');
  const plotSec = section('Grafik: büyüklük – parametre', { open: true });
  const gciSec = section('Mesh bağımsızlığı (GCI, Celik ve ark. 2008)', { open: true });
  const ptSec = section('Nokta ölçümleri', { open: false });
  root.append(headBox, ctlBox, section('Varyantlar ve sonuçlar', {}, tableBox));

  async function load() {
    st = await api.get('study', { dir: UI.dir });
    return st;
  }
  try { await load(); } catch (e) { root.appendChild(h('div.error-box', e.message)); return null; }
  root.append(gciSec, plotSec, ptSec);

  const running = () => st.live && st.live.running;
  // GCI also for a one-parameter study whose variants use different meshes (e.g. a blockMesh cell width varied
  // through a dictionary parameter): at least three finished variants with distinct cell counts
  const gciAble = () => st.kind === 'gci' || ((st.params || []).length === 1
    && new Set(st.variants.filter((v) => v.status === 'done' && v.results).map((v) => v.results.metrics['mesh:nCells'])).size >= 3);
  const variantsDone = () => st.variants.filter((v) => v.status === 'done').length;

  function drawHead() {
    clear(headBox);
    if (variantOf) {
      const v = st.variants.find((x) => x.id === variantOf.id);
      headBox.appendChild(h('div.info-box', `Etkin vaka bu çalışmanın bir varyantı${v ? ` (${v.label})` : ''}. `,
        btn('Temel vakayı aç', async () => { await openCase(st.base); ctx.rerender(); }, { small: true, icon: 'folder' })));
    }
    const kindTxt = st.kind === 'gci' ? 'Mesh bağımsızlığı (GCI)' : (st.mode === 'oat' ? 'Parametrik · tek tek (OAT)' : 'Parametrik · tam faktöriyel');
    const n = st.variants.length;
    const done = variantsDone();
    const failed = st.variants.filter((v) => v.status === 'failed').length;
    const miss = missingGeoms(st).length;
    const nGeom = (st.geometries || []).length;
    // üretim sürerken st'deki hazır bayrakları eskidir: bu turda yüklenenler de sayılır
    const nReady = (st.geometries || []).filter((g) => g.ready || (GEN.dir === st.dir && GEN.uploaded.has(g.id))).length;
    headBox.appendChild(h('div.kv',
      h('span', 'Çalışma'), h('span', st.name),
      h('span', 'Tür'), h('span', kindTxt),
      h('span', 'Temel vaka'), h('span', h('a', { href: '#', onclick: async (e) => { e.preventDefault(); await openCase(st.base); ctx.rerender(); } }, st.baseName)),
      h('span', 'Klasör'), h('span.mono', { dataset: { i18nSkip: '' } }, st.dir),
      h('span', 'Durum'), h('span', miss && !running() ? badge('geometri bekleniyor', 'warn') : statusBadge(st.status), ` ${done}/${n} tamam`, failed ? ` · ${failed} başarısız` : ''),
      ...(nGeom ? [h('span', 'Geometri'), h('span', `${nReady}/${nGeom} hazır (her CAD değer birleşimi için bir geometri)`)] : []),
      ...(st.params || []).flatMap((p) => [h('span', p.label), h('span', (p.values || []).map((x) => num(x)).join(', ') + (p.baseValue != null ? `  (temel: ${num(p.baseValue)})` : ''))]),
      ...(st.gci ? [h('span', 'İnceltme'), h('span', `r = ${st.gci.ratio}, ${st.gci.n} mesh, mevcut mesh ${({ fine: 'en ince', medium: 'orta', coarse: 'en kaba' })[st.gci.base]}${st.gci.meshKind === 'snappy' ? ' · snappyHexMesh: arka plan mesh\'i ölçeklenir, inceltme seviyeleri korunur' : ''}`)] : []),
    ));
    const pct = n ? (100 * st.variants.filter((v) => ['done', 'failed', 'stopped'].includes(v.status)).length) / n : 0;
    headBox.appendChild(h('div.progress' + (done === n ? '.ok' : ''), h('div', { style: { width: pct.toFixed(1) + '%' } })));
    if (GEN.running && GEN.dir === st.dir) {
      headBox.appendChild(h('div.hstack', h('span.muted', `Geometri ${Math.min(GEN.done + 1, GEN.total)} / ${GEN.total}`), GEN.label ? h('span.faint', GEN.label) : null));
      headBox.appendChild(h('div.progress', h('div', { style: { width: (100 * GEN.done / Math.max(1, GEN.total)).toFixed(1) + '%' } })));
    } else if (GEN.error && GEN.dir === st.dir && miss) {
      headBox.appendChild(h('div.error-box', `Geometri üretimi durdu — ${GEN.error}`));
    }
    if (st.error) headBox.appendChild(h('div.error-box', st.error));
  }

  function drawControls() {
    clear(ctlBox);
    const left = st.variants.filter((v) => ['pending', 'interrupted'].includes(v.status)).length;
    const bad = st.variants.filter((v) => ['failed', 'stopped'].includes(v.status)).length;
    let par = st.parallel || 1;
    const run = async (body) => {
      try {
        st = await api.post('study/run', { dir: st.dir, parallel: par, ...body });
        toast('Çalışma başlatıldı: varyantlar iş olarak sıraya alındı', 'info', 2500);
        refresh(true);
      } catch (e) { toast(e.message, 'error', 8000); }
    };
    const miss = missingGeoms(st).length;
    if (GEN.running && GEN.dir === st.dir) {
      ctlBox.appendChild(h('div.btn-row', btn('Geometri üretimini durdur', () => { GEN.cancel = true; genNotify(); }, { icon: 'stop', small: true, disabled: GEN.cancel })));
      return;
    }
    if (miss && !running()) {
      ctlBox.appendChild(h('div.warn-box', `${miss} geometri bekleniyor: varyantlar çalıştırılmadan önce CAD modelinden üretilip yüklenmeli.`));
    }
    ctlBox.appendChild(h('div.btn-row',
      miss && !running() ? btn('Geometriyi yeniden üret', () => generateGeometries(st), { primary: true, icon: 'refresh', title: 'Eksik geometrileri CAD modelinden (her değer birleşimi için) yeniden üretip yükler', disabled: GEN.running }) : null,
      running() ? btn('Durdur (yaz ve dur)', async () => { await api.post('study/stop', { dir: st.dir, mode: 'write' }); toast('Durduruluyor: çalışan varyantlar son durumu yazıp duracak', 'warn'); refresh(true); }, { icon: 'stop', danger: true })
        : (left ? btn(st.status === 'idle' && left === st.variants.length ? 'Çalıştır' : 'Devam et', () => run({}), { primary: !miss, icon: 'play', title: 'Bekleyen ve yarıda kalan varyantları çalıştırır', disabled: Boolean(miss) }) : null),
      running() ? btn('Öldür', async () => { await api.post('study/stop', { dir: st.dir, mode: 'kill' }); refresh(true); }, { icon: 'x', small: true }) : null,
      !running() && bad ? btn('Başarısızları yeniden çalıştır', () => run({ only: st.variants.filter((v) => ['failed', 'stopped'].includes(v.status)).map((v) => v.id) }), { icon: 'refresh', small: true }) : null,
      !running() && !left && !bad ? btn('Tümünü yeniden çalıştır', async () => {
        if (await confirmDialog('Tüm varyantların sonuçları silinip yeniden çözülecek. Devam?', { ok: 'Yeniden çalıştır' })) run({ rerun: true });
      }, { icon: 'refresh', small: true }) : null,
      h('label.hstack', { title: 'Aynı anda çözülen varyant sayısı (her biri ayrı bir iş). Çekirdek sayısını aşmayın.' }, h('span.muted', 'Aynı anda'),
        input(String(par), (v) => { par = Math.max(1, Math.min(8, parseInt(v, 10) || 1)); }, { type: 'number', cls: 'num study-par' })),
      h('span.grow'),
      !running() ? iconBtn('refresh', 'Sonuçları varyant klasörlerinden yeniden topla', async () => {
        try { st = await api.post('study/collect', { dir: st.dir }); drawAll(true); toast('Sonuçlar yeniden toplandı', 'ok'); } catch (e) { toast(e.message, 'error'); }
      }) : null,
      !running() ? iconBtn('copy', 'Bu tanımla yeni çalışma', () => { UI.editor = editorFrom(st); ctx.rerender(); }) : null,
      !running() ? iconBtn('trash', 'Çalışmayı sil (klasör çöpe taşınır)', async () => {
        if (!await confirmDialog(`"${st.name}" çalışması ve ${st.variants.length} varyant klasörü çöpe taşınacak. Devam?`, { danger: true, ok: 'Çöpe taşı' })) return;
        try { await api.post('study/delete', { dir: st.dir }); UI.dir = null; toast('Çalışma çöpe taşındı', 'ok'); ctx.rerender(); } catch (e) { toast(e.message, 'error'); }
      }, { cls: 'danger-ic' }) : null,
    ));
  }

  // ---- results table
  function metricKeys() { return Object.keys(st.metricsMeta || {}); }
  function defaultCols() {
    // prefer quantities every finished variant has (a value missing on some meshes is a poor default column)
    const withRes = st.variants.filter((v) => v.results && v.results.metrics);
    const keys = metricKeys().filter((k) => withRes.every((v) => v.results.metrics[k] != null));
    const pref = ['eng:dp_static', 'eng:Cd', 'eng:Cl', 'eng:Cd_p', 'field:T:max', 'field:U:max', 'mesh:nCells', 'res:p', 'res:Ux', 'run:wall'];
    const out = keys.filter((k) => k.startsWith('pt:'));
    for (const k of pref) if (keys.includes(k) && out.length < 6) out.push(k);
    return out;
  }
  function cols() {
    if (!UI.cols || UI.cols.dir !== st.dir) UI.cols = { dir: st.dir, keys: null };
    if (!UI.cols.keys) { const d = defaultCols(); if (d.length) UI.cols.keys = d; }
    return (UI.cols.keys || []).filter((k) => st.metricsMeta && st.metricsMeta[k]);
  }
  const mlabel = (k) => { const m = (st.metricsMeta || {})[k]; return m ? m.label + (m.unit && m.unit !== '-' ? ` [${m.unit}]` : '') : k; };
  const mval = (v, k) => (((v.results || {}).metrics || {})[k]);
  const pval = (v, p) => (p.id in (v.values || {}) ? v.values[p.id] : p.baseValue);

  function drawTable() {
    clear(tableBox);
    const params = st.params || [];
    const mk = cols();
    const heads = [
      { key: '#name', label: 'Varyant' },
      ...params.map((p) => ({ key: 'p:' + p.id, label: p.label })),
      ...(st.kind === 'gci' ? [{ key: '#factor', label: 'çarpan' }] : []),
      { key: '#status', label: 'Durum' },
      { key: '#verdict', label: 'Yakınsama' },
      ...mk.map((k) => ({ key: k, label: mlabel(k) })),
      { key: '#act', label: '' },
    ];
    const valueOf = (v, key) => {
      if (key === '#name') return v.label || v.dir;
      if (key === '#factor') return v.factor;
      if (key === '#status') return v.status;
      if (key === '#verdict') return ((v.results || {}).convergence || {}).verdict || '';
      if (key.startsWith('p:')) { const p = params.find((x) => 'p:' + x.id === key); return p ? pval(v, p) : null; }
      return mval(v, key);
    };
    let rows = st.variants.slice();
    if (UI.sort.key && heads.some((x) => x.key === UI.sort.key)) {
      const k = UI.sort.key;
      rows.sort((a, b) => {
        const x = valueOf(a, k);
        const y = valueOf(b, k);
        if (x == null && y == null) return 0;
        if (x == null) return 1;
        if (y == null) return -1;
        return (typeof x === 'number' && typeof y === 'number' ? x - y : String(x).localeCompare(String(y), 'tr')) * UI.sort.dir;
      });
    }
    const th = (c) => {
      if (c.key === '#act') return h('th', '');
      const on = UI.sort.key === c.key;
      return h('th.sortable', { title: 'Sırala', onclick: () => { UI.sort = { key: c.key, dir: on ? -UI.sort.dir : 1 }; drawTable(); } },
        c.label, on ? (UI.sort.dir > 0 ? ' ▲' : ' ▼') : '');
    };
    const trs = rows.map((v) => {
      const res = v.results || {};
      const cv = res.convergence;
      const ji = v.jobInfo;
      let stat = statusBadge(v.status);
      if (v.status === 'running' && ji) {
        const pct = ji.endTime && ji.lastTime != null ? Math.max(0, Math.min(100, 100 * (ji.lastTime - (ji.startTime || 0)) / (ji.endTime - (ji.startTime || 0)))) : null;
        stat = h('span.hstack', stat, h('span.faint', `${ji.step || ''}${pct != null ? ` · %${pct.toFixed(0)}` : ''}`));
      }
      const notes = [...(v.notes || []), v.error ? 'Hata: ' + v.error : null, res.warning, res.engError ? 'Mühendislik özeti: ' + res.engError : null].filter(Boolean);
      return h('tr', { class: v.status === 'failed' ? 'study-failed' : '' },
        h('td.mono', { title: [v.dir, ...notes].join('\n') }, v.label || v.dir, notes.length ? h('span.study-note', ' ⓘ') : null),
        ...params.map((p) => h('td.num', { class: p.id in (v.values || {}) ? '' : 'faint' }, num(pval(v, p)))),
        ...(st.kind === 'gci' ? [h('td.num', num(v.factor, 4))] : []),
        h('td', stat),
        h('td', cv ? h('span.badge', { class: cv.level === 'ok' ? 'ok' : cv.level === 'error' ? 'error' : cv.level === 'warn' ? 'warn' : 'info', title: cv.text }, verdictLabel(cv.verdict)) : '—'),
        ...mk.map((k) => h('td.num', num(mval(v, k)))),
        h('td.study-act', v.exists ? iconBtn('folder', 'Bu varyantı etkin vaka olarak aç', async () => {
          await openCase(v.path);
          toast(`Etkin vaka: ${v.dir}`, 'ok', 2500);
          ctx.rerender();
        }) : null,
        v.exists && !running() && v.status !== 'running' ? iconBtn('play', 'Bu varyantı yeniden çalıştır', async () => {
          try { st = await api.post('study/run', { dir: st.dir, only: [v.id] }); refresh(true); } catch (e) { toast(e.message, 'error'); }
        }) : null));
    });
    tableBox.append(
      h('div.btn-row',
        btn('Sütunlar', () => chooseCols(), { small: true, icon: 'list', title: 'Tabloda gösterilecek büyüklükler' }),
        btn('CSV', () => exportCsv(), { small: true, icon: 'download' }),
        h('span.grow'),
        h('span.faint', 'Başlığa tıklayarak sıralayın; ⓘ işaretli satırlarda not var (üzerine gelin).')),
      h('div.tbl-scroll', h('table.tbl.study-tbl', h('tr', heads.map(th)), trs)));
    if (!metricKeys().length && variantsDone() === 0) tableBox.appendChild(h('div.muted', 'Sonuçlar varyantlar bittikçe burada görünür.'));
  }

  function chooseCols() {
    const meta = st.metricsMeta || {};
    const sel = new Set(cols());
    const groups = {};
    for (const [k, m] of Object.entries(meta)) (groups[m.group] = groups[m.group] || []).push([k, m]);
    const body = h('div.stack.study-cols');
    for (const [g, items] of Object.entries(groups)) {
      body.appendChild(h('div.form-heading', g));
      body.appendChild(h('div.study-colgrid', items.map(([k, m]) => h('label.hstack', toggle(sel.has(k), (on) => { if (on) sel.add(k); else sel.delete(k); }),
        h('span', m.label + (m.unit && m.unit !== '-' ? ` [${m.unit}]` : ''))))));
    }
    if (!Object.keys(meta).length) body.appendChild(h('div.muted', 'Henüz sonuç yok.'));
    modal({ title: 'Tablo sütunları', body, width: '620px', actions: [{ label: 'Vazgeç' }, { label: 'Uygula', primary: true, onClick: () => { UI.cols = { dir: st.dir, keys: [...sel] }; drawTable(); } }] });
  }

  function exportCsv() {
    const params = st.params || [];
    const keys = metricKeys();
    const head = ['varyant', 'klasor', ...params.map((p) => p.label), ...(st.kind === 'gci' ? ['carpan'] : []), 'durum', 'yakinsama', ...keys.map(mlabel)];
    const L = [head];
    for (const v of st.variants) {
      L.push([v.label, v.dir, ...params.map((p) => pval(v, p)), ...(st.kind === 'gci' ? [v.factor] : []), v.status,
        ((v.results || {}).convergence || {}).verdict || '', ...keys.map((k) => mval(v, k))]);
    }
    const csv = L.map((r) => r.map((x) => (x == null ? '' : /[",;\n]/.test(String(x)) ? `"${String(x).replace(/"/g, '""')}"` : x)).join(',')).join('\n');
    const a = h('a', { href: URL.createObjectURL(new Blob(['﻿' + csv], { type: 'text/csv;charset=utf-8' })), download: `${st.name}.csv` });
    a.click();
  }

  // ---- plot metric vs parameter
  function drawPlot() {
    clear(plotSec.body);
    if (plot) { plot.dispose(); plot = null; }
    const params = st.params || [];
    const keys = metricKeys();
    if (!keys.length) { plotSec.body.appendChild(h('div.muted', 'Grafik için tamamlanmış varyant gerekir.')); return; }
    const xopts = [...params.map((p) => ['p:' + p.id, p.label]), ...(st.kind === 'gci' ? [['#factor', 'mesh çarpanı']] : []),
      ...keys.map((k) => [k, mlabel(k)])];
    if (!UI.plotX || !xopts.some((o) => o[0] === UI.plotX)) UI.plotX = xopts[0][0];
    if (!UI.plotY || !keys.includes(UI.plotY)) UI.plotY = cols()[0] || keys[0];
    const box = h('div.plot-box');
    plotSec.body.append(h('div.form',
      row('Yatay eksen', select(xopts, UI.plotX, (v) => { UI.plotX = v; drawPlot(); })),
      row('Dikey eksen', select(keys.map((k) => [k, mlabel(k)]), UI.plotY, (v) => { UI.plotY = v; drawPlot(); }))), box);
    const xOf = (v) => {
      if (UI.plotX === '#factor') return v.factor;
      if (UI.plotX.startsWith('p:')) { const p = params.find((x) => 'p:' + x.id === UI.plotX); return p ? pval(v, p) : null; }
      return mval(v, UI.plotX);
    };
    // factorial studies: one curve per combination of the other parameters
    const others = UI.plotX.startsWith('p:') ? params.filter((p) => 'p:' + p.id !== UI.plotX && st.mode !== 'oat') : [];
    const groups = new Map();
    for (const v of st.variants) {
      const x = xOf(v);
      const y = mval(v, UI.plotY);
      if (typeof x !== 'number' || typeof y !== 'number') continue;
      if (st.mode === 'oat' && UI.plotX.startsWith('p:')) {
        const pid = UI.plotX.slice(2);
        const changed = Object.keys(v.values || {});
        if (changed.length && !(changed.length === 1 && changed[0] === pid)) continue;     // OAT: only this parameter's line (+ baseline)
      }
      const g = others.map((p) => `${p.short}=${num(pval(v, p), 4)}`).join(', ') || mlabel(UI.plotY);
      if (!groups.has(g)) groups.set(g, []);
      groups.get(g).push([x, y]);
    }
    plot = new Plot(box, { title: '', xLabel: xopts.find((o) => o[0] === UI.plotX)[1], yLabel: mlabel(UI.plotY) });
    plot.setSeries([...groups.entries()].map(([name, pts]) => {
      pts.sort((a, b) => a[0] - b[0]);
      return { name, x: pts.map((p) => p[0]), y: pts.map((p) => p[1]), width: 2 };
    }));
    if (![...groups.values()].some((g) => g.length)) plotSec.body.appendChild(h('div.muted', 'Seçilen büyüklük için sayısal değer yok.'));
  }

  // ---- GCI
  function drawGci() {
    gciSec.style.display = gciAble() ? '' : 'none';
    if (!gciAble()) return;
    clear(gciSec.body);
    if (gplot) { gplot.dispose(); gplot = null; }
    const keys = metricKeys();
    const g = UI.gci;
    if (!g.metric) g.metric = keys.find((k) => k.startsWith('pt:')) || (keys.includes('eng:dp_static') ? 'eng:dp_static' : null) || keys.find((k) => k.startsWith('fo:')) || (keys.includes('field:U:max') ? 'field:U:max' : '#probe');
    if (!g.probe) g.probe = { field: 'U', comp: 'x', point: '' };
    const out = h('div.stack');
    const probeRow = h('div.form', { style: { display: g.metric === '#probe' ? '' : 'none' } },
      row('Alan', input(g.probe.field, (v) => { g.probe.field = v.trim(); }, { cls: 'mono' })),
      row('Bileşen', select([['mag', 'büyüklük'], ['x', 'x'], ['y', 'y'], ['z', 'z'], ['', 'skaler']], g.probe.comp, (v) => { g.probe.comp = v; })),
      row('Nokta (x y z)', vecInput(g.probe.point, (v) => { g.probe.point = v; }), 'Değer, en yakın 12 hücre merkezine doğrusal en küçük kareler uyumuyla bulunur (her mesh\'te aynı noktada, ikinci mertebeden doğru).'));
    gciSec.body.append(
      h('div.muted', 'GCI, en ince üç mesh için hesaplanır: h = (V/N)^(1/3) (2B: (A/N)^(1/2)), görünür mertebe p sabit nokta yinelemesiyle, φ_ext, e_a, e_ext ve GCI_ince = 1.25·e_a/(r^p − 1). Bir büyüklük seçin.'),
      h('div.form', row('Büyüklük', select([...keys.map((k) => [k, mlabel(k)]), ['#probe', 'Bir noktadaki alan değeri…']], g.metric, (v) => { g.metric = v; probeRow.style.display = v === '#probe' ? '' : 'none'; }))),
      probeRow,
      h('div.btn-row', btn('GCI hesapla', compute, { small: true, primary: true, icon: 'sigma' })),
      out);
    async function compute() {
      clear(out);
      if (gplot) { gplot.dispose(); gplot = null; }
      const body = { dir: st.dir };
      if (g.metric === '#probe') {
        const pt = (String(g.probe.point).match(/-?[\d.]+(?:e[-+]?\d+)?/gi) || []).map(Number);
        if (pt.length !== 3) { toast('Nokta için üç koordinat girin', 'warn'); return; }
        body.probe = { field: g.probe.field || 'U', comp: g.probe.comp, point: pt };
      } else body.metric = g.metric;
      let r;
      try { r = await api.post('study/gci', body); } catch (e) { toast(e.message, 'error', 8000); return; }
      out.appendChild(h('div.tbl-scroll', h('table.tbl',
        h('tr', h('th', 'Mesh'), h('th', 'çarpan'), h('th', 'N (hücre)'), h('th', 'h [m]'), h('th', 'φ')),
        r.meshes.map((m, i) => h('tr', h('td.mono', `${m.label || m.dir}${i < 3 ? `  (${i + 1})` : ''}`), h('td.num', num(m.factor, 4)), h('td.num', String(m.N)), h('td.num', num(m.h, 5)), h('td.num', num(m.phi, 7)))))));
      if (r.error) { out.appendChild(h('div.warn-box', r.error)); return; }
      const G = r.gci;
      out.appendChild(h('div', { class: LEVEL[G.level] || 'info-box' }, G.text));
      const pc = (x) => (x == null ? '—' : (100 * x).toPrecision(3) + ' %');
      out.appendChild(h('div.tbl-scroll', h('table.tbl.study-gci',
        h('tr', h('th', 'Büyüklük'), h('th', 'Değer')),
        [['r21 = h2/h1', num(G.r21, 4)], ['r32 = h3/h2', num(G.r32, 4)], ['φ1 / φ2 / φ3', `${num(G.phi[0], 6)} / ${num(G.phi[1], 6)} / ${num(G.phi[2], 6)}`],
          ['ε21 = φ2 − φ1, ε32 = φ3 − φ2', `${num(G.eps21, 4)}, ${num(G.eps32, 4)}`], ['yakınsama türü (R = ε21/ε32)', `${convLabel(G.type)}${G.R != null ? ` (R = ${num(G.R, 3)})` : ''}`],
          ['görünür mertebe p', num(G.p, 4)], ['φ_ext (Richardson)', num(G.phi_ext21, 7)], ['e_a21 (yaklaşık bağıl hata)', pc(G.ea21)],
          ['e_ext21 (ekstrapole bağıl hata)', pc(G.eext21)], [h('b', 'GCI_ince 21'), h('b', pc(G.gci21))], ['GCI 32', pc(G.gci32)],
          ['asimptotik oran GCI32/(r21^p·GCI21)', num(G.asymptotic, 4)]].map(([a, b]) => h('tr', h('td', a), h('td.num', b))))));
      for (const w of G.warnings || []) out.appendChild(h('div.faint', w));
      if (r.gciCoarse) out.appendChild(h('div.faint', `Kaba üçlü (${r.gciCoarse.meshes.join(', ')}): ${r.gciCoarse.text}`));
      const box = h('div.plot-box');
      out.appendChild(box);
      const pts = r.meshes.filter((m) => typeof m.phi === 'number').map((m) => [m.h, m.phi]).sort((a, b) => a[0] - b[0]);
      gplot = new Plot(box, { title: '', xLabel: 'h [m]', yLabel: r.probe ? r.probe.label : mlabel(r.metric) });
      gplot.setSeries([{ name: 'φ(h)', x: pts.map((p) => p[0]), y: pts.map((p) => p[1]), width: 2 }]);
      if (G.phi_ext21 != null) gplot.addHLine(G.phi_ext21, 'φ_ext', 'var(--ok)');
    }
    if (variantsDone() >= 3 && g.metric !== '#probe') compute();
    else if (variantsDone() < 3) out.appendChild(h('div.muted', 'GCI için en az üç mesh tamamlanmalı.'));
  }

  // ---- point measurements (re-collected from the variant folders)
  function drawPoints() {
    clear(ptSec.body);
    const pts = (st.points || []).map((p) => ({ field: p.field, comp: p.comp, point: `(${p.point.join(' ')})`, region: p.region || '' }));
    const listBox = h('div.stack');
    const draw = () => {
      clear(listBox);
      pts.forEach((p, i) => listBox.appendChild(h('div.hstack.study-pt',
        input(p.field, (v) => { p.field = v.trim(); }, { cls: 'mono study-ptf', placeholder: 'alan' }),
        select([['mag', '|·|'], ['x', 'x'], ['y', 'y'], ['z', 'z'], ['', 'skaler']], p.comp, (v) => { p.comp = v; }),
        vecInput(p.point, (v) => { p.point = v; }),
        iconBtn('trash', 'Kaldır', () => { pts.splice(i, 1); draw(); }))));
    };
    draw();
    ptSec.body.append(
      h('div.muted', 'Her varyantta (ve her mesh\'te) aynı noktadaki alan değeri tabloya ve GCI\'ye bir büyüklük olarak eklenir.'),
      listBox,
      h('div.btn-row',
        btn('Nokta ekle', () => { pts.push({ field: 'U', comp: 'mag', point: '(0 0 0)', region: '' }); draw(); }, { small: true, icon: 'plus' }),
        btn('Kaydet ve sonuçları yeniden topla', async () => {
          const body = pts.map((p) => ({ field: p.field, comp: p.comp, region: p.region, point: (String(p.point).match(/-?[\d.]+(?:e[-+]?\d+)?/gi) || []).map(Number) }));
          try { st = await api.post('study/collect', { dir: st.dir, points: body }); drawAll(true); toast('Nokta ölçümleri güncellendi', 'ok'); } catch (e) { toast(e.message, 'error', 8000); }
        }, { small: true, primary: true, icon: 'check', disabled: running() })));
  }

  function drawAll(analysis) {
    drawHead();
    drawControls();
    drawTable();
    const d = variantsDone();
    if (analysis || d !== lastDone) {
      lastDone = d;
      drawPlot();
      drawGci();
      drawPoints();
    }
  }

  let busy = false;
  async function refresh(force) {
    if (busy) return;
    busy = true;
    try {
      const wasRunning = running();
      await load();
      drawAll(force || (wasRunning && !running()));
    } catch (e) { console.warn(e); } finally { busy = false; }
    schedule();
  }
  function schedule() {
    clearTimeout(timer);
    const live = running() || st.variants.some((v) => v.status === 'running');
    if (live) timer = setTimeout(() => refresh(false), 1500);
  }
  // geometri üretimi: ilerlemede baş ve denetimler, bitince study.json yeniden okunur (hazır bayrakları)
  let genWas = GEN.running && GEN.dir === st.dir;
  const onGen = () => {
    if (GEN.dir !== st.dir) return;
    if (GEN.running) { genWas = true; drawHead(); drawControls(); } else if (genWas) { genWas = false; refresh(true); } else { drawHead(); drawControls(); }
  };
  GEN.listeners.add(onGen);
  drawAll(true);
  schedule();
  return () => { GEN.listeners.delete(onGen); clearTimeout(timer); timer = null; if (plot) plot.dispose(); if (gplot) gplot.dispose(); };
}

/**
 * Eksik geometrileri sırayla üret ve yükle. Bir birleşimde hata (işçi, paket ya da sunucu denetimi) üretimi durdurur:
 * mesaj birleşimi söyler ("D = 0.2: …"). thenRun: hepsi yüklenince çalışmayı bu eşzamanlılıkla başlat.
 */
async function generateGeometries(st, { thenRun = null } = {}) {
  if (GEN.running) { toast('Geometri üretimi zaten sürüyor', 'warn'); return false; }
  const todo = missingGeoms(st);
  if (!todo.length) return true;
  const cadp = (st.params || []).filter((p) => p.kind === 'cad');
  const combo = (g) => cadp.filter((p) => p.id in g.values).map((p) => `${p.name} = ${num(g.values[p.id])}`).join(', ');
  Object.assign(GEN, { dir: st.dir, running: true, done: 0, total: todo.length, label: '', error: null, cancel: false, uploaded: new Set() });
  genNotify();
  let w = null;
  try {
    // çalışma oluşturulurken dondurulan, temel vakaya gönderilmiş model (sonraki düzenlemeler girmez)
    const { model } = await api.get('study/cadmodel', { dir: st.dir });
    // içe aktarılan yüzeyler: işçiye ilk istekte bir kez
    const imports = [];
    for (const n of model.nodes || []) {
      const path = n.kind === 'import' && n.params && n.params.path;
      if (path && !imports.some(([x]) => x === path)) imports.push([path, await api.get('cad/surface', { case: st.base, path })]);
    }
    w = new Worker(new URL('../cad/genworker.js', import.meta.url), { type: 'module' });
    let seq = 0;
    const pending = new Map();
    w.onmessage = (e) => { const f = pending.get(e.data.id); if (f) { pending.delete(e.data.id); f(e.data); } };
    w.onerror = (e) => { e.preventDefault(); for (const f of pending.values()) f({ error: e.message || 'geometri işçisi açılamadı' }); pending.clear(); };
    const ask = (msg) => new Promise((res) => { const id = ++seq; pending.set(id, res); w.postMessage({ id, ...msg }); });
    const file = String(cadp[0].file || '').replace(/\.stl$/i, '');
    let first = true;
    for (const g of todo) {
      if (GEN.cancel) break;
      const c = combo(g);
      GEN.label = c;
      genNotify();
      const values = {};
      for (const p of cadp) if (p.id in g.values) values[p.name] = g.values[p.id];
      const r = await ask({ model, values, imports: first ? imports : [], file });
      first = false;
      if (r.error) throw new Error(`${c}: ${r.error}`);
      const pkg = r.pkg;
      if (pkg.errors.length) throw new Error(`${c}: ${pkg.errors.join(' · ')}`);
      for (const x of pkg.warnings) toast(`${c}: ${x}`, 'warn', 8000);
      if (pkg.info.nOpen || pkg.info.nNonManifold) {
        toast(`${c}: yüzey kapalı değil (${pkg.info.nOpen} açık, ${pkg.info.nNonManifold} manifold olmayan kenar); bu varyantın mesh'i başarısız olabilir`, 'warn', 9000);
      }
      try {
        await api.post('study/geometry', { study: st.dir, gid: g.id, package: { file: pkg.file, stl: pkg.stl, twoD: pkg.twoD, zones: pkg.zones } });
      } catch (e) { throw new Error(`${c}: ${e.message}`); }
      GEN.done++;
      GEN.uploaded.add(g.id);
      genNotify();
    }
  } catch (e) {
    GEN.error = e.message;
  } finally {
    if (w) w.terminate();
    GEN.running = false;
    GEN.label = '';
  }
  const ok = !GEN.error && !GEN.cancel;
  if (GEN.error) toast(`Geometri üretimi durdu — ${GEN.error}`, 'error', 12000);
  else if (GEN.cancel) toast('Geometri üretimi durduruldu', 'warn');
  else toast(`${GEN.done} geometri üretildi ve yüklendi`, 'ok');
  if (ok && thenRun) {
    try {
      await api.post('study/run', { dir: st.dir, parallel: thenRun });
      toast('Çalışma başlatıldı: varyantlar iş olarak sıraya alındı', 'info', 2500);
    } catch (e) { toast(e.message, 'error', 8000); }
  }
  genNotify();
  return ok;
}

function verdictLabel(v) {
  return ({ converged: 'yakınsadı', 'targets-met': 'hedefler sağlandı', 'not-converged': 'yakınsamadı', diverged: 'ıraksadı', transient: 'geçici', running: 'çalışıyor', unknown: '?' })[v] || v || '—';
}
function convLabel(t) {
  return ({ monotone: 'monoton yakınsama', oscillatory: 'salınımlı yakınsama', 'monotone-divergence': 'monoton ıraksama', 'oscillatory-divergence': 'salınımlı ıraksama', exact: 'değişim yok', 'fine-equal': 'ince mesh\'ler eşit' })[t] || t;
}

// =====================================================================================================================
// editor (new study)
// =====================================================================================================================
function newEditor(kind) {
  return { kind, name: '', mode: 'factorial', baseline: true, parallel: 1, np: 1, forces: true,
    params: kind === 'param' ? [{ kind: 'bc', values: '' }] : [], gci: { ratio: 1.5, n: 3, base: 'fine' }, points: [] };
}

function editorFrom(st) {
  const e = newEditor(st.kind);
  e.mode = st.mode || 'factorial';
  e.parallel = st.parallel || 1;
  e.np = st.np || 1;
  e.points = (st.points || []).map((p) => ({ field: p.field, comp: p.comp, region: p.region, point: `(${p.point.join(' ')})` }));
  if (st.gci) e.gci = { ratio: st.gci.ratio, n: st.gci.n, base: st.gci.base };
  e.params = (st.params || []).map((p) => ({ kind: p.kind, region: p.region || '', field: p.field, patch: p.patch, key: p.key, mode: p.mode,
    file: p.file, path: Array.isArray(p.path) ? p.path.join('/') : p.path, model: p.model, name: p.name, values: (p.values || []).join(', ') }));
  return e;
}

async function editorView(E, ctx) {
  const root = section(E.kind === 'gci' ? 'Yeni mesh bağımsızlığı çalışması (GCI)' : 'Yeni parametrik çalışma', {});
  const optsCache = new Map();
  const getOpts = async (region = '') => {
    if (!optsCache.has(region)) optsCache.set(region, await api.get('study/options', { case: S.case, region }).catch((e) => ({ error: e.message, fields: [], files: [] })));
    return optsCache.get(region);
  };
  const base = await getOpts('');
  const previewBox = h('div.stack');
  const cancel = () => { UI.editor = null; ctx.rerender(); };

  const body = () => ({
    case: S.case, kind: E.kind, name: E.name, mode: E.mode, baseline: E.baseline, parallel: E.parallel, np: E.np, forces: E.forces,
    gci: E.gci,
    params: E.params.map((p) => ({ kind: p.kind, region: p.region || undefined, field: p.field, patch: p.patch, key: p.key, mode: p.mode,
      file: p.kind === 'cad' ? undefined : p.file, path: p.path, model: p.model, name: p.name, values: p.values })),
    points: E.points.map((p) => ({ field: p.field, comp: p.comp, region: p.region, point: (String(p.point).match(/-?[\d.]+(?:e[-+]?\d+)?/gi) || []).map(Number) })),
  });

  async function preview() {
    clear(previewBox);
    try {
      const r = await api.post('study/preview', body());
      previewBox.appendChild(h('div.ok-box', r.geometries ? `${r.n} varyant oluşturulacak; ${r.geometries.length} geometri tarayıcıda üretilecek.` : `${r.n} varyant oluşturulacak.`));
      previewBox.appendChild(h('div.tbl-scroll', h('table.tbl',
        h('tr', h('th', 'Varyant'), h('th', 'Klasör'), r.kind === 'gci' || r.variants.some((v) => v.cellsEstimate) ? h('th', 'tahmini hücre') : null),
        r.variants.slice(0, 60).map((v) => h('tr', h('td', v.label), h('td.mono', v.dir), v.cellsEstimate ? h('td.num', String(v.cellsEstimate)) : null)))));
      if (r.n > 60) previewBox.appendChild(h('div.faint', `… ve ${r.n - 60} varyant daha`));
      return r;
    } catch (e) {
      previewBox.appendChild(h('div.error-box', e.message));
      return null;
    }
  }
  async function create(runNow) {
    try {
      const st = await api.post('study/create', body());
      UI.dir = st.dir;
      UI.editor = null;
      if (missingGeoms(st).length) {
        generateGeometries(st, { thenRun: runNow ? E.parallel : null });     // panelden bağımsız sürer
        toast(runNow ? 'Çalışma oluşturuldu; geometriler üretilince başlatılacak' : 'Çalışma oluşturuldu; geometriler üretiliyor', 'ok');
      } else {
        if (runNow) await api.post('study/run', { dir: st.dir, parallel: E.parallel });
        toast(runNow ? 'Çalışma oluşturuldu ve başlatıldı' : 'Çalışma oluşturuldu', 'ok');
      }
      ctx.rerender();
    } catch (e) { clear(previewBox); previewBox.appendChild(h('div.error-box', e.message)); }
  }

  if (base.error) root.body.appendChild(h('div.error-box', base.error));
  root.body.appendChild(h('div.form', row('Çalışma adı', input(E.name, (v) => { E.name = v; }, { placeholder: 'boş: klasör adı' }))));

  if (E.kind === 'gci') {
    const mk = base.meshKind;
    if (mk === 'imported') {
      root.body.appendChild(h('div.warn-box', 'Bu vakanın mesh\'i içe aktarılmış (blockMeshDict yok). Sistematik olarak inceltilmiş mesh\'ler otomatik üretilemez: mesh\'leri kendi mesh programınızda aynı oranla (r ≥ 1.3) üretip ayrı vakalarda çözün ve Karşılaştır panelini kullanın.'));
    } else if (base.blockMeshError) {
      root.body.appendChild(h('div.warn-box', 'blockMeshDict otomatik ölçeklenemiyor: ' + base.blockMeshError));
    } else {
      root.body.appendChild(h('div.info-box', mk === 'snappy'
        ? 'snappyHexMesh vakası: arka plan blockMesh hücre sayıları her yönde aynı oranla ölçeklenir; yüzey/bölge inceltme seviyeleri korunduğu için bütün mesh aynı oranla incelir. Katmanlar mutlak kalınlıkla (relativeSizes false) tanımlıysa sistematik değildir.'
        : `blockMesh: her bloğun hücre sayısı her yönde aynı oranla çarpılır, kademelendirme (grading) korunur${base.blockMesh && base.blockMesh.twoD ? '; 2B vakada tek hücreli yön değişmez' : ''}. Mevcut mesh: ${base.blockMesh ? base.blockMesh.cells : '?'} hücre.`));
    }
    root.body.appendChild(h('div.form',
      row('İnceltme oranı r', input(String(E.gci.ratio), (v) => { E.gci.ratio = Number(v) || 1.5; }, { type: 'number', cls: 'num' }), 'Mesh\'ler arasındaki temsili hücre boyutu oranı h_kaba/h_ince. Celik ve ark. (2008) r > 1.3 önerir; 3B\'de r = 1.5 hücre sayısını her adımda ~3.4 kat değiştirir.'),
      row('Mesh sayısı', select([[3, '3 (GCI için gerekli en az)'], [4, '4'], [5, '5']], E.gci.n, (v) => { E.gci.n = Number(v); })),
      row('Mevcut mesh', select([['fine', 'en ince — daha kaba mesh\'ler üretilir (hızlı)'], ['medium', 'orta — biri ince biri kaba'], ['coarse', 'en kaba — daha ince mesh\'ler üretilir (yavaş)']], E.gci.base, (v) => { E.gci.base = v; }))));
  } else {
    const plist = h('div.stack');
    const drawParams = async () => {
      clear(plist);
      for (const [i, p] of E.params.entries()) plist.appendChild(await paramCard(p, i));
    };
    const paramCard = async (p, i) => {
      const card = h('div.study-param');
      const ctl = h('div.form');
      const fill = async () => {
        clear(ctl);
        ctl.appendChild(row('Tür', select(KIND_OPTS, p.kind, (v) => { p.kind = v; p.mode = undefined; fill(); })));
        const chtRegions = base.cht || [];
        if (chtRegions.length && ['bc', 'nu', 'dict', 'chtPower'].includes(p.kind)) {
          const regs = p.kind === 'chtPower' ? chtRegions.filter((r) => r.kind === 'solid') : chtRegions;
          if (p.kind !== 'dict' && !regs.some((r) => r.name === p.region)) p.region = (regs[0] || {}).name || '';
          ctl.appendChild(row('Bölge', select([...(p.kind === 'dict' ? [['', '(genel)']] : []), ...regs.map((r) => [r.name, `${r.name} (${r.kind === 'solid' ? 'katı' : 'akışkan'})`])], p.region || '', (v) => { p.region = v; fill(); })));
        }
        const O = await getOpts(p.region || '');
        if (p.kind === 'bc') {
          const fields = O.fields || [];
          if (!fields.some((f) => f.name === p.field)) p.field = (fields.find((f) => f.name === 'U') || fields[0] || {}).name;
          const F = fields.find((f) => f.name === p.field);
          const patches = F ? Object.entries(F.patches).filter(([, x]) => Object.keys(x.keys).length) : [];
          if (!patches.some(([n]) => n === p.patch)) p.patch = (patches.find(([n]) => /inlet|in$|moving|lid/i.test(n)) || patches[0] || [])[0];
          const P = F && F.patches[p.patch];
          const keys = P ? Object.keys(P.keys) : [];
          if (!keys.includes(p.key)) p.key = keys.includes('value') ? 'value' : keys[0];
          const cur = P && P.keys[p.key];
          if (!p.mode) p.mode = cur && /\(\s*[-\d.eE+]+\s+[-\d.eE+]+\s+[-\d.eE+]+\s*\)/.test(cur) ? 'magnitude' : 'number';
          ctl.append(
            row('Alan', select(fields.map((f) => [f.name, f.name]), p.field, (v) => { p.field = v; p.patch = null; p.key = null; p.mode = undefined; fill(); })),
            row('Yama', select(patches.map(([n, x]) => [n, `${n} (${x.type || '?'})`]), p.patch, (v) => { p.patch = v; p.key = null; p.mode = undefined; fill(); })),
            row('Girdi', select(keys.map((k) => [k, k]), p.key, (v) => { p.key = v; p.mode = undefined; fill(); })),
            row('Biçim', select(MODE_OPTS, p.mode, (v) => { p.mode = v; })),
            h('div.faint', 'Mevcut değer: ', h('code', cur || '—')));
          if (!patches.length) ctl.appendChild(h('div.warn-box', 'Bu alanda sayısal değeri olan yama girdisi yok.'));
        } else if (p.kind === 'nu') {
          ctl.appendChild(O.viscosity ? h('div.faint', `${O.viscosity.file}: ${O.viscosity.path.join('/')} = `, h('code', O.viscosity.text))
            : h('div.warn-box', 'Viskozite girdisi bulunamadı; "Herhangi bir sözlük girdisi" türünü kullanın.'));
        } else if (p.kind === 'chtPower') {
          const r = (base.cht || []).find((x) => x.name === p.region);
          ctl.appendChild(r ? h('div.faint', `Mevcut ısı gücü: ${num(r.power)} W (system/${r.name}/fvOptions)`) : h('div.warn-box', 'Bu vakada katı bölge yok (CHT değil).'));
        } else if (p.kind === 'mesh') {
          ctl.appendChild(base.blockMesh ? h('div.faint', `Değerler her yöndeki hücre sayısının çarpanıdır (1 = mevcut, ${base.blockMesh.cells} hücre). Örnek: 0.5, 1, 2.`)
            : h('div.warn-box', base.blockMeshError || 'blockMeshDict yok.'));
        } else if (p.kind === 'cad') {
          const models = base.cad || [];
          if (!models.length) {
            ctl.appendChild(h('div.warn-box', 'Bu vakada adlı parametresi olan CAD modeli yok: CAD panelinde modele parametre ekleyin, ölçüleri parametreye bağlayın ve Mesh\'e gönderin.'));
          } else {
            if (!models.some((m) => m.model === p.model)) { p.model = models[0].model; p.name = undefined; }
            const M = models.find((m) => m.model === p.model);
            if (!M.params.some((q) => q.name === p.name)) p.name = M.params[0].name;
            ctl.append(...[
              row('Model', select(models.map((m) => [m.model, m.exported ? m.model : `${m.model} (gönderilmedi)`]), p.model, (v) => { p.model = v; p.name = undefined; fill(); })),
              row('Parametre', select(M.params.map((q) => [q.name, `${q.name} = ${q.expr}`]), p.name, (v) => { p.name = v; })),
              M.exported
                ? h('div.faint', `Her değer için model tarayıcıda yeniden üretilip ${M.exported}.stl yerine konur ve mesh yeniden kurulur: arka plan kutusu ile locationInMesh yeni geometriye uyar.`)
                : h('div.warn-box', 'Bu model vakaya henüz gönderilmedi: önce CAD panelinde Mesh\'e gönder\'e basın ve temel vakayı meshleyin.'),
              M.exported && M.changed
                ? h('div.warn-box', 'Model gönderildikten sonra değişti: geometriler temel vakaya gönderilen sürümden üretilir. Değişikliklerin girmesi için modeli yeniden gönderin ve temel vakayı yeniden meshleyin.')
                : null].filter(Boolean));
          }
        } else if (p.kind === 'dict') {
          const dl = 'study-files-' + i;
          const cur = h('div.faint');
          const check = async () => {
            if (!p.file || !p.path) { cur.textContent = ''; return; }
            try {
              const r = await api.post('study/entry', { case: S.case, file: p.file, path: p.path });
              cur.textContent = r.text != null ? `Mevcut değer: ${r.text}` : (r.keys && r.keys.length ? `Bu bir sözlük; alt girdiler: ${r.keys.slice(0, 12).join(', ')}` : 'Girdi bulunamadı');
              if (r.vector && !p.mode) p.mode = 'magnitude';
            } catch (e) { cur.textContent = e.message; }
          };
          ctl.append(
            h('datalist', { id: dl }, (O.files || []).map((f) => h('option', { value: f }))),
            row('Dosya', input(p.file || '', (v) => { p.file = v.trim(); check(); }, { list: dl, placeholder: 'system/fvSolution', cls: 'mono' })),
            row('Anahtar yolu', input(p.path || '', (v) => { p.path = v.trim(); check(); }, { placeholder: 'SIMPLE/nNonOrthogonalCorrectors', cls: 'mono' }), 'Sözlük içindeki yol, "/" ile ayrılır: ör. relaxationFactors/equations/U ya da boundaryField/inlet/value.'),
            row('Biçim', select(MODE_OPTS, p.mode || 'number', (v) => { p.mode = v; })),
            cur);
          check();
        }
        // values
        const vals = input(p.values, (v) => { p.values = v; }, { placeholder: 'ör. 0.5, 1, 1.5, 2', cls: 'mono' });
        const rg = { start: '', end: '', count: 5, log: false };
        ctl.append(
          row('Değerler', vals, 'Virgülle ayrılmış liste. Aralıktan üretmek için aşağıdaki satırı kullanın.'),
          h('div.hstack.study-range',
            h('span.muted', 'Aralık'),
            input('', (v) => { rg.start = v; }, { placeholder: 'başlangıç', cls: 'num' }),
            input('', (v) => { rg.end = v; }, { placeholder: 'bitiş', cls: 'num' }),
            input('5', (v) => { rg.count = parseInt(v, 10) || 2; }, { type: 'number', cls: 'num', placeholder: 'adet' }),
            h('label.hstack', toggle(false, (v) => { rg.log = v; }), h('span.muted', 'log')),
            btn('Üret', () => {
              const a = Number(rg.start);
              const b = Number(rg.end);
              const n = Math.max(1, Math.min(100, rg.count));
              if (!isFinite(a) || !isFinite(b) || rg.start === '' || rg.end === '') { toast('Başlangıç ve bitiş girin', 'warn'); return; }
              if (rg.log && (a <= 0 || b <= 0)) { toast('Logaritmik aralıkta değerler pozitif olmalı', 'warn'); return; }
              const out = [];
              for (let k = 0; k < n; k++) {
                const t = n === 1 ? 0 : k / (n - 1);
                out.push(+(rg.log ? a * Math.pow(b / a, t) : a + (b - a) * t).toPrecision(6));
              }
              p.values = out.join(', ');
              vals.value = p.values;
            }, { small: true })));
      };
      await fill();
      card.append(h('div.study-param-head', h('b', `Parametre ${i + 1}`), h('span.grow'),
        E.params.length > 1 ? iconBtn('trash', 'Parametreyi kaldır', () => { E.params.splice(i, 1); drawParams(); }) : null), ctl);
      return card;
    };
    await drawParams();
    root.body.append(plist,
      h('div.btn-row', btn('Parametre ekle', () => { E.params.push({ kind: 'bc', values: '' }); drawParams(); }, { small: true, icon: 'plus' })),
      h('div.form',
        row('Kombinasyon', select([['factorial', 'Tam faktöriyel — tüm değer kombinasyonları'], ['oat', 'Tek tek (OAT) — her parametre ayrı, diğerleri temel değerde']], E.mode, (v) => { E.mode = v; })),
        row('Temel vakayı da çöz (OAT)', toggle(E.baseline, (v) => { E.baseline = v; }), 'Tek tek modunda değişiklik yapılmamış bir varyant da çözülür (aynı koşullarda karşılaştırma için).')));
  }
  root.body.appendChild(h('div.form',
    row('Aynı anda çalışan varyant', input(String(E.parallel), (v) => { E.parallel = Math.max(1, Math.min(8, parseInt(v, 10) || 1)); }, { type: 'number', cls: 'num' }), 'Varsayılan 1: varyantlar sırayla çözülür. Her varyant ayrı bir iş olarak İşler listesinde görünür.'),
    row('Varyant başına işlemci (MPI)', input(String(E.np), (v) => { E.np = Math.max(1, parseInt(v, 10) || 1); }, { type: 'number', cls: 'num' }), '1: seri. >1: decomposePar → mpirun → reconstructPar.'),
    base.hasForcesDict ? row('OpenFOAM kuvvetleri (viskoz dahil)', toggle(E.forces, (v) => { E.forces = v; }), 'Temel vakada Mühendislik özetinden kurulmuş forces/forceCoeffs varsa her varyantın son zamanında çalıştırılır.') : null));
  root.body.append(
    h('div.btn-row.end',
      btn('Vazgeç', cancel, { small: true }),
      btn('Önizle', preview, { small: true, icon: 'eye' }),
      btn('Oluştur', () => create(false), { small: true, icon: 'check' }),
      btn('Oluştur ve çalıştır', () => create(true), { small: true, primary: true, icon: 'play' })),
    previewBox);
  return root;
}
