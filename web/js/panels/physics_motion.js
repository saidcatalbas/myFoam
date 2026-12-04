// Fizik & Model → "Hareketli mesh": constant/dynamicMeshDict of the open case (GET/POST /api/motion, server/ext_motion.py).
// Solid-body motion of a cellZone (or the whole mesh): rotation with rpm, angular / linear oscillation, translation;
// overset zone motion; read-only summary of deforming (displacementLaplacian), 6-DoF and refinement set-ups.
import { api } from '../api.js';
import { S, isMultiRegion, invalidateDicts, refreshSummary, emit } from '../store.js';
import { h, btn, section, toast, input, row, select, clear, vecInput, badge } from '../ui.js';
import { navigate } from '../actions.js';
import { scene, addLine, marker, removeMarker, refreshTree } from '../scene.js';

const KIND_LABEL = {
  none: 'Yok (statik mesh)',
  solidBody: 'Katı cisim hareketi',
  multiSolidBody: 'Çoklu katı cisim hareketi',
  overset: 'Bindirmeli mesh (overset)',
  'overset-deform': 'Bindirmeli mesh (overset) + mesh deformasyonu',
  deform: 'Mesh deformasyonu (sınır hareketi verilir)',
  sixDoF: '6 serbestlik dereceli cisim (6-DoF)',
  refine: 'Uyarlamalı mesh inceltme',
  other: 'Diğer',
  error: 'Okunamadı',
};

const FN_LABEL = {
  rotatingMotion: 'Dönme (sabit devir)',
  oscillatingRotatingMotion: 'Açısal salınım',
  oscillatingLinearMotion: 'Doğrusal salınım',
  linearMotion: 'Sabit hızla öteleme',
};

/** The section (filled asynchronously); null for multi-region cases. */
export function motionSection() {
  if (isMultiRegion() || !S.case) return null;
  const hasDict = !!(S.summary && S.summary.dicts && S.summary.dicts['constant/dynamicMeshDict']);
  const sec = section('Hareketli mesh (dinamik mesh)', { open: hasDict, id: 'motion' });
  sec.classList.add('motion-sec');
  sec.body.appendChild(h('div.muted', 'yükleniyor…'));
  load(sec).catch((e) => { clear(sec.body); sec.body.appendChild(h('div.warn-box', `Hareket bilgisi alınamadı: ${e.message}`)); });
  return sec;
}

async function load(sec) {
  const st = await api.get('motion', { case: S.case });
  draw(sec, st);
}

function fmtN(x, d = 4) {
  if (x === null || x === undefined || !isFinite(x)) return '—';
  return String(+Number(x).toPrecision(d));
}

function vstr(v) { return v ? `(${v.map((x) => fmtN(x, 6)).join(' ')})` : ''; }

function draw(sec, st) {
  const body = clear(sec.body);
  const head = h('div.hstack.motion-head', h('b', KIND_LABEL[st.kind] || st.kind),
    st.dynamicFvMesh ? badge(st.dynamicFvMesh) : null, st.motionSolver ? badge(st.motionSolver) : null);
  body.appendChild(head);
  if (st.steady) {
    body.appendChild(h('div.warn-box', 'Kararlı (steady) bir çözücü seçili: mesh hareketi yalnızca geçici çözücülerle çalışır (ör. pimpleFoam). Önce Çözücü bölümünden geçici bir çözücüye geçin.'));
  } else if (st.app && st.dynamicApp === false) {
    body.appendChild(h('div.warn-box', `${st.app} dinamik mesh desteklemiyor olabilir; constant/dynamicMeshDict yok sayılır. Sıkıştırılamaz akış için pimpleFoam kullanın.`));
  }
  if (st.kind === 'error') body.appendChild(h('div.warn-box', `constant/dynamicMeshDict ayrıştırılamadı: ${st.error || ''}`));
  if (['deform', 'overset-deform'].includes(st.kind)) body.appendChild(deformInfo(st));
  if (st.kind === 'sixDoF') body.appendChild(sixDofInfo(st));
  if (['refine', 'other'].includes(st.kind)) {
    body.appendChild(h('div.info-box', 'Bu hareket türü form ile düzenlenmiyor; sözlüğü doğrudan düzenleyin.'));
  }
  const editable = ['none', 'solidBody', 'overset', 'multiSolidBody'].includes(st.kind) || !st.exists;
  if (editable) body.appendChild(form(sec, st));
  body.appendChild(interfaces(st));
  body.appendChild(h('div.btn-row', { style: { marginTop: '6px' } },
    st.exists ? btn('Sözlüğü aç', () => navigate('files', { file: 'constant/dynamicMeshDict' }), { icon: 'file', small: true }) : null,
    btn('Yenile', () => load(sec), { icon: 'refresh', small: true })));
}

