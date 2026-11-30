// myFoam — global state, events and cached dictionary access
import { api, dict } from './api.js';
import { toast } from './ui.js';

export const S = {
  env: null,
  catalog: null,
  case: null,          // absolute case path (WSL)
  summary: null,       // /api/case result
  mesh: null,          // /api/mesh result
  dicts: new Map(),    // file -> {data, header, errors, exists}
  jobs: [],
  jobLogs: new Map(),  // jobId -> text
  issues: { validate: [], diagnose: [] },
  panel: 'case',
  connected: false,
  viz: { time: 'latest', field: null, comp: 'mag' },
  region: '',          // active region of a multi-region (CHT) case ('' = global / single region)
  rmesh: new Map(),    // region -> /api/mesh?region= result
};

// ---------------------------------------------------------------------------
// multi-region (CHT) scope — same rules as server/cht.py region_path()
const CONST_REGION = new Set(['polyMesh', 'thermophysicalProperties', 'turbulenceProperties', 'momentumTransport', 'radiationProperties',
  'boundaryRadiationProperties', 'MRFProperties', 'porosityProperties', 'fvOptions', 'fvModels', 'fvConstraints', 'transportProperties',
  'physicalProperties', 'combustionProperties', 'chemistryProperties', 'dynamicMeshDict', 'thermophysicalTransport']);
const SYS_REGION = new Set(['fvSchemes', 'fvSolution', 'fvOptions', 'fvConstraints', 'changeDictionaryDict', 'setFieldsDict']);
const TIME_RE = /^(0\.orig|[-+]?[0-9]*\.?[0-9]+([eE][-+]?[0-9]+)?)$/;

/** Regions of the open case: [{name, kind, split, fields0, fields}] (empty for single-region cases). */
export function regions() { return (S.summary && S.summary.cht && S.summary.cht.regions) || []; }
export function isMultiRegion() { return regions().length > 0; }
export function regionInfo(name = S.region) { return regions().find((r) => r.name === name) || null; }
export function regionKind(name = S.region) { const r = regionInfo(name); return r ? r.kind : null; }
/** Request params of the active region ({} for single-region cases). */
export function R() { return S.region ? { region: S.region } : {}; }

/** Case-relative path of a per-region file ('0/T' -> '0/heater/T'); global files are returned unchanged. */
export function regionPath(rel, region = S.region) {
  if (!region || !rel) return rel;
  const parts = rel.replace(/\\/g, '/').replace(/^\/+|\/+$/g, '').split('/');
  const names = new Set([region, ...regions().map((r) => r.name)]);
  if (parts.length >= 2 && names.has(parts[1])) return rel;
  const head = parts[0];
  if (TIME_RE.test(head) && parts.length >= 2) return [head, region, ...parts.slice(1)].join('/');
  if (head === 'constant' && parts.length >= 2 && CONST_REGION.has(parts[1])) return ['constant', region, ...parts.slice(1)].join('/');
  if (head === 'system' && parts.length === 2 && SYS_REGION.has(parts[1])) return ['system', region, parts[1]].join('/');
  return rel;
}

function defaultRegion() {
  const rs = regions();
  if (!rs.length) return '';
  let saved = '';
  try { saved = localStorage.getItem('myfoam.region.' + S.case) || ''; } catch { /* storage blocked */ }
  if (rs.some((r) => r.name === saved)) return saved;
  return (rs.find((r) => r.kind === 'fluid') || rs[0]).name;
}

/** Switch the active region (re-renders region-aware panels through the 'region' event). */
export function setRegion(name) {
  const rs = regions();
  const v = rs.some((r) => r.name === name) ? name : defaultRegion();
  if (v === S.region) return;
  S.region = v;
  try { localStorage.setItem('myfoam.region.' + S.case, v); } catch { /* storage blocked */ }
  emit('region', v);
}

/** Mesh of a region (cached; the global mesh for ''). */
export async function regionMesh(name = S.region, force = false) {
  if (!name) return S.mesh && S.mesh.exists && !force ? S.mesh : refreshMesh();
  if (!force && S.rmesh.has(name)) return S.rmesh.get(name);
  let m;
  try { m = await api.get('mesh', { case: S.case, region: name }); } catch (e) { m = { exists: false, message: e.message }; }
  S.rmesh.set(name, m);
  return m;
}

const listeners = new Map();
export function on(evt, fn) {
  if (!listeners.has(evt)) listeners.set(evt, new Set());
  listeners.get(evt).add(fn);
  return () => listeners.get(evt).delete(fn);
}
export function emit(evt, data) {
  for (const fn of listeners.get(evt) || []) {
    try { fn(data); } catch (e) { console.error(evt, e); }
  }
  if (evt.includes(':')) {
    const base = evt.split(':')[0] + ':*';
    for (const fn of listeners.get(base) || []) { try { fn(evt, data); } catch (e) { console.error(base, e); } }
  }
}

/** Scope listeners to a panel lifetime: returns {on, dispose}. */
export function scope() {
  const offs = [];
  return {
    on(evt, fn) { offs.push(on(evt, fn)); },
    dispose() { offs.forEach((f) => f()); offs.length = 0; },
  };
}

// ---------------------------------------------------------------------------
export async function openCase(path) {
  S.case = path;
  S.dicts.clear();
  S.mesh = null;
  S.rmesh.clear();
  S.region = '';
  S.issues = { validate: [], diagnose: [] };
  localStorage.setItem('myfoam.case', path);
  await refreshSummary();
  // the server normalises the path (separators, ..): use its form, jobs and events carry that one
  if (S.summary && S.summary.path && S.summary.path !== S.case) {
    S.case = S.summary.path;
    localStorage.setItem('myfoam.case', S.case);
  }
  emit('case', S.case);
  refreshMesh().catch(() => {});
}

