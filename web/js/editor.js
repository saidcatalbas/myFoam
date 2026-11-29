/*
 * myFoam — editor.js
 * Lightweight code editor for OpenFOAM dictionaries (controlDict, fvSchemes, 0/U, ...).
 * Technique: a native <textarea> (transparent text, visible caret, native undo/redo, IME, clipboard)
 * on top of a virtualised syntax-highlighted layer that renders only the visible lines.
 * Multi-line lexer state (block comments, #{ #} verbatim, bracket context, FoamFile header) is cached
 * per line and recomputed lazily from the first edited line, so 50k-line files stay responsive.
 *
 *   import { CodeEditor } from './editor.js';
 *   const ed = new CodeEditor(el, { value: text, language: 'foam', onSave: (v) => save(v) });
 *
 * Styling: web/css/editor.css (prefix "ed-"); colours come from theme.css variables (--syn-*).
 */

const INDENT = '    ';
const LONG_LINE = 4000;     // highlight at most this many chars of a line (rest rendered plain)
const OVERSCAN = 10;        // extra lines rendered above/below the viewport
const MAX_MATCHES = 20000;
const SEV_RANK = { info: 1, warning: 2, error: 3 };

const ESC = { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' };
const esc = (s) => s.replace(/[&<>"]/g, (c) => ESC[c]);
const escRe = (s) => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
const clamp = (v, a, b) => (v < a ? a : v > b ? b : v);

/* ================================================================================================
 * Lexers. Each lexer: (lineText, stateAtLineStart, out|null) => stateAtLineEnd.
 * When `out` is an array, tokens are pushed as flat triples [start, end, cls].
 * When `out` is null the lexer only advances state (fast path used for off-screen lines).
 * States are treated as immutable; an unchanged state is returned as the same object.
 * ============================================================================================== */

const FOAM_INIT = Object.freeze({ m: 0, st: '', hd: 0 }); // m: 0 code, 1 block comment, 2 #{ verbatim #}
const RE_NUM = /[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?/y;
const RE_DIMS = /\[\s*[-+]?\d+(?:\.\d+)?(?:\s+[-+]?\d+(?:\.\d+)?){4,6}\s*\]/y;
const RE_WORD = /[A-Za-z_][\w.:<>|&!^%~@'+-]*/y;
const RE_WORDC = /[\w.:<>|&!^%~@'+-]*/y;
const RE_DIRECTIVE = /#[A-Za-z_]+/y;
const RE_MACRO = /\$(?:\{[^}]*\}?|[:./]*[A-Za-z_][\w.:/]*|[./]+)/y;
const FOAM_STATE_CH = /[/"#{}()]|FoamFile/;
const FOAM_BUILTINS = new Set([
  'uniform', 'nonuniform', 'true', 'false', 'on', 'off', 'yes', 'no', 'none', 'null',
  'List<scalar>', 'List<vector>', 'List<tensor>', 'List<symmTensor>', 'List<sphericalTensor>',
  'List<label>', 'List<word>', 'List<bool>', 'List<string>', 'Field<scalar>', 'Field<vector>',
]);

function matchParen(s, j) {
  let depth = 0;
  for (let k = j; k < s.length; k++) {
    const c = s.charCodeAt(k);
    if (c === 40) depth++;
    else if (c === 41) { if (--depth === 0) return k; }
    else if (c === 32 || c === 9 || c === 59 || c === 34 || c === 123 || c === 125) return -1;
  }
  return -1;
}

function lexVerbatim(s, a, b, out) {
  let i = a, seg = a;
  const flush = (k) => { if (k > seg) out.push(seg, k, 'v'); };
  while (i < b) {
    const ch = s[i];
    if (ch === '/' && s[i + 1] === '/') { flush(i); out.push(i, b, 'c'); return; }
    if (ch === '"') {
      flush(i);
      let j = i + 1;
      while (j < b && s[j] !== '"') j += s[j] === '\\' ? 2 : 1;
      j = Math.min(b, j + 1);
      out.push(i, j, 's');
      i = seg = j;
      continue;
    }
    if (ch === '$') {
      RE_MACRO.lastIndex = i;
      if (RE_MACRO.test(s) && RE_MACRO.lastIndex <= b) {
        flush(i);
        out.push(i, RE_MACRO.lastIndex, 'm');
        i = seg = RE_MACRO.lastIndex;
        continue;
      }
    }
    i++;
  }
  flush(b);
}

function lexFoam(s, st0, out) {
  let m = st0.m;
  if (!out) {
    if (m === 0 && !FOAM_STATE_CH.test(s)) return st0;
    if (m === 1 && s.indexOf('*/') < 0) return st0;
    if (m === 2 && s.indexOf('#}') < 0) return st0;
  }
  let stack = st0.st, hd = st0.hd;
  const n = s.length;
  let i = 0;
  let atEntry = stack[stack.length - 1] !== '(';
  while (i < n) {
    if (m === 1) {
      const e = s.indexOf('*/', i);
      const end = e < 0 ? n : e + 2;
      if (out) out.push(i, end, 'c');
      i = end;
      if (e >= 0) m = 0;
      continue;
    }
    if (m === 2) {
      const e = s.indexOf('#}', i);
      const end = e < 0 ? n : e;
      if (out && end > i) lexVerbatim(s, i, end, out);
      if (e < 0) { i = n; break; }
      if (out) out.push(e, e + 2, 'd');
      i = e + 2; m = 0; atEntry = false;
      continue;
    }
    const c = s.charCodeAt(i);
    if (c === 32 || c === 9) { i++; continue; }
    const ch = s[i];
    if (ch === '/' && s[i + 1] === '/') { if (out) out.push(i, n, 'c'); i = n; break; }
    if (ch === '/' && s[i + 1] === '*') {
      const e = s.indexOf('*/', i + 2);
      const end = e < 0 ? n : e + 2;
      if (out) out.push(i, end, 'c');
      if (e < 0) m = 1;
      i = end;
      continue;
    }
    if (ch === '"') {
      let j = i + 1;
      while (j < n && s[j] !== '"') j += s[j] === '\\' ? 2 : 1;
      j = Math.min(n, j + 1);
      if (out) out.push(i, j, 's');
      i = j; atEntry = false;
      continue;
    }
    if (ch === '#') {
      if (s[i + 1] === '{') { if (out) out.push(i, i + 2, 'd'); i += 2; m = 2; continue; }
      RE_DIRECTIVE.lastIndex = i;
      if (RE_DIRECTIVE.test(s)) {
        if (out) out.push(i, RE_DIRECTIVE.lastIndex, 'd');
        i = RE_DIRECTIVE.lastIndex; atEntry = false;
        continue;
      }
      if (out) out.push(i, i + 1, 'p');
      i++;
      continue;
    }
    if (ch === '$') {
      RE_MACRO.lastIndex = i;
      if (RE_MACRO.test(s)) {
        if (out) out.push(i, RE_MACRO.lastIndex, 'm');
        i = RE_MACRO.lastIndex; atEntry = false;
        continue;
      }
      i++; atEntry = false;
      continue;
    }
    if (ch === '{') {
      if (stack.length < 64) stack += '{';
      if (out) out.push(i, i + 1, 'p');
      i++; atEntry = true;
      continue;
    }
    if (ch === '}') {
      stack = stack.slice(0, -1);
      if (hd && stack.length === 0) hd = 0;
      if (out) out.push(i, i + 1, 'p');
      i++; atEntry = stack[stack.length - 1] !== '(';
      continue;
    }
    if (ch === '(') {
      if (stack.length < 64) stack += '(';
      if (out) out.push(i, i + 1, 'p');
      i++; atEntry = false;
      continue;
    }
    if (ch === ')') {
      stack = stack.slice(0, -1);
      if (out) out.push(i, i + 1, 'p');
      i++; atEntry = false;
      continue;
    }
    if (ch === ';') {
      if (out) out.push(i, i + 1, 'p');
      i++; atEntry = stack[stack.length - 1] !== '(';
      continue;
    }
    if (ch === '[') {
      RE_DIMS.lastIndex = i;
      if (RE_DIMS.test(s)) {
        if (out) out.push(i, RE_DIMS.lastIndex, 'dm');
        i = RE_DIMS.lastIndex; atEntry = false;
        continue;
      }
      if (out) out.push(i, i + 1, 'p');
      i++;
      continue;
    }
    if (ch === ']') { if (out) out.push(i, i + 1, 'p'); i++; continue; }
    const isDigit = c >= 48 && c <= 57;
    if (isDigit || ((ch === '-' || ch === '+' || ch === '.') && /[\d.]/.test(s[i + 1] || ''))) {
      RE_NUM.lastIndex = i;
      if (RE_NUM.test(s)) {
        let j = RE_NUM.lastIndex;
        if (j < n && /[A-Za-z_]/.test(s[j])) {
          // e.g. "2D", "0.5mm": not a number, just a word
          RE_WORDC.lastIndex = j; RE_WORDC.test(s); j = RE_WORDC.lastIndex;
          if (out && atEntry) out.push(i, j, 'k');
        } else if (out) {
          out.push(i, j, 'n');
        }
        i = j; atEntry = false;
        continue;
      }
    }
    if ((c >= 65 && c <= 90) || (c >= 97 && c <= 122) || c === 95) {
      RE_WORD.lastIndex = i;
      RE_WORD.test(s);
      let j = RE_WORD.lastIndex;
      // keywords with attached parentheses: div(phi,U), laplacian(nuEff,U), grad(U)
      while (j < n && s[j] === '(') {
        const k = matchParen(s, j);
        if (k < 0) break;
        RE_WORDC.lastIndex = k + 1; RE_WORDC.test(s); j = RE_WORDC.lastIndex;
      }
      if (atEntry) {
        if (out) out.push(i, j, 'k');
        if (stack.length === 0 && j - i === 8 && s.startsWith('FoamFile', i)) hd = 1;
      } else if (out) {
        const w = s.slice(i, j);
        if (FOAM_BUILTINS.has(w)) out.push(i, j, 'b');
      }
      i = j; atEntry = false;
      continue;
    }
    i++; atEntry = false;
  }
  if (m === st0.m && stack === st0.st && hd === st0.hd) return st0;
  return { m, st: stack, hd };
}

const SH_INIT = Object.freeze({});
const SH_KW = new Set(['if', 'then', 'else', 'elif', 'fi', 'for', 'while', 'until', 'do', 'done',
  'case', 'esac', 'in', 'function', 'select', 'return', 'break', 'continue', 'exit', 'local',
  'export', 'readonly', 'declare', 'source', 'time']);
const SH_BUILTIN = new Set(['echo', 'cd', 'set', 'unset', 'shift', 'eval', 'exec', 'trap', 'test',
  'printf', 'read', 'alias', 'wait', 'true', 'false', 'runApplication', 'runParallel']);
const RE_SH_MACRO = /\$(?:\{[^}]*\}?|\(\(?|[A-Za-z_]\w*|[0-9#?@*$!-])/y;
const RE_SH_WORD = /[^\s;|&(){}<>"'$`]+/y;

function lexShell(s, st0, out) {
  if (!out) return st0;
  const n = s.length;
  let i = 0, cmd = true;
  while (i < n) {
    const ch = s[i];
    if (ch === ' ' || ch === '\t') { i++; continue; }
    if (ch === '#' && (i === 0 || /[\s;|&(]/.test(s[i - 1]))) { out.push(i, n, 'c'); break; }
    if (ch === '"' || ch === "'") {
      let j = i + 1;
      if (ch === "'") {
        while (j < n && s[j] !== "'") j++;
        j = Math.min(n, j + 1);
        out.push(i, j, 's');
      } else {
        let seg = i;
        while (j < n && s[j] !== '"') {
          if (s[j] === '\\') { j += 2; continue; }
          if (s[j] === '$') {
            RE_SH_MACRO.lastIndex = j;
            if (RE_SH_MACRO.test(s)) {
              if (j > seg) out.push(seg, j, 's');
              out.push(j, RE_SH_MACRO.lastIndex, 'm');
              j = seg = RE_SH_MACRO.lastIndex;
              continue;
            }
          }
          j++;
        }
        j = Math.min(n, j + 1);
        if (j > seg) out.push(seg, j, 's');
      }
      i = j; cmd = false;
      continue;
    }
    if (ch === '$') {
      RE_SH_MACRO.lastIndex = i;
      if (RE_SH_MACRO.test(s)) { out.push(i, RE_SH_MACRO.lastIndex, 'm'); i = RE_SH_MACRO.lastIndex; cmd = false; continue; }
      out.push(i, i + 1, 'p'); i++;
      continue;
    }
    if (';|&(){}[]<>`'.includes(ch)) {
      out.push(i, i + 1, 'p');
      if (';|&({`'.includes(ch)) cmd = true;
      i++;
      continue;
    }
    RE_SH_WORD.lastIndex = i;
    if (!RE_SH_WORD.test(s)) { i++; continue; }
    const j = RE_SH_WORD.lastIndex;
    const w = s.slice(i, j);
    const eq = w.indexOf('=');
    if (cmd && eq > 0 && /^[A-Za-z_]\w*$/.test(w.slice(0, eq))) {
      out.push(i, i + eq, 'm');
      out.push(i + eq, i + eq + 1, 'p');
      if (/^-?\d+(\.\d+)?$/.test(w.slice(eq + 1))) out.push(i + eq + 1, j, 'n');
      i = j;
      continue;
    }
    if (SH_KW.has(w)) { out.push(i, j, 'k'); cmd = true; }
    else if (cmd && SH_BUILTIN.has(w)) { out.push(i, j, 'b'); cmd = false; }
    else if (/^-?\d+(\.\d+)?$/.test(w)) { out.push(i, j, 'n'); cmd = false; }
    else cmd = false;
    i = j;
  }
  return st0;
}

/* ---- C++ (OpenFOAM sources, coded #{ #} blocks) ---- */
const CPP_INIT = Object.freeze({ m: 0 });
const CPP_COM = Object.freeze({ m: 1 });   // inside /* */
const CPP_KW = new Set(['if', 'else', 'for', 'while', 'do', 'switch', 'case', 'default', 'break', 'continue', 'return',
  'goto', 'try', 'catch', 'throw', 'new', 'delete', 'this', 'class', 'struct', 'union', 'enum', 'namespace', 'using',
  'typedef', 'typename', 'template', 'public', 'private', 'protected', 'virtual', 'override', 'final', 'static', 'inline',
  'const', 'constexpr', 'mutable', 'volatile', 'extern', 'friend', 'operator', 'sizeof', 'true', 'false', 'nullptr',
  'explicit', 'noexcept', 'static_cast', 'dynamic_cast', 'const_cast', 'reinterpret_cast', 'auto', 'decltype']);
const CPP_TYPES = new Set(['void', 'bool', 'char', 'int', 'long', 'short', 'unsigned', 'signed', 'float', 'double', 'size_t',
  'scalar', 'label', 'vector', 'point', 'tensor', 'symmTensor', 'sphericalTensor', 'word', 'string', 'fileName', 'Switch',
  'scalarField', 'vectorField', 'labelList', 'wordList', 'pointField', 'tensorField', 'Field', 'List', 'UList', 'tmp',
  'autoPtr', 'refPtr', 'dictionary', 'Time', 'fvMesh', 'polyMesh', 'fvPatch', 'fvMatrix', 'fvScalarMatrix', 'fvVectorMatrix',
  'volScalarField', 'volVectorField', 'volTensorField', 'volSymmTensorField', 'surfaceScalarField', 'surfaceVectorField',
  'pointScalarField', 'fvPatchScalarField', 'fvPatchVectorField', 'fvPatchField', 'dimensionedScalar', 'dimensionedVector',
  'dimensionSet', 'IOobject', 'Function1', 'PatchFunction1', 'objectRegistry', 'Ostream', 'Istream', 'Type', 'Zero']);
const CPP_BUILTIN = new Set(['Info', 'Pout', 'Perr', 'endl', 'nl', 'tab', 'forAll', 'forAllConstIters', 'forAllIters',
  'FatalError', 'FatalErrorInFunction', 'FatalIOErrorInFunction', 'WarningInFunction', 'exit', 'abort', 'mag', 'magSqr',
  'sqr', 'sqrt', 'pow', 'exp', 'log', 'sin', 'cos', 'tan', 'max', 'min', 'gMax', 'gMin', 'gSum', 'gAverage', 'sum',
  'average', 'operator==', 'TypeName', 'defineTypeNameAndDebug', 'addToRunTimeSelectionTable', 'makePatchTypeField']);
const RE_CPP_ID = /[A-Za-z_]\w*/y;
const RE_CPP_NUM = /(?:0[xX][\da-fA-F']+|(?:\d[\d']*\.?\d*|\.\d+)(?:[eE][-+]?\d+)?)[uUlLfF]*/y;

function lexCpp(s, st0, out) {
  const n = s.length;
  let i = 0, m = st0.m;
  if (m === 1) {
    const e = s.indexOf('*/');
    if (e < 0) { if (out) out.push(0, n, 'c'); return CPP_COM; }
    if (out) out.push(0, e + 2, 'c');
    i = e + 2; m = 0;
  }
  // preprocessor line: #include <x>, #define …
  if (i === 0) {
    const pp = /^(\s*)#\s*[A-Za-z_]\w*/.exec(s);
    if (pp) {
      if (out) out.push(pp[1].length, pp[0].length, 'd');
      i = pp[0].length;
      const inc = /^\s*<[^>]*>/.exec(s.slice(i));
      if (inc) { if (out) out.push(i, i + inc[0].length, 's'); i += inc[0].length; }
    }
  }
  while (i < n) {
    const ch = s[i];
    if (ch === ' ' || ch === '\t') { i++; continue; }
    if (ch === '/' && s[i + 1] === '/') { if (out) out.push(i, n, 'c'); return CPP_INIT; }
    if (ch === '/' && s[i + 1] === '*') {
      const e = s.indexOf('*/', i + 2);
      if (e < 0) { if (out) out.push(i, n, 'c'); return CPP_COM; }
      if (out) out.push(i, e + 2, 'c');
      i = e + 2;
      continue;
    }
    if (ch === '"' || ch === "'") {
      let j = i + 1;
      while (j < n && s[j] !== ch) j += s[j] === '\\' ? 2 : 1;
      j = Math.min(n, j + 1);
      if (out) out.push(i, j, 's');
      i = j;
      continue;
    }
    if (/\d/.test(ch) || (ch === '.' && /\d/.test(s[i + 1] || ''))) {
      RE_CPP_NUM.lastIndex = i;
      if (RE_CPP_NUM.test(s)) { if (out) out.push(i, RE_CPP_NUM.lastIndex, 'n'); i = RE_CPP_NUM.lastIndex; continue; }
    }
    if (/[A-Za-z_]/.test(ch)) {
      RE_CPP_ID.lastIndex = i;
      RE_CPP_ID.test(s);
      const j = RE_CPP_ID.lastIndex;
      const w = s.slice(i, j);
      if (out) {
        if (CPP_KW.has(w)) out.push(i, j, 'k');
        else if (CPP_TYPES.has(w) || /^(vol|surface|point|fvPatch|fvsPatch)\w*Field$/.test(w)) out.push(i, j, 'b');
        else if (CPP_BUILTIN.has(w)) out.push(i, j, 'm');
        else if (s[j] === ':' && s[j + 1] === ':') out.push(i, j, 'v');
      }
      i = j;
      continue;
    }
    if (out && '{}()[];,<>=+-*/%&|!~^?:.'.includes(ch)) out.push(i, i + 1, 'p');
    i++;
  }
  return m === 0 ? CPP_INIT : CPP_COM;
}

const PLAIN_INIT = Object.freeze({});
const lexPlain = (s, st0) => st0;

const LANGS = {
  foam: { lex: lexFoam, init: FOAM_INIT, comment: '//' },
  cpp: { lex: lexCpp, init: CPP_INIT, comment: '//' },
  shell: { lex: lexShell, init: SH_INIT, comment: '#' },
  plain: { lex: lexPlain, init: PLAIN_INIT, comment: '//' },
};
const normLang = (l) => (LANGS[l] ? l : 'plain');

/* ================================================================================================
 * helpers
 * ============================================================================================== */

function computeLineStarts(text) {
  const ls = [0];
  let i = text.indexOf('\n');
  while (i >= 0) { ls.push(i + 1); i = text.indexOf('\n', i + 1); }
  return ls;
}

/** Index of the line containing offset `off`. */
function lineOf(ls, off) {
  let lo = 0, hi = ls.length - 1;
  while (lo < hi) { const m = (lo + hi + 1) >>> 1; if (ls[m] <= off) lo = m; else hi = m - 1; }
  return lo;
}

function firstGreater(arr, v) {
  let lo = 0, hi = arr.length;
  while (lo < hi) { const m = (lo + hi) >>> 1; if (arr[m] > v) hi = m; else lo = m + 1; }
  return lo;
}

function commonPrefix(a, b) {
  const n = Math.min(a.length, b.length);
  const CH = 2048;
  let i = 0;
  while (i + CH <= n && a.slice(i, i + CH) === b.slice(i, i + CH)) i += CH;
  while (i < n && a.charCodeAt(i) === b.charCodeAt(i)) i++;
  return i;
}

/** Length of the common suffix of a and b, at most maxLen. */
function commonSuffix(a, b, maxLen) {
  const CH = 2048;
  const la = a.length, lb = b.length;
  let i = 0;
  while (i + CH <= maxLen && a.slice(la - i - CH, la - i) === b.slice(lb - i - CH, lb - i)) i += CH;
  while (i < maxLen && a.charCodeAt(la - 1 - i) === b.charCodeAt(lb - 1 - i)) i++;
  return i;
}

/** Render text with lexer tokens (flat triples) and decorations [{s,e,c}] into HTML spans. */
function renderSegments(text, toks, decos) {
  let html = '';
  if (!decos || !decos.length) {
    let pos = 0;
    if (toks) {
      for (let k = 0; k < toks.length; k += 3) {
        const a = toks[k], b = toks[k + 1];
        if (b <= a) continue;
        if (a > pos) html += esc(text.slice(pos, a));
        html += `<span class="ed-${toks[k + 2]}">${esc(text.slice(a, b))}</span>`;
        pos = b;
      }
    }
    if (pos < text.length) html += esc(text.slice(pos));
    return html;
  }
  const len = text.length;
  const cuts = [0, len];
  if (toks) for (let k = 0; k < toks.length; k += 3) cuts.push(toks[k], toks[k + 1]);
  for (const d of decos) cuts.push(clamp(d.s, 0, len), clamp(d.e, 0, len));
  cuts.sort((x, y) => x - y);
  let ti = 0;
  for (let k = 0; k < cuts.length - 1; k++) {
    const a = cuts[k], b = cuts[k + 1];
    if (b <= a) continue;
    if (toks) while (ti < toks.length && toks[ti + 1] <= a) ti += 3;
    let cls = toks && ti < toks.length && toks[ti] <= a ? `ed-${toks[ti + 2]}` : '';
    for (const d of decos) if (d.s <= a && d.e >= b) cls += (cls ? ' ' : '') + d.c;
    const t = esc(text.slice(a, b));
    html += cls ? `<span class="${cls}">${t}</span>` : t;
  }
  return html;
}

function visualCol(line, col) {
  let v = 0;
  for (let i = 0; i < col && i < line.length; i++) v = line[i] === '\t' ? (Math.floor(v / 4) + 1) * 4 : v + 1;
  return v;
}

/* ================================================================================================
 * CodeEditor
 * ============================================================================================== */

export class CodeEditor {
  /**
   * @param {HTMLElement} container
   * @param {{value?:string, language?:'foam'|'plain'|'shell', readOnly?:boolean,
   *          onChange?:(value:string, editor:CodeEditor)=>void, onSave?:(value:string, editor:CodeEditor)=>void}} [options]
   */
  constructor(container, options = {}) {
    if (!container) throw new TypeError('CodeEditor: container element is required');
    const o = options || {};
    this.container = container;
    this._lang = normLang(o.language ?? 'foam');
    this._lex = LANGS[this._lang].lex;
    this._onChange = typeof o.onChange === 'function' ? o.onChange : null;
    this._onSave = typeof o.onSave === 'function' ? o.onSave : null;
    this._markers = new Map(); // 0-based line -> {severity (highest), items: [{severity, message}]}
    this._find = { open: false, repl: false, q: '', cs: false, re: false, starts: [], ends: [], cur: -1, err: false, origin: 0 };
    this._bm = null;
    this._activeLine = 0;
    this._focused = false;
    this._version = 0;
    this._decoVersion = 0;
    this._renderKey = '';
    this._text = '';
    this._ls = [0];
    this._states = [LANGS[this._lang].init];
    this._statesValid = 1;
    this._lowerCache = null;
    this._clean = '';
    this._disposed = false;
    this._build();
    this._measure();
    this._bind();
    this.setReadOnly(!!o.readOnly);
    this.setValue(o.value ?? '');
  }

  /* ---------------------------------------------------------------- DOM */

  _build() {
    const root = document.createElement('div');
    root.className = `ed-root ed-lang-${this._lang}`;
    root.innerHTML = `
      <div class="ed-gutter" aria-hidden="true"><div class="ed-gutter-in"></div></div>
      <div class="ed-main">
        <div class="ed-layer" aria-hidden="true"><div class="ed-deco"></div><div class="ed-hl"></div></div>
        <textarea class="ed-input" spellcheck="false" wrap="off" autocomplete="off" autocorrect="off"
          autocapitalize="off" aria-label="Code editor" aria-multiline="true"></textarea>
        <div class="ed-find" hidden role="search">
          <div class="ed-find-row">
            <button type="button" class="ed-fbtn ed-find-tg" data-act="toggle" title="Toggle replace (Ctrl+H)" aria-label="Toggle replace">&#x25B8;</button>
            <input class="ed-find-q" type="text" placeholder="Find" spellcheck="false" aria-label="Find">
            <span class="ed-find-count" aria-live="polite"></span>
            <button type="button" class="ed-fbtn" data-act="case" title="Match case" aria-pressed="false">Aa</button>
            <button type="button" class="ed-fbtn" data-act="re" title="Regular expression" aria-pressed="false">.*</button>
            <button type="button" class="ed-fbtn" data-act="prev" title="Previous match (Shift+Enter)" aria-label="Previous match">&#x2191;</button>
            <button type="button" class="ed-fbtn" data-act="next" title="Next match (Enter)" aria-label="Next match">&#x2193;</button>
            <button type="button" class="ed-fbtn" data-act="close" title="Close (Esc)" aria-label="Close">&#x2715;</button>
          </div>
          <div class="ed-find-row ed-repl-row" hidden>
            <span class="ed-find-sp"></span>
            <input class="ed-find-r" type="text" placeholder="Replace" spellcheck="false" aria-label="Replace">
            <button type="button" class="ed-fbtn ed-fbtn-txt" data-act="repl" title="Replace (Enter)">Replace</button>
            <button type="button" class="ed-fbtn ed-fbtn-txt" data-act="replall" title="Replace all (Ctrl+Alt+Enter)">All</button>
          </div>
        </div>
      </div>
      <div class="ed-tip" hidden role="tooltip"></div>
      <span class="ed-measure" aria-hidden="true"></span>`;
    this.container.appendChild(root);
    this.root = root;
    this._gutter = root.querySelector('.ed-gutter');
    this._gutIn = root.querySelector('.ed-gutter-in');
    this._main = root.querySelector('.ed-main');
    this._deco = root.querySelector('.ed-deco');
    this._hl = root.querySelector('.ed-hl');
    this._ta = root.querySelector('.ed-input');
    this._findBar = root.querySelector('.ed-find');
    this._fq = root.querySelector('.ed-find-q');
    this._fr = root.querySelector('.ed-find-r');
    this._fcount = root.querySelector('.ed-find-count');
    this._replRow = root.querySelector('.ed-repl-row');
    this._tip = root.querySelector('.ed-tip');
    this._measureEl = root.querySelector('.ed-measure');
  }

  _measure() {
    const cs = getComputedStyle(this._ta);
    const fs = parseFloat(cs.fontSize) || 13;
    this._lh = Math.max(12, Math.round(fs * 1.5));
    this.root.style.setProperty('--ed-lh', `${this._lh}px`);
    this._padTop = parseFloat(cs.paddingTop) || 0;
    this._padLeft = parseFloat(cs.paddingLeft) || 0;
    this._hl.style.paddingLeft = `${this._padLeft}px`;
    this._measureEl.textContent = 'M'.repeat(80);
    const mw = this._measureEl.getBoundingClientRect().width;
    this._measuredOk = mw > 0;
    this._charW = mw / 80 || fs * 0.6;
    this._gutterDigits = 0;
    this._updateGutterWidth();
  }

  _updateGutterWidth() {
    const digits = Math.max(3, String(this._ls.length).length);
    if (digits === this._gutterDigits) return;
    this._gutterDigits = digits;
    this._gutter.style.width = `${Math.ceil(digits * this._charW + 30)}px`;
  }

  _bind() {
    const ta = this._ta;
    const h = this._h = {
      input: () => this._onInput(),
      scroll: () => { this._hideTip(); this._render(); },
      keydown: (e) => this._onKeyDown(e),
      focus: () => { this._focused = true; this.root.classList.add('ed-focused'); this._caretNow(); },
      blur: () => { this._focused = false; this.root.classList.remove('ed-focused'); this._decoVersion++; this._render(); },
      caret: () => this._caretSoon(),
      selchange: () => { if (document.activeElement === ta) this._caretSoon(); },
      mousemove: (e) => this._onHover(e),
      mouseleave: () => this._hideTip(),
      gutWheel: (e) => { ta.scrollTop += e.deltaMode === 1 ? e.deltaY * this._lh : e.deltaY; ta.scrollLeft += e.deltaX; e.preventDefault(); },
      gutDown: (e) => this._onGutterDown(e),
      findInput: () => this._updateFind(true),
      findKey: (e) => this._onFindKey(e),
      findClick: (e) => this._onFindClick(e),
      replKey: (e) => this._onReplKey(e),
      fonts: () => { if (!this._disposed) { this._measure(); this._render(true); } },
    };
    ta.addEventListener('input', h.input);
    ta.addEventListener('scroll', h.scroll, { passive: true });
    ta.addEventListener('keydown', h.keydown);
    ta.addEventListener('focus', h.focus);
    ta.addEventListener('blur', h.blur);
    ta.addEventListener('select', h.caret);
    ta.addEventListener('keyup', h.caret);
    ta.addEventListener('mouseup', h.caret);
    ta.addEventListener('mousemove', h.mousemove);
    ta.addEventListener('mouseleave', h.mouseleave);
    document.addEventListener('selectionchange', h.selchange);
    this._gutter.addEventListener('wheel', h.gutWheel, { passive: false });
    this._gutter.addEventListener('mousedown', h.gutDown);
    this._gutter.addEventListener('mousemove', h.mousemove);
    this._gutter.addEventListener('mouseleave', h.mouseleave);
    this._fq.addEventListener('input', h.findInput);
    this._fq.addEventListener('keydown', h.findKey);
    this._fr.addEventListener('keydown', h.replKey);
    this._findBar.addEventListener('click', h.findClick);
    this._ro = new ResizeObserver(() => {
      if (!this._measuredOk) this._measure(); // was created while hidden
      this._render(true);
    });
    this._ro.observe(this._main);
    if (document.fonts && document.fonts.ready) document.fonts.ready.then(h.fonts).catch(() => {});
  }

  /* ---------------------------------------------------------------- public API */

  getValue() { return this._ta.value; }

  /** Replace the whole text (resets undo history and marks the editor clean). */
  setValue(text, { keepScroll = false } = {}) {
    const ta = this._ta;
    const st = ta.scrollTop, sl = ta.scrollLeft, ss = ta.selectionStart, se = ta.selectionEnd;
    ta.value = text == null ? '' : String(text);
    this._text = ta.value; // textarea normalises line breaks to \n
    this._clean = this._text;
    this._ls = computeLineStarts(this._text);
    this._resetStates();
    this._version++;
    this._lowerCache = null;
    this._updateGutterWidth();
    if (keepScroll) {
      const n = this._text.length;
      ta.setSelectionRange(Math.min(ss, n), Math.min(se, n));
      ta.scrollTop = st; ta.scrollLeft = sl;
    } else {
      ta.setSelectionRange(0, 0);
      ta.scrollTop = 0; ta.scrollLeft = 0;
    }
    if (this._find.open) this._updateFind(false);
    this._caretNow(true);
    this._render(true);
  }

  setReadOnly(b) {
    this._ta.readOnly = !!b;
    this.root.classList.toggle('ed-ro', !!b);
    this._replRow.querySelectorAll('input,button').forEach((el) => { el.disabled = !!b; });
  }

  setLanguage(lang) {
    const l = normLang(lang);
    this.root.classList.remove(`ed-lang-${this._lang}`);
    this._lang = l;
    this._lex = LANGS[l].lex;
    this.root.classList.add(`ed-lang-${l}`);
    this._resetStates();
    this._render(true);
  }

  getLanguage() { return this._lang; }

  /** Scroll to 1-based line n, place the caret there (selecting the line by default) and flash it. */
  gotoLine(n, { select = true, flash = true } = {}) {
    const ta = this._ta;
    const i = clamp((Number(n) | 0) - 1, 0, this._ls.length - 1);
    const a = this._ls[i];
    const b = a + this._lineText(i).length;
    ta.focus({ preventScroll: true });
    ta.setSelectionRange(a, select ? b : a);
    ta.scrollTop = Math.max(0, this._padTop + i * this._lh - Math.round(ta.clientHeight / 3));
    ta.scrollLeft = 0;
    if (flash) this._flash(i);
    this._caretNow(true);
    this._render();
  }

  /** 1-based caret position. */
  getCursor() {
    const off = this._ta.selectionStart;
    const line = lineOf(this._ls, off);
    return { line: line + 1, col: off - this._ls[line] + 1 };
  }

  /** Markers: [{ line (1-based), severity: 'error'|'warning'|'info', message }]. Replaces existing markers. */
  setMarkers(list) {
    this._markers.clear();
    for (const mk of list || []) {
      if (!mk) continue;
      const i = (Number(mk.line) | 0) - 1;
      if (i < 0) continue;
      const sev = SEV_RANK[mk.severity] ? mk.severity : 'info';
      const msg = mk.message == null ? '' : String(mk.message);
      const prev = this._markers.get(i);
      if (prev) {
        if (SEV_RANK[sev] > SEV_RANK[prev.severity]) prev.severity = sev;
        prev.items.push({ severity: sev, message: msg });
      } else {
        this._markers.set(i, { severity: sev, items: [{ severity: sev, message: msg }] });
      }
    }
    this._decoVersion++;
    this._render(true);
  }

  clearMarkers() { this.setMarkers([]); }

  /** Open the find bar with `query` and jump to the first match at/after the caret. Returns the match count. */
  find(query) {
    this._openFind(this._find.repl, query == null ? undefined : String(query), false);
    return this._find.starts.length;
  }

  findNext() { this._step(1); }
  findPrev() { this._step(-1); }

  /** Replace the current match (and move to the next one). */
  replace(replacement) {
    const F = this._find;
    if (this._ta.readOnly || !F.q) return;
    if (F.cur < 0 || F.cur >= F.starts.length) { this._step(1); return; }
    const a = F.starts[F.cur], b = F.ends[F.cur];
    let rep = replacement != null ? String(replacement) : this._fr.value;
    if (F.re) {
      try { rep = this._text.slice(a, b).replace(new RegExp(F.q, F.cs ? 'm' : 'mi'), rep); } catch { /* keep literal */ }
    }
    const back = document.activeElement;
    this._insert(rep, a, b);
    F.origin = a + rep.length;
    this._updateFind(true);
    if (back && back !== this._ta && this._findBar.contains(back)) back.focus();
  }

  /** Replace all matches of the current (or given) query. Returns the number of replacements. */
  replaceAll(query, replacement) {
    if (this._ta.readOnly) return 0;
    if (query != null) { this._fq.value = String(query); this._updateFind(false); }
    const F = this._find;
    if (!F.q || F.err || !F.starts.length) return 0;
    const rep = replacement != null ? String(replacement) : this._fr.value;
    let re;
    try { re = new RegExp(F.re ? F.q : escRe(F.q), F.cs ? 'gm' : 'gmi'); } catch { return 0; }
    const v = this._ta.value;
    let count = 0;
    const nv = v.replace(re, (...args) => {
      count++;
      if (!F.re) return rep;
      const m = args[0];
      try { return m.replace(new RegExp(F.q, F.cs ? 'm' : 'mi'), rep); } catch { return rep; }
    });
    if (nv === v) return 0;
    const st = this._ta.scrollTop, sl = this._ta.scrollLeft;
    const back = document.activeElement;
    this._insert(nv, 0, v.length);
    this._ta.setSelectionRange(0, 0);
    this._ta.scrollTop = st; this._ta.scrollLeft = sl;
    this._updateFind(false);
    if (back && back !== this._ta && this._findBar.contains(back)) back.focus();
    this._render(true);
    return count;
  }

  closeFind() {
    const F = this._find;
    if (!F.open) return;
    F.open = false;
    this._findBar.hidden = true;
    this._decoVersion++;
    const ta = this._ta;
    const s = ta.selectionStart, e = ta.selectionEnd, st = ta.scrollTop, sl = ta.scrollLeft;
    ta.focus({ preventScroll: true });
    ta.setSelectionRange(s, e);
    ta.scrollTop = st; ta.scrollLeft = sl;
    this._render(true);
  }

  isDirty() { return this._ta.value !== this._clean; }
  markClean() { this._clean = this._ta.value; }
  focus() { this._ta.focus(); }

  dispose() {
    if (this._disposed) return;
    this._disposed = true;
    document.removeEventListener('selectionchange', this._h.selchange);
    this._ro?.disconnect();
    if (this._caretRaf) cancelAnimationFrame(this._caretRaf);
    clearTimeout(this._findTimer);
    this.root.remove();
  }

  /* ---------------------------------------------------------------- text model */

  _resetStates() {
    this._states = [LANGS[this._lang].init];
    this._statesValid = 1;
    this._renderKey = '';
  }

  _lineText(i) {
    const ls = this._ls;
    const a = ls[i];
    const b = i + 1 < ls.length ? ls[i + 1] - 1 : this._text.length;
    return this._text.slice(a, b);
  }

  /** Make sure lexer states [0..upTo] are valid (states[i] = state at the start of line i). */
  _ensureStates(upTo) {
    const S = this._states;
    const n = this._ls.length;
    const lim = Math.min(upTo, n);
    let k = this._statesValid;
    if (k > lim) return;
    const lex = this._lex;
    for (; k <= lim; k++) S[k] = lex(this._lineText(k - 1), S[k - 1], null);
    this._statesValid = k;
  }

  _onInput() {
    const v = this._ta.value;
    const old = this._text;
    if (v === old) return;
    const p = commonPrefix(old, v);
    const oldLs = this._ls;
    const changedLine = lineOf(oldLs, p);
    this._text = v;
    this._ls = computeLineStarts(v);
    const delta = this._ls.length - oldLs.length;
    if (delta && this._markers.size) {
      const s = commonSuffix(old, v, Math.min(old.length, v.length) - p);
      this._shiftMarkers(oldLs, old.length, p, s, delta);
    }
    this._statesValid = Math.min(this._statesValid, changedLine + 1);
    this._version++;
    this._lowerCache = null;
    this._updateGutterWidth();
    if (this._find.open) {
      clearTimeout(this._findTimer);
      if (v.length < 400000) this._updateFind(false);
      else this._findTimer = setTimeout(() => this._updateFind(false), 200);
    }
    this._caretNow(true);
    this._render();
    if (this._onChange) {
      try { this._onChange(v, this); } catch (err) { console.error(err); }
    }
  }

  /** Keep markers attached to their text when lines are inserted/deleted above or at them. */
  _shiftMarkers(oldLs, oldLen, p, s, delta) {
    const endOff = oldLen - s;
    const a = lineOf(oldLs, p), b = lineOf(oldLs, endOff);
    const bIntact = endOff === oldLs[b]; // line b starts at/after the edited region
    const n = this._ls.length;
    const out = new Map();
    for (const [i, m] of this._markers) {
      let ni;
      if (i < a) ni = i;
      else if (i > b || (i === b && bIntact)) ni = i + delta;
      else if (i === a && p > oldLs[a]) ni = i; // first line only partially edited
      else continue; // the marked line was replaced/deleted
      if (ni >= 0 && ni < n && !out.has(ni)) out.set(ni, m);
    }
    this._markers = out;
    this._decoVersion++;
  }

  /* ---------------------------------------------------------------- rendering */

  _render(force = false) {
    if (this._disposed) return;
    const ta = this._ta;
    const st = ta.scrollTop, sl = ta.scrollLeft;
    const h = ta.clientHeight || this._main.clientHeight;
    const lh = this._lh, P = this._padTop;
    const nLines = this._ls.length;
    const first = clamp(Math.floor((st - P) / lh) - OVERSCAN, 0, nLines - 1);
    const last = clamp(Math.floor((st - P + h) / lh) + OVERSCAN, 0, nLines - 1);
    const key = `${first}:${last}:${this._version}:${this._decoVersion}:${this._lang}:${this._focused}`;
    if (force || key !== this._renderKey) {
      this._renderKey = key;
      this._renderLines(first, last);
    }
    const ty = P + first * lh - st;
    this._hl.style.transform = `translate(${-sl}px, ${ty}px)`;
    this._gutIn.style.transform = `translateY(${ty}px)`;
    this._deco.style.transform = `translate(${-sl}px, ${P - st}px)`;
  }

  _renderLines(first, last) {
    this._ensureStates(last + 1);
    const S = this._states;
    const foam = this._lang === 'foam';
    let html = '', gut = '';
    for (let i = first; i <= last; i++) {
      const text = this._lineText(i);
      const s0 = S[i];
      let cls = 'ed-l';
      if (foam && (s0.hd || (S[i + 1] && S[i + 1].hd))) cls += ' ed-hdr';
      if (foam && s0.m === 2) cls += ' ed-verb';
      const mk = this._markers.get(i);
      if (mk) cls += ` ed-mk-${mk.severity}`;
      const act = i === this._activeLine && this._focused;
      if (act) cls += ' ed-act';
      html += `<div class="${cls}">${this._lineHTML(i, text, s0)}</div>`;
      gut += `<div class="ed-g${i === this._activeLine ? ' ed-g-act' : ''}${mk ? ` ed-g-${mk.severity}` : ''}" data-line="${i}">${i + 1}</div>`;
    }
    this._hl.innerHTML = html;
    this._hl.style.minWidth = `${Math.max(this._ta.scrollWidth, this._ta.clientWidth)}px`;
    this._gutIn.innerHTML = gut;
  }

  _lineHTML(i, text, s0) {
    const shown = text.length > LONG_LINE ? text.slice(0, LONG_LINE) : text;
    let toks = null;
    if (this._lang !== 'plain' && shown.length) {
      toks = [];
      this._lex(shown, s0, toks);
    }
    const decos = this._decosFor(i, shown.length);
    let html = renderSegments(shown, toks, decos);
    if (shown.length < text.length) html += esc(text.slice(LONG_LINE));
    return html;
  }

  _decosFor(i, len) {
    const ls = this._ls[i], le = ls + len;
    let out = null;
    const F = this._find;
    if (F.open && F.starts.length) {
      let k = firstGreater(F.ends, ls);
      while (k < F.starts.length && F.starts[k] < le) {
        (out ||= []).push({ s: Math.max(F.starts[k], ls) - ls, e: Math.min(F.ends[k], le) - ls, c: k === F.cur ? 'ed-fm ed-fm-cur' : 'ed-fm' });
        k++;
      }
    }
    if (this._bm && this._focused) {
      for (const off of this._bm.pos) {
        if (off >= ls && off < le) (out ||= []).push({ s: off - ls, e: off - ls + 1, c: this._bm.bad ? 'ed-bm-bad' : 'ed-bm' });
      }
    }
    if (out && out.length > 1) out.sort((a, b) => a.s - b.s);
    return out;
  }

  _flash(i) {
    const el = document.createElement('div');
    el.className = 'ed-flash';
    el.style.top = `${i * this._lh}px`;
    el.style.width = `${Math.max(this._ta.scrollWidth, this._ta.clientWidth)}px`;
    this._deco.appendChild(el);
    setTimeout(() => el.remove(), 1700);
  }

  _scrollToOffset(off) {
    const ta = this._ta;
    const line = lineOf(this._ls, off);
    const y = this._padTop + line * this._lh;
    const h = ta.clientHeight;
    if (y < ta.scrollTop || y + this._lh > ta.scrollTop + h) ta.scrollTop = Math.max(0, y - Math.round(h / 3));
    const text = this._lineText(line);
    const x = this._padLeft + visualCol(text, off - this._ls[line]) * this._charW;
    const w = ta.clientWidth;
    if (x < ta.scrollLeft + 16 || x > ta.scrollLeft + w - 48) ta.scrollLeft = Math.max(0, x - Math.round(w / 2));
  }

  /* ---------------------------------------------------------------- caret: active line + bracket match */

  _caretSoon() {
    if (!this._caretRaf) this._caretRaf = requestAnimationFrame(() => { this._caretRaf = 0; this._caretNow(); });
  }

  _caretNow(silent = false) {
    const ta = this._ta;
    const s = ta.selectionStart, e = ta.selectionEnd;
    const head = ta.selectionDirection === 'backward' ? s : e;
    const line = lineOf(this._ls, head);
    let changed = false;
    if (line !== this._activeLine) { this._activeLine = line; changed = true; }
    const bm = s === e ? this._bracketAt(s) : null;
    const same = (!bm && !this._bm) || (bm && this._bm && bm.bad === this._bm.bad && bm.pos.join() === this._bm.pos.join());
    if (!same) { this._bm = bm; changed = true; }
    if (changed) {
      this._decoVersion++;
      if (!silent) this._render();
    }
  }

  _bracketAt(pos) {
    const t = this._text;
    const OPEN = '({[', CLOSE = ')}]';
    let at = -1;
    const after = t[pos], before = t[pos - 1];
    if (after && (OPEN.includes(after) || CLOSE.includes(after))) at = pos;
    else if (before && (OPEN.includes(before) || CLOSE.includes(before))) at = pos - 1;
    if (at < 0) return null;
    const ch = t[at];
    const LIMIT = 400000;
    const oi = OPEN.indexOf(ch);
    if (oi >= 0) {
      const close = CLOSE[oi];
      let depth = 0;
      for (let k = at; k < t.length && k - at < LIMIT; k++) {
        const c = t[k];
        if (c === ch) depth++;
        else if (c === close && --depth === 0) return { pos: [at, k], bad: false };
      }
      return { pos: [at], bad: true };
    }
    const open = OPEN[CLOSE.indexOf(ch)];
    let depth = 0;
    for (let k = at; k >= 0 && at - k < LIMIT; k--) {
      const c = t[k];
      if (c === ch) depth++;
      else if (c === open && --depth === 0) return { pos: [k, at], bad: false };
    }
    return { pos: [at], bad: true };
  }

  /* ---------------------------------------------------------------- editing commands */

  /** Insert text through the browser's editing pipeline so native undo/redo keeps working. */
  _insert(text, a, b) {
    const ta = this._ta;
    if (a != null) ta.setSelectionRange(a, b ?? a);
    if (document.activeElement !== ta) ta.focus({ preventScroll: true });
    if (text === '' && ta.selectionStart === ta.selectionEnd) return;
    let ok = false;
    try {
      ok = text === '' ? document.execCommand('delete', false) : document.execCommand('insertText', false, text);
    } catch { ok = false; }
    if (!ok) {
      ta.setRangeText(text, ta.selectionStart, ta.selectionEnd, 'end');
      this._onInput();
    }
  }

  _onKeyDown(e) {
    const mod = e.ctrlKey || e.metaKey;
    const k = e.key;
    if (mod && !e.altKey && !e.shiftKey && (k === 's' || k === 'S')) {
      e.preventDefault();
      if (this._onSave) { try { this._onSave(this.getValue(), this); } catch (err) { console.error(err); } }
      return;
    }
    if (mod && !e.altKey && (k === 'f' || k === 'F')) { e.preventDefault(); this._openFind(false); return; }
    if (mod && !e.altKey && (k === 'h' || k === 'H')) { e.preventDefault(); this._openFind(true); return; }
    if (k === 'F3') { e.preventDefault(); if (!this._find.open) this._openFind(false); else this._step(e.shiftKey ? -1 : 1); return; }
    if (k === 'Escape' && this._find.open) { e.preventDefault(); this.closeFind(); return; }
    if (this._ta.readOnly || e.isComposing || e.keyCode === 229) return;
    if (mod && !e.altKey && (k === '/' || e.code === 'Slash')) { e.preventDefault(); this._toggleComment(); return; }
    if (k === 'Tab' && !mod && !e.altKey) { e.preventDefault(); this._indent(e.shiftKey); return; }
    if (k === 'Enter' && !mod && !e.altKey && !e.shiftKey) { e.preventDefault(); this._newline(); return; }
    if ((k === '}' || k === ')') && !mod && !e.altKey) { if (this._electric(k)) e.preventDefault(); }
  }

  _lineRange(s, e) {
    const v = this._ta.value;
    const ls = v.lastIndexOf('\n', s - 1) + 1;
    const le = e > s && v[e - 1] === '\n' ? e - 1 : e;
    let end = v.indexOf('\n', le);
    if (end < 0) end = v.length;
    return [ls, end];
  }

  _indent(outdent) {
    const ta = this._ta, v = ta.value;
    const s = ta.selectionStart, e = ta.selectionEnd;
    const multi = v.slice(s, e).includes('\n');
    if (!outdent && !multi) {
      const ls = v.lastIndexOf('\n', s - 1) + 1;
      const col = visualCol(v.slice(ls, s), s - ls);
      this._insert(' '.repeat(4 - (col % 4)));
      return;
    }
    const [ls, end] = this._lineRange(s, e);
    const block = v.slice(ls, end);
    const lines = block.split('\n');
    const out = outdent
      ? lines.map((l) => l.replace(/^(?: {1,4}|\t)/, ''))
      : lines.map((l) => (l.length ? INDENT + l : l));
    const text = out.join('\n');
    if (text === block) return;
    const d0 = out[0].length - lines[0].length;
    const dAll = text.length - block.length;
    this._insert(text, ls, end);
    if (multi) ta.setSelectionRange(s === ls ? ls : Math.max(ls, s + d0), Math.max(ls, e + dAll));
    else { const c = Math.max(ls, s + d0); ta.setSelectionRange(c, Math.max(c, e + d0)); }
  }

  _newline() {
    const ta = this._ta, v = ta.value;
    const s = ta.selectionStart, e = ta.selectionEnd;
    const ls = v.lastIndexOf('\n', s - 1) + 1;
    const before = v.slice(ls, s);
    const indent = /^[ \t]*/.exec(before)[0];
    const trimmed = before.replace(/\s+$/, '');
    const lastCh = trimmed[trimmed.length - 1];
    let extra = (lastCh === '{' || lastCh === '(' || lastCh === '[') ? INDENT : '';
    if (this._lang === 'shell' && /(?:^|\s)(?:then|do|else)$/.test(trimmed)) extra = INDENT;
    const nextCh = v[e];
    const pairClose = extra && ((lastCh === '{' && nextCh === '}') || (lastCh === '(' && nextCh === ')') || (lastCh === '[' && nextCh === ']'));
    if (pairClose) {
      this._insert(`\n${indent}${extra}\n${indent}`);
      const caret = s + 1 + indent.length + extra.length;
      ta.setSelectionRange(caret, caret);
    } else {
      this._insert(`\n${indent}${extra}`);
    }
  }

  /** Typing } or ) on a whitespace-only line re-indents it to the matching opener's indentation. */
  _electric(ch) {
    const ta = this._ta, v = ta.value;
    const s = ta.selectionStart;
    if (s !== ta.selectionEnd) return false;
    const ls = v.lastIndexOf('\n', s - 1) + 1;
    const before = v.slice(ls, s);
    if (!before.length || !/^[ \t]+$/.test(before)) return false;
    const open = ch === '}' ? '{' : '(';
    let depth = 0, k = ls - 1;
    for (; k >= 0 && ls - k < 200000; k--) {
      const c = v[k];
      if (c === ch) depth++;
      else if (c === open) { if (depth === 0) break; depth--; }
    }
    let target;
    if (k >= 0) {
      const ols = v.lastIndexOf('\n', k - 1) + 1;
      target = /^[ \t]*/.exec(v.slice(ols, k + 1))[0];
    } else {
      target = before.length >= 4 ? before.slice(0, -4) : '';
    }
    if (target === before) return false;
    this._insert(target + ch, ls, s);
    return true;
  }

  _toggleComment() {
    const ta = this._ta, v = ta.value;
    const tok = LANGS[this._lang].comment;
    const [ls, end] = this._lineRange(ta.selectionStart, ta.selectionEnd);
    const lines = v.slice(ls, end).split('\n');
    const nonEmpty = lines.filter((l) => l.trim());
    if (!nonEmpty.length) return;
    const all = nonEmpty.every((l) => l.trimStart().startsWith(tok));
    let out;
    if (all) {
      const re = new RegExp(`^(\\s*)${escRe(tok)} ?`);
      out = lines.map((l) => l.replace(re, '$1'));
    } else {
      const minInd = Math.min(...nonEmpty.map((l) => /^[ \t]*/.exec(l)[0].length));
      out = lines.map((l) => (l.trim() ? `${l.slice(0, minInd)}${tok} ${l.slice(minInd)}` : l));
    }
    const text = out.join('\n');
    this._insert(text, ls, end);
    ta.setSelectionRange(ls, ls + text.length);
  }

  _onGutterDown(e) {
    const el = e.target.closest('.ed-g');
    if (!el) return;
    e.preventDefault();
    const i = Number(el.dataset.line);
    const a = this._ls[i];
    const b = i + 1 < this._ls.length ? this._ls[i + 1] : this._text.length;
    const ta = this._ta;
    const st = ta.scrollTop, sl = ta.scrollLeft;
    ta.focus({ preventScroll: true });
    ta.setSelectionRange(a, b);
    ta.scrollTop = st; ta.scrollLeft = sl;
    this._caretNow();
  }

  /* ---------------------------------------------------------------- marker tooltips */

  _onHover(e) {
    if (e.buttons) { this._hideTip(); return; }
    if (!this._markers.size) return;
    const rect = this._main.getBoundingClientRect();
    const y = e.clientY - rect.top + this._ta.scrollTop - this._padTop;
    const i = Math.floor(y / this._lh);
    const mk = this._markers.get(i);
    if (!mk) { this._hideTip(); return; }
    if (this._tipLine !== i) {
      this._tipLine = i;
      this._tip.innerHTML = mk.items.map((it) =>
        `<div class="ed-tip-item ed-tip-${it.severity}"><span class="ed-tip-sev">${it.severity}</span>${esc(it.message)}</div>`).join('');
    }
    this._tip.hidden = false;
    const rr = this.root.getBoundingClientRect();
    const tw = this._tip.offsetWidth, th = this._tip.offsetHeight;
    let x = e.clientX - rr.left + 12;
    let ty = (rect.top - rr.top) + this._padTop + (i + 1) * this._lh - this._ta.scrollTop + 4;
    if (x + tw > rr.width - 4) x = Math.max(4, rr.width - tw - 4);
    if (ty + th > rr.height - 4) ty = ty - th - this._lh - 8;
    this._tip.style.transform = `translate(${Math.round(x)}px, ${Math.round(Math.max(2, ty))}px)`;
  }

  _hideTip() {
    if (!this._tip.hidden) this._tip.hidden = true;
    this._tipLine = -1;
  }

  /* ---------------------------------------------------------------- find / replace */

  _openFind(withReplace, query, focusInput = true) {
    const F = this._find;
    const ta = this._ta;
    F.open = true;
    if (withReplace) F.repl = true;
    this._findBar.hidden = false;
    this._replRow.hidden = !F.repl;
    this._findBar.classList.toggle('ed-find-repl', F.repl);
    if (query !== undefined) this._fq.value = query;
    else {
      const sel = ta.value.slice(ta.selectionStart, ta.selectionEnd);
      if (sel && !sel.includes('\n') && sel.length < 200) this._fq.value = sel;
    }
    F.origin = ta.selectionStart;
    if (focusInput) {
      const target = withReplace && this._fq.value ? this._fr : this._fq;
      target.focus();
      target.select();
    }
    this._updateFind(true);
  }

  _lower() {
    if (this._lowerCache === null) this._lowerCache = this._text.toLowerCase();
    return this._lowerCache;
  }

  _updateFind(jump) {
    const F = this._find;
    const q = this._fq.value;
    const prevCur = F.cur;
    F.q = q; F.err = false;
    F.starts = []; F.ends = [];
    if (q) {
      const text = this._text;
      if (F.re) {
        let re = null;
        try { re = new RegExp(q, F.cs ? 'gm' : 'gmi'); } catch { F.err = true; }
        if (re) {
          let m;
          while ((m = re.exec(text)) && F.starts.length < MAX_MATCHES) {
            if (!m[0].length) { re.lastIndex++; continue; }
            F.starts.push(m.index); F.ends.push(m.index + m[0].length);
          }
        }
      } else {
        const hay = F.cs ? text : this._lower();
        const nd = F.cs ? q : q.toLowerCase();
        let i = hay.indexOf(nd);
        while (i >= 0 && F.starts.length < MAX_MATCHES) {
          F.starts.push(i); F.ends.push(i + nd.length);
          i = hay.indexOf(nd, i + nd.length);
        }
      }
    }
    const n = F.starts.length;
    if (!n) F.cur = -1;
    else if (jump) {
      const k = firstGreater(F.starts, F.origin - 1);
      F.cur = k < n ? k : 0;
      this._selectMatch(F.cur);
    } else {
      F.cur = clamp(prevCur, -1, n - 1);
    }
    this._updateFindCount();
    this._decoVersion++;
    this._render();
  }

  _updateFindCount() {
    const F = this._find;
    const n = F.starts.length;
    let t = '';
    if (F.err) t = 'Invalid regex';
    else if (F.q) t = n ? `${F.cur >= 0 ? F.cur + 1 : '?'} of ${n}${n >= MAX_MATCHES ? '+' : ''}` : 'No results';
    this._fcount.textContent = t;
    this._findBar.classList.toggle('ed-find-none', !!F.q && (F.err || !n));
  }

  _selectMatch(k) {
    const F = this._find;
    const a = F.starts[k], b = F.ends[k];
    const ta = this._ta;
    ta.setSelectionRange(a, b);
    this._scrollToOffset(a);
    this._caretNow(true);
  }

  _step(dir) {
    const F = this._find;
    if (!F.open) { this._openFind(F.repl); return; }
    const n = F.starts.length;
    if (!n) return;
    if (F.cur < 0) {
      const pos = this._ta.selectionEnd;
      const k = firstGreater(F.starts, pos - 1);
      F.cur = dir > 0 ? (k < n ? k : 0) : (k - 1 >= 0 ? k - 1 : n - 1);
    } else {
      F.cur = (F.cur + dir + n) % n;
    }
    this._selectMatch(F.cur);
    this._updateFindCount();
    this._decoVersion++;
    this._render();
  }

  _onFindKey(e) {
    if (e.key === 'Enter') { e.preventDefault(); this._step(e.shiftKey ? -1 : 1); }
    else if (e.key === 'Escape') { e.preventDefault(); this.closeFind(); }
    else if (e.key === 'F3') { e.preventDefault(); this._step(e.shiftKey ? -1 : 1); }
    else if ((e.ctrlKey || e.metaKey) && (e.key === 'h' || e.key === 'H')) { e.preventDefault(); this._toggleRepl(); }
    else if ((e.ctrlKey || e.metaKey) && (e.key === 'f' || e.key === 'F')) { e.preventDefault(); this._fq.select(); }
  }

  _onReplKey(e) {
    if (e.key === 'Enter') {
      e.preventDefault();
      if ((e.ctrlKey || e.metaKey) && e.altKey) this.replaceAll();
      else this.replace();
    } else if (e.key === 'Escape') { e.preventDefault(); this.closeFind(); }
  }

  _toggleRepl() {
    const F = this._find;
    F.repl = !F.repl;
    this._replRow.hidden = !F.repl;
    this._findBar.classList.toggle('ed-find-repl', F.repl);
    (F.repl ? this._fr : this._fq).focus();
  }

  _onFindClick(e) {
    const b = e.target.closest('button[data-act]');
    if (!b) return;
    const F = this._find;
    switch (b.dataset.act) {
      case 'toggle': this._toggleRepl(); break;
      case 'case':
        F.cs = !F.cs; b.classList.toggle('ed-on', F.cs); b.setAttribute('aria-pressed', String(F.cs));
        F.origin = this._ta.selectionStart; this._updateFind(true); break;
      case 're':
        F.re = !F.re; b.classList.toggle('ed-on', F.re); b.setAttribute('aria-pressed', String(F.re));
        F.origin = this._ta.selectionStart; this._updateFind(true); break;
      case 'prev': this._step(-1); break;
      case 'next': this._step(1); break;
      case 'close': this.closeFind(); break;
      case 'repl': this.replace(); break;
      case 'replall': this.replaceAll(); break;
      default: break;
    }
  }
}

export default CodeEditor;
