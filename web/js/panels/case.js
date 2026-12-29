// Vaka paneli: vaka yönetimi, yeni vaka sihirbazı, tutorial tarayıcı
import { api } from '../api.js';
import { S, openCase, refreshSummary } from '../store.js';
import { h, btn, icon, iconBtn, section, toast, modal, confirmDialog, promptDialog, input, select, tabs, row, toggle, ago, empty, clear, menu, fmt } from '../ui.js';
import { navigate } from '../actions.js';
import { drawStarters, createStarter } from './case_starters.js';

export default async function render(root, ctx) {
  if (S.case) ctx.head.append(btn('Yeni vaka', () => newCaseWizard(), { icon: 'plus', primary: true, small: true }));
  if (S.case && S.summary) root.appendChild(caseInfo());
  const listSec = section('Vakalar', { actions: [iconBtn('refresh', 'Yenile', () => loadList())] });
  const search = input('', () => draw(), { placeholder: 'Ara…', live: 150 });
  const list = h('div.list');
  listSec.body.append(h('div.hstack', { style: { marginBottom: '6px' } }, search,
    btn('Klasör aç…', openPathDialog, { icon: 'folder', small: true, title: 'Mevcut bir OpenFOAM vakasını aç (WSL veya Windows yolu)' })), list);
  root.appendChild(listSec);
  if (!S.case) root.prepend(welcome());
  let cases = [];
  const draw = () => {
    clear(list);
    const q = search.value.toLowerCase();
    const items = cases.filter((c) => !q || c.name.toLowerCase().includes(q) || (c.application || '').toLowerCase().includes(q));
    if (!items.length) list.appendChild(empty('Henüz vaka yok. "Yeni vaka" ile başlayın.', 'folder'));
    for (const c of items) {
      const it = h('div.item', { class: c.path === S.case ? 'active' : '' },
        icon('folder', 16),
        h('div.item-main', h('div.item-title', c.name),
          h('div.item-sub', [c.application || '—', c.mesh && c.mesh.nCells ? `${fmt(c.mesh.nCells, 3)} hücre` : 'mesh yok',
            c.latestTime ? `son t=${c.latestTime}` : null, ago(c.modified), c.external ? c.path : null].filter(Boolean).join(' · '))),
        iconBtn('dots', 'İşlemler', (e) => { e.stopPropagation(); caseMenu(e.currentTarget, c); }));
      it.addEventListener('click', async () => { await openCase(c.path); navigate(c.mesh ? 'mesh' : 'geometry'); });
      list.appendChild(it);
    }
  };
  const loadList = async () => {
    const r = await api.get('cases');
    cases = r.cases;
    draw();
  };
  await loadList();
}

function welcome() {
  const ver = S.env && S.env.version && S.env.version !== '?' ? S.env.version : 'v2606';
  return h('div.welcome',
    h('div.welcome-head',
      h('div.welcome-eyebrow', `OpenFOAM ${ver} · Çalışma alanı`),
      h('h2.welcome-title', 'Simülasyon vakası başlatın'),
      h('p.welcome-lead', 'Geometri, mesh, fizik ve sayısal ayarlar doğrudan standart OpenFOAM sözlüklerine yazılır; dilediğiniz an Dosyalar panelinden ham metin olarak düzenleyebilirsiniz.')),
    h('div.welcome-grid',
      h('div.welcome-primary',
        h('span.welcome-primary-label', 'Çözücü şablonu'),
        h('h3', 'Sıfırdan yeni vaka kur'),
        h('p', 'Çözücüyü, türbülans veya çok bölgeli ısı transferi modelini ve isteğe bağlı arka plan kutu mesh\'ini seçin; system/, constant/ ve 0/ dizinleri eksiksiz oluşturulur.'),
        h('div.btn-row',
          btn('Şablondan yeni vaka', () => newCaseWizard('template'), { primary: true, small: true }),
          btn('Hazır başlangıç vakaları', () => newCaseWizard('starter'), { small: true }))),
      h('div.welcome-secondary',
        welcomeRow('Tutorial\'dan kopyala', `OpenFOAM ${ver} örnek vakalarından birini çalışma klasörüne kopyalayın.`, 'pitzDaily · motorBike · damBreak', () => newCaseWizard('tutorial')),
        welcomeRow('Mevcut vakayı aç', 'Yerel diskte veya WSL içinde system/ klasörü bulunan bir dizini açın.', 'Windows ve WSL yolları desteklenir', openPathDialog))));
}

