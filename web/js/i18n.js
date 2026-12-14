// myFoam — interface language. The source text of the UI (and of server messages) is Turkish; other languages come
// from web/js/i18n/<lang>.json (built by tools/i18n: exact strings + patterns with {0} placeholders). A language
// other than English falls back to English for strings it doesn't have yet.
// Translations are applied to the live DOM: text nodes and title/placeholder/aria-label attributes are translated
// as they appear (MutationObserver), and restored when switching back to Turkish. No page reload is needed.

const KEY = 'myfoam.lang';
const ATTRS = ['title', 'placeholder', 'aria-label'];
// user content, code and logs are never translated
const SKIP = 'textarea, script, style, pre, code, [contenteditable="true"], .ed-root, .lv-root, .console-body, [data-i18n-skip]';
const TR_LETTERS = /[çğıöşüÇĞİÖŞÜ]/;
const HAS_LETTER = /[A-Za-zçğıöşüÇĞİÖŞÜ]/;

/** Interface languages: code, own name, number/date locale. */
export const LANGS = [
  { id: 'tr', name: 'Türkçe', locale: 'tr-TR' },
  { id: 'en', name: 'English', locale: 'en-US' },
  { id: 'de', name: 'Deutsch', locale: 'de-DE' },
  { id: 'es', name: 'Español', locale: 'es-ES' },
  { id: 'zh', name: '中文', locale: 'zh-CN' },
];
const known = (l) => LANGS.some((x) => x.id === l);

let lang = 'tr';
try { const l = localStorage.getItem(KEY); lang = known(l) ? l : 'tr'; } catch { /* storage blocked */ }
let loaded = null;         // language whose dictionary is in exact/patterns

let exact = null;          // Map  turkish -> english
let patterns = [];         // [{ re, order, dst }]
let byWord = new Map();    // literal word -> [pattern]
let fragments = [];        // long exact entries for in-sentence replacement (string concatenations)
let observer = null;
const textState = new WeakMap();   // Text -> { o: original, t: translated }
const attrState = new WeakMap();   // Element -> { [attr]: { o, t } }

export function getLang() { return lang; }
export function locale() { return (LANGS.find((x) => x.id === lang) || LANGS[0]).locale; }
globalThis.mfLocale = locale;

const esc = (s) => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
const words = (s) => (s.toLocaleLowerCase('tr').match(/[\p{L}]{3,}/gu) || []);

async function fetchDict(l) {
  const r = await fetch(`/js/i18n/${l}.json`, { cache: 'no-cache' });
  if (!r.ok) throw new Error(`${l}.json: HTTP ${r.status}`);
  return r.json();
}

async function loadDict(l) {
  if (loaded === l && exact) return;
  // the language's own entries first, English for whatever it doesn't have yet
  const dicts = [await fetchDict(l)];
  if (l !== 'en') { try { dicts.push(await fetchDict('en')); } catch { /* English is optional here */ } }
  const j = { exact: {}, patterns: [] };
  for (const d of dicts.slice().reverse()) Object.assign(j.exact, d.exact || {});
  for (const d of dicts) j.patterns.push(...(d.patterns || []));
  // letters that are Turkish but not part of the target language (German has ö/ü, Spanish ü)
  TR_ALL = { de: /[çğışÇĞİŞ]/g, es: /[çğıöşÇĞİÖŞ]/g }[l] || /[çğıöşüÇĞİÖŞÜ]/g;
  cache.clear();
  loaded = l;
  exact = new Map(Object.entries(j.exact));
  patterns = [];
  byWord = new Map();
  for (const [src, dst] of j.patterns) {
    let re = '^';
    const order = [];
    for (const part of src.split(/(\{\d+\})/)) {
      const m = /^\{(\d+)\}$/.exec(part);
      // a value never spans a " · " separator (lines like "a: 1 · b: 2" are translated piece by piece)
      if (m) { re += '((?:(?! · )[\\s\\S])*?)'; order.push(+m[1]); } else re += esc(part);
    }
    const p = { re: new RegExp(re + '$'), order, dst };
    patterns.push(p);
    // index by the longest literal word so a text is only tested against patterns that can match it
    const w = words(src.replace(/\{\d+\}/g, ' ')).sort((a, b) => b.length - a.length)[0] || '';
    if (!byWord.has(w)) byWord.set(w, []);
    byWord.get(w).push(p);
  }
  fragments = [...exact.entries()].filter(([k]) => k.length >= 14 && k.includes(' ')).sort((a, b) => b[0].length - a[0].length);
  const asciiWords = (s) => s.toLowerCase().match(/[a-z]{3,}/g) || [];
  const en = new Set();
  for (const v of exact.values()) for (const w of asciiWords(v)) en.add(w);
  for (const [, dst] of j.patterns) for (const w of asciiWords(dst)) en.add(w);
  trWords = new Set();
  for (const k of [...exact.keys(), ...j.patterns.map((p) => p[0])]) for (const w of asciiWords(k)) if (!en.has(w)) trWords.add(w);
}

