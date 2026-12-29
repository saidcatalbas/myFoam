// myFoam — Rehber: adım adım tanıtım katmanı. Bir öğeyi vurgular (çevresi karartılır) ve yanında açıklama gösterir
// (başlık, metin, Geri / İleri / Kapat). Panellere gidebilir (navigate), öğenin görünmesini bekler; zaman aşımında adım
// açıklamasıyla ortada, bir notla gösterilir — tur asla kırılmaz. İçerik: tours.js. İlerleme localStorage'da.
// Tur yalnızca gösterir: vurgulanan öğe tıklanabilir kalır, ama tur hiçbir işlemi kendisi yapmaz.
import { h, icon, btn, menu, toast, clear } from './ui.js';
import { S } from './store.js';
import { navigate } from './actions.js';
import { t } from './i18n.js';
import { TOURS } from './tours.js';

const KEY = 'myfoam.tours';            // { [tourId]: { step, done, at } }
const OFFER_KEY = 'myfoam.tour.offered';
const WAIT_MS = 4000;                  // a target that does not appear in this time is skipped (with a note)
const PREFER_MS = 1500;                // fallback targets are accepted only after this
const POLL_MS = 100;

const R = { tour: null, i: -1, el: null, spec: null, specs: [], hole: null, pop: null, tick: null, gen: 0, log: [], status: null };
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const clamp = (v, a, b) => Math.max(a, Math.min(b, v));

// ---------------------------------------------------------------------------
// progress
function loadProgress() {
  try { return JSON.parse(localStorage.getItem(KEY) || '{}') || {}; } catch { return {}; }
}
function saveProgress(p) {
  try { localStorage.setItem(KEY, JSON.stringify(p)); } catch { /* storage blocked */ }
}
function setProgress(id, v) {
  const p = loadProgress();
  p[id] = { ...(p[id] || {}), ...v, at: Date.now() };
  saveProgress(p);
}
export function tourProgress(id) { return loadProgress()[id] || null; }
export function tourList() { return TOURS.map((x) => ({ id: x.id, title: x.title, desc: x.desc, steps: x.steps.length, progress: tourProgress(x.id) })); }

// ---------------------------------------------------------------------------
// public API
export async function startTour(id, { step = null, resume = false } = {}) {
  const tour = TOURS.find((x) => x.id === id);
  if (!tour) throw new Error(`Rehber bulunamadı: ${id}`);
  stopTour();
  document.querySelectorAll('.toast .tour-offer').forEach((x) => x.closest('.toast').remove());   // the offer is answered
  R.tour = tour;
  R.log = [];
  mount();
  let i = Number.isInteger(step) ? step : 0;
  if (resume) {
    const p = tourProgress(id);
    if (p && !p.done && p.step > 0 && p.step < tour.steps.length) i = p.step;
  }
  await show(clamp(i, 0, tour.steps.length - 1));
}

export function stopTour() {
  R.gen++;
  if (R.tick) clearInterval(R.tick);
  R.tick = null;
  if (R.hole) R.hole.remove();
  if (R.pop) R.pop.remove();
  R.hole = R.pop = R.el = R.spec = null;
  window.removeEventListener('resize', place);
  document.removeEventListener('scroll', onScroll, true);
  document.removeEventListener('keydown', onKey);
  R.tour = null;
  R.i = -1;
}

export async function next() {
  if (!R.tour) return;
  if (R.i >= R.tour.steps.length - 1) { finish(); return; }
  await show(R.i + 1);
}

export async function prev() {
  if (!R.tour || R.i <= 0) return;
  await show(R.i - 1);
}

/** State for tests and debugging: current tour/step and what happened to each step shown (found / skipped / info). */
export function tourStatus() {
  return { tour: R.tour ? R.tour.id : null, index: R.i, total: R.tour ? R.tour.steps.length : 0, status: R.status,
    step: R.log[R.i] || null, log: R.log.filter(Boolean).map((x) => ({ ...x })) };
}

