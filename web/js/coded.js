// Kodlu (dynamicCode) girdiler için C++ düzenleyici: codedFixedValue/codedMixed, coded FO, coded fvOptions
import { api } from './api.js';
import { S, trackJob, invalidateDicts, emit } from './store.js';
import { h, btn, icon, toast, modal, clear, menu, spinner } from './ui.js';
import { CodeEditor } from './editor.js';

let SNIPS = null;
export async function codedMeta() {
  if (!SNIPS) SNIPS = await api.get('coded', { case: S.case });
  return SNIPS;
}

const KEY_LABEL = {
  code: 'code', codeInclude: 'include', localCode: 'yardımcı', codeOptions: 'derleme seç.', codeLibs: 'kütüphaneler',
  codeExecute: 'execute', codeWrite: 'write', codeRead: 'read', codeEnd: 'end', codeData: 'üyeler',
  codeAddSup: 'addSup', codeCorrect: 'correct', codeConstrain: 'constrain',
};

/** Open the C++ editor for one coded entry. Resolves when the dialog closes. */
export async function openCodedEditor({ file, path, title, onSaved }) {
  const ent = await api.get('coded/entry', { case: S.case, file, path: JSON.stringify(path) });
  const meta = await codedMeta();
  const snips = (meta.snippets || {})[ent.kind] || [];
  const keys = ent.keys;
  const codes = { ...ent.codes };
  let active = keys.find((k) => (codes[k] || '').trim()) || keys[0];
  const editors = {};
  const hosts = {};
  const errsByKey = {};
  const tabsBar = h('div.tabs.coded-tabs');
  const helpEl = h('div.coded-help');
  const edArea = h('div.coded-area');
  const status = h('div.coded-status');
  const errList = h('div.coded-errors');
  let dirty = false;

  function drawTabs() {
    clear(tabsBar);
    for (const k of keys) {
      const has = (editors[k] ? editors[k].getValue() : codes[k] || '').trim();
      const ne = (errsByKey[k] || []).length;
      const t = h('button.tab', { type: 'button', class: (k === active ? 'active ' : '') + (has ? 'has' : 'empty'), title: ent.help[k] || k },
        h('span', KEY_LABEL[k] || k), ne ? h('span.badge.error', String(ne)) : null);
      t.addEventListener('click', () => show(k));
      tabsBar.appendChild(t);
    }
  }
  function ensure(k) {
    if (editors[k]) return editors[k];
    const host = h('div.editor-box.coded-editor');
    hosts[k] = host;
    edArea.appendChild(host);
    editors[k] = new CodeEditor(host, {
      value: codes[k] || '', language: ['codeOptions', 'codeLibs'].includes(k) ? 'shell' : 'cpp',
      onChange: () => { dirty = true; }, onSave: () => save(),
    });
    if (errsByKey[k]) editors[k].setMarkers(errsByKey[k].map((e) => ({ line: e.line, severity: e.severity, message: e.message })));
    return editors[k];
  }
  function show(k) {
    active = k;
    ensure(k);
    for (const [kk, el] of Object.entries(hosts)) el.style.display = kk === k ? '' : 'none';
    helpEl.textContent = ent.help[k] || '';
    drawTabs();
  }
  function collect() {
    for (const [k, ed] of Object.entries(editors)) codes[k] = ed.getValue();
    return codes;
  }
  async function save(quiet) {
    await api.post('coded/entry', { case: S.case, file, path, codes: collect() });
    for (const ed of Object.values(editors)) ed.markClean && ed.markClean();
    dirty = false;
    invalidateDicts(file);
    emit('files-changed', file);
    if (!quiet) toast('Kod kaydedildi', 'ok', 1500);
    onSaved && onSaved();
  }
  async function test() {
    await save(true);
    clear(status);
    clear(errList);
    status.append(spinner(), h('span', ent.kind === 'fvOption'
      ? ' Çözücü -dry-run ile bir adım çalıştırılıyor (kod derlenir)…'
      : ' OpenFOAM kodu derliyor… (ilk derleme 15-40 s sürebilir; kod değişmedikçe tekrar derlenmez)'));
    let job;
    try {
      job = await api.post('coded/test', { case: S.case, file, path });
    } catch (e) {
      clear(status);
      status.appendChild(h('div.error-box', e.message));
      return;
    }
    await trackJob(job);
    const res = await api.get('coded/result', { case: S.case, file, path: JSON.stringify(path) });
    showResult(res);
  }
  function showResult(res) {
    for (const k of Object.keys(errsByKey)) delete errsByKey[k];
    const mine = res.errors.filter((e) => e.sameEntry);
    for (const e of mine) (errsByKey[e.key] = errsByKey[e.key] || []).push(e);
    for (const k of keys) {
      if (errsByKey[k]) ensure(k);
      if (editors[k]) editors[k].setMarkers((errsByKey[k] || []).map((e) => ({ line: e.line, severity: e.severity, message: e.message })));
    }
    clear(status);
    clear(errList);
    const others = res.errors.filter((e) => !e.sameEntry && e.severity === 'error');
    if (res.status === 'ok') {
      status.appendChild(h('div.ok-box', icon('check', 14), ' Derlendi — kod hatasız. Çözücü bu derlenmiş kütüphaneyi yeniden kullanır.'));
    } else if (res.status === 'error') {
      const n = mine.filter((e) => e.severity === 'error').length;
      status.appendChild(h('div.error-box', `${n} derleme hatası` + (others.length ? ` (+${others.length} başka kodlu girdide)` : '')));
    } else if (res.status === 'runtime') {
      status.appendChild(h('div.warn-box', h('b', 'Kod derlendi, '), 'ama deneme çalıştırması durdu (çalışma zamanı hatası):', h('pre.evidence', res.fatal)));
    } else if (res.status === 'blocked') {
      status.appendChild(h('div.warn-box', h('b', 'OpenFOAM\'un Windows sürümü kodlu girdileri çalıştırmıyor. '),
        'Bu sürümde güvenlik denetimi her kullanıcıyı "yönetici" sayar ve codedFixedValue / coded / codedSource girdilerini reddeder. ',
        'Aynı kodu Derleyici → Yeni proje (sınır koşulu ya da fonksiyon nesnesi) ile derleyip kullanabilirsiniz; ',
        'kodlu girdiler WSL modunda (myFoam.ini: mode=wsl) da çalışır.'));
    } else {
      status.appendChild(h('div.error-box', h('b', 'Derleme başarısız. '), 'Ayrıntı günlükte:', h('pre.evidence', res.fatal || '')));
    }
    for (const e of [...mine, ...others]) {
      const it = h('div.item.coded-err', { class: e.severity },
        icon(e.severity === 'error' ? 'error' : 'alert', 14),
        h('div.item-main',
          h('div.item-title', h('span.mono', `${KEY_LABEL[e.key] || e.key}:${e.line}${e.col ? ':' + e.col : ''}`), ' ', e.message),
          e.explain ? h('div.item-sub', e.explain) : null,
          !e.sameEntry ? h('div.item-sub', `başka girdi: ${e.file} → ${(e.path || []).join('/')}`) : null));
      if (e.sameEntry) it.addEventListener('click', () => { show(e.key); editors[e.key].gotoLine(e.line); });
      errList.appendChild(it);
    }
    drawTabs();
  }
  function insertSnippet(s) {
    const ed = ensure(s.key);
    show(s.key);
    const cur = ed.getValue();
    ed.setValue(cur.trim() ? cur.replace(/\s*$/, '') + '\n\n' + s.text + '\n' : s.text + '\n');
    dirty = true;
    drawTabs();
  }

  const snipBtn = btn('Şablon ekle', (ev) => menu(ev.currentTarget, snips.length
    ? snips.map((s) => ({ label: s.label + (s.field && s.field !== 'any' ? ` (${s.field})` : ''), icon: 'wand', onClick: () => insertSnippet(s) }))
    : [{ label: 'Bu tür için şablon yok', disabled: true }]), { icon: 'wand', small: true });
  const info = h('div.coded-info.faint',
    h('span.mono', ent.type), ' · ', file, ' → ', path.join('/'), ent.name ? ` · ad: ${ent.name}` : '');
  const m = modal({
    title: `C++ kodu — ${title || ent.name || path.join('/')}`,
    wide: true,
    body: h('div.coded-wrap', info, tabsBar, helpEl, edArea,
      h('div.btn-row', snipBtn, h('span.grow'),
        btn('Kaydet', () => save(), { icon: 'save', small: true }),
        btn('Kaydet ve derlemeyi dene', () => test(), { icon: 'hammer', small: true, primary: true })),
      status, errList),
    onClose: () => { for (const ed of Object.values(editors)) ed.dispose(); },
  });
  m.box.classList.add('coded-modal');
  show(active);
  return { close: m.close, isDirty: () => dirty };
}