// How "Turkish" a result still is: leftover Turkish letters, plus Turkish words without special letters
// ("ortalama", "katman") taken from the dictionary's Turkish side. Lower = better translation.
let TR_ALL = /[çğıöşüÇĞİÖŞÜ]/g;
let trWords = new Set();
const badness = (s) => {
  let n = (s.match(TR_ALL) || []).length;
  for (const w of s.toLowerCase().match(/[a-z]{3,}/g) || []) if (trWords.has(w)) n += 2;
  return n;
};
const best = (cands) => {
  let b;
  for (const c of cands) if (c !== undefined && (b === undefined || badness(c) < badness(b))) b = c;
  return b;
};

// a value captured by a pattern placeholder may itself be UI text (a role name, "3 h ago"…)
function inner(v, depth) {
  const k = v.trim();
  if (!k || !HAS_LETTER.test(k)) return v;
  const e = coreTr(k, depth + 1);
  return e === undefined ? v : v.replace(k, e);
}

function matchPattern(core, depth) {
  const cands = new Set(byWord.get('') || []);
  for (const w of words(core)) for (const p of byWord.get(w) || []) cands.add(p);
  const out = [];
  for (const p of cands) {
    const m = p.re.exec(core);
    if (m) {
      out.push(p.dst.replace(/\{(\d+)\}/g, (_, k) => inner(m[1 + p.order.indexOf(+k)] ?? '', depth)));
      if (out.length >= 4) break;
    }
  }
  return best(out);
}

// text assembled from pieces ("simpleFoam · 845000 hücre · son t=400"): translate piece by piece
const SEPS = [' ↔ ', ' · ', ' — ', ' – ', '; ', ' | ', '\n', ' → ', ' ≈ ', ': ', ', '];
function bySegments(s, depth) {
  const out = [];
  // whole sentences (each keeps its full stop), then the separators
  for (const sep of ['. ', ...SEPS]) {
    if (!s.includes(sep)) continue;
    const parts = sep === '. ' ? s.split(/(?<=[.!?]) (?=\S)/) : s.split(sep);
    if (parts.length < 2) continue;
    let hit = false;
    const joined = parts.map((part) => {
      const k = part.trim();
      if (!k || !HAS_LETTER.test(k)) return part;
      const r = coreTr(k, depth + 1);
      if (r === undefined) return part;
      hit = true;
      return part.replace(k, r);
    }).join(sep === '. ' ? ' ' : sep);
    if (hit) {
      out.push(joined);
      if (!badness(joined)) break;              // fully translated: no need to try weaker separators
    }
  }
  return best(out);
}

// label shapes the code builds around a translatable core: "Sınırlar (5)", "→  Hız girişi", "Hız [m/s]", "… eklendi."
const SHAPES = [
  /^(.+?)(\s*\(\d+\))$/,                 // trailing count
  /^([^\p{L}\d(]+\s+)(.+)$/u,            // leading icon/symbol
  /^(.+?)(\s*\[[^\]]*\])$/,              // trailing unit in brackets
  /^(.+?)([.:;,!…]+)$/,                  // trailing punctuation
  /^(.*?)\s*\(([^()]*)\)$/,              // "name (part, part)": translate both sides
];

function byShape(s, depth) {
  const out = [];
  for (let i = 0; i < SHAPES.length; i++) {
    const m = SHAPES[i].exec(s);
    if (!m) continue;
    if (i === 1) {
      const r = coreTr(m[2], depth + 1);
      if (r !== undefined) out.push(m[1] + r);
    } else if (i === 4) {
      const a = m[1].trim() && HAS_LETTER.test(m[1]) ? coreTr(m[1].trim(), depth + 1) : undefined;
      const b = HAS_LETTER.test(m[2]) ? coreTr(m[2].trim(), depth + 1) : undefined;
      if (a !== undefined || b !== undefined) out.push(`${a ?? m[1]} (${b ?? m[2]})`.trimStart());
    } else {
      const r = coreTr(m[1].trim(), depth + 1);
      if (r !== undefined) {
        let tail = m[2];
        if (i === 2) { const u = tail.trim().slice(1, -1); const ru = HAS_LETTER.test(u) ? coreTr(u, depth + 1) : undefined; if (ru !== undefined) tail = tail.replace(u, ru); }
        out.push(m[1].replace(m[1].trim(), r) + tail);
      }
    }
  }
  return best(out);
}

const cache = new Map();   // text -> translation (null: none); texts repeat a lot (tables, lists, re-renders)

function coreTr(s, depth = 0) {
  const e = exact.get(s);
  if (e !== undefined) return e;
  if (cache.has(s)) { const c = cache.get(s); return c === null ? undefined : c; }
  if (depth > 4) return undefined;
  const cands = [matchPattern(s, depth)];
  if (cands[0] === undefined || badness(cands[0])) {
    const c = exact.get(s + ':');                       // "Açık vaka" written in code as 'Açık vaka: ' + name
    if (c !== undefined) cands.push(c.replace(/:\s*$/, ''));
    cands.push(byShape(s, depth), bySegments(s, depth));
  }
  let r = best(cands);
  if (r !== undefined && r === s) r = undefined;
  if (depth === 0) {
    if (cache.size > 20000) cache.clear();
    cache.set(s, r === undefined ? null : r);
  }
  return r;
}


