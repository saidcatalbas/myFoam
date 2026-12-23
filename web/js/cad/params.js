// Model parametreleri ve ifadeler: güvenli ifade ayrıştırıcı (Function / eval yok), parametre çözümü (sıra
// bağımsız, döngü yakalanır), düğüm alanlarına ve taslak ölçülerine uygulama (saf), yeniden adlandırma, kullanım
// listesi, bağı koparma. DOM'suz; node ile test edilir (tests/cad/test_params.mjs).
//
// Model alanları:
//   model.params = [{ name, expr, note }]
//   node.expr = { '<yol>': '<ifade>' }   yol nokta ayrımlı, dizinler sayı: 'params.r', 'tf.t.0', 'role.rpm'
//   taslak ölçüsü (constraint) .expr = '<ifade>'
// Değerler her zaman düğümde de yazılıdır: ifade yalnız değerin nereden geldiğini söyler. Eski (ifadesiz) model aynen
// çalışır.
import * as KC from './constraints.js';

/** Tek bağımsız değişkenli fonksiyonlar (radyan). Map: prototip adları (constructor…) fonksiyon sayılmaz. */
const FN = new Map([['sqrt', Math.sqrt], ['abs', Math.abs], ['sin', Math.sin], ['cos', Math.cos], ['tan', Math.tan]]);
const CONST = new Map([['pi', Math.PI]]);
export const RESERVED = new Set([...FN.keys(), ...CONST.keys()]);
const NAME_RE = /^[A-Za-z_]\w*$/;
const BAD_SEG = new Set(['__proto__', 'prototype', 'constructor']);

const clone = (o) => JSON.parse(JSON.stringify(o));

/** Sayıyı kısa yaz (0.30000000000000004 → 0.3) */
export function fmtNum(v) { return String(Number(Number(v).toPrecision(12))); }

// ---------------------------------------------------------------------------------------------------------------
// ayrıştırma
// ---------------------------------------------------------------------------------------------------------------
/** Sözcüklere ayır: { t: 'n'|'id'|'op', v, s, e } (s, e: metindeki konum). Ondalık ayırıcı nokta ya da virgül. */
function tokenize(text) {
  const out = [];
  const src = String(text);
  let i = 0;
  while (i < src.length) {
    const ch = src[i];
    if (/\s/.test(ch)) { i++; continue; }
    const num = /^(?:\d+(?:[.,]\d*)?|[.,]\d+)(?:[eE][+-]?\d+)?/.exec(src.slice(i));
    if (num) {
      out.push({ t: 'n', v: Number(num[0].replace(',', '.')), s: i, e: i + num[0].length });
      i += num[0].length;
      continue;
    }
    const id = /^[A-Za-z_]\w*/.exec(src.slice(i));
    if (id) { out.push({ t: 'id', v: id[0], s: i, e: i + id[0].length }); i += id[0].length; continue; }
    if ('+-*/^()'.includes(ch)) { out.push({ t: 'op', v: ch, s: i, e: i + 1 }); i++; continue; }
    throw new Error(`İfadede beklenmeyen karakter: "${ch}"`);
  }
  return out;
}

/**
 * İfadeyi ağaca çevir: sayılar, + - * / ^ (sağdan birleşir), tekli -, parantez, adlar, pi, sqrt abs sin cos tan.
 * Düğümler: { t:'n', v } | { t:'v', name } | { t:'u', a } | { t:'b', op, a, b } | { t:'f', name, a }
 */
