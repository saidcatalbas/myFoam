// Sonuçlar → Mühendislik özeti: debi dengesi, basınç düşümü, ortalamalar, y+, kuvvetler (CSV / HTML rapor)
import { api } from '../api.js';
import { S, runSteps, waitJob } from '../store.js';
import { h, btn, section, toast, row, input, toggle, clear, fmt } from '../ui.js';
import { t } from '../i18n.js';

const E = { refs: {}, data: null, busy: false };

const num = (x, d = 5) => (x == null || !isFinite(x) ? '—' : fmt(x, d));
const pct = (x) => (x == null ? '—' : (x * 100).toPrecision(3) + ' %');

export function engSection(getTime) {
  const sec = section('Mühendislik özeti (debi, basınç düşümü, y+, kuvvetler)', { open: false });
  const out = h('div.stack');
  const refBox = h('div.form');

  const parseVec = (v) => (v.match(/-?[\d.]+(?:e[-+]?\d+)?/gi) || []).map(Number);
  const setRef = (k, v) => { if (String(v).trim() === '') delete E.refs[k]; else E.refs[k] = v; };

  async function compute() {
    if (E.busy) return;
    E.busy = true;
    try {
      const d = await api.get('eng/summary', { case: S.case, time: getTime(), refs: JSON.stringify(E.refs) });
      E.data = d;
      draw();
    } catch (e) { toast('Özet hesaplanamadı: ' + (e.message || e), 'error'); } finally { E.busy = false; }
  }

  async function openfoamForces() {
    const d = E.data;
    if (!d) await compute();
    try {
      const r = await api.post('eng/forces', { case: S.case, time: getTime(), refs: E.refs });
      const j = await runSteps([r.step], r.step.name);
      const res = await waitJob(j.id);
      if (res.status !== 'done') { toast('OpenFOAM kuvvet hesabı başarısız — Çalıştır panelindeki loga bakın', 'error'); return; }
      toast('OpenFOAM kuvvet/katsayı hesabı tamamlandı', 'ok');
      await compute();
    } catch (e) { toast(e.message || String(e), 'error'); }
  }

  function drawRefs(r) {
    clear(refBox);
    const ph = (k, v) => (E.refs[k] != null ? '' : (v == null ? '' : (Array.isArray(v) ? `(${v.map((x) => +x.toPrecision(5)).join(' ')})` : String(+(+v).toPrecision(6)))));
    const f = (label, key, val, hint, vec) => row(label, input(E.refs[key] != null ? String(E.refs[key]) : '', (v) => { setRef(key, v); }, { placeholder: ph(key, val) + (E.refs[key] == null && val != null ? ' (otomatik)' : ''), cls: vec ? '' : 'num' }), hint);
    refBox.append(
      f('Yoğunluk ρ [kg/m³]', 'rho', r.rho, r.rho ? `kaynak: ${r.rhoSource}` : 'Boş: kinematik basınç (p/ρ) gösterilir. Pa ve kg/s için girin (ör. hava 1.225, su 998).'),
      f('Serbest akım hızı |U∞| [m/s]', 'magUInf', r.magUInf, 'Giriş yamasının ortalama hızı.'),
      f('Referans alan Aref [m²]', 'Aref', r.Aref, 'Seçili duvarların sürükleme yönündeki izdüşüm alanı.'),
      f('Referans uzunluk lRef [m]', 'lRef', r.lRef, 'Seçili duvarların sürükleme yönündeki uzunluğu.'),
      f('Moment merkezi CofR', 'CofR', r.CofR, '', true),
      f('Sürükleme yönü', 'dragDir', r.dragDir, 'Varsayılan: giriş akış yönü.', true),
      f('Kaldırma yönü', 'liftDir', r.liftDir, '', true),
      row('Kuvvet yamaları', h('span.hstack', { style: { flexWrap: 'wrap', gap: '6px' } },
        ...(r.wallsAvailable || []).map((w) => h('label.hstack', toggle((E.refs.wallPatches || r.wallPatches).includes(w), (v) => {
          const cur = new Set(E.refs.wallPatches || r.wallPatches);
          if (v) cur.add(w); else cur.delete(w);
          E.refs.wallPatches = [...cur];
        }), h('span.mono', w))))),
    );
  }

  function table(head, rows) {
    // wide tables (many columns in a narrow panel) scroll sideways instead of being cut off
    return h('div.tbl-scroll', h('table.tbl', h('tr', head.map((x) => h('th', x))), rows.map((r) => h('tr', r.map((c, i) => h(i === 0 ? 'td.mono' : 'td.num', c))))));
  }

  function draw() {
    const d = E.data;
    clear(out);
    if (!d) return;
    drawRefs(d.ref);
    const fl = d.flow;
    const okFlow = fl.imbalance != null && fl.imbalance < 0.01;
    out.append(h('div', { class: okFlow ? 'ok-box' : 'warn-box' },
      fl.imbalance == null ? 'Debi dengesi hesaplanamadı (U/phi yok).'
        : `Debi dengesi: giren ${num(fl.Qin, 5)} m³/s, çıkan ${num(fl.Qout, 5)} m³/s, net ${num(fl.net, 3)} m³/s (${pct(fl.imbalance)} ${okFlow ? '— süreklilik sağlanmış' : '— %1’in üzerinde: çözüm yakınsamamış ya da yama seçimi hatalı olabilir'}).` +
        (fl.mdotIn != null ? ` Kütlesel: giren ${num(fl.mdotIn, 5)} kg/s, çıkan ${num(fl.mdotOut, 5)} kg/s.` : '')));
    out.append(h('div.form-heading', `Yamalar (t=${d.time})`));
    out.append(table(['Yama', 'Alan [m²]', 'Debi Q [m³/s]', 'ṁ [kg/s]', `p ort. [${d.pUnit.split(' ')[0]}]`, 'toplam basınç', '|U| ort.', 'T ort.', 'y+ (min / ort / maks)'],
      d.patches.map((r) => [r.patch + (r.type ? ` (${r.type})` : ''), num(r.area, 4), num(r.Q, 5), num(r.mdot, 5), num(r.p, 5), num(r.pt, 5), num(r.Umag, 4), num(r.T, 4),
        r.yPlus ? `${num(r.yPlus.min, 3)} / ${num(r.yPlus.avg, 3)} / ${num(r.yPlus.max, 3)}` : '—'])));
    if (d.patches.some((r) => r.type === 'wall') && !d.hasYPlus && !d.patches.some((r) => r.yPlus)) {
      out.append(h('div.muted', 'y+ alanı yok: Sonuçlar → OpenFOAM son işlem → postProcess fonksiyonları → yPlus çalıştırın ya da blcalc panelinden hesaplayın.'));
    }
    if (d.dp) {
      const u = d.dp.unit.split(' ')[0];
      out.append(h('div.form-heading', `Basınç düşümü: giriş (${d.dp.inlets.join(', ')}) → çıkış (${d.dp.outlets.join(', ')})`));
      out.append(table(['', 'giriş', 'çıkış', `Δ [${u}]`], [
        ['statik p (alan ort.)', num(d.dp.staticIn), num(d.dp.staticOut), h('b', num(d.dp.static))],
        ['statik p (debi ağırlıklı)', num(d.dp.staticFluxIn), num(d.dp.staticFluxOut), num(d.dp.staticFlux)],
        ['toplam basınç (alan ort.)', num(d.dp.totalIn), num(d.dp.totalOut), num(d.dp.total)],
        ['toplam basınç (debi ağırlıklı)', num(d.dp.totalFluxIn), num(d.dp.totalFluxOut), h('b', num(d.dp.totalFlux))]]));
    }
    if (d.forcesPreview) {
      const f = d.forcesPreview;
      out.append(h('div.form-heading', 'Kuvvetler — ' + f.label));
      out.append(table(['Büyüklük', 'Değer'], [
        [`Sürükleme [${f.unit}]`, num(f.drag)], [`Kaldırma [${f.unit}]`, num(f.lift)],
        ['Cd (basınç)', num(f.Cd, 4)], ['Cl (basınç)', num(f.Cl, 4)]]));
    }
    out.append(h('div.btn-row', btn('Kuvvetleri OpenFOAM ile hesapla (viskoz dahil)', openfoamForces, { small: true, primary: true, icon: 'play',
      title: 'forces + forceCoeffs işlev nesnelerini kayıtlı sonuç üzerinde çözücüyle çalıştırır' })));
    if (d.openfoam && d.openfoamSplit) {
      const sp = d.openfoamSplit;
      out.append(h('div.form-heading', 'OpenFOAM forces / forceCoeffs (basınç + viskoz)'));
      out.append(table(['', 'toplam', 'basınç', 'viskoz'], [
        ['Sürükleme kuvveti', num(sp.drag.total), num(sp.drag.pressure), num(sp.drag.viscous)],
        ['Kaldırma kuvveti', num(sp.lift.total), num(sp.lift.pressure), num(sp.lift.viscous)],
        ['Cd', h('b', num(sp.Cd.total, 4)), num(sp.Cd.pressure, 4), num(sp.Cd.viscous, 4)],
        ['Cl', h('b', num(sp.Cl.total, 4)), num(sp.Cl.pressure, 4), num(sp.Cl.viscous, 4)]]));
      const cf = d.openfoam['coefficient.dat'];
      if (cf) out.append(h('div.faint', `OpenFOAM katsayı dosyası (t=${cf.time}): ` + ['Cd', 'Cl', 'Cs', 'CmPitch'].filter((k) => cf.values[k] != null).map((k) => `${k}=${num(cf.values[k], 4)}`).join('  ')));
    }
    for (const n of d.notes || []) out.append(h('div.faint', n));
  }

  // ---- exports (client side)
  const rowsFor = (d) => {
    const L = [['myFoam mühendislik özeti'], ['vaka', S.case], ['zaman', d.time], [], ['yama', 'tip', 'alan_m2', 'Q_m3_s', 'mdot_kg_s', 'p_ort', 'p_debi', 'pt_ort', 'pt_debi', 'U_ort', 'T_ort', 'yplus_min', 'yplus_ort', 'yplus_maks']];
    for (const r of d.patches) L.push([r.patch, r.type, r.area, r.Q, r.mdot, r.p, r.pFlux, r.pt, r.ptFlux, r.Umag, r.T, r.yPlus && r.yPlus.min, r.yPlus && r.yPlus.avg, r.yPlus && r.yPlus.max]);
    L.push([], ['basınç birimi', d.pUnit], ['debi giren', d.flow.Qin], ['debi çıkan', d.flow.Qout], ['net', d.flow.net], ['dengesizlik', d.flow.imbalance]);
    if (d.dp) L.push(['dp statik', d.dp.static], ['dp toplam', d.dp.total], ['dp toplam (debi ağırlıklı)', d.dp.totalFlux]);
    const r = d.ref;
    L.push([], ['referans', 'rho', r.rho, 'magUInf', r.magUInf, 'Aref', r.Aref, 'lRef', r.lRef]);
    if (d.forcesPreview) L.push(['kuvvet (yalnız basınç)', 'Fd', d.forcesPreview.drag, 'Fl', d.forcesPreview.lift, 'Cd', d.forcesPreview.Cd, 'Cl', d.forcesPreview.Cl]);
    if (d.openfoamSplit) L.push(['OpenFOAM', 'Cd', d.openfoamSplit.Cd.total, 'Cd_basinc', d.openfoamSplit.Cd.pressure, 'Cd_viskoz', d.openfoamSplit.Cd.viscous, 'Cl', d.openfoamSplit.Cl.total]);
    return L;
  };
  const download = (name, text, type) => {
    const a = h('a', { href: URL.createObjectURL(new Blob([text], { type })), download: name });
    a.click();
  };
  const exportCsv = () => {
    if (!E.data) return;
    const csv = rowsFor(E.data).map((r) => r.map((x) => (x == null ? '' : /[",;\n]/.test(String(x)) ? `"${String(x).replace(/"/g, '""')}"` : x)).join(',')).join('\n');
    download(`myFoam-ozet-t${E.data.time}.csv`, '﻿' + csv, 'text/csv;charset=utf-8');
  };
  const exportHtml = () => {
    if (!E.data) return;
    // every value that may come from the case (folder/patch names, units) is escaped: the report is opened from disk
    const esc = (x) => String(x).replace(/[&<>"']/g, (ch) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[ch]);
    const tbl = (rows) => `<table>${rows.map((r) => `<tr>${r.map((c) => `<td>${c == null ? '' : typeof c === 'number' ? +c.toPrecision(6) : esc(c)}</td>`).join('')}</tr>`).join('')}</table>`;
    const html = t(`<!doctype html><meta charset="utf-8"><title>myFoam özet raporu</title><style>body{font:14px system-ui;margin:2em}table{border-collapse:collapse;margin:1em 0}td{border:1px solid #bbb;padding:3px 8px;text-align:right}tr:first-child td{font-weight:600;background:#eee}</style>`) +
      t(`<h1>myFoam mühendislik özeti</h1><p>Vaka: ${esc(S.case)}<br>Zaman: ${esc(E.data.time)}<br>Oluşturulma: ${new Date().toLocaleString(mfLocale())}</p>${tbl(rowsFor(E.data).slice(4))}`) +
      t(`<p>Not: Basınç birimi ${esc(E.data.pUnit)}. Kuvvet ön izlemesi yalnızca basınç kuvvetidir; viskoz kısım OpenFOAM forces sonucundadır.</p>`);
    download(`myFoam-rapor-t${E.data.time}.html`, html, 'text/html;charset=utf-8');
  };

  sec.body.append(
    h('div.muted', 'Yazılmış alanlardan (U, p, phi, T, yPlus) hesaplanır; çözücüyü yeniden çalıştırmaya veya fonksiyon nesnesi eklemeye gerek yoktur.'),
    h('div.btn-row', btn('Hesapla / yenile', compute, { small: true, primary: true, icon: 'list' }),
      btn('CSV', exportCsv, { small: true, icon: 'download' }), btn('HTML rapor', exportHtml, { small: true, icon: 'download' })),
    refBox, out);
  return sec;
}
