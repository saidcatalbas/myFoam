// Derleyici paneli: kendi sınır koşulu / fonksiyon nesnesi / çözücü projeleri (wmake), kodlu nesneler, kütüphaneler
import { api } from '../api.js';
import { S, on, scope, trackJob, setDict, refreshSummary, invalidateDicts, emit } from '../store.js';
import { h, btn, icon, iconBtn, section, toast, clear, bytes, ago, confirmDialog, promptDialog, modal, menu, empty, tabs, spinner } from '../ui.js';
import { CodeEditor } from '../editor.js';
import { LogView } from '../logview.js';
import { navigate } from '../actions.js';
import { openCodedEditor, newCodedDialog } from '../coded.js';

let tab = 'projects';
let curProj = null;
let curFile = null;
let projTab = 'code';
const KIND = { lib: 'kütüphane', app: 'uygulama' };
const TYPE_LABEL = { scalarBC: 'skaler BC', vectorBC: 'vektör BC', functionObject: 'FO', fvOption: 'fvOption', RAS: 'RAS', LES: 'LES' };

const langOf = (p) => (/\.(C|H|cxx|hxx|cpp|hpp|cc|h|c)$/.test(p) ? 'cpp' : /(^|\/)(Make\/(files|options)|Allwmake|Allwclean)$|\.sh$/.test(p) ? 'shell' : 'plain');

async function refreshCatalog() {
  try {
    S.catalog = await api.get('catalog');
    const env = await api.get('env');
    if (S.env) S.env.apps = env.apps;
  } catch { /* ignore */ }
}

