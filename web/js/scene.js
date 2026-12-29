// myFoam — scene controller: binds the Viewer3D to case data
import { Viewer3D } from './viewer3d.js';
import { api } from './api.js';
import { S, emit, on } from './store.js';
import { h, icon, iconBtn, menu, toast, fmt, select, clear } from './ui.js';

const TYPE_COLORS = {
  wall: [0.68, 0.66, 0.62], patch: [0.52, 0.58, 0.62], inlet: [0.12, 0.44, 0.52], outlet: [0.76, 0.36, 0.24],
  symmetryPlane: [0.42, 0.64, 0.48], symmetry: [0.42, 0.64, 0.48], empty: [0.76, 0.74, 0.70], wedge: [0.68, 0.64, 0.56],
  cyclic: [0.78, 0.64, 0.30], cyclicAMI: [0.78, 0.64, 0.30], geometry: [0.76, 0.54, 0.30], set: [0.78, 0.20, 0.16],
};
const GEO_COLORS = [[0.76, 0.52, 0.28], [0.24, 0.54, 0.52], [0.72, 0.40, 0.32], [0.34, 0.52, 0.62], [0.74, 0.64, 0.32], [0.44, 0.62, 0.40]];

export const scene = {
  v: null,
  host: null,
  state: { field: null, comp: 'mag', time: 'latest', smooth: true, rep: 'auto', colormap: 'turbo', range: null, edges: true },
  patchInfo: new Map(),
  pickMode: null,     // null | 'probe' | 'location' | 'point'
  pickCb: null,
  meta: {},
  _boundaryKey: '',
  _loading: 0,
};

export function initScene(host) {
  scene.host = host;
  const vp = h('div.vp');
  host.appendChild(vp);
  scene.v = new Viewer3D(vp, { autoFit: true });
  scene.v.setColormap(scene.state.colormap);
  scene.v.showAxes(true);
  scene.v.setLegend({ visible: false });
  host.appendChild(buildToolbar());
  host.appendChild(buildTree());
  scene.loadingEl = h('div.vp-loading', h('span.spinner'), h('span', 'yükleniyor…'));
  host.appendChild(scene.loadingEl);
  scene.infoEl = h('div.vp-info');
  host.appendChild(scene.infoEl);
  scene.v.on('pick', onPick);
  on('case', () => { scene.v.clear(); scene.v.clearMarkers(); scene.patchInfo.clear(); scene._boundaryKey = ''; refreshTree(); });
  return scene;
}

function loading(d) {
  scene._loading = Math.max(0, scene._loading + d);
  scene.loadingEl.classList.toggle('show', scene._loading > 0);
}

async function withLoading(p) {
  loading(1);
  try { return await p; } finally { loading(-1); }
}

function patchColor(name, type) {
  const n = name.toLowerCase();
  if (type === 'patch') {
    if (n.includes('inlet') || n.includes('inflow')) return TYPE_COLORS.inlet;
    if (n.includes('outlet') || n.includes('outflow')) return TYPE_COLORS.outlet;
  }
  return TYPE_COLORS[type] || TYPE_COLORS.patch;
}

// ---------------------------------------------------------------------------
// loaders
// ---------------------------------------------------------------------------

/** Load boundary patches (optionally coloured by a field).
 * opts.region: one region of a multi-region (CHT) case ('' = global mesh, the default);
 * opts.regions: several regions shown together (ids "patch:<region>/<patch>", one colour scale). Neither is kept in
 * scene.state, so a panel that does not ask for a region always gets the global mesh. */