export function parseExpr(text) {
  const T = tokenize(text);
  if (!T.length) throw new Error('İfade boş');
  let k = 0;
  const peek = () => T[k];
  const isOp = (v) => T[k] && T[k].t === 'op' && T[k].v === v;
  const expect = (v) => { if (!isOp(v)) throw new Error(`İfadede "${v}" eksik`); k++; };
  const primary = () => {
    const tk = peek();
    if (!tk) throw new Error('İfade yarım kalmış');
    if (tk.t === 'n') { k++; return { t: 'n', v: tk.v }; }
    if (tk.t === 'id') {
      k++;
      if (isOp('(')) {
        if (!FN.has(tk.v)) throw new Error(`Bilinmeyen fonksiyon: ${tk.v}`);
        k++;
        const a = sum();
        expect(')');
        return { t: 'f', name: tk.v, a };
      }
      if (FN.has(tk.v)) throw new Error(`"${tk.v}" bir fonksiyon: ${tk.v}(…) biçiminde yazın`);
      return { t: 'v', name: tk.v };
    }
    if (isOp('(')) { k++; const a = sum(); expect(')'); return a; }
    throw new Error(`İfadede beklenmeyen "${tk.v}"`);
  };
  // üs, tekli eksiden önce bağlanır (-2^2 = -4); sağ taraf tekli eksi alabilir (2^-1)
  const power = () => {
    const a = primary();
    if (isOp('^')) { k++; return { t: 'b', op: '^', a, b: unary() }; }
    return a;
  };
  const unary = () => {
    if (isOp('-')) { k++; return { t: 'u', a: unary() }; }
    if (isOp('+')) { k++; return unary(); }
    return power();
  };
  const product = () => {
    let a = unary();
    while (isOp('*') || isOp('/')) { const op = T[k++].v; a = { t: 'b', op, a, b: unary() }; }
    return a;
  };
  const sum = () => {
    let a = product();
    while (isOp('+') || isOp('-')) { const op = T[k++].v; a = { t: 'b', op, a, b: product() }; }
    return a;
  };
  const ast = sum();
  if (k < T.length) throw new Error(`İfadede fazladan "${T[k].v}"`);
  return ast;
}

/** Ağacı hesapla. scope: Map<ad, sayı>. Bilinmeyen ad ya da sonlu olmayan sonuç hata verir. */
export function evalExpr(ast, scope = new Map()) {
  const ev = (n) => {
    switch (n.t) {
      case 'n': return n.v;
      case 'v':
        if (CONST.has(n.name)) return CONST.get(n.name);
        if (scope instanceof Map && scope.has(n.name)) return scope.get(n.name);
        throw new Error(`Bilinmeyen ad: ${n.name}`);
      case 'u': return -ev(n.a);
      case 'f': return FN.get(n.name)(ev(n.a));
      case 'b': {
        const a = ev(n.a), b = ev(n.b);
        if (n.op === '+') return a + b;
        if (n.op === '-') return a - b;
        if (n.op === '*') return a * b;
        if (n.op === '/') return a / b;
        return a ** b;
      }
      default: throw new Error('Geçersiz ifade');
    }
  };
  const v = ev(ast);
  if (!Number.isFinite(v)) throw new Error('İfadenin sonucu sayı değil');
  return v;
}

/** İfadenin kullandığı parametre adları (pi dışında) */
export function refsOf(ast) {
  const out = new Set();
  const walk = (n) => {
    if (!n) return;
    if (n.t === 'v' && !CONST.has(n.name)) out.add(n.name);
    walk(n.a); walk(n.b);
  };
  walk(ast);
  return out;
}

/** Metindeki adları ayrıştırmadan bul (hatalı ifadede de çalışır; yeniden adlandırma ve kullanım için) */
function textRefs(text) {
  try { return new Set(tokenize(text).filter((t) => t.t === 'id' && !RESERVED.has(t.v)).map((t) => t.v)); } catch { return new Set(); }
}

/** Metindeki from adını to yap (yalnız tam ad sözcükleri; sayılar ve fonksiyon adları dokunulmaz) */
function renameIn(text, from, to) {
  let toks;
  try { toks = tokenize(text); } catch { return text; }
  let out = '', last = 0;
  for (const t of toks) {
    if (t.t === 'id' && t.v === from) { out += text.slice(last, t.s) + to; last = t.e; }
  }
  return out + text.slice(last);
}

