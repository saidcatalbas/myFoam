// Grafikler paneli: postProcessing verileri ve log residual'ları
import { api } from '../api.js';
import { S, scope } from '../store.js';
import { h, btn, icon, iconBtn, section, toast, clear, empty, bytes, ago, toggle, select } from '../ui.js';
import { Plot } from '../plot.js';
import { navigate, diagnoseLog } from '../actions.js';
import { spectrumDialog } from './results_extra.js';

let lastSel = null;

export default async function render(root) {
  const sc = scope();
  const r = await api.get('pp/list', { case: S.case });
  const box = h('div.plot-box.tall');
  const cols = h('div.btn-row');
  const info = h('div.muted');
  let plot = new Plot(box, { title: '', xLabel: '', yLabel: '' });
  const srcSec = section('Kaynaklar', { actions: [iconBtn('refresh', 'Yenile', () => navigate('plots'))] });
  const list = h('div.list', { style: { maxHeight: '260px', overflowY: 'auto' } });
  srcSec.body.appendChild(list);
  const data = r.items.filter((x) => x.kind === 'data');
  const logs = r.logs;
  if (!data.length && !logs.length) list.appendChild(empty('Henüz veri yok. Çözücüyü çalıştırın veya fonksiyon nesnesi ekleyin.', 'chart'));
  const groups = {};
  for (const it of data) (groups[it.fo] = groups[it.fo] || []).push(it);
  for (const [fo, items] of Object.entries(groups)) {
    list.appendChild(h('div.form-heading', { lang: 'en' }, fo));   // a path: English upper-casing (no Turkish dotted İ)
    for (const it of items) {
      const el = h('div.item', { class: lastSel === it.path ? 'active' : '' }, icon('chart', 14),
        h('div.item-main', h('div.item-title', it.file), h('div.item-sub', `t=${it.time ?? '-'} · ${bytes(it.size)} · ${ago(it.mtime)}`)));
      el.addEventListener('click', () => { lastSel = it.path; [...list.querySelectorAll('.item')].forEach((x) => x.classList.remove('active')); el.classList.add('active'); showTable(it); });
      list.appendChild(el);
    }
  }
  if (logs.length) {
    list.appendChild(h('div.form-heading', 'Loglar (residual geçmişi)'));
    for (const lg of logs) {
      const el = h('div.item', { class: lastSel === lg.path ? 'active' : '' }, icon('terminal', 14),
        h('div.item-main', h('div.item-title', lg.name), h('div.item-sub', `${bytes(lg.size)} · ${ago(lg.mtime)}`)),
        iconBtn('bug', 'Bu logu teşhis et', async (e) => { e.stopPropagation(); await diagnoseLog(lg.path); navigate('diagnostics'); }));
      el.addEventListener('click', () => { lastSel = lg.path; [...list.querySelectorAll('.item')].forEach((x) => x.classList.remove('active')); el.classList.add('active'); showLog(lg); });
      list.appendChild(el);
    }
  }
  root.appendChild(srcSec);
  root.append(h('div.stack', cols, box, info));

  async function showTable(it) {
    const t = await api.get('pp/table', { case: S.case, path: it.path });
    if (!t.columns.length) { toast('Tablo boş/okunamadı', 'warn'); return; }
    const x = t.columns[0];
    const ys = t.columns.slice(1).filter((c) => c.values.some((v) => typeof v === 'number' && isFinite(v)));
    const shown = new Set(ys.slice(0, 6).map((c) => c.name));
    const pref = ys.filter((c) => /^(Cd|Cl|Cm|Cs|total|sum|areaAverage|average|max|min)/i.test(c.name));
    if (pref.length) { shown.clear(); pref.slice(0, 6).forEach((c) => shown.add(c.name)); }
    const initial = ys.filter((c) => /_initial$/.test(c.name));
    const residualTable = initial.length > 0;
    if (residualTable) { shown.clear(); initial.forEach((c) => shown.add(c.name)); }
    const redraw = () => {
      plot.setSeries(ys.filter((c) => shown.has(c.name)).map((c) => ({ name: c.name, x: x.values, y: c.values.map((v) => (v == null ? NaN : v)) })));
    };
    plot.setTitle(`${it.fo} / ${it.file}`);
    plot.setLabels(x.name, '');
    plot.setLogY(residualTable);
    plot.resetZoom();
    clear(cols);
    for (const c of ys.slice(0, 40)) {
      const b = h('button.btn.sm', { type: 'button', class: shown.has(c.name) ? 'primary' : '' }, c.name);
      b.addEventListener('click', () => { if (shown.has(c.name)) shown.delete(c.name); else shown.add(c.name); b.classList.toggle('primary'); redraw(); });
      cols.appendChild(b);
    }
    if (!residualTable && ys.length && t.nRows >= 8) {
      cols.appendChild(btn('Spektrum (FFT)', () => spectrumDialog({ path: it.path, columns: ys.map((c) => c.name), column: shown.size === 1 ? [...shown][0] : undefined, table: t }),
        { small: true, icon: 'chart', cls: 'rep-fft-btn', title: 'Seçili sinyalin genlik spektrumu, baskın frekans ve Strouhal sayısı' }));
    }
    info.textContent = `${t.nRows} satır · son değerler: ` + ys.filter((c) => shown.has(c.name)).map((c) => {
      const v = c.values.filter((q) => typeof q === 'number');
      return `${c.name}=${v.length ? v[v.length - 1].toPrecision(5) : '-'}`;
    }).join('  ');
    redraw();
  }

  async function showLog(lg, merge = false) {
    const mon = await api.get('log/monitor', { case: S.case, path: lg.path, ...(merge ? { merge: 1 } : {}) });
    const times = mon.timeValues || [];
    const xOf = (i) => (times[i] !== undefined ? times[i] : i);
    clear(cols);
    plot.setTitle(`Residual — ${lg.name}`);
    plot.setLabels('iterasyon / zaman', 'başlangıç residual');
    plot.setLogY(true);
    plot.resetZoom();
    plot.setSeries(Object.entries(mon.res || {}).map(([f, pts]) => ({ name: f, x: pts.map((p) => xOf(p[0])), y: pts.map((p) => p[1]) })));
    const parts = [`${mon.nTimes} adım`, mon.lastTime != null ? `son t=${mon.lastTime}` : null, mon.converged ? 'yakınsadı ✓' : null,
      mon.fatal && mon.fatal.length ? 'FATAL ERROR ✗' : null, mon.signals && mon.signals.length ? 'çöktü ✗' : null,
      mon.exec ? `süre ${mon.exec[1]} s` : null, mon.nWarnings ? `${mon.nWarnings} uyarı` : null,
      Object.keys(mon.bounding || {}).length ? `bounding: ${Object.entries(mon.bounding).map(([k, v]) => `${k}×${v}`).join(', ')}` : null];
    info.textContent = parts.filter(Boolean).join(' · ');
    if (mon.nSegments > 1) {
      cols.appendChild(btn(merge ? 'Yalnızca son çalıştırma' : `Tüm çalıştırmalar (${mon.nSegments} parça, zamana göre birleşik)`,
        () => showLog(lg, !merge), { small: true, primary: merge }));
      if (merge && mon.segments) info.textContent += ' · parçalar: ' + mon.segments.map((x) => `${x.name} (${x.nTimes})`).join(', ');
    }
    if (mon.co && mon.co.length) {
      cols.appendChild(btn('Courant grafiği', () => {
        plot.setTitle(`Courant — ${lg.name}`); plot.setLogY(false);
        plot.setSeries([{ name: 'maks', x: mon.co.map((p) => xOf(Math.max(0, p[0] - 1))), y: mon.co.map((p) => p[2]) },
          { name: 'ort', x: mon.co.map((p) => xOf(Math.max(0, p[0] - 1))), y: mon.co.map((p) => p[1]) }]);
      }, { small: true }));
      cols.appendChild(btn('Residual grafiği', () => showLog(lg, merge), { small: true }));
    }
  }
  const first = lastSel && [...data, ...logs].find((x) => x.path === lastSel);
  if (first) (first.fo ? showTable(first) : showLog(first));
  else if (logs.length) showLog(logs.find((l) => /Foam/.test(l.name)) || logs[0]);
  return () => { sc.dispose(); plot.dispose(); };
}
