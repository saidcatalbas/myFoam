// Bölgeler & mesh işlemleri: cellZone/faceZone/set yönetimi, 3B önizlemeli seçim oluşturucu (topoSet),
// seçime dayalı işlemler (setFields, refineMesh, subsetMesh, createPatch, createBaffles), dönüşümler,
// bölge fiziği (MRF, gözenekli bölge, ısı/momentum kaynağı)
import { api } from '../api.js';
import { S, loadDict, dictOps, setDict, getIn, runSteps, waitJob, trackJob, refreshMesh, refreshSummary, invalidateDicts, scope, solvedFields } from '../store.js';
import { h, btn, icon, iconBtn, section, toast, row, input, select, toggle, vecInput, fmt, clear, tabs, empty, confirmDialog, promptDialog, menu, debounce, unq, parseVec } from '../ui.js';
import { bindFields } from '../forms.js';
import { scene, addBoxOutline, addLine, marker, removeMarker, pickPoint, refreshTree, loadBoundary } from '../scene.js';
import { navigate } from '../actions.js';

let tab = 'zones';
const CAD_NOTE = 'Bu girdi CAD modelinden gelir; burada yapılan değişiklik bir sonraki Mesh\'e gönder\'de CAD\'deki değerle değişir.';
let builder = null;          // persisted builder state across re-renders

const CELL_SRC = [
  ['boxToCell', 'Kutu'], ['sphereToCell', 'Küre / küresel kabuk'], ['cylinderToCell', 'Silindir / halka'],
  ['rotatedBoxToCell', 'Döndürülmüş kutu'], ['clipPlaneToCell', 'Düzlemin üstü (yarım uzay)'],
  ['searchableSurfaceToCell', 'Kapalı STL yüzeyinin içi'], ['patchToCell', 'Yamaya komşu hücreler'],
  ['zoneToCell', 'Mevcut cellZone'], ['cellToCell', 'Mevcut cellSet'], ['fieldToCell', 'Alan değeri aralığı'],
  ['haloToCell', 'Seçimi büyüt (komşu katman)'], ['nbrToCell', 'Az komşulu hücreler'],
];
const FACE_SRC = [
  ['patchToFace', 'Yamanın yüzleri'], ['boxToFace', 'Kutu içindeki yüzler'], ['sphereToFace', 'Küre içindeki yüzler'],
  ['cylinderToFace', 'Silindir içindeki yüzler'], ['normalToFace', 'Normali belli yönde olanlar'],
  ['searchableSurfaceToFace', 'Kapalı STL içindeki yüzler'], ['zoneToFace', 'Mevcut faceZone'], ['faceToFace', 'Mevcut faceSet'],
  ['boundaryToFace', 'Tüm sınır yüzleri'],
];
const ACTIONS = [['new', 'yeni'], ['add', '+ ekle'], ['subtract', '− çıkar'], ['subset', '∩ kesişim'], ['invert', 'ters çevir']];

export default async function render(root, ctx) {
  const sc = scope();
  if (!S.mesh || !S.mesh.exists) await refreshMesh().catch(() => null);
  if (!S.mesh || !S.mesh.exists) {
    root.appendChild(empty('Mesh yok — önce Mesh panelinden mesh oluşturun ya da içe aktarın.', 'grid', btn('Mesh paneline git', () => navigate('mesh'), { small: true })));
    return;
  }
  if (ctx.focus && String(ctx.focus).includes('physics')) tab = 'physics';
  const body = h('div.stack');
  const ids = ['zones', 'select', 'ops', 'physics'];
  const t = tabs([
    { id: 'zones', label: 'Bölgeler', icon: 'layers' },
    { id: 'select', label: 'Seçim oluştur', icon: 'target' },
    { id: 'ops', label: 'Mesh işlemleri', icon: 'scissors' },
    { id: 'physics', label: 'Bölge fiziği', icon: 'flask' },
  ], tab, (id) => { tab = id; draw(); });
  [...t.children].forEach((c, i) => c.classList.toggle('active', ids[i] === tab));
  root.append(t, body);
  let disposeTab = null;
  const draw = async () => {
    if (disposeTab) { disposeTab(); disposeTab = null; }
    clear(body);
    try {
      if (tab === 'zones') disposeTab = await zonesTab(body);
      else if (tab === 'select') disposeTab = await selectTab(body);
      else if (tab === 'ops') disposeTab = await opsTab(body);
      else disposeTab = await physicsTab(body);
    } catch (e) { body.appendChild(h('div.error-box', e.message)); console.error(e); }
  };
  await draw();
  sc.on('mesh', () => { if (tab === 'zones') draw(); });
  return () => { sc.dispose(); if (disposeTab) disposeTab(); clearPreview(); };
}

// ---------------------------------------------------------------------------
// helpers
// ---------------------------------------------------------------------------
const nums = (s) => (String(s ?? '').match(/-?\d*\.?\d+(?:e[-+]?\d+)?/gi) || []).map(Number);
const vstr = (v) => '(' + v.map((x) => +(+x).toPrecision(6)).join(' ') + ')';
const meshCentre = () => S.mesh.bounds[0].map((x, i) => (x + S.mesh.bounds[1][i]) / 2);
const meshSize = () => Math.max(...S.mesh.bounds[1].map((x, i) => x - S.mesh.bounds[0][i]));

async function runJob(steps, title, { refresh = true } = {}) {
  const j = await runSteps(steps, title);
  const r = await waitJob(j.id);
  if (r.status === 'done' && refresh) {
    await refreshMesh().catch(() => {});
    loadBoundary({}).catch(() => {});
  }
  if (r.status !== 'done') toast(`${title}: başarısız — konsol/teşhis panelinde ayrıntı var`, 'error', 7000);
  return r;
}

async function showZone(kind, name, color = [0.95, 0.45, 0.85]) {
  const pkg = await api.get('viz/zone', { case: S.case, kind, name });
  const o = pkg.objects[0];
  const id = `zone:${kind}:${name}`;
  scene.v.remove(id);
  if (o.kind === 'points') scene.v.addPoints(id, { positions: o.positions, color, size: 7, name, group: 'zones' });
  else {
    scene.v.addMesh(id, { positions: o.positions, indices: o.indices, edges: o.edges, color, name: `${name} (${pkg.meta.n})`,
      group: 'zones', representation: 'surfaceEdges', colorBy: 'solid' });
    scene.v.setClipping && scene.v.setClipping(id, false);
  }
  for (const pid of scene.v.ids('patches')) scene.v.setOpacity(pid, 0.2);
  refreshTree();
  return pkg.meta;
}

function clearPreview() {
  if (!scene.v) return;
  scene.v.remove('selection');
  for (const id of scene.v.ids('helpers')) if (id.startsWith('gz:')) scene.v.remove(id);
  removeMarker('gz-pt');
  refreshTree();
}