function form(sec, st) {
  const overset = !!st.overset;
  const entries = st.entries || [];
  const zones = st.cellZones || [];
  const first = entries[0] || {};
  const f = {
    mode: overset ? 'overset' : (st.kind === 'none' ? 'none' : 'solidBody'),
    zone: first.zone || (overset ? (zones.find((z) => z.name !== 'background') || zones[0] || {}).name || '' : (zones.find((z) => /rotor|moving|mrf|impeller|fan/i.test(z.name)) || {}).name || ''),
    fn: FN_LABEL[first.function] ? first.function : 'rotatingMotion',
  };
  const P = (first.parsed || {});
  const axis2 = st.axis2D || [0, 0, 1];
  const vals = {
    origin: vstr(P.origin) || '(0 0 0)', axis: vstr(P.axis) || vstr(axis2), rpm: fmtN(P.rpm ?? 60, 6),
    freq: fmtN(P.freq ?? 1, 6), amplitude: vstr(P.amplitude) || (f.fn === 'oscillatingRotatingMotion' ? `(${axis2.map((x) => x * 10).join(' ')})` : '(0 0.01 0)'),
    velocity: vstr(P.velocity) || '(0.1 0 0)',
  };
  const box = h('div.form.motion-form');
  const redraw = () => {
    clear(box);
    if (!overset) {
      box.appendChild(row('Hareket', select([['none', 'Yok (statik mesh)'], ['solidBody', 'Katı cisim hareketi (bir hücre bölgesi ya da tüm mesh)']], f.mode, (v) => { f.mode = v; redraw(); }),
        'Katı cisim hareketinde seçilen hücre bölgesinin bütün noktaları birlikte hareket eder (mesh deforme olmaz). Dönen bölge ile sabit kısım arasında kayan arayüz (cyclicAMI) gerekir; tüm mesh hareket ediyorsa gerekmez.'));
    } else {
      box.appendChild(h('div.info-box', 'Bindirmeli mesh: hareket eden bileşen mesh\'i (cellZone) arka plan mesh\'inin üzerinde katı cisim olarak hareket eder; değerler her adımda iki mesh arasında aktarılır (zoneID alanı bileşenleri ayırır). Burada seçili bölgenin hareketini düzenleyebilirsiniz; diğer bölgelerin hareketi korunur.'));
    }
    if (f.mode === 'none') return;
    const zoneOpts = (overset ? [] : [['', 'Tüm mesh']]).concat(zones.map((z) => [z.name, `${z.name} (${z.nCells} hücre)`]));
    box.appendChild(row('Hareket eden bölge', select(zoneOpts, f.zone, (v) => {
      f.zone = v;
      if (overset) {
        const e = entries.find((x) => x.zone === v);
        if (e && FN_LABEL[e.function]) { f.fn = e.function; Object.assign(vals, fromParsed(e.parsed || {}, vals)); }
      }
      redraw();
    }), zones.length ? 'cellZone listesi mesh\'ten okunur. Yeni bölge: Bölgeler & İşlemler paneli (silindir/halka seçimi → cellZone).' : 'Mesh\'te cellZone yok: Bölgeler & İşlemler panelinden oluşturun (ör. silindir/halka seçimi → cellZone).'));
    box.appendChild(row('Hareket fonksiyonu', select(Object.entries(FN_LABEL), f.fn, (v) => { f.fn = v; redraw(); })));
    const needOrigin = ['rotatingMotion', 'oscillatingRotatingMotion'].includes(f.fn);
    if (needOrigin) {
      const oIn = vecInput(vals.origin, (v) => { vals.origin = v; });
      const z = zones.find((x) => x.name === f.zone);
      box.appendChild(row('Dönme merkezi', h('span.hstack', oIn, z && z.centre ? btn('Bölge merkezi', () => {
        const c = z.centre.slice();
        // 2D: keep the out-of-plane coordinate of the axis line irrelevant -> use the centre as is
        vals.origin = vstr(c);
        oIn.setValue(vals.origin);
      }, { small: true, title: 'Seçili hücre bölgesinin ağırlık merkezi' }) : null), null, { unit: 'm' }));
    }
    if (f.fn === 'rotatingMotion') {
      box.appendChild(row('Dönme ekseni', vecInput(vals.axis, (v) => { vals.axis = v; }), st.axis2D ? `2B mesh: eksen ${vstr(st.axis2D)} (mesh düzlemine dik) olmalı.` : 'Sağ el kuralı: başparmak eksen yönünde, dönüş parmaklar yönünde.'));
      const om = h('span.faint');
      const upd = () => { const r = Number(vals.rpm); om.textContent = isFinite(r) ? `ω = ${fmtN(r * 2 * Math.PI / 60, 5)} rad/s, periyot ${r ? fmtN(60 / Math.abs(r), 4) + ' s' : '—'}` : ''; };
      box.appendChild(row('Devir hızı', h('div.motion-rpm', input(vals.rpm, (v) => { vals.rpm = v; upd(); }, { cls: 'num', live: 80 }), om), 'Negatif değer ters yönde döndürür.', { unit: 'dev/dk' }));
      upd();
    }
    if (f.fn === 'oscillatingRotatingMotion') {
      box.appendChild(row('Açı genliği (x y z eksenleri)', vecInput(vals.amplitude, (v) => { vals.amplitude = v; }), 'Her eksen etrafındaki en büyük dönme açısı [derece]: açı = genlik·sin(2π·f·t). 2B mesh\'te yalnız mesh düzlemine dik bileşeni kullanın.', { unit: '°' }));
    }
    if (f.fn === 'oscillatingLinearMotion') {
      box.appendChild(row('Genlik vektörü', vecInput(vals.amplitude, (v) => { vals.amplitude = v; }), 'Yer değiştirme = genlik·sin(2π·f·t).', { unit: 'm' }));
    }
    if (['oscillatingRotatingMotion', 'oscillatingLinearMotion'].includes(f.fn)) {
      box.appendChild(row('Frekans', input(vals.freq, (v) => { vals.freq = v; }, { cls: 'num' }), null, { unit: 'Hz' }));
    }
    if (f.fn === 'linearMotion') {
      box.appendChild(row('Hız vektörü', vecInput(vals.velocity, (v) => { vals.velocity = v; }), 'Bölge bu sabit hızla ötelenir.', { unit: 'm/s' }));
    }
    box.appendChild(h('div.btn-row', { style: { marginTop: '6px' } },
      btn('Kaydet', () => save(sec, f, vals), { icon: 'save', primary: true, small: true }),
      btn('3B\'de göster', () => preview(st, f, vals), { icon: 'eye', small: true, title: 'Hareket eden bölgeyi ve dönme eksenini 3B görünümde göster' })));
  };
  redraw();
  return box;
}