// ---------------------------------------------------------------------------------------------------------------
// parametreler
// ---------------------------------------------------------------------------------------------------------------
/** Parametre adı denetimi: hata metni ya da null. except: yeniden adlandırılan parametrenin eski adı. */
export function validName(name, model, except) {
  const s = String(name || '');
  if (!NAME_RE.test(s)) return 'Ad harfle ya da _ ile başlamalı; yalnız harf, rakam ve _ içerebilir';
  if (RESERVED.has(s)) return `"${s}" ayrılmış bir ad`;
  if (s !== except && ((model && model.params) || []).some((p) => p.name === s)) return `"${s}" adında bir parametre zaten var`;
  return null;
}

/** Parametreleri hesapla (tanım sırası önemsiz). Dönüş: { values: Map<ad, sayı>, errors: Map<ad, ileti> } */
export function resolveParams(params) {
  const defs = new Map(), values = new Map(), errors = new Map();
  for (const p of params || []) {
    if (!p || !p.name) continue;
    try { defs.set(p.name, parseExpr(String(p.expr ?? ''))); } catch (e) { defs.set(p.name, null); errors.set(p.name, e.message); }
  }
  const state = new Map(), stack = [];
  const visit = (name) => {
    if (state.get(name) === 2) return;
    if (state.get(name) === 1) {
      const i = stack.indexOf(name);
      const cyc = [...stack.slice(i), name];
      const msg = `Döngüsel tanım: ${cyc.join(' → ')}`;
      for (const n of stack.slice(i)) if (!errors.has(n)) errors.set(n, msg);
      return;
    }
    state.set(name, 1);
    stack.push(name);
    const ast = defs.get(name);
    const refs = ast ? refsOf(ast) : new Set();
    for (const r of refs) if (defs.has(r)) visit(r);
    stack.pop();
    state.set(name, 2);
    if (errors.has(name)) return;
    for (const r of refs) if (errors.has(r)) { errors.set(name, `"${r}" parametresi hatalı`); return; }
    try { values.set(name, evalExpr(ast, values)); } catch (e) { errors.set(name, e.message); }
  };
  for (const name of defs.keys()) visit(name);
  return { values, errors };
}

/** İfadeyi hesapla; hatalı parametreye dayanıyorsa o parametreyi adlandıran hata verir */
function evalWith(text, values, perr) {
  const ast = parseExpr(text);
  for (const r of refsOf(ast)) if (perr && perr.has(r)) throw new Error(`"${r}" parametresi hatalı`);
  return evalExpr(ast, values);
}

/** Metni modelin parametreleriyle hesapla (arayüz alanları için) */
export function evalText(text, model) {
  const { values, errors } = resolveParams((model && model.params) || []);
  return evalWith(String(text), values, errors);
}

// ---------------------------------------------------------------------------------------------------------------
// yollar
// ---------------------------------------------------------------------------------------------------------------
const segs = (path) => {
  const S = String(path).split('.');
  if (!S.length || S.some((s) => !s || BAD_SEG.has(s))) throw new Error(`Geçersiz alan: ${path}`);
  return S.map((s) => (/^\d+$/.test(s) ? Number(s) : s));
};

export function getPath(obj, path) {
  let o = obj;
  for (const s of segs(path)) {
    if (o == null || typeof o !== 'object') return undefined;
    if (Array.isArray(o) && (typeof s !== 'number' || !Number.isInteger(s) || s < 0 || s >= o.length)) return undefined;
    o = o[s];
  }
  return o;
}

/** Yolu yazar; ara nesne yoksa ya da dizi dizini geçersizse hata verir (yapı uydurulmaz) */
export function setPath(obj, path, v) {
  const S = segs(path);
  let o = obj;
  for (const s of S.slice(0, -1)) {
    if (o == null || typeof o !== 'object') throw new Error(`Alan yok: ${path}`);
    if (Array.isArray(o)) {
      if (typeof s !== 'number' || !Number.isInteger(s) || s < 0 || s >= o.length) throw new Error(`Alan yok: ${path}`);
    } else if (!Object.prototype.hasOwnProperty.call(o, s)) throw new Error(`Alan yok: ${path}`);
    o = o[s];
  }
  const last = S[S.length - 1];
  if (o == null || typeof o !== 'object') throw new Error(`Alan yok: ${path}`);
  if (Array.isArray(o) && (typeof last !== 'number' || !Number.isInteger(last) || last < 0 || last >= o.length)) throw new Error(`Alan yok: ${path}`);
  o[last] = v;
}

