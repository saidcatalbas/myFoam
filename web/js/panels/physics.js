// Fizik & Model paneli
import { api } from '../api.js';
import { S, loadDict, invalidateDicts, refreshSummary, setDict, dictOps, solverInfo, getIn, scope, R, isMultiRegion, regionKind, regionPath } from '../store.js';
import { h, btn, icon, section, toast, modal, input, row, select, confirmDialog, toggle, clear, tabs, menu, unq } from '../ui.js';
import { bindFields } from '../forms.js';
import { CodeEditor } from '../editor.js';
import { navigate, validateCase } from '../actions.js';
import { motionSection } from './physics_motion.js';
import { mphysPhysics } from './physics_mphys.js';

export default async function render(root) {
  const sc = scope();
  const sm = S.summary;
  const cat = S.catalog;
  const app = sm.application;
  const sinfo = solverInfo(app);

  // ---- solver
  const solSec = section('Çözücü', {});
  solSec.body.append(
    h('div.hstack', h('div.grow', h('div', h('b.mono', app || '—'), sinfo ? h('span.badge', { style: { marginLeft: '8px' } }, sinfo.cat) : null),
      h('div.muted', sinfo ? sinfo.desc : 'Bu çözücü için ayrıntılı şablon yok; tüm ayarlar sözlük panellerinden ve Dosyalar\'dan düzenlenebilir.')),
    btn('Değiştir…', () => solverDialog(app), { icon: 'refresh', small: true })),
  );
  if (sinfo) solSec.body.appendChild(h('div.faint', `${sinfo.steady ? 'Kararlı' : 'Geçici'} · algoritma ${sinfo.algo} · ${sinfo.turb ? 'türbülans modelli' : 'laminer'}`));
  root.appendChild(solSec);
  if (await mphysPhysics(root, sinfo)) { root.append(motionSection() || ''); root.appendChild(extrasSection()); return () => sc.dispose(); }   // particles / combustion / cavitation / phase change (physics_mphys.js)
  const multi = isMultiRegion();
  const solid = multi && regionKind() === 'solid';
  if (multi) {
    root.appendChild(h('div.info-box', `Bölge: ${S.region} (${solid ? 'katı' : 'akışkan'}). Aşağıdaki ayarlar bu bölgenin dosyalarına yazılır `,
      h('span.mono', `(constant/${S.region}/…)`), '. Bölge listesi, malzeme ön ayarları ve ısı kaynakları: ',
      btn('Çok Bölge', () => navigate('regions'), { small: true, icon: 'layers' })));
  }

  // ---- turbulence
  const tp = await loadDict('constant/turbulenceProperties', true);
  if (!solid && (tp.exists || (sinfo && sinfo.turb))) root.appendChild(turbulenceSection(tp, sinfo));

  // ---- transport
  const tr = await loadDict('constant/transportProperties', true);
  if (tr.exists) root.appendChild(transportSection(tr.data || {}, sinfo));

  // ---- thermo
  const th = await loadDict('constant/thermophysicalProperties', true);
  if (th.exists && solid) root.appendChild(solidSection(th.data || {}));
  else if (th.exists) root.appendChild(thermoSection(th.data || {}, multi));

  // ---- gravity
  const g = await loadDict('constant/g', true);
  if (g.exists || (sinfo && ['buoy', 'boussinesq', 'vof'].includes(sinfo.family))) {
    root.appendChild(section('Yerçekimi (constant/g)', {}, g.exists ? bindFields('constant/g', g.data, [
      { k: 'value', label: 'g vektörü', type: 'vec', unit: 'm/s²', help: 'Genellikle (0 -9.81 0) veya (0 0 -9.81). Mesh\'inizin "yukarı" yönüne göre seçin.' },
    ]) : btn('constant/g oluştur', async () => {
      await api.post('dict/write', { case: S.case, path: 'constant/g', object: 'g', class: 'uniformDimensionedVectorField',
        content: { dimensions: '[0 1 -2 0 0 0 0]', value: '(0 -9.81 0)' } });
      invalidateDicts('constant/g');
      navigate('physics');
    }, { small: true })));
  }

  // ---- moving mesh (constant/dynamicMeshDict)
  root.append(motionSection() || '');
  // ---- additional models
  root.appendChild(extrasSection());
  return () => sc.dispose();
}

