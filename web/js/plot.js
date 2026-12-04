/*
 * myFoam — plot.js
 * Fast, dependency-free 2D line chart (Canvas2D, devicePixelRatio aware) for live solver
 * residuals, force coefficients, probes and line samples.
 *
 *   import { Plot } from './plot.js';
 *   const p = new Plot(el, { title: 'Residuals', xLabel: 'Iteration', yLabel: 'Initial residual', logY: true });
 *   p.append('Ux', [1, 2, 3], [1, 0.3, 0.1]);
 *
 * Styling lives in web/css/plot.css (class prefix "plt-"). All colours and fonts are read from the
 * theme.css custom properties at draw time, so a theme switch takes effect on the next redraw
 * (the plot also redraws by itself when <html data-theme> changes).
 */

const PALETTE_N = 10;
// Fallbacks are only used when plot.css (which defines --plt-c0..9 for both themes) is not loaded.
const PALETTE_FALLBACK = ['#4c9eff', '#ff9f43', '#3ecf72', '#ff6b6b', '#b392f0',
  '#d4b26a', '#f78fc8', '#a0a8b4', '#c3d84a', '#3ccfd8'];
const paletteColor = (i) => `var(--plt-c${i % PALETTE_N}, ${PALETTE_FALLBACK[i % PALETTE_N]})`;

/* ------------------------------------------------------------------------------------------------
 * helpers
 * ---------------------------------------------------------------------------------------------- */

function lowerBound(a, n, v) {
  let lo = 0, hi = n;
  while (lo < hi) { const m = (lo + hi) >>> 1; if (a[m] < v) lo = m + 1; else hi = m; }
  return lo;
}
function upperBound(a, n, v) {
  let lo = 0, hi = n;
  while (lo < hi) { const m = (lo + hi) >>> 1; if (a[m] <= v) lo = m + 1; else hi = m; }
  return lo;
}
const clamp = (v, a, b) => (v < a ? a : v > b ? b : v);
const ESC = { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' };
const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ESC[c]);
const pxNum = (v, fb) => { const n = parseFloat(v); return Number.isFinite(n) && n > 4 ? n : fb; };

function niceStep(raw) {
  if (!(raw > 0) || !Number.isFinite(raw)) return 1;
  const p = Math.pow(10, Math.floor(Math.log10(raw)));
  const f = raw / p;
  return (f <= 1 ? 1 : f <= 2 ? 2 : f <= 2.5 ? 2.5 : f <= 5 ? 5 : 10) * p;
}

/** Nice linear ticks: major values, minor values (between majors) and the major step. */
function linearTicks(lo, hi, maxCount) {
  const step = niceStep((hi - lo) / Math.max(1, maxCount));
  const major = [];
  const k0 = Math.ceil(lo / step - 1e-9), k1 = Math.floor(hi / step + 1e-9);
  for (let k = k0; k <= k1 && major.length < 500; k++) {
    const v = k * step;
    major.push(Math.abs(v) < step * 1e-9 ? 0 : v);
  }
  const mant = step / Math.pow(10, Math.floor(Math.log10(step) + 1e-9));
  const sub = Math.abs(mant - 2) < 1e-6 ? 4 : 5;
  const mstep = step / sub;
  const minor = [];
  const m0 = Math.ceil(lo / mstep - 1e-9), m1 = Math.floor(hi / mstep + 1e-9);
  if (m1 - m0 < 3000) for (let k = m0; k <= m1; k++) if (k % sub !== 0) minor.push(k * mstep);
  return { step, major, minor };
}

function decimalsFor(step) {
  for (let d = 0; d <= 12; d++) {
    const v = step * Math.pow(10, d);
    if (Math.abs(v - Math.round(v)) <= 1e-6 * Math.max(1, Math.abs(v))) return d;
  }
  return 12;
}

/** Compact exponential: 1e-5, 2.5e-6, 1.25e6 */
function fmtExp(v, digits) {
  if (v === 0) return '0';
  const s = v.toExponential(clamp(digits, 0, 12));
  let [m, e] = s.split('e');
  if (m.includes('.')) m = m.replace(/0+$/, '').replace(/\.$/, '');
  return `${m}e${parseInt(e, 10)}`;
}

/** Formatter for linear tick labels given the visible range and the tick step (0.25, 1500, 1e-5 ...). */
function makeTickFormatter(lo, hi, step) {
  const maxAbs = Math.max(Math.abs(lo), Math.abs(hi));
  if (maxAbs >= 1e6 || (maxAbs > 0 && maxAbs < 1e-3)) {
    const E = Math.floor(Math.log10(maxAbs));
    const digits = decimalsFor(step / Math.pow(10, E));
    return (v) => fmtExp(v, digits);
  }
  const d = decimalsFor(step);
  return (v) => { const s = v.toFixed(d); return /^-0(\.0*)?$/.test(s) ? s.slice(1) : s; };
}

function fmtDecade(d, useExp) {
  if (useExp) return d === 0 ? '1' : `1e${d}`;
  return d >= 0 ? String(Math.pow(10, d)) : Math.pow(10, d).toFixed(-d);
}

/** Log-axis ticks in log10 space: decades (thinned when crowded) + 2..9 minor ticks. */
function logTicks(lo, hi, pxLen, minSpacing) {
  const span = hi - lo;
  if (span < 1) {
    // less than one decade visible: nice linear values placed on the log axis
    const vlo = Math.pow(10, lo), vhi = Math.pow(10, hi);
    const t = linearTicks(vlo, vhi, Math.max(2, Math.floor(pxLen / (minSpacing * 1.6))));
    const f = makeTickFormatter(vlo, vhi, t.step);
    return {
      major: t.major.filter((v) => v > 0).map((v) => ({ pos: Math.log10(v), label: f(v) })),
      minor: t.minor.filter((v) => v > 0).map((v) => Math.log10(v)),
    };
  }
  const pxPerDec = pxLen / span;
  const every = Math.max(1, Math.ceil(minSpacing / pxPerDec));
  const dMin = Math.ceil(lo - 1e-9), dMax = Math.floor(hi + 1e-9);
  const useExp = dMin < -3 || dMax > 4;
  const major = [], minor = [];
  for (let d = dMin; d <= dMax; d++) {
    if (((d % every) + every) % every === 0) major.push({ pos: d, label: fmtDecade(d, useExp) });
    else minor.push(d);
  }
  if (every === 1 && pxPerDec >= 22) {
    // few decades on a tall axis: also label 2x and 5x (drawn with the minor grid style)
    const labelSub = pxPerDec >= 4 * minSpacing;
    for (let d = Math.floor(lo); d <= Math.ceil(hi); d++) {
      for (let m = 2; m <= 9; m++) {
        const p = d + Math.log10(m);
        if (!(p > lo && p < hi)) continue;
        if (labelSub && (m === 2 || m === 5)) {
          const label = useExp ? `${m}e${d}` : String(Number((m * Math.pow(10, d)).toPrecision(3)));
          major.push({ pos: p, label, sub: true });
        } else {
          minor.push(p);
        }
      }
    }
  }
  return { major, minor };
}

/** Tooltip / readout value formatting. */
function fmtValue(v) {
  if (!Number.isFinite(v)) return String(v);
  if (v === 0) return '0';
  const a = Math.abs(v);
  if (a >= 1e5 || a < 1e-3) return fmtExp(v, 4);
  return String(parseFloat(v.toPrecision(6)));
}

