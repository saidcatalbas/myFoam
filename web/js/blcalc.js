// Sınır tabakası (BL) / y+ hesapları ve tasarım bileşenleri
// - blDesigner: y+ ↔ ilk katman kalınlığı (iki yönlü), katman sayısı / genişleme / toplam kalınlık çözümü,
//   yüzey hücresine geçiş kontrolü, snappyHexMeshDict'e uygulama
// - wallAnalysis: mevcut mesh'teki duvar ilk hücreleri, tahmini ve ölçülen y+, hedefe göre öneri
// - gradingCalc: blockMesh duvar kademelendirmesi (ilk hücre → genişleme oranı)
import { api } from './api.js';
import { S, loadDict, dictOps, getIn, runSteps, waitJob, refreshSummary } from './store.js';
import { h, btn, icon, section, toast, row, input, select, toggle, fmt, clear, unq } from './ui.js';
import { loadBoundary, scene, refreshTree } from './scene.js';

// ---------------------------------------------------------------------------
// math
// ---------------------------------------------------------------------------
export function skinFriction(U, L, nu, flow = 'external', corr = 'white') {
  const Re = Math.max(Math.abs(U) * L / Math.max(nu, 1e-30), 1);
  let Cf;
  if (flow === 'internal') {
    const f = Re > 2300 ? 0.316 * Re ** -0.25 : 64 / Re;      // Darcy
    Cf = f / 4;
  } else if (corr === 'laminar') Cf = 0.664 / Math.sqrt(Re);
  else if (corr === 'schlichting') Cf = (2 * Math.log10(Re) - 0.65) ** -2.3;
  else Cf = 0.026 / Re ** (1 / 7);
  return { Re, Cf };
}

export function wallUnits({ U, L, nu, rho = 1, flow = 'external', corr = 'white' }) {
  const { Re, Cf } = skinFriction(U, L, nu, flow, corr);
  const tauW = 0.5 * Cf * rho * U * U;
  const uTau = Math.sqrt(tauW / rho);
  let delta;
  if (flow === 'internal') delta = L / 2;
  else if (corr === 'laminar') delta = 5.0 * L / Math.sqrt(Re);
  else delta = 0.37 * L / Re ** 0.2;
  return { Re, Cf, tauW, uTau, delta, lv: nu / Math.max(uTau, 1e-30) };   // lv = viscous length ν/uτ
}

/** first-cell height Δy₁ (cell-centred FV: wall distance of centre = Δy₁/2) for target y+ */
export const heightForYplus = (yp, w) => 2 * yp * w.lv;
export const yplusForHeight = (h1, w) => (h1 / 2) / w.lv;

export const stackTotal = (t1, r, N) => (Math.abs(r - 1) < 1e-9 ? t1 * N : t1 * (r ** N - 1) / (r - 1));
export const stackLayers = (t1, r, N) => Array.from({ length: N }, (_, i) => t1 * r ** i);

/** solve r from t1, N, T (geometric series) */
export function solveRatio(t1, N, T) {
  if (N <= 1) return 1;
  const f = (r) => stackTotal(t1, r, N) - T;
  let lo = 0.5, hi = 3;
  if (f(lo) > 0) return lo;
  if (f(hi) < 0) return hi;
  for (let i = 0; i < 80; i++) { const m = (lo + hi) / 2; if (f(m) > 0) hi = m; else lo = m; }
  return (lo + hi) / 2;
}

/** smallest N so that the stack reaches T */
export function solveCount(t1, r, T) {
  if (T <= t1) return 1;
  if (Math.abs(r - 1) < 1e-9) return Math.ceil(T / t1);
  return Math.max(1, Math.ceil(Math.log(1 + T * (r - 1) / t1) / Math.log(r)));
}

/** N so that the last layer ≈ target thickness (e.g. 0.4·Δs: what snappy can extrude reliably) */
export function countForTransition(t1, r, target) {
  if (!(target > 0) || !(t1 > 0)) return 1;
  if (t1 >= target) return 1;
  if (r <= 1.0001) return Math.max(1, Math.round(target / t1));
  return Math.max(1, Math.round(1 + Math.log(target / t1) / Math.log(r)));
}

/** blockMesh one-sided grading: length L, N cells, first cell d1 → { ratio r, grading (last/first) } */
export function gradingFor(L, N, d1) {
  if (!(N > 1) || !(d1 > 0) || !(L > 0)) return { r: 1, grading: 1, last: L / Math.max(N, 1) };
  if (d1 * N >= L) {      // first cell larger than uniform → shrinking
    const r = solveRatio(d1, N, L);
    return { r, grading: r ** (N - 1), last: d1 * r ** (N - 1) };
  }
  let lo = 1 + 1e-9, hi = 5;
  const f = (r) => stackTotal(d1, r, N) - L;
  if (f(hi) < 0) hi = 50;
  for (let i = 0; i < 100; i++) { const m = (lo + hi) / 2; if (f(m) > 0) hi = m; else lo = m; }
  const r = (lo + hi) / 2;
  return { r, grading: r ** (N - 1), last: d1 * r ** (N - 1) };
}

