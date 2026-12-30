// myFoam — application shell
import { api, connectEvents } from './api.js';
import { S, on, emit, openCase, refreshSummary, refreshMesh, runningJob, regions, setRegion, isMultiRegion } from './store.js';
import { h, icon, iconBtn, btn, toast, modal, menu, splitter, clear, select, input, badge, flash, duration, fmt, ago, jobPercent, toggle as toggleCtl } from './ui.js';
import { initScene, loadBoundary, scene } from './scene.js';
import { LogView } from './logview.js';
import { navigate, validateCase, diagnoseJob } from './actions.js';
import { initI18n, setLang, getLang, LANGS } from './i18n.js';
import { tourButton } from './tour.js';
import { dictateButton, openDictateModal } from './ai.js';

const PANELS = [
  { id: 'case', label: 'Vaka', icon: 'folder', group: 'Hazırlık' },
  { id: 'cad', label: 'CAD', icon: 'cad', group: 'Hazırlık' },
  { id: 'geometry', label: 'Geometri', icon: 'cube', group: 'Hazırlık' },
  { id: 'mesh', label: 'Mesh', icon: 'grid', group: 'Hazırlık' },
  { id: 'zones', label: 'Bölgeler & İşlemler', icon: 'target', group: 'Hazırlık' },
  { id: 'regions', label: 'Çok Bölge (CHT)', icon: 'layers', group: 'Kurulum', cht: true },
  { id: 'physics', label: 'Fizik & Model', icon: 'flask', group: 'Kurulum' },
  { id: 'boundary', label: 'Sınır Koşulları', icon: 'boundary', group: 'Kurulum' },
  { id: 'initial', label: 'Başlangıç', icon: 'drop', group: 'Kurulum' },
  { id: 'schemes', label: 'Şemalar', icon: 'sigma', group: 'Sayısal' },
  { id: 'solution', label: 'Çözüm Ayarları', icon: 'cpu', group: 'Sayısal' },
  { id: 'control', label: 'Kontrol & FO', icon: 'clock', group: 'Sayısal' },
  { id: 'parallel', label: 'Paralel', icon: 'layers', group: 'Sayısal' },
  { id: 'run', label: 'Çalıştır', icon: 'play', group: 'Çözüm' },
  { id: 'study', label: 'Parametrik Çalışma', icon: 'list', group: 'Çözüm' },
  { id: 'remote', label: 'Uzak Çalıştırma', icon: 'link', group: 'Çözüm' },
  { id: 'results', label: 'Sonuçlar', icon: 'eye', group: 'Son işlem' },
  { id: 'post', label: 'Son İşlem Fonksiyonları', icon: 'wand', group: 'Son işlem' },
  { id: 'plots', label: 'Grafikler', icon: 'chart', group: 'Son işlem' },
  { id: 'compare', label: 'Karşılaştır', icon: 'copy', group: 'Son işlem' },
  { id: 'report', label: 'Rapor', icon: 'download', group: 'Son işlem' },
  { id: 'files', label: 'Dosyalar', icon: 'file', group: 'Araçlar' },
  { id: 'history', label: 'Geçmiş', icon: 'undo', group: 'Araçlar' },
  { id: 'validation', label: 'Doğrulama Vakaları', icon: 'check', group: 'Araçlar' },
  { id: 'dev', label: 'Derleyici', icon: 'code', group: 'Araçlar' },
  { id: 'diagnostics', label: 'Teşhis', icon: 'bug', group: 'Araçlar' },
];
const NEEDS_CASE = new Set(PANELS.map((p) => p.id).filter((x) => !['case', 'dev', 'validation'].includes(x)));
// panels that work on the active region of a multi-region (CHT) case: re-rendered when the region changes
const REGION_PANELS = new Set(['regions', 'physics', 'boundary', 'initial', 'schemes', 'solution']);
const MESH_APPS = /^(blockMesh|snappyHexMesh|.*ToFoam|transformPoints|renumberMesh|createPatch|extrudeMesh|refineMesh|mirrorMesh|splitMeshRegions|cartesianMesh|cartesian2DMesh|tetMesh|pMesh|stitchMesh|mergeMeshes|subsetMesh|createBaffles|polyDualMesh|collapseEdges|refineHexMesh|reconstructParMesh|rotateMesh|checkMesh|setsToZones|topoSet|autoPatch|extrude2DMesh|moveMesh|PDRblockMesh|foamyHexMesh)$/;