function readTheme(cs) {
  const g = (n, fb) => cs.getPropertyValue(n).trim() || fb;
  return {
    text: g('--text', '#d6dce5'),
    dim: g('--text-dim', '#8a94a4'),
    faint: g('--text-faint', '#5d6675'),
    border: g('--border', '#2a313c'),
    borderStrong: g('--border-strong', '#3a4352'),
    accent: g('--accent', '#3b9eff'),
    danger: g('--danger', '#f2554b'),
    panel: g('--panel', '#191e26'),
    font: g('--font', 'system-ui, sans-serif'),
    fs: pxNum(g('--fs', '13px'), 13),
    fsSm: pxNum(g('--fs-sm', '12px'), 12),
    fsXs: pxNum(g('--fs-xs', '11px'), 11),
    bg: cs.backgroundColor,
  };
}

const VAR_RE = /^var\(\s*(--[\w-]+)\s*(?:,\s*(.+))?\)$/;
/** Resolve "var(--x, fallback)" (possibly nested) to a concrete colour for Canvas2D. */
function resolveColor(c, cs, depth = 0) {
  if (!c) return '#888888';
  const s = String(c).trim();
  const m = VAR_RE.exec(s);
  if (!m || depth > 4) return s;
  const v = cs.getPropertyValue(m[1]).trim();
  if (v) return resolveColor(v, cs, depth + 1);
  return m[2] ? resolveColor(m[2], cs, depth + 1) : '#888888';
}

function nearestIndex(s, xv) {
  const X = s.x, n = s.n;
  if (!n) return -1;
  if (s.mono) {
    const i = lowerBound(X, n, xv);
    if (i <= 0) return 0;
    if (i >= n) return n - 1;
    return xv - X[i - 1] <= X[i] - xv ? i - 1 : i;
  }
  let best = -1, bd = Infinity;
  for (let i = 0; i < n; i++) { const d = Math.abs(X[i] - xv); if (d < bd) { bd = d; best = i; } }
  return best;
}

function csvCell(s) {
  s = String(s);
  return /[",\n\r]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
}

function downloadBlob(blob, filename) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url; a.download = filename; a.style.display = 'none';
  document.body.appendChild(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 4000);
}

/* ------------------------------------------------------------------------------------------------
 * Plot
 * ---------------------------------------------------------------------------------------------- */

// interface language (web/js/i18n.js sets globalThis.mfT); plots stay usable without it
const tt = (s) => (globalThis.mfT ? globalThis.mfT(s) : s);

export class Plot {
  /**
   * @param {HTMLElement} container
   * @param {{title?:string, xLabel?:string, yLabel?:string, logY?:boolean, legend?:boolean,
   *          height?:number|string, xIsTime?:boolean}} [options]
   */
  constructor(container, options = {}) {
    this._onLang = () => this._requestDraw();
    window.addEventListener('myfoam:lang', this._onLang);
    if (!container) throw new TypeError('Plot: container element is required');
    const o = options || {};
    this.container = container;
    this._title = o.title ?? '';
    this._xLabel = o.xLabel ?? '';
    this._yLabel = o.yLabel ?? '';
    this._logY = !!o.logY;
    this._legendOn = o.legend !== false;
    this._xIsTime = !!o.xIsTime;

    this._series = [];
    this._byName = new Map();
    this._colorIdx = 0;
    this._view = { x0: null, x1: null, y0: null, y1: null };
    this._annotations = [];
    this._listeners = new Map();
    this._raf = 0;
    this._ovRaf = 0;
    this._T = null;
    this._theme = null;
    this._hover = null;
    this._drag = null;
    this._hoverActive = false;
    this._legendDirty = true;
    this._disposed = false;
    /** Duration of the last full redraw in ms (diagnostics). */
    this.lastDrawMs = 0;

    this._build(o.height);
    this._bind();
    this._requestDraw();
  }

  /* ---------------------------------------------------------------- DOM */

  _build(height) {
    const root = document.createElement('div');
    root.className = 'plt-root';
    if (height != null && height !== '') {
      root.style.height = typeof height === 'number' ? `${height}px` : String(height);
      root.classList.add('plt-fixed-h');
    }
    root.innerHTML = `
      <div class="plt-stage">
        <canvas class="plt-canvas" role="img"></canvas>
        <canvas class="plt-overlay" aria-hidden="true"></canvas>
        <div class="plt-toolbar" role="toolbar" aria-label="Plot tools">
          <button type="button" class="plt-btn" data-act="log" title="Toggle logarithmic / linear y-axis">log</button>
          <button type="button" class="plt-btn" data-act="reset" title="Reset zoom (double-click)">reset</button>
          <button type="button" class="plt-btn" data-act="png" title="Save as PNG">PNG</button>
          <button type="button" class="plt-btn" data-act="csv" title="Export visible series as CSV">CSV</button>
        </div>
        <div class="plt-tooltip" hidden></div>
      </div>
      <div class="plt-legend" hidden></div>`;
    this.container.appendChild(root);
    this.root = root;
    this._stage = root.querySelector('.plt-stage');
    this._canvas = root.querySelector('.plt-canvas');
    this._ctx = this._canvas.getContext('2d');
    this._overlay = root.querySelector('.plt-overlay');
    this._octx = this._overlay.getContext('2d');
    this._toolbar = root.querySelector('.plt-toolbar');
    this._tooltip = root.querySelector('.plt-tooltip');
    this._legend = root.querySelector('.plt-legend');
    this._btnLog = root.querySelector('[data-act="log"]');
    this._syncToolbar();
    this._syncAria();
  }

  _bind() {
    const ov = this._overlay;
    const h = this._h = {
      down: (e) => this._onDown(e),
      move: (e) => this._onMove(e),
      up: (e) => this._onUp(e),
      leave: () => { if (!this._drag) { this._hover = null; this._requestOverlay(); } },
      wheel: (e) => this._onWheel(e),
      dbl: (e) => { const p = this._localPos(e); if (this._T && (this._inPlot(p) || p.x < this._T.L || p.y > this._T.T + this._T.H)) this.resetZoom(); },
      ctx: (e) => e.preventDefault(),
      tool: (e) => this._onToolbar(e),
      legend: (e) => this._onLegend(e),
      winResize: () => this._requestDraw(),
    };
    ov.addEventListener('pointerdown', h.down);
    ov.addEventListener('pointermove', h.move);
    ov.addEventListener('pointerup', h.up);
    ov.addEventListener('pointercancel', h.up);
    ov.addEventListener('pointerleave', h.leave);
    ov.addEventListener('wheel', h.wheel, { passive: false });
    ov.addEventListener('dblclick', h.dbl);
    ov.addEventListener('contextmenu', h.ctx);
    this._toolbar.addEventListener('click', h.tool);
    this._legend.addEventListener('click', h.legend);
    window.addEventListener('resize', h.winResize);
    this._ro = new ResizeObserver(() => this._requestDraw());
    this._ro.observe(this._stage);
    // Theme switches (data-theme on <html>) => redraw with freshly read CSS variables.
    this._mo = new MutationObserver(() => this._requestDraw());
    this._mo.observe(document.documentElement, { attributes: true, attributeFilter: ['data-theme', 'class'] });
  }

  _syncToolbar() {
    this._btnLog.classList.toggle('plt-active', this._logY);
    this._btnLog.setAttribute('aria-pressed', String(this._logY));
  }