// ---------------------------------------------------------------------------
// shared context: reference flow + surface cell size
// ---------------------------------------------------------------------------
let refCache = null;
export async function flowRef(force = false) {
  if (!refCache || force || refCache.case !== S.case) {
    try { refCache = { case: S.case, ...(await api.get('flowref', { case: S.case })) }; } catch { refCache = { case: S.case }; }
  }
  return refCache;
}

async function surfaceCellSizes() {
  // background cell from blockMeshDict; per refinementSurface min level
  const out = { h0: null, levels: {} };
  const bm = await loadDict('system/blockMeshDict', true).catch(() => null);
  if (bm && bm.exists) {
    const d = bm.data;
    const nums = (s) => (String(s ?? '').match(/-?\d*\.?\d+(?:e[-+]?\d+)?/gi) || []).map(Number);
    const verts = [...String(d.vertices || '').matchAll(/\(\s*([^()]+?)\s*\)/g)].map((m) => nums(m[1])).filter((v) => v.length === 3);
    const sc = Number(d.scale ?? d.convertToMeters ?? 1) || 1;
    const bl = String(typeof d.blocks === 'string' ? d.blocks : JSON.stringify(d.blocks || '')).match(/hex\s*\([^)]*\)\s*(?:\w+\s*)?\(\s*(\d+)\s+(\d+)\s+(\d+)\s*\)/);
    if (verts.length && bl) {
      const mn = [0, 1, 2].map((i) => Math.min(...verts.map((v) => v[i])) * sc);
      const mx = [0, 1, 2].map((i) => Math.max(...verts.map((v) => v[i])) * sc);
      const n = [+bl[1], +bl[2], +bl[3]];
      out.h0 = Math.max(...[0, 1, 2].map((i) => (mx[i] - mn[i]) / n[i]));
    }
  }
  const sn = await loadDict('system/snappyHexMeshDict', true).catch(() => null);
  if (sn && sn.exists) {
    const rs = getIn(sn.data, ['castellatedMeshControls', 'refinementSurfaces'], {}) || {};
    for (const [k, v] of Object.entries(rs)) {
      const lv = (String((v && v.level) || '').match(/\d+/g) || []).map(Number);
      if (lv.length) out.levels[k] = lv[0];
      for (const [rk, rv] of Object.entries((v && v.regions) || {})) {
        const l2 = (String((rv && rv.level) || '').match(/\d+/g) || []).map(Number);
        if (l2.length) out.levels[`${k}_${rk}`] = l2[0];
      }
    }
  }
  return out;
}

const e = (x, d = 3) => (x === undefined || x === null || !isFinite(x) ? '—' : fmt(x, d));

// ---------------------------------------------------------------------------
// BL designer
// ---------------------------------------------------------------------------
/**
 * @param {object} o  { snappy: snappy dict data or null, onApplied }
 */
