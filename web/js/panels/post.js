// Son İşlem Fonksiyonları: OpenFOAM fonksiyon nesnelerini (functionObject) yapılandırma, postProcess veya
// çözücü -postProcess ile çalıştırma ve çıktılarını (alanlar, tablolar, grafikler, VTK) gösterme.
// Sözlük üretimi, planlama ve çıktı toplama sunucuda: server/postproc.py, uçlar server/ext_post.py.
import { api } from '../api.js';
import { S, scope, emit, trackJob, regions, isMultiRegion, refreshSummary } from '../store.js';
import { h, btn, iconBtn, input, select, toggle, vecInput, modal, section, toast, menu, icon, clear, fmt, empty, badge, confirmDialog, debounce } from '../ui.js';
import { Plot } from '../plot.js';
import { scene, loadVtk, pickPoint, addLine, marker, refreshTree } from '../scene.js';
import { navigate, diagnoseJob } from '../actions.js';

let CAT = null;            // /api/post/catalog (does not change while the page is open)
let FUNCLIST = null;       // postProcess -list (installed configured functions)
const REGION = new Map();  // case -> chosen region (multi-region cases)
const DEF_SETTINGS = { times: { mode: 'latest', value: '', zero: false }, parallel: 'auto', reconstruct: true };
const PLOT_SERIES = 10;    // series drawn by default; the rest can be switched on in the legend
const NAME_RE = /^[A-Za-z][A-Za-z0-9_]{0,47}$/;

const clone = (o) => (o === undefined ? undefined : JSON.parse(JSON.stringify(o)));
const byId = (id) => CAT.entries.find((e) => e.id === id);
const uid = () => 'f' + Date.now().toString(36) + Math.random().toString(36).slice(2, 6);
const shortClass = (c) => String(c || '').replace(/^(vol|surface|point)/, '').replace(/Field$/, '');
const num = (v) => (v === '' || v === null || v === undefined ? null : v);
const tnum = (t) => { const x = Number(t); return Number.isFinite(x) ? x : 0; };

function modeOf(f) {
  if (f.kind === 'func') return (f.params && f.params.mode) || 'utility';
  const e = byId(f.kind);
  return e ? e.mode : 'utility';
}

function visible(p, vals) {
  if (!p.when) return true;
  return Object.entries(p.when).every(([k, want]) => (Array.isArray(want) ? want.includes(vals[k]) : vals[k] === want));
}

/** Div-based form row (a <label> row would forward clicks to its first button: chips, pick buttons…). */
function prow(label, control, help, opts = {}) {
  const lab = h('span.row-label', label, opts.unit ? h('span.unit', opts.unit) : null);
  if (help) lab.appendChild(h('span.help', { tabindex: 0 }, '?', h('span.help-pop', help)));
  return h('div.row', { class: opts.cls || '' }, lab, h('span.row-ctl', control));
}

const parseNums = (s) => (String(s).match(/-?[\d.]+(?:e[-+]?\d+)?/gi) || []).map(Number);

