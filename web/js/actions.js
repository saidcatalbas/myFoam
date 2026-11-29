// myFoam — shared actions: navigation, validation, diagnosis, fix application
import { api } from './api.js';
import { S, emit, dictOps, runSteps, refreshSummary, refreshMesh, invalidateDicts } from './store.js';
import { toast, confirmDialog } from './ui.js';
import { showLocation } from './scene.js';

export function navigate(panel, focus) {
  emit('navigate', { panel, focus });
}

export function navigateWhere(where) {
  if (!where) return;
  const focus = [];
  if (where.file && where.path && where.path.length) focus.push(`${where.file}:${where.path.join('/')}`);
  if (where.focus) focus.push(where.focus);
  if (where.patch && where.field) focus.push(`bc:${where.patch}:${where.field}`);
  if (where.file) focus.push(`${where.file}:`);
  let panel = where.panel || 'files';
  if (panel === 'files' || (!where.panel && where.file)) {
    emit('navigate', { panel: 'files', focus: { file: where.file, line: where.line } });
    return;
  }
  emit('navigate', { panel, focus: focus.length ? focus : null, where });
  if (where.location) showLocation(where.location, where.nearPatch ? `yakın: ${where.nearPatch}` : 'Sorunlu bölge');
}

export async function validateCase({ quiet = false } = {}) {
  if (!S.case) return [];
  const r = await api.post('validate', { case: S.case });
  S.issues.validate = r.issues.map((i) => ({ ...i, source: 'validate' }));
  emit('issues', S.issues);
  if (!quiet) {
    const e = r.issues.filter((i) => i.severity === 'error').length;
    const w = r.issues.filter((i) => i.severity === 'warning').length;
    toast(e ? `Ön kontrol: ${e} hata, ${w} uyarı` : (w ? `Ön kontrol: ${w} uyarı` : 'Ön kontrol temiz ✓'), e ? 'error' : (w ? 'warn' : 'ok'));
  }
  return S.issues.validate;
}

export async function diagnoseJob(job, { quiet = false } = {}) {
  const r = await api.post('diagnose', { case: job.case, job: job.id });
  S.issues.diagnose = r.issues.map((i) => ({ ...i, source: 'job', job: job.id, jobTitle: job.title }));
  emit('issues', S.issues);
  const err = r.issues.find((i) => i.severity === 'error');
  if (err && !quiet) {
    toast(`Sorun bulundu: ${err.title} — Teşhis paneline bakın`, 'error', 7000);
  }
  return S.issues.diagnose;
}

export async function diagnoseLog(path) {
  const r = await api.post('diagnose', { case: S.case, log: path });
  S.issues.diagnose = r.issues.map((i) => ({ ...i, source: 'log', log: path }));
  emit('issues', S.issues);
  return S.issues.diagnose;
}

/** Apply a fix produced by the diagnostics engine. */
export async function applyFix(fix) {
  switch (fix.kind) {
    case 'dict': {
      invalidateDicts(fix.file);
      await dictOps(fix.file, fix.ops);
      toast(`Düzeltildi: ${fix.label}`, 'ok');
      emit('files-changed', fix.file);
      break;
    }
    case 'run':
      await runSteps(fix.steps, fix.label);
      break;
    case 'navigate':
      navigate(fix.panel, fix.focus);
      return;
    case 'patchType': {
      const r = await api.post('action', { case: S.case, action: 'patchType', params: { patch: fix.patch, type: fix.type } });
      toast(r.message || 'Yama tipi değişti', 'ok');
      invalidateDicts('constant/polyMesh');
      await refreshMesh();
      emit('files-changed', 'constant/polyMesh/boundary');
      break;
    }
    case 'replaceValue': {
      const f = await api.get('file', { case: S.case, path: fix.file });
      const re = new RegExp(`\\b${fix.from.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}\\b`, 'g');
      await api.put('file', { case: S.case, path: fix.file }, f.text.replace(re, fix.to));
      invalidateDicts(fix.file);
      toast(`${fix.from} → ${fix.to}`, 'ok');
      emit('files-changed', fix.file);
      break;
    }
    case 'action': {
      if (fix.action === 'showLocation') { showLocation(fix.location); return; }
      if (fix.action === 'decompose') {
        if (!await confirmDialog(`Vaka ${fix.np} parçaya yeniden ayrıştırılsın mı? (decomposePar -force)`)) return;
      }
      const r = await api.post('action', { case: S.case, action: fix.action, params: fix });
      if (r.job && !S.jobs.some((x) => x.id === r.job.id)) { S.jobs = [r.job, ...S.jobs]; emit('job', r.job); }
      toast(r.message || `Uygulandı: ${fix.label}`, 'ok');
      invalidateDicts();
      emit('files-changed', '*');
      if (fix.action === 'autoLocation' && r.location) showLocation(r.location, 'locationInMesh');
      break;
    }
    default:
      toast('Bilinmeyen düzeltme tipi: ' + fix.kind, 'warn');
      return;
  }
  await refreshSummary().catch(() => {});
}
