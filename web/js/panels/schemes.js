// Şemalar paneli (fvSchemes)
import { api } from '../api.js';
import { S, loadDict, setDict, invalidateDicts, scope, lookup, solverInfo, R, isMultiRegion, regionKind } from '../store.js';
import { h, btn, icon, iconBtn, section, toast, row, input, clear, confirmDialog, promptDialog, empty } from '../ui.js';
import { navigate, validateCase } from '../actions.js';

const F = 'system/fvSchemes';
const SECTIONS = [
  ['ddtSchemes', 'Zaman türevi (ddt)', 'ddt'],
  ['gradSchemes', 'Gradyan (grad)', 'grad'],
  ['divSchemes', 'Konveksiyon / diverjans (div)', 'div'],
  ['laplacianSchemes', 'Laplasyen (difüzyon)', 'laplacian'],
  ['interpolationSchemes', 'İnterpolasyon', 'interpolation'],
  ['snGradSchemes', 'Yüzey-normal gradyan (snGrad)', 'snGrad'],
];

function options(kind, key, steady) {
  const C = S.catalog.SCHEMES;
  if (kind === 'div') {
    const fld = (key.match(/div\(\w+,([^)]+)\)/) || [])[1] || 'U';
    const out = [];
    for (const [s, d] of C.divInterp) {
      const sch = s.replace('%F', fld);
      if (steady) out.push([`bounded Gauss ${sch}`, d]);
      out.push([`Gauss ${sch}`, d]);
    }
    out.push(['Gauss linear', 'Gerilme terimleri (dev2/dev) için']);
    return out;
  }
  return C[kind] || [];
}

export default async function render(root, ctx) {
  const sc = scope();
  const d = await loadDict(F, true);
  if (isMultiRegion()) {
    root.appendChild(h('div.info-box', `Bölge: ${S.region} (${regionKind() === 'solid' ? 'katı' : 'akışkan'}) — system/${S.region}/fvSchemes. Diğer bölgeler için üst çubuktaki "Bölge" seçimini değiştirin.`));
  }
  if (!d.exists) {
    root.appendChild(empty('system/fvSchemes yok.', 'sigma', btn('Şablondan oluştur', async () => {
      await api.post('template/dict', { case: S.case, ...R(), kind: 'fvSchemes', params: { solver: S.summary.application, simType: S.summary.simulationType, model: S.summary.model } });
      invalidateDicts(F);
      navigate('schemes');
    }, { small: true })));
    return;
  }
  const data = d.data;
  const steady = /steadyState/.test((data.ddtSchemes || {}).default || '');
  // presets
  const presets = S.catalog.SCHEME_PRESETS;
  root.appendChild(section('Önayarlar', {},
    h('div.btn-row', Object.entries(presets).map(([k, p]) => btn(p.label, async () => {
      if (!await confirmDialog(`Tüm grad/div/laplacian/snGrad şemaları "${p.label}" ile güncellensin mi? (mevcut hali geçmişe yedeklenir)`)) return;
      const r = await api.post('action', { case: S.case, ...R(), action: 'schemesPreset', params: { preset: k } });
      toast(r.message, 'ok');
      invalidateDicts(F);
      navigate('schemes');
    }, { small: true }))),
    h('div.muted', 'Iraksayan bir çözümde önce "Kararlı" ile başlayıp birkaç yüz iterasyon sonra "Dengeli"ye geçmek yaygın bir stratejidir.')));
  // required terms
  const req = await requiredTerms();
  for (const [key, label, kind] of SECTIONS) {
    const sdict = data[key] || {};
    const sec = section(label, { actions: [iconBtn('plus', 'Terim ekle', async () => {
      const k = await promptDialog(`${key} içine eklenecek anahtar (ör. ${kind === 'div' ? 'div(phi,T)' : kind === 'grad' ? 'grad(U)' : 'default'})`, kind === 'div' ? 'div(phi,' : '');
      if (!k) return;
      const opts = options(kind, k, steady);
      await setDict(F, [key, k], opts[0] ? opts[0][0] : 'Gauss linear');
      navigate('schemes', [`${F}:${key}/${k}`]);
    })] });
    const entries = Object.entries(sdict);
    if (!entries.length) sec.body.appendChild(h('div.muted', 'girdi yok'));
    for (const [k, v] of entries) sec.body.appendChild(schemeRow(key, kind, k, v, steady, sdict));
    if (kind === 'div' && req.length && (sdict.default || 'none') === 'none') {
      const miss = req.filter((t) => lookup(sdict, t) === undefined);
      for (const t of miss) {
        const r = h('div.scheme-row', { dataset: { focus: `divSchemes:${t}` } }, h('span.key.missing', { title: 'Gerekli ama tanımsız' }, t),
          h('span.muted', 'eksik — çözücü bu terimi istiyor'),
          btn('Ekle', async () => {
            await setDict(F, [key, t], defaultFor(t, steady));
            navigate('schemes');
          }, { small: true }));
        sec.body.appendChild(r);
      }
    }
    root.appendChild(sec);
  }
  // wallDist & fluxRequired & others
  const other = Object.keys(data).filter((k) => !SECTIONS.some((s) => s[0] === k));
  const osec = section('Diğer (wallDist, fluxRequired, …)', { open: other.length > 0 });
  osec.body.appendChild(row('wallDist yöntemi', h('span.combo', (() => {
    const id = 'dl-wd';
    const dl = h('datalist', { id }, S.catalog.SCHEMES.wallDist.map(([v, dd]) => h('option', { value: v }, dd)));
    const el = input((data.wallDist || {}).method || '', (v) => setDict(F, ['wallDist', 'method'], v || null), { list: id, placeholder: 'meshWave' });
    return [el, dl];
  })()), 'Türbülans modelleri duvar mesafesi için wallDist ister.', { focus: `${F}:wallDist/method` }));
  for (const k of other.filter((x) => x !== 'wallDist')) {
    const v = data[k];
    osec.body.appendChild(row(k, input(typeof v === 'string' ? v : JSON.stringify(v), (nv) => setDict(F, [k], nv || null), {})));
  }
  root.appendChild(osec);
  root.appendChild(h('div.btn-row', btn('Ham dosyayı düzenle', () => navigate('files', { file: F }), { small: true, icon: 'file' }),
    btn('Ön kontrol', () => validateCase().then(() => navigate('diagnostics')), { small: true, icon: 'check' })));
  sc.on('files-changed', (f) => { if (f === F || f === '*') navigate('schemes'); });
  return () => sc.dispose();
}