function welcomeRow(title, desc, meta, onClick) {
  return h('button.w-action', { type: 'button', onclick: onClick },
    h('span.w-action-head', h('span', title), icon('arrow', 14)),
    h('span.w-action-desc', desc),
    meta ? h('span.w-action-meta', meta) : null);
}

function caseInfo() {
  const s = S.summary;
  const sec = section('Açık vaka: ' + s.name, { actions: [iconBtn('refresh', 'Yenile', () => refreshSummary().then(() => navigate('case')))] });
  const kv = h('div.kv',
    h('span', 'Konum (WSL)'), h('span', s.path),
    h('span', 'Windows'), h('span', s.winPath || '—'),
    h('span', 'Çözücü'), h('span', s.application || '—'),
    h('span', 'Türbülans'), h('span', [s.simulationType, s.model].filter(Boolean).join(' / ') || '—'),
    h('span', 'Mesh'), h('span', s.mesh ? `${s.mesh.nCells ?? '?'} hücre, ${s.mesh.nFaces ?? '?'} yüz, ${s.mesh.nPoints ?? '?'} nokta` : 'yok'),
    h('span', 'Zamanlar'), h('span', s.times.length ? `${s.times.length} (${s.times[0]} … ${s.times[s.times.length - 1]})` : 'yok'),
    h('span', 'Paralel'), h('span', s.processors.length ? `${s.processors.length} işlemci klasörü (zamanlar: ${s.processorTimes.slice(-3).join(', ') || '-'})` : '—'),
    h('span', 'Geometri'), h('span', s.surfaces.length ? s.surfaces.join(', ') : '—'),
  );
  sec.body.appendChild(kv);
  if (s.onMntC) {
    sec.body.appendChild(h('div.warn-box', { style: { marginTop: '8px' } },
      'Bu vaka Windows dosya sisteminde (/mnt/...). WSL içinden erişim yavaştır; büyük çözümler için vakayı klonlayıp WSL vaka klasörüne taşıyın.'));
  }
  sec.body.appendChild(h('div.btn-row', { style: { marginTop: '8px' } },
    btn('Explorer\'da aç', () => api.post('action', { case: S.case, action: 'explorer' }), { icon: 'external', small: true }),
    btn('Klonla', () => cloneCase(s.path), { icon: 'copy', small: true }),
    btn('Temizle…', () => cleanDialog(), { icon: 'trash', small: true }),
    btn('İndir', (e) => menu(e.currentTarget, [
      { label: 'Kurulum (system, constant, 0)', onClick: () => window.open(api.zipUrl(S.case, 'setup')) },
      { label: 'Sonuçlarla (processor hariç)', onClick: () => window.open(api.zipUrl(S.case, 'results')) },
      { label: 'Tümü', onClick: () => window.open(api.zipUrl(S.case, 'all')) },
    ]), { icon: 'download', small: true }),
  ));
  return sec;
}

function caseMenu(anchor, c) {
  menu(anchor, [
    { label: 'Aç', icon: 'folder', onClick: () => openCase(c.path).then(() => navigate('mesh')) },
    { label: 'Klonla', icon: 'copy', onClick: () => cloneCase(c.path) },
    { label: 'Yeniden adlandır', onClick: async () => {
      const n = await promptDialog('Yeni ad', c.name);
      if (!n) return;
      const r = await api.post('cases/rename', { case: c.path, name: n });
      if (S.case === c.path) await openCase(r.path);
      navigate('case');
    } },
    { label: 'Explorer\'da aç', icon: 'external', onClick: () => api.post('action', { case: c.path, action: 'explorer' }) },
    '-',
    { label: 'Çöpe taşı', icon: 'trash', danger: true, onClick: async () => {
      if (!await confirmDialog(`"${c.name}" çöpe taşınsın mı? (~/.myfoam/trash içine taşınır, geri alınabilir)`, { danger: true, ok: 'Taşı' })) return;
      await api.post('cases/delete', { case: c.path });
      if (S.case === c.path) { S.case = null; S.summary = null; localStorage.removeItem('myfoam.case'); }
      toast('Vaka çöpe taşındı', 'ok');
      navigate('case');
    } },
  ]);
}

async function cloneCase(src) {
  const base = src.split(/[\\/]/).pop();
  const name = await promptDialog('Klonun adı (sonuçlar hariç kopyalanır)', base + '_kopya');
  if (!name) return;
  const r = await api.post('cases/create', { mode: 'clone', source: src, name });
  await openCase(r.path);
  toast('Vaka klonlandı', 'ok');
  navigate('case');
}