let current = null;
let currentDispose = null;
let logView = null;
let consoleJob = null;

async function boot() {
  const theme = localStorage.getItem('myfoam.theme') || 'light';
  document.documentElement.dataset.theme = theme;
  await initI18n();
  buildLayout();
  try {
    const [env, cat] = await Promise.all([api.get('env'), api.get('catalog')]);
    S.env = env;
    S.catalog = cat;
  } catch (e) {
    document.body.appendChild(h('div.fatal-boot', h('h2', 'Sunucuya bağlanılamadı'), h('p', e.message)));
    return;
  }
  renderTopbar();
  if (!S.env.ok) toast('OpenFOAM ortamı bulunamadı — Ayarlar\'dan kurulumu seçin', 'error', 10000);
  connectEvents(onEvent, (ok) => { S.connected = ok; const d = document.getElementById('conn'); d && d.classList.toggle('on', ok); });
  try { S.jobs = (await api.get('jobs')).jobs; } catch { /* ignore */ }
  const last = localStorage.getItem('myfoam.case');
  if (last) {
    try { await openCase(last); } catch { localStorage.removeItem('myfoam.case'); }
  }
  showPanel(S.case ? (localStorage.getItem('myfoam.panel') || 'mesh') : 'case');
  document.addEventListener('keydown', (e) => {
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') { e.preventDefault(); openDictateModal(); return; }
    if (e.target.closest('input,textarea,select,.ed-root')) return;
    if (e.key === 'f' || e.key === 'F') scene.v && scene.v.fitView();
  });
}

// ---------------------------------------------------------------------------
function buildLayout() {
  const app = h('div#app',
    h('header#topbar'),
    h('div#main',
      h('nav#nav'),
      h('div#panel-host'),
      h('div#split-v.splitter-x'),
      h('div#viewport')),
    h('div#split-h.splitter-y'),
    h('footer#console'));
  document.body.appendChild(app);
  const pw = +localStorage.getItem('myfoam.panelW') || 496;
  const ch = +localStorage.getItem('myfoam.consoleH') || 210;
  document.documentElement.style.setProperty('--panel-w', pw + 'px');
  document.documentElement.style.setProperty('--console-h', ch + 'px');
  let startW = pw;
  splitter(document.getElementById('split-v'), {
    onMove: (dx) => {
      const w = Math.max(320, Math.min(window.innerWidth - 400, startW + dx));
      document.documentElement.style.setProperty('--panel-w', w + 'px');
    },
    onEnd: () => {
      startW = parseInt(getComputedStyle(document.documentElement).getPropertyValue('--panel-w'), 10);
      localStorage.setItem('myfoam.panelW', startW);
      scene.v && scene.v.resize();
    },
  });
  let startH = ch;
  splitter(document.getElementById('split-h'), {
    axis: 'y',
    onMove: (dy) => {
      const hh = Math.max(32, Math.min(window.innerHeight - 200, startH - dy));
      document.documentElement.style.setProperty('--console-h', hh + 'px');
    },
    onEnd: () => {
      startH = parseInt(getComputedStyle(document.documentElement).getPropertyValue('--console-h'), 10);
      localStorage.setItem('myfoam.consoleH', startH);
    },
  });
  buildNav();
  initScene(document.getElementById('viewport'));
  buildConsole();
  on('navigate', ({ panel, focus }) => showPanel(panel, focus));
  on('case', () => { renderTopbar(); updateNav(); loadBoundary({ field: null }).catch(() => {}); });
  on('summary', () => { renderTopbar(); updateNav(); });
  on('region', () => { renderTopbar(); if (REGION_PANELS.has(current)) showPanel(current); });
  on('mesh', updateNav);
  on('issues', updateNav);
}

function buildNav() {
  const nav = document.getElementById('nav');
  let group = null;
  for (const p of PANELS) {
    if (p.group !== group) { group = p.group; nav.appendChild(h('div.nav-group', group)); }
    const item = h('button.nav-item', { type: 'button', dataset: { panel: p.id }, title: p.label },
      icon(p.icon, 15), h('span.nav-label', p.label), h('span.nav-dot'));
    item.addEventListener('click', () => showPanel(p.id));
    nav.appendChild(item);
  }
  nav.appendChild(h('div.nav-spacer'));
  nav.appendChild(h('div.nav-foot', h('span#save-indicator')));
}