/** Bilinen düğüm alanlarının tamsayı / alt sınır / mutlak değer kuralları (arayüzle aynı) */
export function fieldRule(node, path) {
  const k = node && node.kind;
  if (path === 'params.size.0' || path === 'params.size.1' || path === 'params.size.2') return { abs: true };
  if (path === 'params.n') {
    const min = k === 'transition' ? 16 : k === 'manifold' || k === 'naca' ? 8 : k === 'sphere' || k === 'torus' || k === 'coil' ? 6 : 3;
    return { int: true, min };
  }
  if (path === 'params.m') return { int: true, min: k === 'bend' ? 1 : 3 };
  if (path === 'params.nt') return { int: true, min: 8 };
  if (path === 'params.nb') return { int: true, min: 2 };
  if (path === 'params.nf') return { int: true, min: 1 };
  if (path === 'params.seg') return { int: true, min: 1 };
  if (path === 'params.count') return { int: true, min: 1 };
  if (path === 'params.t' && k === 'shell') return { min: 1e-9 };
  if (path === 'params.angle' && k === 'tee') return { min: 20 };
  if (path === 'params.pos' && k === 'tee') return { min: 0.05 };
  if (/^params\.(Lin|Lout|L1|Lc|Lt|Ld|L2|te)$/.test(path)) return { min: 0 };
  if (path === 'role.level') return { int: true, min: node.role && node.role.kind === 'refine' ? 1 : 0 };
  if (path === 'role.dp' || path === 'role.aniso') return { min: 0 };
  if (path === 'role.U' || path === 'role.L' || path === 'role.rho') return { min: 1e-12 };
  return null;
}

function applyRule(node, path, v) {
  const r = fieldRule(node, path);
  if (!r) return v;
  let x = r.abs ? Math.abs(v) : v;
  if (r.int) x = Math.round(x);
  if (r.min !== undefined && x < r.min) throw new Error(`Değer en az ${r.min} olmalı (hesaplanan: ${fmtNum(x)})`);
  return x;
}

const hasExpr = (n) => n && n.expr && typeof n.expr === 'object' && Object.keys(n.expr).length > 0;
const sketchExprs = (n) => (n && n.kind === 'sketch' && n.params && n.params.constraints || []).filter((c) => c.expr);

// ---------------------------------------------------------------------------------------------------------------
// uygulama (saf)
// ---------------------------------------------------------------------------------------------------------------
/**
 * Parametreleri modele uygula. Girdiyi değiştirmez; kopya döner.
 * Dönüş: { model, values, errors: [{ param, msg } | { nodeId, path, msg } | { nodeId, cid, msg }],
 *          conflicts: [{ sketchId, cid }] }
 * Hatalı ifadenin alanı değişmez. Taslakta bir ölçü çözülemezse o taslak hiç değişmez.
 */
export function applyParams(model) {
  const m = clone(model);
  const errors = [], conflicts = [];
  const { values, errors: perr } = resolveParams(m.params || []);
  for (const [name, msg] of perr) errors.push({ param: name, msg });
  for (const n of m.nodes || []) {
    if (hasExpr(n)) {
      for (const [path, text] of Object.entries(n.expr)) {
        try {
          const cur = getPath(n, path);
          if (typeof cur !== 'number') throw new Error(`Alan yok: ${path}`);
          const v = applyRule(n, path, evalWith(text, values, perr));
          if (cur !== v) setPath(n, path, v);
        } catch (e) { errors.push({ nodeId: n.id, path, msg: e.message }); }
      }
    }
    const cs = sketchExprs(n);
    if (cs.length) {
      let ps = n.params, bad = false;
      for (const c of cs) {
        let v;
        try { v = evalWith(c.expr, values, perr); } catch (e) { errors.push({ nodeId: n.id, cid: c.id, msg: e.message }); continue; }
        if (Math.abs(Number(c.value) - v) <= 1e-12 * Math.max(1, Math.abs(v))) continue;
        const r = KC.setValue(ps, c.id, v);
        if (!r.ok) { conflicts.push({ sketchId: n.id, cid: c.id }); bad = true; break; }
        ps = r.params;
      }
      if (!bad && ps !== n.params) n.params = ps;
    }
  }
  return { model: m, values, errors, conflicts };
}

