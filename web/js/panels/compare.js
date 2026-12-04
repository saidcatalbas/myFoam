// Karşılaştır: 2–4 vaka (varsayılan: etkin vaka + çalışma varyantları) — residual geçmişleri üst üste, mühendislik
// özeti yan yana (% fark), aynı çizgi boyunca alan, aynı mesh'i paylaşan iki vakada fark alanı istatistiği.
// Yalnızca okur: karşılaştırılan vakalara hiçbir şey yazılmaz.
import { api } from '../api.js';
import { S, openCase } from '../store.js';
import { h, btn, iconBtn, section, toast, row, input, select, clear, fmt, tabs, vecInput, toggle } from '../ui.js';
import { Plot } from '../plot.js';

const SLOTS = ['A', 'B', 'C', 'D'];
const CP = { case: null, sel: [], tab: 'res', resField: null, line: null, lineField: null, lineComp: null, diff: { a: 0, b: 1, field: null }, onlyDiff: false };

const num = (x, d = 5) => (x == null || (typeof x === 'number' && !isFinite(x)) ? '—' : (typeof x === 'number' ? fmt(x, d) : String(x)));

export default async function render(root, ctx) {
  let cand;
  try {
    cand = await api.get('compare/candidates', { case: S.case });
  } catch (e) {
    root.appendChild(h('div.error-box', e.message));
    return undefined;
  }
  const opts = [];
  const seen = new Set();
  const add = (path, label) => { if (path && !seen.has(path)) { seen.add(path); opts.push([path, label]); } };
  if (cand.active) add(cand.active.path, `${cand.active.name} (etkin vaka)`);
  if (cand.base) add(cand.base.path, `${cand.base.name} (temel vaka)`);
  for (const v of cand.variants) add(v.path, `${v.name}  ·  ${v.study}${v.status !== 'done' ? ` (${v.status})` : ''}`);
  for (const c of cand.cases) add(c.path, c.name + (c.latestTime ? '' : ' (sonuç yok)'));
  if (CP.case !== S.case) {
    CP.case = S.case;
    // default: the active case (when solved) and the finished variants of the most recently run study
    const doneV = cand.variants.filter((v) => v.status === 'done');
    const last = doneV.reduce((m, v) => ((v.ended || 0) > (m ? m.ended || 0 : -1) ? v : m), null);
    const done = doneV.filter((v) => !last || v.study === last.study).map((v) => v.path);
    const act = cand.active && cand.active.hasResults !== false ? cand.active.path : null;
    CP.sel = [act, ...(done.length ? done : cand.variants.map((v) => v.path))].filter(Boolean)
      .filter((p, i, a) => a.indexOf(p) === i).slice(0, 4);
    while (CP.sel.length < 2) CP.sel.push('');
    CP.line = null;
  }
  const chosen = () => CP.sel.filter(Boolean);
  const nameOf = (p) => { const o = opts.find((x) => x[0] === p); return o ? o[1].split('  ·  ')[0].replace(/ \((etkin|temel) vaka\)$/, '') : p; };
  const slotOf = (p) => SLOTS[CP.sel.indexOf(p)] || '?';

  // ---- case slots
  const pick = section('Karşılaştırılan vakalar', {});
  const drawPick = () => {
    clear(pick.body);
    pick.body.appendChild(h('div.form', SLOTS.map((s, i) => row(`Vaka ${s}`, h('span.hstack',
      select([['', '—'], ...opts], CP.sel[i] || '', (v) => { CP.sel[i] = v; drawPick(); drawTab(); }),
      CP.sel[i] && CP.sel[i] !== S.case ? iconBtn('folder', 'Etkin vaka olarak aç', async () => { await openCase(CP.sel[i]); ctx.rerender(); }) : null)))));
    pick.body.appendChild(h('div.faint', 'Varsayılan seçim: etkin vaka ve parametrik çalışma varyantları. Vakalar yalnızca okunur.'));
  };
  drawPick();
  root.appendChild(pick);

  const tabBox = h('div.stack');
  let plot = null;
  const dispose = () => { if (plot) { plot.dispose(); plot = null; } };
  root.append(tabs([{ id: 'res', label: 'Residual' }, { id: 'eng', label: 'Mühendislik özeti' }, { id: 'line', label: 'Çizgi boyunca' }, { id: 'diff', label: 'Fark alanı' }],
    CP.tab, (id) => { CP.tab = id; drawTab(); }), tabBox);

  async function drawTab() {
    dispose();
    clear(tabBox);
    const cs = chosen();
    if (cs.length < 1) { tabBox.appendChild(h('div.muted', 'En az bir vaka seçin.')); return; }
    try {
      if (CP.tab === 'res') await drawRes(cs);
      else if (CP.tab === 'eng') await drawEng(cs);
      else if (CP.tab === 'line') await drawLine(cs);
      else await drawDiff(cs);
    } catch (e) { tabBox.appendChild(h('div.error-box', e.message)); }
  }

  // ---- residual histories
  async function drawRes(cs) {
    const r = await api.post('compare/residuals', { cases: cs });
    const fields = [...new Set(r.cases.flatMap((c) => Object.keys(c.fields || {})))];
    if (!fields.length) { tabBox.appendChild(h('div.muted', 'Seçilen vakalarda çözücü logu yok.')); return; }
    if (!CP.resField || (CP.resField !== '*' && !fields.includes(CP.resField))) CP.resField = fields.includes('p') ? 'p' : fields[0];
    const box = h('div.plot-box.tall');
    tabBox.append(h('div.form', row('Alan', select([['*', 'tümü'], ...fields.map((f) => [f, f])], CP.resField, (v) => { CP.resField = v; drawTab(); }))), box);
    for (const c of r.cases) if (c.error) tabBox.appendChild(h('div.faint', `${slotOf(c.case)} · ${c.name}: ${c.error}`));
    plot = new Plot(box, { title: '', xLabel: 'zaman / iterasyon', yLabel: 'başlangıç residual', logY: true });
    const series = [];
    r.cases.forEach((c, ci) => {
      for (const [f, d] of Object.entries(c.fields || {})) {
        if (CP.resField !== '*' && f !== CP.resField) continue;
        series.push({ name: `${slotOf(c.case)}: ${c.name}${CP.resField === '*' ? ' · ' + f : ''}`, x: d.x, y: d.y, dash: CP.resField === '*' ? [6 * (ci % 3), 3 * (ci % 3)].filter(Boolean) : undefined });
      }
    });
    plot.setSeries(series);
  }

  // ---- engineering summary side by side
  async function drawEng(cs) {
    const r = await api.post('compare/eng', { cases: cs });
    const meta = r.meta || {};
    const keys = Object.keys(meta).filter((k) => r.cases.some((c) => typeof (c.metrics || {})[k] === 'number'));
    const groups = {};
    for (const k of keys) (groups[meta[k].group] = groups[meta[k].group] || []).push(k);
    const A = r.cases[0];
    const pct = (x, a) => (typeof x === 'number' && typeof a === 'number' && a !== 0 ? (100 * (x - a)) / Math.abs(a) : null);
    const rows = [];
    for (const [g, ks] of Object.entries(groups)) {
      const inner = [];
      for (const k of ks) {
        const vals = r.cases.map((c) => (c.metrics || {})[k]);
        const diffs = vals.map((x) => pct(x, vals[0]));
        if (CP.onlyDiff && diffs.slice(1).every((d) => d == null || Math.abs(d) < 0.01)) continue;
        const m = meta[k];
        inner.push(h('tr', h('td', m.label + (m.unit && m.unit !== '-' ? ` [${m.unit}]` : '')),
          ...vals.map((x, i) => h('td.num', num(x), i > 0 && diffs[i] != null ? h('span.cmp-pct', { class: Math.abs(diffs[i]) >= 5 ? 'big' : '' }, ` (${diffs[i] >= 0 ? '+' : ''}${diffs[i].toPrecision(3)} %)`) : null))));
      }
      if (inner.length) rows.push(h('tr.cmp-group', h('td', { colSpan: r.cases.length + 1 }, g)), ...inner);
    }
    tabBox.append(
      h('div.btn-row', h('label.hstack', toggle(CP.onlyDiff, (v) => { CP.onlyDiff = v; drawTab(); }), h('span.muted', 'yalnızca farklı olanlar')),
        h('span.grow'), btn('CSV', () => csv(r, keys), { small: true, icon: 'download' })),
      h('div.faint', `Yüzdeler ${slotOf(A.case)} vakasına göredir; son zamandaki alanlardan hesaplanır (Sonuçlar → Mühendislik özeti ile aynı).`),
      h('div.tbl-scroll', h('table.tbl.cmp-tbl',
        h('tr', h('th', 'Büyüklük'), ...r.cases.map((c) => h('th', { title: c.case }, `${slotOf(c.case)}: ${c.name}`, h('div.faint', c.time != null ? `t = ${c.time}` : '')))),
        rows)));
    for (const c of r.cases) if (c.error) tabBox.appendChild(h('div.warn-box', `${slotOf(c.case)} · ${c.name}: ${c.error}`));
  }
  function csv(r, keys) {
    const L = [['buyukluk', 'birim', ...r.cases.map((c) => `${slotOf(c.case)}:${c.name}`)]];
    for (const k of keys) L.push([r.meta[k].label, r.meta[k].unit || '', ...r.cases.map((c) => (c.metrics || {})[k])]);
    const text = L.map((x) => x.map((v) => (v == null ? '' : /[",;\n]/.test(String(v)) ? `"${String(v).replace(/"/g, '""')}"` : v)).join(',')).join('\n');
    h('a', { href: URL.createObjectURL(new Blob(['﻿' + text], { type: 'text/csv;charset=utf-8' })), download: 'myFoam-karsilastirma.csv' }).click();
  }

  // ---- a field along the same line in every case
  async function drawLine(cs) {
    const fr = await api.post('compare/fields', { cases: cs });
    const fields = fr.fields || [];
    if (!fields.length) { tabBox.appendChild(h('div.muted', 'Seçilen vakaların hepsinde bulunan bir alan yok (son zaman).')); return; }
    if (!CP.lineField || !fields.includes(CP.lineField)) CP.lineField = fields.includes('U') ? 'U' : fields[0];
    if (!CP.line) {
      const b = S.mesh && S.mesh.bounds;
      if (b) {
        const [mn, mx] = b;
        const c = mn.map((x, i) => (x + mx[i]) / 2);
        CP.line = { a: `(${mn[0]} ${c[1]} ${c[2]})`, b: `(${mx[0]} ${c[1]} ${c[2]})`, n: 200 };
      } else CP.line = { a: '(0 0 0)', b: '(1 0 0)', n: 200 };
    }
    const box = h('div.plot-box.tall');
    const info = h('div.stack');
    const go = async () => {
      if (plot) { plot.dispose(); plot = null; }
      clear(info);
      const P = (s) => (String(s).match(/-?[\d.]+(?:e[-+]?\d+)?/gi) || []).map(Number);
      const a = P(CP.line.a);
      const b = P(CP.line.b);
      if (a.length !== 3 || b.length !== 3) { toast('Başlangıç ve bitiş için üç koordinat girin', 'warn'); return; }
      const r = await api.post('compare/line', { cases: chosen(), start: a.join(','), end: b.join(','), n: CP.line.n, fields: CP.lineField });
      const comps = [...new Set(r.cases.flatMap((c) => Object.keys(c.fields || {})))];
      if (!CP.lineComp || !comps.includes(CP.lineComp)) CP.lineComp = comps.find((x) => x.endsWith('_mag')) || comps[0];
      info.appendChild(h('div.form', row('Bileşen', select(comps.map((x) => [x, x]), CP.lineComp, (v) => { CP.lineComp = v; go(); }))));
      plot = new Plot(box, { title: '', xLabel: 'mesafe [m]', yLabel: CP.lineComp || CP.lineField });
      plot.setSeries(r.cases.filter((c) => c.fields && c.fields[CP.lineComp]).map((c) => ({
        name: `${slotOf(c.case)}: ${c.name}`, x: c.s, y: c.fields[CP.lineComp].map((v, i) => (v == null || (c.inside && !c.inside[i]) ? NaN : v)), width: 1.8,
      })));
      for (const c of r.cases) if (c.error) info.appendChild(h('div.warn-box', `${slotOf(c.case)} · ${c.name}: ${c.error}`));
    };
    tabBox.append(h('div.form',
      row('Alan', select(fields.map((f) => [f, f]), CP.lineField, (v) => { CP.lineField = v; CP.lineComp = null; })),
      row('Başlangıç', vecInput(CP.line.a, (v) => { CP.line.a = v; })),
      row('Bitiş', vecInput(CP.line.b, (v) => { CP.line.b = v; })),
      row('Nokta sayısı', input(String(CP.line.n), (v) => { CP.line.n = Math.max(2, Math.min(2000, parseInt(v, 10) || 200)); }, { type: 'number', cls: 'num' }))),
    h('div.btn-row', btn('Çiz', go, { small: true, primary: true, icon: 'chart' })), info, box);
    await go();
  }

  // ---- difference field on a shared mesh
  async function drawDiff(cs) {
    if (cs.length < 2) { tabBox.appendChild(h('div.muted', 'Fark için iki vaka seçin.')); return; }
    const D = CP.diff;
    if (D.a >= cs.length) D.a = 0;
    if (D.b >= cs.length || D.b === D.a) D.b = D.a === 0 ? 1 : 0;
    const fr = await api.post('compare/fields', { cases: [cs[D.a], cs[D.b]] });
    const fields = fr.fields || [];
    if (!D.field || !fields.includes(D.field)) D.field = fields.includes('U') ? 'U' : fields[0];
    const out = h('div.stack');
    const caseOpts = cs.map((p, i) => [i, `${slotOf(p)}: ${nameOf(p)}`]);
    const go = async () => {
      clear(out);
      if (!D.field) { out.appendChild(h('div.muted', 'Ortak alan yok.')); return; }
      const r = await api.post('compare/diff', { a: cs[D.a], b: cs[D.b], field: D.field });
      if (!r.sameMesh) {
        out.appendChild(h('div.warn-box', `Fark alanı yalnızca aynı mesh'i (aynı nokta ve hücreler) paylaşan vakalarda hesaplanır: ${r.reason}. Farklı mesh'ler için "Çizgi boyunca" sekmesini kullanın.`));
        return;
      }
      if (r.error) { out.appendChild(h('div.error-box', r.error)); return; }
      out.appendChild(h('div.faint', `B − A, hücre hücre (${r.nCells} hücre; A: t=${r.timeA}, B: t=${r.timeB}). RMS_V hacim ağırlıklıdır; bağıl RMS = RMS(B−A)/RMS(A).`));
      out.appendChild(h('div.tbl-scroll', h('table.tbl',
        h('tr', h('th', 'bileşen'), h('th', 'min'), h('th', 'maks'), h('th', 'ortalama'), h('th', 'RMS'), h('th', 'RMS_V'), h('th', 'bağıl RMS'), h('th', 'en büyük |fark| konumu')),
        Object.entries(r.stats).map(([k, s]) => h('tr', h('td.mono', k || D.field), h('td.num', num(s.min)), h('td.num', num(s.max)), h('td.num', num(s.mean)), h('td.num', num(s.rms)),
          h('td.num', num(s.rmsVol)), h('td.num', s.relRms == null ? '—' : (100 * s.relRms).toPrecision(3) + ' %'), h('td.num', `(${s.maxAt.map((x) => num(x, 4)).join(' ')})`))))));
    };
    tabBox.append(h('div.form',
      row('A', select(caseOpts, D.a, (v) => { D.a = Number(v); drawTab(); })),
      row('B', select(caseOpts, D.b, (v) => { D.b = Number(v); drawTab(); })),
      row('Alan', select(fields.map((f) => [f, f]), D.field || '', (v) => { D.field = v; go(); }))),
    out);
    await go();
  }

  await drawTab();
  return dispose;
}