function updateNav() {
  const counts = {};
  for (const i of [...S.issues.validate, ...S.issues.diagnose]) {
    const p = (i.where && i.where.panel) || 'diagnostics';
    if (i.severity === 'info') continue;
    counts[p] = counts[p] || { error: 0, warning: 0 };
    counts[p][i.severity] = (counts[p][i.severity] || 0) + 1;
  }
  const sm = S.summary;
  for (const el of document.querySelectorAll('.nav-item')) {
    const id = el.dataset.panel;
    const dot = el.querySelector('.nav-dot');
    let st = '';
    if (counts[id]?.error) st = 'error';
    else if (counts[id]?.warning) st = 'warn';
    else if (sm) {
      if (id === 'case') st = 'ok';
      if (id === 'mesh') st = S.mesh ? (S.mesh.exists ? 'ok' : 'todo') : '';
      if (id === 'geometry') st = sm.surfaces && sm.surfaces.length ? 'ok' : '';
      if (id === 'physics') st = sm.application ? 'ok' : 'todo';
      if (id === 'results') st = sm.times && sm.times.length > 1 ? 'ok' : '';
      if (id === 'regions') st = regions().length && regions().every((r) => r.split) ? 'ok' : 'todo';
    }
    dot.className = 'nav-dot ' + st;
    if (PANELS.find((p) => p.id === id)?.cht) el.hidden = !(sm && (sm.cht || /^chtMultiRegion/.test(sm.application || '')));
    el.classList.toggle('disabled', !S.case && NEEDS_CASE.has(id));
  }
  const all = [...S.issues.validate, ...S.issues.diagnose];
  const e = all.filter((i) => i.severity === 'error').length;
  const w = all.filter((i) => i.severity === 'warning').length;
  const db = document.getElementById('diag-badge');
  if (db) {
    db.textContent = e ? `${e} hata` : (w ? `${w} uyarı` : 'temiz');
    db.className = 'badge ' + (e ? 'error' : w ? 'warn' : 'ok');
  }
}

export async function showPanel(id, focus) {
  if (!S.case && NEEDS_CASE.has(id)) { id = 'case'; }
  const host = document.getElementById('panel-host');
  if (currentDispose) { try { currentDispose(); } catch (e) { console.error(e); } currentDispose = null; }
  current = id;
  localStorage.setItem('myfoam.panel', id);
  S.panel = id;
  for (const el of document.querySelectorAll('.nav-item')) el.classList.toggle('active', el.dataset.panel === id);
  clear(host);
  const meta = PANELS.find((p) => p.id === id);
  const head = h('div.panel-head',
    h('div.panel-head-title', h('span.panel-eyebrow', meta.group), h('h2', meta.label)),
    h('div.panel-head-actions'));
  const body = h('div.panel-body');
  host.append(head, body);
  host.scrollTop = 0;
  try {
    const [mod] = await Promise.all([import(`./panels/${id}.js`), S.case && !S.mesh ? refreshMesh().catch(() => null) : null]);
    if (current !== id) return;
    const ctx = { focus, head: head.querySelector('.panel-head-actions'), rerender: () => showPanel(id) };
    const r = await mod.default(body, ctx);
    currentDispose = typeof r === 'function' ? r : null;
    if (focus) applyFocus(body, focus);
  } catch (e) {
    console.error(e);
    body.appendChild(h('div.error-box', h('b', 'Panel yüklenemedi: '), e.message));
  }
  emit('panel', id);
}

function applyFocus(root, focus) {
  if (!focus || typeof focus === 'object' && !Array.isArray(focus)) return;
  const list = Array.isArray(focus) ? focus : [focus];
  setTimeout(() => {
    for (const f of list) {
      if (!f) continue;
      let el = root.querySelector(`[data-focus="${CSS.escape(f)}"]`);
      if (!el && f.endsWith(':')) el = root.querySelector(`[data-focus^="${CSS.escape(f)}"]`);
      if (!el) {
        const key = f.split(':').pop().split(/[\\/]/).pop();
        if (key) el = [...root.querySelectorAll('[data-focus]')].find((x) => x.dataset.focus.endsWith('/' + key) || x.dataset.focus.endsWith(':' + key));
      }
      if (el) {
        let p = el.closest('.sec');
        while (p) { p.classList.add('open'); p = p.parentElement && p.parentElement.closest('.sec'); }
        flash(el);
        const inp = el.querySelector('input,select,textarea');
        inp && inp.focus({ preventScroll: true });
        return;
      }
    }
  }, 120);
}

