// Çözüm ayarları paneli (fvSolution)
import { api } from '../api.js';
import { S, loadDict, setDict, dictOps, invalidateDicts, scope, solverInfo, getIn, R, isMultiRegion, regionKind } from '../store.js';
import { h, btn, icon, iconBtn, section, toast, row, input, select, clear, promptDialog, empty, confirmDialog } from '../ui.js';
import { bindFields, control, specToField } from '../forms.js';
import { navigate } from '../actions.js';

const F = 'system/fvSolution';

export default async function render(root) {
  const sc = scope();
  const d = await loadDict(F, true);
  if (isMultiRegion()) {
    root.appendChild(h('div.info-box', `Bölge: ${S.region} (${regionKind() === 'solid' ? 'katı' : 'akışkan'}) — system/${S.region}/fvSolution. Diğer bölgeler için üst çubuktaki "Bölge" seçimini değiştirin.`));
  }
  if (!d.exists) {
    root.appendChild(empty('system/fvSolution yok.', 'cpu', btn('Şablondan oluştur', async () => {
      await api.post('template/dict', { case: S.case, ...R(), kind: 'fvSolution', params: { solver: S.summary.application, simType: S.summary.simulationType, model: S.summary.model } });
      invalidateDicts(F);
      navigate('solution');
    }, { small: true })));
    return;
  }
  const data = d.data;
  const cat = S.catalog;
  // ---- linear solvers
  const solvers = data.solvers || {};
  const ssec = section(`Lineer çözücüler (${Object.keys(solvers).length})`, { actions: [iconBtn('plus', 'Ekle', async () => {
    const k = await promptDialog('Alan adı veya regex (ör. T, "(U|k|omega)", p_rghFinal)', '');
    if (!k) return;
    const isP = /^"?p/.test(k);
    await setDict(F, ['solvers', k], isP ? { solver: 'GAMG', smoother: 'GaussSeidel', tolerance: '1e-06', relTol: '0.05' }
      : { solver: 'smoothSolver', smoother: 'symGaussSeidel', tolerance: '1e-06', relTol: '0.1' });
    navigate('solution');
  })] });
  for (const [k, v] of Object.entries(solvers)) ssec.body.appendChild(solverCard(k, v, solvers));
  root.appendChild(ssec);
  // ---- algorithm
  const sinfo = solverInfo();
  const algos = ['SIMPLE', 'PIMPLE', 'PISO', 'potentialFlow', 'stressAnalysis'].filter((a) => a in data || (sinfo && sinfo.algo === a));
  for (const a of algos) {
    const sec = section(`Algoritma: ${a}`, {});
    sec.dataset.focus = `solution:${a}`;
    if (!(a in data)) {
      sec.body.appendChild(h('div.warn-box', `${sinfo ? S.summary.application : 'Çözücü'} ${a} sözlüğü bekliyor ama yok. `,
        btn('Oluştur', async () => { await setDict(F, [a, 'nNonOrthogonalCorrectors'], '0'); navigate('solution'); }, { small: true })));
      root.appendChild(sec);
      continue;
    }
    const spec = cat.ALGO_PARAMS[a] || [['nNonOrthogonalCorrectors', 'scalar', '0', 'Ortogonal olmayan düzeltici']];
    const fields = spec.map((p) => {
      const f = specToField(p);
      f.focus = `solution:${a}/${p[0]}`;
      if (p[0] === 'pRefCell') f.help = 'Kapalı alanlarda (hiçbir sınırda basınç sabit değilse) basınç seviyesini sabitler.';
      if (p[0] === 'consistent') f.help = 'SIMPLEC: genellikle daha hızlı yakınsar; p için gevşetme gerekmez (U 0.9 yeterli).';
      if (p[0] === 'nOuterCorrectors') f.help = '>1 ise PIMPLE modu: büyük Courant sayılarında kararlılık sağlar.';
      return f;
    });
    sec.body.appendChild(bindFields(F, data, fields, { base: [a] }));
    const known = new Set(spec.map((p) => p[0]).concat(['residualControl', 'outerCorrectorResidualControl']));
    const extra = Object.entries(data[a] || {}).filter(([k, v]) => !known.has(k) && typeof v === 'string');
    for (const [k, v] of extra) sec.body.appendChild(row(k, h('span.hstack.grow', input(v, (nv) => setDict(F, [a, k], nv || null)),
      iconBtn('x', 'Kaldır', async () => { await setDict(F, [a, k], null); navigate('solution'); }))));
    if (a === 'SIMPLE' || a === 'PIMPLE') sec.body.appendChild(residualControl(data, a, a === 'PIMPLE' ? 'outerCorrectorResidualControl' : 'residualControl'));
    root.appendChild(sec);
  }
  // ---- relaxation
  const rf = data.relaxationFactors || {};
  const rsec = section('Gevşetme katsayıları (relaxationFactors)', {});
  for (const grp of ['fields', 'equations']) {
    const g = rf[grp] || {};
    rsec.body.appendChild(h('div.form-heading', grp === 'fields' ? 'fields (alan gevşetme: p, rho)' : 'equations (denklem gevşetme: U, k, ε, h…)'));
    for (const [k, v] of Object.entries(g)) {
      rsec.body.appendChild(h('div.scheme-row', { dataset: { focus: `${F}:relaxationFactors/${grp}/${k}` } }, h('span.key', k),
        input(typeof v === 'string' ? v : '', (nv) => setDict(F, ['relaxationFactors', grp, k], nv || null), { cls: 'num' }),
        iconBtn('x', 'Kaldır', async () => { await setDict(F, ['relaxationFactors', grp, k], null); navigate('solution'); })));
    }
    rsec.body.appendChild(btn(`+ ${grp}`, async () => {
      const k = await promptDialog('Alan/denklem adı veya regex (ör. U, p, ".*")', '');
      if (!k) return;
      await setDict(F, ['relaxationFactors', grp, k], grp === 'fields' ? '0.3' : '0.7');
      navigate('solution');
    }, { small: true, ghost: true }));
  }
  rsec.body.appendChild(h('div.muted', 'SIMPLE (consistent no): p 0.3, U 0.7 klasik değerlerdir. SIMPLEC (consistent yes): p gevşetmesiz, U 0.9. Geçici çözümlerde genellikle 1.'));
  root.appendChild(rsec);
  // ---- other top-level
  const known = new Set(['solvers', 'relaxationFactors', ...algos, 'SIMPLE', 'PIMPLE', 'PISO', 'potentialFlow', 'stressAnalysis']);
  const other = Object.entries(data).filter(([k]) => !known.has(k));
  if (other.length) {
    const osec = section('Diğer', { open: false });
    for (const [k, v] of other) osec.body.appendChild(row(k, h('span.mono', typeof v === 'string' ? v : JSON.stringify(v))));
    root.appendChild(osec);
  }
  root.appendChild(h('div.btn-row', btn('Ham dosyayı düzenle', () => navigate('files', { file: F }), { small: true, icon: 'file' }),
    btn('Şablondan yeniden üret…', async () => {
      if (!await confirmDialog('fvSolution çözücü ve türbülans modeline göre yeniden üretilsin mi? (mevcut hali geçmişe yedeklenir)')) return;
      await api.post('template/dict', { case: S.case, ...R(), kind: 'fvSolution', params: { solver: S.summary.application, simType: S.summary.simulationType || 'laminar', model: S.summary.model || 'kOmegaSST' } });
      invalidateDicts(F);
      navigate('solution');
    }, { small: true, icon: 'refresh' })));
  sc.on('files-changed', (f) => { if (f === F || f === '*') navigate('solution'); });
  return () => sc.dispose();
}

