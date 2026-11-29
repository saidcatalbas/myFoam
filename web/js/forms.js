// myFoam — schema-driven forms bound to OpenFOAM dictionaries
import { h, row, input, select, toggle, vecInput, isTrue, unq, toast } from './ui.js';
import { setDict, getIn, S } from './store.js';

const NUM_RE = /^[-+]?(\d+\.?\d*|\.\d+)([eE][-+]?\d+)?$/;

/**
 * Field descriptor:
 *  { k, path?, label, type: 'num'|'text'|'sel'|'bool'|'vec'|'combo'|'word'|'raw'|'str',
 *    opts?: array | () => array, help?, unit?, def?, when?: (data)=>bool, focus?, wide? }
 */
export function bindFields(file, data, fields, opts = {}) {
  const wrap = h('div.form', { class: opts.cls || '' });
  const base = opts.base || [];
  for (const f of fields) {
    if (f.when && !f.when(data)) continue;
    if (f.heading) { wrap.appendChild(h('div.form-heading', f.heading)); continue; }
    const path = base.concat(f.path || [f.k]);
    const cur = getIn(data, path.slice(base.length ? 0 : 0), undefined);
    const val = getIn(data, path);
    const ctl = control(f, val, (v) => commit(file, path, v, f, opts));
    wrap.appendChild(row(f.label || f.k, ctl, f.help, { unit: f.unit, focus: f.focus || `${file}:${path.join('/')}`, cls: f.wide ? 'wide' : '' }));
    void cur;
  }
  return wrap;
}

export function control(f, val, onChange) {
  const v = typeof val === 'string' ? val : (val === undefined ? undefined : JSON.stringify(val));
  const def = f.def !== undefined ? String(f.def) : '';
  switch (f.type) {
    case 'bool':
      return toggle(v === undefined ? f.def : v, (on) => {
        const style = boolStyle(v);
        onChange(on ? style[0] : style[1]);
      });
    case 'sel': {
      const options = typeof f.opts === 'function' ? f.opts() : f.opts;
      return select(options, v === undefined ? '' : unq(v), (x) => onChange(f.quote ? `"${x}"` : x),
        { placeholder: def ? `varsayılan (${def})` : '—' });
    }
    case 'vec':
      return vecInput(v === undefined ? f.def : v, (x) => onChange(x));
    case 'combo': {
      const id = 'dl-' + Math.random().toString(36).slice(2);
      const options = typeof f.opts === 'function' ? f.opts() : f.opts;
      const dl = h('datalist', { id }, options.map((o) => h('option', { value: Array.isArray(o) ? o[0] : o }, Array.isArray(o) ? o[1] : '')));
      const el = input(v ?? '', (x) => onChange(x.trim()), { placeholder: def, list: id });
      return h('span.combo', el, dl);
    }
    case 'num': {
      const el = input(v ?? '', (x) => {
        const t = x.trim();
        if (t && !NUM_RE.test(t) && !t.startsWith('$') && !t.startsWith('#')) {
          el.classList.add('invalid');
          toast(`'${f.label || f.k}': sayı bekleniyor`, 'warn');
          return;
        }
        el.classList.remove('invalid');
        onChange(t);
      }, { placeholder: def, cls: 'num' });
      return el;
    }
    case 'str':
      return input(unq(v ?? ''), (x) => onChange(x.trim() ? `"${x.trim()}"` : ''), { placeholder: def });
    case 'raw': {
      const ta = h('textarea.inp.raw', { rows: f.rows || 3, spellcheck: false, placeholder: def }, v ?? '');
      ta.addEventListener('change', () => onChange(ta.value.trim()));
      return ta;
    }
    default:
      return input(v ?? '', (x) => onChange(x.trim()), { placeholder: def });
  }
}

export function boolStyle(v) {
  const s = String(v ?? '').toLowerCase();
  if (s === 'yes' || s === 'no') return ['yes', 'no'];
  if (s === 'on' || s === 'off') return ['on', 'off'];
  return ['true', 'false'];
}

async function commit(file, path, value, f, opts) {
  try {
    await setDict(file, path, value === '' ? null : value, { create: opts.create });
    opts.onChange && opts.onChange(path, value);
  } catch (e) {
    toast(`Kaydedilemedi (${path.join('/')}): ${e.message}`, 'error');
  }
}

/** Convert catalog param spec [key, kind, default, label] -> field descriptor. */
export function specToField(spec, fieldClass) {
  const [k, kind, def, label] = spec;
  const f = { k, label: label || k, def: def ?? undefined };
  if (kind === 'scalar') f.type = 'num';
  else if (kind === 'vector') f.type = 'vec';
  else if (kind === 'bool') f.type = 'bool';
  else if (kind === 'word') f.type = 'text';
  else if (kind === 'raw' || kind === 'scalarField') f.type = 'text';
  else if (kind && kind.startsWith('select:')) { f.type = 'sel'; f.opts = kind.slice(7).split('|'); }
  else if (kind === 'value') f.type = fieldClass === 'vector' ? 'uvec' : 'uscalar';
  else f.type = 'text';
  return f;
}

/** Input for "uniform X" / "uniform (x y z)" values with raw fallback. */
export function uniformInput(value, isVector, onChange) {
  const v = value === undefined || value === null ? '' : String(value);
  const isUniform = /^uniform\s/.test(v) || v === '';
  const wrap = h('span.uval');
  const render = (rawMode) => {
    wrap.innerHTML = '';
    if (!rawMode) {
      const inner = v.replace(/^uniform\s*/, '');
      if (isVector) {
        wrap.appendChild(vecInput(inner, (x) => onChange(`uniform ${x}`)));
      } else {
        wrap.appendChild(input(inner, (x) => {
          const t = x.trim();
          if (t && !NUM_RE.test(t)) { toast('Sayı bekleniyor', 'warn'); return; }
          onChange(t === '' ? '' : `uniform ${t}`);
        }, { cls: 'num', placeholder: isVector ? '(0 0 0)' : '0' }));
      }
    } else {
      wrap.appendChild(input(v, (x) => onChange(x.trim()), { placeholder: 'uniform 0 / $internalField / nonuniform ...' }));
    }
    const sw = h('button.mini-switch', { type: 'button', title: rawMode ? 'Basit giriş' : 'Ham giriş ($internalField, nonuniform, ...)' }, rawMode ? 'u' : '{}');
    sw.addEventListener('click', (e) => { e.preventDefault(); render(!rawMode); });
    wrap.appendChild(sw);
  };
  render(!isUniform || v.includes('$') || v.includes('nonuniform') || (v.startsWith('{')));
  return wrap;
}

export function fieldIsVector(name) {
  const fi = S.catalog && S.catalog.FIELD_INFO[name];
  if (fi) return fi.class === 'volVectorField';
  return ['U', 'D', 'Urel', 'UMean'].includes(name);
}
