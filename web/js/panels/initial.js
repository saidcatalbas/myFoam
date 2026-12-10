// Başlangıç koşulları paneli
import { api } from '../api.js';
import { S, loadDict, invalidateDicts, regionPath, setDict, dictOps, runSteps, waitJob, refreshSummary, getIn, scope, solvedFields, R, isMultiRegion, regionInfo, regionKind } from '../store.js';
import { h, btn, icon, iconBtn, section, toast, row, select, input, vecInput, clear, confirmDialog, fmt, empty, toggle } from '../ui.js';
import { uniformInput, fieldIsVector } from '../forms.js';
import { addBoxOutline, scene } from '../scene.js';
import { navigate } from '../actions.js';

const SF = 'system/setFieldsDict';

function zeroDir() {
  const t = S.summary.times || [];
  if (t.includes('0')) return '0';
  if (S.summary.has0orig) return '0.orig';
  return t[0] || '0';
}

export default async function render(root, ctx) {
  const sc = scope();
  const zdir = zeroDir();
  const multi = isMultiRegion();
  const fields = solvedFields((multi ? (regionInfo() || {}).fields0 : S.summary.fields0) || []).map((f) => f.name);
  if (multi) {
    root.appendChild(h('div.info-box', `Bölge: ${S.region} (${regionKind() === 'solid' ? 'katı' : 'akışkan'}) — değerler ${zdir}/${S.region}/ içindeki alanlara yazılır. Diğer bölgeler için üst çubuktaki "Bölge" seçimini değiştirin.`));
    if (!fields.length) {
      root.appendChild(empty('Bu bölgenin alanları yok: önce Çok Bölge panelinde mesh\'i bölgelere ayırın.', 'layers', btn('Çok Bölge', () => navigate('regions'), { small: true })));
      return () => sc.dispose();
    }
  }
  if (!fields.length) {
    root.appendChild(empty('Başlangıç alanı yok. Fizik panelinden çözücü şablonunu uygulayın.', 'drop', btn('Fizik', () => navigate('physics'), { small: true })));
    return;
  }
  // ---- internal fields
  const isec = section(`İç alan değerleri (${multi ? `${zdir}/${S.region}` : zdir}/ internalField)`, {});
  for (const f of fields) {
    const d = await loadDict(`${zdir}/${f}`, true);
    const v = d.data ? d.data.internalField : '';
    const isBig = v && typeof v === 'object';
    const fi = S.catalog.FIELD_INFO[f];
    const rel = regionPath(`${zdir}/${f}`);
    const toUniform = async () => {
      const r = await api.post('action', { case: S.case, action: 'uniformInternal', params: { file: rel } });
      invalidateDicts(rel);
      toast(r.message || 'uniform', 'ok');
      if (ctx && ctx.rerender) ctx.rerender(); else { clear(root); render(root); }
    };
    isec.body.appendChild(row(f, isBig ? h('div', { style: { display: 'flex', gap: '8px', alignItems: 'center', flexWrap: 'wrap' } },
      h('span.muted', 'nonuniform (setFields, mapFields ya da potentialFoam ile yazılmış)'),
      btn('Uniform yap', toUniform, { small: true, icon: 'wand',
        title: 'Hücre listesini tek bir değerle değiştirir: sabit değerli bir sınırın (ör. giriş) değeri, yoksa sıfır. Mesh yeniden oluşturulduktan sonra eski listeler yeni mesh ile uyuşmaz.' })) :
      uniformInput(v, fieldIsVector(f), (nv) => setDict(`${zdir}/${f}`, ['internalField'], nv || 'uniform 0')),
    fi ? `${fi.label} [${fi.unit}]` : null, { focus: `${zdir}/${f}:internalField` }));
  }
  root.appendChild(isec);
  if (regionKind() !== 'solid') root.appendChild(turbCalc(zdir, fields));
  if (!multi) root.appendChild(await setFieldsSection());
  root.appendChild(initSection(zdir));
  return () => sc.dispose();
}