function solverCard(key, v, all) {
  const cat = S.catalog;
  const card = h('div.card', { dataset: { focus: `solvers:${key.replace(/"/g, '')}` } });
  const name = key;
  card.appendChild(h('div.card-head', h('span.card-title.mono', name),
    iconBtn('copy', 'Final kopyası oluştur', async () => {
      const fk = key.startsWith('"') ? `${key.slice(0, -1)}Final"` : `${key}Final`;
      await setDict(F, ['solvers', fk], { [`$${key.replace(/"/g, '')}`]: '', relTol: '0' });
      navigate('solution');
    }),
    iconBtn('trash', 'Kaldır', async () => { await setDict(F, ['solvers', key], null); navigate('solution'); })));
  if (!v || typeof v !== 'object') { card.appendChild(h('div.mono', String(v))); return card; }
  const macros = Object.keys(v).filter((k) => k.startsWith('$'));
  if (macros.length) card.appendChild(h('div.muted', `Miras: ${macros.join(', ')} (üzerine yazılan değerler aşağıda)`));
  const solver = v.solver;
  const spec = cat.LINEAR_SOLVERS[solver];
  const solverSel = control({ type: 'sel', opts: Object.entries(cat.LINEAR_SOLVERS).map(([k, s]) => [k, `${k} — ${s.desc}`]) }, solver, async (nv) => {
    const defs = {};
    for (const p of (cat.LINEAR_SOLVERS[nv] || { params: [] }).params) if (p[2] !== '' && ['preconditioner', 'smoother'].includes(p[0])) defs[p[0]] = p[2];
    const ops = [{ op: 'set', path: ['solvers', key, 'solver'], value: nv }];
    for (const k of ['preconditioner', 'smoother', 'nSweeps', 'nCellsInCoarsestLevel', 'cacheAgglomeration', 'agglomerator', 'mergeLevels', 'nPreSweeps', 'nPostSweeps']) {
      if (k in v && !(cat.LINEAR_SOLVERS[nv] || { params: [] }).params.some((p) => p[0] === k)) ops.push({ op: 'delete', path: ['solvers', key, k] });
    }
    for (const [k, dv] of Object.entries(defs)) ops.push({ op: 'set', path: ['solvers', key, k], value: dv });
    await dictOps(F, ops);
    navigate('solution');
  });
  card.appendChild(row('solver', solverSel, spec ? spec.desc : null));
  const fields = [];
  for (const p of (spec ? spec.params : [])) fields.push(specToField(p));
  for (const p of cat.SOLVER_COMMON) fields.push(specToField(p));
  const extraKeys = ['nAlphaCorr', 'nAlphaSubCycles', 'cAlpha', 'MULESCorr', 'nLimiterIter', 'momentumPredictor'];
  for (const k of extraKeys) if (k in v) fields.push({ k, label: k, type: k === 'MULESCorr' ? 'bool' : 'num' });
  const { bindFields: bf } = { bindFields };
  card.appendChild(bf(F, { solvers: { [key]: v } }, fields, { base: ['solvers', key] }));
  if (solver === 'PCG' && !/^"?(p|pcorr|Phi|p_rgh)/.test(key)) card.appendChild(h('div.error-box', 'PCG yalnızca simetrik matrisler (basınç) içindir. Bu alan için PBiCGStab veya smoothSolver kullanın.'));
  void all;
  return card;
}

function residualControl(data, algo, key) {
  const rc = getIn(data, [algo, key], {}) || {};
  const box = h('div', h('div.form-heading', `${key} (yakınsama kriteri — tüm alanlar sağlanınca çözüm durur)`));
  for (const [k, v] of Object.entries(rc)) {
    box.appendChild(h('div.scheme-row', h('span.key', k),
      input(typeof v === 'string' ? v : JSON.stringify(v), (nv) => setDict(F, [algo, key, k], nv || null), { cls: 'num' }),
      iconBtn('x', 'Kaldır', async () => { await setDict(F, [algo, key, k], null); navigate('solution'); })));
  }
  box.appendChild(btn('+ kriter', async () => {
    const k = await promptDialog('Alan adı veya regex (ör. p, U, "(k|omega)")', '');
    if (!k) return;
    await setDict(F, [algo, key, k], algo === 'PIMPLE' ? { tolerance: '1e-4', relTol: '0' } : '1e-4');
    navigate('solution');
  }, { small: true, ghost: true }));
  return box;
}
