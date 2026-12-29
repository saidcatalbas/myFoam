// Sınır koşulları paneli
import { api } from '../api.js';
import { S, loadDict, invalidateDicts, refreshMesh, setDict, dictOps, scope, getIn, solvedFields, R, isMultiRegion, regionMesh, regionInfo, regionKind, caseFamily } from '../store.js';
import { h, btn, icon, iconBtn, section, toast, row, select, input, toggle, vecInput, clear, confirmDialog, promptDialog, empty, flash, unq } from '../ui.js';
import { uniformInput, fieldIsVector, specToField, control } from '../forms.js';
import { highlightPatch, loadBoundary } from '../scene.js';
import { navigate, validateCase } from '../actions.js';
import { renderIssues } from './diagnostics.js';
import { debounce } from '../ui.js';
import { openCodedEditor } from '../coded.js';

const CODED = new Set(['codedFixedValue', 'codedMixed']);
let selected = null;
let bcIssues = [];
const checkRef = { fn: null };

function zeroDir() {
  const t = S.summary.times || [];
  if (t.includes('0')) return '0';
  if (S.summary.has0orig) return '0.orig';
  return t[0] || '0';
}

// current mesh of the panel: the active region's mesh in a multi-region (CHT) case, else the global mesh
let curMesh = null;