export function blDesigner(o = {}) {
  const st = { flow: 'external', corr: 'white', U: 10, L: 1, nu: 1.5e-5, rho: 1, yplus: 1, t1: null, lock: 'yplus',
    mode: 'transition', tr: 0.4, r: 1.2, N: 8, T: null, ds: null, level: null, surf: null, abs: true, patches: null };
  const root = h('div.bl');
  const refLine = h('div.faint');
  const wuOut = h('div.bl-wu');
  const stackOut = h('div');
  const chart = h('div.bl-chart');
  const warn = h('div.bl-warn');
  const t1In = input('', (v) => { const x = Number(v); if (x > 0) { st.t1 = x; st.lock = 't1'; recalc(); } }, { cls: 'num', live: 250, placeholder: 'ör. 2e-5' });
  const ypIn = input(String(st.yplus), (v) => { const x = Number(v); if (x > 0) { st.yplus = x; st.lock = 'yplus'; recalc(); } }, { cls: 'num', live: 250 });
  const UIn = input(String(st.U), (v) => { st.U = Number(v) || st.U; recalc(); }, { cls: 'num', live: 250 });
  const LIn = input(String(st.L), (v) => { st.L = Number(v) || st.L; recalc(); }, { cls: 'num', live: 250 });
  const nuIn = input(String(st.nu), (v) => { st.nu = Number(v) || st.nu; recalc(); }, { cls: 'num', live: 250 });
  const rIn = input(String(st.r), (v) => { st.r = Math.max(1, Number(v) || 1.2); recalc(); }, { cls: 'num', live: 250 });
  const trIn = input(String(st.tr), (v) => { const x = Number(v); if (x > 0) { st.tr = x; recalc(); } }, { cls: 'num', live: 250 });
  const NIn = input(String(st.N), (v) => { st.N = Math.max(1, Math.round(Number(v) || 1)); recalc(); }, { cls: 'num', live: 250 });
  const TIn = input('', (v) => { st.T = Number(v) || null; recalc(); }, { cls: 'num', live: 250, placeholder: 'boş = δ' });
  const dsIn = input('', (v) => { st.ds = Number(v) || null; recalc(); }, { cls: 'num', live: 250, placeholder: 'h₀/2^seviye' });
  const modeRows = h('div.form');
  const presets = h('div.btn-row',
    btn('Düşük-Re (y+ ≈ 1)', () => { st.yplus = 1; st.lock = 'yplus'; ypIn.value = '1'; recalc(); }, { small: true, title: 'kOmegaSST / Spalart-Allmaras ile viskoz alt tabakayı çözmek için' }),
    btn('Her y+ (Spalding, ≈ 5)', () => { st.yplus = 5; st.lock = 'yplus'; ypIn.value = '5'; recalc(); }, { small: true, title: 'nutUSpaldingWallFunction tüm y+ aralığında geçerlidir' }),
    btn('Duvar fonksiyonu (y+ ≈ 50)', () => { st.yplus = 50; st.lock = 'yplus'; ypIn.value = '50'; recalc(); }, { small: true, title: 'nutkWallFunction / k-ε: y+ 30–300' }));

  const drawModeRows = () => {
    clear(modeRows);
    modeRows.appendChild(row('Genişleme oranı r', rIn, 'Ardışık katman kalınlık oranı. 1.1–1.25 önerilir; 1.3 üstü çözüm kalitesini düşürür.'));
    if (st.mode === 'transition') modeRows.appendChild(row('Son katman / Δs hedefi', trIn, 'Son (en dış) katmanın çekirdek hücreye oranı. snappy pratikte 0.3–0.6 aralığında güvenilir katman üretir; 1/r tam yumuşak geçiş verir ama çok kalın yığın ister.'));
    if (st.mode === 'count') modeRows.appendChild(row('Katman sayısı N', NIn));
    if (st.mode === 'total') modeRows.appendChild(row('Toplam kalınlık T', TIn, 'Boş bırakılırsa tahmini sınır tabaka kalınlığı δ kullanılır.', { unit: 'm' }));
    if (st.mode === 'totalCount') { modeRows.appendChild(row('Katman sayısı N', NIn)); modeRows.appendChild(row('Toplam kalınlık T', TIn, null, { unit: 'm' })); }
    modeRows.appendChild(row('Yüzey hücre boyutu Δs', dsIn, 'Katmanların bittiği yerdeki çekirdek hücre: arka plan hücresi / 2^(yüzey min seviyesi). Geçişin yumuşaklığını ve göreli boyutları bulmak için kullanılır.', { unit: 'm' }));
  };
  const modeSel = select([
    ['transition', 'Geçişe göre: son katman ≈ 0.4·Δs (snappy için önerilen)'],
    ['count', 'Katman sayısı ver → toplam kalınlığı hesapla'],
    ['total', 'Toplam kalınlık ver (ör. δ) → katman sayısını hesapla'],
    ['totalCount', 'Toplam kalınlık + katman sayısı → genişleme oranını hesapla'],
  ], st.mode, (v) => { st.mode = v; drawModeRows(); recalc(); });

  let last = null;
  function recalc() {
    const w = wallUnits(st);
    let t1, yp;
    if (st.lock === 't1' && st.t1 > 0) { t1 = st.t1; yp = yplusForHeight(t1, w); if (document.activeElement !== ypIn) ypIn.value = fmt(yp, 3); }
    else { yp = st.yplus; t1 = heightForYplus(yp, w); if (document.activeElement !== t1In) t1In.value = fmt(t1, 3); }
    const ds = st.ds || null;
    let r = st.r, N = st.N;
    const T0 = st.T || w.delta;
    if (st.mode === 'transition') N = ds ? countForTransition(t1, r, st.tr * ds) : st.N;
    else if (st.mode === 'total') N = solveCount(t1, r, T0);
    else if (st.mode === 'totalCount') r = solveRatio(t1, N, T0);
    N = Math.min(N, 60);
    const T = stackTotal(t1, r, N);
    const tN = t1 * r ** (N - 1);
    last = { w, t1, yp, r, N, T, tN, ds };
    clear(wuOut);
    wuOut.append(
      kv('Re', e(w.Re, 3)), kv('Cf', e(w.Cf, 3)), kv('τw / ρ', `${e(w.tauW / st.rho, 3)} m²/s²`), kv('uτ', `${e(w.uTau, 3)} m/s`),
      kv('δ (tahmini BL)', `${e(w.delta, 3)} m`), kv('y (hücre merkezi)', `${e(t1 / 2, 3)} m`),
      kv('İlk katman Δy₁', h('b', `${e(t1, 3)} m`)), kv('y+', h('b', e(yp, 3))));
    clear(stackOut);
    const rel = ds ? (x) => fmt(x / ds, 3) : () => '—';
    stackOut.appendChild(h('table.tbl.bl-tbl',
      h('tr', h('th', ''), h('th', 'Mutlak'), h('th', 'Göreli (÷Δs)')),
      h('tr', h('td', 'Katman sayısı N'), h('td.num', h('b', String(N))), h('td.num', '')),
      h('tr', h('td', 'Genişleme r'), h('td.num', h('b', fmt(r, 4))), h('td.num', '')),
      h('tr', h('td', 'İlk katman'), h('td.num', `${e(t1)} m`), h('td.num', rel(t1))),
      h('tr', h('td', 'Son katman'), h('td.num', `${e(tN)} m`), h('td.num', rel(tN))),
      h('tr', h('td', 'Toplam kalınlık'), h('td.num', `${e(T)} m`), h('td.num', rel(T))),
      h('tr', h('td', 'T / δ'), h('td.num', fmt(T / w.delta, 3)), h('td.num', '')),
      ds ? h('tr', h('td', 'Geçiş Δs / son katman'), h('td.num', h('b', fmt(ds / tN, 3))), h('td.num', '')) : null));
    drawChart(t1, r, N, ds);
    clear(warn);
    const W = [];
    if (r > 1.3) W.push(['warn', `Genişleme oranı ${fmt(r, 3)} yüksek (> 1.3): katmanlar arası ani büyüme çözüm doğruluğunu düşürür.`]);
    if (r < 1.02 && N > 3) W.push(['info', 'Genişleme ≈ 1: katmanlar eşit kalınlıkta, hücre sayısı gereksiz artabilir.']);
    if (ds) {
      const q = ds / tN;
      if (q > 5) W.push(['warn', `Son katman çekirdek hücreden ${fmt(q, 3)}× ince: ani geçiş. Katman sayısını/r'yi artırın ya da yüzey seviyesini yükseltin.`]);
      else if (q < 0.5) W.push(['warn', `Son katman çekirdek hücreden kalın (oran ${fmt(q, 3)}): snappy katmanları sıkıştırır/atar. N'yi azaltın.`]);
      if (T > 2.5 * ds) W.push(['warn', `Toplam kalınlık Δs'nin ${fmt(T / ds, 3)} katı: snappy bu kadar kalın katmanı genelde oluşturamaz (kapsama düşer).`]);
      if (t1 / ds < 0.002) W.push(['info', `İlk katman Δs'nin ${fmt(t1 / ds, 2)} katı: snappy için çok ince; katman kapsaması düşebilir. relativeSizes false + yüzey seviyesini 1 artırmak yardımcı olur.`]);
    }
    if (N >= 40) W.push(['warn', `${N} katman çok fazla (hücre sayısı ve snappy süresi). r'yi artırın ya da hedef y+'yı yeniden düşünün.`]);
    if (st.yplus > 5 && st.yplus < 30 && st.lock === 'yplus') W.push(['info', 'y+ 5–30 tampon bölgede: duvar fonksiyonu olarak nutUSpaldingWallFunction kullanın.']);
    if (T < w.delta && st.yplus <= 2) W.push(['info', `Katmanlar BL'nin %${fmt(100 * T / w.delta, 2)}'ini kapsıyor; düşük-Re yaklaşımında BL'nin tamamını (T ≥ δ) kapsamak idealdir.`]);
    for (const [k, m] of W) warn.appendChild(h(k === 'warn' ? 'div.warn-box' : 'div.info-box', m));
  }

  function drawChart(t1, r, N, ds) {
    clear(chart);
    const n = Math.min(N, 40);
    const vals = stackLayers(t1, r, n);
    const top = Math.max(vals[n - 1], ds || 0);
    const W = 300, H = 90, bw = W / (n + (ds ? 2 : 0));
    const ns = 'http://www.w3.org/2000/svg';
    const svg = document.createElementNS(ns, 'svg');
    svg.setAttribute('viewBox', `0 0 ${W} ${H + 14}`);
    svg.setAttribute('class', 'bl-svg');
    const rect = (x, y, w, hh, cls, title) => {
      const rc = document.createElementNS(ns, 'rect');
      rc.setAttribute('x', x); rc.setAttribute('y', y); rc.setAttribute('width', Math.max(1, w)); rc.setAttribute('height', Math.max(0.8, hh));
      rc.setAttribute('class', cls);
      const t = document.createElementNS(ns, 'title'); t.textContent = title; rc.appendChild(t);
      svg.appendChild(rc);
    };
    vals.forEach((v, i) => rect(i * bw + 1, H - (v / top) * H, bw - 2, (v / top) * H, 'bl-bar', `katman ${i + 1}: ${fmt(v, 3)} m`));
    if (ds) rect((n + 1) * bw + 1, H - (ds / top) * H, bw - 2, (ds / top) * H, 'bl-core', `çekirdek hücre Δs = ${fmt(ds, 3)} m`);
    const lab = document.createElementNS(ns, 'text');
    lab.setAttribute('x', 2); lab.setAttribute('y', H + 12); lab.setAttribute('class', 'bl-lab');
    lab.textContent = `katman kalınlıkları (1 → ${n})${ds ? '  ·  sağdaki: çekirdek hücre Δs' : ''}`;
    svg.appendChild(lab);
    chart.appendChild(svg);
  }

  // surface level picker (fills Δs)
  const lvlBox = h('span.hstack.grow');
  const fillContext = async () => {
    const ref = await flowRef(true);
    if (ref.U) { st.U = +(+ref.U).toPrecision(4); UIn.value = String(st.U); }
    if (ref.nu) { st.nu = +(+ref.nu).toPrecision(4); nuIn.value = String(st.nu); }
    if (ref.L) { st.L = +(+ref.L).toPrecision(4); LIn.value = String(st.L); }
    if (ref.flow) { st.flow = ref.flow; flowSel.value = ref.flow; }
    refLine.textContent = [ref.Usource && `U: ${ref.Usource}`, ref.nuSource && `ν: ${ref.nuSource}`, ref.Lsource && `L: ${ref.Lsource}`].filter(Boolean).join(' · ') || 'Vakadan referans değer okunamadı — elle girin.';
    const sz = await surfaceCellSizes();
    clear(lvlBox);
    const names = Object.keys(sz.levels);
    if (sz.h0 && names.length) {
      st.surf = st.surf && sz.levels[st.surf] !== undefined ? st.surf : names[0];
      const apply = () => { st.ds = sz.h0 / 2 ** sz.levels[st.surf]; dsIn.value = fmt(st.ds, 3); recalc(); };
      lvlBox.append(select(names.map((n) => [n, `${n} (seviye ${sz.levels[n]} → ${fmt(sz.h0 / 2 ** sz.levels[n], 3)} m)`]), st.surf, (v) => { st.surf = v; apply(); }));
      apply();
    } else if (sz.h0) {
      lvlBox.append(h('span.muted', `arka plan h₀ = ${fmt(sz.h0, 3)} m`));
    } else lvlBox.append(h('span.muted', 'blockMeshDict yok'));
    recalc();
  };
  const flowSel = select([['external', 'Dış akış (düz levha korelasyonu)'], ['internal', 'İç akış (boru/kanal, L = çap/yükseklik)']], st.flow, (v) => { st.flow = v; recalc(); });
  const corrSel = select([['white', 'Türbülanslı: Cf = 0.026/Re^(1/7)'], ['schlichting', 'Türbülanslı: Schlichting'], ['laminar', 'Laminer: Blasius']], st.corr, (v) => { st.corr = v; recalc(); });

  root.append(
    h('div.form-heading', '1 · Akış ve hedef y+'),
    refLine,
    h('div.form',
      row('Akış tipi', flowSel),
      row('Korelasyon', corrSel),
      row('Referans hız U', UIn, null, { unit: 'm/s' }),
      row('Referans uzunluk L', LIn, 'Dış akışta gövde boyu (akış yönünde), iç akışta boru çapı / kanal yüksekliği.', { unit: 'm' }),
      row('Kinematik viskozite ν', nuIn, null, { unit: 'm²/s' })),
    presets,
    h('div.form',
      row('Hedef y+', ypIn, 'y+ girilirse ilk katman hesaplanır; ilk katman girilirse y+ hesaplanır (iki yönlü).'),
      row('…ya da ilk katman Δy₁', t1In, 'Biliniyorsa doğrudan ilk hücre kalınlığını girin; diğer her şey buna göre hesaplanır.', { unit: 'm' })),
    wuOut,
    h('div.form-heading', '2 · Katman yığını'),
    h('div.form', row('Hesap modu', modeSel), row('Yüzey seviyesi', lvlBox)),
    modeRows, stackOut, chart, warn);

  // apply to snappy
  if (o.snappy !== undefined) {
    const sn = o.snappy;
    const layers = getIn(sn || {}, ['addLayersControls', 'layers'], {}) || {};
    const rsurf = Object.keys(getIn(sn || {}, ['castellatedMeshControls', 'refinementSurfaces'], {}) || {});
    const cands = [...new Set([...Object.keys(layers), ...rsurf.filter((n) => !Object.keys(layers).some((k) => k.includes(n))).map((n) => `"${n}.*"`)])];
    st.patches = new Set(Object.keys(layers).length ? Object.keys(layers) : cands);
    const pbox = h('div.btn-row');
    for (const p of cands) {
      const b = h('button.btn.sm', { type: 'button', class: st.patches.has(p) ? 'primary' : '' }, unq(p));
      b.addEventListener('click', () => { if (st.patches.has(p)) st.patches.delete(p); else st.patches.add(p); b.classList.toggle('primary'); });
      pbox.appendChild(b);
    }
    root.append(h('div.form-heading', '3 · snappyHexMeshDict\'e uygula'),
      h('div.form',
        row('Boyut modu', select([['abs', 'Mutlak (relativeSizes false) — y+ için önerilen'], ['rel', 'Göreli (relativeSizes true, ÷Δs)']], 'abs', (v) => { st.abs = v === 'abs'; })),
        row('Katman eklenecek yamalar', pbox)),
      h('div.btn-row.end', btn('Uygula', async () => {
        if (!last) return;
        const { t1, r, N, T, ds } = last;
        if (!st.abs && !ds) { toast('Göreli mod için yüzey hücre boyutu Δs gerekli', 'warn'); return; }
        const k = st.abs ? 1 : 1 / ds;
        const base = ['addLayersControls'];
        const ops = [
          { op: 'set', path: ['addLayers'], value: 'true' },
          { op: 'set', path: [...base, 'relativeSizes'], value: st.abs ? 'false' : 'true' },
          { op: 'set', path: [...base, 'firstLayerThickness'], value: fmt(t1 * k, 4) },
          { op: 'set', path: [...base, 'expansionRatio'], value: fmt(r, 4) },
          { op: 'set', path: [...base, 'minThickness'], value: fmt(0.1 * T * k, 3) },
        ];
        for (const key of ['finalLayerThickness', 'thickness', 'thicknessModel']) {
          if (getIn(sn || {}, [...base, key]) !== undefined) ops.push({ op: 'delete', path: [...base, key] });
        }
        for (const p of st.patches) {
          ops.push({ op: 'set', path: [...base, 'layers', p, 'nSurfaceLayers'], value: String(N) });
          for (const key of ['firstLayerThickness', 'finalLayerThickness', 'thickness', 'expansionRatio']) {
            if (getIn(layers, [p, key]) !== undefined) ops.push({ op: 'delete', path: [...base, 'layers', p, key] });
          }
        }
        await dictOps('system/snappyHexMeshDict', ops);
        toast(`Katmanlar: ${N} × ilk ${fmt(t1, 3)} m, r=${fmt(r, 3)} → snappyHexMeshDict`, 'ok', 6000);
        o.onApplied && o.onApplied(last);
      }, { primary: true, small: true, icon: 'check' })));
  }
  drawModeRows();
  fillContext().catch(() => recalc());
  root.setFirstLayer = (t1) => { st.t1 = t1; st.lock = 't1'; t1In.value = fmt(t1, 4); recalc(); };
  root.getResult = () => last;
  return root;
}