// ---------------------------------------------------------------------------
function renderTopbar() {
  const tb = document.getElementById('topbar');
  clear(tb);
  const env = S.env || {};
  const sm = S.summary;
  const caseBtn = h('button.case-btn', { type: 'button', title: S.case || '' },
    icon('folder', 15), h('span', sm ? sm.name : 'Vaka seçilmedi'), icon('chevD', 13));
  caseBtn.addEventListener('click', async () => {
    let list = [];
    try { list = (await api.get('cases')).cases.slice(0, 12); } catch { /* ignore */ }
    menu(caseBtn, [
      ...list.map((c) => ({ label: c.name, hint: c.application || '', icon: c.path === S.case ? 'check' : 'folder',
        onClick: () => openCase(c.path).then(() => showPanel(current === 'case' ? 'mesh' : current)) })),
      '-',
      { label: 'Tüm vakalar / yeni vaka…', icon: 'plus', onClick: () => showPanel('case') },
    ]);
  });
  const run = runningJob();
  const metrics = [];
  if (sm && sm.application) metrics.push(h('span.tb-metric', { title: 'Çözücü' }, h('b', sm.application)));
  if (sm && sm.mesh && sm.mesh.nCells) metrics.push(h('span.tb-metric', { title: 'Hücre sayısı' }, fmtCells(sm.mesh.nCells)));
  if (sm && sm.times && sm.times.length) metrics.push(h('span.tb-metric', { title: 'Zaman klasörleri' }, `${sm.times.length} zaman · t=${sm.times[sm.times.length - 1]}`));
  const verTag = env.version && env.version !== '?' ? env.version : (env.serverVersion ? `v${env.serverVersion}` : '');
  tb.append(
    h('div.brand', h('span.logo', icon('brand', 17)), h('span', 'myFoam'), verTag ? h('span.ver', verTag) : null),
    h('span.tb-sep'),
    caseBtn,
    isMultiRegion() ? regionChip() : null,
    metrics.length ? h('div.tb-strip', ...metrics) : null,
    h('div.tb-spacer'),
    S.case ? btn('Ön kontrol', () => validateCase().then(() => showPanel('diagnostics')), { small: true, title: 'Kurulumu çalıştırmadan denetle' }) : null,
    S.case ? btn(run ? 'Çalışıyor…' : 'Çalıştır', () => showPanel('run'), { icon: 'play', small: true, primary: !run, cls: run ? 'running' : '' }) : null,
    run ? iconBtn('stop', 'Durdur (yaz ve dur)', () => api.post('jobs/stop', { id: run.id, mode: 'write' })) : null,
    dictateButton(),
    tourButton(),
    h('span.tb-sep'),
    h('span#conn.conn', { title: 'Sunucu bağlantısı', class: S.connected ? 'on' : '' }),
    // language menu: the button shows the active language; names are written in their own language
    h('button.btn.sm.ghost.lang-btn', {
      type: 'button', dataset: { i18nSkip: '' },
      title: 'Language / Dil / Sprache / Idioma / 语言',
      onclick: (e) => {
        const m = menu(e.currentTarget, LANGS.map((l) => ({
          label: l.name, icon: l.id === getLang() ? 'check' : null,
          onClick: async () => {
            try { await setLang(l.id); } catch (err) { toast(`Dil dosyası yüklenemedi: ${err.message}`, 'error'); }
            renderTopbar();
          },
        })));
        m.dataset.i18nSkip = '';
      },
    }, getLang() === 'zh' ? '中文' : getLang().toUpperCase()),
    iconBtn(document.documentElement.dataset.theme === 'light' ? 'moon' : 'sun', 'Tema', () => {
      const t = document.documentElement.dataset.theme === 'light' ? 'dark' : 'light';
      document.documentElement.dataset.theme = t;
      localStorage.setItem('myfoam.theme', t);
      renderTopbar();
    }),
    iconBtn('gear', 'Ayarlar', openSettings),
    iconBtn('info', 'Hakkında', openAbout),
  );
  tb.querySelector('.brand').addEventListener('click', openAbout);
}