export default async function render(root, ctx) {
  const sc = scope();
  const multi = isMultiRegion();
  const mesh = multi ? await regionMesh(S.region, true) : (S.mesh && S.mesh.exists ? S.mesh : await refreshMesh());
  curMesh = mesh;
  if (multi && (!mesh || !mesh.exists)) {
    root.appendChild(empty(`'${S.region}' bölgesinin mesh'i yok. Çok Bölge panelinde "Bölgelere ayır" çalıştırın.`, 'layers',
      btn('Çok Bölge paneline git', () => navigate('regions'), { small: true })));
    return;
  }
  if (!mesh || !mesh.exists) {
    root.appendChild(empty('Mesh yok — önce mesh oluşturun.', 'grid', btn('Mesh paneline git', () => navigate('mesh'), { small: true })));
    return;
  }
  const zdir = zeroDir();
  const fields = solvedFields((multi ? (regionInfo() || {}).fields0 : S.summary.fields0) || []).map((f) => f.name);
  if (multi) {
    loadBoundary({ region: S.region }).catch(() => {});
    root.appendChild(h('div.info-box', `Bölge: ${S.region} (${regionKind() === 'solid' ? 'katı' : 'akışkan'}). `,
      'Başka bölgenin sınır koşulları için üst çubuktaki "Bölge" seçimini değiştirin. Bölgeler arası yamalar (', h('span.mono', `${S.region}_to_…`),
      ') ısıl olarak bağlıdır.'));
    if (!fields.length) {
      root.appendChild(h('div.warn-box', 'Bu bölgede başlangıç alanı yok. ',
        btn('Alanları oluştur', async () => { await api.post('action', { case: S.case, action: 'chtFields' }); invalidateDicts(); navigate('boundary'); }, { small: true, primary: true })));
    }
  }
  if (!S.summary.times.includes('0') && S.summary.has0orig) {
    root.appendChild(h('div.warn-box', 'Başlangıç alanları 0.orig içinde düzenleniyor. Çalıştırmadan önce 0.orig → 0 kopyalanmalı (Çalıştır panelinde otomatik önerilir).'));
  }
  const patches = mesh.patches.filter((p) => p.type !== 'processor');
  await loadServerInfo();
  // focus parsing
  let focusField = null;
  if (ctx.focus) {
    const f = (Array.isArray(ctx.focus) ? ctx.focus : [ctx.focus]).find((x) => typeof x === 'string' && x.startsWith('bc:'));
    if (f) { const [, p, fl] = f.split(':'); selected = p; focusField = fl; }
  }
  if (!selected || !patches.some((p) => p.name === selected)) selected = patches[0] && patches[0].name;

  // load all field docs
  const docs = {};
  await Promise.all(fields.map(async (f) => { docs[f] = await loadDict(`${zdir}/${f}`, true); }));

  // ---- top actions
  root.appendChild(h('div.btn-row',
    btn('Rolleri otomatik ata', () => autoRoles(patches), { icon: 'wand', small: true, title: 'Yama adlarından (inlet, outlet, wall, sym, frontAndBack...) rol tahmin eder ve tüm alanlara uygular' }),
    btn('Ön kontrol', () => validateCase().then(() => navigate('diagnostics')), { icon: 'check', small: true }),
    h('span.muted', `${patches.length} yama · ${fields.length} alan (${zdir}/)`)));

  // ---- patch list
  const list = h('div.list.patch-list');
  const drawList = () => {
    clear(list);
    for (const p of patches) {
      const u = getIn(docs.U?.data, ['boundaryField', p.name, 'type']) || '';
      const pr = getIn(docs.p_rgh?.data || docs.p?.data, ['boundaryField', p.name, 'type']) || '';
      const tt = getIn(docs.T?.data, ['boundaryField', p.name, 'type']) || '';
      const solid = regionKind() === 'solid';
      const missing = fields.filter((f) => !bcOf(docs[f], p.name)).length;
      const it = h('div.item.patch-item', { class: p.name === selected ? 'active' : '' },
        h('span.role-icon', roleGlyph(p, u, pr)),
        h('div.item-main', h('div.item-title', p.name),
          h('div.item-sub', (solid ? [tt && `T: ${tt}`] : [u && `U: ${u}`, pr && `${docs.p_rgh ? 'p_rgh' : 'p'}: ${pr}`, isMultiRegion() && tt && `T: ${tt}`])
            .filter(Boolean).join(' · ') || '—')),
        missing ? h('span.badge.error', { title: 'Eksik sınır koşulu' }, `${missing} eksik`) : null,
        (() => {
          const n = bcIssues.filter((i) => i.where && i.where.patch === p.name && i.severity !== 'info').length;
          const ni = bcIssues.filter((i) => i.where && i.where.patch === p.name && i.severity === 'info').length;
          return n ? h('span.badge.warn', { title: 'Fiziksel uygunluk uyarısı (çalıştırmayı durdurmaz)' }, `${n} uyarı`) : ni ? h('span.badge.info', { title: 'Öneri' }, `${ni} bilgi`) : null;
        })(),
        h('span.ptype', p.type), h('span.faint', String(p.nFaces)));
      it.addEventListener('click', () => { selected = p.name; drawList(); drawDetail(); highlightPatch(p.name); });
      list.appendChild(it);
    }
  };
  root.appendChild(section('Yamalar', {}, list));
  const detail = h('div.stack');
  const detailIssues = h('div');
  root.appendChild(detail);

  const drawDetail = () => {
    clear(detail);
    const p = patches.find((x) => x.name === selected);
    if (!p) return;
    detail.appendChild(detailIssues);
    drawDetailIssues();
    detail.appendChild(roleSection(p, fields));
    const bsec = section(`Alanlar — ${p.name}`, {});
    for (const f of fields) bsec.body.appendChild(bcCard(f, p, docs, zdir, () => { drawList(); checkRef.fn && checkRef.fn(); }));
    detail.appendChild(bsec);
    if (focusField) {
      const el = detail.querySelector(`[data-focus="bc:${CSS.escape(p.name)}:${CSS.escape(focusField)}"]`);
      setTimeout(() => flash(el), 150);
      focusField = null;
    }
  };
  const drawDetailIssues = () => {
    clear(detailIssues);
    const pi = bcIssues.filter((i) => i.where && i.where.patch === selected);
    if (!pi.length) return;
    const isec = section(`Uygunluk uyarıları — ${selected}`, { badge: h('span.badge.warn', String(pi.length)) },
      h('div.faint', 'Bu uyarılar çalıştırmayı durdurmaz; kurulumun fiziksel olarak tutarlı olup olmadığını bildirir.'),
      renderIssues(pi, { onFixed: () => recheck() }));
    isec.classList.add('bc-warn-sec');
    detailIssues.appendChild(isec);
  };
  const globalBox = h('div');
  root.insertBefore(globalBox, detail);
  const drawGlobal = () => {
    clear(globalBox);
    const g = bcIssues.filter((i) => !(i.where && i.where.patch));
    if (g.length) globalBox.appendChild(section('Genel sınır koşulu uyarıları', { badge: h('span.badge.warn', String(g.length)) }, renderIssues(g, { onFixed: () => recheck() })));
  };
  const recheck = debounce(async () => {
    try {
      bcIssues = (await api.post('bc/check', { case: S.case, ...R() })).issues || [];
    } catch { bcIssues = []; }
    drawList(); drawDetailIssues(); drawGlobal();
  }, 400);
  checkRef.fn = recheck;
  drawList();
  drawDetail();
  highlightPatch(selected);
  recheck();
  sc.on('scene-pick', (hit) => {
    if (hit && hit.id && hit.id.startsWith('patch:')) {
      selected = hit.id.slice(6);
      drawList(); drawDetail(); highlightPatch(selected);
    }
  });
  sc.on('files-changed', () => navigate('boundary'));
  return () => { sc.dispose(); highlightPatch(null); };
}