function turbulenceSection(tp, sinfo) {
  const cat = S.catalog;
  const d = tp.data || {};
  const sim = d.simulationType || 'laminar';
  const ras = d.RAS || {};
  const les = d.LES || {};
  const model = sim === 'RAS' ? (ras.RASModel || ras.model) : sim === 'LES' ? (les.LESModel || les.model) : null;
  const st = { sim, model, wall: 'wallFunction', regen: true };
  const sec = section('Türbülans', {});
  const desc = h('div.muted');
  const modelRow = h('div');
  const drawModel = () => {
    clear(modelRow);
    if (st.sim === 'laminar') { desc.textContent = 'Laminer akış: türbülans modeli yok.'; return; }
    const list = st.sim === 'RAS' ? cat.RAS_MODELS : cat.LES_MODELS;
    if (!list[st.model]) st.model = st.sim === 'RAS' ? 'kOmegaSST' : 'WALE';
    modelRow.appendChild(row('Model', select(Object.entries(list).map(([k, m]) => [k, k, m.desc]), st.model, (v) => { st.model = v; drawModel(); })));
    if (st.sim === 'RAS') modelRow.appendChild(row('Duvar yaklaşımı (yeni alanlar için)', select(Object.entries(cat.WALL_TREATMENTS).map(([k, w]) => [k, w.label]), st.wall, (v) => { st.wall = v; })));
    const m = list[st.model];
    desc.textContent = m ? `${m.desc}  Gerekli alanlar: ${m.fields.join(', ')}` : '';
  };
  drawModel();
  sec.body.append(
    row('Rejim', select([['laminar', 'Laminer'], ['RAS', 'RANS (RAS)'], ['LES', 'LES / DES']], st.sim, (v) => { st.sim = v; drawModel(); })),
    modelRow, desc,
    row('Şema/çözüm sözlüklerini de güncelle', toggle(st.regen, (v) => { st.regen = v; }), 'Yeni model için gerekli div(phi,k)... şemaları ve lineer çözücüleri ekler. Kapalıysa yalnızca turbulenceProperties ve eksik alanlar oluşturulur.'),
    h('div.btn-row.end', btn('Uygula', async () => {
      if (st.sim === sim && st.model === model) { toast('Değişiklik yok', 'info'); return; }
      const r = await api.post('template/solver', { case: S.case, solver: S.summary.application, simType: st.sim, model: st.model || 'kOmegaSST',
        wall: st.wall, regenerate: st.regen, ...R() });
      invalidateDicts();
      await refreshSummary();
      toast(switchSummary('Türbülans modeli güncellendi', r), 'ok', 9000);
      validateCase({ quiet: true });
      navigate('physics');
    }, { primary: true, small: true })),
  );
  if (sim === 'RAS' || sim === 'LES') {
    const base = [sim];
    const fields = [
      { k: 'turbulence', label: 'turbulence', type: 'bool' },
      { k: 'printCoeffs', label: 'printCoeffs', type: 'bool' },
    ];
    if (sim === 'LES') fields.push({ k: 'delta', label: 'Filtre genişliği (delta)', type: 'sel', opts: cat.LES_DELTA });
    sec.body.appendChild(section('Model ayrıntıları', { open: false }, bindFields('constant/turbulenceProperties', d, fields, { base }),
      h('div.muted', 'Model katsayılarını değiştirmek için ' + (sim === 'RAS' ? `RAS → ${model}Coeffs` : `LES → ${model}Coeffs`) + ' alt sözlüğünü Dosyalar panelinden ekleyin.'),
      btn('Dosyayı düzenle', () => navigate('files', { file: 'constant/turbulenceProperties' }), { small: true, icon: 'file' })));
  }
  return sec;
}