function cleanDialog() {
  const what = { times: true, processors: true, postProcessing: true, logs: false, mesh: false, dynamicCode: true };
  const labels = { times: 'Zaman klasörleri (0 hariç)', processors: 'processor* klasörleri', postProcessing: 'postProcessing / VTK',
    logs: 'Log dosyaları', mesh: 'Mesh (constant/polyMesh)', dynamicCode: 'dynamicCode' };
  const body = h('div.form', Object.keys(what).map((k) => row(labels[k], toggle(what[k], (v) => { what[k] = v; }))));
  modal({
    title: 'Vakayı temizle', body, actions: [{ label: 'Vazgeç' }, { label: 'Temizle', danger: true, onClick: async () => {
      const r = await api.post('cases/clean', { case: S.case, what: Object.keys(what).filter((k) => what[k]) });
      toast(r.removed.length ? 'Silindi: ' + r.removed.join(', ') : 'Silinecek bir şey yoktu', 'ok');
      await refreshSummary();
      navigate('case');
    } }],
  });
}

function openPathDialog() {
  const inp = input('', null, { placeholder: '/home/kullanici/vaka  veya  C:\\Users\\...\\vaka' });
  modal({
    title: 'Mevcut vakayı aç',
    body: h('div.stack', h('p.muted', 'İçinde system/ klasörü olan bir OpenFOAM vaka dizininin yolunu girin. Windows yolları otomatik çevrilir (/mnt/c/...).'), inp),
    actions: [{ label: 'Vazgeç' }, { label: 'Aç', primary: true, onClick: async () => {
      const r = await api.post('cases/open', { path: inp.value.trim() });
      await openCase(r.path);
      navigate('mesh');
    } }],
  });
}

// ---------------------------------------------------------------------------
// new case wizard
// ---------------------------------------------------------------------------
export function newCaseWizard(mode = 'template') {
  const st = { name: '', mode, solver: 'simpleFoam', simType: 'RAS', model: 'kOmegaSST', wall: 'wallFunction', preset: 'balanced',
    thermo: 'air', nu: '1.5e-05', box: false, two: false, min: '(0 0 0)', max: '(1 0.2 0.1)', cells: '(50 10 5)', tutorial: null,
    // CHT (chtMultiRegion*): regions and the quick "channel + solid blocks" set-up
    regions: [{ name: 'fluid', kind: 'fluid', material: 'air' },
      { name: 'solid', kind: 'solid', material: 'aluminium', power: '0', min: '(0.3 0 0)', max: '(0.4 0.05 0.1)' }],
    gravity: '(0 -9.81 0)' };
  const body = h('div.stack');
  const content = h('div.stack');
  const nameInp = input('', (v) => { st.name = v; }, { placeholder: 'vaka adı (ör. kanat_profil)', live: 50 });
  body.append(row('Vaka adı', nameInp), tabs([{ id: 'template', label: 'Çözücü şablonu', icon: 'flask' }, { id: 'tutorial', label: 'Tutorial', icon: 'list' },
    { id: 'starter', label: 'Hazır başlangıç vakaları', icon: 'layers' }],
    mode, (m) => { st.mode = m; draw(); }), content);
  const draw = () => {
    clear(content);
    if (st.mode === 'template') drawTemplate(content, st);
    else if (st.mode === 'starter') drawStarters(content, st);
    else drawTutorials(content, st);
  };
  draw();
  modal({
    title: 'Yeni vaka', body, wide: true, actions: [{ label: 'Vazgeç' }, { label: 'Oluştur', primary: true, icon: 'plus', onClick: async () => {
      if (st.mode === 'starter') return createStarter(st);
      const name = st.name.trim() || (st.mode === 'tutorial' && st.tutorial ? st.tutorial.split(/[\\/]/).pop() : st.solver + '_vaka');
      const body2 = { name, mode: st.mode, solver: st.solver, simType: st.simType, model: st.model, wall: st.wall, preset: st.preset,
        thermo: st.thermo, nu: st.nu, tutorial: st.tutorial };
      if (st.mode === 'tutorial' && !st.tutorial) { toast('Bir tutorial seçin', 'warn'); return false; }
      const pv = (s) => (String(s).match(/-?[\d.]+(?:e[-+]?\d+)?/gi) || []).map(Number);
      if (st.mode === 'template' && st.box) {
        body2.box = { min: pv(st.min), max: pv(st.max), cells: pv(st.cells).map((x) => Math.max(1, Math.round(x))) };
        if (st.two) { body2.box.cells[2] = 1; body2.box.patches = { zmin: ['frontAndBack', 'empty'], zmax: ['frontAndBack', 'empty'] }; }
      }
      const isCht = st.mode === 'template' && (S.catalog.SOLVERS[st.solver] || {}).family === 'cht';
      if (isCht) {
        body2.regions = st.regions.map((r) => ({ name: r.name.trim(), kind: r.kind, material: r.material, power: Number(r.power) || 0 }));
        body2.gravity = st.gravity;
        if (st.box) {
          // closed channel: inlet/outlet in x, walls elsewhere (front/back empty in 2D)
          body2.box.patches = Object.assign({ ymin: ['bottom', 'wall'], ymax: ['top', 'wall'], zmin: ['front', 'wall'], zmax: ['back', 'wall'] }, body2.box.patches || {});
          body2.solidBoxes = {};
          for (const r of st.regions) if (r.kind === 'solid' && r.min && r.max) body2.solidBoxes[r.name.trim()] = { min: pv(r.min), max: pv(r.max) };
        }
      }
      const r = await api.post('cases/create', body2);
      await openCase(r.path);
      toast(`Vaka oluşturuldu: ${r.path}`, 'ok');
      const chtCase = st.mode === 'template' && (S.catalog.SOLVERS[st.solver] || {}).family === 'cht';
      navigate(st.mode === 'tutorial' ? 'case' : chtCase ? 'regions' : (st.box ? 'mesh' : 'geometry'));
    } }],
  });
}