function bcOf(doc, patch) {
  if (!doc || !doc.data) return null;
  const bf = doc.data.boundaryField || {};
  if (bf[patch]) return bf[patch];
  for (const [k, v] of Object.entries(bf)) {
    if (k.startsWith('"')) {
      try { if (new RegExp('^(?:' + k.slice(1, -1) + ')$').test(patch)) return v; } catch { /* ignore */ }
    }
  }
  const p = ((curMesh || S.mesh).patches || []).find((x) => x.name === patch);
  if (p && p.inGroups) for (const g of p.inGroups) if (bf[g]) return bf[g];
  return null;
}

function roleGlyph(p, u, pr) {
  if (p.type.startsWith('mapped')) return '⇄';
  if (p.type === 'empty') return '▢';
  if (p.type === 'wedge') return '◿';
  if (p.type.startsWith('symmetry')) return '⫽';
  if (p.type.startsWith('cyclic')) return '↻';
  if (/fixedValue|flowRate|surfaceNormal/.test(u) && !/noSlip/.test(u)) return '→';
  if (/fixedValue|totalPressure|prgh/.test(pr)) return '⊲';
  if (/freestream/.test(u)) return '≋';
  if (p.type === 'wall' || /noSlip|WallVelocity/.test(u)) return '▥';
  return '·';
}