function finish() {
  const tour = R.tour;
  setProgress(tour.id, { step: tour.steps.length - 1, done: true });
  stopTour();
  toast(`Rehber tamamlandı: ${tour.title}`, 'ok', 3500);
}

// ---------------------------------------------------------------------------
// overlay
function mount() {
  R.hole = h('div.tour-hole', { 'aria-hidden': 'true' });
  R.pop = h('div.tour-pop', { role: 'dialog', 'aria-live': 'polite' });
  document.body.append(R.hole, R.pop);
  window.addEventListener('resize', place);
  document.addEventListener('scroll', onScroll, true);
  document.addEventListener('keydown', onKey);
  R.tick = setInterval(track, 250);
}

function onScroll() { place(); }

function onKey(e) {
  if (!R.tour) return;
  const tg = e.target;
  if (tg && tg.closest && tg.closest('input,textarea,select,[contenteditable="true"],.ed-root')) return;
  if (document.querySelector('.modal-back')) return;          // an open dialog owns the keyboard
  if (e.key === 'Escape') stopTour();
  else if (e.key === 'ArrowRight') { e.preventDefault(); next(); }
  else if (e.key === 'ArrowLeft') { e.preventDefault(); prev(); }
}

/** Follow the target: panels re-render (a new element replaces the old one), sections scroll, dialogs open. */
function track() {
  if (!R.tour) return;
  if (R.el && !R.el.isConnected && R.spec) R.el = resolve(R.spec);
  place();
}

async function show(i) {
  const gen = ++R.gen;
  const tour = R.tour;
  const step = tour.steps[i];
  R.i = i;
  R.el = null;
  R.spec = null;
  R.status = 'wait';
  setProgress(tour.id, { step: i, done: false });
  R.specs = step.target ? (Array.isArray(step.target) ? step.target : [step.target]) : [];
  draw(step, R.specs.length ? 'wait' : 'info');
  place();
  if (step.panel && (S.panel !== step.panel || step.focus)) {
    try { navigate(step.panel, step.focus || null); } catch (e) { console.warn('rehber: panel açılamadı', e); }
  }
  const el = R.specs.length ? await waitFor(R.specs, gen) : null;
  if (gen !== R.gen) return;
  const status = !R.specs.length ? 'info' : el ? 'found' : 'skipped';
  R.el = el;
  R.status = status;
  R.log[i] = { index: i, title: step.title, status, target: R.spec ? describe(R.spec) : null, fallback: !!R.spec && R.specs.indexOf(R.spec) > 0 };
  draw(step, status);
  if (el && !el.closest('#topbar, #nav')) {
    try { el.scrollIntoView({ block: 'nearest', inline: 'nearest' }); } catch { /* detached */ }
  }
  place();
}

async function waitFor(specs, gen) {
  const t0 = performance.now();
  for (;;) {
    if (gen !== R.gen) return null;
    const dt = performance.now() - t0;
    for (let k = 0; k < specs.length; k++) {
      if (k > 0 && dt < PREFER_MS) break;
      const el = resolve(specs[k]);
      if (el) { R.spec = specs[k]; return el; }
    }
    if (dt > WAIT_MS) return null;
    await sleep(POLL_MS);
  }
}

const norm = (s) => String(s || '').replace(/\s+/g, ' ').trim();

function textHas(el, text, exact) {
  const s = norm(el.textContent);
  const want = [norm(text), norm(t(text))];
  return want.some((w) => w && (exact ? s === w : s.includes(w)));
}

function visible(el) {
  if (!el || !el.isConnected || el.closest('[hidden]')) return false;
  const r = el.getBoundingClientRect();
  return r.width > 1 && r.height > 1;
}

/** Collapsed sections around the target are opened (as "Git" links of the diagnostics do). */
function openSections(el) {
  let p = el.closest('.sec');
  while (p) {
    p.classList.add('open');
    p = p.parentElement && p.parentElement.closest('.sec');
  }
}