function transportSection(d, sinfo) {
  const F = 'constant/transportProperties';
  const cat = S.catalog;
  const sec = section('Taşınım özellikleri (transportProperties)', {});
  if (d.phases) {
    const phases = String(d.phases).replace(/[()]/g, '').trim().split(/\s+/);
    sec.body.appendChild(h('div.muted', `Fazlar: ${phases.join(', ')}`));
    for (const p of phases) {
      sec.body.appendChild(h('div.form-heading', p));
      sec.body.appendChild(bindFields(F, d, [
        { k: 'transportModel', label: 'Taşınım modeli', type: 'sel', opts: Object.keys(cat.TRANSPORT_MODELS) },
        { k: 'nu', label: 'ν', type: 'num', unit: 'm²/s' },
        { k: 'rho', label: 'ρ', type: 'num', unit: 'kg/m³' },
      ], { base: [p] }));
    }
    sec.body.appendChild(bindFields(F, d, [{ k: 'sigma', label: 'Yüzey gerilimi σ', type: 'num', unit: 'N/m' }]));
    return sec;
  }
  if ('DT' in d) {
    sec.body.appendChild(bindFields(F, d, [{ k: 'DT', label: 'Difüzyon katsayısı DT', type: 'num', unit: 'm²/s' }]));
    return sec;
  }
  const tm = d.transportModel || 'Newtonian';
  const params = (cat.TRANSPORT_MODELS[tm] || { params: [] }).params;
  const fields = [
    { k: 'transportModel', label: 'Taşınım modeli', type: 'sel', opts: Object.keys(cat.TRANSPORT_MODELS), help: 'Newtonian dışındaki modeller için parametreler <model>Coeffs alt sözlüğüne yazılır.' },
    { k: 'nu', label: 'Kinematik viskozite ν', type: 'num', unit: 'm²/s', help: 'Hava (20°C) ≈ 1.5e-05, su ≈ 1.0e-06. Dinamik viskozite μ = ρν.' },
  ];
  if (tm !== 'Newtonian') {
    for (const [k, def, lab] of params) if (k !== 'nu') fields.push({ k, path: [tm + 'Coeffs', k], label: lab, type: 'num', def });
  }
  if (sinfo && sinfo.family === 'boussinesq') {
    fields.push({ k: 'beta', label: 'Isıl genleşme β', type: 'num', unit: '1/K' }, { k: 'TRef', label: 'Referans sıcaklık', type: 'num', unit: 'K' },
      { k: 'Pr', label: 'Prandtl', type: 'num' }, { k: 'Prt', label: 'Türbülans Prandtl', type: 'num' });
  }
  sec.body.appendChild(bindFields(F, d, fields, { onChange: (p) => { if (p[0] === 'transportModel') navigate('physics'); } }));
  const nuCalc = h('div.hstack', h('span.muted', 'μ ve ρ\'dan ν:'),
    input('', null, { placeholder: 'μ [Pa·s]', cls: 'num' }), input('', null, { placeholder: 'ρ [kg/m³]', cls: 'num' }),
    btn('Hesapla', async (e) => {
      const ins = e.currentTarget.parentElement.querySelectorAll('input');
      const mu = Number(ins[0].value);
      const rho = Number(ins[1].value);
      if (!(mu > 0 && rho > 0)) { toast('μ ve ρ girin', 'warn'); return; }
      const nu = +(mu / rho).toPrecision(5);
      await setDict(F, ['nu'], String(nu));
      toast(`ν = ${nu} m²/s`, 'ok');
      navigate('physics');
    }, { small: true }));
  sec.body.appendChild(nuCalc);
  return sec;
}