export default async function render(root, ctx) {
  const sc = scope();
  // C++ editing needs room: widen the panel while this one is open
  const de = document.documentElement;
  const prevW = getComputedStyle(de).getPropertyValue('--panel-w').trim();
  let widened = false;
  if ((parseInt(prevW, 10) || 470) < 720 && window.innerWidth > 1200) {
    de.style.setProperty('--panel-w', Math.round(Math.min(window.innerWidth * 0.6, 980)) + 'px');
    widened = true;
    window.dispatchEvent(new Event('resize'));
  }
  const cleanups = [];
  const addCleanup = (fn) => cleanups.push(fn);
  const runCleanups = () => { while (cleanups.length) { try { cleanups.pop()(); } catch (e) { console.error(e); } } };

  if (ctx.focus && typeof ctx.focus === 'object' && !Array.isArray(ctx.focus)) {
    if (ctx.focus.tab) tab = ctx.focus.tab;
    if (ctx.focus.project) { curProj = ctx.focus.project; tab = 'projects'; }
  }
  const body = h('div.stack.dev-panel');
  const bar = tabs([
    { id: 'projects', label: 'Projeler (wmake)', icon: 'hammer' },
    { id: 'coded', label: 'Kodlu nesneler', icon: 'code' },
    { id: 'libs', label: 'Kütüphaneler', icon: 'lib' },
  ], tab, (id) => { tab = id; draw(); });
  root.append(bar, body);

  async function draw() {
    runCleanups();
    clear(body);
    body.appendChild(h('div.muted', spinner(), ' yükleniyor…'));
    try {
      const host = h('div.stack');
      if (tab === 'projects') await drawProjects(host);
      else if (tab === 'coded') await drawCoded(host);
      else await drawLibs(host);
      clear(body);
      body.appendChild(host);
    } catch (e) {
      clear(body);
      body.appendChild(h('div.error-box', h('b', 'Yüklenemedi: '), e.message));
    }
  }

  // =============================================================================================
  // Projects
  // =============================================================================================
  async function drawProjects(host) {
    const info = await api.get('dev/projects');
    const tool = h('div.info-box.dev-tool',
      h('div', h('b', `OpenFOAM ${info.version}`), ' · derleyici ', h('span.mono', info.compiler || 'YOK'), ' · wmake ',
        info.wmake ? h('span.ok-text', 'hazır') : h('span.err-text', 'YOK')),
      h('div.faint', 'Proje kökü: ', h('span.mono', info.root), ' ',
        iconBtn('copy', 'Windows yolunu kopyala', () => { navigator.clipboard?.writeText(info.rootWin); toast('Yol kopyalandı', 'ok', 1200); })),
      h('div.faint', 'Kütüphaneler → ', h('span.mono', info.userLibBin || '?'), ' · uygulamalar → ', h('span.mono', info.userAppBin || '?')));
    if (!info.compiler || !info.wmake) {
      tool.classList.add('error-box');
      tool.appendChild(h('div', S.env && S.env.native
        ? 'Derleme araçları bulunamadı: myFoam klasöründeki runtime\\tools eksik ya da bozuk. myFoam dağıtımını yeniden açın (zip\'ten çıkarın).'
        : 'Derleme araçları eksik. WSL içinde: sudo apt install build-essential openfoam2606-dev'));
    }
    const newBtn = btn('Yeni proje', (e) => menu(e.currentTarget, [
      { label: 'Sınır koşulu (foamNewBC şablonu)', icon: 'boundary', onClick: () => newProject('bc') },
      { label: 'Var olan sınır koşulunu klonla…', icon: 'copy', onClick: () => newProject('cloneBC') },
      { label: 'Fonksiyon nesnesi (foamNewFunctionObject)', icon: 'chart', onClick: () => newProject('fo') },
      { label: 'Çözücü klonla (ör. simpleFoam → mySimpleFoam)…', icon: 'cpu', onClick: () => newProject('cloneSolver') },
      { label: 'Boş uygulama (foamNewApp)', icon: 'terminal', onClick: () => newProject('app') },
    ]), { icon: 'plus', primary: true, small: true });
    const list = h('div.list.dev-projects');
    if (!info.projects.length) {
      list.appendChild(empty('Henüz proje yok. "Yeni proje" ile OpenFOAM\'ın kendi şablonlarından başlayın ya da var olan bir çözücüyü/koşulu klonlayın.', 'hammer'));
    }
    for (const p of info.projects) {
      const st = projStatus(p);
      const types = Object.entries(p.types || {}).map(([k, v]) => `${TYPE_LABEL[k] || k}: ${v.join(', ')}`).join(' · ');
      const it = h('div.item.dev-proj', { class: p.dir === curProj ? 'active' : '' },
        icon(p.kind === 'app' ? 'cpu' : 'lib', 15),
        h('div.item-main', h('div.item-title', p.name, h('span.faint', `  ${KIND[p.kind] || '?'} → ${p.target || '?'}`)),
          h('div.item-sub', types || (p.parent ? `atası: ${p.parent}` : p.meta && p.meta.clonedFrom ? `kaynak: ${p.meta.clonedFrom.split(/[\\/]/).slice(-2).join('/')}` : ''))),
        h('span.badge', { class: st.cls, title: st.title }, st.label));
      it.addEventListener('click', () => { curProj = p.dir; curFile = null; draw(); });
      list.appendChild(it);
    }
    host.append(tool, h('div.btn-row', newBtn, btn('Yenile', () => draw(), { icon: 'refresh', small: true }),
      h('span.faint', `${info.projects.length} proje`)), list);
    if (curProj && info.projects.some((p) => p.dir === curProj)) await drawProject(host, curProj);
    else curProj = null;
  }

  function projStatus(p) {
    if (p.error) return { label: 'hatalı', cls: 'error', title: p.error };
    if (p.lastBuild && p.lastBuild.rc != null && p.lastBuild.rc !== 0) return { label: 'derleme hatası', cls: 'error', title: 'Son derleme başarısız' };
    if (!p.built) return { label: 'derlenmedi', cls: '', title: 'Hedef dosya yok' };
    if (p.stale) return { label: 'eski', cls: 'warn', title: 'Kaynak son derlemeden sonra değişti' };
    if (p.loadError) return { label: 'yüklenemiyor', cls: 'error', title: p.loadError };
    return { label: 'güncel', cls: 'ok', title: `derlendi ${p.builtTime ? ago(p.builtTime) : ''}` };
  }

  async function newProject(kind) {
    const st = { name: '', base: 'fixedValue', fieldType: 'vector', parent: 'simpleFoam', source: 'flowRateInletVelocity' };
    const form = h('div.form');
    const row = (label, ctl, help) => h('label.row', h('span.row-label', label), h('span.row-ctl', ctl), help ? h('div.faint.dev-help', help) : null);
    const inp = (k, ph, list) => { const e = h('input.inp', { value: st[k], placeholder: ph || '', list: list || null }); if (list) e.setAttribute('list', list); e.addEventListener('input', () => { st[k] = e.value; }); return e; };
    const sel = (k, opts) => { const e = h('select.inp'); for (const [v, l] of opts) e.appendChild(h('option', { value: v, selected: v === st[k] }, l)); e.addEventListener('change', () => { st[k] = e.value; }); return e; };
    const titles = { bc: 'Yeni sınır koşulu', cloneBC: 'Sınır koşulunu klonla', fo: 'Yeni fonksiyon nesnesi', cloneSolver: 'Çözücü klonla', app: 'Yeni uygulama' };
    if (kind === 'cloneSolver') {
      const srcs = (await api.get('dev/sources', { kind: 'solver' })).list;
      const dl = h('datalist#dev-solvers', ...srcs.map((s) => h('option', { value: s.name }, s.rel)));
      const nameInp = inp('name', 'mySimpleFoam');
      const parInp = inp('parent', 'simpleFoam', 'dev-solvers');
      parInp.addEventListener('change', () => { if (!st.name) { st.name = 'my' + st.parent[0].toUpperCase() + st.parent.slice(1); nameInp.value = st.name; } });
      form.append(dl, row('Kaynak çözücü', parInp, `${srcs.length} çözücünün kaynağı bulundu. Klon, atasının şablonlarını, alan listesini ve ön kontrol kurallarını miras alır.`),
        row('Yeni ad', nameInp, 'EXE = $(FOAM_USER_APPBIN)/<ad> olarak derlenir; orijinal çözücü etkilenmez.'));
    } else if (kind === 'cloneBC') {
      const srcs = (await api.get('dev/sources', { kind: 'bc' })).list;
      const dl = h('datalist#dev-bcs', ...srcs.map((s) => h('option', { value: s.type }, `${s.field} · ${s.rel}`)));
      const nameInp = inp('name', 'myFlowRateInletVelocity');
      const srcInp = inp('source', 'flowRateInletVelocity', 'dev-bcs');
      srcInp.addEventListener('change', () => { if (!st.name) { st.name = 'my' + st.source[0].toUpperCase() + st.source.slice(1); nameInp.value = st.name; } });
      form.append(dl, row('Kaynak koşul', srcInp, `$FOAM_SRC içinde ${srcs.length} türetilmiş koşul. Sınıf adları ve TypeName yeni ada çevrilir, Make/options modülüne göre hazırlanır.`),
        row('Yeni tip adı', nameInp));
    } else {
      form.append(row(kind === 'bc' ? 'Tip adı' : 'Ad', inp('name', kind === 'bc' ? 'parabolicInlet' : kind === 'fo' ? 'myFieldStats' : 'myTool'),
        'Harfle başlamalı; yalnızca harf, rakam, _. Sınır koşulunda bu ad aynı zamanda "type" adıdır.'));
      if (kind === 'bc') {
        form.append(row('Temel', sel('base', [['fixedValue', 'fixedValue (Dirichlet)'], ['mixed', 'mixed (değer/gradyan karışımı)']])),
          row('Alan tipi', sel('fieldType', [['vector', 'vektör (U)'], ['scalar', 'skaler (p, T, k…)'], ['all', 'tümü (şablon sınıf)'], ['tensor', 'tensör'], ['symmTensor', 'simetrik tensör'], ['sphericalTensor', 'küresel tensör']])));
      }
    }
    modal({
      title: titles[kind], body: form,
      actions: [
        { label: 'Vazgeç' },
        { label: 'Oluştur', primary: true, onClick: async () => {
          try {
            const opts = kind === 'bc' ? { base: st.base, fieldType: st.fieldType } : kind === 'cloneSolver' ? { parent: st.parent } : kind === 'cloneBC' ? { source: st.source } : {};
            const r = await api.post('dev/create', { kind, name: st.name.trim(), opts });
            curProj = r.dir;
            curFile = (r.sources || []).find((f) => /\.(C|cxx)$/.test(f)) || null;
            projTab = 'code';
            toast(`${r.name} oluşturuldu`, 'ok');
            draw();
          } catch (e) {
            toast(e.message, 'error', 7000);
            return false;
          }
          return true;
        } },
      ],
    });
  }

  // ---------------------------------------------------------------------------------------------
  async function drawProject(host, dir) {
    const p = await api.get('dev/project', { project: dir });
    const st = projStatus(p);
    const sec = section(`${p.name}`, { badge: h('span.badge', { class: st.cls }, st.label) });
    host.appendChild(sec);
    const B = sec.body;
    const useBtn = p.built && S.case ? btn('Vakada kullan', () => useInCase(p), { icon: 'check', small: true, title: p.kind === 'lib' ? 'controlDict libs listesine ekle' : 'controlDict application yap' }) : null;
    B.appendChild(h('div.btn-row',
      btn('Derle', () => build('build'), { icon: 'hammer', primary: true, small: true, title: 'wmake' + (p.kind === 'lib' ? ' libso' : '') }),
      btn('Temiz derle', () => build('rebuild'), { icon: 'refresh', small: true, title: 'wclean + wmake' }),
      useBtn,
      h('span.grow'),
      iconBtn('dots', 'Diğer', (e) => menu(e.currentTarget, [
        { label: 'Temizle (wclean)', icon: 'trash', onClick: () => build('clean') },
        { label: 'Proje yolunu kopyala', icon: 'copy', onClick: () => { navigator.clipboard?.writeText(p.dir); toast('Kopyalandı', 'ok', 1200); } },
        '-',
        { label: 'Projeyi sil (çöpe taşı)', icon: 'trash', danger: true, onClick: async () => {
          if (!await confirmDialog(`${p.name} projesi çöpe taşınsın mı? (~/.myfoam/trash; derlenmiş kütüphane/uygulama yerinde kalır)`, { danger: true, ok: 'Sil' })) return;
          await api.post('dev/delete', { project: p.dir });
          curProj = null;
          draw();
        } },
      ]))));
    const meta = h('div.dev-meta.faint',
      h('span', `${KIND[p.kind] || '?'} → `, h('span.mono', p.targetPath || '?')),
      p.builtTime ? h('span', ` · derlendi ${ago(p.builtTime)}`) : null,
      p.parent ? h('span', ` · atası ${p.parent} (şablon ve ön kontrol mirası)`) : null);
    B.appendChild(meta);
    const tchips = Object.entries(p.types || {});
    if (tchips.length) {
      B.appendChild(h('div.dev-types', ...tchips.flatMap(([k, v]) => v.map((t) => h('span.chip', { title: TYPE_LABEL[k] || k }, h('b', t), ` ${TYPE_LABEL[k] || k}`)))));
    } else if (p.kind === 'lib' && p.built) {
      B.appendChild(h('div.warn-box', 'Kütüphane derlendi ama OpenFOAM yeni bir çalışma-zamanı tipi bildirmedi. TypeName/addToRunTimeSelectionTable satırlarını kontrol edin.'));
    }
    if (p.loadError) B.appendChild(h('div.error-box', h('b', 'Kütüphane yüklenemiyor: '), p.loadError, h('div', 'undefined symbol → Make/options içinde LIB_LIBS (-l…) eksik olabilir.')));

    const sub = h('div.stack');
    B.append(tabs([
      { id: 'code', label: 'Kod', icon: 'code' },
      { id: 'make', label: 'Make', icon: 'gear' },
      { id: 'out', label: 'Derleme çıktısı', icon: 'terminal', badge: p.lastBuild && p.lastBuild.rc ? h('span.badge.error', '!') : null },
    ], projTab, (id) => { projTab = id; drawSub(); }), sub);

    let ed = null;
    let lv = null;
    const disposeSub = () => { if (ed) { ed.dispose(); ed = null; } if (lv) { lv.dispose(); lv = null; } };
    addCleanup(disposeSub);

    async function drawSub() {
      if (ed && ed.isDirty() && curFile) {
        if (await confirmDialog(`${curFile} kaydedilsin mi?`, { ok: 'Kaydet' })) await saveFile();
      }
      disposeSub();
      clear(sub);
      if (projTab === 'code') drawCode();
      else if (projTab === 'make') await drawMake();
      else await drawOut();
    }

    // ---- code
    function drawCode() {
      const files = p.tree.filter((f) => !f.path.startsWith('logs/'));
      if (!curFile || !files.some((f) => f.path === curFile)) curFile = (files.find((f) => /\.(C|cxx)$/.test(f.path)) || files[0] || {}).path || null;
      const flist = h('div.tree.dev-files');
      for (const f of files) {
        const r = h('div.tree-node', { class: f.path === curFile ? 'active' : '', title: `${f.path} · ${bytes(f.size)} · ${ago(f.mtime)}` },
          icon(/^Make\//.test(f.path) ? 'gear' : /\.(H|hxx)$/.test(f.path) ? 'file' : 'code', 13), h('span', f.path), h('span.sz', bytes(f.size)));
        r.addEventListener('click', () => openFile(f.path));
        flist.appendChild(r);
      }
      const pathEl = h('span.mono.grow', curFile || '—');
      const edHost = h('div.editor-box.dev-editor');
      sub.append(h('div.dev-code', flist, h('div.stack.dev-code-main',
        h('div.hstack', icon('file', 14), pathEl,
          iconBtn('save', 'Kaydet (Ctrl+S)', () => saveFile()),
          iconBtn('plus', 'Yeni dosya', async () => {
            const n = await promptDialog('Yeni dosya (proje içinde yol)', 'myHelper.H');
            if (!n) return;
            await api.put('dev/file', { project: p.dir, path: n }, '');
            curFile = n;
            draw();
          }),
          iconBtn('dots', 'Diğer', (e) => menu(e.currentTarget, [
            { label: 'Yeniden adlandır…', disabled: !curFile, onClick: async () => {
              const n = await promptDialog('Yeni yol', curFile);
              if (!n || n === curFile) return;
              await api.post('dev/file/op', { project: p.dir, path: curFile, op: 'rename', to: n });
              toast('Make/files içindeki adı da güncellemeyi unutmayın', 'info', 5000);
              curFile = n; draw();
            } },
            { label: 'Sil', icon: 'trash', danger: true, disabled: !curFile, onClick: async () => {
              if (!await confirmDialog(`${curFile} silinsin mi?`, { danger: true, ok: 'Sil' })) return;
              await api.post('dev/file/op', { project: p.dir, path: curFile, op: 'delete' });
              curFile = null; draw();
            } },
          ]))),
        edHost)));
      if (curFile) openFile(curFile, null, edHost, pathEl, flist);
      else edHost.appendChild(empty('Dosya yok', 'file'));
    }
    async function openFile(path, line, edHost, pathEl, flist) {
      if (ed && ed.isDirty() && curFile && curFile !== path) {
        if (await confirmDialog(`${curFile} kaydedilsin mi?`, { ok: 'Kaydet' })) await saveFile();
      }
      edHost = edHost || sub.querySelector('.dev-editor');
      pathEl = pathEl || sub.querySelector('.dev-code-main .mono');
      flist = flist || sub.querySelector('.dev-files');
      if (!edHost) return;
      curFile = path;
      if (pathEl) pathEl.textContent = path;
      if (flist) for (const el of flist.children) el.classList.toggle('active', el.title.startsWith(path + ' '));
      const r = await api.get('dev/file', { project: p.dir, path });
      if (ed) { ed.dispose(); ed = null; }
      clear(edHost);
      ed = new CodeEditor(edHost, { value: r.text, language: langOf(path), readOnly: r.binary || r.truncated, onSave: () => saveFile() });
      const marks = (lastDiag && lastDiag.errors || []).filter((e) => e.file === path && e.line);
      if (marks.length) ed.setMarkers(marks.map((e) => ({ line: e.line, severity: 'error', message: e.message + (e.explain ? ' — ' + e.explain : '') })));
      if (line) setTimeout(() => ed && ed.gotoLine(line), 40);
    }
    async function saveFile() {
      if (!ed || !curFile) return;
      await api.put('dev/file', { project: p.dir, path: curFile }, ed.getValue());
      ed.markClean();
      toast('Kaydedildi', 'ok', 1200);
    }

    // ---- make
    async function drawMake() {
      const mk = await api.get('dev/make', { project: p.dir });
      const mods = mk.modules;
      const modInc = new Set(mods.map((m) => m.inc));
      const modLib = new Set(mods.map((m) => m.lib).filter(Boolean));
      const chosen = new Set(mods.filter((m) => mk.inc.includes(m.inc) || (m.lib && mk.libs.includes(m.lib))).map((m) => m.label));
      const grid = h('div.dev-mods');
      for (const m of mods) {
        const cb = h('input', { type: 'checkbox', checked: chosen.has(m.label) });
        cb.addEventListener('change', () => { if (cb.checked) chosen.add(m.label); else chosen.delete(m.label); });
        grid.appendChild(h('label.dev-mod', { title: `${m.inc}${m.lib ? '  ' + m.lib : ''}` }, cb, h('span', m.label)));
      }
      const extraInc = h('textarea.inp.mono.dev-ta', { rows: 3, spellcheck: false }, mk.inc.filter((t) => !modInc.has(t)).join('\n'));
      const extraLib = h('textarea.inp.mono.dev-ta', { rows: 3, spellcheck: false }, mk.libs.filter((t) => !modLib.has(t)).join('\n'));
      const filesTa = h('textarea.inp.mono.dev-ta', { rows: 6, spellcheck: false }, mk.filesText);
      sub.append(
        h('div.form-heading', 'Modüller (EXE_INC -I…/lnInclude + ' + mk.libsVar + ' -l…)'), grid,
        h('div.form-heading', 'Ek include satırları (EXE_INC)'), extraInc,
        h('div.form-heading', `Ek kütüphaneler (${mk.libsVar})`), extraLib,
        h('div.form-heading', 'Make/files (kaynak dosyalar + LIB/EXE hedefi)'), filesTa,
        h('div.btn-row.end', btn('Kaydet', async () => {
          const inc = [...mods.filter((m) => chosen.has(m.label)).map((m) => m.inc), ...extraInc.value.split(/\s+/).filter(Boolean)];
          const libs = [...mods.filter((m) => chosen.has(m.label) && m.lib).map((m) => m.lib), ...extraLib.value.split(/\s+/).filter(Boolean)];
          await api.post('dev/make', { project: p.dir, inc: [...new Set(inc)], libs: [...new Set(libs)], filesText: filesTa.value });
          toast('Make dosyaları kaydedildi', 'ok', 1500);
        }, { icon: 'save', small: true, primary: true })),
        h('div.faint', 'İpucu: derleme hatası "No such file" ya da "undefined reference" verirse, Derleme çıktısı sekmesindeki düzeltme düğmesi gereken modülü otomatik ekler.'));
    }

    // ---- output
    let lastDiag = null;
    async function drawOut(liveJob) {
      const diagBox = h('div.stack');
      const logHost = h('div.editor-box.dev-log');
      sub.append(diagBox, logHost);
      lv = new LogView(logHost, { follow: true });
      if (liveJob) {
        lv.setText(S.jobLogs.get(liveJob.id) || '');
        diagBox.append(h('div.info-box', spinner(), ` ${liveJob.title} sürüyor…`));
        const off = on('joblog', (ev) => { if (ev.job === liveJob.id && lv) lv.append(ev.text); });
        addCleanup(off);
        return;
      }
      try {
        const r = await api.get('dev/file', { project: p.dir, path: 'logs/log.wmake' });
        lv.setText(r.text);
      } catch { lv.setText('(henüz derleme günlüğü yok)'); }
      const d = await api.get('dev/diagnose', { project: p.dir });
      lastDiag = d;
      drawDiag(diagBox, d);
      const lines = (lv.getText() || '').split('\n');
      const marks = [];
      lines.forEach((l, i) => { if (/\berror\b|undefined reference|cannot find -l|No rule to make/.test(l)) marks.push({ line: i + 1, severity: 'error', message: l.slice(0, 200) }); });
      if (marks.length) { lv.markLines(marks); }
    }
    function drawDiag(box, d) {
      clear(box);
      if (d.ok === null) { box.appendChild(h('div.muted', d.summary)); return; }
      box.appendChild(h(d.ok ? 'div.ok-box' : d.errors.length ? 'div.error-box' : 'div.warn-box', h('b', d.summary),
        d.logTime ? h('span.faint', `  · ${ago(d.logTime)}`) : null));
      for (const e of d.errors) {
        const loc = e.file ? `${e.file}${e.line ? ':' + e.line : ''}${e.col ? ':' + e.col : ''}` : '';
        const it = h('div.item.dev-err', icon('error', 14),
          h('div.item-main',
            h('div.item-title', loc ? h('span.mono', loc + '  ') : null, e.message),
            e.explain ? h('div.item-sub', e.explain) : null,
            e.fixes && e.fixes.length ? h('div.btn-row', ...e.fixes.map((fx) => btn(fx.label, async (ev) => {
              ev.stopPropagation();
              const r = await api.post('dev/fix', { project: p.dir, fix: fx });
              toast(r.message, 'ok', 3000);
              if (await confirmDialog('Düzeltme uygulandı. Şimdi yeniden derlensin mi?', { ok: 'Derle' })) build('build');
            }, { small: true, icon: 'wand' }))) : null));
        if (e.file && e.line && e.inProject !== false && !e.file.startsWith('/')) {
          it.classList.add('clickable');
          it.addEventListener('click', () => { projTab = 'code'; curFile = e.file; drawSubThen(e.file, e.line); });
        }
        box.appendChild(it);
      }
    }
    async function drawSubThen(file, line) {
      disposeSub();
      clear(sub);
      drawCode();
      setTimeout(() => openFile(file, line), 30);
      const tb = B.querySelector('.tabs');
      if (tb) [...tb.children].forEach((t, i) => t.classList.toggle('active', i === 0));
    }

    async function build(target) {
      if (ed && ed.isDirty()) await saveFile();
      let j;
      try {
        j = await api.post('dev/build', { project: p.dir, target });
      } catch (e) { toast(e.message, 'error', 6000); return; }
      projTab = 'out';
      const tb = B.querySelector('.tabs');
      if (tb) [...tb.children].forEach((t, i) => t.classList.toggle('active', i === 2));
      disposeSub();
      clear(sub);
      await drawOut(j);
      const fin = await trackJob(j);
      if (target !== 'clean') {
        await refreshCatalog();
        toast(fin.status === 'done' ? `${p.name}: derleme başarılı` : `${p.name}: derleme başarısız — hatalara bakın`, fin.status === 'done' ? 'ok' : 'error', 4000);
      }
      if (curProj === p.dir && tab === 'projects') draw();
    }
    await drawSub();
  }

  async function useInCase(p) {
    if (p.kind === 'lib') {
      const r = await api.post('libs', { case: S.case, add: [p.target] });
      invalidateDicts('system/controlDict');
      toast(r.added.length ? `controlDict libs: lib${p.target}.so eklendi` : 'Zaten yüklü', 'ok');
    } else {
      await setDict('system/controlDict', ['application'], p.target);
      await refreshSummary();
      toast(`application = ${p.target}` + (p.parent ? ` (${p.parent} şablonları geçerli)` : ''), 'ok', 5000);
    }
    emit('files-changed', 'system/controlDict');
  }

  // =============================================================================================
  // Coded entries
  // =============================================================================================
  async function drawCoded(host) {
    host.appendChild(h('div.info-box', 'Kodlu nesneler vaka dosyalarının içine yazılan C++ parçalarıdır (codedFixedValue, coded FO, coded fvOption). ',
      'OpenFOAM bunları ilk çalıştırmada kendisi derler; myFoam çözücüyü çalıştırmadan "derlemeyi dene" ile hataları satır satır gösterir. ',
      'Ayrı proje gerektirmez; daha büyük kodlar için Projeler sekmesini kullanın.'));
    if (!S.case) { host.appendChild(empty('Kodlu nesneler için önce bir vaka açın.', 'folder', btn('Vaka paneli', () => navigate('case'), { small: true }))); return; }
    const r = await api.get('coded', { case: S.case });
    const mesh = S.mesh && S.mesh.exists ? S.mesh : null;
    const patches = mesh ? mesh.patches.filter((x) => !['processor', 'empty'].includes(x.type)).map((x) => x.name) : [];
    const fields = (S.summary.fields0 || []).map((f) => f.name).filter((f) => !/^(cellLevel|pointLevel|nSurfaceLayers)$/.test(f));
    host.appendChild(h('div.btn-row',
      btn('Kodlu sınır koşulu', () => newCodedDialog('bc', { patches, fields, onCreated: () => draw() }), { icon: 'boundary', small: true, primary: true, disabled: !patches.length }),
      btn('Kodlu fonksiyon nesnesi', () => newCodedDialog('fo', { onCreated: () => draw() }), { icon: 'chart', small: true }),
      btn('Kodlu kaynak (fvOption)', () => newCodedDialog('fvOption', { onCreated: () => draw() }), { icon: 'flask', small: true })));
    const list = h('div.list');
    if (!r.entries.length) list.appendChild(empty('Bu vakada kodlu girdi yok.', 'code'));
    const KL = { bc: 'Sınır koşulu', fo: 'Fonksiyon nesnesi', fvOption: 'fvOption kaynağı' };
    for (const e of r.entries) {
      const it = h('div.item', icon(e.kind === 'bc' ? 'boundary' : e.kind === 'fo' ? 'chart' : 'flask', 15),
        h('div.item-main', h('div.item-title', e.name, h('span.faint', `  ${e.type}`)),
          h('div.item-sub', `${KL[e.kind]} · ${e.file} → ${e.path.join('/')} · bloklar: ${e.keys.join(', ') || '—'}`)),
        btn('Düzenle', () => openCodedEditor({ file: e.file, path: e.path, title: e.name }), { small: true, icon: 'code' }));
      list.appendChild(it);
    }
    host.appendChild(list);
    host.appendChild(h('div.faint', 'Not: kodlu girdiler için OpenFOAM\'da allowSystemOperations açık olmalıdır (v2606 varsayılanı açık). Derlenen kod vakanın dynamicCode/ klasörüne yazılır.'));
  }

  // =============================================================================================
  // Libraries
  // =============================================================================================
  async function drawLibs(host) {
    const reg = await api.get('userlibs');
    host.appendChild(h('div.btn-row',
      btn('Yeniden tara', async () => {
        const r = await api.post('userlibs/scan', { force: true });
        await refreshCatalog();
        toast(`${r.libs.length} kütüphane, ${r.apps.length} uygulama tarandı`, 'ok');
        draw();
      }, { icon: 'refresh', small: true }),
      h('span.faint', `Sorgu çözücüsü: ${reg.probe} · son tarama ${reg.scanned ? ago(reg.scanned) : '—'}`)));
    const libsSec = section(`Kendi kütüphaneleriniz (${reg.libs.length})`, {});
    if (!reg.libs.length) libsSec.body.appendChild(empty('$FOAM_USER_LIBBIN içinde kütüphane yok. Projeler sekmesinden bir sınır koşulu ya da fonksiyon nesnesi derleyin.', 'lib'));
    for (const l of reg.libs) {
      const types = Object.entries(l.types || {});
      const it = h('div.item.dev-lib', icon('lib', 15),
        h('div.item-main',
          h('div.item-title', l.file, l.site ? h('span.badge.info', 'site') : null, l.stale ? h('span.badge.warn', 'eski') : null, l.loadError ? h('span.badge.error', 'yüklenemiyor') : null),
          h('div.item-sub', types.length ? types.map(([k, v]) => `${TYPE_LABEL[k] || k}: ${v.join(', ')}`).join(' · ') : 'yeni çalışma-zamanı tipi yok'),
          l.loadError ? h('div.item-sub.err-text', l.loadError) : null,
          l.project ? h('div.item-sub', 'kaynak: ', h('a', { href: '#' }, l.project.split(/[\\/]/).pop())) : null),
        S.case ? btn('Vakaya yükle', async () => {
          const r = await api.post('libs', { case: S.case, add: [l.name] });
          toast(r.added.length ? `lib${l.name}.so eklendi` : 'Zaten yüklü', 'ok');
          draw();
        }, { small: true }) : null);
      const a = it.querySelector('a');
      if (a) a.addEventListener('click', (ev) => { ev.preventDefault(); curProj = l.project; tab = 'projects'; navigate('dev', { tab: 'projects', project: l.project }); });
      libsSec.body.appendChild(it);
    }
    host.appendChild(libsSec);
    const appsSec = section(`Kendi uygulamalarınız (${reg.apps.length})`, {});
    if (!reg.apps.length) appsSec.body.appendChild(h('div.muted', '$FOAM_USER_APPBIN boş. Projeler → "Çözücü klonla" ile başlayabilirsiniz.'));
    for (const a of reg.apps) {
      appsSec.body.appendChild(h('div.item', icon('cpu', 15),
        h('div.item-main', h('div.item-title', a.name, a.stale ? h('span.badge.warn', 'eski') : null),
          h('div.item-sub', a.parent ? `atası ${a.parent}: şablonlar, alanlar ve ön kontrol bu çözücü gibi` : 'atası bilinmiyor — şablon uygulanmaz')),
        S.case ? btn('application yap', async () => {
          await setDict('system/controlDict', ['application'], a.name);
          await refreshSummary();
          toast(`application = ${a.name}`, 'ok');
        }, { small: true }) : null));
    }
    host.appendChild(appsSec);
    if (S.case) {
      const cl = await api.get('libs', { case: S.case });
      const cs = section(`Bu vakanın kütüphaneleri (controlDict libs: ${cl.libs.length})`, {});
      if (!cl.libs.length) cs.body.appendChild(h('div.muted', 'controlDict içinde libs girdisi yok.'));
      for (const l of cl.libs) {
        const state = !l.found ? (l.other.length ? `başka sürüm için derlenmiş (${l.other.map((o) => o.version).join(', ')})` : 'BULUNAMADI') : l.path;
        cs.body.appendChild(h('div.item', icon(l.found ? 'check' : 'error', 14),
          h('div.item-main', h('div.item-title', h('span.mono', l.token), l.user ? h('span.badge.info', 'kendi') : null, l.stale ? h('span.badge.warn', 'eski') : null),
            h('div.item-sub', { class: l.found ? '' : 'err-text' }, state)),
          iconBtn('x', 'libs listesinden kaldır', async () => {
            await api.post('libs', { case: S.case, remove: [l.name] });
            invalidateDicts('system/controlDict');
            draw();
          })));
      }
      host.appendChild(cs);
    }
  }

  await draw();
  return () => {
    runCleanups();
    sc.dispose();
    if (widened) { de.style.setProperty('--panel-w', prevW || '470px'); window.dispatchEvent(new Event('resize')); }
  };
}