function fromParsed(P, vals) {
  return {
    origin: vstr(P.origin) || vals.origin, axis: vstr(P.axis) || vals.axis, rpm: P.rpm !== undefined ? fmtN(P.rpm, 6) : vals.rpm,
    freq: P.freq !== undefined ? fmtN(P.freq, 6) : vals.freq, amplitude: vstr(P.amplitude) || vals.amplitude, velocity: vstr(P.velocity) || vals.velocity,
  };
}

async function save(sec, f, vals) {
  const body = { case: S.case, mode: f.mode, zone: f.zone, function: f.fn, origin: vals.origin, axis: vals.axis, rpm: Number(vals.rpm),
    freq: Number(vals.freq), amplitude: vals.amplitude, velocity: vals.velocity };
  const st = await api.post('motion', body);
  toast(f.mode === 'none' ? 'Mesh hareketi kapatıldı (dynamicFvMesh staticFvMesh)' : 'Hareket kaydedildi: constant/dynamicMeshDict', 'ok');
  invalidateDicts('constant/dynamicMeshDict');
  emit('files-changed', 'constant/dynamicMeshDict');
  await refreshSummary().catch(() => {});
  draw(sec, st);
}

async function preview(st, f, vals) {
  if (!scene.v) return;
  const pv = (s) => (String(s).match(/-?[\d.]+(?:e[-+]?\d+)?/gi) || []).map(Number);
  if (f.zone) {
    try {
      const pkg = await api.get('viz/zone', { case: S.case, kind: 'cellZones', name: f.zone });
      const o = pkg.objects[0];
      const id = 'motion:zone';
      scene.v.remove(id);
      if (o && o.positions) {
        scene.v.addMesh(id, { positions: o.positions, indices: o.indices, edges: o.edges, color: [0.35, 0.75, 0.95], name: `${f.zone} (hareketli)`,
          group: 'helpers', representation: 'surfaceEdges', colorBy: 'solid' });
      }
    } catch (e) { toast(`Bölge gösterilemedi: ${e.message}`, 'warn'); }
  }
  scene.v.remove('motion-axis');
  removeMarker('motion-origin');
  if (['rotatingMotion', 'oscillatingRotatingMotion'].includes(f.fn)) {
    const o = pv(vals.origin);
    const a = pv(f.fn === 'rotatingMotion' ? vals.axis : (st.axis2D ? vstr(st.axis2D) : '(0 0 1)'));
    const n = Math.hypot(a[0] || 0, a[1] || 0, a[2] || 0);
    if (o.length === 3 && n > 0) {
      const b = (S.mesh && S.mesh.bounds) || [[-1, -1, -1], [1, 1, 1]];
      const L = 0.6 * Math.hypot(b[1][0] - b[0][0], b[1][1] - b[0][1], b[1][2] - b[0][2]);
      const u = a.map((x) => x / n);
      addLine('motion-axis', o.map((x, i) => x - L * u[i]), o.map((x, i) => x + L * u[i]), [0.98, 0.55, 0.2]);
      marker('motion-origin', o, 'dönme merkezi');
    }
  }
  refreshTree();
}