// ---------------------------------------------------------------------------
let dhText = '';
let dhL = null;
function turbCalc(zdir, fields) {
  const st = { U: 10, I: 0.05, L: dhL || 0.01, nu: 1.5e-5 };
  const out = h('div.stat-grid');
  let vals = null;
  const calc = async () => {
    const r = await api.post('calc/turbulence', st);
    vals = r.turbulence;
    clear(out);
    for (const k of ['k', 'epsilon', 'omega', 'nut', 'nuTilda']) out.appendChild(h('div.stat', h('div.v', fmt(vals[k], 4)), h('div.l', k)));
  };
  const f = (k, lab, unit, help) => row(lab, input(String(st[k]), (v) => { const n = Number(v); if (n > 0) { st[k] = n; calc(); } }, { cls: 'num', live: 200 }), help, { unit });
  calc();
  const dhNote = h('div.muted', dhText);
  const fromDh = async () => {
    try {
      const r = await api.get('calc/hydraulic', { case: S.case, ...R() });
      if (!r.found) { toast('Giriş yaması bulunamadı', 'warn'); return; }
      st.L = dhL = +r.L.toPrecision(3);
      dhText = dhNote.textContent = `${r.patch}: D_h ≈ ${+r.Dh.toPrecision(3)} m (${r.shape}) → ℓ = 0.07·D_h = ${st.L} m`;
      calc();
      navigate('initial');
    } catch (e) { toast('D_h hesaplanamadı: ' + e.message, 'warn'); }
  };
  const turbFields = fields.filter((x) => ['k', 'epsilon', 'omega', 'nut', 'nuTilda'].includes(x));
  return section('Türbülans hesaplayıcı', {},
    h('div.form',
      f('U', 'Referans hız |U|', 'm/s'),
      f('I', 'Türbülans yoğunluğu I', '', 'Düşük: 0.01 (dış akış), orta: 0.05, yüksek: 0.1 (karışık iç akış).'),
      f('L', 'Uzunluk ölçeği ℓ', 'm', 'İç akışta ≈ 0.07 × hidrolik çap; dış akışta sınır tabaka kalınlığı mertebesi.'),
      h('div.btn-row', btn("D_h'den hesapla", fromDh, { small: true, title: 'Giriş yamasının alanı ve boyutlarından ℓ = 0.07·D_h' })), dhNote,
      f('nu', 'ν', 'm²/s')),
    out,
    h('div.muted', 'k = 1.5 (U·I)², ε = Cμ^0.75 k^1.5 / ℓ, ω = √k / (Cμ^0.25 ℓ)'),
    h('div.btn-row', { style: { marginTop: '6px' } },
      btn('İç alanlara uygula', async () => {
        for (const t of turbFields) if (t !== 'nut') await setDict(`${zdir}/${t}`, ['internalField'], `uniform ${fmt(vals[t], 5)}`, { silent: true });
        toast('İç alanlar güncellendi: ' + turbFields.filter((x) => x !== 'nut').join(', '), 'ok');
        navigate('initial');
      }, { small: true }),
      btn('Girişlere uygula', async () => {
        const u = await loadDict(`${zdir}/U`, true);
        const bf = (u.data && u.data.boundaryField) || {};
        const inlets = Object.entries(bf).filter(([, v]) => v && /fixedValue|flowRateInletVelocity|surfaceNormalFixedValue|pressureInletVelocity/.test(v.type || '')).map(([k]) => k);
        if (!inlets.length) { toast('U\'da giriş tipi yama bulunamadı', 'warn'); return; }
        for (const t of turbFields) {
          if (t === 'nut') continue;
          const ops = [];
          for (const p of inlets) ops.push({ op: 'set', path: ['boundaryField', p], value: { type: 'fixedValue', value: `uniform ${fmt(vals[t], 5)}` } });
          await dictOps(`${zdir}/${t}`, ops, { silent: true });
          // also outlet inletValue
          const d = await loadDict(`${zdir}/${t}`, true);
          const ops2 = [];
          for (const [p, v] of Object.entries((d.data && d.data.boundaryField) || {})) {
            if (v && v.type === 'inletOutlet') ops2.push({ op: 'set', path: ['boundaryField', p, 'inletValue'], value: `uniform ${fmt(vals[t], 5)}` });
          }
          if (ops2.length) await dictOps(`${zdir}/${t}`, ops2, { silent: true });
        }
        toast(`Girişler (${inlets.join(', ')}) güncellendi`, 'ok');
      }, { small: true })),
  );
}