// ---------------------------------------------------------------------------
function roleSection(p, fields) {
  const cat = S.catalog;
  const sec = section(`Yama: ${p.name}`, {});
  const typeSel = select(Object.entries(cat.PATCH_TYPES).filter(([k]) => k !== 'processor').map(([k, d]) => [k, `${k} — ${d}`]), p.type, async (v) => {
    if (!await confirmDialog(`'${p.name}' yamasının mesh tipi '${p.type}' → '${v}' yapılsın mı? (constant/polyMesh/boundary değişir)`)) { typeSel.value = p.type; return; }
    await api.post('action', { case: S.case, action: 'patchType', params: { patch: p.name, type: v }, ...R() });
    if (['empty', 'wedge', 'symmetryPlane', 'symmetry', 'cyclic'].includes(v)) {
      for (const f of fields) await setDict(`${zeroDir()}/${f}`, ['boundaryField', p.name], { type: v }, { silent: true });
    }
    invalidateDicts();
    await refreshMesh();
    loadBoundary({ region: S.region }).catch(() => {});
    toast(`${p.name} → ${v}`, 'ok');
    navigate('boundary');
  });
  sec.body.appendChild(row('Mesh yama tipi', typeSel, 'Duvar fonksiyonları "wall", 2B ön/arka "empty", simetri "symmetryPlane" tipi gerektirir.'));
  // multi-region: solid regions get the solid roles, every region the interface role; single-region cases only the
  // classic roles (roles without a scope)
  const kind = isMultiRegion() ? regionKind() : null;
  const roles = Object.entries(cat.ROLES).filter(([, r]) => {
    if (!kind) return !r.scope;                        // single-region case: classic roles only
    if (r.scope === 'cht') return true;                // region interface: every region
    if (kind === 'solid') return r.scope === 'solid' || ['symmetryPlane', 'empty', 'wedge'].includes(r.patchType);
    return !r.scope;                                   // fluid region: classic roles
  });
  const st = { role: guessRole(p), params: {} };
  const paramBox = h('div.form');
  const drawParams = () => {
    clear(paramBox);
    const r = cat.ROLES[st.role];
    if (!r) return;
    for (let spec of r.params) {
      let [k, kind, def, label] = spec;
      // compressible / buoyant solvers take ABSOLUTE pressure [Pa]: a "0" default would crash the thermo package
      if ((k === 'p' || k === 'p0') && ['comp', 'buoy'].includes(caseFamily())) {
        def = '100000';
        label = (k === 'p' ? 'Statik' : 'Toplam') + ' basınç — mutlak [Pa]';
      } else if ((k === 'p' || k === 'p0') && !/Kinematik/.test(label)) {
        label = label.replace(/\(kinematik veya Pa\)/, '(kinematik, m²/s²)');
      }
      if (k === 'L' && serverInfo.dh && ['velocityInlet', 'normalVelocityInlet', 'flowRateInlet', 'pressureInlet'].includes(st.role)) {
        def = String(+serverInfo.dh.L.toPrecision(3));
        label = 'Uzunluk ölçeği ℓ = 0.07·D_h [m] (D_h ≈ ' + (+serverInfo.dh.Dh.toPrecision(3)) + ' m, ' + serverInfo.dh.patch + ')';
      }
      spec = [k, kind, def, label];
      if (st.params[k] === undefined) st.params[k] = def;
      const f = specToField(spec);
      if (f.type === 'sel') {
        paramBox.appendChild(row(label, select(f.opts, st.params[k], (v) => { st.params[k] = v; })));
      } else if (kind === 'vector') {
        paramBox.appendChild(row(label, vecInput(st.params[k], (v) => { st.params[k] = v; })));
      } else {
        paramBox.appendChild(row(label, input(st.params[k] ?? '', (v) => { st.params[k] = v; }, { cls: 'num', live: 80 })));
      }
    }
  };
  const roleSel = select(roles.map(([k, r]) => [k, `${r.icon}  ${r.label}`]), st.role, (v) => { st.role = v; st.params = {}; drawParams(); });
  drawParams();
  // prefill the role form with the patch's current values (e.g. the inlet's real velocity instead of the 10 m/s default)
  (async () => {
    const z = zeroDir();
    const uni = (s) => { const mm = /uniform\s+(\([^)]*\)|[-+\d.eE]+)/.exec(String(s || '')); return mm ? mm[1] : null; };
    const cur = async (f) => {
      try {
        const d = await loadDict(`${z}/${f}`);
        const e = getIn(d && d.data, ['boundaryField', p.name]) || {};
        return uni(e.value) || uni(e.freestreamValue) || uni(e.inletValue);
      } catch { return null; }
    };
    const role0 = st.role;
    const [U, pr, T] = await Promise.all(fields.includes('U') ? [cur('U'), cur(fields.includes('p_rgh') ? 'p_rgh' : 'p'), fields.includes('T') ? cur('T') : null] : [null, null, null]);
    if (st.role !== role0) return;
    let changed = false;
    if (U && U.startsWith('(') && !/^\(\s*0\s+0\s+0\s*\)$/.test(U)) { st.params.U = U; changed = true; }
    if (pr !== null && /Outlet|atmosphere/.test(st.role)) { st.params.p = pr; changed = true; }
    if (T) { st.params.T = T; changed = true; }
    if (changed) drawParams();
  })();
  sec.body.append(
    h('div.form-heading', 'Rol ata (tüm alanlar için sınır koşullarını üretir)'),
    row('Rol', roleSel),
    paramBox,
    h('div.btn-row.end', btn('Rolü uygula', async () => {
      const r = await api.post('template/roles', { case: S.case, roles: { [p.name]: st.role }, params: { [p.name]: st.params }, ...R() });
      invalidateDicts();
      await refreshMesh();
      toast(`${p.name}: ${cat.ROLES[st.role].label} → ${r.updated.length} alan güncellendi`, 'ok');
      navigate('boundary');
    }, { primary: true, small: true, icon: 'check' })),
  );
  return sec;
}

// Role guesses and the inlet hydraulic diameter come from the server (one rule set: templates.guess_role)
let serverInfo = { case: null, roles: {}, dh: null };
async function loadServerInfo() {
  const key = S.case + '|' + (S.region || '');
  if (serverInfo.case === key && serverInfo.roles) return;
  serverInfo = { case: key, roles: {}, dh: null };
  try { serverInfo.roles = (await api.get('template/guessroles', { case: S.case, ...R() })).roles || {}; } catch { /* fall back to 'wall' */ }
  if (regionKind() === 'solid') return;
  try { const r = await api.get('calc/hydraulic', { case: S.case, ...R() }); if (r.found) serverInfo.dh = r; } catch { /* optional */ }
}