function deformInfo(st) {
  const box = h('div.stack');
  box.appendChild(h('div.info-box', 'Mesh deformasyonu: sınır noktalarının hareketi 0/pointDisplacement dosyasında verilir, iç noktalar hareket çözücüsüyle (motionSolver) yeniden dağıtılır; topoloji değişmez. Büyük hareketlerde hücreler bozulabilir — o durumda bindirmeli (overset) mesh ya da katı cisim + kayan arayüz kullanın.'));
  if (st.diffusivity) box.appendChild(row('Yayılım (diffusivity)', h('span.mono', String(st.diffusivity)), 'inverseDistance: hareket eden yamaya yakın hücreler onunla birlikte taşınır, deformasyonu uzaktaki hücreler üstlenir.'));
  const mv = st.moving || [];
  if (mv.length) {
    box.appendChild(h('div.form-heading', 'Hareketi verilen yamalar (0/pointDisplacement)'));
    for (const m of mv) {
      const parts = [m.type];
      if (m.amplitude) parts.push(`genlik ${m.amplitude}`);
      if (m.omega) parts.push(isFinite(+m.omega) ? `ω ${m.omega} rad/s (${fmtN(+m.omega / (2 * Math.PI), 4)} Hz)` : `ω ${m.omega}`);
      box.appendChild(h('div.hstack', h('b.mono', m.patch), h('span.faint', parts.join(' · '))));
    }
  }
  box.appendChild(btn('0/pointDisplacement dosyasını aç', () => navigate('files', { file: '0/pointDisplacement' }), { icon: 'file', small: true }));
  return box;
}

function sixDofInfo(st) {
  const d = st.sixDoF || {};
  return h('div.stack', h('div.info-box', '6-DoF: cismin hareketi akış kuvvetlerinden (basınç + viskoz) hesaplanır; kütle, ağırlık merkezi ve atalet momenti sözlükte verilir. Mesh, cismin çevresindeki iç/dış mesafe arasında deforme olur.'),
    h('div.kv', Object.entries(d).flatMap(([k, v]) => [h('span', k), h('span.mono', typeof v === 'string' ? v : JSON.stringify(v))])));
}

function interfaces(st) {
  const box = h('div.stack');
  const pts = st.patches || [];
  const ami = pts.filter((p) => p.type === 'cyclicAMI' || p.type === 'cyclicACMI');
  const ovs = pts.filter((p) => p.type === 'overset');
  if (ami.length) {
    box.appendChild(h('div.form-heading', 'Kayan arayüzler (cyclicAMI)'));
    for (const p of ami) box.appendChild(h('div.hstack', h('b.mono', p.name), h('span.faint', `↔ ${p.neighbourPatch || '?'} · ${p.nFaces} yüz`)));
    box.appendChild(h('div.faint', 'Arayüzün iki tarafı aynı yüzeyi paylaşan ayrı yamalardır; dönen taraf hareket ederken değerler ağırlıklı olarak aktarılır. Çözücü logundaki "AMI: Patch source sum(weights)" satırları 1\'e yakın olmalı.'));
  } else if (st.kind === 'solidBody' && (st.entries || []).some((e) => e.zone)) {
    box.appendChild(h('div.warn-box', 'Mesh\'te kayan arayüz (cyclicAMI) yok: bir cellZone tek başına döndürülürse komşu sabit hücrelerle arasındaki yüzler bozulur. Dönen bölgeyi sabit kısımdan ayıran bir AMI arayüzü gerekir (ör. snappyHexMesh/blockMesh ile iki ayrı bölge + cyclicAMI yamaları). Hazır örnek: Yeni vaka → Hazır başlangıç vakaları → Karıştırıcı.'));
  }
  if (ovs.length) {
    box.appendChild(h('div.form-heading', 'Bindirmeli mesh sınırları (overset)'));
    for (const p of ovs) box.appendChild(h('div.hstack', h('b.mono', p.name), h('span.faint', `${p.nFaces} yüz`)));
  }
  return box;
}