function kv(k, v) { return h('div.bl-kv', h('span', k), h('span', v)); }

// ---------------------------------------------------------------------------
// wall analysis: current first cells, estimated / measured y+
// ---------------------------------------------------------------------------
export function wallAnalysis(o = {}) {
  const root = h('div.stack');
  const st = { target: 1 };
  const out = h('div');
  const tIn = input('1', (v) => { st.target = Number(v) || 1; draw(); }, { cls: 'num', live: 250 });
  let data = null;
  async function load() {
    clear(out);
    out.appendChild(h('div.muted', 'Hesaplanıyor…'));
    try { data = await api.get('walls', { case: S.case }); } catch (err) { clear(out); out.appendChild(h('div.error-box', err.message)); return; }
    draw();
  }
  function draw() {
    clear(out);
    if (!data) return;
    if (!data.stats.length) { out.appendChild(h('div.muted', 'Mesh\'te "wall" tipli yama yok.')); return; }
    const est = Object.fromEntries((data.estimate || []).map((x) => [x.patch, x]));
    const meas = data.measured || {};
    const t = h('table.tbl', h('tr', h('th', 'Duvar'), h('th', 'Δy₁ ort.'), h('th', 'Δy₁ min–maks'), h('th', 'y+ tahmini'), h('th', 'y+ ölçülen (min/ort/maks)'), h('th', `Δy₁ (y+=${st.target})`), h('th', '')));
    for (const s of data.stats) {
      const m = meas[s.patch];
      const ypl = m ? m.avg : (est[s.patch] || {}).yPlusMean;
      const need = ypl ? s.hMean * st.target / ypl : null;
      t.appendChild(h('tr',
        h('td.mono', s.patch),
        h('td.num', fmt(s.hMean, 3)),
        h('td.num', `${fmt(s.hMin, 2)} – ${fmt(s.hMax, 2)}`),
        h('td.num', est[s.patch] ? fmt(est[s.patch].yPlusMean, 3) : '—'),
        h("td.num", m ? `${fmt(m.min, 2)} / ${fmt(m.avg, 3)} / ${fmt(m.max, 3)}` : "—"),
        h('td.num', need ? h('b', fmt(need, 3)) : '—'),
        h('td', need && o.onPick ? btn('Tasarımcıya al', () => o.onPick(need), { small: true, ghost: true }) : null)));
    }
    out.appendChild(t);
    const notes = [];
    notes.push(`Tahmin: U=${fmt(data.U, 3)} m/s, ν=${fmt(data.nu, 3)} m²/s, ${data.flow === 'internal' ? 'iç akış' : 'dış akış'} düz levha korelasyonu (duvar boyu ile Re).`);
    if (data.measuredPath) notes.push(`Ölçülen: ${data.measuredPath}${data.measuredStale ? ' — ESKİ (mesh bu ölçümden sonra değişti)' : ''}`);
    out.appendChild(h('div.faint', notes.join(' · ')));
    if (data.measuredStale) out.appendChild(h('div.warn-box', 'Ölçülen y+ eski mesh\'e ait; yeni mesh ile çözüp tekrar ölçün.'));
  }
  root.append(
    h('div.btn-row',
      btn('Analiz et', load, { small: true, icon: 'refresh' }),
      btn('y+ ölç (son zaman)', async () => {
        const app = S.summary.application;
        if (!app) { toast('controlDict application yok', 'warn'); return; }
        const j = await runSteps([{ app, args: ['-postProcess', '-func', 'yPlus', '-latestTime'] }], `${app} -postProcess yPlus`);
        const r = await waitJob(j.id);
        if (r.status !== 'done') { toast('y+ hesaplanamadı — Teşhis paneline bakın', 'error'); return; }
        await refreshSummary().catch(() => {});
        await load();
        await loadBoundary({ field: 'yPlus', time: 'latest' }).catch(() => {});
        // show only wall patches so the y+ distribution is not hidden behind the domain boundaries
        for (const [name, pi] of scene.patchInfo) scene.v.setVisible('patch:' + name, pi.type === 'wall');
        refreshTree();
        scene.v.fitView();
        toast('y+ hesaplandı; yalnızca duvarlar y+ ile renklendirildi (diğer yamalar sahne ağacından açılabilir)', 'ok', 6000);
      }, { small: true, icon: 'play', primary: true, title: 'Çözücüyü -postProcess -func yPlus ile son zamanda çalıştırır' }),
      h('span.muted', 'hedef y+'), tIn),
    out);
  if (o.auto !== false) load();
  return root;
}

