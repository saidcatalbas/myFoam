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
};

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
  emit('mesh', S.mesh);
  return S.mesh;
}

export function invalidateDicts(prefix) {
  for (const k of [...S.dicts.keys()]) if (!prefix || k.startsWith(prefix)) S.dicts.delete(k);
}

export async function loadDict(file, force = false) {
  if (!S.case) return null;
  if (!force && S.dicts.has(file)) return S.dicts.get(file);
  const r = await dict.get(S.case, file);
  S.dicts.set(file, r);
  return r;
}

export async function dictOps(file, ops, { create, silent } = {}) {
  const r = await dict.ops(S.case, file, ops, create);
  const cur = S.dicts.get(file) || { exists: true };
  cur.data = r.data;
  cur.errors = r.errors;
  cur.exists = true;
  S.dicts.set(file, cur);
  emit('dict:' + file, r.data);
  if (!silent) saved(file);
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
  'minPyrVolume', 'minTetVolume', 'cellDeterminant', 'cellRegion', 'wallDistance', 'refinementLevel']);

export function solvedFields(list) {
  return (list || []).filter((f) => !INFO_FIELDS.has(typeof f === 'string' ? f : f.name));
}

export function solverInfo(app) {
  return (S.catalog && S.catalog.SOLVERS[app || (S.summary && S.summary.application)]) || null;
}

export function caseFamily() {
  const s = solverInfo();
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