// ---------------------------------------------------------------------------
async function setFieldsSection() {
  const d = await loadDict(SF, true);
  const sec = section('Bölgesel başlangıç (setFields)', { open: d.exists });
  if (!d.exists) {
    sec.body.append(h('div.muted', 'Örn. sönümleme (damBreak) için su bölgesi, sıcak bölge vb.'),
      btn('setFieldsDict oluştur', async () => {
        const f = (S.summary.fields0 || []).find((x) => x.name.startsWith('alpha.')) || (S.summary.fields0 || [])[0];
        const name = f ? f.name : 'alpha.water';
        const cls = f && f.class.includes('Vector') ? 'volVectorFieldValue' : 'volScalarFieldValue';
        const b = scene.v.getBounds();
        const box = b ? `(${b.min.map((x) => +x.toPrecision(4)).join(' ')}) (${b.max.map((x, i) => +((b.min[i] + x) / 2).toPrecision(4)).join(' ')})` : '(0 0 0) (1 1 1)';
        await api.post('template/dict', { case: S.case, kind: 'setFields', params: { defaults: `(${cls} ${name} 0)`,
          regions: [{ __name__: 'boxToCell', box, fieldValues: `(${cls} ${name} 1)` }] } });
        invalidateDicts(SF);
        navigate('initial');
      }, { small: true, icon: 'plus' }));
    return sec;
  }
  const data = d.data;
  sec.body.appendChild(row('Varsayılan değerler', input(data.defaultFieldValues || '', (v) => setDict(SF, ['defaultFieldValues'], v)),
    'Örn: (volScalarFieldValue alpha.water 0 volVectorFieldValue U (0 0 0))'));
  const regions = Array.isArray(data.regions) ? data.regions : [];
  regions.forEach((r, i) => {
    const type = r.__name__;
    const card = h('div.card', h('div.card-head', icon('box', 14), h('span.card-title.mono', type),
      iconBtn('eye', 'Önizle', () => preview(r, i)),
      iconBtn('trash', 'Kaldır', async () => {
        const list = regions.filter((_, k) => k !== i);
        await setDict(SF, ['regions'], list);
        navigate('initial');
      })));
    const keys = Object.keys(r).filter((k) => k !== '__name__');
    for (const k of keys) {
      card.appendChild(row(k, input(typeof r[k] === 'string' ? r[k] : JSON.stringify(r[k]), (v) => setDict(SF, ['regions', i, k], v))));
    }
    sec.body.appendChild(card);
    preview(r, i);
  });
  const addSel = h('select.inp.sm', ['boxToCell', 'sphereToCell', 'cylinderToCell', 'rotatedBoxToCell', 'surfaceToCell', 'zoneToCell', 'fieldToCell'].map((x) => h('option', { value: x }, x)));
  sec.body.appendChild(h('div.hstack', addSel, btn('Bölge ekle', async () => {
    const t = addSel.value;
    const fv = regions[0] ? regions[0].fieldValues : '(volScalarFieldValue alpha.water 1)';
    const tpl = {
      boxToCell: { box: '(0 0 0) (1 1 1)' }, sphereToCell: { origin: '(0 0 0)', radius: '0.1' },
      cylinderToCell: { point1: '(0 0 0)', point2: '(1 0 0)', radius: '0.1' }, rotatedBoxToCell: { origin: '(0 0 0)', i: '(1 0 0)', j: '(0 1 0)', k: '(0 0 1)' },
      surfaceToCell: { file: '"constant/triSurface/x.stl"', outsidePoints: '((0 0 0))', includeCut: 'true', includeInside: 'true', includeOutside: 'false', nearDistance: '-1', curvature: '-100' },
      zoneToCell: { zone: 'zone1' }, fieldToCell: { field: 'p', min: '0', max: '1' },
    }[t];
    await setDict(SF, ['regions'], [...regions, { __name__: t, ...tpl, fieldValues: fv }]);
    navigate('initial');
  }, { small: true, icon: 'plus' }),
  btn('setFields çalıştır', async () => {
    const j = await runSteps([{ app: 'setFields' }], 'setFields');
    await waitJob(j.id);
    navigate('initial');
  }, { small: true, primary: true, icon: 'play' })));
  sec.body.appendChild(h('div.muted', 'setFields 0/ klasöründeki alanları değiştirir. 0.orig kullanıyorsanız önce 0.orig → 0 kopyalanmalı.'));
  return sec;
}