export async function refreshSummary() {
  if (!S.case) return null;
  S.summary = await api.get('case', { case: S.case });
  if (!regions().some((r) => r.name === S.region)) S.region = defaultRegion();
  emit('summary', S.summary);
  return S.summary;
}

export async function refreshMesh() {
  if (!S.case) return null;
  try {
    S.mesh = await api.get('mesh', { case: S.case });
  } catch (e) {
    S.mesh = { exists: false, message: e.message };
  }
  S.rmesh.clear();
  emit('mesh', S.mesh);
  return S.mesh;
}

export function invalidateDicts(prefix) {
  const mp = prefix && regionPath(prefix);
  for (const k of [...S.dicts.keys()]) if (!prefix || k.startsWith(prefix) || k.startsWith(mp)) S.dicts.delete(k);
}

// Dictionary access goes through regionPath(): in a multi-region case '0/T' means the active region's file.
export async function loadDict(file, force = false) {
  if (!S.case) return null;
  const f = regionPath(file);
  if (!force && S.dicts.has(f)) return S.dicts.get(f);
  const r = await dict.get(S.case, f);
  S.dicts.set(f, r);
  return r;
}

export async function dictOps(file, ops, { create, silent } = {}) {
  const f = regionPath(file);
  const r = await dict.ops(S.case, f, ops, create && f !== file ? { ...create, location: f.split('/').slice(0, -1).join('/') } : create);
  const cur = S.dicts.get(f) || { exists: true };
  cur.data = r.data;
  cur.errors = r.errors;
  cur.exists = true;
  S.dicts.set(f, cur);
  emit('dict:' + f, r.data);
  if (f !== file) emit('dict:' + file, r.data);
  if (!silent) saved(f);
  return r;
}

export function setDict(file, path, value, opts) {
  const op = (value === null || value === undefined || value === '') ? { op: 'delete', path } : { op: 'set', path, value };
  return dictOps(file, [op], opts);
}

let savedTimer = null;
function saved(file) {
  const el = document.getElementById('save-indicator');
  if (!el) return;
  el.textContent = '✓ kaydedildi: ' + file;
  el.classList.add('show');
  clearTimeout(savedTimer);
  savedTimer = setTimeout(() => el.classList.remove('show'), 1800);
}

export function getIn(obj, path, def) {
  let o = obj;
  for (const k of path) {
    if (o === null || o === undefined) return def;
    if (Array.isArray(o) && typeof k === 'string' && k.startsWith('@')) o = o.find((x) => x && x.__name__ === k.slice(1));
    else o = o[k];
  }
  return o === undefined ? def : o;
}

/** OpenFOAM regex-key lookup (quoted keys are regexes). */
export function lookup(d, name) {
  if (!d || typeof d !== 'object') return undefined;
  if (name in d) return d[name];
  let hit;
  for (const [k, v] of Object.entries(d)) {
    if (k.startsWith('"') && k.endsWith('"')) {
      try { if (new RegExp('^(?:' + k.slice(1, -1) + ')$').test(name)) hit = v; } catch { /* bad regex */ }
    }
  }
  return hit;
}

/** Fields written by meshers/utilities for information only (not solved). */
export const INFO_FIELDS = new Set(['cellLevel', 'pointLevel', 'nSurfaceLayers', 'thickness', 'thicknessFraction', 'layerThickness',
  'cellZone', 'processorID', 'cellDist', 'nonOrthoAngle', 'skewness', 'cellVolume', 'cellAspectRatio', 'faceWeight', 'cellShapes',
  'minPyrVolume', 'minTetVolume', 'cellDeterminant', 'cellRegion', 'wallDistance', 'refinementLevel', 'cellToRegion']);

export function solvedFields(list) {
  return (list || []).filter((f) => !INFO_FIELDS.has(typeof f === 'string' ? f : f.name));
}

export function solverInfo(app) {
  return (S.catalog && S.catalog.SOLVERS[app || (S.summary && S.summary.application)]) || null;
}

export function caseFamily() {
  const s = solverInfo();
  if (s && s.family === 'cht') return regionKind() === 'solid' ? 'chtSolid' : 'buoy';   // a CHT fluid region behaves like a buoyant one
  return s ? s.family : 'other';
}

/** Run steps as a job and focus the console on it. */
export async function runSteps(steps, title) {
  if (!S.case) throw new Error('Vaka açık değil');
  const j = await api.post('run', { case: S.case, steps, title });
  if (!S.jobs.some((x) => x.id === j.id)) { S.jobs = [j, ...S.jobs]; emit('job', j); }
  emit('job-started', j);
  toast(`Başlatıldı: ${j.title}`, 'info', 2500);
  return j;
}

export function waitJob(id) {
  return new Promise((resolve) => {
    const cur = S.jobs.find((j) => j.id === id);
    if (cur && !['running', 'queued'].includes(cur.status)) { resolve(cur); return; }
    const off = on('job', (j) => {
      if (j.id === id && !['running', 'queued'].includes(j.status)) { off(); resolve(j); }
    });
  });
}

/** Register a job returned by an API call (SSE may already have delivered it) and wait for it. */
export function trackJob(j) {
  if (!S.jobs.some((x) => x.id === j.id)) { S.jobs = [j, ...S.jobs]; emit('job', j); }
  return waitJob(j.id);
}

export function runningJob() {
  return S.jobs.find((j) => j.case === S.case && ['running', 'queued'].includes(j.status)) || null;
}