const AUTHOR = 'Salih Said ÇATALBAŞ';
const CONTACT = 'saidcatalbas@gmail.com';

function openAbout() {
  const env = S.env || {};
  const body = h('div.about',
    h('div.about-head', h('span.about-logo', icon('brand', 22)),
      h('div', h('div.about-name', 'myFoam'), h('div.about-sub', `OpenFOAM ${env.version || 'v2606'} · v${env.serverVersion || '?'}`))),
    h('p.about-author', h('b', AUTHOR), ' tarafından üretilmiştir.'),
    h('div.about-license', icon('info', 15),
      h('div', h('b', 'Özgür yazılım — kamu malı (The Unlicense).'),
        h('div', 'Yazarın koyduğu bir lisans koşulu yoktur: herkes dilediği gibi indirebilir, kullanabilir, değiştirebilir ve dağıtabilir. Yazılım olduğu gibi, hiçbir garanti olmadan sunulur. Paketteki üçüncü taraf bileşenler (OpenFOAM, Python, MS-MPI, MSYS2/GCC) kendi lisanslarına tabidir.'))),
    h('div.kv',
      h('span', 'İletişim'), h('a', { href: `mailto:${CONTACT}?subject=myFoam` }, CONTACT),
      h('span', 'OpenFOAM'), h('span', `${env.version || '?'} · ${env.numApps || '?'} uygulama`),
      h('span', 'Sunucu'), h('span', `myFoam ${env.serverVersion || '?'} · ${env.nproc || '?'} çekirdek${env.distro ? ' · ' + env.distro : ''}`)),
    h('p.faint.about-tm', 'Bu yazılım OpenCFD Limited tarafından onaylanmamış veya desteklenmemiştir. OpenCFD Limited, OpenFOAM yazılımının üreticisi ve dağıtıcısı (www.openfoam.com) ile OPENFOAM® ve OpenCFD® ticari markalarının sahibidir.'));
  modal({ title: 'Hakkında', body, width: '480px', actions: [{ label: 'Kapat', primary: true }] });
}

/** Active region of a multi-region (CHT) case: the setup panels show and edit this region's files. */
function regionChip() {
  const cur = regions().find((r) => r.name === S.region);
  const kindLabel = (k) => (k === 'solid' ? 'katı' : 'akışkan');
  const b = h('button.chip.region-chip', { type: 'button', title: 'Etkin bölge: Fizik, Sınır Koşulları, Başlangıç, Şemalar ve Çözüm Ayarları bu bölgenin dosyalarını gösterir' },
    icon('layers', 13), h('span', 'Bölge: '), h('b', cur ? cur.name : '—'), cur ? h('span.faint', ` (${kindLabel(cur.kind)})`) : null, icon('chevD', 12));
  b.addEventListener('click', () => menu(b, regions().map((r) => ({
    label: r.name, hint: kindLabel(r.kind) + (r.split ? '' : ' · mesh yok'), icon: r.name === S.region ? 'check' : (r.kind === 'solid' ? 'cube' : 'drop'),
    onClick: () => setRegion(r.name),
  }))));
  return b;
}

function fmtCells(n) {
  if (n >= 1e6) return (n / 1e6).toFixed(2) + ' M hücre';
  if (n >= 1e3) return (n / 1e3).toFixed(1) + ' k hücre';
  return n + ' hücre';
}

