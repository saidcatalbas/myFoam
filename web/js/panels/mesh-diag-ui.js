// Mesh paneli yardımcıları: hücre sayısı tahmini, locationInMesh/akış tipi uyarısı, mesh sonrası denetim kartı
// (bölge/sızıntı kontrolü, katman tablosu, önceki denemeler). Sunucu tarafı: server/meshdiag.py
import { api } from '../api.js';
import { S } from '../store.js';
import { h, btn, section, fmt, clear } from '../ui.js';
import { navigate } from '../actions.js';

const kfmt = (n) => (n >= 1e6 ? `${(n / 1e6).toFixed(2)} milyon` : n >= 1e3 ? `${Math.round(n / 1e3)} bin` : String(n));

/** Hücre sayısı tahmini kutusu. box.update({ fromDict: true } | { files, level:[a,b], feature, nBetween, layers, mode, bg, regions }) */
export function estimateBox() {
  const box = h('div.mesh-est');
  let seq = 0;
  box.update = async (params, { maxGlobal } = {}) => {
    const my = ++seq;
    let r;
    try { r = await api.post('mesh/estimate', { case: S.case, ...params }); } catch (e) {
      if (my === seq) { clear(box); box.append(h('div.faint', 'Hücre sayısı tahmin edilemedi: ' + e.message)); }
      return;
    }
    if (my !== seq) return;
    clear(box);
    const mg = maxGlobal || (r.settings && r.settings.maxGlobalCells) || 2000000;
    // 2B: snappy'nin süresini ve maxGlobalCells sınırını belirleyen ara (3B) mesh'tir
    const big = r.twoD ? r.twoD.cells3d : r.cells;
    const cls = big > mg ? 'error-box' : big > 2e6 ? 'error-box' : big > 5e5 ? 'warn-box' : 'ok-box';
    const p = r.parts || {};
    const lv = params.level || (r.settings ? [r.settings.levelMin, r.settings.levelMax] : null);
    const sizes = lv ? `Arka plan hücresi ${fmt(r.h0, 3)} m → seviye ${lv[0]}: ${fmt(r.h0 / 2 ** lv[0], 3)} m, seviye ${lv[1]}: ${fmt(r.h0 / 2 ** lv[1], 3)} m. ` : '';
    box.append(h(`div.${cls}`,
      h('b', r.twoD ? `Tahmini 2B hücre sayısı: ~${kfmt(r.cells)}` : `Tahmini hücre sayısı: ~${kfmt(r.cells)}`), ` (aralık ${kfmt(r.low)} – ${kfmt(r.high)}). `,
      h('div.faint', `${sizes}Dağılım: arka plan ~${kfmt(p.background || 0)}, yüzey/kenar ~${kfmt(p.surface || 0)}, bölgesel inceltme ~${kfmt(p.regions || 0)}, katmanlar ~${kfmt(p.layers || 0)}.`),
      r.twoD ? h('div.faint', `snappyHexMesh'in ara (3B) mesh'i ~${kfmt(r.twoD.cells3d)} hücre: dilim z'de ${r.twoD.nz} hücre, inceltme z'yi de böler. extrudeMesh bunu tek hücre kalınlığa indirir.`) : null,
      big > mg ? h('div', `Tahmin maxGlobalCells (${kfmt(mg)}) değerini aşıyor: inceltme yarıda kesilir. Seviyeyi düşürün ya da sınırı yükseltin.`) : null,
      big > 5e5 && big <= mg ? h('div', 'Bu boyutta mesh uzun sürer ve bol RAM ister; seviyeyi bir azaltmak hücre sayısını ~4-8 kat düşürür.') : null));
  };
  return box;
}

/** locationInMesh, seçilen akış tipiyle (dış/iç) çelişiyorsa kırmızı uyarı + tek tık düzeltme. */
export function intentChip(loc) {
  const box = h('div');
  if (!loc) return box;
  const nums = (String(loc).match(/-?\d*\.?\d+(?:e[-+]?\d+)?/gi) || []).map(Number);
  if (nums.length !== 3) return box;
  api.post('locate/check', { case: S.case, point: nums }).then((r) => {
    if (!r.intentMismatch) return;
    const ext = r.intent === 'external';
    box.append(h('div.error-box', { style: { display: 'flex', gap: '8px', alignItems: 'center', flexWrap: 'wrap' } },
      h('span', `locationInMesh seçili ${ext ? 'dış' : 'iç'} akışla çelişiyor: nokta geometrinin ${r.inside.length ? 'İÇİNDE' : 'DIŞINDA'}. `
        + (ext ? 'Mesh yalnızca gövdenin içini kapsar.' : 'Mesh gövdenin dışını (arka plan kutusunu) tutar.')),
      btn('Düzelt (otomatik bul)', async () => {
        await api.post('action', { case: S.case, action: 'autoLocation', params: { mode: r.intent } });
        navigate('mesh', 'snappy:locationInMesh');
      }, { small: true, primary: true })));
  }).catch(() => {});
  return box;
}

