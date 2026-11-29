// Kontrol (controlDict) ve fonksiyon nesneleri paneli
import { api } from '../api.js';
import { S, loadDict, setDict, dictOps, invalidateDicts, scope, solverInfo, getIn } from '../store.js';
import { h, btn, icon, iconBtn, section, toast, row, input, select, clear, promptDialog, fmt, modal, toggle, vecInput, isTrue, confirmDialog } from '../ui.js';
import { bindFields } from '../forms.js';
import { navigate } from '../actions.js';

const F = 'system/controlDict';

export default async function render(root) {
  const sc = scope();
  const d = await loadDict(F, true);
  const data = d.data || {};
  const sinfo = solverInfo();
  const steady = sinfo ? sinfo.steady : false;
  const info = h('div.info-box');
  const updateInfo = () => {
    const st = +data.startTime || 0;
    const et = +data.endTime || 0;
    const dt = +data.deltaT || 1;
    const wi = +data.writeInterval || 1;
    const wc = data.writeControl || 'timeStep';
    const steps = (et - st) / dt;
    const writes = wc === 'timeStep' ? steps / wi : (et - st) / wi;
    info.textContent = `${steady ? 'İterasyon' : 'Zaman adımı'} ≈ ${isFinite(steps) ? Math.round(steps).toLocaleString(mfLocale()) : '?'} · yazma ≈ ${isFinite(writes) ? Math.round(writes) : '?'} kez` +
      (S.mesh && S.mesh.nCells && isFinite(writes) ? ` · tahmini disk ≈ ${fmt(writes * S.mesh.nCells * 8 * 8 / 1e6, 3)} MB` : '') +
      (isTrue(data.adjustTimeStep) ? ` · adaptif Δt (maxCo ${data.maxCo || '?'})` : '');
  };
  updateInfo();
  const onChange = (p, v) => { data[p[0]] = v; updateInfo(); };
  root.appendChild(section('Zaman kontrolü', {}, info, bindFields(F, data, [
    { k: 'application', label: 'Uygulama', type: 'text', help: 'Çözücüyü Fizik panelinden değiştirmeniz önerilir (gerekli dosyaları da hazırlar).' },
    { k: 'startFrom', label: 'Başlangıç', type: 'sel', opts: [['startTime', 'startTime'], ['firstTime', 'firstTime'], ['latestTime', 'latestTime (kaldığı yerden devam)']] },
    { k: 'startTime', label: 'startTime', type: 'num', unit: 's' },
    { k: 'stopAt', label: 'Bitiş koşulu', type: 'sel', opts: ['endTime', 'writeNow', 'noWriteNow', 'nextWrite'] },
    { k: 'endTime', label: steady ? 'Bitiş (iterasyon)' : 'Bitiş zamanı', type: 'num', unit: steady ? '' : 's' },
    { k: 'deltaT', label: steady ? 'deltaT (kararlıda 1)' : 'Zaman adımı Δt', type: 'num', unit: steady ? '' : 's' },
    { k: 'adjustTimeStep', label: 'Adaptif zaman adımı', type: 'bool', when: () => !steady },
    { k: 'maxCo', label: 'Maks Courant', type: 'num', when: () => !steady, help: 'PIMPLE (nOuterCorrectors 1) için ≤1; PISO için <1; LES için 0.3-0.5.' },
    { k: 'maxAlphaCo', label: 'Maks arayüz Courant', type: 'num', when: () => !steady && sinfo && sinfo.family === 'vof' },
    { k: 'maxDeltaT', label: 'Maks Δt', type: 'num', when: () => !steady },
  ], { onChange })));
  root.appendChild(section('Yazma', {}, bindFields(F, data, [
    { k: 'writeControl', label: 'Yazma kontrolü', type: 'sel', opts: [['timeStep', 'timeStep (her N adım)'], ['runTime', 'runTime (her N saniye)'], ['adjustable', 'adjustable (adaptif Δt ile)'], ['clockTime', 'clockTime'], ['cpuTime', 'cpuTime']] },
    { k: 'writeInterval', label: 'Yazma aralığı', type: 'num' },
    { k: 'purgeWrite', label: 'Son N zamanı tut (0 = hepsi)', type: 'num' },
    { k: 'writeFormat', label: 'Biçim', type: 'sel', opts: [['binary', 'binary (hızlı, küçük)'], ['ascii', 'ascii (okunabilir)']] },
    { k: 'writePrecision', label: 'Hassasiyet', type: 'num' },
    { k: 'writeCompression', label: 'Sıkıştırma', type: 'sel', opts: ['off', 'on'] },
    { k: 'timeFormat', label: 'Zaman biçimi', type: 'sel', opts: ['general', 'fixed', 'scientific'] },
    { k: 'timePrecision', label: 'Zaman hassasiyeti', type: 'num' },
    { k: 'runTimeModifiable', label: 'Çalışırken değişiklikleri oku', type: 'bool', help: 'Açıkken bu paneldeki değişiklikler çalışan çözücüye anında yansır (ör. endTime, deltaT, şemalar).' },
  ], { onChange })));
  root.appendChild(section('Kütüphaneler', { open: !!data.libs }, bindFields(F, data, [
    { k: 'libs', label: 'libs', type: 'text', def: '(...)', help: 'Ek kütüphaneler, ör. (fieldFunctionObjects) veya özel BC kütüphaneniz.' },
  ])));
  root.appendChild(functionsSection(data));
  root.appendChild(h('div.btn-row', btn('Ham dosyayı düzenle', () => navigate('files', { file: F }), { small: true, icon: 'file' })));
  sc.on('files-changed', (f) => { if (f === F || f === '*') navigate('control'); });
  return () => sc.dispose();
}

