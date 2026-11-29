/*
 * myFoam — logview.js
 * Virtualised viewer for (live) OpenFOAM solver output. Only the visible rows (+ overscan) exist in
 * the DOM; rows are keyed so that live appends do not disturb a text selection on screen.
 *
 *   import { LogView } from './logview.js';
 *   const lv = new LogView(el, { follow: true });
 *   lv.append(chunk);            // chunks may end in the middle of a line
 *   lv.on('lineClick', (n, text) => ...);
 *
 * Styling: web/css/logview.css (prefix "lv-"); colours come from theme.css variables.
 * Line numbers are 1-based and stable: when old lines are discarded because of maxLines, the
 * remaining lines keep their original numbers.
 */

const OVERSCAN = 30;
const MAX_RENDER_CHARS = 20000;
const MAX_SIZER_PX = 15e6; // stay well below browser element-height limits

// line kinds
const K_NORMAL = 0, K_ERR = 1, K_ERRC = 2, K_WARN = 3, K_WARNC = 4, K_TIME = 5, K_SOLVE = 6, K_OK = 7, K_DIM = 8;
const KIND_CLASS = ['', 'lv-err', 'lv-errc', 'lv-warn', 'lv-warnc', 'lv-time', 'lv-solve', 'lv-ok', 'lv-dim'];
const SEV_RANK = { info: 1, warning: 2, error: 3 };