function schemeRow(section, kind, key, val, steady, sdict) {
  const id = 'dl-' + Math.random().toString(36).slice(2);
  const opts = options(kind, key, steady);
  const dl = h('datalist', { id }, opts.map(([v, dd]) => h('option', { value: v }, dd)));
  const isStr = typeof val === 'string';
  const resolved = isStr && val.startsWith('$') ? sdict[val.slice(1)] : null;
  const inp = input(isStr ? val : JSON.stringify(val), (v) => setDict(F, [section, key], v || null), { list: id });
  if (!isStr) inp.disabled = true;
  const desc = opts.find(([v]) => v === val);
  const r = h('div.scheme-row', { dataset: { focus: `${F}:${section}/${key}` }, title: desc ? desc[1] : (resolved ? `→ ${resolved}` : '') },
    h('span.key', key), h('span.combo', inp, dl),
    iconBtn('x', 'Kaldır', async () => { await setDict(F, [section, key], null); navigate('schemes'); }));
  if (resolved) r.appendChild(h('span.faint', { style: { gridColumn: '2' } }, '→ ' + resolved));
  if (desc) r.appendChild(h('span.faint', { style: { gridColumn: '2' } }, desc[1]));
  return r;
}

function defaultFor(term, steady) {
  const b = steady ? 'bounded ' : '';
  if (/dev2|dev\(|div\(tau|div\(R\)|div\(sigma|nonlinear/.test(term)) return 'Gauss linear';
  if (/div\(phi,U\)|div\(rhoPhi,U\)/.test(term)) return `${b}Gauss linearUpwind grad(U)`;
  if (/div\(phi,alpha/.test(term)) return 'Gauss vanLeer';
  if (/div\(phirb/.test(term)) return 'Gauss linear';
  if (/phid,p|phiv,p|interpolate\(rho\)/.test(term)) return 'Gauss limitedLinear 1';
  return `${b}Gauss limitedLinear 1`;
}

async function requiredTerms() {
  // Ask validator which div terms are missing (single source of truth)
  try {
    const r = await api.post('validate', { case: S.case });
    return r.issues.filter((i) => i.id === 'missing-scheme').map((i) => i.where.path[1]);
  } catch {
    return [];
  }
}