export async function loadBoundary(opts = {}) {
  if (!S.case) return;
  const { region = '', regions: many, ...rest } = opts;
  const st = Object.assign(scene.state, rest);
  if (many && many.length) return loadBoundaryRegions(st, many);
  const params = { case: S.case, time: st.field ? st.time : (rest.time || 'latest'), field: st.field || '', comp: st.comp,
    smooth: st.smooth ? 1 : 0, edges: 1, region };
  let pkg;
  try {
    pkg = await withLoading(api.get('viz/boundary', params));
  } catch (e) {
    if (e.status === 404 || /Mesh bulunamad/.test(e.message)) { scene.v.clear('patches'); refreshTree(); return null; }
    throw e;
  }
  const hadPatches = scene.v.ids('patches').length > 0;
  const keep = new Map();
  for (const id of scene.v.ids('patches')) keep.set(id, scene.v.get(id));
  scene.v.clear('patches');
  scene.meta.boundary = pkg.meta;
  for (const o of pkg.objects) {
    const prev = keep.get(o.id);
    const type = o.patchType;
    scene.patchInfo.set(o.name, { type, nFaces: o.nFaces });
    const visible = prev ? prev.visible : !(type === 'empty' && !st.field && false);
    scene.v.addMesh(o.id, {
      positions: o.positions, indices: o.indices, edges: o.edges,
      pointScalars: o.pointScalars, cellScalars: o.cellScalars,
      color: patchColor(o.name, type), opacity: prev ? prev.opacity : 1, visible,
      name: o.name, group: 'patches', representation: st.rep === 'auto' ? (st.field ? 'surface' : 'surfaceEdges') : st.rep,
      colorBy: st.field ? 'auto' : 'solid',
    });
  }
  if (st.field) {
    const title = st.field + (pkg.meta.class && pkg.meta.class.includes('Vector') ? (st.comp === 'mag' ? ' |mag|' : ' ' + st.comp) : '');
    scene.v.setLegend({ title: `${title}  (t=${pkg.meta.time})`, visible: true });
    applyRange();
  } else {
    scene.v.setLegend({ visible: hasScalars() });
  }
  if (!hadPatches) scene.v.fitView();
  refreshTree();
  emit('scene-boundary', pkg.meta);
  return pkg.meta;
}

/** Several regions at once (CHT results: solid and fluid temperatures on one scale). A region without the field is
 * drawn uncoloured. */
async function loadBoundaryRegions(st, regions) {
  const keep = new Map();
  for (const id of scene.v.ids('patches')) keep.set(id, scene.v.get(id));
  const hadPatches = keep.size > 0;
  const pkgs = await withLoading(Promise.all(regions.map(async (r) => {
    const params = { case: S.case, time: st.field ? st.time : 'latest', field: st.field || '', comp: st.comp, smooth: st.smooth ? 1 : 0, edges: 1, region: r };
    try { return [r, await api.get('viz/boundary', params)]; } catch {
      try { return [r, await api.get('viz/boundary', { ...params, field: '' })]; } catch { return [r, null]; }
    }
  })));
  scene.v.clear('patches');
  let meta = null;
  let lo = Infinity;
  let hi = -Infinity;
  for (const [r, pkg] of pkgs) {
    if (!pkg) continue;
    meta = meta || { ...pkg.meta };
    if (pkg.meta && pkg.meta.range) { lo = Math.min(lo, pkg.meta.range[0]); hi = Math.max(hi, pkg.meta.range[1]); }
    for (const o of pkg.objects) {
      const id = `patch:${r}/${o.name}`;
      const prev = keep.get(id);
      scene.patchInfo.set(`${r}/${o.name}`, { type: o.patchType, nFaces: o.nFaces });
      const colored = Boolean(st.field && (o.pointScalars || o.cellScalars));
      scene.v.addMesh(id, {
        positions: o.positions, indices: o.indices, edges: o.edges, pointScalars: o.pointScalars, cellScalars: o.cellScalars,
        color: patchColor(o.name, o.patchType), opacity: prev ? prev.opacity : 1, visible: prev ? prev.visible : true,
        name: `${r} · ${o.name}`, group: 'patches', representation: st.rep === 'auto' ? (st.field ? 'surface' : 'surfaceEdges') : st.rep,
        colorBy: colored ? 'auto' : 'solid',
      });
    }
  }
  if (!meta) { refreshTree(); return null; }
  if (isFinite(lo) && isFinite(hi)) meta.range = [lo, hi];
  if (st.field) {
    const title = st.field + (meta.class && meta.class.includes('Vector') ? (st.comp === 'mag' ? ' |mag|' : ' ' + st.comp) : '');
    scene.v.setLegend({ title: `${title}  (t=${meta.time})`, visible: true });
    applyRange();   // automatic range = all visible objects, i.e. one scale for every region
  } else {
    scene.v.setLegend({ visible: hasScalars() });
  }
  if (!hadPatches) scene.v.fitView();
  refreshTree();
  emit('scene-boundary', meta);
  return meta;
}

function hasScalars() {
  for (const id of scene.v.ids()) {
    const o = scene.v.get(id);
    if (o && o.visible && o.activeColorBy && o.activeColorBy !== 'solid') return true;
  }
  return false;
}

export function applyRange() {
  const r = scene.state.range;
  if (r && isFinite(r[0]) && isFinite(r[1]) && r[1] > r[0]) scene.v.setScalarRange(r[0], r[1]);
  else scene.v.setScalarRange(null);
}