// ---------------------------------------------------------------------------
// post-meshing report: cell count + estimated y+ per wall (also printed to the job log by the server)
// ---------------------------------------------------------------------------
function yplusTone(w) {
  return ['ok', 'warn', 'error'].includes(w.tone) ? w.tone : 'info';
}

/** Compact card: cells, per-wall Δy₁ and estimated (and measured, if fresh) y+. */
export function meshReportCard(rep, o = {}) {
  const root = h('div.stack.yplus-card');
  if (!rep || !rep.exists) { root.appendChild(h('div.muted', 'Mesh yok.')); return root; }
  root.appendChild(h('div.hstack',
    h('b', `${rep.nCells.toLocaleString(mfLocale())} hücre`), h('span.muted', `· ${rep.nPatches} yama`),
    rep.model ? h('span.muted', `· ${rep.model}`) : rep.simulationType === 'laminar' ? h('span.muted', '· laminer') : null));
  if (!rep.walls.length) {
    root.appendChild(h('div.muted', 'Mesh\'te "wall" tipli yama yok — y+ yalnızca duvarlarda tanımlıdır.'));
    return root;
  }
  const meas = rep.measured || {};
  const t = h('table.tbl', h('tr', h('th', 'Duvar'), h('th', 'Δy₁ ort.'), h('th', 'y+ ort. (min–maks)'), h('th', 'Değerlendirme')));
  for (const w of rep.walls) {
    const m = meas[w.patch];
    const tone = yplusTone(w);
    t.appendChild(h('tr',
      h('td.mono', w.patch, w.flow ? h('div.faint', w.flow === 'internal' ? 'kanal duvarı' : 'gövde') : null),
      h('td.num', fmt(w.hMean, 3) + ' m'),
      h('td.num', w.yPlusMean != null
        ? h('span', h('b', fmt(w.yPlusMean, 3)), ` (${fmt(w.yPlusMin, 2)}–${fmt(w.yPlusMax, 3)})`, m ? h('div.faint', `ölçülen ${fmt(m.avg, 3)} (${fmt(m.min, 2)}–${fmt(m.max, 3)})`) : null)
        : '—'),
      h('td', w.verdict ? h('span.badge', { class: tone, title: w.nut ? `nut: ${w.nut}` : '' }, w.verdict) : h('span.faint', 'U bilinmiyor'),
        w.h1 ? h('div.faint', `hedef Δy₁: y+≈1 → ${fmt(w.h1, 2)} m · y+≈30 → ${fmt(w.h30, 2)} m`) : null)));
  }
  root.appendChild(t);
  if (rep.U) {
    root.appendChild(h('div.faint',
      `Tahmin: U = ${fmt(rep.U, 4)} m/s${rep.Usource ? ` (${rep.Usource})` : ''}, ν = ${fmt(rep.nu, 3)} m²/s; gövdeler için düz levha, alanı boydan boya geçen duvarlar için kanal korelasyonu. Gerçek y+ çözümden sonra Kalite sekmesinde ölçülür.`));
  } else {
    root.appendChild(h('div.warn-box', 'y+ tahmini için referans hız gerekli: 0/U içinde henüz giriş hızı yok. Aşağıya akış hızını girin (sınır koşulları tanımlanınca oradaki değer kullanılır).'));
  }
  if (o.onU) {
    const uIn = input(rep.U && rep.Usource === 'kullanıcı girişi' ? String(+(+rep.U).toPrecision(6)) : '', (v) => {
      const x = Number(String(v).replace(',', '.'));
      if (x > 0) o.onU(x); else toast('Pozitif bir hız girin (m/s)', 'warn');
    }, { cls: 'num', placeholder: rep.U ? fmt(rep.U, 4) : 'örn. 10' });
    root.appendChild(row('Referans hız U (y+ tahmini için)', uIn, 'Giriş sınır koşulunda uniform hız varsa o kullanılır; yoksa buraya girdiğiniz değer vakaya kaydedilir ve mesh sonrası raporda da kullanılır.', { unit: 'm/s' }));
  }
  return root;
}