function thermoSection(d, multi = false) {
  const F = 'constant/thermophysicalProperties';
  const cat = S.catalog;
  const tt = d.thermoType || {};
  const sec = section('Termofiziksel özellikler', {});
  // a CHT fluid region takes the constant-property fluids (hConst + sensibleEnthalpy)
  const presets = Object.entries(cat.THERMO_PRESETS).filter(([k]) => !multi || (cat.CHT_FLUIDS || {})[k]);
  sec.body.appendChild(h('div.hstack', h('span.muted.grow', 'Hazır akışkan:'),
    ...presets.map(([k, p]) => btn(p.label, async () => {
      if (!await confirmDialog(`thermophysicalProperties "${p.label}" ile değiştirilsin mi?`)) return;
      await api.post('template/dict', { case: S.case, kind: 'thermophysicalProperties', params: { preset: k }, ...R() });
      invalidateDicts(F);
      navigate('physics');
    }, { small: true }))));
  sec.body.appendChild(h('div.form-heading', 'thermoType'));
  sec.body.appendChild(bindFields(F, d, Object.entries(cat.THERMO_OPTIONS).map(([k, opts]) => ({ k, label: k, type: 'sel', opts })), { base: ['thermoType'],
    onChange: () => navigate('physics') }));
  const mix = d.mixture || {};
  sec.body.appendChild(h('div.form-heading', 'mixture'));
  const fields = [{ k: 'molWeight', path: ['specie', 'molWeight'], label: 'Mol ağırlığı', type: 'num', unit: 'g/mol' }];
  if (tt.equationOfState === 'rhoConst' || tt.equationOfState === 'Boussinesq') fields.push({ k: 'rho', path: ['equationOfState', 'rho'], label: 'ρ', type: 'num', unit: 'kg/m³' });
  if (tt.equationOfState === 'Boussinesq') fields.push({ k: 'T0', path: ['equationOfState', 'T0'], label: 'T0', type: 'num' }, { k: 'beta', path: ['equationOfState', 'beta'], label: 'β', type: 'num' });
  if (tt.equationOfState === 'perfectFluid') fields.push({ k: 'R', path: ['equationOfState', 'R'], label: 'R', type: 'num' }, { k: 'rho0', path: ['equationOfState', 'rho0'], label: 'ρ0', type: 'num' });
  if (tt.thermo === 'hConst' || tt.thermo === 'eConst') {
    fields.push({ k: 'Cp', path: ['thermodynamics', tt.thermo === 'eConst' ? 'Cv' : 'Cp'], label: tt.thermo === 'eConst' ? 'Cv' : 'Cp', type: 'num', unit: 'J/kg/K' },
      { k: 'Hf', path: ['thermodynamics', 'Hf'], label: 'Hf', type: 'num' });
  }
  if (tt.transport === 'const') fields.push({ k: 'mu', path: ['transport', 'mu'], label: 'μ', type: 'num', unit: 'Pa·s' }, { k: 'Pr', path: ['transport', 'Pr'], label: 'Pr', type: 'num' });
  if (tt.transport === 'sutherland') fields.push({ k: 'As', path: ['transport', 'As'], label: 'As', type: 'num' }, { k: 'Ts', path: ['transport', 'Ts'], label: 'Ts', type: 'num', unit: 'K' });
  sec.body.appendChild(bindFields(F, d, fields, { base: ['mixture'] }));
  if (tt.thermo === 'janaf' || tt.transport === 'polynomial') sec.body.appendChild(h('div.info-box', 'JANAF / polinom katsayıları için dosyayı doğrudan düzenleyin.', btn('Dosyayı düzenle', () => navigate('files', { file: F }), { small: true })));
  void mix;
  return sec;
}