// ---------------------------------------------------------------------------------------------------------------
export default async function render(root) {
  if (!S.case) { root.appendChild(empty('Önce bir vaka açın.', 'folder')); return undefined; }
  const sc = scope();
  const plots = new Set();
  const helpers = new Set();      // 3D helper objects / markers drawn while editing
  const dimmed = new Set();       // patches made translucent to show VTK outputs
  let disposed = false;
  let running = false;
  let dirty = false;
  if (!CAT) CAT = await api.get('post/catalog');

  const multi = isMultiRegion();
  const regs = multi ? regions().filter((r) => r.split !== false) : [];
  const P = {
    region: multi ? (REGION.get(S.case) || (regs.find((r) => r.kind === 'fluid') || regs[0] || {}).name || '') : '',
    funcs: [], settings: clone(DEF_SETTINGS), ctx: null, editing: null, plan: null, runError: null,
  };

  const load = async () => {
    const st = await api.get('post/state', { case: S.case, region: P.region });
    P.funcs = st.funcs || [];
    const s = st.settings || {};
    P.settings = { ...clone(DEF_SETTINGS), ...s, times: { ...DEF_SETTINGS.times, ...(s.times || {}) } };
    P.ctx = st.context;
  };
  await load();

  const saveNow = async () => {
    dirty = false;
    try { await api.post('post/save', { case: S.case, funcs: P.funcs, settings: P.settings }); } catch (e) { toast(e.message, 'error'); }
  };
  const saveSoon = debounce(saveNow, 400);
  const markDirty = () => { dirty = true; saveSoon(); };

  // ---- layout
  const top = h('div.post-top');
  const addBtn = btn('Fonksiyon ekle', () => openCatalog(), { small: true, icon: 'plus', primary: true });
  const listSec = section('Fonksiyonlar', { id: 'post-funcs', actions: [addBtn] });
  const runSec = section('Çalıştır', { id: 'post-run' });
  const outSec = section('Çıktılar', { id: 'post-out', actions: [iconBtn('refresh', 'Çıktıları yeniden tara', () => loadLast(true))] });
  root.append(top, listSec, runSec, outSec);

  // ---- context helpers ------------------------------------------------------------------------------------------
  const ctxFields = (cls) => (P.ctx.fields || []).filter((f) => {
    if (cls === 'surface') return f.class.startsWith('surface');
    if (f.class.startsWith('point')) return false;
    if (cls === 'vector') return f.class.includes('Vector');
    if (cls === 'scalar') return f.class.includes('Scalar') && !f.class.startsWith('surface');
    return true;
  }).map((f) => f.name);
  const patchList = () => (P.ctx.patches || []).filter((p) => !['empty', 'wedge', 'processor'].includes(p.type));
  const walls = () => P.ctx.walls || [];
  const isWall = (p) => p.type === 'wall' || /Wall$/.test(p.type);
  const flowPatches = () => patchList().filter((p) => !isWall(p) && !p.type.startsWith('symmetry') && p.type !== 'cyclic' && p.type !== 'cyclicAMI');
  const guessPatch = (role) => {
    const fp = flowPatches();
    const re = role === 'outlet' ? /out/i : /in/i;
    const hit = fp.find((p) => re.test(p.name) && !(role === 'inlet' && /out/i.test(p.name)));
    if (hit) return hit.name;
    if (!fp.length) return '';
    return role === 'outlet' ? fp[fp.length - 1].name : fp[0].name;
  };
  const bounds = () => P.ctx.bounds;
  const centre = () => (bounds() ? [0, 1, 2].map((i) => (bounds()[0][i] + bounds()[1][i]) / 2) : [0, 0, 0]);
  const round = (v) => v.map((x) => Number(Number(x).toPrecision(6)));
  const lineDefault = () => {
    const b = bounds();
    if (!b) return { start: [0, 0, 0], end: [1, 0, 0] };
    const c = centre();
    return { start: round([b[0][0], c[1], c[2]]), end: round([b[1][0], c[1], c[2]]) };
  };
  const seedDefault = () => {
    const b = bounds();
    if (!b) return { start: [0, 0, 0], end: [0, 1, 0] };
    const x = b[0][0] + (b[1][0] - b[0][0]) * 0.02;
    const c = centre();
    return { start: round([x, b[0][1], c[2]]), end: round([x, b[1][1], c[2]]) };
  };
  const allTimes = () => {
    const t = P.ctx.times;
    return [...new Set([...(t.root || []), ...(t.proc || [])])].sort((a, b) => tnum(a) - tnum(b));
  };
  const resultsTime = () => {
    const times = (S.summary && S.summary.times) || [];
    const t = scene.state.time;
    return t && t !== 'latest' && times.includes(t) ? t : (times[times.length - 1] || '');
  };
  const inControlDict = (f) => {
    const c = P.ctx.inControlDict || { names: [], calls: [] };
    return f.kind === 'func' ? c.calls.includes(f.params.func) : c.names.includes(f.name);
  };

  const uniqueName = (base) => {
    let b = String(base).replace(/[^A-Za-z0-9_]/g, '');
    if (!/^[A-Za-z]/.test(b)) b = 'f' + b;
    b = b.slice(0, 40);
    let n = b;
    let i = 2;
    while (P.funcs.some((f) => f.name === n)) n = `${b}${i++}`;
    return n;
  };

  /** New function of a catalog kind with its default parameters (positions taken from the mesh). */
  const newFunc = (kind, over = {}) => {
    const e = byId(kind);
    const params = {};
    for (const p of e.params) {
      if (p.def !== null && p.def !== undefined) params[p.k] = clone(p.def);
    }
    if (kind === 'sets') params.lines = [{ name: 'line1', ...lineDefault(), nPoints: 100 }];
    if (kind === 'surfaces') params.surfaces = [{ name: 'plane1', kind: 'cuttingPlane', point: round(centre()), normal: [0, 0, 1] }];
    if (kind === 'probes') params.points = [round(centre())];
    if (kind === 'cuttingPlane') params.point = round(centre());
    if (kind === 'streamLine') Object.assign(params, seedDefault());
    if (kind === 'pressureDrop') { params.patch1 = guessPatch('inlet'); params.patch2 = guessPatch('outlet'); }
    if (kind === 'surfaceFieldValue') params.patches = flowPatches().map((p) => p.name).slice(0, 6);
    Object.assign(params, over.params || {});
    return { id: uid(), kind, name: uniqueName(over.name || kind), enabled: true, params };
  };

  // ---- 3D helpers while editing ---------------------------------------------------------------------------------
  // boundary patches turn translucent while helpers or VTK outputs are shown (they would hide them)
  const dimPatches = () => {
    for (const id of scene.v.ids('patches')) { if (!dimmed.has(id)) { scene.v.setOpacity(id, 0.25); dimmed.add(id); } }
  };
  const undim = () => {
    for (const id of dimmed) if (scene.v.has(id)) scene.v.setOpacity(id, 1);
    dimmed.clear();
  };
  const clearHelpers = () => {
    for (const id of helpers) {
      if (id.startsWith('m:')) scene.v.removeMarker(id.slice(2)); else scene.v.remove(id);
    }
    helpers.clear();
    if (!scene.v.ids('post').some((id) => scene.v.get(id).visible)) undim();
    refreshTree();
  };
  const helperLine = (id, a, b) => {
    if (!a || !b || a.length !== 3 || b.length !== 3) return;
    addLine(id, a, b, [0.3, 0.9, 0.5], 'helpers');
    helpers.add(id);
    dimPatches();
  };
  const helperPoint = (id, p, label) => {
    if (!p || p.length !== 3) return;
    marker(id, p, label, 'var(--accent)');
    helpers.add('m:' + id);
    dimPatches();
  };

  // ---- top bar --------------------------------------------------------------------------------------------------
  const drawTop = () => {
    clear(top);
    const c = P.ctx;
    const t = c.times || { root: [], proc: [], nProcs: 0 };
    const at = allTimes();
    top.append(h('div.post-info',
      h('span.chip', icon('cpu', 13), h('span', 'Çözücü'), h('b.mono', c.application || '—')),
      h('span.chip', icon('clock', 13), h('span', 'Zamanlar'), h('b.mono', at.length ? `${at[0]} … ${at[at.length - 1]}` : '—')),
      t.nProcs ? h('span.chip', icon('layers', 13), h('span', 'Ayrıştırılmış'), h('b.mono', String(t.nProcs))) : null,
      multi ? h('span.hstack', h('span.muted', 'Bölge'), select(regs.map((r) => [r.name, r.name]), P.region, async (v) => {
        P.region = v; REGION.set(S.case, v); P.editing = null; clearHelpers(); await load(); drawAll();
      })) : null));
    if (c.application && !c.solverOk) {
      top.append(h('div.warn-box', h('span', 'Çözücü bu OpenFOAM kurulumunda bulunamadı; çözücü gerektiren fonksiyonlar (y+, duvar kayma gerilmesi, kuvvetler…) çalışmaz:'), ' ', h('b.mono', c.application)));
    }
    if (!at.length) top.append(h('div.warn-box', 'Vakada zaman klasörü yok; önce çözümü çalıştırın.'));
  };

  // ---- function list --------------------------------------------------------------------------------------------
  const quickStarts = () => {
    const solid = multi && (regs.find((r) => r.name === P.region) || {}).kind === 'solid';
    const items = solid ? [
      ['fieldMinMax', 'Sıcaklık min/maks', { params: { fields: ['T'] } }],
      ['volFieldValue', 'Ortalama sıcaklık', { params: { fields: ['T'] } }],
      ['cuttingPlane', 'Kesit düzlemi', { params: { fields: ['T'] } }],
    ] : [
      ['mag', 'Hız büyüklüğü |U|', {}],
      ['Q', 'Q-kriteri', {}],
      ['pressure', 'Basınç katsayısı Cp', {}],
      ['surfaceFieldValue', 'Giriş/çıkış debisi', {}],
      ['yPlus', 'y+', {}],
      ['forceCoeffs', 'Kuvvet katsayıları', {}],
      ['cuttingPlane', 'Kesit düzlemi', {}],
      ['streamLine', 'Akım çizgileri', {}],
    ].filter(([k]) => !(['yPlus', 'forceCoeffs'].includes(k) && !walls().length) && !(k === 'surfaceFieldValue' && !flowPatches().length));
    return h('div.post-quick', items.map(([k, label, over]) => btn(label, () => {
      const f = newFunc(k, over);
      P.funcs.push(f);
      markDirty();
      drawList();
      drawRunCount();
    }, { small: true, icon: 'plus' })));
  };

  const summaryOf = (f, e) => {
    const out = [];
    for (const p of e ? e.params : []) {
      if (!visible(p, f.params)) continue;
      let v = f.params[p.k];
      if (v === undefined || v === null || v === '') {
        if (p.type === 'patches' && p.wall) v = 'tüm duvarlar';
        else continue;
      }
      if (p.type === 'lines' || p.type === 'surfaces') v = v.map((x) => x.name).join(', ');
      else if (p.type === 'points') v = String(v.length);
      else if (p.type === 'vector' && Array.isArray(v)) v = `(${v.join(' ')})`;
      else if (p.type === 'select') v = (p.opts.find((o) => o[0] === v) || [v, v])[1];
      else if (Array.isArray(v)) v = v.join(' ');
      else if (typeof v === 'boolean') v = v ? 'evet' : 'hayır';
      out.push(h('span.post-kv', h('span', p.label), h('b.mono', String(v))));
      if (out.length >= 4) break;
    }
    return out;
  };

  const fnCard = (f) => {
    const e = byId(f.kind);
    const solver = modeOf(f) === 'solver';
    const card = h('div.post-fn', { class: f.enabled ? '' : 'off', dataset: { fn: f.name } });
    card.append(
      toggle(f.enabled, (v) => { f.enabled = v; card.classList.toggle('off', !v); markDirty(); drawRunCount(); }, { title: 'Etkin / devre dışı' }),
      h('div.post-fn-main',
        h('div.post-fn-title', h('span.mono', f.name), h('span.muted', e ? e.label : f.kind)),
        h('div.post-fn-sub', summaryOf(f, e))),
      solver ? h('span.badge.warn', { title: 'Türbülans / termofiziksel model gerekir: çözücü -postProcess kipinde çalışır' }, 'çözücü')
        : h('span.badge.info', { title: 'postProcess yardımcı programıyla çalışır' }, 'postProcess'),
      inControlDict(f) ? h('span.badge.ok', { title: 'Bu fonksiyon system/controlDict içinde de var (çözüm sırasında çalışır)' }, 'controlDict') : null,
      iconBtn('play', 'Yalnızca bunu çalıştır', () => run([f])),
      iconBtn('gear', 'Düzenle', () => { P.editing = { id: f.id, w: clone(f), isNew: false }; drawList(); }),
      iconBtn('dots', 'Diğer işlemler', (ev) => menu(ev.currentTarget, [
        { label: 'Çoğalt', icon: 'copy', onClick: () => { const c = clone(f); c.id = uid(); c.name = uniqueName(f.name); P.funcs.splice(P.funcs.indexOf(f) + 1, 0, c); markDirty(); drawList(); drawRunCount(); } },
        { label: 'Sözlüğü göster', icon: 'code', onClick: () => showDict(f) },
        '-',
        { label: 'controlDict\'e ekle (çözüm sırasında çalışsın)', icon: 'file', onClick: () => toControlDict(f, 'add') },
        { label: 'controlDict\'ten kaldır', icon: 'minus', disabled: !inControlDict(f), onClick: () => toControlDict(f, 'remove') },
        '-',
        { label: 'Sil', icon: 'trash', danger: true, onClick: async () => {
          if (!await confirmDialog('Bu fonksiyon listeden silinsin mi? (Daha önce yazılmış çıktılar silinmez.)', { title: f.name, ok: 'Sil', danger: true })) return;
          P.funcs = P.funcs.filter((x) => x !== f); markDirty(); drawList(); drawRunCount();
        } },
      ])));
    return card;
  };

  const drawList = () => {
    clear(listSec.body);
    clearHelpers();
    const ed = P.editing;
    if (ed && ed.isNew) listSec.body.append(editor(ed));
    if (!P.funcs.length && !(ed && ed.isNew)) {
      listSec.body.append(h('div.post-empty',
        h('div.muted', 'Henüz fonksiyon yok. Hazır başlangıçlardan birini seçin veya "Fonksiyon ekle" ile katalogdan ekleyin.'),
        quickStarts()));
      return;
    }
    const lst = h('div.post-fns');
    for (const f of P.funcs) lst.append(ed && !ed.isNew && ed.id === f.id ? editor(ed) : fnCard(f));
    listSec.body.append(lst);
    if (P.funcs.length && !ed) listSec.body.append(h('details.post-details', h('summary', 'Hazır başlangıçlar'), quickStarts()));
  };

  // ---- catalog picker -------------------------------------------------------------------------------------------
  const openCatalog = () => {
    const list = h('div.post-cat');
    const search = h('input.inp', { placeholder: 'Ara: ad, açıklama…', spellcheck: false });
    let m = null;
    const pick = (e) => {
      m.close();
      const f = newFunc(e.id);
      P.editing = { id: f.id, w: f, isNew: true };
      drawList();
      listSec.classList.add('open');
      listSec.scrollIntoView({ block: 'start', behavior: 'smooth' });
    };
    const draw = () => {
      clear(list);
      const q = search.value.trim().toLowerCase();
      for (const g of CAT.groups) {
        const items = CAT.entries.filter((e) => e.group === g.id && (!q || `${e.id} ${e.label} ${e.help} ${e.out}`.toLowerCase().includes(q)));
        if (!items.length) continue;
        list.append(h('div.post-cat-group', h('div.post-cat-title', g.label), h('div.faint', g.help),
          h('div.post-cat-items', items.map((e) => h('button.post-cat-item', { type: 'button', onclick: () => pick(e) },
            h('div.post-cat-head', h('b', e.label), e.mode === 'solver' ? h('span.badge.warn', 'çözücü') : null,
              e.needsThermo ? h('span.badge', { title: 'Termofiziksel (sıkıştırılabilir / ısı) model gerekir' }, 'termo') : null),
            h('div.post-cat-help', e.help),
            h('div.post-cat-out', h('span.faint', 'Çıktı:'), ' ', h('span.mono', e.out)))))));
      }
      if (!list.children.length) list.append(h('div.muted', 'Eşleşen fonksiyon yok.'));
    };
    search.addEventListener('input', draw);
    draw();
    m = modal({ title: 'Fonksiyon kataloğu', wide: true, body: h('div.stack', search, list) });
  };

  // ---- editor ---------------------------------------------------------------------------------------------------
  function chipsPicker(options, value, set, { free = false, emptyText = 'seçenek yok' } = {}) {
    const sel = Array.isArray(value) ? [...value] : [];
    const opts = options.map((o) => (Array.isArray(o) ? o : [o, o]));
    const wrap = h('div.post-chips');
    const add = (txt) => {
      for (const x of String(txt).split(/[\s,]+/).filter(Boolean)) if (!sel.includes(x)) sel.push(x);
      set([...sel]);
      draw();
    };
    const draw = () => {
      clear(wrap);
      const all = [...opts, ...sel.filter((x) => !opts.some((o) => o[0] === x)).map((x) => [x, x])];
      for (const [v, lab] of all) {
        wrap.append(h('button.post-chip', { type: 'button', class: sel.includes(v) ? 'on' : '', onclick: () => {
          const i = sel.indexOf(v);
          if (i >= 0) sel.splice(i, 1); else sel.push(v);
          set([...sel]);
          draw();
        } }, lab));
      }
      if (free) {
        const inp = h('input.inp.post-chip-inp', { placeholder: 'başka ad…', spellcheck: false, title: 'Listede olmayan bir ad yazıp Enter' });
        inp.addEventListener('keydown', (ev) => { if (ev.key === 'Enter') { ev.preventDefault(); add(inp.value); } });
        inp.addEventListener('change', () => { if (inp.value.trim()) add(inp.value); });
        wrap.append(inp);
      } else if (!all.length) wrap.append(h('span.faint', emptyText));
    };
    draw();
    return wrap;
  }

  let dlSeq = 0;
  function fieldInput(value, set, cls) {
    const id = `post-dl-${++dlSeq}`;
    const inp = input(value ?? '', (v) => set(v.trim()), { list: id, cls: 'mono' });
    return h('span.combo', inp, h('datalist', { id }, ctxFields(cls).map((n) => h('option', { value: n }))));
  }

  function vecCtl(value, set, pickable, onPicked) {
    const vi = vecInput(Array.isArray(value) ? value : '', (s) => { const v = parseNums(s); set(v.length === 3 ? v : null); onPicked && onPicked(); });
    if (!pickable) return vi;
    return h('span.hstack.grow', vi, iconBtn('target', '3B görünümden seç', async () => {
      const hh = await pickPoint('point');
      if (hh && hh.point) { const p = round(hh.point); set(p); vi.setValue(p); onPicked && onPicked(); }
    }));
  }

  function pointsCtl(points, set, redraw) {
    const pts = points.map((p) => [...p]);
    const commit = () => { set(pts.map((p) => [...p])); };
    const wrap = h('div.post-items');
    pts.forEach((p, i) => {
      helperPoint(`post-pt-${i}`, p, `P${i + 1}`);
      wrap.append(h('div.post-item', h('span.faint.post-idx', `P${i + 1}`),
        vecCtl(p, (v) => { if (v) { pts[i] = v; commit(); } }, true, () => redraw()),
        iconBtn('x', 'Noktayı kaldır', () => { pts.splice(i, 1); commit(); redraw(); })));
    });
    wrap.append(h('div.btn-row',
      btn('Nokta ekle', () => { pts.push(round(centre())); commit(); redraw(); }, { small: true, icon: 'plus' }),
      btn('3B\'den nokta ekle', async () => {
        const hh = await pickPoint('point');
        if (hh && hh.point) { pts.push(round(hh.point)); commit(); redraw(); }
      }, { small: true, icon: 'target' })));
    return wrap;
  }

  function linesCtl(lines, set, redraw) {
    const ls = clone(lines);
    const commit = () => set(clone(ls));
    const wrap = h('div.post-items');
    ls.forEach((ln, i) => {
      if (!ln.start || !ln.end) { const d = lineDefault(); ln.start = ln.start || d.start; ln.end = ln.end || d.end; }
      helperLine(`post-line-${i}`, ln.start, ln.end);
      wrap.append(h('div.post-item.col',
        h('div.hstack', h('span.faint', 'Ad'), input(ln.name, (v) => { ln.name = v.trim(); commit(); }, { cls: 'mono post-name' }),
          h('span.faint', 'Nokta sayısı'), input(String(ln.nPoints ?? 100), (v) => { ln.nPoints = num(v); commit(); }, { cls: 'num post-n' }),
          h('span.grow'), iconBtn('x', 'Çizgiyi kaldır', () => { ls.splice(i, 1); commit(); redraw(); })),
        h('div.hstack', h('span.faint.post-lab', 'Başlangıç'), vecCtl(ln.start, (v) => { if (v) { ln.start = v; commit(); } }, true, () => redraw())),
        h('div.hstack', h('span.faint.post-lab', 'Bitiş'), vecCtl(ln.end, (v) => { if (v) { ln.end = v; commit(); } }, true, () => redraw()))));
    });
    wrap.append(h('div.btn-row', btn('Çizgi ekle', () => {
      let n = ls.length + 1;
      while (ls.some((x) => x.name === `line${n}`)) n++;
      ls.push({ name: `line${n}`, ...lineDefault(), nPoints: 100 });
      commit(); redraw();
    }, { small: true, icon: 'plus' })));
    return wrap;
  }

  function surfacesCtl(surfs, set, redraw) {
    const ss = clone(surfs);
    const commit = () => set(clone(ss));
    const wrap = h('div.post-items');
    const KINDS = [['cuttingPlane', 'Kesit düzlemi'], ['isoSurface', 'Eş-değer yüzeyi'], ['patch', 'Yama(lar)']];
    ss.forEach((s, i) => {
      const body = [];
      if (s.kind === 'cuttingPlane') {
        if (!s.point) s.point = round(centre());
        helperPoint(`post-sp-${i}`, s.point, s.name);
        body.push(h('div.hstack', h('span.faint.post-lab', 'Nokta'), vecCtl(s.point, (v) => { if (v) { s.point = v; commit(); } }, true, () => redraw())));
        body.push(h('div.hstack', h('span.faint.post-lab', 'Normal'), vecCtl(s.normal || [0, 0, 1], (v) => { if (v) { s.normal = v; commit(); } }, false),
          ...[['x', [1, 0, 0]], ['y', [0, 1, 0]], ['z', [0, 0, 1]]].map(([ax, n]) => btn(ax, () => { s.normal = n; commit(); redraw(); }, { small: true, ghost: true, title: 'Normal bu eksen boyunca' }))));
      } else if (s.kind === 'isoSurface') {
        body.push(h('div.hstack', h('span.faint.post-lab', 'Alan'), fieldInput(s.isoField || 'p', (v) => { s.isoField = v; commit(); }, 'scalar'),
          h('span.faint', 'Değer'), input(String(s.isoValue ?? 0), (v) => { s.isoValue = num(v); commit(); }, { cls: 'num post-n' })));
      } else {
        body.push(chipsPicker(patchList().map((p) => p.name), s.patches || [], (v) => { s.patches = v; commit(); }));
      }
      wrap.append(h('div.post-item.col',
        h('div.hstack', h('span.faint', 'Ad'), input(s.name, (v) => { s.name = v.trim(); commit(); }, { cls: 'mono post-name' }),
          select(KINDS, s.kind, (v) => { s.kind = v; commit(); redraw(); }),
          h('span.grow'), iconBtn('x', 'Yüzeyi kaldır', () => { ss.splice(i, 1); commit(); redraw(); })),
        ...body));
    });
    const addOne = (kind) => {
      let n = ss.length + 1;
      const base = { cuttingPlane: 'plane', isoSurface: 'iso', patch: 'patch' }[kind];
      while (ss.some((x) => x.name === `${base}${n}`)) n++;
      const s = { name: `${base}${n}`, kind };
      if (kind === 'cuttingPlane') Object.assign(s, { point: round(centre()), normal: [0, 0, 1] });
      if (kind === 'isoSurface') Object.assign(s, { isoField: 'p', isoValue: 0 });
      if (kind === 'patch') s.patches = walls().slice(0, 1);
      ss.push(s); commit(); redraw();
    };
    wrap.append(h('div.btn-row', KINDS.map(([k, lab]) => btn(lab, () => addOne(k), { small: true, icon: 'plus' }))));
    return wrap;
  }

  function funcCtl(value, set, w, redraw) {
    const id = `post-dl-${++dlSeq}`;
    const dl = h('datalist', { id }, (FUNCLIST || []).map((n) => h('option', { value: n })));
    const hint = h('div.post-hint');
    const inp = input(value ?? '', (v) => {
      set(v.trim());
      const nm = v.trim().split('(')[0];
      if (CAT.solverFuncs.includes(nm) && w.params.mode !== 'solver') { w.params.mode = 'solver'; redraw(); }
    }, { list: id, cls: 'mono' });
    if (!FUNCLIST) {
      api.get('post/funcs', { case: S.case }).then((r) => {
        FUNCLIST = r.funcs || [];
        for (const n of FUNCLIST) dl.append(h('option', { value: n }));
      }).catch(() => { FUNCLIST = null; });
    }
    const showHint = async () => {
      const nm = inp.value.trim().split('(')[0];
      clear(hint);
      if (!nm) return;
      try {
        const r = await api.get('post/funchint', { name: nm });
        hint.append(h('div.info-box.stack',
          r.description ? h('div', r.description) : null,
          r.args.length ? h('div', h('span.faint', 'Argümanlar:'), ' ', r.args.map((a) => h('span.post-kv', h('b.mono', a.name), h('span.mono', a.placeholder)))) : h('div.faint', 'Argüman yok.'),
          h('div.hstack', h('span.faint', 'Kullanım:'), h('code.mono', r.call),
            btn('Şablonu kullan', () => { inp.value = r.call; set(r.call); }, { small: true })),
          h('details', h('summary', 'Yapılandırma dosyası'), h('pre.post-pre', r.text))));
      } catch (e) {
        hint.append(h('div.warn-box', e.message));
      }
    };
    return h('div.stack', h('span.hstack.grow', h('span.combo.grow', inp, dl), btn('Argümanlar', showHint, { small: true, icon: 'info' })), hint);
  }

  function paramRow(p, w, redraw) {
    const v = w.params[p.k];
    const set = (x) => { w.params[p.k] = x; };
    let ctl = null;
    switch (p.type) {
      case 'select': ctl = select(p.opts, v ?? p.def, (x) => { set(x); redraw(); }); break;
      case 'field': ctl = fieldInput(v ?? p.def, set, p.cls); break;
      case 'word': ctl = input(v ?? p.def ?? '', (x) => set(x.trim()), { cls: 'mono' }); break;
      case 'expr': ctl = input(v ?? '', (x) => set(x), { cls: 'mono' }); break;
      case 'dims': ctl = input(v ?? '', (x) => set(x.trim()), { cls: 'mono', placeholder: '[0 2 -2 0 0 0 0]' }); break;
      case 'zone': ctl = select([['', '— tüm hacim —'], ...(P.ctx.zones || []).map((z) => [z, z])], v || '', set); break;
      case 'patch': ctl = select(patchList().map((x) => [x.name, `${x.name}  (${x.type})`]), v || '', set, { placeholder: '— yama seçin —' }); break;
      case 'fields': ctl = chipsPicker(ctxFields(), v || [], set, { free: true }); break;
      case 'patches': {
        const opts = (p.wall ? [...patchList().filter(isWall), ...patchList().filter((x) => !isWall(x))] : patchList()).map((x) => x.name);
        ctl = chipsPicker(opts, v || [], set, { emptyText: 'yama yok' });
        break;
      }
      case 'multi': ctl = chipsPicker(p.opts, v || [], set); break;
      case 'scalar':
      case 'int': ctl = input(v ?? '', (x) => set(num(x.trim())), { cls: 'num', placeholder: p.def === null || p.def === undefined ? 'otomatik' : '' }); break;
      case 'bool': ctl = toggle(v ?? p.def, set); break;
      case 'vector': {
        const pos = p.unit === 'm';
        if (pos && Array.isArray(v)) helperPoint(`post-v-${p.k}`, v, p.label);
        ctl = vecCtl(v, set, pos, () => redraw());
        break;
      }
      case 'points': ctl = pointsCtl(v || [], set, redraw); break;
      case 'func': ctl = funcCtl(v ?? p.def, set, w, redraw); break;
      case 'lines': ctl = linesCtl(v || [], set, redraw); break;
      case 'surfaces': ctl = surfacesCtl(v || [], set, redraw); break;
      default: ctl = h('span.faint', p.type);
    }
    const wide = ['points', 'lines', 'surfaces', 'fields', 'patches', 'multi', 'func'].includes(p.type);
    return prow(p.label, ctl, p.help, { unit: p.unit, cls: wide ? 'wide post-wide' : '' });
  }

  function editor(ed) {
    const w = ed.w;
    const e = byId(w.kind);
    const box = h('div.post-editor');
    const form = h('div.form');
    const errBox = h('div');
    const pre = h('pre.post-pre');
    const prev = h('details.post-details', h('summary', 'Sözlük önizlemesi'), pre);
    const fillPreview = async () => {
      if (!prev.open) return;
      try {
        const r = await api.post('post/preview', { case: S.case, region: P.region, func: w });
        pre.textContent = r.ok ? r.text : r.error;
      } catch (err) { pre.textContent = err.message; }
    };
    prev.addEventListener('toggle', fillPreview);
    const redraw = () => {
      clearHelpers();
      clear(form);
      form.append(prow('Ad', input(w.name, (v) => { w.name = v.trim(); }, { cls: 'mono' }),
        'Çıktı klasörü postProcessing/<ad> olur. Harfle başlar; harf, rakam ve _ içerir.'));
      for (const p of e.params) if (visible(p, w.params)) form.append(paramRow(p, w, redraw));
      if (w.kind === 'streamLine' && w.params.seed !== 'points') helperLine('post-seed', w.params.start, w.params.end);
      fillPreview();
    };
    redraw();
    const close = () => { P.editing = null; clearHelpers(); drawList(); };
    const commit = async () => {
      clear(errBox);
      if (!NAME_RE.test(w.name || '')) { errBox.append(h('div.error-box', 'Ad harfle başlamalı; yalnızca harf, rakam ve _ (en çok 48 karakter).')); return; }
      if (P.funcs.some((f) => f.name === w.name && f.id !== w.id)) { errBox.append(h('div.error-box', 'Bu ad başka bir fonksiyonda kullanılıyor.')); return; }
      const r = await api.post('post/preview', { case: S.case, region: P.region, func: w });
      if (!r.ok) { errBox.append(h('div.error-box', r.error)); return; }
      if (ed.isNew) P.funcs.push(clone(w));
      else {
        const f = P.funcs.find((x) => x.id === ed.id);
        if (f) Object.assign(f, { name: w.name, params: clone(w.params) });
      }
      markDirty();
      close();
      drawRunCount();
    };
    box.append(
      h('div.post-editor-head', h('b', e.label), e.mode === 'solver' ? h('span.badge.warn', 'çözücü') : h('span.badge.info', 'postProcess'), h('span.grow'),
        iconBtn('x', 'Kapat', close)),
      h('div.muted', e.help),
      form, errBox, prev,
      h('div.btn-row.end', btn('Vazgeç', close, { small: true }),
        btn(ed.isNew ? 'Listeye ekle' : 'Kaydet', commit, { small: true, primary: true, icon: 'check' })));
    return box;
  }

  const showDict = async (f) => {
    const r = await api.post('post/preview', { case: S.case, region: P.region, func: f });
    if (!r.ok) { toast(r.error, 'error'); return; }
    modal({ title: f.name, wide: true, body: h('div.stack',
      h('div.kv', h('span', 'Çalıştırma'), h('span', r.mode === 'solver' ? 'çözücü -postProcess' : 'postProcess'),
        h('span', 'Okunan alanlar'), h('span', r.needs.join(' ') || '—'),
        h('span', 'Beklenen alanlar'), h('span', r.outputs.join(' ') || '—')),
      h('div.form-heading', 'Çalıştırma sözlüğü'),
      h('pre.post-pre', r.text),
      h('div.form-heading', 'controlDict girdisi'),
      h('pre.post-pre', r.controlText)) });
  };

  const toControlDict = async (f, op) => {
    const r = await api.post('post/controldict', { case: S.case, region: P.region, funcs: [f], op });
    P.ctx.inControlDict = r.inControlDict;
    toast(op === 'add' ? 'controlDict\'e eklendi; çözüm sırasında her zaman adımında çalışır' : 'controlDict\'ten kaldırıldı', 'ok');
    drawList();
  };

  // ---- run ------------------------------------------------------------------------------------------------------
  const runCount = h('span.post-count');
  const drawRunCount = () => {
    const n = P.funcs.filter((f) => f.enabled).length;
    clear(runCount);
    runCount.append(h('span.faint', 'Etkin fonksiyon:'), ' ', h('b', String(n)));
  };
  const planBox = h('div.stack');

  const timeSpec = () => {
    const t = P.settings.times;
    if (t.mode === 'results') return { mode: 'time', value: resultsTime() };
    return { mode: t.mode, value: t.value, zero: !!t.zero };
  };

  const drawRun = () => {
    clear(runSec.body);
    const s = P.settings;
    const t = s.times;
    const at = allTimes();
    const nProcs = (P.ctx.times || {}).nProcs || 0;
    const form = h('div.form');
    const ch = () => { markDirty(); drawRun(); };
    form.append(prow('Zaman', select([
      ['latest', 'En son zaman'], ['results', 'Sonuçlar panelinde seçili zaman'], ['time', 'Tek zaman'],
      ['all', 'Tüm zamanlar'], ['range', 'Zaman aralığı'], ['list', 'Zaman listesi']], t.mode, (v) => {
      t.mode = v;
      if (v === 'time' && !at.includes(t.value)) t.value = at[at.length - 1] || '';
      if (v === 'range' && !String(t.value).includes(':')) t.value = `${at[0] || 0}:${at[at.length - 1] || 0}`;
      if (v === 'list' && (String(t.value).includes(':') || !t.value)) t.value = at.slice(-2).join(',');
      ch();
    }), 'Zaman ortalaması (fieldAverage) için aralık veya tüm zamanlar seçin.'));
    if (t.mode === 'results') form.append(prow('', h('span.hstack', h('span.faint', 'Seçili zaman:'), h('b.mono', resultsTime() || '—'))));
    if (t.mode === 'time') form.append(prow('Zaman değeri', select(at, t.value, (v) => { t.value = v; markDirty(); })));
    if (t.mode === 'range') {
      const [a, b] = String(t.value).split(':');
      const setR = (x, y) => { t.value = `${x}:${y}`; markDirty(); };
      let ra = a;
      let rb = b;
      form.append(prow('Aralık', h('span.hstack.grow',
        select(at, a, (v) => { ra = v; setR(ra, rb); }), h('span', '…'), select(at, b, (v) => { rb = v; setR(ra, rb); }))));
    }
    if (t.mode === 'list') form.append(prow('Zamanlar', input(t.value, (v) => { t.value = v.replace(/\s+/g, ''); markDirty(); }, { cls: 'mono', placeholder: '100,150,200' }), 'Virgülle ayrılmış zaman değerleri.'));
    if (['all', 'range', 'list'].includes(t.mode)) form.append(prow('0 zamanını da dahil et', toggle(!!t.zero, (v) => { t.zero = v; markDirty(); })));
    if (nProcs) {
      form.append(prow('Paralel', select([
        ['auto', 'Otomatik (veri yalnızca processor* içindeyse paralel)'], ['serial', 'Seri (birleştirilmiş veri)'],
        ['parallel', 'Paralel (processor* verisi)']], s.parallel, (v) => { s.parallel = v; ch(); }),
      'Ayrıştırılmış vakada seçili zamanlar yalnızca processor* klasörlerinde ise fonksiyonlar mpiexec ile paralel çalışır.'));
      if (s.parallel !== 'serial') form.append(prow('Sonra birleştir (reconstructPar)', toggle(s.reconstruct !== false, (v) => { s.reconstruct = v; markDirty(); }), 'Yeni alanları Sonuçlar panelinde görmek için gerekir.'));
    }
    drawRunCount();
    runSec.body.append(form,
      h('div.btn-row.end', runCount, btn('Etkin fonksiyonları çalıştır', () => run(), { primary: true, icon: 'play' })),
      planBox);
  };

  const showPlan = () => {
    clear(planBox);
    if (P.runError) planBox.append(h('div.error-box', P.runError));
    const pl = P.plan;
    if (!pl) return;
    for (const w of pl.warnings || []) {
      planBox.append(h('div.warn-box', h('span', w.msg), ' ', h('b.mono', (w.fields || []).join(' '))));
    }
    const cmd = (s) => (s.parallel ? `mpiexec -n ${s.np} ${s.app} ${s.args.join(' ')} -parallel` : `${s.app} ${s.args.join(' ')}`);
    planBox.append(h('details.post-details', h('summary', 'Çalıştırılan komutlar'), h('pre.post-pre', pl.steps.map(cmd).join('\n'))));
  };

  const run = async (only) => {
    if (running) { toast('Bir son işlem zaten çalışıyor', 'warn'); return; }
    if (dirty) await saveNow();
    const funcs = only ? only.map((f) => ({ ...f, enabled: true })) : P.funcs;
    if (!funcs.some((f) => f.enabled)) { toast('Etkin fonksiyon yok', 'warn'); return; }
    P.runError = null;
    let r;
    try {
      r = await api.post('post/run', { case: S.case, region: P.region, funcs, times: timeSpec(), parallel: P.settings.parallel,
        reconstruct: P.settings.reconstruct !== false, title: only ? `Son işlem: ${only[0].name}` : undefined });
    } catch (e) {
      P.runError = e.message;
      P.plan = null;
      showPlan();
      toast(e.message, 'error');
      return;
    }
    running = true;
    P.plan = r.plan;
    showPlan();
    drawRunning(r.job);
    if (!S.jobs.some((x) => x.id === r.job.id)) { S.jobs = [r.job, ...S.jobs]; emit('job', r.job); }
    emit('job-started', r.job);
    let j;
    try { j = await trackJob(r.job); } finally { running = false; }
    if (disposed) return;
    await refreshSummary().catch(() => null);
    await load().catch(() => null);
    drawTop();
    await loadLast();
    if (j.status !== 'done') toast('Son işlem tamamlanamadı; çıktılardaki hata ayrıntısına bakın', 'error', 6000);
    else toast('Son işlem tamamlandı', 'ok');
  };

  // ---- outputs --------------------------------------------------------------------------------------------------
  const STATUS = { done: ['tamamlandı', 'ok'], failed: ['hata', 'error'], stopped: ['durduruldu', 'warn'], running: ['çalışıyor', 'info'],
    queued: ['sırada', 'info'], pending: ['bekliyor', ''], skipped: ['atlandı', ''], interrupted: ['yarıda kaldı', 'error'] };
  const statusBadge = (st) => { const [lab, k] = STATUS[st] || [st || '—', '']; return badge(lab, k); };

  const drawRunning = (job) => {
    clear(outSec.body);
    outSec.classList.add('open');
    outSec.body.append(h('div.hstack', h('span.spinner'), h('span', 'Çalışıyor…'), h('span.faint.mono', job.title || '')));
  };

  const newPlot = (box, o) => { const p = new Plot(box, o); plots.add(p); return p; };


  const summaryTable = (sm, single) => {
    if (!sm || !sm.columns.length) return h('div.faint', 'Sayısal sütun yok.');
    const cols = sm.columns;
    return h('div.tbl-scroll.post-tbl', h('table.tbl',
      h('tr', h('th', 'Büyüklük'), single ? h('th', 'Değer') : [h('th', 'Son'), h('th', 'Ortalama'), h('th', 'Min'), h('th', 'Maks')]),
      cols.map((c) => h('tr', h('td.mono', c.name), single ? h('td.num', fmt(c.last, 6))
        : [h('td.num', fmt(c.last, 5)), h('td.num', fmt(c.mean, 5)), h('td.num', fmt(c.min, 5)), h('td.num', fmt(c.max, 5))]))));
  };

  const fileLabel = (it) => [it.fo, it.time, it.file].filter(Boolean).join(' / ');

  /** A table (postProcessing/<fo>/<t>/*.dat, probes): plot over time + last/mean/min/max. */
  const tableView = (items, fields) => {
    const wrap = h('div.stack');
    const body = h('div.stack');
    const show = async (it) => {
      clear(body);
      const sm = it.summary;
      const rows = sm ? (sm.nX ?? sm.nRows) : 0;   // distinct times: one time → a table is enough
      if (rows > 1) {
        const box = h('div.plot-box');
        body.append(box);
        try {
          const t = await api.get('post/table', { case: S.case, path: it.path, fields: (fields || []).join(',') });
          const series = t.series.map((s, i) => ({ name: s.name, x: s.x, y: s.y, visible: i < PLOT_SERIES && !/location/.test(s.name) }));
          const p = newPlot(box, { title: it.file, xLabel: t.x || 'Time', yLabel: '' });
          p.setSeries(series);
        } catch (e) { box.replaceWith(h('div.warn-box', e.message)); }
      }
      body.append(summaryTable(sm, rows <= 1));
    };
    if (items.length > 1) wrap.append(select(items.map((it, i) => [String(i), fileLabel(it)]), '0', (v) => show(items[+v])));
    wrap.append(body);
    show(items[0]);
    return wrap;
  };

  /** Line samples (sets): value along the line. */
  const setView = (items, fields) => {
    const wrap = h('div.stack');
    const body = h('div.stack');
    const show = async (it) => {
      clear(body);
      const box = h('div.plot-box');
      body.append(box);
      try {
        const t = await api.get('post/table', { case: S.case, path: it.path, fields: (fields || []).join(',') });
        const p = newPlot(box, { title: it.file, xLabel: t.x || 'distance', yLabel: '' });
        p.setSeries(t.series.map((s, i) => ({ name: s.name, x: s.x, y: s.y, visible: i < PLOT_SERIES })));
      } catch (e) { box.replaceWith(h('div.warn-box', e.message)); }
      if (it.summary) body.append(summaryTable(it.summary, false));
    };
    if (items.length > 1) wrap.append(select(items.map((it, i) => [String(i), fileLabel(it)]), String(items.length - 1), (v) => show(items[+v])));
    wrap.append(body);
    show(items[items.length - 1]);
    return wrap;
  };

  /** Histogram: bars of dataCounts over binMidPoints (rows of the last written time). */
  const histView = (items) => {
    const wrap = h('div.stack');
    const body = h('div');
    const show = async (it) => {
      clear(body);
      try {
        const t = await api.get('post/table', { case: S.case, path: it.path });
        const mid = t.series.find((s) => s.name === 'binMidPoints');
        const cnt = t.series.find((s) => s.name === 'dataCounts');
        if (!mid || !cnt) { body.append(tableView([it])); return; }
        const xs = mid.x;
        const last = xs[xs.length - 1];
        const idx = xs.map((x, i) => i).filter((i) => xs[i] === last);
        const bins = idx.map((i) => [mid.y[i], cnt.y[i]]).sort((a, b) => a[0] - b[0]);
        const maxc = Math.max(1, ...bins.map((b) => b[1]));
        const total = bins.reduce((a, b) => a + b[1], 0);
        body.append(h('div.post-hist', bins.map(([x, c]) => h('div.post-hist-bar', { style: { height: `${(100 * c) / maxc}%` }, title: `${fmt(x, 5)}: ${c}` }))),
          h('div.post-hist-axis', h('span.mono', fmt(bins.length ? bins[0][0] : 0, 4)), h('span.faint', 'kutu orta noktası'), h('span.mono', fmt(bins.length ? bins[bins.length - 1][0] : 0, 4))),
          h('div.hstack', h('span.faint', 'Toplam hücre:'), h('b.mono', String(total)), h('span.faint', 'Kutu:'), h('b.mono', String(bins.length))));
      } catch (e) { body.append(h('div.warn-box', e.message)); }
    };
    if (items.length > 1) wrap.append(select(items.map((it, i) => [String(i), fileLabel(it)]), String(items.length - 1), (v) => show(items[+v])));
    wrap.append(body);
    show(items[items.length - 1]);
    return wrap;
  };

  /** VTK surfaces / lines: load into the 3D view. */
  const vtkView = (fname, items) => {
    const wrap = h('div.post-vtk');
    const loadOne = async (it, field, holder) => {
      const meta = await loadVtk(it.path, { name: `${fname}: ${it.file}`, width: 2, field: field || '' });
      dimPatches();
      if (holder && meta && meta.fields && meta.fields.length) {
        clear(holder);
        holder.append(select(meta.fields.map((x) => [x, x]), meta.field || '', (v) => loadOne(it, v, holder).catch((e) => toast(e.message, 'error')), { placeholder: 'renk alanı' }));
      }
      return meta;
    };
    for (const it of items) {
      const holder = h('span.post-vtk-field');
      wrap.append(h('div.post-vtk-row', icon('cube', 14), h('span.mono.grow', fileLabel(it)), holder,
        btn('3B\'de göster', () => loadOne(it, '', holder), { small: true, icon: 'eye' }),
        iconBtn('eyeOff', '3B\'de gizle', () => {
          for (const id of [`vtk:${it.path}`, `vtkl:${it.path}`]) if (scene.v.has(id)) scene.v.setVisible(id, false);
          refreshTree();
        })));
    }
    if (items.length > 1) {
      wrap.append(h('div.btn-row', btn('Tümünü 3B\'de göster', async () => { for (const it of items) await loadOne(it, '', null); }, { small: true, icon: 'eye' })));
    }
    return wrap;
  };

  const drawOutputs = (r) => {
    clear(outSec.body);
    if (!r || !r.run) { outSec.body.append(h('div.muted', 'Henüz çalıştırılmadı. Fonksiyonları ekleyip "Etkin fonksiyonları çalıştır" deyin.')); return; }
    if (r.running) { drawRunning(r.job || { title: '' }); return; }
    const run0 = r.run;
    const job = r.job;
    const res = r.result || { fields: [], byFunction: {}, other: [] };
    const failed = (r.steps || []).filter((s) => ['failed', 'interrupted'].includes(s.status));
    outSec.body.append(h('div.post-run-head',
      job ? statusBadge(failed.length ? 'failed' : job.status) : null,
      h('span.chip', icon('clock', 13), h('span', 'Zaman'), h('b.mono', (run0.times || []).join(' ') || '—')),
      run0.parallel ? h('span.chip', icon('layers', 13), h('span', 'Paralel'), h('b.mono', String(run0.np))) : null,
      run0.region ? h('span.chip', h('span', 'Bölge'), h('b.mono', run0.region)) : null,
      h('span.grow'),
      job ? btn('Teşhis', async () => { await diagnoseJob(job); navigate('diagnostics'); }, { small: true, icon: 'bug', title: 'Logları teşhis motoruyla incele' }) : null));
    // steps
    const steps = h('div.post-steps');
    for (const s of r.steps || []) {
      steps.append(h('div.post-step', statusBadge(s.status), h('span.mono.grow', s.name),
        s.log ? iconBtn('file', 'Log dosyasını aç', () => navigate('files', { file: `logs/${s.log}` })) : null));
      if (s.tail) steps.append(h('pre.post-pre.post-tail', s.tail));
    }
    outSec.body.append(steps);
    for (const w of run0.warnings || []) outSec.body.append(h('div.warn-box', h('span', w.msg), ' ', h('b.mono', (w.fields || []).join(' '))));
    // fields
    if (res.fields.length) {
      const fl = h('div.post-fields');
      for (const f of res.fields) {
        const vol = f.class.startsWith('vol');
        const inCase = f.where.includes('case');
        const last = f.times[f.times.length - 1];
        fl.append(h('div.post-field', h('b.mono', f.name), h('span.faint', shortClass(f.class)), h('span.mono.faint', f.times.join(' ')),
          vol && inCase ? btn('Sonuçlarda göster', () => {
            scene.state.field = f.name;
            scene.state.time = last;
            scene.state.range = null;
            navigate('results', { field: f.name, time: last, region: run0.region || '' });
          }, { small: true, icon: 'palette' }) : null,
          vol && !inCase ? h('span.badge.warn', { title: 'Alan yalnızca processor* klasörlerinde; reconstructPar ile birleştirin' }, 'birleştirilmedi') : null));
      }
      outSec.body.append(h('div.form-heading', 'Yeni / güncellenen alanlar'), fl);
    }
    // per function
    for (const f of run0.funcs || []) {
      const b = res.byFunction[f.name];
      if (!b) continue;
      const e = byId(f.kind);
      const card = h('div.post-out-fn', h('div.post-out-head', h('b.mono', f.name), h('span.muted', e ? e.label : f.kind)));
      const fields = f.params && f.params.fields;
      let any = false;
      if (b.tables.length) { card.append(tableView(b.tables, fields)); any = true; }
      if (b.probes.length) { card.append(h('div.form-heading', 'Prob değerleri'), tableView(b.probes, fields)); any = true; }
      if (b.histograms.length) { card.append(histView(b.histograms)); any = true; }
      if (b.sets.length) { card.append(setView(b.sets, fields)); any = true; }
      if (b.vtk.length) { card.append(vtkView(f.name, b.vtk)); any = true; }
      if (!any) {
        if (e && e.produces === 'field') continue;     // its fields are in the list above
        card.append(h('div.faint', 'Bu çalıştırmada dosya çıktısı bulunamadı (log\'a bakın).'));
      }
      outSec.body.append(card);
    }
    if (res.other && res.other.length) {
      outSec.body.append(h('details.post-details', h('summary', 'Diğer yeni dosyalar'),
        h('div.stack', res.other.slice(0, 50).map((it) => h('div.mono.faint', it.path)))));
    }
  };

  const loadLast = async (refresh) => {
    try {
      const r = await api.get('post/last', { case: S.case, refresh: refresh ? '1' : '' });
      if (!disposed) {
        for (const p of plots) p.dispose();
        plots.clear();
        drawOutputs(r);
      }
      return r;
    } catch (e) {
      clear(outSec.body);
      outSec.body.append(h('div.error-box', e.message));
      return null;
    }
  };

  const drawAll = () => { drawTop(); drawList(); drawRun(); };
  drawAll();
  const last = await loadLast();
  if (last && last.running && last.job) {
    running = true;
    trackJob(last.job).then(async () => { running = false; if (!disposed) { await refreshSummary().catch(() => null); await loadLast(); } });
  }
  sc.on('job', (j) => {
    // a run started elsewhere (or before this panel opened) ends: show its outputs
    if (!disposed && !running && last && last.run && j.id === last.run.jobId && !['running', 'queued'].includes(j.status)) loadLast();
  });

  return () => {
    disposed = true;
    if (dirty) saveNow();
    sc.dispose();
    clearHelpers();
    for (const p of plots) p.dispose();
    plots.clear();
    undim();
    for (const id of scene.v.ids('post')) scene.v.setVisible(id, false);
    refreshTree();
  };
}