  _syncAria() {
    this._canvas.setAttribute('aria-label', this._title || 'Line chart');
  }

  /* ---------------------------------------------------------------- public API */

  /** Replace all series. Items: { name, x, y, color?, dash?, visible = true, width = 1.5 }. */
  setSeries(list) {
    const prevVis = new Map(this._series.map((s) => [s.name, s.visible]));
    this._series = [];
    this._byName.clear();
    this._colorIdx = 0;
    (list || []).forEach((item, i) => {
      if (!item) return;
      const s = this._makeSeries(this._uniqueName(item.name ?? `series ${i + 1}`), item);
      if (item.visible === undefined && prevVis.has(s.name)) s.visible = prevVis.get(s.name);
      const n = Math.min(item.x?.length ?? 0, item.y?.length ?? 0);
      if (n) this._push(s, item.x, item.y, n);
      this._series.push(s);
      this._byName.set(s.name, s);
    });
    this._legendDirty = true;
    this._requestDraw();
  }

  /**
   * Efficient live append (amortised Float64Array growth). Creates the series if missing.
   * xs/ys may be numbers or array-likes. Optional style {color, dash, width, visible} applies on creation.
   */
  append(name, xs, ys, style) {
    const key = String(name);
    let s = this._byName.get(key);
    if (!s) {
      s = this._makeSeries(key, style || {});
      this._series.push(s);
      this._byName.set(key, s);
      this._legendDirty = true;
    }
    if (typeof xs === 'number' || typeof ys === 'number') {
      this._push(s, [Number(xs)], [Number(ys)], 1);
    } else if (xs && ys) {
      const n = Math.min(xs.length, ys.length);
      if (n) this._push(s, xs, ys, n);
    }
    this._requestDraw();
  }

  /** Remove all series and annotations and reset zoom. */
  clear() {
    this._series = [];
    this._byName.clear();
    this._colorIdx = 0;
    this._annotations = [];
    this._view = { x0: null, x1: null, y0: null, y1: null };
    this._legendDirty = true;
    this._requestDraw();
  }

  removeSeries(name) {
    const s = this._byName.get(String(name));
    if (!s) return;
    this._byName.delete(s.name);
    this._series = this._series.filter((t) => t !== s);
    this._legendDirty = true;
    this._requestDraw();
  }

  setSeriesVisible(name, visible) {
    const s = this._byName.get(String(name));
    if (!s || s.visible === !!visible) return;
    s.visible = !!visible;
    this._legendDirty = true;
    this._requestDraw();
  }

  getSeriesNames() { return this._series.map((s) => s.name); }

  setLogY(b) {
    b = !!b;
    if (b === this._logY) return;
    this._logY = b;
    this._view.y0 = this._view.y1 = null;
    this._syncToolbar();
    this._requestDraw();
    this._emit('zoom', this.getView());
  }

  setTitle(t) { this._title = t ?? ''; this._syncAria(); this._requestDraw(); }

  setLabels(x, y) {
    if (x !== undefined) this._xLabel = x ?? '';
    if (y !== undefined) this._yLabel = y ?? '';
    this._requestDraw();
  }

  resetZoom() {
    this._view = { x0: null, x1: null, y0: null, y1: null };
    this._requestDraw();
    this._emit('zoom', this.getView());
  }

  /** setXRange(min, max); null/undefined for a bound means auto. setXRange(null) => full auto. */
  setXRange(min, max) {
    this._view.x0 = Number.isFinite(min) ? min : null;
    this._view.x1 = Number.isFinite(max) ? max : null;
    this._requestDraw();
  }

  /** setYRange(min, max) in data units; null/undefined for a bound means auto. */
  setYRange(min, max) {
    this._view.y0 = Number.isFinite(min) ? min : null;
    this._view.y1 = Number.isFinite(max) ? max : null;
    this._requestDraw();
  }

  /** Current visible ranges (data units) as of the last draw, plus whether each axis is auto. */
  getView() {
    const T = this._T;
    const v = this._view;
    return {
      x0: T ? T.x0 : null, x1: T ? T.x1 : null,
      y0: T ? (T.log ? 10 ** T.ly0 : T.ly0) : null, y1: T ? (T.log ? 10 ** T.ly1 : T.ly1) : null,
      xAuto: v.x0 == null && v.x1 == null, yAuto: v.y0 == null && v.y1 == null,
    };
  }

  /** Vertical annotation line (e.g. "diverged here"). Colour may be a CSS colour or var(--x). */
  addVLine(x, label = '', color = 'var(--danger)') {
    if (!Number.isFinite(+x)) return;
    this._annotations.push({ x: +x, label: label == null ? '' : String(label), color: color || 'var(--danger)' });
    this._requestDraw();
  }

  /** Horizontal annotation line (e.g. a residualControl target); y in data units. */
  addHLine(y, label = '', color = 'var(--warn)') {
    if (!Number.isFinite(+y) || +y <= 0 && this._logY) return;
    this._annotations.push({ y: +y, label: label == null ? '' : String(label), color: color || 'var(--warn)' });
    this._requestDraw();
  }

  clearAnnotations() {
    this._annotations = [];
    this._requestDraw();
  }

  /** PNG of the current view (incl. title, axes and legend). opts.theme ('light' | 'dark') draws it in that theme
   *  whatever the UI uses (reports are printed on white); the switch happens synchronously, so nothing flickers. */
  toPNG(opts = {}) {
    const html = document.documentElement;
    const prev = html.getAttribute('data-theme');
    const force = opts.theme && opts.theme !== (prev || 'dark');
    if (force) html.setAttribute('data-theme', opts.theme);
    try {
      return this._toPNG();
    } finally {
      if (force) {
        if (prev == null) html.removeAttribute('data-theme'); else html.setAttribute('data-theme', prev);
        this._requestDraw();
      }
    }
  }

  _toPNG() {
    if (this._raf) { cancelAnimationFrame(this._raf); this._raf = 0; }
    this._draw();
    const src = this._canvas;
    const cssW = Math.max(1, this._stage.clientWidth);
    const dpr = src.width / cssW || 1;
    const cs = getComputedStyle(this.root);
    const th = readTheme(cs);
    let bg = cs.backgroundColor;
    if (!bg || bg === 'transparent' || /rgba\([^)]*,\s*0\)$/.test(bg)) bg = th.panel;

    const items = this._legendOn ? this._series.filter((s) => s.visible && s.n > 0) : [];
    const W0 = src.width / dpr;
    const mctx = document.createElement('canvas').getContext('2d');
    const legFont = `${th.fsSm}px ${th.font}`;
    mctx.font = legFont;
    const rowH = th.fsSm + 10;
    const rows = [];
    let row = [], rowW = 0;
    for (const s of items) {
      const w = 20 + mctx.measureText(tt(s.name)).width + 16;
      if (row.length && rowW + w > W0 - 16) { rows.push({ row, rowW }); row = []; rowW = 0; }
      row.push({ s, w }); rowW += w;
    }
    if (row.length) rows.push({ row, rowW });
    const legH = rows.length ? rows.length * rowH + 8 : 0;