// ---------------------------------------------------------------------------
function functionsSection(data) {
  const cat = S.catalog;
  const fns = data.functions || {};
  const sec = section(`Fonksiyon nesneleri (${Object.keys(fns).length})`, { actions: [iconBtn('plus', 'Ekle', (e) => addFoDialog())] });
  sec.dataset.focus = `${F}:functions`;
  if (typeof fns !== 'object' || !Object.keys(fns).length) sec.body.appendChild(h('div.muted', 'Çalışma sırasında kuvvet, y+, prob, kesit vb. hesaplamak için fonksiyon nesnesi ekleyin.'));
  for (const [name, v] of Object.entries(fns)) {
    if (name.startsWith('#')) {
      sec.body.appendChild(h('div.hstack', icon('link', 14), h('span.mono.grow', `${name.replace(/@\d+$/, '')} ${v}`),
        iconBtn('x', 'Kaldır', async () => { await setDict(F, ['functions', name], null); navigate('control'); })));
      continue;
    }
    if (!v || typeof v !== 'object') continue;
    const enabled = !('enabled' in v) || isTrue(v.enabled);
    const card = h('div.card', { dataset: { focus: `fo:${name}` } });
    card.appendChild(h('div.card-head',
      toggle(enabled, (on) => setDict(F, ['functions', name, 'enabled'], on ? null : 'false'), { title: 'Etkin' }),
      h('span.card-title.mono', name), h('span.badge', v.type || '?'),
      iconBtn('trash', 'Kaldır', async () => { await setDict(F, ['functions', name], null); navigate('control'); })));
    const fo = cat.FUNCTION_OBJECTS[v.type] || cat.FUNCTION_OBJECTS[Object.keys(cat.FUNCTION_OBJECTS).find((k) => (cat.FUNCTION_OBJECTS[k].type || k) === v.type)];
    const body = h('div.form');
    for (const [k, val] of Object.entries(v)) {
      if (['type', 'enabled'].includes(k)) continue;
      const str = typeof val === 'string' ? val : JSON.stringify(val);
      const inp = input(str, (nv) => setDict(F, ['functions', name, k], nv || null));
      if (typeof val !== 'string') inp.disabled = true;
      const lab = fo && fo.params.find((p) => p[0] === k);
      body.appendChild(row(lab && lab[3] ? `${k}` : k, inp, lab ? lab[3] : null));
    }
    body.appendChild(btn('+ parametre', async () => {
      const k = await promptDialog('Parametre adı', '');
      if (!k) return;
      const nv = await promptDialog(`${k} değeri`, '');
      if (nv === null) return;
      await setDict(F, ['functions', name, k], nv);
      navigate('control');
    }, { small: true, ghost: true }));
    card.appendChild(body);
    sec.body.appendChild(card);
  }
  return sec;
}