const delta = (a, b, pct = true) => {
  if (a == null || b == null || !isFinite(a) || !isFinite(b) || b === 0) return '';
  const d = pct ? ((a - b) / Math.abs(b)) * 100 : a - b;
  if (Math.abs(d) < 0.05) return '';
  return ` (${d > 0 ? '+' : ''}${pct ? d.toFixed(0) + '%' : d.toFixed(1)})`;
};

/** Mesh sonrası denetim: bölge/sızıntı kontrolü, snappy sorunları, katman tablosu, önceki denemeler. Boşsa gizli kalır. */
export function postMeshCard() {
  const sec = section('Mesh sonrası denetim ve önceki denemeler', { open: true });
  sec.style.display = 'none';
  sec.refresh = async () => {
    let d;
    try { d = await api.get('mesh/diag', { case: S.case }); } catch { return; }
    clear(sec.body);
    const L = d.layers || {};
    const hasLayers = (L.rows || []).length > 0;
    if (!d.region && !(d.issues || []).length && !hasLayers && !(d.history || []).length) { sec.style.display = 'none'; return; }
    sec.style.display = '';
    const { renderIssues } = await import('./diagnostics.js');
    const iss = [...(d.region ? [d.region] : []), ...(d.issues || [])];
    if (iss.length) sec.body.appendChild(renderIssues(iss, { onFixed: () => sec.refresh() }));
    if (hasLayers) {
      const wl = Object.fromEntries((d.walls || []).map((w) => [w.patch, w]));
      const t = h('table.tbl', h('tr', h('th', 'Yama'), h('th', 'Yüz'), h('th', 'Katman (hedef / ort.)'), h('th', 'Kalınlık %'), h('th', 'İlk hücre (log)'), h('th', 'Δy₁ min – maks (mesh)')));
      for (const r of L.rows) {
        const w = wl[r.patch];
        t.appendChild(h('tr', h('td.mono', r.patch), h('td.num', String(r.faces)), h('td.num', `${r.target} / ${fmt(r.mesh, 3)}`),
          h('td.num', { style: r.percent < 80 ? { color: 'var(--danger)' } : null }, fmt(r.percent, 3)),
          h('td.num', r.nearWall != null ? fmt(r.nearWall, 3) + ' m' : '—'),
          h('td.num', w ? `${fmt(w.hMin, 3)} – ${fmt(w.hMax, 3)} m` : '—')));
      }
      sec.body.appendChild(h('div.form-heading', 'Sınır tabakası kapsaması (snappyHexMesh)'));
      sec.body.appendChild(t);
      const bits = [];
      if (L.extruded) bits.push(`katmanlanan yüz: %${fmt(L.extruded.pct, 3)} (${L.extruded.n}/${L.extruded.of})`);
      if (L.added) bits.push(`eklenen hücre: %${fmt(L.added.pct, 3)} (${L.added.n}/${L.added.of})`);
      const ph = L.phases || {};
      if (ph.total) bits.push(`süre: ${fmt(ph.total, 3)} s (inceltme ${fmt(ph.refine || 0, 3)}, snap ${fmt(ph.snap || 0, 3)}, katman ${fmt(ph.layers || 0, 3)})`);
      if (bits.length) sec.body.appendChild(h('div.faint', bits.join(' · ')));
    }
    const hist = d.history || [];
    if (hist.length) {
      sec.body.appendChild(h('div.form-heading', 'Önceki denemeler (en yeni üstte; parantez: bir önceki denemeye göre değişim)'));
      const t = h('table.tbl', h('tr', h('th', 'Zaman'), h('th', 'Hücre'), h('th', 'Maks ortog.'), h('th', 'Maks çarpıklık'), h('th', 'Katman min %'), h('th', 'Süre'), h('th', 'Ayar')));
      const rows = hist.slice().reverse();
      rows.forEach((r, i) => {
        const prev = rows[i + 1];
        const when = new Date(r.ts * 1000).toLocaleString(mfLocale(), { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' });
        const s = r.settings || {};
        t.appendChild(h('tr', h('td', when), h('td.num', r.cells.toLocaleString(mfLocale()) + (prev ? delta(r.cells, prev.cells) : '')),
          h('td.num', r.maxNonOrtho != null ? fmt(r.maxNonOrtho, 3) + (prev ? delta(r.maxNonOrtho, prev.maxNonOrtho, false) : '') : '—'),
          h('td.num', r.maxSkewness != null ? fmt(r.maxSkewness, 3) : '—'),
          h('td.num', r.layers && r.layers.minPercent != null ? fmt(r.layers.minPercent, 3) : '—'),
          h('td.num', r.seconds ? fmt(r.seconds, 3) + ' s' : '—'),
          h('td.faint', s.level ? `seviye ${s.level}, ${s.layers || 0} katman` : '—')));
      });
      sec.body.appendChild(t);
    }
  };
  sec.refresh();
  return sec;
}