function drawTemplate(root, st) {
  const cat = S.catalog;
  const byCat = {};
  for (const [name, s] of Object.entries(cat.SOLVERS)) {
    if (s.template === false) continue;
    (byCat[s.cat] = byCat[s.cat] || []).push([name, s]);
  }
  const solverBox = h('div.stack');
  for (const [c, list] of Object.entries(byCat)) {
    solverBox.appendChild(h('div.form-heading', c));
    solverBox.appendChild(h('div.cards', list.map(([name, s]) => {
      const el = h('div.pick-card', { class: st.solver === name ? 'active' : '' }, h('b', name),
        h('span', s.desc), h('span', h('i', `${s.steady ? 'kararlı' : 'geçici'} · ${s.algo}${s.turb ? ' · türbülans' : ''}`)));
      el.addEventListener('click', () => { st.solver = name; drawTemplate(clear(root), st); });
      return el;
    })));
  }
  const s = cat.SOLVERS[st.solver];
  if (s.family === 'cht') { root.append(section('Çözücü', {}, solverBox), chtForm(root, st)); return; }
  const models = st.simType === 'RAS' ? Object.entries(cat.RAS_MODELS) : Object.entries(cat.LES_MODELS);
  const turb = h('div.form',
    s.turb ? row('Akış rejimi', select([['laminar', 'Laminer'], ['RAS', 'RANS (RAS)'], ['LES', 'LES / DES']], st.simType, (v) => {
      st.simType = v;
      st.model = v === 'RAS' ? 'kOmegaSST' : v === 'LES' ? 'WALE' : null;
      drawTemplate(clear(root), st);
    })) : h('div.muted', 'Bu çözücü laminer/türbülanssız çalışır.'),
    s.turb && st.simType !== 'laminar' ? row('Türbülans modeli', select(models.map(([k, m]) => [k, k, m.desc]), st.model, (v) => { st.model = v; drawTemplate(clear(root), st); }),
      (st.simType === 'RAS' ? cat.RAS_MODELS : cat.LES_MODELS)[st.model]?.desc) : null,
    s.turb && st.simType === 'RAS' ? row('Duvar yaklaşımı', select(Object.entries(cat.WALL_TREATMENTS).map(([k, w]) => [k, w.label]), st.wall, (v) => { st.wall = v; })) : null,
    row('Şema önayarı', select(Object.entries(cat.SCHEME_PRESETS).map(([k, p]) => [k, p.label]), st.preset, (v) => { st.preset = v; })),
    ['inc', 'ico', 'boussinesq'].includes(s.family) ? row('Kinematik viskozite ν', input(st.nu, (v) => { st.nu = v; }, { cls: 'num' }), 'Hava ≈ 1.5e-05, su ≈ 1e-06 m²/s', { unit: 'm²/s' }) : null,
    ['comp', 'buoy'].includes(s.family) ? row('Akışkan', select(Object.entries(cat.THERMO_PRESETS).map(([k, p]) => [k, p.label]), st.thermo, (v) => { st.thermo = v; })) : null,
    row('Arka plan kutu mesh\'i oluştur', toggle(st.box, (v) => { st.box = v; drawTemplate(clear(root), st); }), 'Basit kanal/kutu akışları için doğrudan blockMesh sözlüğü üretir. STL ile çalışacaksanız Mesh panelinde geometriden otomatik oluşturabilirsiniz.'),
    st.box ? row('Min köşe', input(st.min, (v) => { st.min = v; }), null, { unit: 'm' }) : null,
    st.box ? row('Maks köşe', input(st.max, (v) => { st.max = v; }), null, { unit: 'm' }) : null,
    st.box ? row('Hücre sayısı (nx ny nz)', input(st.cells, (v) => { st.cells = v; })) : null,
    st.box ? row('2B (z: 1 hücre, ön/arka empty)', toggle(st.two, (v) => { st.two = v; })) : null,
  );
  root.append(section('Çözücü', {}, solverBox), section('Model ve ayarlar', {}, turb));
}