/** CHT solid region: heSolidThermo with constant isotropic conductivity. */
function solidSection(d) {
  const F = 'constant/thermophysicalProperties';
  const cat = S.catalog;
  const sec = section('Katı malzeme', {});
  const mats = cat.SOLID_MATERIALS || {};
  sec.body.appendChild(h('div.stack', h('span.muted', 'Hazır malzeme (k, Cp ve ρ değerlerini yazar):'),
    h('div.hstack.wrap', ...Object.entries(mats).map(([k, m]) => btn(m.label, async () => {
      await api.post('template/dict', { case: S.case, kind: 'thermophysicalProperties', params: { material: k }, ...R() });
      invalidateDicts(F);
      toast(`${S.region}: ${m.label} (k=${m.kappa} W/(m·K), Cp=${m.Cp} J/(kg·K), ρ=${m.rho} kg/m³)`, 'ok', 6000);
      navigate('physics');
    }, { small: true, title: `k=${m.kappa} · Cp=${m.Cp} · ρ=${m.rho}` })))));
  const tt = d.thermoType || {};
  if (tt.transport && tt.transport !== 'constIso') {
    sec.body.appendChild(h('div.warn-box', `Taşınım modeli ${tt.transport}: değerleri Dosyalar panelinden düzenleyin.`));
    return sec;
  }
  sec.body.appendChild(bindFields(F, d, [
    { k: 'kappa', path: ['transport', 'kappa'], label: 'Isıl iletkenlik k', type: 'num', unit: 'W/(m·K)' },
    { k: 'Cp', path: ['thermodynamics', 'Cp'], label: 'Özgül ısı Cp', type: 'num', unit: 'J/(kg·K)' },
    { k: 'rho', path: ['equationOfState', 'rho'], label: 'Yoğunluk ρ', type: 'num', unit: 'kg/m³' },
  ], { base: ['mixture'] }));
  sec.body.appendChild(h('div.faint', 'Kararlı çözümde yalnızca k sonucu etkiler; Cp ve ρ geçici (chtMultiRegionFoam) çözümde ısınma hızını belirler.'));
  return sec;
}

// ---------------------------------------------------------------------------
const EXTRAS = [
  { file: 'constant/MRFProperties', label: 'MRF (dönen referans bölgesi)', tpl: `MRF1
{
    cellZone    rotor;      // topoSet ile oluşturulan cellZone
    active      yes;
    nonRotatingPatches ();
    origin      (0 0 0);
    axis        (0 0 1);
    omega       100;        // rad/s
}
` },
  { file: 'system/fvOptions', label: 'fvOptions (kaynak terimleri)', tpl: `porosity1
{
    type            explicitPorositySource;
    explicitPorositySourceCoeffs
    {
        selectionMode   cellZone;
        cellZone        porousZone;
        type            DarcyForchheimer;
        d   (5e7 -1000 -1000);
        f   (0 0 0);
        coordinateSystem
        {
            origin  (0 0 0);
            e1      (1 0 0);
            e2      (0 1 0);
        }
    }
}

// momentumSource
// {
//     type            meanVelocityForce;
//     selectionMode   all;
//     fields          (U);
//     Ubar            (10 0 0);
// }

// heatSource
// {
//     type            scalarSemiImplicitSource;
//     selectionMode   cellZone;
//     cellZone        heater;
//     volumeMode      absolute;
//     sources { h { explicit 1000; implicit 0; } }   // W
// }
` },
  { file: 'constant/dynamicMeshDict', label: 'Dinamik mesh', tpl: `dynamicFvMesh   dynamicMotionSolverFvMesh;
motionSolver    solidBody;
cellZone        rotor;
solidBodyMotionFunction rotatingMotion;
origin          (0 0 0);
axis            (0 0 1);
omega           10;     // rad/s

// Uyarlamalı inceltme için:
// dynamicFvMesh dynamicRefineFvMesh;
// refineInterval 1; field alpha.water; lowerRefineLevel 0.001; upperRefineLevel 0.999;
// unrefineLevel 10; nBufferLayers 1; maxRefinement 2; maxCells 2000000;
// correctFluxes ((phi none) (nHatf none) (rhoPhi none) (alphaPhi0.water none) (ghf none));
// dumpLevel true;
` },
  { file: 'constant/radiationProperties', label: 'Radyasyon', tpl: `radiation      on;
radiationModel P1;      // none | P1 | fvDOM | viewFactor
solverFreq     1;
absorptionEmissionModel constantAbsorptionEmission;
constantAbsorptionEmissionCoeffs
{
    absorptivity    absorptivity [0 -1 0 0 0 0 0] 0.5;
    emissivity      emissivity   [0 -1 0 0 0 0 0] 0.5;
    E               E [1 -1 -3 0 0 0 0] 0;
}
scatterModel    none;
sootModel       none;
` },
  { file: 'constant/SRFProperties', label: 'SRF (tek dönen çerçeve)', tpl: `SRFModel        rpm;
origin          (0 0 0);
axis            (0 0 1);
rpmCoeffs
{
    rpm             1000;
}
` },
  { file: 'constant/porosityProperties', label: 'Gözeneklilik (porousSimpleFoam)', tpl: `porosity1
{
    type            DarcyForchheimer;
    cellZone        porosity;
    d   (5e7 -1000 -1000);
    f   (0 0 0);
    coordinateSystem
    {
        origin  (0 0 0);
        e1      (1 0 0);
        e2      (0 1 0);
    }
}
` },
];