export async function loadSurface(path, { color, show = true } = {}) {
  const pkg = await withLoading(api.get('viz/surface', { case: S.case, path }));
  const prefix = path.endsWith('.eMesh') ? `emesh:${path}` : `surf:${path}:`;
  for (const id of scene.v.ids()) if (id.startsWith(prefix)) scene.v.remove(id);
  let i = [...scene.v.ids('geometry')].length;
  for (const o of pkg.objects) {
    if (o.kind === 'lines') {
      scene.v.addLines(o.id, { positions: o.positions, indices: o.indices, color: [0.95, 0.85, 0.2], width: 2, name: o.name, group: 'features', visible: show });
    } else {
      scene.v.addMesh(o.id, { positions: o.positions, indices: o.indices, color: color || GEO_COLORS[i++ % GEO_COLORS.length], name: `${path.split(/[\\/]/).pop()} · ${o.name}`,
        group: 'geometry', visible: show, colorBy: 'solid', representation: 'surface' });
    }
  }
  refreshTree();
  return pkg.meta;
}

export function removeByPrefix(prefix) {
  for (const id of scene.v.ids()) if (id.startsWith(prefix)) scene.v.remove(id);
  refreshTree();
}

export async function loadSlice(p) {
  const st = scene.state;
  // p.regions: slice every region of a multi-region case (one plane through solid and fluid)
  const regs = p.regions && p.regions.length ? p.regions : [p.region || ''];
  const q = { case: S.case, time: st.time, field: st.field || '', comp: st.comp,
    origin: p.origin.join(','), normal: p.normal.join(','), mode: p.mode || 'slice', smooth: st.smooth ? 1 : 0 };
  const pkgs = await withLoading(Promise.all(regs.map(async (r) => {
    try { return [r, await api.get('viz/slice', { ...q, region: r })]; } catch (e) {
      if (regs.length === 1) throw e;
      try { return [r, await api.get('viz/slice', { ...q, field: '', region: r })]; } catch { return [r, null]; }
    }
  })));
  for (const id of scene.v.ids('slice')) scene.v.remove(id);
  scene.v.remove('slice');
  for (const [r, pkg] of pkgs) {
    const o = pkg && pkg.objects[0];
    if (!o) continue;
    const id = regs.length > 1 ? `slice:${r}` : 'slice';
    scene.v.addMesh(id, { positions: o.positions, indices: o.indices, edges: o.edges, pointScalars: o.pointScalars,
      cellScalars: o.cellScalars, color: [0.8, 0.82, 0.86], name: regs.length > 1 ? `${r} · ${o.name}` : o.name, group: 'slice',
      representation: p.showEdges ? 'surfaceEdges' : 'surface', colorBy: st.field && (o.pointScalars || o.cellScalars) ? 'auto' : 'solid' });
  }
  applyRange();
  refreshTree();
  return pkg.meta;
}

export async function loadGlyphs(p) {
  const st = scene.state;
  const pkg = await withLoading(api.get('viz/glyphs', { case: S.case, time: st.time, field: p.field || 'U',
    origin: p.origin ? p.origin.join(',') : '', normal: p.normal ? p.normal.join(',') : '', max: p.max || 3000, region: p.region || '' }));
  scene.v.remove('glyphs');
  const o = pkg.objects[0];
  if (p.origin && p.normal) {
    // lift glyphs slightly off the slice plane towards the camera so they are not hidden by it
    const cam = scene.v.getCamera();
    const n = p.normal;
    const nl = Math.hypot(...n) || 1;
    const side = Math.sign((cam.position[0] - p.origin[0]) * n[0] + (cam.position[1] - p.origin[1]) * n[1] + (cam.position[2] - p.origin[2]) * n[2]) || 1;
    const b = scene.v.getBounds();
    const d = b ? Math.hypot(b.max[0] - b.min[0], b.max[1] - b.min[1], b.max[2] - b.min[2]) * 0.004 : 0;
    for (let i = 0; i < o.positions.length; i += 3) {
      o.positions[i] += side * d * n[0] / nl;
      o.positions[i + 1] += side * d * n[1] / nl;
      o.positions[i + 2] += side * d * n[2] / nl;
    }
  }
  scene.v.addGlyphs('glyphs', { positions: o.positions, vectors: o.vectors, scalars: o.scalars,
    scale: (pkg.meta.scale || 1) * 1.6 * (p.scale || 1), name: 'Vektörler', group: 'glyphs',
    color: document.documentElement.dataset.theme === 'light' ? [0.08, 0.08, 0.1] : [0.06, 0.06, 0.08] });
  // on a coloured slice, solid arrows read much better than colour-mapped ones
  if (p.origin && scene.v.ids('slice').length) scene.v.setColorBy('glyphs', 'solid');
  refreshTree();
}