/** New CHT case: flow model of the fluid regions, the region list and an optional channel + solid blocks mesh. */
function chtForm(root, st) {
  const cat = S.catalog;
  const redraw = () => drawTemplate(clear(root), st);
  const models = st.simType === 'RAS' ? Object.entries(cat.RAS_MODELS) : Object.entries(cat.LES_MODELS);
  const flow = h('div.form',
    row('Akış rejimi (akışkan bölgeler)', select([['laminar', 'Laminer'], ['RAS', 'RANS (RAS)'], ['LES', 'LES / DES']], st.simType, (v) => {
      st.simType = v; st.model = v === 'RAS' ? 'kOmegaSST' : v === 'LES' ? 'WALE' : null; redraw();
    })),
    st.simType !== 'laminar' ? row('Türbülans modeli', select(models.map(([k, m]) => [k, k, m.desc]), st.model, (v) => { st.model = v; })) : null,
    row('Şema önayarı', select(Object.entries(cat.SCHEME_PRESETS).map(([k, p]) => [k, p.label]), st.preset, (v) => { st.preset = v; })),
    row('Yerçekimi', select([['(0 -9.81 0)', '−y yönünde (0 −9.81 0)'], ['(0 0 -9.81)', '−z yönünde (0 0 −9.81)'], ['(0 0 0)', 'Yok (kaldırma kuvveti yok)']],
      st.gravity, (v) => { st.gravity = v; }), 'Doğal taşınım varsa mesh\'in "yukarı" yönüne göre seçin; yalnız zorlanmış taşınımda etkisi küçüktür.'));
  const regs = h('div.stack');
  const mats = (k) => Object.entries(k === 'solid' ? Object.fromEntries(Object.entries(cat.SOLID_MATERIALS).map(([a, m]) => [a, m.label])) : cat.CHT_FLUIDS);
  st.regions.forEach((r, i) => {
    regs.appendChild(h('div.cht-row.cht-wiz',
      input(r.name, (v) => { r.name = v; }, { cls: 'mono' }),
      select([['fluid', 'akışkan'], ['solid', 'katı']], r.kind, (v) => { r.kind = v; r.material = v === 'solid' ? 'aluminium' : 'air'; redraw(); }),
      select(mats(r.kind), r.material, (v) => { r.material = v; }),
      r.kind === 'solid' ? input(String(r.power || '0'), (v) => { r.power = v; }, { cls: 'num', placeholder: 'W' }) : h('span.faint', '—'),
      iconBtn('trash', 'Kaldır', () => { st.regions.splice(i, 1); redraw(); })));
    if (st.box && r.kind === 'solid') {
      regs.appendChild(h('div.hstack.cht-box', h('span.faint', `${r.name || 'katı'} bloğu:`), input(r.min || '', (v) => { r.min = v; }, { cls: 'mono', placeholder: 'min (x y z)' }),
        input(r.max || '', (v) => { r.max = v; }, { cls: 'mono', placeholder: 'maks (x y z)' })));
    }
  });
  const uniq = (b) => { let n = b; let k = 2; while (st.regions.some((r) => r.name === n)) n = b + k++; return n; };
  regs.appendChild(h('div.hstack',
    btn('Akışkan', () => { st.regions.push({ name: uniq('fluid'), kind: 'fluid', material: 'air' }); redraw(); }, { small: true, icon: 'plus' }),
    btn('Katı', () => { st.regions.push({ name: uniq('solid'), kind: 'solid', material: 'aluminium', power: '0', min: '', max: '' }); redraw(); }, { small: true, icon: 'plus' })));
  regs.appendChild(h('div.faint', 'Sütunlar: ad · tür · malzeme · ısı üretimi [W] (yalnız katı). İlk akışkan bölge, hiçbir hücre bölgesine girmeyen hücreleri alır.'));
  const meshForm = h('div.form',
    row('Kanal mesh\'i + katı bloklar (blockMesh + topoSet)', toggle(st.box, (v) => { st.box = v; redraw(); }),
      'Hızlı kurulum: dikdörtgen bir kanal (x yönünde giriş/çıkış) ve içinde kutu biçimli katı bölgeler. Karmaşık geometride bunu kapatın: CAD panelinde gövdeleri "Bölgelere ayır…" ile ayırıp "Çok bölgeli olarak dışa aktar" deyin (bölge noktaları kendiliğinden hesaplanır) ya da hazır STL + snappyHexMesh ile her bölgeye "Çok Bölge (CHT)" panelinden bir nokta verin.'),
    st.box ? row('Kanal min köşe', input(st.min, (v) => { st.min = v; }), null, { unit: 'm' }) : null,
    st.box ? row('Kanal maks köşe', input(st.max, (v) => { st.max = v; }), null, { unit: 'm' }) : null,
    st.box ? row('Hücre sayısı (nx ny nz)', input(st.cells, (v) => { st.cells = v; })) : null,
    st.box ? row('2B (z: 1 hücre, ön/arka empty)', toggle(st.two, (v) => { st.two = v; })) : null);
  return h('div.stack',
    h('div.info-box', 'Katı–akışkan eşlenik ısı transferi: her bölge (akışkan ya da katı) kendi mesh\'i ve alanlarıyla çözülür; bölgelerin değdiği yüzeylerde sıcaklık ve ısı akısı süreklidir. Vaka oluşunca "Çok Bölge" paneli açılır.'),
    section('Akış modeli', {}, flow), section('Bölgeler', {}, regs), section('Mesh', {}, meshForm));
}