/** Fetch the report and show it as a toast after a meshing job. */
export async function announceMeshReport() {
  let rep;
  try { rep = await api.get('meshreport', { case: S.case }); } catch { return null; }
  if (!rep || !rep.exists) return null;
  const walls = rep.walls || [];
  const parts = [h('b', `Mesh hazır: ${rep.nCells.toLocaleString(mfLocale())} hücre`)];
  if (!walls.length) parts.push(h('div', 'Duvar yaması yok (y+ hesaplanmadı).'));
  else if (!rep.U) parts.push(h('div', 'y+: giriş hızı bilinmiyor — Mesh panelinde U girerek hesaplayın. Δy₁ ort: ',
    walls.map((w) => `${w.patch} ${fmt(w.hMean, 3)} m`).join(', ')));
  else {
    for (const w of walls.slice(0, 6)) {
      parts.push(h('div', h('span.mono', w.patch), ': y+ ≈ ', h('b', fmt(w.yPlusMean, 3)),
        ` (${fmt(w.yPlusMin, 2)}–${fmt(w.yPlusMax, 3)}) — ${w.verdict}`));
    }
    if (walls.length > 6) parts.push(h('div.faint', `… ve ${walls.length - 6} duvar daha (Mesh → Kalite)`));
  }
  const bad = walls.some((w) => yplusTone(w) === 'error');
  toast(h('div', parts), bad ? 'warn' : 'info', 16000);
  return rep;
}