export async function loadVtk(path, opts = {}) {
  const pkg = await withLoading(api.get('viz/vtk', { case: S.case, path, field: opts.field || '', comp: opts.comp || '' }));
  removeByPrefix('vtk:' + path);
  removeByPrefix('vtkl:' + path);
  for (const o of pkg.objects) {
    if (o.kind === 'lines') {
      scene.v.addLines(o.id, { positions: o.positions, indices: o.indices, scalars: o.scalars, color: [0.9, 0.9, 0.95],
        width: opts.width || 2, name: opts.name || o.name, group: 'post' });
    } else {
      scene.v.addMesh(o.id, { positions: o.positions, indices: o.indices, pointScalars: o.pointScalars, cellScalars: o.cellScalars,
        color: [0.85, 0.85, 0.9], name: opts.name || o.name, group: 'post', opacity: opts.opacity || 1 });
    }
  }
  refreshTree();
  return pkg.meta;
}

export async function loadSet(name) {
  const pkg = await withLoading(api.get('viz/set', { case: S.case, name }));
  const o = pkg.objects[0];
  const id = 'set:' + name;
  scene.v.remove(id);
  if (o.kind === 'points') {
    scene.v.addPoints(id, { positions: o.positions, color: TYPE_COLORS.set, size: 8, name, group: 'sets' });
  } else {
    scene.v.addMesh(id, { positions: o.positions, indices: o.indices, edges: o.edges, color: TYPE_COLORS.set, name: `${name} (${pkg.meta.n})`,
      group: 'sets', representation: 'surfaceEdges', colorBy: 'solid' });
    scene.v.setClipping(id, false);
  }
  for (const pid of scene.v.ids('patches')) scene.v.setOpacity(pid, 0.25);
  refreshTree();
  if (pkg.meta.centre) marker('set-centre', pkg.meta.centre, name, 'var(--danger)', true);
  return pkg.meta;
}

export function marker(id, pos, label, color = 'var(--warn)', pulse = false) {
  scene.v.addMarker(id, { position: pos, label, color, pulse });
}

export function removeMarker(id) { scene.v.removeMarker(id); }

export function addBoxOutline(id, mn, mx, color = [0.98, 0.75, 0.2], group = 'helpers') {
  const p = [
    mn[0], mn[1], mn[2], mx[0], mn[1], mn[2], mx[0], mx[1], mn[2], mn[0], mx[1], mn[2],
    mn[0], mn[1], mx[2], mx[0], mn[1], mx[2], mx[0], mx[1], mx[2], mn[0], mx[1], mx[2],
  ];
  const idx = [0, 1, 1, 2, 2, 3, 3, 0, 4, 5, 5, 6, 6, 7, 7, 4, 0, 4, 1, 5, 2, 6, 3, 7];
  scene.v.addLines(id, { positions: new Float32Array(p), indices: new Uint32Array(idx), color, width: 2, name: id, group });
  refreshTree();
}

export function addLine(id, a, b, color = [0.3, 0.9, 0.5], group = 'helpers') {
  scene.v.addLines(id, { positions: new Float32Array([...a, ...b]), indices: new Uint32Array([0, 1]), color, width: 3, name: id, group });
  refreshTree();
}

export function highlightPatch(name) {
  scene.v.highlight(name ? 'patch:' + name : null);
}

export function showLocation(pos, label = 'Sorunlu bölge') {
  marker('problem', pos, label, 'var(--danger)', true);
  const b = scene.v.getBounds();
  if (b) {
    const d = Math.hypot(b.max[0] - b.min[0], b.max[1] - b.min[1], b.max[2] - b.min[2]);
    scene.v.setRotationCenter && scene.v.setRotationCenter(pos);
    void d;
  }
}

/** Ask the user to click a point in the viewport. */
export function pickPoint(mode, hint) {
  return new Promise((resolve) => {
    scene.pickMode = mode;
    scene.pickCb = resolve;
    scene.host.classList.add('picking');
    toast(hint || '3B görünümde bir noktaya tıklayın (Esc: iptal)', 'info', 3500);
    const esc = (e) => { if (e.key === 'Escape') { document.removeEventListener('keydown', esc); endPick(null); } };
    document.addEventListener('keydown', esc);
  });
}

