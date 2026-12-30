// myFoam — tiny DOM / widget toolkit (no dependencies)

// Make Element.append / prepend ignore null/undefined/false (conditional children)
for (const proto of [Element.prototype, DocumentFragment.prototype]) {
  for (const m of ['append', 'prepend']) {
    const orig = proto[m];
    proto[m] = function patched(...nodes) {
      return orig.apply(this, nodes.filter((n) => n !== null && n !== undefined && n !== false));
    };
  }
}

/** Hyperscript: h('div.a.b#id', {attrs/events}, ...children) */
export function h(sel, attrs, ...kids) {
  if (attrs && (attrs instanceof Node || typeof attrs !== 'object' || Array.isArray(attrs))) { kids.unshift(attrs); attrs = null; }
  const m = sel.match(/^([a-z0-9-]*)((?:[.#][\w-]+)*)$/i);
  const el = document.createElement((m && m[1]) || 'div');
  if (m && m[2]) {
    for (const p of m[2].match(/[.#][\w-]+/g) || []) {
      if (p[0] === '.') el.classList.add(p.slice(1)); else el.id = p.slice(1);
    }
  }
  if (attrs) {
    for (const [k, v] of Object.entries(attrs)) {
      if (v === undefined || v === null || v === false) continue;
      if (k.startsWith('on') && typeof v === 'function') el.addEventListener(k.slice(2).toLowerCase(), v);
      else if (k === 'style' && typeof v === 'object') Object.assign(el.style, v);
      else if (k === 'class') el.className += ' ' + v;
      else if (k === 'html') el.innerHTML = v;
      else if (k === 'dataset') Object.assign(el.dataset, v);
      else if (k in el && k !== 'list' && k !== 'form' && typeof v !== 'string') el[k] = v;
      else if (k === 'value' || k === 'checked') el[k] = v;
      else el.setAttribute(k, v === true ? '' : v);
    }
  }
  append(el, kids);
  return el;
}

function append(el, kids) {
  for (const k of kids) {
    if (k === null || k === undefined || k === false) continue;
    if (Array.isArray(k)) append(el, k);
    else if (k instanceof Node) el.appendChild(k);
    else el.appendChild(document.createTextNode(String(k)));
  }
}

export const $ = (s, r = document) => r.querySelector(s);
export const $$ = (s, r = document) => [...r.querySelectorAll(s)];
export function clear(el) { while (el.firstChild) el.removeChild(el.firstChild); return el; }

// ---------------------------------------------------------------------------
// icons (24x24, stroke)
// ---------------------------------------------------------------------------
const P = {
  brand: 'M4 8h11a3 3 0 0 0 0-5.5h-1.5M4 12.5h16M4 17h9a2.5 2.5 0 0 1 0 5h-1',
  folder: 'M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z',
  cube: 'M12 2 3 7v10l9 5 9-5V7zM3 7l9 5 9-5M12 12v10',
  grid: 'M3 3h18v18H3zM3 9h18M3 15h18M9 3v18M15 3v18',
  flask: 'M9 3h6M10 3v6L4.5 18.5A2 2 0 0 0 6.2 21h11.6a2 2 0 0 0 1.7-2.5L14 9V3M7 15h10',
  boundary: 'M4 4h4M16 4h4v4M20 16v4h-4M8 20H4v-4M4 10v4M20 10v4M10 4h4M10 20h4',
  drop: 'M12 3s7 7.5 7 12a7 7 0 0 1-14 0c0-4.5 7-12 7-12z',
  sigma: 'M18 4H6l6 8-6 8h12',
  cpu: 'M6 6h12v12H6zM9 9h6v6H9zM9 2v4M15 2v4M9 18v4M15 18v4M2 9h4M2 15h4M18 9h4M18 15h4',
  clock: 'M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM12 7v5l3 2',
  layers: 'M12 3 2 8l10 5 10-5zM2 13l10 5 10-5M2 18l10 5 10-5',
  play: 'M7 4v16l13-8z',
  eye: 'M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12zM12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6z',
  eyeOff: 'M3 3l18 18M10.6 10.6a3 3 0 0 0 4.2 4.2M9.9 5.2A10.4 10.4 0 0 1 12 5c6.5 0 10 7 10 7a17 17 0 0 1-3.2 4.2M6.6 6.6A17 17 0 0 0 2 12s3.5 7 10 7a9.9 9.9 0 0 0 5.4-1.6',
  chart: 'M3 3v18h18M7 15l4-5 4 3 5-7',
  file: 'M14 3H6a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V9zM14 3v6h6',
  bug: 'M8 9V7a4 4 0 0 1 8 0v2M6 9h12v6a6 6 0 0 1-12 0zM12 9v12M3 13h3M18 13h3M4 7l2 2M20 7l-2 2M4 20l2.5-2M20 20l-2.5-2',
  gear: 'M12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6zM19.4 15a1.6 1.6 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.6 1.6 0 0 0-1.8-.3 1.6 1.6 0 0 0-1 1.5V21a2 2 0 0 1-4 0v-.1a1.6 1.6 0 0 0-1-1.5 1.6 1.6 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.6 1.6 0 0 0 .3-1.8 1.6 1.6 0 0 0-1.5-1H3a2 2 0 0 1 0-4h.1a1.6 1.6 0 0 0 1.5-1 1.6 1.6 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.6 1.6 0 0 0 1.8.3H9a1.6 1.6 0 0 0 1-1.5V3a2 2 0 0 1 4 0v.1a1.6 1.6 0 0 0 1 1.5 1.6 1.6 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.6 1.6 0 0 0-.3 1.8V9a1.6 1.6 0 0 0 1.5 1H21a2 2 0 0 1 0 4h-.1a1.6 1.6 0 0 0-1.5 1z',
  plus: 'M12 5v14M5 12h14',
  minus: 'M5 12h14',
  trash: 'M3 6h18M8 6V4h8v2M6 6l1 14h10l1-14',
  upload: 'M12 16V4M7 9l5-5 5 5M4 17v3h16v-3',
  download: 'M12 4v12M7 11l5 5 5-5M4 17v3h16v-3',
  refresh: 'M20 11a8 8 0 1 0-2.3 5.7M20 4v7h-7',
  check: 'M4 12l5 5L20 6',
  x: 'M6 6l12 12M18 6 6 18',
  alert: 'M12 3 2 20h20zM12 10v4M12 17v.5',
  info: 'M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM12 11v6M12 7.5v.5',
  errorc: 'M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM9 9l6 6M15 9l-6 6',
  chevR: 'M9 6l6 6-6 6',
  chevD: 'M6 9l6 6 6-6',
  chevU: 'M6 15l6-6 6 6',
  stop: 'M6 6h12v12H6z',
  pause: 'M7 5h3v14H7zM14 5h3v14h-3z',
  fit: 'M4 9V4h5M15 4h5v5M20 15v5h-5M9 20H4v-5',
  ruler: 'M3 17L17 3l4 4L7 21zM7 13l2 2M10 10l2 2M13 7l2 2',
  camera: 'M4 8h3l2-3h6l2 3h3v11H4zM12 17a4 4 0 1 0 0-8 4 4 0 0 0 0 8z',
  search: 'M11 18a7 7 0 1 0 0-14 7 7 0 0 0 0 14zM21 21l-5-5',
  external: 'M14 4h6v6M20 4l-9 9M18 14v6H4V6h6',
  copy: 'M9 9h11v11H9zM5 15H4V4h11v1',
  wand: 'M4 20 15 9M14 4v2M18 6h2M18 10v2M10 6H8M17 3l1 1M20 13l-1-1',
  target: 'M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM12 16a4 4 0 1 0 0-8 4 4 0 0 0 0 8zM12 2v3M12 19v3M2 12h3M19 12h3',
  scissors: 'M6 9a3 3 0 1 0 0-6 3 3 0 0 0 0 6zM6 21a3 3 0 1 0 0-6 3 3 0 0 0 0 6zM8.1 7.9 20 20M8.1 16.1 20 4',
  arrow: 'M5 12h14M13 6l6 6-6 6',
  wind: 'M3 8h11a3 3 0 1 0-3-3M3 12h15a3 3 0 1 1-3 3M3 16h7',
  home: 'M3 11 12 3l9 8v10h-6v-6H9v6H3z',
  save: 'M5 3h11l4 4v14H5zM8 3v6h8M8 21v-7h8v7',
  undo: 'M9 7 4 12l5 5M4 12h11a5 5 0 0 1 0 10h-2',
  list: 'M8 6h13M8 12h13M8 18h13M3 6h.5M3 12h.5M3 18h.5',
  terminal: 'M4 5h16v14H4zM7 9l3 3-3 3M12 15h5',
  mic: 'M12 2a3 3 0 0 0-3 3v7a3 3 0 0 0 6 0V5a3 3 0 0 0-3-3zM19 10v2a7 7 0 0 1-14 0v-2M12 19v3M8 22h8',
  code: 'M8 7l-5 5 5 5M16 7l5 5-5 5M14 4l-4 16',
  hammer: 'M14 6l4 4M12 8l6-6 4 4-6 6M13 9L3 19a1.4 1.4 0 0 0 2 2l10-10',
  lib: 'M4 4h4v16H4zM10 4h4v16h-4zM16 5l3.5-1 3 15-3.5 1z',
  sun: 'M12 17a5 5 0 1 0 0-10 5 5 0 0 0 0 10zM12 1v2M12 21v2M4.2 4.2l1.4 1.4M18.4 18.4l1.4 1.4M1 12h2M21 12h2M4.2 19.8l1.4-1.4M18.4 5.6l1.4-1.4',
  moon: 'M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8z',
  dots: 'M5 12h.5M12 12h.5M19 12h.5',
  box: 'M3 3h18v18H3z',
  sphere: 'M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM3 12c0 2 4 4 9 4s9-2 9-4',
  cylinder: 'M5 6c0-1.7 3.1-3 7-3s7 1.3 7 3v12c0 1.7-3.1 3-7 3s-7-1.3-7-3zM5 6c0 1.7 3.1 3 7 3s7-1.3 7-3',
  rocket: 'M5 15c-1.5 1.3-2 5-2 5s3.7-.5 5-2c.7-.8.7-2.1-.1-2.9a2.1 2.1 0 0 0-2.9-.1zM12 15l-3-3a22 22 0 0 1 2-4A13 13 0 0 1 22 2c0 2.7-.8 7.5-6 11a22 22 0 0 1-4 2zM9 12H4s.6-3 2-4c1.6-1.1 5 0 5 0M12 15v5s3-.6 4-2c1.1-1.6 0-5 0-5',
  link: 'M10 14a5 5 0 0 0 7 0l3-3a5 5 0 0 0-7-7l-1 1M14 10a5 5 0 0 0-7 0l-3 3a5 5 0 0 0 7 7l1-1',
  filter: 'M3 4h18l-7 9v6l-4 2v-8z',
  pin: 'M12 22s7-6.5 7-12a7 7 0 0 0-14 0c0 5.5 7 12 7 12zM12 12.5a2.5 2.5 0 1 0 0-5 2.5 2.5 0 0 0 0 5z',
  palette: 'M12 21a9 9 0 1 1 9-9c0 2.5-2 3-3.5 3H15a2 2 0 0 0-1.5 3.3A1.6 1.6 0 0 1 12 21zM7.5 11.5h.5M10.5 7.5h.5M15.5 8.5h.5',
  cad: 'M3 3h12v12H3zM9 9h12v12H9z',
  cone: 'M12 3 5 18c0 1.7 3.1 3 7 3s7-1.3 7-3zM5 18c0-1.7 3.1-3 7-3s7 1.3 7 3',
  torus: 'M12 18c5 0 9-2.7 9-6s-4-6-9-6-9 2.7-9 6 4 6 9 6zM8 12c0-1.1 1.8-2 4-2s4 .9 4 2-1.8 2-4 2-4-.9-4-2z',
  tube: 'M6 6c0-1.7 2.7-3 6-3s6 1.3 6 3v12c0 1.7-2.7 3-6 3s-6-1.3-6-3zM6 6c0 1.7 2.7 3 6 3s6-1.3 6-3M9.5 6c0 .6 1.1 1 2.5 1s2.5-.4 2.5-1-1.1-1-2.5-1-2.5.4-2.5 1z',
  wedge: 'M4 20h12L4 8zM4 8l5-4 11 12-4 4',
  airfoil: 'M3 12c0-2 3-3.5 8-3.5 4 0 7.5 1.5 10 3.5-2.5 1-6 1.5-10 1.5-5 0-8-.4-8-1.5z',
  pipe: 'M5 8h14M5 16h14M5 8c-1.1 0-2 1.8-2 4s.9 4 2 4M19 8c1.1 0 2 1.8 2 4s-.9 4-2 4-2-1.8-2-4 .9-4 2-4z',
  tee: 'M2 11h7V3h6v8h7M2 17h20M9 3h6',
  venturi: 'M2 7h5l4 3h2l4-3h5M2 17h5l4-3h2l4 3h5',
  heatsink: 'M3 20h18v-4H3zM5 16V6M9 16V6M13 16V6M17 16V6',
  transition: 'M3 8h4l10-3h4v14h-4L7 16H3z',
  manifold: 'M3 15h18v5H3zM6 15V5M10 15V5M14 15V5M18 15V5',
  coil: 'M6 5c0-1.5 12-1.5 12 0s-12 3-12 4.5 12 1.5 12 3-12 3-12 4.5 12 1.5 12 3',
  shell: 'M3 5l9-3 9 3v14l-9 3-9-3zM7 7.5l5-1.6 5 1.6v9l-5 1.6-5-1.6z',
  mirror: 'M12 3v18M4 7l5 5-5 5zM20 7l-5 5 5 5z',
  align: 'M4 3v18M8 6h12v4H8zM8 14h8v4H8z',
  extrude: 'M12 2v7M9 5l3-3 3 3M4 13l8 4 8-4-8-4zM4 13v4l8 4 8-4v-4',
  revolve: 'M12 2v20M4 12a8 3.5 0 1 0 16 0 8 3.5 0 1 0-16 0',
  pattern: 'M4 4h4v4H4zM10 4h4v4h-4zM16 4h4v4h-4zM4 10h4v4H4zM10 10h4v4h-4zM16 10h4v4h-4z',
  redo: 'M15 7l5 5-5 5M20 12H9a5 5 0 0 0 0 10h2',
  move: 'M12 3v18M3 12h18M12 3l-3 3M12 3l3 3M12 21l-3-3M12 21l3-3M3 12l3-3M3 12l3 3M21 12l-3-3M21 12l-3 3',
  // taslak (sketch) düzenleyicisi
  sketch: 'M2 18l10 4 10-4-10-4zM15 3l3 3-7 7H8v-3z',
  sweep: 'M5 19C5 11 10 6 18 6M3 19a2 2 0 1 0 4 0 2 2 0 1 0-4 0M16 6a2 2 0 1 0 4 0 2 2 0 1 0-4 0',
  loft: 'M3 19h8l2-3H5zM14 6a4 2 0 1 0 8 0 4 2 0 1 0-8 0M5 16l9-10M13 16l9-10',
  cursor: 'M6 3l13 8-6 1.5-3 6.5z',
  skLine: 'M5 19 19 5M3 17h4v4H3zM17 3h4v4h-4z',
  skArc: 'M4 18a8 8 0 0 1 16 0M3 17h2v2H3zM19 17h2v2h-2zM11 9h2v2h-2z',
  skArcC: 'M4 18a8 8 0 0 1 16 0M12 18h.01M12 18 6.5 12.5',
  skCircle: 'M12 20a8 8 0 1 0 0-16 8 8 0 0 0 0 16zM12 12h.01',
  skRect: 'M4 6h16v12H4z',
  skRectC: 'M4 6h16v12H4zM10 12h4M12 10v4',
  skPoly: 'M12 3l8 4.5v9L12 21l-8-4.5v-9z',
  skSlot: 'M8 8h8a4 4 0 0 1 0 8H8a4 4 0 0 1 0-8zM8 12h.01M16 12h.01',
  skEllipse: 'M12 18c5.5 0 9-2.7 9-6s-3.5-6-9-6-9 2.7-9 6 3.5 6 9 6zM12 12h.01',
  skSpline: 'M3 18c3-10 7-10 9-4s6 6 9-6',
  skPoint: 'M12 12h.01M8 8l8 8M16 8l-8 8',
  skFillet: 'M4 20V11a7 7 0 0 1 7-7h9',
  skChamfer: 'M4 20V10l6-6h10',
  skMirror: 'M12 3v2M12 9v2M12 15v2M12 21v-1M9 6 4 18h5zM15 6l5 12h-5z',
  skOffset: 'M3 3h18v18H3zM8 8h8v8H8z',
  skRotate: 'M20 12a8 8 0 1 1-2.3-5.7M20 4v5h-5',
  skCons: 'M4 20l3-3M9 15l3-3M14 10l3-3M19 5l1-1',
  skDim: 'M4 6v12M20 6v12M4 12h16M8 9l-4 3 4 3M16 9l4 3-4 3',
  skCH: 'M7 6v12M17 6v12M7 12h10',
  skCV: 'M6 6l6 12 6-12',
  skCCoin: 'M4 20l6-6M20 20l-6-6M12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6z',
  skCOn: 'M3 19a11 11 0 0 1 18 0M12 16.8a2.5 2.5 0 1 0 0-5 2.5 2.5 0 0 0 0 5z',
  skCPar: 'M5 19 13 5M11 19l8-14',
  skCPerp: 'M5 19h14M12 19V5M12 15h4v4',
  skCTan: 'M3 5h18M12 5a6 6 0 1 0 0 12 6 6 0 0 0 0-12z',
  skCEq: 'M5 9h14M5 15h14',
  skCConc: 'M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM12 16a4 4 0 1 0 0-8 4 4 0 0 0 0 8z',
  skCMid: 'M3 18h18M12 8l4 6H8z',
  skCSym: 'M12 3v18M3 8l5 4-5 4M21 8l-5 4 5 4',
  skCFix: 'M7 11V8a5 5 0 0 1 10 0v3M5 11h14v9H5zM12 14v3',
};

export function icon(name, size = 16, cls = '') {
  const ns = 'http://www.w3.org/2000/svg';
  const svg = document.createElementNS(ns, 'svg');
  svg.setAttribute('viewBox', '0 0 24 24');
  svg.setAttribute('width', size);
  svg.setAttribute('height', size);
  svg.setAttribute('fill', 'none');
  svg.setAttribute('stroke', 'currentColor');
  svg.setAttribute('stroke-width', '1.5');
  svg.setAttribute('stroke-linecap', 'round');
  svg.setAttribute('stroke-linejoin', 'round');
  svg.setAttribute('class', 'ico ' + cls);
  const p = document.createElementNS(ns, 'path');
  p.setAttribute('d', P[name] || P.dots);
  svg.appendChild(p);
  return svg;
}

// ---------------------------------------------------------------------------
// buttons & misc
// ---------------------------------------------------------------------------
export function btn(label, onClick, opts = {}) {
  const b = h('button.btn', { type: 'button', title: opts.title || '', class: opts.cls || '', disabled: opts.disabled });
  if (opts.icon) b.appendChild(icon(opts.icon, opts.iconSize || 15));
  if (label) b.appendChild(h('span', label));
  if (opts.primary) b.classList.add('primary');
  if (opts.danger) b.classList.add('danger');
  if (opts.ghost) b.classList.add('ghost');
  if (opts.small) b.classList.add('sm');
  b.addEventListener('click', async (e) => {
    if (b.classList.contains('busy')) return;
    const r = onClick && onClick(e);
    if (r && typeof r.then === 'function') {
      b.classList.add('busy');
      try { await r; } catch (err) { toast(err.message || String(err), 'error'); } finally { b.classList.remove('busy'); }
    }
  });
  return b;
}

export function iconBtn(name, title, onClick, opts = {}) {
  const { cls = '', size = 16, ...rest } = opts;
  return btn('', onClick, { ...rest, icon: name, title, cls: 'icon-btn ' + cls, iconSize: size });
}

export function badge(text, kind = '') { return h('span.badge', { class: kind }, text); }

export function kbd(text) { return h('kbd', text); }

// ---------------------------------------------------------------------------
// toast
// ---------------------------------------------------------------------------
let toastHost = null;
export function toast(msg, kind = 'info', ms = 4000) {
  if (!toastHost) { toastHost = h('div.toasts'); document.body.appendChild(toastHost); }
  const ic = { error: 'errorc', warn: 'alert', ok: 'check', info: 'info' }[kind] || 'info';
  const t = h('div.toast', { class: kind }, icon(ic, 16), h('div.toast-msg', msg));
  t.addEventListener('click', () => t.remove());
  toastHost.appendChild(t);
  setTimeout(() => { t.classList.add('out'); setTimeout(() => t.remove(), 300); }, ms);
  return t;
}

// ---------------------------------------------------------------------------
// modal
// ---------------------------------------------------------------------------
export function modal({ title, body, actions = [], wide = false, onClose, width }) {
  const back = h('div.modal-back');
  const box = h('div.modal', { class: wide ? 'wide' : '', style: width ? { width } : null });
  const close = () => { back.remove(); document.removeEventListener('keydown', onKey); onClose && onClose(); };
  const onKey = (e) => { if (e.key === 'Escape') close(); };
  document.addEventListener('keydown', onKey);
  box.appendChild(h('div.modal-head', h('div.modal-title', title || ''), iconBtn('x', 'Kapat', close)));
  const b = h('div.modal-body');
  if (body) append(b, [body]);
  box.appendChild(b);
  if (actions.length) {
    const foot = h('div.modal-foot');
    for (const a of actions) {
      foot.appendChild(btn(a.label, async () => {
        const r = a.onClick ? await a.onClick() : undefined;
        if (r !== false) close();
      }, { primary: a.primary, danger: a.danger, icon: a.icon }));
    }
    box.appendChild(foot);
  }
  back.appendChild(box);
  back.addEventListener('mousedown', (e) => { if (e.target === back) close(); });
  document.body.appendChild(back);
  setTimeout(() => { const f = box.querySelector('input,select,textarea'); f && f.focus(); }, 30);
  return { close, body: b, box };
}

export function confirmDialog(message, { title = 'Onay', ok = 'Tamam', danger = false } = {}) {
  return new Promise((resolve) => {
    let done = false;
    modal({
      title, body: h('p.confirm-msg', message),
      actions: [
        { label: 'Vazgeç', onClick: () => { done = true; resolve(false); } },
        { label: ok, primary: !danger, danger, onClick: () => { done = true; resolve(true); } },
      ],
      onClose: () => { if (!done) resolve(false); },
    });
  });
}

export function promptDialog(message, def = '', { title = 'Girdi' } = {}) {
  return new Promise((resolve) => {
    const inp = h('input.inp', { value: def });
    let done = false;
    const m = modal({
      title, body: h('div', h('p', message), inp),
      actions: [
        { label: 'Vazgeç', onClick: () => { done = true; resolve(null); } },
        { label: 'Tamam', primary: true, onClick: () => { done = true; resolve(inp.value); } },
      ],
      onClose: () => { if (!done) resolve(null); },
    });
    inp.addEventListener('keydown', (e) => { if (e.key === 'Enter') { done = true; resolve(inp.value); m.close(); } });
  });
}

// ---------------------------------------------------------------------------
// layout pieces
// ---------------------------------------------------------------------------
export function section(title, opts = {}, ...kids) {
  const open = opts.open !== false;
  const sec = h('section.sec', { class: (opts.cls || '') + (open ? ' open' : ''), dataset: opts.id ? { sec: opts.id } : null });
  const head = h('div.sec-head', icon('chevD', 14, 'chev'), h('span.sec-title', title));
  if (opts.badge) head.appendChild(opts.badge);
  const acts = h('div.sec-actions');
  for (const a of opts.actions || []) acts.appendChild(a);
  head.appendChild(acts);
  head.addEventListener('click', (e) => {
    if (e.target.closest('.sec-actions')) return;
    sec.classList.toggle('open');
  });
  const body = h('div.sec-body');
  append(body, kids);
  sec.append(head, body);
  sec.body = body;
  return sec;
}

export function tabs(items, active, onChange, cls = '') {
  const bar = h('div.tabs', { class: cls });
  for (const it of items) {
    const t = h('button.tab', { type: 'button', class: it.id === active ? 'active' : '', title: it.title || '' },
      it.icon ? icon(it.icon, 14) : null, h('span', it.label), it.badge ? it.badge : null);
    t.addEventListener('click', () => {
      for (const x of bar.children) x.classList.remove('active');
      t.classList.add('active');
      onChange(it.id);
    });
    bar.appendChild(t);
  }
  return bar;
}

/** Labeled form row. */
export function row(label, control, help, opts = {}) {
  const r = h('label.row', { class: opts.cls || '', title: opts.title || '' },
    h('span.row-label', label, opts.unit ? h('span.unit', opts.unit) : null),
    h('span.row-ctl', control));
  if (help) {
    const hb = h('span.help', { tabindex: 0 }, '?');
    hb.appendChild(h('span.help-pop', help));
    r.querySelector('.row-label').appendChild(hb);
  }
  if (opts.focus) r.dataset.focus = opts.focus;
  return r;
}

export function input(value, onChange, opts = {}) {
  const el = h('input.inp', { value: value ?? '', placeholder: opts.placeholder || '', type: opts.type || 'text',
    spellcheck: false, class: opts.cls || '', list: opts.list || null, step: opts.step || 'any' });
  if (opts.list) el.setAttribute('list', opts.list);
  let last = el.value;
  const commit = () => { if (el.value !== last) { last = el.value; onChange && onChange(el.value); } };
  el.addEventListener('change', commit);
  el.addEventListener('keydown', (e) => { if (e.key === 'Enter') { commit(); el.blur(); } });
  if (opts.live) el.addEventListener('input', debounce(commit, opts.live === true ? 500 : opts.live));
  return el;
}

export function select(options, value, onChange, opts = {}) {
  const el = h('select.inp', { class: opts.cls || '' });
  let found = false;
  for (const o of options) {
    const [v, lab, title] = Array.isArray(o) ? o : [o, o];
    const op = h('option', { value: v, title: title || '' }, lab);
    if (String(v) === String(value)) { op.selected = true; found = true; }
    el.appendChild(op);
  }
  if (!found && value !== undefined && value !== null && value !== '') {
    const op = h('option', { value }, value + ' (özel)');
    op.selected = true;
    el.insertBefore(op, el.firstChild);
  }
  if (!found && (value === undefined || value === null || value === '') && opts.placeholder) {
    const op = h('option', { value: '' }, opts.placeholder);
    op.selected = true;
    el.insertBefore(op, el.firstChild);
  }
  el.addEventListener('change', () => onChange && onChange(el.value));
  return el;
}

const TRUE_WORDS = ['yes', 'true', 'on', 'y', '1'];
export function isTrue(v) { return TRUE_WORDS.includes(String(v).toLowerCase()); }

export function toggle(value, onChange, opts = {}) {
  const el = h('button.toggle', { type: 'button', class: isTrue(value) ? 'on' : '', title: opts.title || '' }, h('span.knob'));
  el.addEventListener('click', () => {
    const on = !el.classList.contains('on');
    el.classList.toggle('on', on);
    onChange && onChange(on);
  });
  return el;
}

export function vecInput(value, onChange, opts = {}) {
  const parts = parseVec(value);
  const wrap = h('span.vec');
  const ins = [0, 1, 2].map((i) => {
    const e = h('input.inp.vec-c', { value: parts[i] ?? '', placeholder: 'xyz'[i], spellcheck: false });
    e.addEventListener('change', () => onChange && onChange(`(${ins.map((x) => x.value.trim() || '0').join(' ')})`));
    e.addEventListener('keydown', (ev) => { if (ev.key === 'Enter') e.blur(); });
    return e;
  });
  ins.forEach((e) => wrap.appendChild(e));
  wrap.setValue = (v) => { const p = parseVec(v); ins.forEach((e, i) => { e.value = p[i] ?? ''; }); };
  return wrap;
}

export function parseVec(v) {
  if (Array.isArray(v)) return v.map(String);
  const m = String(v ?? '').replace(/uniform/, '').match(/-?[\d.]+(?:e[-+]?\d+)?/gi);
  return m ? m.slice(0, 3) : ['', '', ''];
}

export function splitter(el, { axis = 'x', onMove, onEnd }) {
  el.addEventListener('pointerdown', (e) => {
    e.preventDefault();
    el.setPointerCapture(e.pointerId);
    const start = axis === 'x' ? e.clientX : e.clientY;
    document.body.classList.add('resizing', axis === 'x' ? 'rx' : 'ry');
    const move = (ev) => onMove((axis === 'x' ? ev.clientX : ev.clientY) - start, ev);
    const up = () => {
      el.removeEventListener('pointermove', move);
      el.removeEventListener('pointerup', up);
      document.body.classList.remove('resizing', 'rx', 'ry');
      onEnd && onEnd();
    };
    el.addEventListener('pointermove', move);
    el.addEventListener('pointerup', up);
  });
}

/**
 * Açılır menü. Öğeler: { label, icon, hint, title, disabled, danger, onClick }, '-' ayırıcı, { header } grup başlığı
 * (sonraki öğeler bir sonraki başlığa kadar o grupta kalır). opts.cols: gruplar iki sütuna dizilir.
 */
export function menu(anchor, items, opts = {}) {
  document.querySelectorAll('.menu').forEach((m) => m.remove());
  const m = h('div.menu', { class: opts.cols ? 'cols' : '' });
  let grp = m;
  for (const it of items) {
    if (!it) continue;
    if (it === '-') { grp.appendChild(h('div.menu-sep')); continue; }
    if (it.header) { grp = h('div.menu-grp', h('div.menu-head', it.header)); m.appendChild(grp); continue; }
    const r = h('button.menu-item', { type: 'button', disabled: it.disabled, class: it.danger ? 'danger' : '', title: it.title || '' },
      it.icon ? icon(it.icon, 14) : h('span.ico-sp'), h('span', it.label), it.hint ? h('span.menu-hint', it.hint) : null);
    r.addEventListener('click', () => { m.remove(); it.onClick && it.onClick(); });
    grp.appendChild(r);
  }
  if (opts.cols) {
    // iki sütun: gruplar sırası bozulmadan, satır sayısı en dengeli olacak yerden bölünür (uzun menü dikey kayar)
    const grps = [...m.children];
    const size = grps.map((g) => g.children.length);
    const total = size.reduce((a, b) => a + b, 0);
    let k = 0, acc = 0, best = Infinity;
    for (let i = 0; i <= grps.length; i++) {
      const worst = Math.max(acc, total - acc);
      if (worst < best) { best = worst; k = i; }
      if (i < grps.length) acc += size[i];
    }
    const c1 = h('div.menu-col'), c2 = h('div.menu-col');
    grps.forEach((g, i) => (i < k ? c1 : c2).appendChild(g));
    m.append(c1, c2);
  }
  document.body.appendChild(m);
  const r = anchor.getBoundingClientRect();
  const mw = m.offsetWidth;
  const mh = m.offsetHeight;
  m.style.left = Math.max(8, Math.min(r.left, window.innerWidth - mw - 8)) + 'px';
  const top = r.bottom + mh + 4 > window.innerHeight ? r.top - mh - 4 : r.bottom + 4;
  m.style.top = Math.max(8, Math.min(top, window.innerHeight - mh - 8)) + 'px';
  setTimeout(() => {
    const done = () => { m.remove(); document.removeEventListener('mousedown', off); document.removeEventListener('keydown', key, true); };
    const off = (e) => { if (!m.contains(e.target)) done(); };
    // Esc closes the menu only (not the panel's own Esc action); a menu already gone just drops its listeners
    const key = (e) => { if (!m.isConnected) done(); else if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); done(); } };
    document.addEventListener('mousedown', off);
    document.addEventListener('keydown', key, true);
  }, 0);
  return m;
}

// ---------------------------------------------------------------------------
// formatting
// ---------------------------------------------------------------------------
export function debounce(fn, ms = 300) {
  let t = null;
  const d = (...a) => { clearTimeout(t); t = setTimeout(() => fn(...a), ms); };
  d.flush = (...a) => { clearTimeout(t); fn(...a); };
  return d;
}

export function fmt(v, digits = 4) {
  if (v === null || v === undefined || Number.isNaN(v)) return '—';
  if (typeof v !== 'number') return String(v);
  const a = Math.abs(v);
  if (a !== 0 && (a < 1e-3 || a >= 1e6)) return v.toExponential(Math.max(0, digits - 2)).replace('e+', 'e');
  return Number(v.toPrecision(digits)).toString();
}

export function bytes(n) {
  if (n < 1024) return n + ' B';
  if (n < 1048576) return (n / 1024).toFixed(1) + ' KB';
  if (n < 1073741824) return (n / 1048576).toFixed(1) + ' MB';
  return (n / 1073741824).toFixed(2) + ' GB';
}

export function ago(ts) {
  const s = Date.now() / 1000 - ts;
  if (s < 60) return 'az önce';
  if (s < 3600) return Math.floor(s / 60) + ' dk önce';
  if (s < 86400) return Math.floor(s / 3600) + ' sa önce';
  return Math.floor(s / 86400) + ' gün önce';
}

export function duration(sec) {
  if (sec == null || !isFinite(sec)) return '—';
  if (sec < 60) return sec.toFixed(1) + ' s';
  const m = Math.floor(sec / 60);
  if (m < 60) return `${m} dk ${Math.round(sec % 60)} s`;
  return `${Math.floor(m / 60)} sa ${m % 60} dk`;
}

/** Progress of a job in percent from its time window, or null. A window of zero length (a post-processing run at a
 * single time: startTime = endTime) counts as done once that time is reached, instead of 0/0 = NaN. */
export function jobPercent(j) {
  if (!j || j.lastTime == null || !j.endTime) return null;
  const t0 = j.startTime || 0, span = j.endTime - t0;
  if (!(span > 0)) return j.lastTime >= j.endTime ? 100 : 0;
  const p = ((j.lastTime - t0) / span) * 100;
  return isFinite(p) ? Math.min(100, Math.max(0, p)) : null;
}

export function unq(s) { return typeof s === 'string' ? s.replace(/^"(.*)"$/, '$1') : s; }

export function flash(el) {
  if (!el) return;
  el.scrollIntoView({ block: 'center', behavior: 'smooth' });
  el.classList.remove('flash');
  void el.offsetWidth;
  el.classList.add('flash');
}

export function empty(msg, iconName = 'info', action) {
  return h('div.empty', icon(iconName, 28), h('div', msg), action || null);
}

export function spinner() { return h('span.spinner'); }