// ---------------------------------------------------------------------------
// blockMesh grading calculator (wall-normal clustering)
// ---------------------------------------------------------------------------
/**
 * @param {object} o { getBox: () => ({mn,mx,cells}), onApply: (grading[3], cells[3]) }
 */
export function gradingCalc(o) {
  const axes = ['x', 'y', 'z'];
  const st = { mode: { x: 'none', y: 'none', z: 'none' }, d1: { x: '', y: '', z: '' }, rmax: 1.2 };
  const out = h('div');
  const rows = h('div.form');
  const res = { grading: [1, 1, 1], cells: null };
  const draw = () => {
    clear(rows);
    for (const a of axes) {
      rows.appendChild(row(`${a} yönü`, h('span.hstack.grow',
        select([['none', 'düzgün'], ['min', `duvar: ${a} min`], ['max', `duvar: ${a} maks`], ['both', 'iki duvar (simetrik)']], st.mode[a], (v) => { st.mode[a] = v; calc(); }),
        input(st.d1[a], (v) => { st.d1[a] = v; calc(); }, { cls: 'num', placeholder: 'ilk hücre Δ₁ [m]', live: 250 }))));
    }
  };
  function calc() {
    clear(out);
    const b = o.getBox();
    const L = b.mx.map((x, i) => x - b.mn[i]);
    const cells = b.cells.slice();
    const lines = [];
    res.grading = [1, 1, 1];
    axes.forEach((a, i) => {
      const m = st.mode[a];
      const d1 = Number(st.d1[a]);
      if (m === 'none' || !(d1 > 0)) return;
      let N = cells[i];
      if (m === 'both') {
        const half = Math.max(1, Math.round(N / 2));
        const g = gradingFor(L[i] / 2, half, d1);
        if (g.r > st.rmax) {
          const n2 = solveCount(d1, st.rmax, L[i] / 2);
          lines.push([a, `r=${fmt(g.r, 3)} > ${st.rmax}: ${a} hücre sayısı ${2 * n2} önerilir`, 'warn']);
        }
        res.grading[i] = `((0.5 0.5 ${fmt(g.grading, 5)}) (0.5 0.5 ${fmt(1 / g.grading, 5)}))`;
        lines.push([a, `${2 * half} hücre, merkezde ${fmt(g.last, 3)} m, hücre oranı r=${fmt(g.r, 4)} → ${res.grading[i]}`]);
        cells[i] = 2 * half;
      } else {
        const g = gradingFor(L[i], N, d1);
        if (g.r > st.rmax) {
          const n2 = solveCount(d1, st.rmax, L[i]);
          lines.push([a, `r=${fmt(g.r, 3)} > ${st.rmax}: ${a} yönünde ${n2} hücre önerilir`, 'warn']);
        }
        res.grading[i] = m === 'min' ? g.grading : 1 / g.grading;
        lines.push([a, `son hücre ${fmt(g.last, 3)} m, hücre oranı r=${fmt(g.r, 4)} → simpleGrading ${fmt(res.grading[i], 5)}`]);
      }
    });
    res.cells = cells;
    for (const [a, t, k] of lines) out.appendChild(h(k === 'warn' ? 'div.warn-box' : 'div.mono.muted', `${a}: ${t}`));
    if (!lines.length) out.appendChild(h('div.muted', 'Duvar yönü ve ilk hücre kalınlığı girin. İlk hücre için y+ tasarımcısını kullanabilirsiniz (Δy₁).'));
  }
  draw();
  calc();
  const sec = h('div.stack', rows, out,
    h('div.btn-row.end', btn('Kademelendirmeyi uygula', () => { calc(); o.onApply(res.grading, res.cells); }, { small: true, primary: true, icon: 'check' })));
  sec.refresh = calc;
  sec.setFirst = (d1) => { for (const a of axes) if (st.mode[a] !== 'none') st.d1[a] = String(+d1.toPrecision(4)); draw(); calc(); };
  return sec;
}

export function blSection(title, kids, open = true) {
  return section(title, { open }, kids);
}

void icon;