function addFoDialog() {
  const cat = S.catalog;
  const st = { kind: 'forceCoeffs', name: '', params: {} };
  const patches = (S.mesh && S.mesh.patches || []).filter((p) => p.type === 'wall').map((p) => p.name);
  const allPatches = (S.mesh && S.mesh.patches || []).map((p) => p.name);
  const fields = (S.summary.fields || S.summary.fields0 || []).map((f) => f.name);
  const body = h('div.stack');
  const form = h('div.form');
  const draw = () => {
    clear(form);
    const fo = cat.FUNCTION_OBJECTS[st.kind];
    form.appendChild(row('Ad', input(st.name || st.kind, (v) => { st.name = v; })));
    for (const [k, kind, def, label] of fo.params) {
      if (st.params[k] === undefined) {
        if (kind === 'patches') st.params[k] = `(${patches.join(' ')})`;
        else if (kind === 'patch') st.params[k] = allPatches.find((p) => /outlet/.test(p)) || allPatches[0] || '';
        else if (kind === 'fields' || kind === 'fieldsAvg') st.params[k] = `(${fields.filter((f) => ['U', 'p', 'p_rgh', 'T'].includes(f)).join(' ') || def})`;
        else st.params[k] = def;
      }
      let ctl;
      if (kind === 'vector') ctl = vecInput(st.params[k], (v) => { st.params[k] = v; });
      else if (kind === 'bool') ctl = toggle(st.params[k], (v) => { st.params[k] = v ? 'true' : 'false'; });
      else if (kind && kind.startsWith('select:')) ctl = select(kind.slice(7).split('|'), st.params[k], (v) => { st.params[k] = v; });
      else if (kind === 'patch') ctl = select(allPatches, st.params[k], (v) => { st.params[k] = v; });
      else ctl = input(st.params[k] ?? '', (v) => { st.params[k] = v; }, { live: 50 });
      form.appendChild(row(label || k, ctl));
    }
    if (st.kind === 'forceCoeffs') form.appendChild(h('div.muted', 'Sıkıştırılamaz çözücülerde rho rhoInf; ve gerçek yoğunluk rhoInf ile verilir. Aref: ön kesit alanı (sürükleme) veya kanat alanı (kaldırma).'));
  };
  const sel = select(Object.entries(cat.FUNCTION_OBJECTS).map(([k, f]) => [k, `${f.label} (${k})`]), st.kind, (v) => { st.kind = v; st.params = {}; st.name = ''; draw(); });
  body.append(row('Tür', sel), form);
  draw();
  modal({
    title: 'Fonksiyon nesnesi ekle', body, wide: false, actions: [{ label: 'Vazgeç' }, { label: 'Ekle', primary: true, onClick: async () => {
      const fo = cat.FUNCTION_OBJECTS[st.kind];
      const name = (st.name || st.kind).replace(/[^\w.-]/g, '_');
      const v = buildFo(st.kind, fo, st.params);
      await setDict(F, ['functions', name], v);
      toast(`${name} eklendi`, 'ok');
      navigate('control', [`fo:${name}`]);
    } }],
  });
}