function resolve(spec) {
  const sp = typeof spec === 'string' ? { sel: spec } : spec;
  let scope = document;
  if (sp.in) { scope = document.querySelector(sp.in); if (!scope) return null; }
  let list;
  try { list = [...scope.querySelectorAll(sp.sel)]; } catch { return null; }
  if (sp.text) list = list.filter((e) => textHas(e, sp.text, sp.exact));
  for (let e of list) {
    if (e.closest('.tour-pop')) continue;
    if (sp.up) e = e.closest(sp.up) || e;
    if (!e.isConnected || e.closest('[hidden]')) continue;
    if (sp.open !== false) openSections(e);
    if (visible(e)) return e;
  }
  return null;
}

function describe(spec) {
  const sp = typeof spec === 'string' ? { sel: spec } : spec;
  return sp.text ? `${sp.sel} «${sp.text}»` : sp.sel;
}

function paras(text) {
  return String(text || '').split('\n').filter((x) => x.trim()).map((x) => h('p.tour-text', x));
}

function draw(step, status) {
  if (!R.pop) return;
  const tour = R.tour;
  const n = tour.steps.length;
  const i = R.i;
  const last = i === n - 1;
  clear(R.pop);
  R.pop.dataset.status = status;
  R.pop.append(
    h('div.tour-head',
      h('span.tour-count', `${i + 1} / ${n}`), h('span.tour-name', tour.title),
      h('button.tour-x', { type: 'button', title: 'Rehberi kapat', onclick: () => stopTour() }, icon('x', 14))),
    h('div.tour-bar', h('div', { style: { width: `${((i + 1) / n) * 100}%` } })),
    h('div.tour-title', step.title),
    ...paras(step.text),
    status === 'wait' ? h('div.tour-wait', h('span.spinner'), h('span', 'Gösterilecek öğe aranıyor…')) : null,
    status === 'skipped' ? h('div.tour-note', icon('alert', 14),
      h('span', step.missing || 'Bu adımın gösterdiği öğe şu an ekranda yok (ör. önce bir vaka açmak ya da önceki adımı tamamlamak gerekebilir). Açıklamayı okuyup devam edebilirsiniz.')) : null,
    // the preferred target is missing and a fallback (usually the menu item) is shown: say why, if the step says it
    status === 'found' && step.missing && R.spec && R.specs.indexOf(R.spec) > 0 ? h('div.tour-note', icon('alert', 14), h('span', step.missing)) : null,
    h('div.tour-foot',
      btn('Geri', () => prev(), { small: true, disabled: i === 0, cls: 'tour-prev' }),
      h('span.grow'),
      btn('Kapat', () => stopTour(), { small: true, ghost: true, cls: 'tour-close' }),
      btn(last ? 'Bitir' : 'İleri', () => next(), { small: true, primary: true, icon: last ? 'check' : 'chevR', cls: 'tour-next' })),
  );
}

function hideHole() { if (R.hole) R.hole.style.display = 'none'; }