function circle(c, n, r, seg = 48) {
  // orthonormal basis around n
  const nn = norm(n);
  const a = Math.abs(nn[0]) < 0.9 ? [1, 0, 0] : [0, 1, 0];
  const u = norm(cross(nn, a));
  const v = cross(nn, u);
  const pts = [];
  for (let i = 0; i <= seg; i++) {
    const t = (i / seg) * Math.PI * 2;
    pts.push(c.map((x, k) => x + r * (Math.cos(t) * u[k] + Math.sin(t) * v[k])));
  }
  return pts;
}
const cross = (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
const norm = (a) => { const l = Math.hypot(...a) || 1; return a.map((x) => x / l); };

function polyline(id, pts, color) {
  const pos = new Float32Array(pts.flat());
  const idx = [];
  for (let i = 0; i < pts.length - 1; i++) idx.push(i, i + 1);
  scene.v.addLines(id, { positions: pos, indices: new Uint32Array(idx), color, width: 2, name: id, group: 'helpers' });
}

function drawGizmos(ops) {
  for (const id of scene.v.ids('helpers')) if (id.startsWith('gz:')) scene.v.remove(id);
  ops.forEach((op, i) => {
    const p = op.params || {};
    const col = op.action === 'subtract' ? [0.95, 0.35, 0.35] : op.action === 'subset' ? [0.95, 0.8, 0.3] : [0.35, 0.85, 0.95];
    const id = `gz:${i}`;
    try {
      if (/^box/.test(op.source)) addBoxOutline(id, nums(p.min), nums(p.max), col);
      else if (/^sphere/.test(op.source)) {
        const c = nums(p.origin), r = +p.radius || 0;
        if (c.length === 3 && r > 0) [[1, 0, 0], [0, 1, 0], [0, 0, 1]].forEach((n, k) => polyline(`${id}:${k}`, circle(c, n, r), col));
      } else if (/^cylinder/.test(op.source)) {
        const a = nums(p.point1), b = nums(p.point2), r = +p.radius || 0;
        if (a.length === 3 && b.length === 3 && r > 0) {
          const ax = b.map((x, k) => x - a[k]);
          polyline(`${id}:a`, circle(a, ax, r), col);
          polyline(`${id}:b`, circle(b, ax, r), col);
          addLine(`${id}:ax`, a, b, col);
        }
      } else if (op.source === 'rotatedBoxToCell') {
        const o = nums(p.origin), I = nums(p.i), J = nums(p.j), K = nums(p.k);
        if ([o, I, J, K].every((v) => v.length === 3)) {
          const P = (a, b, c) => o.map((x, k) => x + a * I[k] + b * J[k] + c * K[k]);
          const c8 = [P(0, 0, 0), P(1, 0, 0), P(1, 1, 0), P(0, 1, 0), P(0, 0, 1), P(1, 0, 1), P(1, 1, 1), P(0, 1, 1)];
          const ed = [[0, 1], [1, 2], [2, 3], [3, 0], [4, 5], [5, 6], [6, 7], [7, 4], [0, 4], [1, 5], [2, 6], [3, 7]];
          ed.forEach(([x, y], k) => addLine(`${id}:${k}`, c8[x], c8[y], col));
        }
      } else if (op.source === 'clipPlaneToCell') {
        const c = nums(p.point), n = nums(p.normal);
        if (c.length === 3 && n.length === 3) {
          polyline(`${id}:p`, circle(c, n, meshSize() * 0.35, 4), col);
          addLine(`${id}:n`, c, c.map((x, k) => x + norm(n)[k] * meshSize() * 0.15), col);
        }
      }
    } catch { /* ignore gizmo errors */ }
  });
  refreshTree();
}

function defaultParams(src) {
  const c = meshCentre();
  const s = meshSize() / 6;
  const v3 = (o) => vstr(c.map((x, i) => x + o[i]));
  switch (src) {
    case 'boxToCell': case 'boxToFace': return { min: v3([-s, -s, -s]), max: v3([s, s, s]) };
    case 'sphereToCell': case 'sphereToFace': return { origin: vstr(c), radius: String(+s.toPrecision(3)), innerRadius: '' };
    case 'cylinderToCell': case 'cylinderToFace': return { point1: v3([-s, 0, 0]), point2: v3([s, 0, 0]), radius: String(+(s / 2).toPrecision(3)), innerRadius: '' };
    case 'rotatedBoxToCell': return { origin: v3([-s, -s, -s]), i: vstr([2 * s, 0, 0]), j: vstr([0, 2 * s, 0]), k: vstr([0, 0, 2 * s]) };
    case 'clipPlaneToCell': return { point: vstr(c), normal: '(1 0 0)' };
    case 'searchableSurfaceToCell': case 'searchableSurfaceToFace': return { surfaceName: ((S.summary.surfaces || []).find((f) => !f.endsWith('.eMesh')) || '') };
    case 'patchToCell': case 'patchToFace': return { patch: (S.mesh.patches[0] || {}).name || '' };
    case 'zoneToCell': case 'zoneToFace': return { zone: '' };
    case 'cellToCell': case 'faceToFace': return { set: '' };
    case 'fieldToCell': return { field: 'U', min: '0', max: '1' };
    case 'haloToCell': return { steps: '1' };
    case 'nbrToCell': return { neighbours: '4' };
    case 'normalToFace': return { normal: '(0 0 1)', cos: '0.01' };
    default: return {};
  }
}

// parameter editors per source
function paramEditor(op, zl, onChange) {
  const p = op.params;
  const f = h('div.form.compact');
  const vec = (k, label, pickable = true) => {
    const vi = vecInput(p[k], (v) => { p[k] = v; onChange(); });
    const pickBtn = pickable ? iconBtn('target', '3B\'den seç', async () => {
      const hit = await pickPoint('point', `${label}: 3B görünümde bir noktaya tıklayın`);
      if (!hit) return;
      p[k] = vstr(hit.point);
      vi.setValue(p[k]);
      onChange();
    }) : null;
    f.appendChild(row(label, h('span.hstack.grow', vi, pickBtn)));
  };
  const num = (k, label, ph = '') => f.appendChild(row(label, input(p[k] ?? '', (v) => { p[k] = v; onChange(); }, { cls: 'num', placeholder: ph, live: 400 })));
  const sel = (k, label, opts) => f.appendChild(row(label, select(opts, p[k], (v) => { p[k] = v; onChange(); }, { placeholder: '— seçin —' })));
  switch (op.source) {
    case 'boxToCell': case 'boxToFace':
      vec('min', 'Min köşe'); vec('max', 'Maks köşe');
      f.appendChild(h('div.btn-row', btn('Mesh sınırlarına yay', () => { p.min = vstr(S.mesh.bounds[0].map((x) => x - 1e-9)); p.max = vstr(S.mesh.bounds[1].map((x) => x + 1e-9)); onChange(true); }, { small: true, ghost: true })));
      break;
    case 'sphereToCell': case 'sphereToFace':
      vec('origin', 'Merkez'); num('radius', 'Yarıçap'); num('innerRadius', 'İç yarıçap (kabuk)', '0');
      break;
    case 'cylinderToCell': case 'cylinderToFace':
      vec('point1', 'Eksen başı'); vec('point2', 'Eksen sonu'); num('radius', 'Yarıçap'); num('innerRadius', 'İç yarıçap (halka)', '0');
      break;
    case 'rotatedBoxToCell':
      vec('origin', 'Köşe (origin)'); vec('i', 'Kenar i', false); vec('j', 'Kenar j', false); vec('k', 'Kenar k', false);
      f.appendChild(h('div.faint', 'i, j, k sağ el sistemi oluşturmalı ((i×j)·k > 0), aksi halde hiçbir hücre seçilmez.'));
      break;
    case 'clipPlaneToCell':
      vec('point', 'Düzlem noktası'); vec('normal', 'Normal (seçilen taraf)', false);
      break;
    case 'searchableSurfaceToCell': case 'searchableSurfaceToFace':
      sel('surfaceName', 'Kapalı yüzey', (S.summary.surfaces || []).filter((x) => !x.endsWith('.eMesh')));
      f.appendChild(h('div.faint', 'Yüzey kapalı (su geçirmez) olmalı; hücre merkezi içerideyse seçilir.'));
      break;
    case 'patchToCell': case 'patchToFace':
      sel('patch', 'Yama', S.mesh.patches.map((x) => [x.name, `${x.name} (${x.type}, ${x.nFaces})`]));
      break;
    case 'zoneToCell':
      sel('zone', 'cellZone', zl.cellZones.map((z) => z.name));
      break;
    case 'zoneToFace':
      sel('zone', 'faceZone', zl.faceZones.map((z) => z.name));
      break;
    case 'cellToCell':
      sel('set', 'cellSet', zl.sets.filter((x) => x.class === 'cellSet').map((z) => z.name));
      break;
    case 'faceToFace':
      sel('set', 'faceSet', zl.sets.filter((x) => x.class === 'faceSet').map((z) => z.name));
      break;
    case 'fieldToCell': {
      const flds = (S.summary.fields0 || []).map((x) => x.name);
      sel('field', 'Alan (vektörde |büyüklük|)', flds.length ? flds : ['U', 'p']);
      num('min', 'Min'); num('max', 'Maks');
      f.appendChild(h('div.faint', 'Son zaman adımındaki değerler kullanılır.'));
      break;
    }
    case 'haloToCell': num('steps', 'Katman sayısı'); break;
    case 'nbrToCell': num('neighbours', 'En fazla komşu'); break;
    case 'normalToFace': vec('normal', 'Yön', false); num('cos', 'Tolerans (1−cos)'); break;
    default: break;
  }
  return f;
}

// ---------------------------------------------------------------------------
// tab: zones & sets
// ---------------------------------------------------------------------------
async function zonesTab(root) {
  const zl = await api.get('zones', { case: S.case });
  const kinds = [['cellZones', 'Hücre bölgeleri (cellZones)', 'MRF, gözenekli bölge, fvOptions kaynakları ve çok bölgeli (CHT) çözümler cellZone kullanır.'],
    ['faceZones', 'Yüz bölgeleri (faceZones)', 'İç yüzeyler: baffle, fan, AMI arayüzleri, akı ölçümü.'],
    ['pointZones', 'Nokta bölgeleri (pointZones)', null]];
  for (const [kind, title, hint] of kinds) {
    const list = zl[kind] || [];
    const sec = section(`${title}`, { badge: h('span.badge', String(list.length)), open: kind !== 'pointZones' || list.length > 0 });
    if (hint) sec.body.appendChild(h('div.faint', hint));
    if (!list.length) sec.body.appendChild(h('div.muted', 'Yok. "Seçim oluştur" sekmesinden ya da snappy refinementSurfaces → cellZone ile oluşturun.'));
    for (const z of list) sec.body.appendChild(zoneRow(kind, z));
    root.appendChild(sec);
  }
  const sets = zl.sets || [];
  const ssec = section('Kümeler (sets)', { badge: h('span.badge', String(sets.length)), open: sets.length > 0 });
  ssec.body.appendChild(h('div.faint', 'topoSet / checkMesh / snappy tarafından constant/polyMesh/sets altına yazılan hücre, yüz ve nokta kümeleri.'));
  for (const s of sets) ssec.body.appendChild(zoneRow('sets', s));
  root.appendChild(ssec);
  if ((zl.cellZones || []).length) {
    root.appendChild(section('Çok bölgeli mesh (CHT)', { open: false },
      h('div.muted', 'splitMeshRegions -cellZones: her cellZone ayrı bir bölge (region) mesh\'i olur (constant/<bölge>/polyMesh). chtMultiRegionFoam vakaları için.'),
      h('div.btn-row', btn('splitMeshRegions -cellZones -overwrite', async () => {
        if (!await confirmDialog('Mesh cellZone\'lara göre ayrı bölgelere bölünecek. Devam?')) return;
        await runJob([{ app: 'splitMeshRegions', args: ['-cellZones', '-overwrite'] }], 'splitMeshRegions');
      }, { small: true, icon: 'scissors' }))));
  }
  return () => {};
}

function zoneRow(kind, z) {
  const ico = kind === 'cellZones' ? 'cube' : kind === 'faceZones' ? 'layers' : kind === 'pointZones' ? 'dots' : (z.class === 'cellSet' ? 'cube' : z.class === 'faceSet' ? 'layers' : 'dots');
  const sub = kind === 'sets' ? `${z.class} · ${z.n.toLocaleString(mfLocale())}` : `${z.n.toLocaleString(mfLocale())} ${kind === 'cellZones' ? 'hücre' : kind === 'faceZones' ? 'yüz' : 'nokta'}`;
  const info = h('span.faint');
  const el = h('div.item', icon(ico, 14), h('div.item-main', h('div.item-title.mono', z.name), h('div.item-sub', sub, ' ', info)),
    iconBtn('eye', '3B\'de göster', async () => {
      try {
        const m = await showZone(kind, z.name);
        info.textContent = m.volume ? `· V=${fmt(m.volume, 3)} m³` : m.area ? `· A=${fmt(m.area, 3)} m²` : '';
      } catch (e) { toast(e.message, 'error'); }
    }),
    iconBtn('dots', 'İşlemler', (ev) => {
      const anchor = ev.currentTarget;
      const items = [];
      if (kind === 'cellZones') {
        items.push({ label: 'MRF (dönen bölge) yap', icon: 'refresh', onClick: () => { tab = 'physics'; pendingPhys = { kind: 'MRF', zone: z.name }; navigate('zones', 'physics'); } });
        items.push({ label: 'Gözenekli bölge yap', icon: 'filter', onClick: () => { tab = 'physics'; pendingPhys = { kind: 'porosity', zone: z.name }; navigate('zones', 'physics'); } });
        items.push({ label: 'Isı / momentum kaynağı ekle', icon: 'sun', onClick: () => { tab = 'physics'; pendingPhys = { kind: 'heat', zone: z.name }; navigate('zones', 'physics'); } });
        items.push({ label: 'Sınırından faceZone oluştur', icon: 'layers', onClick: () => zoneOp('faceZoneOf', kind, z.name) });
        items.push({ label: 'Seçim oluşturucuda kullan', icon: 'target', onClick: () => { builder = newBuilder('cell'); builder.ops = [{ action: 'new', source: 'zoneToCell', params: { zone: z.name } }]; tab = 'select'; navigate('zones'); } });
      }
      if (kind === 'faceZones') {
        items.push({ label: 'İç duvar (baffle) yap — createBaffles', icon: 'scissors', onClick: () => bafflesFromZone(z.name) });
      }
      if (kind === 'sets') {
        items.push({ label: 'Bölgeye (zone) dönüştür', icon: 'layers', onClick: () => zoneOp('toZone', kind, z.name) });
        if (z.class === 'cellSet') items.push({ label: 'Seçim oluşturucuda kullan', icon: 'target', onClick: () => { builder = newBuilder('cell'); builder.ops = [{ action: 'new', source: 'cellToCell', params: { set: z.name } }]; tab = 'select'; navigate('zones'); } });
      } else {
        items.push({ label: 'Kümeye (set) dönüştür', icon: 'copy', onClick: () => zoneOp('toSet', kind, z.name) });
        items.push({ label: 'Yeniden adlandır', icon: 'file', onClick: async () => {
          const nn = await promptDialog('Yeni ad', z.name);
          if (nn && nn !== z.name) zoneOp('rename', kind, z.name, nn);
        } });
      }
      items.push({ label: 'Sil', icon: 'trash', danger: true, onClick: async () => {
        if (await confirmDialog(`${z.name} silinsin mi?${kind === 'cellZones' ? ' (MRF/fvOptions bu bölgeye başvuruyorsa güncelleyin)' : ''}`, { danger: true })) zoneOp('delete', kind, z.name);
      } });
      menu(anchor, items);
    }));
  return el;
}

let pendingPhys = null;

async function zoneOp(op, kind, name, newName) {
  try {
    const r = await api.post('zones/op', { case: S.case, op, kind, name, newName });
    if (r.job) {
      const res = await trackJob(r.job);
      if (res.status !== 'done') { toast('İşlem başarısız — konsolu kontrol edin', 'error'); return; }
    }
    toast(r.message || 'Tamam', 'ok');
    scene.v.remove(`zone:${kind}:${name}`);
    navigate('zones');
  } catch (e) { toast(e.message, 'error'); }
}

async function bafflesFromZone(fz) {
  const st = { type: 'wall' };
  const ok = await confirmDialog(h('div', h('p', `'${fz}' faceZone'u iki taraflı iç yamaya (baffle) çevrilecek: ${fz}_master / ${fz}_slave.`),
    row('Yama tipi', select([['wall', 'wall (ince duvar)'], ['patch', 'patch']], st.type, (v) => { st.type = v; }))), { ok: 'createBaffles çalıştır' });
  if (!ok) return;
  const cb = { internalFacesOnly: 'true', baffles: { [fz]: { type: 'faceZone', zoneName: fz, patchPairs: { type: st.type } } } };
  await api.post('dict/write', { case: S.case, path: 'system/createBafflesDict.myfoam', object: 'createBafflesDict', content: cb });
  const r = await runJob([{ app: 'createBaffles', args: ['-dict', 'system/createBafflesDict.myfoam', '-overwrite'] }, { app: 'checkMesh', allowFail: true }], `createBaffles ${fz}`);
  if (r.status === 'done') toast('Baffle yamaları oluşturuldu — Sınır Koşulları panelinde koşullarını kontrol edin', 'ok', 7000);
}

// ---------------------------------------------------------------------------
// tab: selection builder
// ---------------------------------------------------------------------------
function newBuilder(kind) {
  const src = kind === 'cell' ? 'boxToCell' : 'patchToFace';
  return { kind, name: kind === 'cell' ? 'zone1' : 'faces1', ops: [{ action: 'new', source: src, params: defaultParams(src) }],
    targets: { zone: true, faceZone: false, setFields: [], refine: null, subset: null, patch: null, baffles: null }, live: true };
}

async function selectTab(root) {
  if (!builder) builder = newBuilder('cell');
  const B = builder;
  const zl = await api.get('zones', { case: S.case });
  const info = h('div.sel-info');
  const opsBox = h('div.stack');
  const tgBox = h('div');
  let seq = 0;

  const preview = debounce(async () => {
    const my = ++seq;
    drawGizmos(B.ops);
    if (!B.live) return;
    info.className = 'sel-info busy';
    info.textContent = 'Hesaplanıyor…';
    try {
      const pkg = await api.post('select/preview', { case: S.case, kind: B.kind, ops: B.ops.map(cleanOp) });
      if (my !== seq) return;
      const m = pkg.meta;
      const o = pkg.objects[0];
      scene.v.remove('selection');
      if (o.positions && o.positions.length) {
        scene.v.addMesh('selection', { positions: o.positions, indices: o.indices, edges: o.edges, color: B.kind === 'cell' ? [0.25, 0.8, 0.95] : [0.98, 0.6, 0.2],
          name: `Seçim (${m.n})`, group: 'helpers', representation: 'surfaceEdges', colorBy: 'solid' });
        scene.v.setClipping && scene.v.setClipping('selection', false);
        for (const pid of scene.v.ids('patches')) scene.v.setOpacity(pid, 0.18);
      }
      refreshTree();
      info.className = 'sel-info' + (m.n ? '' : ' empty');
      clear(info);
      if (B.kind === 'cell') {
        info.append(h('b', `${m.n.toLocaleString(mfLocale())} hücre`), ` (%${fmt(100 * m.n / Math.max(m.total, 1), 3)})`,
          ` · hacim ${fmt(m.volume, 3)} m³ (%${fmt(100 * m.volume / Math.max(m.totalVolume, 1e-300), 3)})`, h('span.faint', ` · ${m.ms} ms`));
      } else {
        info.append(h('b', `${m.n.toLocaleString(mfLocale())} yüz`), ` · alan ${fmt(m.area, 3)} m² · sınırda ${m.nBoundary}`,
          m.patches && Object.keys(m.patches).length ? h('div.faint', 'yamalar: ' + Object.entries(m.patches).map(([k, v]) => `${k} ${v}`).join(', ')) : null);
      }
      if (m.bounds) info.appendChild(h('div.faint', `sınırlar ${vstr(m.bounds[0])} – ${vstr(m.bounds[1])}`));
      if (!m.n) info.appendChild(h('div', 'Seçim boş — parametreleri kontrol edin.'));
    } catch (e) {
      if (my !== seq) return;
      info.className = 'sel-info error';
      info.textContent = e.message;
    }
  }, 350);

  const drawOps = () => {
    clear(opsBox);
    const srcList = B.kind === 'cell' ? CELL_SRC : FACE_SRC;
    B.ops.forEach((op, i) => {
      const card = h('div.card.sel-op');
      const actSel = i === 0 ? h('span.badge', 'başlangıç') : select(ACTIONS.filter(([a]) => a !== 'new'), op.action, (v) => { op.action = v; drawOps(); preview(); });
      const head = h('div.card-head', h('span.sel-n', String(i + 1)), actSel);
      if (op.action !== 'invert') {
        head.appendChild(select(srcList, op.source, (v) => { op.source = v; op.params = defaultParams(v); drawOps(); preview(); }));
      } else head.appendChild(h('span.muted.grow', 'seçimin tersi alınır'));
      head.appendChild(iconBtn('trash', 'Kaldır', () => { B.ops.splice(i, 1); if (!B.ops.length) B.ops.push({ action: 'new', source: srcList[0][0], params: defaultParams(srcList[0][0]) }); B.ops[0].action = 'new'; drawOps(); preview(); }));
      card.appendChild(head);
      if (op.action !== 'invert') card.appendChild(paramEditor(op, zl, (redraw) => { if (redraw) drawOps(); preview(); }));
      opsBox.appendChild(card);
    });
    const srcDef = B.kind === 'cell' ? 'sphereToCell' : 'boxToFace';
    opsBox.appendChild(h('div.btn-row',
      btn('+ Ekle', () => { B.ops.push({ action: 'add', source: srcDef, params: defaultParams(srcDef) }); drawOps(); preview(); }, { small: true }),
      btn('− Çıkar', () => { B.ops.push({ action: 'subtract', source: srcDef, params: defaultParams(srcDef) }); drawOps(); preview(); }, { small: true }),
      btn('∩ Kesişim', () => { B.ops.push({ action: 'subset', source: srcDef, params: defaultParams(srcDef) }); drawOps(); preview(); }, { small: true }),
      btn('Ters çevir', () => { B.ops.push({ action: 'invert' }); drawOps(); preview(); }, { small: true })));
  };

  const drawTargets = () => {
    clear(tgBox);
    const T = B.targets;
    const flds = solvedFields(S.summary.fields0 || []).map((x) => x.name);
    if (B.kind === 'cell') {
      tgBox.append(
        row('cellSet', h('span.muted', `her zaman: constant/polyMesh/sets/${B.name}`)),
        row('cellZone oluştur', toggle(T.zone, (v) => { T.zone = v; }), 'MRF, gözeneklilik, fvOptions ve splitMeshRegions için.'),
        row('Sınırından faceZone', toggle(T.faceZone, (v) => { T.faceZone = v; drawTargets(); }), 'Seçimin dış yüzlerinden yönlendirilmiş faceZone (iç arayüz, baffle, akı ölçümü).'),
        T.faceZone ? row('…ve baffle (iç duvar) yap', toggle(!!T.baffles, (v) => { T.baffles = v ? { type: 'wall' } : null; }), 'createBaffles ile faceZone iki taraflı duvara dönüşür (ince levha/perde).') : null,
        h('div.form-heading', 'Alan değeri ata (setFields)'),
        h('div.stack', T.setFields.map((fv, k) => h('div.hstack',
          select(flds, fv.field, (v) => { fv.field = v; }, { placeholder: 'alan' }),
          input(fv.value, (v) => { fv.value = v; }, { placeholder: 'değer: 1 ya da (1 0 0)' }),
          iconBtn('x', 'Kaldır', () => { T.setFields.splice(k, 1); drawTargets(); })))),
        h('div.btn-row', btn('+ alan değeri', () => { T.setFields.push({ field: flds.find((f) => f.startsWith('alpha')) || flds[0] || 'U', value: '' }); drawTargets(); }, { small: true, ghost: true })),
        h('div.form-heading', 'Mesh değiştiren işlemler'),
        row('Seçimi incelt (refineMesh)', h('span.hstack.grow', toggle(!!T.refine, (v) => { T.refine = v ? { times: 1 } : null; drawTargets(); }),
          T.refine ? input(String(T.refine.times), (v) => { T.refine.times = Math.max(1, Math.min(4, parseInt(v, 10) || 1)); }, { cls: 'num', placeholder: 'kez' }) : null),
        'Seçilen hücreler her yönde ikiye bölünür (2B mesh\'te yalnızca düzlem içi). Her kez hücre sayısı ≈ ×8 (2B: ×4).'),
        row('Yalnızca seçimi tut (subsetMesh)', h('span.hstack.grow', toggle(!!T.subset, (v) => { T.subset = v ? { patch: 'oldInternalFaces' } : null; drawTargets(); }),
          T.subset ? input(T.subset.patch, (v) => { T.subset.patch = v.trim() || 'oldInternalFaces'; }, { placeholder: 'açığa çıkan yüzlerin yaması' }) : null),
        'Seçim dışındaki hücreler silinir; açıkta kalan yüzler verilen yamaya atanır.'));
    } else {
      tgBox.append(
        row('faceSet', h('span.muted', `her zaman: constant/polyMesh/sets/${B.name}`)),
        row('faceZone oluştur', toggle(T.faceZone, (v) => { T.faceZone = v; drawTargets(); })),
        T.faceZone ? row('…ve baffle yap', toggle(!!T.baffles, (v) => { T.baffles = v ? { type: 'wall' } : null; }), 'Yalnızca iç yüzler için (internalFacesOnly).') : null,
        row('Sınır yüzlerinden yeni yama (createPatch)', h('span.hstack.grow', toggle(!!T.patch, (v) => { T.patch = v ? { name: B.name, type: 'wall' } : null; drawTargets(); }),
          T.patch ? input(T.patch.name, (v) => { T.patch.name = v.trim(); }, { placeholder: 'yama adı' }) : null,
          T.patch ? select(['wall', 'patch', 'symmetryPlane', 'symmetry', 'empty'], T.patch.type, (v) => { T.patch.type = v; }) : null),
        'Seçilen sınır yüzleri mevcut yamalarından alınıp yeni yamaya taşınır (yama bölme). Ardından Sınır Koşulları panelinde koşul atayın.'));
    }
  };

  const kindSel = select([['cell', 'Hücre seçimi (cellSet / cellZone)'], ['face', 'Yüz seçimi (faceSet / faceZone / yama)']], B.kind, (v) => {
    builder = newBuilder(v);
    clearPreview();
    navigate('zones');
  });
  const nameIn = input(B.name, (v) => { B.name = v.trim().replace(/[^\w.-]+/g, '_') || B.name; nameIn.value = B.name; drawTargets(); });
  root.append(
    section('Seçim', {},
      h('div.form', row('Tür', kindSel), row('Ad', nameIn),
        row('Canlı önizleme', toggle(B.live, (v) => { B.live = v; if (v) preview(); }))),
      h('div.faint', 'İşlemler sırayla uygulanır (topoSet ile aynı mantık). Önizleme hücre merkezlerine göre OpenFOAM ile birebir aynı seçimi verir.'),
      opsBox, info),
    section('Seçimle ne yapılsın?', {}, tgBox,
      h('div.btn-row.end',
        btn('Yalnızca topoSetDict yaz', async () => {
          await api.post('dict/write', { case: S.case, path: 'system/topoSetDict', object: 'topoSetDict', content: { actions: toActions(B) } });
          invalidateDicts('system/topoSetDict');
          toast('system/topoSetDict yazıldı (önceki sürüm geçmişte)', 'ok');
        }, { small: true, ghost: true, title: 'Seçimi system/topoSetDict olarak kaydeder; çalıştırmaz' }),
        btn('Uygula', async () => {
          const r = await api.post('select/apply', { case: S.case, kind: B.kind, ops: B.ops.map(cleanOp), name: B.name, targets: B.targets });
          const res = await trackJob(r.job);
          if (res.status === 'done') {
            await refreshMesh().catch(() => {});
            await refreshSummary().catch(() => {});
            loadBoundary({}).catch(() => {});
            clearPreview();
            toast(`'${B.name}' oluşturuldu`, 'ok');
            tab = 'zones';
            navigate('zones');
          } else toast('Uygulanamadı — konsol/teşhis panelinde ayrıntı', 'error', 7000);
        }, { primary: true, small: true, icon: 'play' }))));
  drawOps();
  drawTargets();
  preview();
  return () => { seq++; };
}

function cleanOp(op) {
  if (op.action === 'invert') return { action: 'invert' };
  const params = {};
  for (const [k, v] of Object.entries(op.params || {})) if (v !== '' && v !== null && v !== undefined) params[k] = v;
  return { action: op.action, source: op.source, params };
}

function toActions(B) {
  const typ = B.kind === 'cell' ? 'cellSet' : 'faceSet';
  const acts = B.ops.map((op, i) => {
    const a = { name: B.name, type: typ, action: i === 0 ? 'new' : op.action };
    if (op.action === 'invert') return a;
    a.source = op.source;
    for (const [k, v] of Object.entries(op.params || {})) {
      if (v === '' || v == null || (k === 'innerRadius' && !+v)) continue;
      if (k === 'surfaceName') { a.surfaceType = 'triSurfaceMesh'; }
      a[k] = v;
    }
    return a;
  });
  if (B.kind === 'cell' && B.targets.zone) acts.push({ name: B.name, type: 'cellZoneSet', action: 'new', source: 'setToCellZone', set: B.name });
  return acts;
}

// ---------------------------------------------------------------------------
// tab: mesh operations
// ---------------------------------------------------------------------------
async function opsTab(root) {
  const patches = S.mesh.patches.filter((p) => p.type !== 'processor');
  const pn = patches.map((p) => p.name);
  // transform
  const tr = { translate: '(0 0 0)', axis: '(0 0 1)', angle: '0', scale: '1', recentre: false, fields: true };
  root.appendChild(section('Taşı / döndür / ölçekle (transformPoints)', {},
    h('div.form',
      row('Ölçek', input(tr.scale, (v) => { tr.scale = v.trim() || '1'; }, { placeholder: '0.001 ya da (1 1 2)' }), 'Tek sayı (eşit) ya da vektör. mm → m için 0.001.'),
      row('Öteleme', vecInput(tr.translate, (v) => { tr.translate = v; }), null, { unit: 'm' }),
      row('Döndürme ekseni', vecInput(tr.axis, (v) => { tr.axis = v; })),
      row('Döndürme açısı', input(tr.angle, (v) => { tr.angle = v; }, { cls: 'num' }), null, { unit: '°' }),
      row('Önce merkeze al (-recentre)', toggle(tr.recentre, (v) => { tr.recentre = v; })),
      row('Vektör alanlarını da döndür', toggle(tr.fields, (v) => { tr.fields = v; }), '-rotateFields: U gibi alanlar mesh ile birlikte döner.')),
    h('div.faint', 'Sıra: merkeze alma → öteleme → döndürme → ölçek (OpenFOAM transformPoints sırası).'),
    h('div.btn-row.end', btn('Uygula', async () => {
      const args = [];
      if (tr.recentre) args.push('-recentre');
      if (!parseVec(tr.translate).every((x) => +x === 0)) args.push('-translate', tr.translate);
      if (+tr.angle) { args.push('-rotate-angle', `(${tr.axis} ${tr.angle})`); if (tr.fields) args.push('-rotateFields'); }
      if (tr.scale && tr.scale !== '1') args.push('-scale', tr.scale);
      if (!args.length) { toast('Değişiklik yok', 'warn'); return; }
      await runJob([{ app: 'transformPoints', args }], 'transformPoints');
    }, { primary: true, small: true }))));
  // mirror
  const mr = { point: vstr(meshCentre()), normal: '(1 0 0)' };
  root.appendChild(section('Aynala (mirrorMesh)', { open: false },
    h('div.form', row('Düzlem noktası', vecInput(mr.point, (v) => { mr.point = v; })), row('Düzlem normali', vecInput(mr.normal, (v) => { mr.normal = v; }))),
    h('div.faint', 'Mesh düzleme göre aynalanır ve orijinalle birleştirilir (simetrik yarım modelden tam model). Düzlemdeki yama yüzleri birleşir.'),
    h('div.btn-row.end', btn('Aynala', async () => {
      await api.post('dict/write', { case: S.case, path: 'system/mirrorMeshDict', object: 'mirrorMeshDict',
        content: { planeType: 'pointAndNormal', pointAndNormalDict: { point: mr.point, normal: mr.normal }, planeTolerance: '1e-06' } });
      await runJob([{ app: 'mirrorMesh', args: ['-overwrite'] }, { app: 'checkMesh', allowFail: true }], 'mirrorMesh');
    }, { small: true, primary: true }))));
  // patches: merge / rename
  const cp = { name: 'newPatch', type: 'patch', src: [] };
  const srcBox = h('div.btn-row');
  for (const p of pn) {
    const b = h('button.btn.sm', { type: 'button' }, p);
    b.addEventListener('click', () => { const i = cp.src.indexOf(p); if (i < 0) cp.src.push(p); else cp.src.splice(i, 1); b.classList.toggle('primary', i < 0); });
    srcBox.appendChild(b);
  }
  root.appendChild(section('Yamaları birleştir (createPatch)', { open: false },
    h('div.form', row('Yeni yama adı', input(cp.name, (v) => { cp.name = v.trim(); })),
      row('Tip', select(['patch', 'wall', 'symmetryPlane', 'symmetry', 'empty', 'wedge'], cp.type, (v) => { cp.type = v; })),
      row('Kaynak yamalar', srcBox)),
    h('div.btn-row.end', btn('Birleştir', async () => {
      if (!cp.src.length) { toast('Kaynak yama seçin', 'warn'); return; }
      await api.post('dict/write', { case: S.case, path: 'system/createPatchDict.myfoam', object: 'createPatchDict',
        content: { pointSync: 'false', patches: [{ name: cp.name, patchInfo: { type: cp.type }, constructFrom: 'patches', patches: `(${cp.src.join(' ')})` }] } });
      await runJob([{ app: 'createPatch', args: ['-dict', 'system/createPatchDict.myfoam', '-overwrite'] }], 'createPatch');
    }, { small: true, primary: true }))));
  const rn = { from: pn[0], to: '' };
  root.appendChild(section('Yamayı yeniden adlandır', { open: false },
    h('div.form', row('Yama', select(pn, rn.from, (v) => { rn.from = v; })), row('Yeni ad', input('', (v) => { rn.to = v.trim(); }))),
    h('div.faint', 'constant/polyMesh/boundary ve 0 klasöründeki tüm alan dosyalarında yama adı değiştirilir.'),
    h('div.btn-row.end', btn('Adlandır', async () => {
      if (!rn.to) return;
      const r = await api.post('action', { case: S.case, action: 'renamePatch', params: { from: rn.from, to: rn.to } });
      toast(r.message, 'ok');
      invalidateDicts();
      await refreshMesh();
      loadBoundary({}).catch(() => {});
      navigate('zones');
    }, { small: true, primary: true }))));
  // autoPatch
  const ap = { angle: '60' };
  root.appendChild(section('Yamayı kenarlardan böl (autoPatch)', { open: false },
    h('div.form', row('Özellik açısı', input(ap.angle, (v) => { ap.angle = v; }, { cls: 'num' }), null, { unit: '°' })),
    h('div.faint', 'Tek parça içe aktarılmış sınırları keskin kenarlardan ayrı yamalara böler (auto0, auto1, ...). Bölge bazlı kontrol için "Seçim oluştur → Yüz seçimi → yeni yama" kullanın.'),
    h('div.btn-row.end', btn('autoPatch -overwrite', () => runJob([{ app: 'autoPatch', args: [ap.angle, '-overwrite'] }], 'autoPatch'), { small: true, primary: true }))));
  // stitch / merge (other case)
  const mg = { other: '' };
  root.appendChild(section('Başka bir mesh ile birleştir (mergeMeshes)', { open: false },
    h('div.form', row('Diğer vaka yolu', input(mg.other, (v) => { mg.other = v.trim(); }, { placeholder: '/home/.../digerVaka' }))),
    h('div.faint', 'Diğer vakanın mesh\'i bu vakaya eklenir (yamalar ayrı kalır). Ortak yüzleri birleştirmek için ardından stitchMesh gerekir.'),
    h('div.btn-row.end', btn('mergeMeshes', () => {
      if (!mg.other) { toast('Vaka yolu girin', 'warn'); return; }
      runJob([{ app: 'mergeMeshes', args: ['.', mg.other, '-overwrite'] }, { app: 'checkMesh', allowFail: true }], 'mergeMeshes');
    }, { small: true, primary: true }))));
  root.appendChild(section('Optimizasyon', { open: false }, h('div.btn-row',
    btn('renumberMesh -overwrite', () => runJob([{ app: 'renumberMesh', args: ['-overwrite'] }], 'renumberMesh'), { small: true, title: 'Bant genişliğini azaltır, lineer çözücüleri hızlandırır' }),
    btn('checkMesh -allGeometry -allTopology', () => runJob([{ app: 'checkMesh', args: ['-allGeometry', '-allTopology', '-writeSets', 'vtk'], allowFail: true }], 'checkMesh', { refresh: false }), { small: true }))));
  return () => {};
}

// ---------------------------------------------------------------------------
// tab: zone physics (MRF, porosity, sources)
// ---------------------------------------------------------------------------
async function physicsTab(root) {
  const zl = await api.get('zones', { case: S.case });
  const zones = zl.cellZones.map((z) => z.name);
  const mrfF = 'constant/MRFProperties';
  // CAD bölge gövdelerinden üretilen girdiler (sunucudaki cadzones kaydı): bir sonraki gönderimde CAD'deki değerle yazılır
  const cg = ((S.summary.cadzones || {}).generated) || {};
  const cadGen = { mrf: cg.mrf || [], fvoptions: cg.fvoptions || [], fvfile: cg.fvfile || null };
  const fvF = S.summary.dicts && S.summary.dicts['system/fvOptions'] ? 'system/fvOptions' : 'constant/fvOptions';
  const mrf = await loadDict(mrfF, true).catch(() => ({ exists: false }));
  const fvo = await loadDict(fvF, true).catch(() => ({ exists: false }));
  if (!zones.length) root.appendChild(h('div.warn-box', 'Mesh\'te cellZone yok. Önce "Seçim oluştur" ile bir bölge tanımlayın (ör. rotoru saran silindir) ya da snappy refinementSurfaces → cellZone kullanın.'));
  const pend = pendingPhys;
  pendingPhys = null;

  // --- MRF
  const msec = section('Dönen referans çerçevesi (MRF)', { open: true, badge: h('span.badge', String(mrf.exists ? Object.keys(mrf.data || {}).filter((k) => typeof mrf.data[k] === 'object').length : 0)) });
  msec.body.appendChild(h('div.faint', 'constant/MRFProperties — simpleFoam/pimpleFoam/rhoSimpleFoam vb. okur. Bölgedeki hücreler eksen etrafında döner gibi çözülür (pervane, karıştırıcı, fan).'));
  if (mrf.exists) {
    for (const [k, v] of Object.entries(mrf.data || {})) {
      if (!v || typeof v !== 'object' || Array.isArray(v)) continue;
      msec.body.appendChild(h('div.card', h('div.card-head', icon('refresh', 14), h('span.card-title.mono', k),
        cadGen.mrf.includes(k) ? h('span.badge.cad-src', { title: CAD_NOTE }, 'CAD\'den') : null,
        iconBtn('trash', 'Kaldır', async () => { await setDict(mrfF, [k], null); navigate('zones', 'physics'); })),
      cadGen.mrf.includes(k) ? h('div.faint', CAD_NOTE) : null,
      bindFields(mrfF, mrf.data, [
        { k: 'cellZone', label: 'cellZone', type: 'sel', opts: zones },
        { k: 'active', label: 'Etkin', type: 'bool', def: 'yes' },
        { k: 'origin', label: 'Eksen noktası', type: 'vec' },
        { k: 'axis', label: 'Eksen yönü', type: 'vec' },
        { k: 'omega', label: 'ω', type: 'num', unit: 'rad/s', help: 'rpm × 2π / 60. Yön sağ el kuralına göre eksen etrafında.' },
        { k: 'nonRotatingPatches', label: 'Dönmeyen yamalar', type: 'text', help: 'Bölge içinde duran yamalar, ör. (shaft stator)' },
      ], { base: [k] }), rpmHint(mrf.data[k])));
    }
  }
  const mst = { zone: (pend && pend.kind === 'MRF' && pend.zone) || zones[0], rpm: '1000', origin: '(0 0 0)', axis: '(0 0 1)' };
  const originIn = vecInput(mst.origin, (v) => { mst.origin = v; });
  if (zones.length) {
    msec.body.appendChild(h('div.form-heading', 'Yeni MRF bölgesi'));
    msec.body.appendChild(h('div.form',
      row('cellZone', select(zones, mst.zone, (v) => { mst.zone = v; })),
      row('Devir', input(mst.rpm, (v) => { mst.rpm = v; }, { cls: 'num' }), null, { unit: 'rpm' }),
      row('Eksen noktası', h('span.hstack.grow', originIn, btn('bölge merkezi', async () => {
        const m = await showZone('cellZones', mst.zone);
        if (m.bounds) { mst.origin = vstr(m.bounds[0].map((x, i) => (x + m.bounds[1][i]) / 2)); originIn.setValue(mst.origin); toast(`Eksen noktası = ${mst.origin}`, 'ok'); }
      }, { small: true, ghost: true }))),
      row('Eksen yönü', vecInput(mst.axis, (v) => { mst.axis = v; }))));
    msec.body.appendChild(h('div.btn-row.end', btn('MRF ekle', async () => {
      const name = `MRF_${mst.zone}`;
      const omega = (+mst.rpm || 0) * 2 * Math.PI / 60;
      await dictOps(mrfF, [{ op: 'set', path: [name], value: { cellZone: mst.zone, active: 'yes', nonRotatingPatches: '()', origin: mst.origin, axis: mst.axis, omega: fmt(omega, 6) } }],
        { create: { object: 'MRFProperties', location: 'constant' } });
      toast(`${name}: ω = ${fmt(omega, 4)} rad/s`, 'ok');
      navigate('zones', 'physics');
    }, { primary: true, small: true })));
  }
  root.appendChild(msec);

  // --- fvOptions
  const fsec = section(`Kaynak terimleri (${fvF})`, { open: true });
  fsec.body.appendChild(h('div.faint', 'Gözenekli bölge (Darcy-Forchheimer), ısı kaynağı, momentum kaynağı / ortalama hız sürücüsü.'));
  if (fvo.exists) {
    for (const [k, v] of Object.entries(fvo.data || {})) {
      if (!v || typeof v !== 'object' || Array.isArray(v)) continue;
      const type = unq(v.type || '');
      const fromCad = cadGen.fvfile === fvF && cadGen.fvoptions.includes(k);
      const card = h('div.card', h('div.card-head', icon(type.includes('Porosity') ? 'filter' : type.includes('mean') ? 'wind' : 'sun', 14),
        h('span.card-title.mono', k), h('span.badge', type),
        fromCad ? h('span.badge.cad-src', { title: CAD_NOTE }, 'CAD\'den') : null,
        iconBtn('trash', 'Kaldır', async () => { await setDict(fvF, [k], null); navigate('zones', 'physics'); })));
      if (fromCad) card.appendChild(h('div.faint', CAD_NOTE));
      if (type === 'explicitPorositySource') {
        card.appendChild(bindFields(fvF, fvo.data, [
          { k: 'cellZone', label: 'cellZone', type: 'sel', opts: zones },
          { k: 'type', label: 'Model', type: 'sel', opts: ['DarcyForchheimer', 'fixedCoeff', 'powerLaw'] },
          { k: 'd', label: 'd (viskoz)', type: 'vec', unit: '1/m²' },
          { k: 'f', label: 'f (atalet)', type: 'vec', unit: '1/m' },
          { k: 'e1', path: ['coordinateSystem', 'e1'], label: 'Yön e1', type: 'vec' },
          { k: 'e3', path: ['coordinateSystem', 'e3'], label: 'Yön e3', type: 'vec' },
        ], { base: [k, 'explicitPorositySourceCoeffs'] }));
      } else if (/SemiImplicitSource/.test(type)) {
        card.appendChild(bindFields(fvF, fvo.data, [
          { k: 'cellZone', label: 'cellZone', type: 'sel', opts: zones },
          { k: 'volumeMode', label: 'Hacim modu', type: 'sel', opts: [['absolute', 'absolute (toplam, W / N)'], ['specific', 'specific (birim hacim başına)']] },
          { k: 'sources', label: 'sources', type: 'raw', help: 'ör. h (1000 0); — (açık kısım, örtük katsayı)' },
        ], { base: [k] }));
      } else if (type === 'meanVelocityForce') {
        card.appendChild(bindFields(fvF, fvo.data, [
          { k: 'selectionMode', label: 'Seçim', type: 'sel', opts: ['all', 'cellZone'] },
          { k: 'cellZone', label: 'cellZone', type: 'sel', opts: zones, when: (d) => getIn(d, [k, 'selectionMode']) === 'cellZone' },
          { k: 'Ubar', label: 'Hedef ortalama hız', type: 'vec', unit: 'm/s' },
        ], { base: [k] }));
      } else card.appendChild(h('div.muted', 'Bu tip için form yok — Dosyalar panelinde düzenleyin.'));
      fsec.body.appendChild(card);
    }
  }
  const create = { create: { object: 'fvOptions', location: fvF.split('/')[0] } };
  if (zones.length) {
    const ref = await api.get('flowref', { case: S.case }).catch(() => ({}));
    const po = { zone: (pend && pend.kind === 'porosity' && pend.zone) || zones[0], dp: '100', U: '1', L: '0.1', mode: 'inertial', e1: '(1 0 0)', e3: '(0 0 1)', aniso: '1000',
      rho: '1.2', nu: String(ref.nu || 1.5e-5) };
    const pout = h('div.mono.faint');
    const calcPor = () => {
      const rho = +po.rho || 1.2, nu = +po.nu || 1.5e-5;
      const dpL = (+po.dp || 0) / Math.max(+po.L || 1, 1e-12);
      const U = Math.max(+po.U || 1, 1e-12);
      // incompressible solvers use kinematic p: S = -(nu d + 0.5|U| f) U   →  Δp/(ρ L) = nu d U + 0.5 f U²
      const dk = dpL / rho;
      let d = 0, f = 0;
      if (po.mode === 'inertial') f = 2 * dk / (U * U);
      else d = dk / (nu * U);
      po.d = d; po.f = f;
      pout.textContent = `Δp/L = ${fmt(dpL, 3)} Pa/m → d = ${fmt(d, 4)} 1/m², f = ${fmt(f, 4)} 1/m (akış yönü); dik yönler ×${po.aniso}`;
    };
    calcPor();
    fsec.body.appendChild(h('div.form-heading', 'Yeni gözenekli bölge (Darcy-Forchheimer)'));
    fsec.body.appendChild(h('div.form',
      row('cellZone', select(zones, po.zone, (v) => { po.zone = v; })),
      row('Ölçülen basınç düşümü Δp', input(po.dp, (v) => { po.dp = v; calcPor(); }, { cls: 'num', live: 300 }), null, { unit: 'Pa' }),
      row('…bu hızda', input(po.U, (v) => { po.U = v; calcPor(); }, { cls: 'num', live: 300 }), null, { unit: 'm/s' }),
      row('Gözenekli kalınlık L', input(po.L, (v) => { po.L = v; calcPor(); }, { cls: 'num', live: 300 }), null, { unit: 'm' }),
      row('Akışkan ρ / ν', h('span.hstack.grow', input(po.rho, (v) => { po.rho = v; calcPor(); }, { cls: 'num', placeholder: 'ρ' }), input(po.nu, (v) => { po.nu = v; calcPor(); }, { cls: 'num', placeholder: 'ν' })), 'Hava ≈ 1.2 / 1.5e-5, su ≈ 1000 / 1e-6'),
      row('Kayıp tipi', select([['inertial', 'Atalet (Δp ∝ U², filtre/ızgara)'], ['viscous', 'Viskoz (Δp ∝ U, köpük/lifli)']], po.mode, (v) => { po.mode = v; calcPor(); })),
      row('Akış yönü e1', vecInput(po.e1, (v) => { po.e1 = v; })),
      row('e3', vecInput(po.e3, (v) => { po.e3 = v; }), 'e1 ile dik bir yön. Dik yönlerde direnç anizotropi katsayısı ile büyütülür.'),
      row('Dik yön direnç katı', input(po.aniso, (v) => { po.aniso = v; calcPor(); }, { cls: 'num' }))));
    fsec.body.appendChild(pout);
    fsec.body.appendChild(h('div.faint', 'Kaynak terimi S = −(ν·d + ½|U|·f)·U (kinematik). d ve f akışkandan bağımsız malzeme sabitleridir; ölçülen Δp onları belirler.'));
    fsec.body.appendChild(h('div.btn-row.end', btn('Gözenekli bölge ekle', async () => {
      calcPor();
      const a = +po.aniso || 1;
      const vec = (x) => `(${fmt(x, 5)} ${fmt(x * a, 5)} ${fmt(x * a, 5)})`;
      const name = `porosity_${po.zone}`;
      await dictOps(fvF, [{ op: 'set', path: [name], value: { type: 'explicitPorositySource', explicitPorositySourceCoeffs: {
        selectionMode: 'cellZone', cellZone: po.zone, type: 'DarcyForchheimer', d: vec(po.d), f: vec(po.f),
        coordinateSystem: { origin: '(0 0 0)', e1: po.e1, e3: po.e3 } } } }], create);
      toast(`${name} eklendi`, 'ok');
      navigate('zones', 'physics');
    }, { primary: true, small: true })));

    const hs = { zone: (pend && pend.kind === 'heat' && pend.zone) || zones[0], field: caseEnergyField(), Q: '1000', mode: 'absolute' };
    fsec.body.appendChild(h('div.form-heading', 'Yeni ısı / skaler kaynağı'));
    fsec.body.appendChild(h('div.form',
      row('cellZone', select(zones, hs.zone, (v) => { hs.zone = v; })),
      row('Alan', input(hs.field, (v) => { hs.field = v.trim(); }), 'Sıkıştırılabilir/ısı çözücülerinde h (veya e); sıkıştırılamaz skaler taşınımda T.'),
      row('Kaynak', input(hs.Q, (v) => { hs.Q = v; }, { cls: 'num' }), null, { unit: hs.mode === 'absolute' ? 'W (toplam)' : 'W/m³' }),
      row('Mod', select([['absolute', 'Toplam (absolute)'], ['specific', 'Birim hacim (specific)']], hs.mode, (v) => { hs.mode = v; }))));
    fsec.body.appendChild(h('div.btn-row.end', btn('Kaynak ekle', async () => {
      const name = `heat_${hs.zone}`;
      await dictOps(fvF, [{ op: 'set', path: [name], value: { type: 'scalarSemiImplicitSource', active: 'true', selectionMode: 'cellZone', cellZone: hs.zone,
        volumeMode: hs.mode, sources: { [hs.field]: `(${hs.Q} 0)` } } }], create);
      toast(`${name} eklendi`, 'ok');
      navigate('zones', 'physics');
    }, { primary: true, small: true })));
  }
  const mv = { Ubar: '(1 0 0)' };
  fsec.body.appendChild(h('div.form-heading', 'Ortalama hız sürücüsü (periyodik kanal)'));
  fsec.body.appendChild(h('div.form', row('Hedef ortalama hız', vecInput(mv.Ubar, (v) => { mv.Ubar = v; }), 'cyclic sınırlı kanal/boru akışında basınç gradyanını ayarlayarak ortalama hızı korur.', { unit: 'm/s' })));
  fsec.body.appendChild(h('div.btn-row.end', btn('meanVelocityForce ekle', async () => {
    await dictOps(fvF, [{ op: 'set', path: ['momentumSource'], value: { type: 'meanVelocityForce', selectionMode: 'all', fields: '(U)', Ubar: mv.Ubar } }], create);
    navigate('zones', 'physics');
  }, { small: true })));
  root.appendChild(fsec);
  return () => {};
}

function rpmHint(d) {
  const w = +(d && d.omega);
  return isFinite(w) && w ? h('div.faint', `≈ ${fmt(w * 60 / (2 * Math.PI), 4)} rpm`) : null;
}

function caseEnergyField() {
  const f = (S.summary.fields0 || []).map((x) => x.name);
  const fam = (S.catalog.SOLVERS[S.summary.application] || {}).family;
  if (fam === 'comp' || fam === 'buoy') return 'h';
  return f.includes('T') ? 'T' : 'h';
}

void marker; void addLine; void unq;