function endPick(val) {
  scene.host.classList.remove('picking');
  const cb = scene.pickCb;
  scene.pickMode = null;
  scene.pickCb = null;
  cb && cb(val);
}

function onPick(hit) {
  if (scene.pickMode) {
    if (hit) endPick(hit);
    return;
  }
  if (!hit) { emit('scene-pick', null); return; }
  emit('scene-pick', hit);
  if (hit.id && hit.id.startsWith('patch:')) {
    const name = hit.id.slice(6);
    const val = hit.scalar !== undefined && hit.scalar !== null && isFinite(hit.scalar) ? ` = ${fmt(hit.scalar)}` : '';
    scene.infoEl.textContent = `${name}${val}  @ (${hit.point.map((x) => fmt(x, 4)).join(', ')})`;
    scene.infoEl.classList.add('show');
    clearTimeout(scene._infoT);
    scene._infoT = setTimeout(() => scene.infoEl.classList.remove('show'), 5000);
  } else if (hit) {
    const val = hit.scalar !== undefined && hit.scalar !== null && isFinite(hit.scalar) ? ` = ${fmt(hit.scalar)}` : '';
    scene.infoEl.textContent = `${hit.name || hit.id}${val}  @ (${hit.point.map((x) => fmt(x, 4)).join(', ')})`;
    scene.infoEl.classList.add('show');
  }
}

// ---------------------------------------------------------------------------
// toolbar & tree
// ---------------------------------------------------------------------------
function buildToolbar() {
  const v = () => scene.v;
  const bar = h('div.vp-toolbar');
  const views = [['+x', '+X'], ['-x', '−X'], ['+y', '+Y'], ['-y', '−Y'], ['+z', '+Z'], ['-z', '−Z'], ['iso', 'İzo']];
  bar.append(
    iconBtn('fit', 'Sığdır (F)', () => v().fitView()),
    h('div.vp-views', views.map(([d, l]) => h('button.vbtn', { type: 'button', title: `Görünüm ${l}`, onclick: () => v().setView(d) }, l))),
    iconBtn('box', 'Gösterim', (e) => menu(e.currentTarget, [
      { label: 'Yüzey', onClick: () => setRep('surface') },
      { label: 'Yüzey + kenarlar', onClick: () => setRep('surfaceEdges') },
      { label: 'Tel kafes', onClick: () => setRep('wireframe') },
      { label: 'Noktalar', onClick: () => setRep('points') },
    ])),
    iconBtn('palette', 'Renk haritası', (e) => menu(e.currentTarget, ['turbo', 'viridis', 'jet', 'blueRed', 'coolwarm', 'plasma', 'inferno', 'magma', 'grayscale']
      .flatMap((c) => [{ label: c, onClick: () => setCmap(c) }]).concat(['-', { label: 'Ters çevir', onClick: () => setCmap(scene.state.colormap.endsWith('_r') ? scene.state.colormap.slice(0, -2) : scene.state.colormap + '_r') },
      { label: 'Bantlı (12)', onClick: () => v().setBands(12) }, { label: 'Sürekli', onClick: () => v().setBands(0) }]))),
    iconBtn('scissors', 'Kırpma düzlemi', (e) => clipMenu(e.currentTarget)),
    iconBtn('camera', 'Ekran görüntüsü (PNG)', async () => {
      const blob = await v().screenshot({ scale: 2 });
      const a = h('a', { href: URL.createObjectURL(blob), download: `myFoam-${Date.now()}.png` });
      a.click();
    }),
    iconBtn('dots', 'Diğer', (e) => menu(e.currentTarget, [
      { label: 'Perspektif', onClick: () => v().setProjection('perspective') },
      { label: 'Ortografik', onClick: () => v().setProjection('orthographic') },
      '-',
      { label: 'Yukarı: Y', onClick: () => v().setUp('y') },
      { label: 'Yukarı: Z', onClick: () => v().setUp('z') },
      '-',
      { label: 'Sınır kutusu aç/kapa', onClick: () => { scene._bbox = !scene._bbox; v().showBoundingBox(scene._bbox); } },
      { label: 'Eksenler aç/kapa', onClick: () => { scene._axes = !(scene._axes ?? true); v().showAxes(scene._axes); } },
      { label: 'İşaretçileri temizle', onClick: () => v().clearMarkers() },
      { label: 'Yardımcıları temizle', onClick: () => { v().clear('helpers'); refreshTree(); } },
    ])),
  );
  return bar;
}