function guessRole(p) {
  if (p.type === 'empty') return 'empty';
  if (p.type === 'wedge') return 'wedge';
  if (p.type.startsWith('symmetry')) return 'symmetry';
  return serverInfo.roles[p.name] || (regionKind() === 'solid' ? 'solidAdiabatic' : 'wall');
}

async function autoRoles(patches) {
  serverInfo.case = null;
  await loadServerInfo();
  const roles = {};
  for (const p of patches) {
    if (['empty', 'wedge', 'symmetryPlane', 'symmetry'].includes(p.type) || p.type.startsWith('cyclic')) continue;
    roles[p.name] = guessRole(p);
  }
  const lines = Object.entries(roles).map(([k, v]) => `${k} → ${S.catalog.ROLES[v].label}`).join('\n');
  if (!await confirmDialog(h('div', h('p', 'Şu roller uygulanacak (tüm alanlarda sınır koşulları yeniden yazılır):'), h('pre.evidence', lines)))) return;
  const r = await api.post('template/roles', { case: S.case, roles, ...R() });
  invalidateDicts();
  await refreshMesh();
  toast(`${r.updated.length} alan güncellendi. Giriş hızı ve basınç değerlerini kontrol edin!`, 'ok', 6000);
  navigate('boundary');
}

// ---------------------------------------------------------------------------
function bcCard(field, p, docs, zdir, onChanged) {
  const cat = S.catalog;
  const file = `${zdir}/${field}`;
  const doc = docs[field];
  const bc = bcOf(doc, p.name);
  const direct = doc && doc.data && doc.data.boundaryField && doc.data.boundaryField[p.name];
  const isVec = fieldIsVector(field);
  const card = h('div.bc-card', { dataset: { focus: `bc:${p.name}:${field}` } });
  const typ = bc ? bc.type : '';
  const constraint = ['empty', 'wedge', 'symmetryPlane', 'symmetry', 'cyclic', 'cyclicAMI'].includes(p.type);
  const sel = h('select.inp.sm', { style: { flex: '1' } });
  const groups = {};
  for (const [k, b] of Object.entries(cat.BC_TYPES)) {
    if (b.fields === 'vector' && !isVec) continue;
    if (b.fields === 'scalar' && isVec) continue;
    if (b.cat === 'kısıt' && !constraint && k !== typ) continue;
    (groups[b.cat] = groups[b.cat] || []).push(k);
  }
  if (!typ) sel.appendChild(h('option', { value: '', selected: true }, '— tanımsız —'));
  if (typ && !cat.BC_TYPES[typ]) sel.appendChild(h('option', { value: typ, selected: true }, typ));
  for (const [g, ks] of Object.entries(groups)) {
    const og = h('optgroup', { label: g });
    for (const k of ks) og.appendChild(h('option', { value: k, selected: k === typ, title: cat.BC_TYPES[k].desc }, k));
    sel.appendChild(og);
  }
  sel.addEventListener('change', async () => {
    const t = sel.value;
    const spec = cat.BC_TYPES[t];
    const nv = { type: t };
    if (CODED.has(t)) {
      const nm = `${p.name}_${field}`.replace(/\W/g, '_');
      Object.assign(nv, { value: (bc && bc.value) || (isVec ? 'uniform (0 0 0)' : 'uniform 0'), name: nm,
        code: isVec ? '#{\n    operator==(vector(1, 0, 0));\n#}' : '#{\n    operator==(0);\n#}' });
      if (t === 'codedMixed') Object.assign(nv, { refValue: nv.value, refGradient: isVec ? 'uniform (0 0 0)' : 'uniform 0', valueFraction: 'uniform 1',
        code: '#{\n    this->refValue() = ' + (isVec ? 'vector::zero' : '0') + ';\n    this->refGrad() = Zero;\n    this->valueFraction() = 1;\n#}' });
      await setDict(file, ['boundaryField', p.name], nv);
      docs[field] = await loadDict(file, true);
      card.replaceWith(bcCard(field, p, docs, zdir, onChanged));
      onChanged();
      openCodedEditor({ file, path: ['boundaryField', p.name], title: `${field} / ${p.name}`, onSaved: onChanged });
      return;
    }
    if (spec && spec.lib) {
      try {
        const r = await api.post('libs', { case: S.case, add: [spec.lib] });
        if (r.added && r.added.length) toast(`controlDict 'libs' listesine lib${spec.lib}.so eklendi`, 'ok', 3500);
      } catch (e) { toast(`libs güncellenemedi: ${e.message}`, 'warn'); }
    }
    if (spec) {
      for (const [k, kind, def] of spec.params) {
        if (kind === 'value') nv[k] = (bc && bc[k]) || (k === 'value' ? (bc && bc.value) || '$internalField' : def || (isVec ? 'uniform (0 0 0)' : 'uniform 0'));
        else if (def !== undefined && def !== null && def !== '') nv[k] = def;
      }
    }
    await setDict(file, ['boundaryField', p.name], nv);
    docs[field] = await loadDict(file, true);
    card.replaceWith(bcCard(field, p, docs, zdir, onChanged));
    onChanged();
  });
  const uspec = cat.BC_TYPES[typ];
  const head = h('div.bc-card-head', h('b', field), sel,
    uspec && uspec.user ? h('span.badge.info', { title: `Kendi derlediğiniz koşul — lib${uspec.lib}.so` }, 'kendi') : null,
    CODED.has(typ) && direct ? btn('C++', () => openCodedEditor({ file, path: ['boundaryField', p.name], title: `${field} / ${p.name}`, onSaved: onChanged }),
      { icon: 'code', small: true, title: 'C++ kodunu düzenle, derlemeyi dene' }) : null,
    !direct && bc ? h('span.badge.info', { title: 'Regex/grup girdisinden geliyor' }, 'grup') : null,
    !bc ? h('span.badge.error', 'eksik') : null,
    iconBtn('file', 'Dosyada aç', () => navigate('files', { file })));
  card.appendChild(head);
  const body = h('div.bc-card-body');
  if (bc && cat.BC_TYPES[typ]) body.appendChild(h('div.bc-desc', cat.BC_TYPES[typ].desc));
  if (bc) {
    const spec = cat.BC_TYPES[typ];
    const known = new Set(['type']);
    const base = ['boundaryField', direct ? p.name : null];
    if (!direct) {
      body.appendChild(h('div.muted', 'Bu yama bir regex/grup girdisiyle tanımlı. Düzenlemek için yamaya özel girdi oluşturun.',
        btn('Özel girdi oluştur', async () => { await setDict(file, ['boundaryField', p.name], bc); navigate('boundary', [`bc:${p.name}:${field}`]); }, { small: true })));
    } else {
      for (const ps of (spec ? spec.params : [])) {
        const [k, kind, , label] = ps;
        known.add(k);
        const save = async (v) => { await setDict(file, ['boundaryField', p.name, k], v === '' ? null : v); onChanged(); };
        let ctl;
        if (kind === 'value') ctl = uniformInput(bc[k], isVec, save);
        else ctl = control(specToField(ps), bc[k], save);
        body.appendChild(row(label || k, ctl, null, { focus: `${file}:boundaryField/${p.name}/${k}` }));
      }
      for (const [k, v] of Object.entries(bc)) {
        if (known.has(k) || k === '__name__') continue;
        const val = typeof v === 'string' ? v : (v && v.$big ? '(büyük liste)' : JSON.stringify(v));
        const inp = input(val, async (nv) => { await setDict(file, ['boundaryField', p.name, k], nv || null); onChanged(); });
        if (typeof v !== 'string') inp.disabled = true;
        body.appendChild(row(k, h('span.hstack.grow', inp, iconBtn('x', 'Kaldır', async () => { await setDict(file, ['boundaryField', p.name, k], null); navigate('boundary', [`bc:${p.name}:${field}`]); }))));
      }
      body.appendChild(h('div.btn-row', btn('+ parametre', async () => {
        const k = await promptDialog('Parametre adı (ör. value, inletValue, gradient)', '');
        if (!k) return;
        const v = await promptDialog(`${k} değeri`, isVec ? 'uniform (0 0 0)' : 'uniform 0');
        if (v === null) return;
        await setDict(file, ['boundaryField', p.name, k], v);
        navigate('boundary', [`bc:${p.name}:${field}`]);
      }, { small: true, ghost: true })));
    }
    void base;
  } else {
    body.appendChild(h('div.muted', 'Bu yama için koşul tanımlı değil — yukarıdan tip seçin ya da rol uygulayın.'));
  }
  card.appendChild(body);
  return card;
}