function place() {
  if (!R.pop || !R.tour) return;
  const el = R.el && visible(R.el) ? R.el : null;
  const modal = document.querySelector('.modal-back');
  const inModal = el && modal && modal.contains(el);
  R.hole.style.zIndex = inModal ? '950' : '';      // above the dialog backdrop when the target is inside the dialog
  if (!el || (modal && !inModal)) {
    // nothing to point at (or a dialog covers it): centred callout, docked in a corner while a dialog is open
    hideHole();
    R.pop.classList.toggle('dock', !!modal);
    R.pop.classList.toggle('center', !modal);
    R.pop.style.left = '';
    R.pop.style.top = '';
    return;
  }
  R.pop.classList.remove('center', 'dock');
  const r = el.getBoundingClientRect();
  const vw = window.innerWidth;
  const vh = window.innerHeight;
  const pad = 4;
  const x0 = clamp(r.left - pad, 2, vw - 2);
  const y0 = clamp(r.top - pad, 2, vh - 2);
  const x1 = clamp(r.right + pad, 2, vw - 2);
  const y1 = clamp(r.bottom + pad, 2, vh - 2);
  Object.assign(R.hole.style, { display: 'block', left: `${x0}px`, top: `${y0}px`, width: `${Math.max(0, x1 - x0)}px`, height: `${Math.max(0, y1 - y0)}px` });
  const pw = R.pop.offsetWidth;
  const ph = R.pop.offsetHeight;
  const gap = 12;
  const fits = { bottom: y1 + gap + ph < vh - 4, top: y0 - gap - ph > 4, right: x1 + gap + pw < vw - 4, left: x0 - gap - pw > 4 };
  const step = R.tour.steps[R.i] || {};
  const side = [step.side, 'bottom', 'right', 'top', 'left'].filter(Boolean).find((s) => fits[s]);
  let left;
  let top;
  if (side === 'bottom' || side === 'top') {
    left = (x0 + x1) / 2 - pw / 2;
    top = side === 'bottom' ? y1 + gap : y0 - gap - ph;
  } else if (side === 'right' || side === 'left') {
    top = (y0 + y1) / 2 - ph / 2;
    left = side === 'right' ? x1 + gap : x0 - gap - pw;
  } else {                       // a large target (3D view): inside it, at the bottom
    left = (x0 + x1) / 2 - pw / 2;
    top = y1 - ph - 16;
  }
  R.pop.style.left = `${clamp(left, 8, vw - pw - 8)}px`;
  R.pop.style.top = `${clamp(top, 8, vh - ph - 8)}px`;
  R.pop.dataset.side = side || 'inside';
}

// ---------------------------------------------------------------------------
// top bar button, tour menu, first-launch offer
let offerChecked = false;

function compass(size = 15) {
  const ns = 'http://www.w3.org/2000/svg';
  const svg = document.createElementNS(ns, 'svg');
  for (const [k, v] of Object.entries({ viewBox: '0 0 24 24', width: size, height: size, fill: 'none', stroke: 'currentColor',
    'stroke-width': '1.5', 'stroke-linecap': 'round', 'stroke-linejoin': 'round', class: 'ico' })) svg.setAttribute(k, v);
  const p = document.createElementNS(ns, 'path');
  p.setAttribute('d', 'M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM15.5 8.5l-2 5-5 2 2-5z');
  svg.appendChild(p);
  return svg;
}

/** "Rehber" button of the top bar: opens the tour menu. */
export function tourButton() {
  const b = h('button.btn.sm.ghost.tour-btn', { type: 'button', title: 'Rehber: adım adım tanıtım turları' }, compass(), h('span', 'Rehber'));
  b.addEventListener('click', () => openTourMenu(b));
  if (!offerChecked) { offerChecked = true; setTimeout(maybeOffer, 2500); }
  return b;
}

export function openTourMenu(anchor) {
  const items = TOURS.map((tr) => {
    const p = tourProgress(tr.id);
    const n = tr.steps.length;
    const partial = p && !p.done && p.step > 0;
    return { label: tr.title, icon: p && p.done ? 'check' : 'play',
      hint: p && p.done ? 'tamamlandı' : partial ? `devam: adım ${p.step + 1}/${n}` : `${n} adım`,
      onClick: () => startTour(tr.id, { resume: !!partial }) };
  });
  if (Object.keys(loadProgress()).length) {
    items.push('-', { label: 'Rehber ilerlemesini sıfırla', icon: 'refresh', onClick: () => { saveProgress({}); toast('Rehber ilerlemesi sıfırlandı', 'ok', 2500); } });
  }
  menu(anchor, items);
}

function maybeOffer() {
  try {
    if (localStorage.getItem(OFFER_KEY)) return;
    localStorage.setItem(OFFER_KEY, String(Date.now()));
  } catch { return; }
  if (R.tour || Object.keys(loadProgress()).length) return;
  toast(h('span.tour-offer', h('span', 'myFoam\'da yeni misiniz? Rehberi başlat?'), ' ',
    h('a', { href: '#', onclick: (e) => { e.preventDefault(); startTour('first'); } }, 'Başlat'), ' · ',
    h('a', { href: '#', onclick: (e) => e.preventDefault() }, 'Şimdi değil')), 'info', 15000);
}