function nums(s) { return (String(s ?? '').match(/-?\d*\.?\d+(?:e[-+]?\d+)?/gi) || []).map(Number); }

function preview(r, i) {
  if (r.__name__ === 'boxToCell' && r.box) {
    const n = nums(r.box);
    if (n.length >= 6) addBoxOutline('setFields:' + i, n.slice(0, 3), n.slice(3, 6), [0.3, 0.6, 1.0]);
  }
}

// ---------------------------------------------------------------------------
function initSection(zdir) {
  const sec = section('Başlatma araçları', { open: false });
  const sm = S.summary;
  sec.body.appendChild(h('div.form-heading', 'potentialFoam'));
  sec.body.appendChild(h('div.hstack', h('span.muted.grow', 'Potansiyel akış çözümüyle U ve p için gerçekçi başlangıç alanı üretir (dış aerodinamikte yakınsamayı hızlandırır).'),
    btn('Çalıştır', async () => {
      const j = await runSteps([{ app: 'potentialFoam', args: ['-writep', '-writephi'] }], 'potentialFoam');
      await waitJob(j.id);
    }, { small: true, icon: 'play' })));
  sec.body.appendChild(h('div.form-heading', 'mapFields (başka vakadan alan eşleme)'));
  const st = { src: '', consistent: true };
  const srcSel = h('select.inp');
  api.get('cases').then((r) => {
    srcSel.append(h('option', { value: '' }, '— kaynak vaka —'), ...r.cases.filter((c) => c.path !== S.case && c.latestTime).map((c) => h('option', { value: c.path }, `${c.name} (t=${c.latestTime})`)));
  });
  srcSel.addEventListener('change', () => { st.src = srcSel.value; });
  sec.body.append(row('Kaynak vaka', srcSel), row('-consistent (aynı geometri/yamalar)', toggle(st.consistent, (v) => { st.consistent = v; })),
    h('div.btn-row.end', btn('Eşle', async () => {
      if (!st.src) { toast('Kaynak vaka seçin', 'warn'); return; }
      const args = [st.src, '-sourceTime', 'latestTime'];
      if (st.consistent) args.push('-consistent');
      await runSteps([{ app: 'mapFields', args }], 'mapFields');
    }, { small: true, icon: 'play' })));
  sec.body.appendChild(h('div.form-heading', '0 / 0.orig'));
  sec.body.appendChild(h('div.btn-row',
    btn('0 → 0.orig yedekle', async () => {
      if (sm.has0orig && !await confirmDialog('0.orig üzerine yazılsın mı?')) return;
      if (sm.has0orig) await api.post('file/delete', { case: S.case, path: '0.orig' });
      await api.post('file/copy', { case: S.case, path: '0', to: '0.orig' });
      await refreshSummary();
      toast('0.orig oluşturuldu', 'ok');
    }, { small: true, disabled: !sm.times.includes('0') }),
    btn('0.orig → 0 geri yükle', async () => {
      if (!await confirmDialog('0 klasörü 0.orig ile değiştirilsin mi?')) return;
      await api.post('action', { case: S.case, action: 'restore0' });
      invalidateDicts();
      await refreshSummary();
      toast('0 geri yüklendi', 'ok');
      navigate('initial');
    }, { small: true, disabled: !sm.has0orig })));
  void zdir;
  return sec;
}