function setRep(rep) {
  scene.state.rep = rep;
  for (const id of scene.v.ids()) {
    const o = scene.v.get(id);
    if (o && o.kind === 'mesh' && o.group !== 'sets') {
      try { scene.v.setRepresentation(id, rep); } catch { /* not a mesh */ }
    }
  }
}

function setCmap(c) {
  scene.state.colormap = c;
  scene.v.setColormap(c);
}

function clipMenu(anchor) {
  const b = scene.v.getBounds();
  if (!b) return;
  const c = [0, 1, 2].map((i) => (b.min[i] + b.max[i]) / 2);
  menu(anchor, [
    { label: 'X normalli kırp', onClick: () => scene.v.setClipPlane({ origin: c, normal: [1, 0, 0], enabled: true }) },
    { label: 'Y normalli kırp', onClick: () => scene.v.setClipPlane({ origin: c, normal: [0, 1, 0], enabled: true }) },
    { label: 'Z normalli kırp', onClick: () => scene.v.setClipPlane({ origin: c, normal: [0, 0, 1], enabled: true }) },
    { label: 'Kırpmayı kapat', onClick: () => scene.v.setClipPlane(null) },
  ]);
}

const GROUPS = [['cad', 'CAD'], ['patches', 'Sınırlar'], ['geometry', 'Geometri'], ['features', 'Kenarlar'], ['slice', 'Kesit'], ['glyphs', 'Vektörler'],
  ['post', 'Son işlem'], ['sets', 'Kümeler'], ['helpers', 'Yardımcılar']];

function buildTree() {
  const t = h('div.vp-tree');
  const head = h('div.vp-tree-head', icon('layers', 14), h('span', 'Sahne'));
  head.addEventListener('click', () => t.classList.toggle('open'));
  scene.treeBody = h('div.vp-tree-body');
  t.append(head, scene.treeBody);
  return t;
}

let treeT = null;
export function refreshTree() {
  clearTimeout(treeT);
  treeT = setTimeout(renderTree, 30);
}

function renderTree() {
  const body = scene.treeBody;
  if (!body) return;
  clear(body);
  for (const [g, label] of GROUPS) {
    const ids = scene.v.ids(g);
    if (!ids.length) continue;
    const allVis = ids.every((id) => scene.v.get(id)?.visible);
    const gh = h('div.vp-grp', h('button.eye', { type: 'button', title: 'Grubu göster/gizle', onclick: () => {
      scene.v.setGroupVisible(g, !allVis); refreshTree();
    } }, icon(allVis ? 'eye' : 'eyeOff', 13)), h('span', `${label} (${ids.length})`),
    h('button.eye', { type: 'button', title: 'Grubu kaldır', onclick: () => { scene.v.clear(g); refreshTree(); } }, icon('x', 12)));
    body.appendChild(gh);
    for (const id of ids) {
      const o = scene.v.get(id);
      if (!o) continue;
      const rowEl = h('div.vp-item', { class: o.visible ? '' : 'off', title: id },
        h('button.eye', { type: 'button', onclick: () => { scene.v.setVisible(id, !o.visible); refreshTree(); } }, icon(o.visible ? 'eye' : 'eyeOff', 13)),
        h('span.vp-name', o.name || id));
      rowEl.addEventListener('click', (e) => {
        if (e.target.closest('.eye')) return;
        menu(rowEl, [
          { label: 'Odaklan', icon: 'fit', onClick: () => scene.v.fitView([id]) },
          { label: 'Vurgula', icon: 'target', onClick: () => scene.v.highlight(id) },
          { label: 'Opaklık %100', onClick: () => scene.v.setOpacity(id, 1) },
          { label: 'Opaklık %50', onClick: () => scene.v.setOpacity(id, 0.5) },
          { label: 'Opaklık %20', onClick: () => scene.v.setOpacity(id, 0.2) },
          { label: 'Düz renk', onClick: () => scene.v.setColorBy(id, 'solid') },
          { label: 'Alana göre renk', onClick: () => scene.v.setColorBy(id, 'auto') },
          '-',
          { label: 'Kaldır', icon: 'trash', danger: true, onClick: () => { scene.v.remove(id); refreshTree(); } },
        ]);
      });
      body.appendChild(rowEl);
    }
  }
  if (!body.children.length) body.appendChild(h('div.vp-tree-empty', 'Boş sahne'));
}