function extrasSection() {
  const sec = section('Ek modeller (MRF, fvOptions, dinamik mesh, radyasyon…)', { open: false });
  const ds = S.summary.dicts || {};
  const multi = isMultiRegion();
  for (const ex0 of EXTRAS) {
    // multi-region: MRF, fvOptions, radiation… belong to the active region (constant/<region>/, system/<region>/)
    const ex = multi ? { ...ex0, file: regionPath(ex0.file) } : ex0;
    const exists = multi ? null : ds[ex.file];
    sec.body.appendChild(h('div.hstack', { style: { marginBottom: '4px' } },
      icon(exists ? 'check' : (multi ? 'file' : 'plus'), 14), h('span.grow', ex.label), h('span.faint.mono', ex.file),
      btn(multi ? 'Aç' : (exists ? 'Düzenle' : 'Ekle'), () => editExtra(ex, exists), { small: true })));
  }
  sec.body.appendChild(h('div.muted', 'Bu sözlükler serbest biçimlidir; şablon örnek içerir. cellZone gerekenler için Mesh → Araçlar → topoSet kullanın.'));
  return sec;
}

async function editExtra(ex, exists) {
  let text;
  if (exists === null) {   // unknown (multi-region): open the file if it is there, else start from the template
    try { text = (await api.get('file', { case: S.case, path: ex.file })).text; } catch { text = null; }
  } else if (exists) text = (await api.get('file', { case: S.case, path: ex.file })).text;
  if (text == null) {
    const obj = ex.file.split(/[\\/]/).pop();
    text = `/*--------------------------------*- C++ -*----------------------------------*\\
| =========                 |                                                 |
| \\\\      /  F ield         | OpenFOAM: The Open Source CFD Toolbox           |
|  \\\\    /   O peration     | Version:  ${S.env.version}                                 |
|   \\\\  /    A nd           | Website:  www.openfoam.com                      |
|    \\\\/     M anipulation  |                                                 |
\\*---------------------------------------------------------------------------*/
FoamFile
{
    version     2.0;
    format      ascii;
    class       dictionary;
    location    "${ex.file.split('/').slice(0, -1).join('/')}";
    object      ${obj};
}
// * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * //

${ex.tpl}
// ************************************************************************* //
`;
  }
  const box = h('div', { style: { height: '60vh' } });
  const ed = new CodeEditor(box, { value: text, language: 'foam' });
  modal({
    title: ex.label + ' — ' + ex.file, body: box, wide: true, onClose: () => ed.dispose(),
    actions: [{ label: 'Vazgeç' }, { label: 'Kaydet', primary: true, onClick: async () => {
      const r = await api.put('file', { case: S.case, path: ex.file }, ed.getValue());
      if (r.errors && r.errors.length) toast(`Kaydedildi ama sözdizimi sorunu var: ${r.errors[0].message}`, 'warn', 7000);
      else toast('Kaydedildi', 'ok');
      invalidateDicts(ex.file);
      await refreshSummary();
      navigate('physics');
    } }],
  });
}