async function drawTutorials(root, st) {
  const q = input('', () => draw(), { placeholder: 'Ara: pitzDaily, motorBike, damBreak, simpleFoam…', live: 120 });
  const catSel = h('select.inp.sm');
  const list = h('div.list', { style: { maxHeight: '420px', overflowY: 'auto' } });
  root.append(h('div.hstack', q, catSel), list);
  list.appendChild(h('div.muted', 'yükleniyor…'));
  const r = await api.get('tutorials');
  const cats = [...new Set(r.items.map((x) => x.category))];
  catSel.append(h('option', { value: '' }, 'Tüm kategoriler'), ...cats.map((c) => h('option', { value: c }, c)));
  catSel.addEventListener('change', () => draw());
  const draw = () => {
    clear(list);
    const t = q.value.toLowerCase();
    const items = r.items.filter((x) => (!catSel.value || x.category === catSel.value) && (!t || x.path.toLowerCase().includes(t) || (x.app || '').toLowerCase().includes(t)));
    for (const it of items.slice(0, 300)) {
      const el = h('div.item', { class: st.tutorial === it.path ? 'active' : '' },
        icon('folder', 14), h('div.item-main', h('div.item-title', it.path.split(/[\\/]/).pop()), h('div.item-sub', `${it.path} · ${it.app || '?'}${it.allrun ? ' · Allrun' : ''}`)));
      el.addEventListener('click', () => { st.tutorial = it.path; for (const x of list.children) x.classList.remove('active'); el.classList.add('active'); });
      list.appendChild(el);
    }
    if (items.length > 300) list.appendChild(h('div.faint', `+${items.length - 300} daha… aramayı daraltın`));
  };
  draw();
  root.appendChild(h('div.info-box', 'Tutorial kopyalandıktan sonra çoğu zaman bir "Allrun" betiği adımlarını takip etmek gerekir (ör. 0.orig → 0 kopyalama, surfaceFeatureExtract, blockMesh, snappyHexMesh). Çalıştır panelinde bu adımlar otomatik önerilir; tutorial\'ın kendi Allrun.pre betiği varsa (ör. çok bölgeli CHT örnekleri) ilk adım olarak o önerilir.'));
}