function replaceFragments(core) {
  let out = core;
  let hit = false;
  for (const [k, v] of fragments) {
    if (out.includes(k)) { out = out.split(k).join(v); hit = true; if (!TR_LETTERS.test(out)) break; }
  }
  return hit ? out : undefined;
}

globalThis.mfT = (s) => t(s);

/** The active language's text for a Turkish UI string (or the string itself when there is none / Turkish is active). */
export function t(s) {
  if (lang === 'tr' || !exact || typeof s !== 'string') return s;
  const v = translate(s);
  return v === null ? s : v;
}

function translate(text) {
  const core = text.trim();
  if (!core || core.length > 4000 || !HAS_LETTER.test(core)) return null;
  let v = coreTr(core);
  if (v === undefined && TR_LETTERS.test(core)) v = replaceFragments(core);
  if (v === undefined) return null;
  const lead = text.slice(0, text.indexOf(core[0]));
  const trail = text.slice(text.lastIndexOf(core[core.length - 1]) + 1);
  return lead + v + trail;
}

const skipped = (el) => !el || !!el.closest(SKIP);

function doText(n) {
  if (skipped(n.parentElement)) return;
  let st = textState.get(n);
  const cur = n.nodeValue;
  if (!st || cur !== st.t) { st = { o: cur, t: cur }; textState.set(n, st); }   // new node, or the app changed it
  const v = translate(st.o);
  if (v !== null && v !== cur) { st.t = v; n.nodeValue = v; }
}

function doAttrs(el) {
  if (skipped(el)) return;
  let st = attrState.get(el);
  for (const a of ATTRS) {
    if (!el.hasAttribute(a)) continue;
    const cur = el.getAttribute(a);
    if (!st) { st = {}; attrState.set(el, st); }
    let s = st[a];
    if (!s || cur !== s.t) { s = { o: cur, t: cur }; st[a] = s; }
    const v = translate(s.o);
    if (v !== null && v !== cur) { s.t = v; el.setAttribute(a, v); }
  }
}

function walk(root) {
  if (root.nodeType === 3) { doText(root); return; }
  if (root.nodeType !== 1 || skipped(root)) return;
  doAttrs(root);
  const tw = document.createTreeWalker(root, NodeFilter.SHOW_TEXT | NodeFilter.SHOW_ELEMENT, {
    acceptNode: (n) => (n.nodeType === 1 && n.matches(SKIP) ? NodeFilter.FILTER_REJECT : NodeFilter.FILTER_ACCEPT),
  });
  for (let n = tw.nextNode(); n; n = tw.nextNode()) {
    if (n.nodeType === 3) doText(n); else doAttrs(n);
  }
}

function start() {
  if (observer) return;
  observer = new MutationObserver((muts) => {
    for (const m of muts) {
      if (m.type === 'characterData') doText(m.target);
      else if (m.type === 'attributes') doAttrs(m.target);
      else for (const n of m.addedNodes) walk(n);
    }
  });
  observer.observe(document.body, { childList: true, subtree: true, characterData: true, attributes: true, attributeFilter: ATTRS });
  walk(document.body);
  document.title = t('myFoam — OpenFOAM arayüzü');
}

function stop() {
  if (observer) { observer.disconnect(); observer = null; }
  const tw = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT | NodeFilter.SHOW_ELEMENT);
  for (let n = tw.nextNode(); n; n = tw.nextNode()) {
    if (n.nodeType === 3) {
      const st = textState.get(n);
      if (st && n.nodeValue === st.t && st.t !== st.o) n.nodeValue = st.o;
    } else {
      const st = attrState.get(n);
      if (st) for (const [a, s] of Object.entries(st)) if (n.getAttribute(a) === s.t && s.t !== s.o) n.setAttribute(a, s.o);
    }
  }
  document.title = 'myFoam — OpenFOAM arayüzü';
}

/** Call once at start-up (before the first render). */
export async function initI18n() {
  document.documentElement.lang = lang;
  if (lang !== 'tr') {
    try { await loadDict(lang); start(); } catch (e) { console.warn('i18n', e); lang = 'tr'; document.documentElement.lang = 'tr'; }
  }
}

/** Switch the interface language in place. */
export async function setLang(l) {
  l = known(l) ? l : 'tr';
  if (l === lang) return;
  if (l !== 'tr') await loadDict(l);
  stop();                       // back to the Turkish originals, then translate again
  lang = l;
  try { localStorage.setItem(KEY, l); } catch { /* ignore */ }
  document.documentElement.lang = l;
  if (l !== 'tr') start();
  window.dispatchEvent(new CustomEvent('myfoam:lang', { detail: l }));
}

/** Debug helper (coverage checks): how Turkish a text still is (0 = none). */
export function i18nBadness(s) { return badness(String(s || '')); }