/**
 * Düğüm alanına ifade ya da sayı yaz (modeli değiştirir). Ad içermeyen ifade düz değer olarak yazılır ve alanın
 * ifadesi silinir; ad içeren ifade saklanır, hesaplanabiliyorsa değer de yazılır. Hatalı ifade hata verir.
 * Dönüş: { value, bound }
 */
export function setExpr(model, nodeId, path, text) {
  const n = (model.nodes || []).find((x) => x.id === nodeId);
  if (!n) throw new Error('Düğüm yok');
  const src = String(text).trim();
  const ast = parseExpr(src);
  if (typeof getPath(n, path) !== 'number') throw new Error(`Alan yok: ${path}`);
  if (!refsOf(ast).size) {
    const v = applyRule(n, path, evalExpr(ast));
    setPath(n, path, v);
    if (n.expr) { delete n.expr[path]; if (!Object.keys(n.expr).length) delete n.expr; }
    return { value: v, bound: false };
  }
  const v = applyRule(n, path, evalText(src, model));
  n.expr = { ...(n.expr || {}), [path]: src };
  setPath(n, path, v);
  return { value: v, bound: true };
}

/** Adı kullanan yerler: düğüm alanları, taslak ölçüleri, başka parametreler */
export function usages(model, name) {
  const out = [];
  for (const n of model.nodes || []) {
    if (hasExpr(n)) for (const [path, text] of Object.entries(n.expr)) if (textRefs(text).has(name)) out.push({ nodeId: n.id, path });
    for (const c of sketchExprs(n)) if (textRefs(c.expr).has(name)) out.push({ sketchId: n.id, cid: c.id });
  }
  for (const p of model.params || []) if (p.name !== name && textRefs(p.expr).has(name)) out.push({ param: p.name });
  return out;
}

/** Parametreyi yeniden adlandır; ifadelerdeki adlar da değişir (modeli değiştirir). Geçersiz ad hata verir. */
export function renameParam(model, from, to) {
  const p = (model.params || []).find((q) => q.name === from);
  if (!p) throw new Error(`"${from}" adında bir parametre yok`);
  if (from === to) return;
  const err = validName(to, model, from);
  if (err) throw new Error(err);
  p.name = to;
  for (const q of model.params) q.expr = renameIn(String(q.expr ?? ''), from, to);
  for (const n of model.nodes || []) {
    if (hasExpr(n)) for (const k of Object.keys(n.expr)) n.expr[k] = renameIn(n.expr[k], from, to);
    for (const c of sketchExprs(n)) c.expr = renameIn(c.expr, from, to);
  }
}

/**
 * Parametreyi sil: onu kullanan her ifade o anki değerine çevrilir (alan değeri kalır, ifade kalkar; parametre
 * ifadesi sayı olur). Modeli değiştirir.
 */
export function unbindParam(model, name) {
  const { values, errors } = resolveParams(model.params || []);
  for (const n of model.nodes || []) {
    if (hasExpr(n)) {
      for (const [path, text] of Object.entries(n.expr)) {
        if (!textRefs(text).has(name)) continue;
        try { setPath(n, path, evalWith(text, values, errors)); } catch { /* değer olduğu gibi kalır */ }
        delete n.expr[path];
      }
      if (!Object.keys(n.expr).length) delete n.expr;
    }
    for (const c of sketchExprs(n)) if (textRefs(c.expr).has(name)) delete c.expr;
  }
  for (const p of model.params || []) {
    if (p.name === name || !textRefs(p.expr).has(name)) continue;
    if (values.has(p.name)) p.expr = fmtNum(values.get(p.name));
  }
  model.params = (model.params || []).filter((p) => p.name !== name);
}