function openSettings() {
  const env = S.env;
  const st = { ...env.settings };
  const inst = env.installations.map((i) => [i.bashrc, `${i.version} (${i.flavour === 'esi' ? 'openfoam.com' : 'openfoam.org'}) — ${i.root}`]);
  const body = h('div.form',
    h('div.row', h('span.row-label', 'OpenFOAM kurulumu'), h('span.row-ctl', select(inst, env.bashrc, (v) => { st.foam_bashrc = v; }))),
    h('div.row', h('span.row-label', 'Vaka klasörü (WSL)'), h('span.row-ctl', input(st.cases_root, (v) => { st.cases_root = v; }))),
    h('div.row', h('span.row-label', 'Varsayılan çekirdek sayısı'), h('span.row-ctl', input(String(st.default_np), (v) => { st.default_np = parseInt(v, 10) || 1; }, { type: 'number' }))),
    h('div.row', h('span.row-label', 'Ön kontrol hatasında çalıştırmayı sor'), h('span.row-ctl', toggleCtl(!!st.preflight_block, (v) => { st.preflight_block = v; }))),
    h('div.faint', 'Kapalıyken (varsayılan) ön kontrol ve sınır koşulu uyarıları yalnızca bildirilir; çalıştırma durdurulmaz.'),
    h('div.info-box', h('div', `Sunucu: myFoam ${env.serverVersion} · ${env.numApps} OpenFOAM uygulaması · ${env.nproc} çekirdek · MPI: ${env.mpirun || 'yok'}`),
      h('div', `Dağıtım: ${env.distro || '-'} · Vaka klasörü Windows'ta: `, h('code', env.casesRootWin || ''))),
  );
  import('./update.js').then((m) => body.append(m.updateBox())).catch(() => {});   // opt-in update check (no network until clicked)
  modal({
    title: 'Ayarlar', body, actions: [
      { label: 'Vazgeç' },
      { label: 'Kaydet', primary: true, onClick: async () => {
        S.env = await api.post('settings', st);
        toast('Ayarlar kaydedildi', 'ok');
        renderTopbar();
      } },
    ],
  });
}

// ---------------------------------------------------------------------------
function buildConsole() {
  const c = document.getElementById('console');
  const jobSel = h('select.inp.sm#console-job');
  jobSel.addEventListener('change', () => showJobLog(jobSel.value));
  const status = h('div.console-status#console-status');
  const head = h('div.console-head',
    h('span.console-title', icon('terminal', 14), 'Konsol'),
    jobSel, status, h('div.tb-spacer'),
    h('span.badge#diag-badge', { title: 'Teşhis', onclick: () => showPanel('diagnostics') }, '—'),
    iconBtn('bug', 'Bu işi teşhis et', async () => {
      const j = S.jobs.find((x) => x.id === consoleJob);
      if (j) { await diagnoseJob(j); showPanel('diagnostics'); }
    }),
    iconBtn('stop', 'Yaz ve durdur', () => consoleJob && api.post('jobs/stop', { id: consoleJob, mode: 'write' })),
    iconBtn('x', 'Öldür', () => consoleJob && api.post('jobs/stop', { id: consoleJob, mode: 'kill' }), { cls: 'danger-ic' }),
    iconBtn('chevD', 'Konsolu küçült/büyüt', () => {
      const cur = parseInt(getComputedStyle(document.documentElement).getPropertyValue('--console-h'), 10);
      document.documentElement.style.setProperty('--console-h', (cur > 40 ? 32 : 220) + 'px');
    }),
  );
  const body = h('div.console-body');
  c.append(head, body);
  logView = new LogView(body, { follow: true, maxLines: 300000 });
  logView.on('lineClick', () => {});
  refreshJobSelect();
}

function refreshJobSelect() {
  const sel = document.getElementById('console-job');
  if (!sel) return;
  const jobs = S.jobs.filter((j) => !S.case || j.case === S.case).slice(0, 30);
  clear(sel);
  if (!jobs.length) sel.appendChild(h('option', { value: '' }, 'iş yok'));
  for (const j of jobs) {
    const st = { running: '[RUN]', queued: '[...]', done: '[OK]', failed: '[ERR]', stopped: '[STOP]' }[j.status] || '';
    sel.appendChild(h('option', { value: j.id, selected: j.id === consoleJob }, `${st} ${j.title}`.trim()));
  }
}

async function showJobLog(id) {
  consoleJob = id;
  logView.clear();
  if (!id) return;
  const j = S.jobs.find((x) => x.id === id);
  if (!j) return;
  let text = S.jobLogs.get(id);
  if (!text) {
    // fetch logs of finished steps
    const parts = [];
    for (const st of j.steps || []) {
      if (st.status === 'pending' || st.status === 'skipped') continue;
      try {
        const f = await api.get('file', { case: j.case, path: 'logs/' + st.log, tail: 400000 });
        parts.push(f.text);
      } catch { /* ignore */ }
    }
    text = parts.join('\n');
    S.jobLogs.set(id, text);
  }
  logView.setText(text);
  updateConsoleStatus(j);
}