    const c = document.createElement('canvas');
    c.width = src.width;
    c.height = src.height + Math.round(legH * dpr);
    const ctx = c.getContext('2d');
    ctx.fillStyle = bg;
    ctx.fillRect(0, 0, c.width, c.height);
    if (src.width && src.height) ctx.drawImage(src, 0, 0);
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.font = legFont;
    ctx.textBaseline = 'middle';
    ctx.textAlign = 'left';
    let y = src.height / dpr + 4 + rowH / 2;
    for (const r of rows) {
      let x = Math.max(8, (W0 - r.rowW) / 2);
      for (const { s, w } of r.row) {
        ctx.strokeStyle = resolveColor(s.color, cs);
        ctx.lineWidth = 2;
        ctx.setLineDash(s.dash || []);
        ctx.beginPath(); ctx.moveTo(x, y); ctx.lineTo(x + 14, y); ctx.stroke();
        ctx.setLineDash([]);
        ctx.fillStyle = th.dim;
        ctx.fillText(tt(s.name), x + 20, y);
        x += w;
      }
      y += rowH;
    }
    return new Promise((resolve, reject) => {
      c.toBlob((b) => (b ? resolve(b) : reject(new Error('Plot.toPNG: PNG encoding failed'))), 'image/png');
    });
  }

  /** CSV of the visible series on the union of their x values (empty cell where a series has no sample). */
  toCSV() {
    const vis = this._series.filter((s) => s.visible && s.n > 0);
    const xName = this._xLabel || (this._xIsTime ? 'Time' : 'x');
    const head = [xName, ...vis.map((s) => s.name)].map(csvCell).join(',');
    if (!vis.length) return head + '\n';
    let total = 0;
    for (const s of vis) total += s.n;
    const all = new Float64Array(total);
    let k = 0;
    for (const s of vis) { all.set(s.x.subarray(0, s.n), k); k += s.n; }
    all.sort();
    let u = 0;
    for (let i = 0; i < total; i++) {
      const v = all[i];
      if (v !== v) break; // NaNs sort last
      if (u === 0 || v !== all[u - 1]) all[u++] = v;
    }
    const xs = all.subarray(0, u);
    const cols = vis.map((s) => {
      const col = new Array(u);
      for (let i = 0; i < s.n; i++) {
        const xv = s.x[i];
        const idx = lowerBound(xs, u, xv);
        if (idx < u && xs[idx] === xv) col[idx] = s.y[i];
      }
      return col;
    });
    const out = new Array(u + 1);
    out[0] = head;
    for (let r = 0; r < u; r++) {
      let line = String(xs[r]);
      for (let c = 0; c < cols.length; c++) {
        const v = cols[c][r];
        line += v === undefined ? ',' : ',' + String(v);
      }
      out[r + 1] = line;
    }
    return out.join('\n') + '\n';
  }

  /** Events: 'hover' => ({x, points:[{name,x,y,color,index}]} | null), 'zoom' => getView(). Returns an unsubscribe fn. */
  on(evt, fn) {
    if (!this._listeners.has(evt)) this._listeners.set(evt, new Set());
    this._listeners.get(evt).add(fn);
    return () => this.off(evt, fn);
  }

  off(evt, fn) { this._listeners.get(evt)?.delete(fn); }

  /** Force an immediate re-layout/redraw (e.g. after the container was shown). */
  resize() {
    if (this._raf) { cancelAnimationFrame(this._raf); this._raf = 0; }
    this._draw();
  }

  dispose() {
    window.removeEventListener('myfoam:lang', this._onLang);
    if (this._disposed) return;
    this._disposed = true;
    if (this._raf) cancelAnimationFrame(this._raf);
    if (this._ovRaf) cancelAnimationFrame(this._ovRaf);
    this._ro?.disconnect();
    this._mo?.disconnect();
    window.removeEventListener('resize', this._h.winResize);
    this._listeners.clear();
    this.root.remove();
    this._series = [];
    this._byName.clear();
  }

  /* ---------------------------------------------------------------- data internals */

  _uniqueName(name) {
    let n = String(name), k = 2;
    while (this._byName.has(n)) n = `${name} (${k++})`;
    return n;
  }

  _makeSeries(name, style) {
    const idx = this._colorIdx++;
    return {
      name: String(name),
      x: new Float64Array(0), y: new Float64Array(0), n: 0,
      color: style.color || paletteColor(idx),
      dash: Array.isArray(style.dash) && style.dash.length ? style.dash.slice() : null,
      width: Number.isFinite(style.width) ? style.width : 1.5,
      visible: style.visible === undefined ? true : !!style.visible,
      mono: true,
      xmin: Infinity, xmax: -Infinity, ymin: Infinity, ymax: -Infinity, yminPos: Infinity,
    };
  }

  _push(s, xs, ys, count) {
    const need = s.n + count;
    if (need > s.x.length) {
      const cap = Math.max(need, s.x.length * 2, 256);
      const nx = new Float64Array(cap), ny = new Float64Array(cap);
      nx.set(s.x.subarray(0, s.n)); ny.set(s.y.subarray(0, s.n));
      s.x = nx; s.y = ny;
    }
    const X = s.x, Y = s.y;
    let n = s.n;
    let last = n > 0 ? X[n - 1] : -Infinity;
    let mono = s.mono;
    let { xmin, xmax, ymin, ymax, yminPos } = s;
    for (let i = 0; i < count; i++) {
      const xv = +xs[i], yv = +ys[i];
      X[n] = xv; Y[n] = yv; n++;
      if (mono && !(xv >= last)) mono = false;
      last = xv;
      if (Number.isFinite(xv) && Number.isFinite(yv)) {
        if (xv < xmin) xmin = xv;
        if (xv > xmax) xmax = xv;
        if (yv < ymin) ymin = yv;
        if (yv > ymax) ymax = yv;
        if (yv > 0 && yv < yminPos) yminPos = yv;
      }
    }
    s.n = n; s.mono = mono;
    s.xmin = xmin; s.xmax = xmax; s.ymin = ymin; s.ymax = ymax; s.yminPos = yminPos;
  }

  _autoY(vis, x0, x1, xAuto, log) {
    let lo = Infinity, hi = -Infinity;
    for (const s of vis) {
      if (xAuto) {
        if (log) {
          if (s.yminPos < lo) lo = s.yminPos;
          if (s.ymax > 0 && s.ymax > hi) hi = s.ymax;
        } else {
          if (s.ymin < lo) lo = s.ymin;
          if (s.ymax > hi) hi = s.ymax;
        }
        continue;
      }
      const X = s.x, Y = s.y, n = s.n;
      let i0 = 0, i1 = n - 1;
      if (s.mono) { i0 = lowerBound(X, n, x0); i1 = upperBound(X, n, x1) - 1; }
      for (let i = i0; i <= i1; i++) {
        const xv = X[i];
        if (!(xv >= x0 && xv <= x1)) continue;
        const v = Y[i];
        if (log) {
          if (v > 0 && v < Infinity) { if (v < lo) lo = v; if (v > hi) hi = v; }
        } else if (Number.isFinite(v)) {
          if (v < lo) lo = v; if (v > hi) hi = v;
        }
      }
    }
    return lo <= hi ? { lo, hi } : null;
  }

  /* ---------------------------------------------------------------- rendering */

  _requestDraw() {
    if (!this._raf && !this._disposed) this._raf = requestAnimationFrame(() => this._draw());
  }

  _requestOverlay() {
    if (!this._ovRaf && !this._disposed) this._ovRaf = requestAnimationFrame(() => { this._ovRaf = 0; this._drawOverlay(); });
  }

  _fitCanvas(c, w, h, dpr) {
    const pw = Math.max(1, Math.round(w * dpr)), ph = Math.max(1, Math.round(h * dpr));
    if (c.width !== pw || c.height !== ph) { c.width = pw; c.height = ph; }
  }

  _renderLegend() {
    this._legendDirty = false;
    const el = this._legend;
    if (!this._legendOn || this._series.length === 0) {
      el.hidden = true;
      el.textContent = '';
      return;
    }
    el.hidden = false;
    const frag = document.createDocumentFragment();
    for (const s of this._series) {
      const b = document.createElement('button');
      b.type = 'button';
      b.className = 'plt-leg-item' + (s.visible ? '' : ' plt-off');
      b.dataset.name = s.name;
      b.title = `${s.visible ? 'Hide' : 'Show'} ${s.name} (Ctrl+click: show only this series)`;
      b.setAttribute('aria-pressed', String(s.visible));
      const sw = document.createElement('span');
      sw.className = 'plt-sw' + (s.dash ? ' plt-sw-dash' : '');
      sw.style.setProperty('--plt-sw', s.color);
      const nm = document.createElement('span');
      nm.className = 'plt-leg-name';
      nm.textContent = s.name;
      b.append(sw, nm);
      frag.append(b);
    }
    el.replaceChildren(frag);
  }

  _draw() {
    this._raf = 0;
    if (this._disposed) return;
    const t0 = performance.now();
    if (this._legendDirty) this._renderLegend();
    const W0 = this._stage.clientWidth, H0 = this._stage.clientHeight;
    if (W0 < 16 || H0 < 16) { this._T = null; return; }
    const dpr = window.devicePixelRatio || 1;
    this._fitCanvas(this._canvas, W0, H0, dpr);
    this._fitCanvas(this._overlay, W0, H0, dpr);
    const cs = getComputedStyle(this.root);
    const th = this._theme = readTheme(cs);
    const ctx = this._ctx;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, W0, H0);

    const log = this._logY;
    const vis = this._series.filter((s) => s.visible && s.n > 0);
    const v = this._view;

    // ---- x range (no padding: residual histories should fill the width)
    let ax0 = Infinity, ax1 = -Infinity;
    for (const s of vis) { if (s.xmin < ax0) ax0 = s.xmin; if (s.xmax > ax1) ax1 = s.xmax; }
    const hasData = ax0 <= ax1;
    let x0 = v.x0 ?? (hasData ? ax0 : 0);
    let x1 = v.x1 ?? (hasData ? ax1 : 1);
    if (x1 < x0) [x0, x1] = [x1, x0];
    if (!(x1 - x0 > Math.abs(x0) * 1e-12)) { const d = Math.abs(x0) * 0.05 || 0.5; x0 -= d; x1 += d; }
    const xAuto = v.x0 == null && v.x1 == null;

    // ---- y range in scale space (log10 for log axes)
    let ly0, ly1;
    {
      let a, b;
      const r = (v.y0 == null || v.y1 == null) ? this._autoY(vis, x0, x1, xAuto, log) : null;
      if (r) {
        a = log ? Math.log10(r.lo) : r.lo;
        b = log ? Math.log10(r.hi) : r.hi;
        if (!(b - a > Math.abs(a) * 1e-12)) { const d = log ? 0.5 : (Math.abs(a) * 0.1 || 1); a -= d; b += d; }
        const pad = (b - a) * 0.05;
        a -= pad; b += pad;
      } else {
        a = log ? -1 : 0; b = 1;
      }
      if (v.y0 != null && (!log || v.y0 > 0)) a = log ? Math.log10(v.y0) : v.y0;
      if (v.y1 != null && (!log || v.y1 > 0)) b = log ? Math.log10(v.y1) : v.y1;
      if (b < a) [a, b] = [b, a];
      if (!(b - a > 0)) b = a + 1;
      ly0 = a; ly1 = b;
    }

    // ---- layout
    const fontTick = `${th.fsXs}px ${th.font}`;
    const fontLab = `${th.fsSm}px ${th.font}`;
    const fontTitle = `600 ${th.fs}px ${th.font}`;
    const top = this._title ? Math.round(th.fs + 14) : 10;
    const bottom = Math.round(th.fsXs + 10 + (this._xLabel ? th.fsSm + 8 : 0));
    const right = 14;
    const H = Math.max(8, H0 - top - bottom);
    ctx.font = fontTick;

    let yt;
    if (log) {
      yt = logTicks(ly0, ly1, H, Math.max(16, th.fsXs * 2));
    } else {
      const lt = linearTicks(ly0, ly1, Math.max(2, Math.floor(H / 30)));
      const f = makeTickFormatter(ly0, ly1, lt.step);
      yt = { major: lt.major.map((p) => ({ pos: p, label: f(p) })), minor: lt.minor };
    }
    let yLabW = 0;
    for (const t of yt.major) { const w = ctx.measureText(t.label).width; if (w > yLabW) yLabW = w; }
    const left = Math.ceil(Math.max(30, yLabW + 10 + (this._yLabel ? th.fsSm + 8 : 0)));
    const W = Math.max(8, W0 - left - right);

    let xt = null;
    let xMax = Math.max(2, Math.floor(W / 70));
    for (let iter = 0; iter < 6; iter++) {
      const lt = linearTicks(x0, x1, xMax);
      const f = makeTickFormatter(x0, x1, lt.step);
      const major = lt.major.map((p) => ({ pos: p, label: f(p) }));
      let wMax = 0;
      for (const t of major) { const w = ctx.measureText(t.label).width; if (w > wMax) wMax = w; }
      xt = { major, minor: lt.minor, step: lt.step };
      const spacing = (lt.step / (x1 - x0)) * W;
      if (wMax + 14 <= spacing || xMax <= 2) break;
      xMax = Math.max(2, Math.floor(xMax * 0.6));
    }

    const T = { L: left, T: top, W, H, W0, H0, x0, x1, ly0, ly1, log, dpr };
    this._T = T;
    const X = (x) => left + ((x - x0) / (x1 - x0)) * W;
    const Y = (l) => top + H - ((l - ly0) / (ly1 - ly0)) * H;

    // ---- grid
    ctx.lineWidth = 1;
    ctx.strokeStyle = th.border;
    ctx.globalAlpha = 0.45;
    ctx.beginPath();
    for (const m of yt.minor) {
      const y = Math.round(Y(m)) + 0.5;
      if (y <= top || y >= top + H) continue;
      ctx.moveTo(left, y); ctx.lineTo(left + W, y);
    }
    for (const t of yt.major) {
      if (!t.sub) continue;
      const y = Math.round(Y(t.pos)) + 0.5;
      if (y <= top || y >= top + H) continue;
      ctx.moveTo(left, y); ctx.lineTo(left + W, y);
    }
    if (xt.minor.length && xt.minor.length < W / 7) {
      for (const m of xt.minor) {
        const x = Math.round(X(m)) + 0.5;
        if (x <= left || x >= left + W) continue;
        ctx.moveTo(x, top); ctx.lineTo(x, top + H);
      }
    }
    ctx.stroke();
    ctx.globalAlpha = 1;
    ctx.beginPath();
    for (const t of yt.major) {
      if (t.sub) continue;
      const y = Math.round(Y(t.pos)) + 0.5;
      if (y <= top || y >= top + H) continue;
      ctx.moveTo(left, y); ctx.lineTo(left + W, y);
    }
    for (const t of xt.major) {
      const x = Math.round(X(t.pos)) + 0.5;
      if (x <= left || x >= left + W) continue;
      ctx.moveTo(x, top); ctx.lineTo(x, top + H);
    }
    ctx.stroke();
    ctx.strokeStyle = th.borderStrong;
    ctx.strokeRect(left + 0.5, top + 0.5, Math.max(0, Math.round(W) - 1), Math.max(0, Math.round(H) - 1));

    // ---- tick labels
    ctx.fillStyle = th.dim;
    ctx.font = fontTick;
    ctx.textAlign = 'right';
    ctx.textBaseline = 'middle';
    for (const t of yt.major) {
      const y = Y(t.pos);
      if (y < top - 1 || y > top + H + 1) continue;
      ctx.fillText(t.label, left - 6, clamp(y, th.fsXs / 2, H0 - th.fsXs / 2));
    }
    ctx.textAlign = 'center';
    ctx.textBaseline = 'top';
    for (const t of xt.major) {
      const x = X(t.pos);
      if (x < left - 1 || x > left + W + 1) continue;
      const hw = ctx.measureText(t.label).width / 2;
      ctx.fillText(t.label, clamp(x, hw + 2, W0 - hw - 2), top + H + 5);
    }

    // ---- axis labels + title
    ctx.font = fontLab;
    ctx.fillStyle = th.dim;
    if (this._xLabel) {
      ctx.textAlign = 'center';
      ctx.textBaseline = 'bottom';
      ctx.fillText(tt(this._xLabel), left + W / 2, H0 - 3);
    }
    if (this._yLabel) {
      ctx.save();
      ctx.translate(4 + th.fsSm / 2, top + H / 2);
      ctx.rotate(-Math.PI / 2);
      ctx.textAlign = 'center';
      ctx.textBaseline = 'middle';
      ctx.fillText(tt(this._yLabel), 0, 0);
      ctx.restore();
    }
    if (this._title) {
      ctx.font = fontTitle;
      ctx.fillStyle = th.text;
      ctx.textAlign = 'left';
      ctx.textBaseline = 'middle';
      ctx.fillText(tt(this._title), left, top / 2 + 1);
    }

    // ---- series + annotations (clipped to the plot area)
    ctx.save();
    ctx.beginPath();
    ctx.rect(left, top, W, H);
    ctx.clip();
    ctx.lineJoin = 'round';
    ctx.lineCap = 'butt';
    for (const s of vis) this._drawSeries(ctx, s, T, resolveColor(s.color, cs));
    ctx.setLineDash([]);
    let ai = 0;
    for (const a of this._annotations) {
      if (a.y !== undefined) {   // horizontal line
        if (log && !(a.y > 0)) continue;
        const py = Y(log ? Math.log10(a.y) : a.y);
        if (py < top - 1 || py > top + H + 1) continue;
        const colh = resolveColor(a.color, cs);
        const yy = Math.round(py) + 0.5;
        ctx.strokeStyle = colh;
        ctx.lineWidth = 1.25;
        ctx.setLineDash([2, 4]);
        ctx.beginPath(); ctx.moveTo(left, yy); ctx.lineTo(left + W, yy); ctx.stroke();
        ctx.setLineDash([]);
        if (a.label) {
          ctx.font = fontTick;
          ctx.fillStyle = colh;
          ctx.textAlign = 'right';
          ctx.textBaseline = 'bottom';
          ctx.fillText(tt(a.label), left + W - 4, yy - 2);
        }
        continue;
      }
      const px = X(a.x);
      if (px < left - 1 || px > left + W + 1) continue;
      const col = resolveColor(a.color, cs);
      const xx = Math.round(px) + 0.5;
      ctx.strokeStyle = col;
      ctx.lineWidth = 1.25;
      ctx.setLineDash([5, 4]);
      ctx.beginPath(); ctx.moveTo(xx, top); ctx.lineTo(xx, top + H); ctx.stroke();
      ctx.setLineDash([]);
      if (a.label) {
        ctx.font = fontTick;
        const tw = ctx.measureText(tt(a.label)).width;
        const bh = th.fsXs + 6;
        let lx = px + 5;
        if (lx + tw + 8 > left + W) lx = px - 5 - tw - 8;
        const ly = top + 6 + (ai % 4) * (bh + 3);
        ctx.globalAlpha = 0.9;
        ctx.fillStyle = (th.bg && !/rgba\([^)]*,\s*0\)$/.test(th.bg) && th.bg !== 'transparent') ? th.bg : th.panel;
        ctx.fillRect(lx, ly, tw + 8, bh);
        ctx.globalAlpha = 1;
        ctx.strokeStyle = col;
        ctx.lineWidth = 1;
        ctx.strokeRect(Math.round(lx) + 0.5, Math.round(ly) + 0.5, Math.round(tw + 7), bh - 1);
        ctx.fillStyle = col;
        ctx.textAlign = 'left';
        ctx.textBaseline = 'middle';
        ctx.fillText(tt(a.label), lx + 4, ly + bh / 2 + 0.5);
      }
      ai++;
    }
    ctx.restore();

    if (!hasData) {
      ctx.fillStyle = th.faint;
      ctx.font = fontLab;
      ctx.textAlign = 'center';
      ctx.textBaseline = 'middle';
      ctx.fillText('No data', left + W / 2, top + H / 2);
    }

    this.lastDrawMs = performance.now() - t0;
    this._drawOverlay();
  }

  /** Draws one series. Uses per-device-pixel-column min/max (M4) decimation for dense monotonic data. */
  _drawSeries(ctx, s, T, color) {
    const { L, W, x0, x1, ly0, ly1, log, dpr } = T;
    const top = T.T, H = T.H;
    const X = s.x, Yv = s.y, n = s.n;
    let i0 = 0, i1 = n - 1;
    if (s.mono) {
      i0 = Math.max(0, lowerBound(X, n, x0) - 1);
      i1 = Math.min(n - 1, upperBound(X, n, x1));
    }
    if (i1 < i0) return;
    const sx = W / (x1 - x0);
    const sy = H / (ly1 - ly0);
    const yb = top + H;
    const mapY = log
      ? (val) => { const p = yb - (Math.log10(val) - ly0) * sy; return p < -1e5 ? -1e5 : p > 1e5 ? 1e5 : p; }
      : (val) => { const p = yb - (val - ly0) * sy; return p < -1e5 ? -1e5 : p > 1e5 ? 1e5 : p; };

    ctx.strokeStyle = color;
    ctx.lineWidth = s.width;
    ctx.setLineDash(s.dash || []);
    ctx.beginPath();
    let pen = false, drawn = 0, lastPx = 0, lastPy = 0;
    const count = i1 - i0 + 1;

    if (!s.mono || count <= W * dpr * 2) {
      for (let i = i0; i <= i1; i++) {
        const xv = X[i], yv = Yv[i];
        if (!Number.isFinite(xv) || !Number.isFinite(yv) || (log && !(yv > 0))) { pen = false; continue; }
        const px = L + (xv - x0) * sx, py = mapY(yv);
        if (pen) ctx.lineTo(px, py); else ctx.moveTo(px, py);
        pen = true; drawn++; lastPx = px; lastPy = py;
      }
    } else {
      // Dense monotonic data: one pass, one column (device pixel) at a time. For every column we
      // emit first -> min -> max -> last, which is visually exact. No closures in the hot loop.
      const sxd = sx * dpr;
      let i = i0;
      while (i <= i1) {
        let xv = X[i], yv = Yv[i];
        if (!(xv > -Infinity && xv < Infinity) || !(yv > -Infinity && yv < Infinity) || (log && !(yv > 0))) { pen = false; i++; continue; }
        const c = Math.floor((xv - x0) * sxd);
        const xEnd = x0 + (c + 1) / sxd;
        let ly = yv, mn = yv, mx = yv, gap = false;
        const fy = yv;
        i++;
        while (i <= i1) {
          xv = X[i];
          if (!(xv < xEnd)) break;
          yv = Yv[i];
          if (!(yv > -Infinity && yv < Infinity) || (log && !(yv > 0))) { gap = true; break; }
          ly = yv;
          if (yv < mn) mn = yv; else if (yv > mx) mx = yv;
          i++;
        }
        const px = L + (c + 0.5) / dpr;
        const pf = mapY(fy);
        if (pen) ctx.lineTo(px, pf); else ctx.moveTo(px, pf);
        if (mn !== mx) { ctx.lineTo(px, mapY(mn)); ctx.lineTo(px, mapY(mx)); }
        lastPy = mapY(ly);
        ctx.lineTo(px, lastPy);
        lastPx = px; drawn += 2; pen = true;
        if (gap) { pen = false; i++; }
      }
    }
    ctx.stroke();
    if (drawn === 1) {
      ctx.fillStyle = color;
      ctx.beginPath();
      ctx.arc(lastPx, lastPy, Math.max(2, s.width + 1), 0, Math.PI * 2);
      ctx.fill();
    }
  }

  _drawOverlay() {
    const ctx = this._octx;
    const T = this._T;
    const dpr = T ? T.dpr : (window.devicePixelRatio || 1);
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, this._overlay.width / dpr, this._overlay.height / dpr);
    if (!T || !this._theme) { this._hideTooltip(); return; }
    const th = this._theme;
    const d = this._drag;

    if (d && d.mode === 'zoom' && d.moved) {
      let xa = clamp(Math.min(d.sx, d.cx), T.L, T.L + T.W), xb = clamp(Math.max(d.sx, d.cx), T.L, T.L + T.W);
      let ya = clamp(Math.min(d.sy, d.cy), T.T, T.T + T.H), yb = clamp(Math.max(d.sy, d.cy), T.T, T.T + T.H);
      const zx = xb - xa >= 5, zy = yb - ya >= 5;
      if (!zy) { ya = T.T; yb = T.T + T.H; }
      if (!zx) { xa = T.L; xb = T.L + T.W; }
      ctx.fillStyle = th.accent;
      ctx.globalAlpha = 0.12;
      ctx.fillRect(xa, ya, xb - xa, yb - ya);
      ctx.globalAlpha = 1;
      ctx.strokeStyle = th.accent;
      ctx.lineWidth = 1;
      ctx.setLineDash([4, 3]);
      ctx.strokeRect(Math.round(xa) + 0.5, Math.round(ya) + 0.5, Math.max(0, Math.round(xb - xa) - 1), Math.max(0, Math.round(yb - ya) - 1));
      ctx.setLineDash([]);
      return;
    }

    const h = this._hover;
    if (d || !h || !this._inPlot(h)) {
      this._hideTooltip();
      if (this._hoverActive) { this._hoverActive = false; this._emit('hover', null); }
      return;
    }

    const span = T.x1 - T.x0;
    const xData = T.x0 + ((h.x - T.L) / T.W) * span;
    const cs = getComputedStyle(this.root);
    const pts = [];
    let bestPx = Infinity, snapX = xData;
    for (const s of this._series) {
      if (!s.visible || !s.n) continue;
      const i = nearestIndex(s, xData);
      if (i < 0) continue;
      const xv = s.x[i], yv = s.y[i];
      const dpx = Math.abs(((xv - xData) / span) * T.W);
      pts.push({ name: s.name, x: xv, y: yv, color: s.color, index: i, _c: resolveColor(s.color, cs), _d: dpx });
      if (dpx < bestPx) { bestPx = dpx; snapX = xv; }
    }
    const sx = bestPx <= 24 ? snapX : xData;
    const cpx = T.L + ((sx - T.x0) / span) * T.W;

    // crosshair
    ctx.strokeStyle = th.faint;
    ctx.lineWidth = 1;
    ctx.setLineDash([3, 3]);
    ctx.beginPath();
    const vx = Math.round(cpx) + 0.5, hy = Math.round(h.y) + 0.5;
    ctx.moveTo(vx, T.T); ctx.lineTo(vx, T.T + T.H);
    ctx.moveTo(T.L, hy); ctx.lineTo(T.L + T.W, hy);
    ctx.stroke();
    ctx.setLineDash([]);

    // markers
    const bg = th.panel;
    for (const p of pts) {
      if (!Number.isFinite(p.y) || (T.log && !(p.y > 0))) continue;
      const px = T.L + ((p.x - T.x0) / span) * T.W;
      const py = T.T + T.H - (((T.log ? Math.log10(p.y) : p.y) - T.ly0) / (T.ly1 - T.ly0)) * T.H;
      if (px < T.L - 1 || px > T.L + T.W + 1 || py < T.T - 1 || py > T.T + T.H + 1) continue;
      ctx.beginPath();
      ctx.arc(px, py, 3.5, 0, Math.PI * 2);
      ctx.fillStyle = p._c;
      ctx.fill();
      ctx.lineWidth = 1.5;
      ctx.strokeStyle = bg;
      ctx.stroke();
    }

    // tooltip
    if (pts.length) {
      const xName = this._xIsTime ? 'Time' : (this._xLabel || 'x');
      const MAXROWS = 14;
      let html = `<div class="plt-tt-head">${esc(xName)} = ${esc(fmtValue(sx))}</div>`;
      pts.slice(0, MAXROWS).forEach((p) => {
        const far = p._d > 24;
        html += `<div class="plt-tt-row${far ? ' plt-tt-far' : ''}"><span class="plt-sw" style="--plt-sw:${esc(p.color)}"></span>`
          + `<span class="plt-tt-name">${esc(p.name)}</span><span class="plt-tt-val">${esc(fmtValue(p.y))}</span></div>`;
      });
      if (pts.length > MAXROWS) html += `<div class="plt-tt-more">+${pts.length - MAXROWS} more</div>`;
      const tt = this._tooltip;
      tt.innerHTML = html;
      tt.hidden = false;
      const tw = tt.offsetWidth, tH = tt.offsetHeight;
      let lx = h.x + 14;
      if (lx + tw > T.W0 - 4) lx = h.x - 14 - tw;
      let ly = h.y + 14;
      if (ly + tH > T.H0 - 4) ly = h.y - 14 - tH;
      tt.style.transform = `translate(${Math.round(clamp(lx, 2, Math.max(2, T.W0 - tw - 2)))}px, ${Math.round(clamp(ly, 2, Math.max(2, T.H0 - tH - 2)))}px)`;
    } else {
      this._hideTooltip();
    }

    if (this._listeners.get('hover')?.size) {
      this._hoverActive = true;
      this._emit('hover', { x: sx, points: pts.map(({ name, x, y, color, index }) => ({ name, x, y, color, index })) });
    }
  }

  _hideTooltip() {
    if (!this._tooltip.hidden) this._tooltip.hidden = true;
  }

  /* ---------------------------------------------------------------- interaction */

  _localPos(e) {
    const r = this._stage.getBoundingClientRect();
    return { x: e.clientX - r.left, y: e.clientY - r.top };
  }

  _inPlot(p) {
    const T = this._T;
    return !!T && p.x >= T.L && p.x <= T.L + T.W && p.y >= T.T && p.y <= T.T + T.H;
  }

  _onDown(e) {
    if (!this._T) return;
    const p = this._localPos(e);
    if (!this._inPlot(p)) return;
    const pan = e.button === 1 || e.button === 2 || (e.button === 0 && e.shiftKey);
    if (!pan && e.button !== 0) return;
    e.preventDefault();
    try { this._overlay.setPointerCapture(e.pointerId); } catch { /* ignore */ }
    this._drag = { mode: pan ? 'pan' : 'zoom', sx: p.x, sy: p.y, cx: p.x, cy: p.y, T: { ...this._T }, moved: false };
    this._overlay.classList.toggle('plt-panning', pan);
    this._hideTooltip();
    this._requestOverlay();
  }

  _onMove(e) {
    const p = this._localPos(e);
    const d = this._drag;
    if (d) {
      d.cx = p.x; d.cy = p.y;
      if (Math.abs(p.x - d.sx) > 2 || Math.abs(p.y - d.sy) > 2) d.moved = true;
      if (d.mode === 'pan' && d.moved) {
        const T0 = d.T;
        const dx = ((p.x - d.sx) / T0.W) * (T0.x1 - T0.x0);
        const dy = ((p.y - d.sy) / T0.H) * (T0.ly1 - T0.ly0);
        this._setViewScaled(T0.x0 - dx, T0.x1 - dx, T0.ly0 + dy, T0.ly1 + dy, true, true);
      } else {
        this._requestOverlay();
      }
      return;
    }
    this._hover = p;
    this._requestOverlay();
  }

  _onUp(e) {
    const d = this._drag;
    if (!d) return;
    this._drag = null;
    try { this._overlay.releasePointerCapture(e.pointerId); } catch { /* ignore */ }
    this._overlay.classList.remove('plt-panning');
    if (d.mode === 'zoom' && d.moved) {
      const T = d.T;
      const xa = clamp(Math.min(d.sx, d.cx), T.L, T.L + T.W), xb = clamp(Math.max(d.sx, d.cx), T.L, T.L + T.W);
      const ya = clamp(Math.min(d.sy, d.cy), T.T, T.T + T.H), yb = clamp(Math.max(d.sy, d.cy), T.T, T.T + T.H);
      const zx = xb - xa >= 5, zy = yb - ya >= 5;
      if (zx || zy) {
        const nx0 = T.x0 + ((xa - T.L) / T.W) * (T.x1 - T.x0);
        const nx1 = T.x0 + ((xb - T.L) / T.W) * (T.x1 - T.x0);
        const l0 = T.ly0 + ((T.T + T.H - yb) / T.H) * (T.ly1 - T.ly0);
        const l1 = T.ly0 + ((T.T + T.H - ya) / T.H) * (T.ly1 - T.ly0);
        this._setViewScaled(nx0, nx1, l0, l1, zx, zy);
        this._emit('zoom', null);
      }
    } else if (d.mode === 'pan' && d.moved) {
      this._emit('zoom', null);
    }
    this._hover = this._localPos(e);
    this._requestOverlay();
  }

  _onWheel(e) {
    const T = this._T;
    if (!T) return;
    const p = this._localPos(e);
    const inX = p.x >= T.L && p.x <= T.L + T.W;
    const inY = p.y >= T.T && p.y <= T.T + T.H;
    if (!inX && !inY) return;
    e.preventDefault();
    const zx = inX; // over the y-axis gutter => y only
    const zy = inY; // over the x-axis gutter => x only
    let dy = e.deltaY || e.deltaX;
    if (e.deltaMode === 1) dy *= 32; else if (e.deltaMode === 2) dy *= 400;
    const f = clamp(Math.exp(dy * 0.0015), 0.25, 4);
    const cx = T.x0 + ((clamp(p.x, T.L, T.L + T.W) - T.L) / T.W) * (T.x1 - T.x0);
    const cy = T.ly0 + ((T.T + T.H - clamp(p.y, T.T, T.T + T.H)) / T.H) * (T.ly1 - T.ly0);
    const nx0 = zx ? cx - (cx - T.x0) * f : T.x0, nx1 = zx ? cx + (T.x1 - cx) * f : T.x1;
    const ny0 = zy ? cy - (cy - T.ly0) * f : T.ly0, ny1 = zy ? cy + (T.ly1 - cy) * f : T.ly1;
    this._setViewScaled(nx0, nx1, ny0, ny1, zx, zy);
    // keep T in sync so several wheel events within one frame accumulate correctly
    if (zx) { T.x0 = nx0; T.x1 = nx1; }
    if (zy) { T.ly0 = ny0; T.ly1 = ny1; }
    clearTimeout(this._wheelTimer);
    this._wheelTimer = setTimeout(() => this._emit('zoom', null), 150);
  }

  /** Apply a view given in scale space (log10 for log axes). */
  _setViewScaled(x0, x1, ly0, ly1, setX = true, setY = true) {
    const T = this._T;
    const log = T ? T.log : this._logY;
    if (setX && x1 - x0 > Math.max(Math.abs(x0), Math.abs(x1), 1e-300) * 1e-12) {
      this._view.x0 = x0; this._view.x1 = x1;
    }
    if (setY && ly1 - ly0 > Math.max(Math.abs(ly0), Math.abs(ly1), 1e-300) * 1e-12) {
      if (log) { this._view.y0 = Math.pow(10, clamp(ly0, -300, 300)); this._view.y1 = Math.pow(10, clamp(ly1, -300, 300)); }
      else { this._view.y0 = ly0; this._view.y1 = ly1; }
    }
    this._requestDraw();
  }

  _onToolbar(e) {
    const b = e.target.closest('button[data-act]');
    if (!b) return;
    if (e.detail > 0) b.blur(); // mouse click: let the toolbar fade out again (keyboard keeps focus)
    const base = (this._title || 'plot').replace(/[^\w.-]+/g, '_').replace(/^_+|_+$/g, '') || 'plot';
    switch (b.dataset.act) {
      case 'log': this.setLogY(!this._logY); break;
      case 'reset': this.resetZoom(); break;
      case 'png':
        this.toPNG().then((blob) => downloadBlob(blob, `${base}.png`)).catch((err) => console.error(err));
        break;
      case 'csv':
        downloadBlob(new Blob([this.toCSV()], { type: 'text/csv;charset=utf-8' }), `${base}.csv`);
        break;
      default: break;
    }
  }

  _onLegend(e) {
    const b = e.target.closest('.plt-leg-item');
    if (!b) return;
    const s = this._byName.get(b.dataset.name);
    if (!s) return;
    if (e.ctrlKey || e.metaKey || e.altKey) {
      const onlyThis = s.visible && this._series.every((t) => t === s || !t.visible);
      for (const t of this._series) t.visible = onlyThis ? true : t === s;
    } else {
      s.visible = !s.visible;
    }
    this._legendDirty = true;
    this._requestDraw();
  }

  _emit(evt, data) {
    const set = this._listeners.get(evt);
    if (!set || !set.size) return;
    const payload = evt === 'zoom' && data == null ? this.getView() : data;
    for (const fn of [...set]) {
      try { fn(payload); } catch (err) { console.error(err); }
    }
  }
}

export default Plot;