// eslint-disable-next-line no-control-regex
const ANSI_RE = /\x1b\[[0-9;?]*[ -/]*[@-~]|\x1b[()][A-Za-z0-9]/g;
const RE_STACK = /^#\d+\s/;
const RE_BOUNDING = /^\s*bounding /;
const RE_SOLVE = /^(\s*)([^\s:]+):(\s+)Solving for (\S+?), Initial residual = ([^,]+), Final residual = ([^,]+), No Iterations (\S+)(.*)$/;

const ESC = { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' };
const esc = (s) => s.replace(/[&<>"]/g, (c) => ESC[c]);
const escRe = (s) => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
const clamp = (v, a, b) => (v < a ? a : v > b ? b : v);

function lowerBound(a, v) {
  let lo = 0, hi = a.length;
  while (lo < hi) { const m = (lo + hi) >>> 1; if (a[m] < v) lo = m + 1; else hi = m; }
  return lo;
}

function cleanLine(raw) {
  let t = raw;
  if (t.charCodeAt(t.length - 1) === 13) t = t.slice(0, -1);
  const r = t.lastIndexOf('\r');
  if (r >= 0) t = t.slice(r + 1); // carriage-return overwrite (progress output)
  return t;
}

/** Classify one line. ctx carries multi-line context (FATAL / Warning blocks) and is mutated. */
function classify(t, ctx) {
  if (t.includes('FOAM FATAL')) { ctx.mode = 1; ctx.n = 0; return K_ERR; }
  if (t.includes('Floating point exception') || t.includes('Segmentation fault') || RE_STACK.test(t)
    || t.includes('sigFpe') || t.includes('sigSegv') || t.includes('MPI_ABORT') || t.includes('core dumped')
    || t.includes('Process received signal')) {
    return K_ERR;
  }
  if (t.includes('FOAM Warning')) { ctx.mode = 2; ctx.n = 0; return K_WARN; }
  if (ctx.mode === 1) {
    if (t.includes('FOAM exiting') || t.includes('FOAM aborting')) { ctx.mode = 0; return K_ERR; }
    if (++ctx.n <= 80) return K_ERRC;
    ctx.mode = 0;
  } else if (ctx.mode === 2) {
    if (t.trim() === '' || ++ctx.n > 40) ctx.mode = 0;
    else return K_WARNC;
  }
  if (t.startsWith('Time = ')) return K_TIME;
  if (t.includes('Solving for ')) return K_SOLVE;
  if (RE_BOUNDING.test(t)) return K_WARN;
  if (t === 'End' || t.trim() === 'End' || t.startsWith('Finalising parallel run')) return K_OK;
  if (t.startsWith('ExecutionTime = ')) return K_DIM;
  return K_NORMAL;
}

function hlText(text, re) {
  if (!re) return esc(text);
  re.lastIndex = 0;
  let out = '', pos = 0, m;
  while ((m = re.exec(text))) {
    if (!m[0].length) { re.lastIndex++; continue; }
    out += `${esc(text.slice(pos, m.index))}<mark class="lv-hit">${esc(m[0])}</mark>`;
    pos = m.index + m[0].length;
  }
  return pos ? out + esc(text.slice(pos)) : esc(text);
}

export class LogView {
  /**
   * @param {HTMLElement} container
   * @param {{follow?:boolean, maxLines?:number}} [options]
   */
  constructor(container, options = {}) {
    if (!container) throw new TypeError('LogView: container element is required');
    const o = options || {};
    this.container = container;
    this._follow = o.follow !== false;
    this._maxLinesOpt = Number.isFinite(o.maxLines) && o.maxLines > 0 ? Math.floor(o.maxLines) : 200000;
    this._lines = [];
    this._kinds = [];
    this._dropped = 0;
    this._ctx = { mode: 0, n: 0 };
    this._partial = false;
    this._partialRaw = '';
    this._view = null; // null => identity, else sorted array of line indices passing the filter
    this._fText = '';
    this._fLevel = 'all';
    this._fRe = null;   // global, for highlighting
    this._fTest = null; // non-global, for testing
    this._marks = new Map(); // absolute 1-based line number -> {severity, message}
    this._flashLn = -1;
    this._rows = new Map(); // display index -> row element
    this._ra = 0; this._rb = -1;
    this._rowsDirtyAll = true;
    this._dirtyLine = -1;
    this._sizerH = -1;
    this._scrollAdjust = 0;
    this._lastAutoTop = 0;
    this._allSel = false;
    this._listeners = new Map();
    this._raf = 0;
    this._disposed = false;
    this._build();
    this._measure();
    this._bind();
    this._render();
  }

  /* ---------------------------------------------------------------- DOM */

  _build() {
    const root = document.createElement('div');
    root.className = 'lv-root';
    root.innerHTML = `
      <div class="lv-scroller" tabindex="0" role="log" aria-label="Solver log">
        <div class="lv-sizer"></div>
      </div>
      <div class="lv-empty">No output</div>
      <div class="lv-toolbar">
        <span class="lv-count"></span>
        <button type="button" class="lv-btn" data-act="copy" title="Copy all shown lines (or Ctrl+A, Ctrl+C in the log)">Copy all</button>
        <button type="button" class="lv-btn" data-act="top" title="Jump to the first line">Top</button>
        <button type="button" class="lv-btn" data-act="bottom" title="Jump to the end and follow">End</button>
      </div>
      <button type="button" class="lv-pill" hidden title="Scroll to the end and follow new output">&#x2193; follow</button>
      <div class="lv-toast" hidden></div>`;
    this.container.appendChild(root);
    this.root = root;
    this._sc = root.querySelector('.lv-scroller');
    this._sizer = root.querySelector('.lv-sizer');
    this._empty = root.querySelector('.lv-empty');
    this._toolbar = root.querySelector('.lv-toolbar');
    this._countEl = root.querySelector('.lv-count');
    this._pill = root.querySelector('.lv-pill');
    this._toast = root.querySelector('.lv-toast');
  }

  _measure() {
    const fs = parseFloat(getComputedStyle(this._sc).fontSize) || 12;
    this._lh = Math.max(12, Math.round(fs * 1.5));
    this.root.style.setProperty('--lv-lh', `${this._lh}px`);
    this._maxLines = Math.max(1000, Math.min(this._maxLinesOpt, Math.floor(MAX_SIZER_PX / this._lh)));
    this._gw = 0;
  }

  _bind() {
    const sc = this._sc;
    const h = this._h = {
      scroll: () => this._onScroll(),
      key: (e) => this._onKey(e),
      down: (e) => { if (this._allSel && e.button === 0) this._setAllSel(false); },
      click: (e) => this._onClick(e),
      copy: (e) => {
        if (!this._allSel) return;
        e.preventDefault();
        e.clipboardData?.setData('text/plain', this.getText(true));
        this._showToast(`Copied ${this._count().toLocaleString()} lines`);
      },
      blur: () => { if (this._allSel) this._setAllSel(false); },
      pill: () => this.setFollow(true),
      tool: (e) => this._onToolbar(e),
    };
    sc.addEventListener('scroll', h.scroll, { passive: true });
    sc.addEventListener('keydown', h.key);
    sc.addEventListener('mousedown', h.down);
    sc.addEventListener('click', h.click);
    sc.addEventListener('copy', h.copy);
    sc.addEventListener('blur', h.blur);
    this._pill.addEventListener('click', h.pill);
    this._toolbar.addEventListener('click', h.tool);
    this._ro = new ResizeObserver(() => this._schedule());
    this._ro.observe(sc);
  }

  /* ---------------------------------------------------------------- public API */

  /** Replace the content. */
  setText(text) {
    this.clear();
    this.append(text);
  }

  /** Append output. `chunk` may end in the middle of a line; the next append continues it. */
  append(chunk) {
    if (chunk == null) return;
    let s = String(chunk);
    if (!s) return;
    if (s.indexOf('\x1b') >= 0) s = s.replace(ANSI_RE, '');
    const L = this._lines, K = this._kinds;
    let start = 0;
    if (this._partial) {
      const nl = s.indexOf('\n');
      this._partialRaw += nl < 0 ? s : s.slice(0, nl);
      const idx = L.length - 1;
      const text = cleanLine(this._partialRaw);
      L[idx] = text;
      if (nl < 0) {
        K[idx] = classify(text, { ...this._ctx });
        this._lineChanged(idx);
        this._schedule();
        return;
      }
      K[idx] = classify(text, this._ctx); // line complete: commit context
      this._lineChanged(idx);
      this._partial = false;
      this._partialRaw = '';
      start = nl + 1;
    }
    const n = s.length;
    while (start < n) {
      const nl = s.indexOf('\n', start);
      if (nl < 0) {
        this._partialRaw = s.slice(start);
        const text = cleanLine(this._partialRaw);
        L.push(text);
        K.push(classify(text, { ...this._ctx }));
        this._partial = true;
        this._lineAdded(L.length - 1);
        break;
      }
      const text = cleanLine(s.slice(start, nl));
      L.push(text);
      K.push(classify(text, this._ctx));
      this._lineAdded(L.length - 1);
      start = nl + 1;
    }
    this._trim();
    this._schedule();
  }

  clear() {
    this._lines = [];
    this._kinds = [];
    this._dropped = 0;
    this._ctx = { mode: 0, n: 0 };
    this._partial = false;
    this._partialRaw = '';
    this._view = this._filterActive() ? [] : null;
    this._marks.clear();
    this._flashLn = -1;
    this._rowsDirtyAll = true;
    this._setAllSel(false);
    this._sc.scrollTop = 0;
    this._lastAutoTop = 0;
    this._schedule();
  }

  /** Filter shown lines: { text: substring (case-insensitive), level: 'all' | 'warn' | 'error' }. Missing keys keep their value. */
  setFilter({ text, level } = {}) {
    if (text !== undefined) this._fText = text == null ? '' : String(text);
    if (level !== undefined) this._fLevel = level === 'warn' || level === 'error' ? level : 'all';
    const q = this._fText;
    this._fRe = q ? new RegExp(escRe(q), 'gi') : null;
    this._fTest = q ? new RegExp(escRe(q), 'i') : null;
    // keep the line at the top of the viewport in view if possible
    const anchor = this._lineAtDisplay(Math.floor(this._sc.scrollTop / this._lh));
    this._rebuildView();
    this._rowsDirtyAll = true;
    if (!this._follow && anchor >= 0) {
      const di = this._view ? lowerBound(this._view, anchor) : anchor;
      this._render(); // sizer height first
      this._sc.scrollTop = Math.max(0, Math.min(di, this._count() - 1)) * this._lh;
    }
    this._schedule();
  }

  getFilter() { return { text: this._fText, level: this._fLevel }; }

  /** Auto-scroll to the end on new output. Turns off when the user scrolls up, back on at the bottom. */
  setFollow(b) { this._setFollow(!!b, true); }
  getFollow() { return this._follow; }

  /** Scroll to the 1-based line n (centred) and flash it. Turns follow off. */
  gotoLine(n, { flash = true } = {}) {
    const count = this._lines.length;
    if (!count) return;
    const li = clamp((Number(n) | 0) - 1 - this._dropped, 0, count - 1);
    let di = li;
    if (this._view) {
      if (!this._view.length) return;
      di = Math.min(lowerBound(this._view, li), this._view.length - 1);
    }
    const realLi = this._view ? this._view[di] : di;
    if (this._follow) this._setFollow(false, false);
    this._render(); // make sure the sizer is up to date before scrolling
    const sc = this._sc;
    sc.scrollTop = Math.max(0, di * this._lh - sc.clientHeight / 2 + this._lh / 2);
    this._lastAutoTop = sc.scrollTop;
    if (flash) {
      this._flashLn = realLi + 1 + this._dropped;
      clearTimeout(this._flashTimer);
      this._flashTimer = setTimeout(() => { this._flashLn = -1; this._refreshRowClasses(); }, 1700);
    }
    this._renderRows();
    this._refreshRowClasses();
    this._updateChrome();
  }

  /** Number of the last line (1-based, including lines discarded by maxLines). */
  getLineCount() { return this._dropped + this._lines.length; }

  /** Text of a 1-based line, or undefined if not held any more. */
  getLine(n) { return this._lines[(Number(n) | 0) - 1 - this._dropped]; }

  /** All held lines joined by \n; with shownOnly=true only the lines passing the filter. */
  getText(shownOnly = false) {
    if (!shownOnly || !this._view) return this._lines.join('\n');
    const L = this._lines;
    return this._view.map((i) => L[i]).join('\n');
  }

  /** Highlight lines: [{ line (1-based), severity: 'error'|'warning'|'info', message }]. Replaces previous marks. */
  markLines(list) {
    this._marks.clear();
    for (const m of list || []) {
      if (!m) continue;
      const ln = Number(m.line) | 0;
      if (ln < 1) continue;
      const sev = SEV_RANK[m.severity] ? m.severity : 'info';
      const msg = m.message == null ? '' : String(m.message);
      const prev = this._marks.get(ln);
      if (prev) {
        if (SEV_RANK[sev] > SEV_RANK[prev.severity]) prev.severity = sev;
        if (msg) prev.message = prev.message ? `${prev.message}\n${msg}` : msg;
      } else {
        this._marks.set(ln, { severity: sev, message: msg });
      }
    }
    if (this._fLevel !== 'all') { this._rebuildView(); this._rowsDirtyAll = true; this._schedule(); }
    else this._refreshRowClasses();
  }

  /** Copy all shown lines to the clipboard. Resolves to the number of lines copied. */
  async copyAll() {
    const text = this.getText(true);
    const n = this._count();
    let ok = false;
    try {
      if (navigator.clipboard && window.isSecureContext) { await navigator.clipboard.writeText(text); ok = true; }
    } catch { ok = false; }
    if (!ok) {
      const ta = document.createElement('textarea');
      ta.value = text;
      ta.setAttribute('readonly', '');
      ta.style.cssText = 'position:fixed;left:-9999px;top:0;opacity:0';
      document.body.appendChild(ta);
      ta.select();
      try { ok = document.execCommand('copy'); } catch { ok = false; }
      ta.remove();
      this._sc.focus({ preventScroll: true });
    }
    this._showToast(ok ? `Copied ${n.toLocaleString()} lines` : 'Copy failed');
    return ok ? n : 0;
  }

  /** Events: 'lineClick' => (lineNumber, text), 'follow' => (bool). Returns an unsubscribe fn. */
  on(evt, fn) {
    if (!this._listeners.has(evt)) this._listeners.set(evt, new Set());
    this._listeners.get(evt).add(fn);
    return () => this.off(evt, fn);
  }

  off(evt, fn) { this._listeners.get(evt)?.delete(fn); }

  dispose() {
    if (this._disposed) return;
    this._disposed = true;
    if (this._raf) cancelAnimationFrame(this._raf);
    clearTimeout(this._flashTimer);
    clearTimeout(this._toastTimer);
    this._ro?.disconnect();
    const sc = this._sc, h = this._h;
    sc.removeEventListener('scroll', h.scroll);
    sc.removeEventListener('keydown', h.key);
    sc.removeEventListener('mousedown', h.down);
    sc.removeEventListener('click', h.click);
    sc.removeEventListener('copy', h.copy);
    sc.removeEventListener('blur', h.blur);
    this._pill.removeEventListener('click', h.pill);
    this._toolbar.removeEventListener('click', h.tool);
    this._listeners.clear();
    this.root.remove();
    this._lines = [];
    this._kinds = [];
    this._view = null;
    this._rows.clear();
  }

  /* ---------------------------------------------------------------- model internals */

  _filterActive() { return !!this._fTest || this._fLevel !== 'all'; }

  _count() { return this._view ? this._view.length : this._lines.length; }

  _lineAtDisplay(di) {
    const n = this._count();
    if (!n) return -1;
    const d = clamp(di, 0, n - 1);
    return this._view ? this._view[d] : d;
  }

  _passes(li) {
    const lv = this._fLevel;
    if (lv !== 'all') {
      const k = this._kinds[li];
      const mk = this._marks.get(li + 1 + this._dropped);
      const r = mk ? SEV_RANK[mk.severity] : 0;
      if (lv === 'error' ? !(k === K_ERR || k === K_ERRC || r >= 3) : !((k >= K_ERR && k <= K_WARNC) || r >= 2)) return false;
    }
    return !this._fTest || this._fTest.test(this._lines[li]);
  }

  _rebuildView() {
    if (!this._filterActive()) { this._view = null; return; }
    const v = [];
    const n = this._lines.length;
    for (let i = 0; i < n; i++) if (this._passes(i)) v.push(i);
    this._view = v;
  }

  _lineAdded(li) {
    if (this._view && this._passes(li)) this._view.push(li);
  }

  _lineChanged(li) {
    const v = this._view;
    if (v) {
      const has = v.length && v[v.length - 1] === li;
      const pass = this._passes(li);
      if (has && !pass) { v.pop(); this._rowsDirtyAll = true; return; }
      if (!has && pass) { v.push(li); return; }
    }
    this._dirtyLine = li;
  }

  _trim() {
    const L = this._lines;
    if (L.length <= this._maxLines) return;
    const drop = L.length - this._maxLines + Math.floor(this._maxLines * 0.1);
    let dropDisplay = drop;
    if (this._view) {
      const k = lowerBound(this._view, drop);
      dropDisplay = k;
      const nv = new Array(this._view.length - k);
      for (let i = k; i < this._view.length; i++) nv[i - k] = this._view[i] - drop;
      this._view = nv;
    }
    L.splice(0, drop);
    this._kinds.splice(0, drop);
    this._dropped += drop;
    this._rowsDirtyAll = true;
    this._dirtyLine = -1;
    if (!this._follow) this._scrollAdjust -= dropDisplay * this._lh;
  }

  /* ---------------------------------------------------------------- rendering */

  _schedule() {
    if (!this._raf && !this._disposed) this._raf = requestAnimationFrame(() => { this._raf = 0; this._render(); });
  }

  _render() {
    if (this._disposed) return;
    const sc = this._sc, lh = this._lh;
    const count = this._count();
    const H = count * lh;
    if (H !== this._sizerH) { this._sizer.style.height = `${H}px`; this._sizerH = H; }
    const digits = Math.max(4, String(this._dropped + this._lines.length).length);
    if (digits !== this._gw) { this._gw = digits; this.root.style.setProperty('--lv-gw', `${digits}ch`); }
    if (this._scrollAdjust) {
      sc.scrollTop = Math.max(0, sc.scrollTop + this._scrollAdjust);
      this._scrollAdjust = 0;
    }
    if (this._follow && count) {
      const max = sc.scrollHeight - sc.clientHeight;
      if (sc.scrollTop < max - 0.5) sc.scrollTop = max;
      this._lastAutoTop = sc.scrollTop;
    }
    this._renderRows();
    this._updateChrome();
  }

  _renderRows() {
    const sc = this._sc, lh = this._lh;
    const count = this._count();
    const sizer = this._sizer;
    if (!count) {
      if (this._rows.size) { sizer.textContent = ''; this._rows.clear(); }
      this._ra = 0; this._rb = -1;
      this._rowsDirtyAll = false;
      this._dirtyLine = -1;
      return;
    }
    const top = sc.scrollTop, h = sc.clientHeight || 400;
    const a = clamp(Math.floor(top / lh) - OVERSCAN, 0, count - 1);
    const b = clamp(Math.ceil((top + h) / lh) + OVERSCAN, 0, count - 1);
    const rows = this._rows;
    let ra = this._ra, rb = this._rb;
    if (this._rowsDirtyAll || b < ra || a > rb || ra > rb) {
      sizer.textContent = '';
      rows.clear();
      const frag = document.createDocumentFragment();
      for (let di = a; di <= b; di++) frag.appendChild(this._makeRow(di));
      sizer.appendChild(frag);
      this._rowsDirtyAll = false;
    } else {
      for (let di = ra; di < a; di++) { rows.get(di)?.remove(); rows.delete(di); }
      for (let di = b + 1; di <= rb; di++) { rows.get(di)?.remove(); rows.delete(di); }
      const lo = Math.max(a, ra), hi = Math.min(b, rb);
      if (a < lo) {
        const frag = document.createDocumentFragment();
        for (let di = a; di < lo; di++) frag.appendChild(this._makeRow(di));
        sizer.insertBefore(frag, sizer.firstChild);
      }
      if (hi < b) {
        const frag = document.createDocumentFragment();
        for (let di = hi + 1; di <= b; di++) frag.appendChild(this._makeRow(di));
        sizer.appendChild(frag);
      }
      // a line whose text changed (live partial line)
      if (this._dirtyLine >= 0) {
        const li = this._dirtyLine;
        const di = this._view ? (this._view[this._view.length - 1] === li ? this._view.length - 1 : -1) : li;
        const el = di >= 0 ? rows.get(di) : null;
        if (el) this._fillRow(el, di);
      }
    }
    this._dirtyLine = -1;
    this._ra = a; this._rb = b;
  }

  _makeRow(di) {
    const el = document.createElement('div');
    el.style.top = `${di * this._lh}px`;
    this._fillRow(el, di);
    this._rows.set(di, el);
    return el;
  }

  _fillRow(el, di) {
    const li = this._view ? this._view[di] : di;
    el._li = li;
    const ln = li + 1 + this._dropped;
    el.setAttribute('data-ln', ln);
    this._applyRowClass(el, li, ln);
    el.innerHTML = this._rowHTML(li);
  }

  _applyRowClass(el, li, ln) {
    let c = 'lv-row';
    const k = this._kinds[li];
    if (k) c += ` ${KIND_CLASS[k]}`;
    const mk = this._marks.get(ln);
    if (mk) c += ` lv-mk-${mk.severity}`;
    if (ln === this._flashLn) c += ' lv-flash';
    if (el.className !== c) el.className = c;
    const title = mk ? mk.message : '';
    if (el.title !== title) el.title = title;
  }

  _refreshRowClasses() {
    for (const el of this._rows.values()) {
      const li = el._li;
      if (li == null || li >= this._lines.length) continue;
      this._applyRowClass(el, li, li + 1 + this._dropped);
    }
  }

  _rowHTML(li) {
    let t = this._lines[li];
    if (t === undefined) return '';
    let tail = '';
    if (t.length > MAX_RENDER_CHARS) {
      tail = `<span class="lv-trunc"> … ${(t.length - MAX_RENDER_CHARS).toLocaleString()} more characters</span>`;
      t = t.slice(0, MAX_RENDER_CHARS);
    }
    const re = this._fRe;
    if (this._kinds[li] === K_SOLVE) {
      const m = RE_SOLVE.exec(t);
      if (m) {
        return `${hlText(m[1] + m[2], re)}:${m[3]}${hlText('Solving for ', re)}`
          + `<span class="lv-t-field">${hlText(m[4], re)}</span>${hlText(', Initial residual = ', re)}`
          + `<span class="lv-t-num">${hlText(m[5], re)}</span>${hlText(', Final residual = ', re)}`
          + `<span class="lv-t-num">${hlText(m[6], re)}</span>${hlText(', No Iterations ', re)}`
          + `<span class="lv-t-num">${hlText(m[7], re)}</span>${hlText(m[8], re)}${tail}`;
      }
    } else if (this._kinds[li] === K_TIME) {
      return `${hlText('Time = ', re)}<span class="lv-t-time">${hlText(t.slice(7), re)}</span>${tail}`;
    }
    return hlText(t, re) + tail;
  }

  _updateChrome() {
    const total = this._lines.length;
    const shown = this._count();
    this._empty.hidden = total > 0;
    this._empty.textContent = total ? '' : 'No output';
    if (total && !shown) { this._empty.hidden = false; this._empty.textContent = 'No lines match the filter'; }
    const fmt = (n) => n.toLocaleString();
    const cnt = this._view ? `${fmt(shown)} / ${fmt(total)} lines` : `${fmt(total)} lines`;
    if (this._countEl.textContent !== cnt) this._countEl.textContent = cnt;
    this._updatePill();
  }

  _updatePill() {
    const sc = this._sc;
    const atBottom = sc.scrollTop >= sc.scrollHeight - sc.clientHeight - Math.max(2, this._lh / 2);
    const show = !this._follow && this._count() > 0 && !atBottom;
    if (this._pill.hidden === show) this._pill.hidden = !show;
  }

  /* ---------------------------------------------------------------- interaction */

  _setFollow(b, scroll) {
    const changed = this._follow !== b;
    this._follow = b;
    if (b && scroll) {
      const sc = this._sc;
      sc.scrollTop = sc.scrollHeight;
      this._lastAutoTop = sc.scrollTop;
      this._schedule();
    }
    this._updatePill();
    if (changed) this._emit('follow', b);
  }

  _onScroll() {
    if (this._disposed) return;
    const sc = this._sc;
    const max = sc.scrollHeight - sc.clientHeight;
    const atBottom = sc.scrollTop >= max - Math.max(2, this._lh / 2);
    if (atBottom) {
      if (!this._follow) this._setFollow(true, false);
      this._lastAutoTop = sc.scrollTop;
    } else if (this._follow && sc.scrollTop < this._lastAutoTop - 1) {
      this._setFollow(false, false);
    }
    this._renderRows();
    this._updatePill();
  }

  _setAllSel(b) {
    if (this._allSel === b) return;
    this._allSel = b;
    this.root.classList.toggle('lv-allsel', b);
  }

  _onKey(e) {
    const mod = e.ctrlKey || e.metaKey;
    if (mod && !e.altKey && (e.key === 'a' || e.key === 'A')) {
      e.preventDefault();
      window.getSelection()?.removeAllRanges();
      this._setAllSel(true);
      return;
    }
    if (mod && !e.altKey && (e.key === 'c' || e.key === 'C' || e.key === 'Insert') && this._allSel) {
      e.preventDefault();
      this.copyAll();
      return;
    }
    if (e.key === 'Escape' && this._allSel) { this._setAllSel(false); return; }
    if (e.key === 'End' && mod) { e.preventDefault(); this.setFollow(true); }
    else if (e.key === 'Home' && mod) { e.preventDefault(); this._setFollow(false, false); this._sc.scrollTop = 0; }
  }

  _onClick(e) {
    const row = e.target.closest('.lv-row');
    if (!row || row._li == null) return;
    const sel = window.getSelection();
    if (sel && !sel.isCollapsed && sel.toString().length) return; // user is selecting text
    const li = row._li;
    if (li >= this._lines.length) return;
    this._emit('lineClick', li + 1 + this._dropped, this._lines[li]);
  }

  _onToolbar(e) {
    const b = e.target.closest('button[data-act]');
    if (!b) return;
    switch (b.dataset.act) {
      case 'copy': this.copyAll(); break;
      case 'top': this._setFollow(false, false); this._sc.scrollTop = 0; break;
      case 'bottom': this.setFollow(true); break;
      default: break;
    }
  }

  _showToast(msg) {
    const t = this._toast;
    t.textContent = msg;
    t.hidden = false;
    clearTimeout(this._toastTimer);
    this._toastTimer = setTimeout(() => { t.hidden = true; }, 1600);
  }

  _emit(evt, ...args) {
    const set = this._listeners.get(evt);
    if (!set || !set.size) return;
    for (const fn of [...set]) {
      try { fn(...args); } catch (err) { console.error(err); }
    }
  }
}

export default LogView;