function updateConsoleStatus(j) {
  const el = document.getElementById('console-status');
  if (!el || !j) return;
  const step = j.steps && j.steps[j.current];
  let t = `${j.status === 'running' ? '●' : ''} ${step ? step.name : ''}`;
  const pct = jobPercent(j);
  if (pct != null) t += ` · t=${fmt(j.lastTime)} / ${fmt(j.endTime)} (%${pct.toFixed(1)})`;
  if (j.phase) t += ` · ${j.phase}`;
  if (j.exec) t += ` · ${duration(j.exec[1])}`;
  el.textContent = t;
  el.className = 'console-status ' + j.status;
}

function onEvent(ev) {
  if (ev.type === 'log') {
    const prev = S.jobLogs.get(ev.job) || '';
    let next = prev + ev.text;
    if (next.length > 6_000_000) next = next.slice(-4_000_000);
    S.jobLogs.set(ev.job, next);
    if (ev.job === consoleJob) logView.append(ev.text);
    emit('joblog', ev);
    return;
  }
  if (ev.type === 'monitor') {
    emit('monitor', ev);
    const j = S.jobs.find((x) => x.id === ev.job);
    if (j && ev.data) {
      if (ev.data.lastTime != null) j.lastTime = ev.data.lastTime;
      if (ev.data.exec) j.exec = ev.data.exec;
      if (ev.data.phase) j.phase = ev.data.phase;
      if (ev.job === consoleJob) updateConsoleStatus(j);
    }
    return;
  }
  if (ev.type === 'job') {
    const j = ev.job;
    const i = S.jobs.findIndex((x) => x.id === j.id);
    const isNew = i < 0;
    if (isNew) S.jobs.unshift(j); else S.jobs[i] = j;
    if (isNew && j.case === S.case) {
      consoleJob = j.id;
      S.jobLogs.set(j.id, '');
      logView.clear();
    }
    refreshJobSelect();
    if (j.id === consoleJob) updateConsoleStatus(j);
    emit('job', j);
    renderTopbar();
    if (j.case === S.case) checkZoneCells(j);
    if (ev.final && j.case === S.case) onJobFinished(j);
  }
}

/**
 * CAD bölge gövdeleri: topoSet'ten sonraki denetim adımı biter bitmez (çözücü başlamadan) hücresi olmayan MRF /
 * gözenekli bölgeleri bildirir — böyle bir bölge çözümde etkisiz kalır. İş başına bir kez.
 */
const zoneChecked = new Set();
function checkZoneCells(j) {
  if (zoneChecked.has(j.id) || !(j.steps || []).some((s) => s.fn === 'cadZonesCheck' && s.status === 'done')) return;
  zoneChecked.add(j.id);
  refreshSummary().then(() => {
    const empty = ((S.summary && S.summary.cadzones) || {}).emptyZones || [];
    if (empty.length) {
      toast(`CAD bölge gövdesinde hücre yok: ${empty.join(', ')}. Bu bölge çözümde etkisiz kalır: gövde mesh'in akışkan kısmında mı? (topoSet günlüğüne bakın)`, 'warn', 15000);
    }
  }).catch(() => {});
}

async function onJobFinished(j) {
  await refreshSummary().catch(() => {});
  const meshTouched = (j.steps || []).some((s) => s.app && MESH_APPS.test(s.app) && s.status === 'done');
  if (meshTouched) {
    await refreshMesh();
    loadBoundary({ field: scene.state.field }).catch(() => {});
  }
  emit('files-changed', '*');
  if (j.status === 'failed') {
    await diagnoseJob(j);
  } else if (j.status === 'done') {
    toast(`Tamamlandı: ${j.title}`, 'ok');
    if ((j.steps || []).some((s) => s.fn === 'meshReport' && s.status === 'done')) {
      import('./blcalc.js').then((m) => m.announceMeshReport()).then((rep) => rep && emit('meshreport', rep)).catch(() => {});
    }
    const solver = (j.steps || []).some((s) => s.app && /Foam$/.test(s.app) && s.app !== 'potentialFoam');
    if (solver) diagnoseJob(j, { quiet: true }).catch(() => {});
  } else if (j.status === 'stopped') {
    toast(`Durduruldu: ${j.title}`, 'warn');
  }
}

boot();