/** Wizard: new coded BC / FO / fvOption in the open case. */
export async function newCodedDialog(kind, { patches = [], fields = [], onCreated } = {}) {
  const meta = await codedMeta();
  const snips = (meta.snippets || {})[kind] || [];
  const st = { name: kind === 'bc' ? 'myBC' : kind === 'fo' ? 'myFunction' : 'mySource', snippet: snips[0] && snips[0].id,
    patch: patches[0] || '', field: fields.includes('U') ? 'U' : fields[0] || '', fields: '(T)', cellZone: '' };
  const body = h('div.form');
  const inp = (k, ph) => { const e = h('input.inp', { value: st[k], placeholder: ph || '' }); e.addEventListener('input', () => { st[k] = e.value; }); return e; };
  const sel = (k, opts) => { const e = h('select.inp'); for (const o of opts) e.appendChild(h('option', { value: o[0], selected: o[0] === st[k] }, o[1])); e.addEventListener('change', () => { st[k] = e.value; }); return e; };
  const rowEl = (label, ctl, help) => h('label.row', h('span.row-label', label), h('span.row-ctl', ctl), help ? h('div.faint', help) : null);
  body.appendChild(rowEl('Ad (dynamicCode kütüphane adı)', inp('name')));
  if (kind === 'bc') {
    body.appendChild(rowEl('Yama', sel('patch', patches.map((p) => [p, p]))));
    body.appendChild(rowEl('Alan', sel('field', fields.map((f) => [f, f]))));
  }
  if (kind === 'fvOption') {
    body.appendChild(rowEl('Alanlar', inp('fields', '(T) veya (h) veya (U)'), 'Kaynak eklenecek denklemin alanı; vektör kaynak için (U).'));
    body.appendChild(rowEl('cellZone (boş = tüm hacim)', inp('cellZone')));
  }
  body.appendChild(rowEl('Başlangıç şablonu', sel('snippet', snips.map((s) => [s.id, s.label + (s.field && s.field !== 'any' ? ` (${s.field})` : '')]))));
  const titles = { bc: 'Yeni kodlu sınır koşulu', fo: 'Yeni kodlu fonksiyon nesnesi', fvOption: 'Yeni kodlu kaynak (fvOption)' };
  return new Promise((resolve) => {
    modal({
      title: titles[kind], body,
      actions: [
        { label: 'Vazgeç', onClick: () => resolve(null) },
        { label: 'Oluştur ve düzenle', primary: true, onClick: async () => {
          const opts = { name: st.name, snippet: st.snippet };
          if (kind === 'bc') Object.assign(opts, { patch: st.patch, field: st.field, vector: /^U/.test(st.field) || (S.summary.fields0 || []).some((f) => f.name === st.field && /Vector/.test(f.class || '')) });
          if (kind === 'fvOption') Object.assign(opts, { fields: st.fields, cellZone: st.cellZone, vector: /\bU\b/.test(st.fields) });
          try {
            const r = await api.post('coded/create', { case: S.case, kind, opts });
            invalidateDicts();
            emit('files-changed', r.file);
            onCreated && onCreated(r);
            resolve(r);
            setTimeout(() => openCodedEditor({ file: r.file, path: r.path, title: st.name }), 50);
          } catch (e) {
            toast(e.message, 'error', 6000);
            return false;
          }
          return true;
        } },
      ],
    });
  });
}