export function buildFo(kind, fo, P) {
  const v = { type: fo.type || kind, libs: `(${fo.lib})` };
  const p = { ...P };
  if (kind === 'lineSample') {
    return { type: 'sets', libs: '(sampling)', writeControl: p.writeControl || 'writeTime', setFormat: 'raw', interpolationScheme: 'cellPoint',
      fields: p.fields, sets: { line1: { type: 'uniform', axis: 'distance', start: p.start, end: p.end, nPoints: p.nPoints } } };
  }
  if (kind === 'cuttingPlane') {
    return { type: 'surfaces', libs: '(sampling)', writeControl: p.writeControl || 'writeTime', surfaceFormat: 'vtk',
      formatOptions: { vtk: { legacy: 'true', format: 'ascii' } }, interpolationScheme: 'cellPoint', fields: p.fields,
      surfaces: { plane1: { type: 'cuttingPlane', planeType: 'pointAndNormal', pointAndNormalDict: { point: p.point, normal: p.normal }, interpolate: 'true' } } };
  }
  if (kind === 'isoSurface') {
    return { type: 'surfaces', libs: '(sampling)', writeControl: p.writeControl || 'writeTime', surfaceFormat: 'vtk',
      formatOptions: { vtk: { legacy: 'true', format: 'ascii' } }, interpolationScheme: 'cellPoint', fields: p.fields,
      surfaces: { iso1: { type: 'isoSurface', isoField: p.isoField, isoValue: p.isoValue, interpolate: 'true' } } };
  }
  if (kind === 'streamLine') {
    return { type: 'streamLine', libs: '(fieldFunctionObjects)', writeControl: p.writeControl || 'writeTime', setFormat: 'vtk', U: p.U,
      trackForward: 'true', fields: p.fields, lifeTime: p.lifeTime, nSubCycle: '5', cloud: 'particleTracks',
      seedSampleSet: { type: 'uniform', axis: 'x', start: p.start, end: p.end, nPoints: p.nPoints } };
  }
  if (kind === 'probes') {
    return { type: 'probes', libs: '(sampling)', writeControl: p.writeControl, writeInterval: p.writeInterval, fields: p.fields,
      probeLocations: p.probeLocations.trim().startsWith('((') ? p.probeLocations : `(${p.probeLocations})` };
  }
  if (kind === 'fieldAverage') {
    const flds = String(p.fields).replace(/[()]/g, '').trim().split(/\s+/).filter(Boolean);
    const list = flds.map((f) => ({ __name__: f, mean: 'on', prime2Mean: 'on', base: 'time' }));
    const r = { type: 'fieldAverage', libs: '(fieldFunctionObjects)', writeControl: p.writeControl || 'writeTime', fields: list };
    if (p.timeStart) r.timeStart = p.timeStart;
    return r;
  }
  if (kind === 'surfaceFieldValue') {
    return { type: 'surfaceFieldValue', libs: '(fieldFunctionObjects)', writeControl: p.writeControl || 'timeStep', log: 'true',
      writeFields: 'false', regionType: 'patch', name: p.patch, operation: p.operation, fields: p.fields };
  }
  if (kind === 'volFieldValue') {
    return { type: 'volFieldValue', libs: '(fieldFunctionObjects)', writeControl: p.writeControl || 'timeStep', log: 'true',
      writeFields: 'false', regionType: 'all', operation: p.operation, fields: p.fields };
  }
  if (kind === 'runTimeControl') {
    return { type: 'runTimeControl', libs: '(utilityFunctionObjects)', conditions: { condition1: { type: 'average', functionObject: 'forceCoeffs', fields: '(Cd)', tolerance: '1e-3', window: '50', windowType: 'approximate' } }, satisfiedAction: 'end' };
  }
  if (kind === 'components' || kind === 'mag') return { type: kind, libs: '(fieldFunctionObjects)', field: p.field, writeControl: 'writeTime' };
  for (const [k, val] of Object.entries(p)) {
    if (val === '' || val === undefined) continue;
    if (k === 'raw') continue;
    v[k] = val;
  }
  if (kind === 'fieldMinMax') { v.mode = 'magnitude'; v.log = 'true'; }
  if (kind === 'forces' || kind === 'forceCoeffs') { v.log = 'true'; if (!v.rho) v.rho = 'rhoInf'; }
  return v;
}