function solverDialog(current) {
  const cat = S.catalog;
  const st = { solver: current, sim: S.summary.simulationType || 'RAS', model: S.summary.model || 'kOmegaSST' };
  const body = h('div.stack');
  const q = input('', () => draw(), { placeholder: 'Ara…', live: 100 });
  const list = h('div.stack', { style: { maxHeight: '55vh', overflowY: 'auto' } });
  body.append(h('div.info-box', 'Şablonlu çözücüye geçişte fvSchemes/fvSolution yeniden üretilir (eski hali geçmişe yedeklenir), eksik alan ve özellik dosyaları oluşturulur; mevcut sınır koşulları korunur.'), q, list);
  const draw = () => {
    clear(list);
    const t = q.value.toLowerCase();
    const groups = {};
    for (const [name, s] of Object.entries(cat.SOLVERS)) (groups[s.cat] = groups[s.cat] || []).push([name, s.desc, true, s.template !== false]);
    for (const [g, names] of Object.entries(cat.SOLVER_CATEGORIES_EXTRA)) {
      for (const n of names) if (!cat.SOLVERS[n] && S.env.apps.includes(n)) (groups[g] = groups[g] || []).push([n, 'Şablonsuz: yalnızca application değişir; gerekli dosyaları tutorial\'dan alın.', false, false]);
    }
    for (const [g, items] of Object.entries(groups)) {
      const f = items.filter(([n, dsc]) => !t || n.toLowerCase().includes(t) || dsc.toLowerCase().includes(t));
      if (!f.length) continue;
      list.appendChild(h('div.form-heading', g));
      list.appendChild(h('div.cards', f.map(([n, dsc, known, tpl]) => {
        const c = h('div.pick-card', { class: st.solver === n ? 'active' : '' }, h('b', n, tpl ? '' : ' ·'), h('span', dsc));
        c.addEventListener('click', () => { st.solver = n; draw(); });
        return c;
      })));
    }
  };
  draw();
  modal({
    title: 'Çözücü seç', body, wide: true, actions: [{ label: 'Vazgeç' }, { label: 'Uygula', primary: true, onClick: async () => {
      if (st.solver === current) return;
      const s = cat.SOLVERS[st.solver];
      if (s && s.template !== false) {
        const r = await api.post('template/solver', { case: S.case, solver: st.solver, simType: st.sim, model: st.model, ...R() });
        toast(switchSummary('Çözücü değiştirildi', r), 'ok', 10000);
      } else {
        await setDict('system/controlDict', ['application'], st.solver);
        toast('application = ' + st.solver, 'ok');
      }
      invalidateDicts();
      await refreshSummary();
      validateCase({ quiet: true });
      navigate('physics');
    } }],
  });
}

// One-line toast text for /api/template/solver: what was kept, regenerated, created or removed (+ where the backups are)
function switchSummary(head, r) {
  const nm = (l) => (l || []).map((x) => x.split('/').pop()).join(', ');
  const parts = [head + '.'];
  if (r.replaced && r.replaced.length) parts.push('Yeniden oluşturuldu: ' + nm(r.replaced) + '.');
  if (r.created && r.created.length) parts.push('Yeni alanlar: ' + nm(r.created) + ' (mevcut sınır koşullarından türetildi).');
  if (r.removed && r.removed.length) parts.push('Kaldırıldı: ' + nm(r.removed) + '.');
  if (r.timeBlockReset) parts.push('Zaman ayarları (deltaT, endTime, adjustTimeStep) çözücü sınıfına göre sıfırlandı.');
  parts.push('Eski dosyaların yedeği: Dosyalar → Geçmiş.');
  return parts.join(' ');
}
