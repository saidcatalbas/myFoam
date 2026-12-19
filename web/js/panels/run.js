// Çalıştır paneli: adım hattı, ön kontrol, canlı izleme
import { api } from '../api.js';
import { S, runSteps, setDict, refreshSummary, refreshMesh, scope, solverInfo, loadDict, invalidateDicts } from '../store.js';
import { h, btn, icon, iconBtn, section, toast, row, input, select, toggle, clear, confirmDialog, fmt, duration, ago, empty, modal, jobPercent } from '../ui.js';
import { Plot } from '../plot.js';
import { navigate, validateCase, diagnoseJob } from '../actions.js';
import { renderIssues } from './diagnostics.js';

const STEP_DESC = () => S.catalog.STEPS_INFO;
let opts = null;
let preflightNote = null;

function suggest() {
  const sm = S.summary;
  const has = (f) => sm.dicts && sm.dicts[f];
  const meshOk = S.mesh && S.mesh.exists;
  // multi-region (CHT): the global mesh is split into region meshes after meshing (zones → splitMeshRegions → fields)
  const cht = Boolean(sm.cht && sm.cht.regions && sm.cht.regions.length);
  const chtNeed = cht && (!meshOk || !sm.cht.regions.every((r) => r.split));
  const steps = [];
  if (!sm.times.includes('0') && sm.has0orig) steps.push({ key: 'restore0', fn: 'restore0', name: '0.orig → 0', on: true });
  const m2 = sm.mesh2d;
  const two2d = Boolean(!cht && m2 && m2.record && m2.dicts);   // 2B dilim: kenar dosyası kullanılmaz (features ())
  if (has('system/surfaceFeatureExtractDict')) steps.push({ key: 'sfe', app: 'surfaceFeatureExtract', on: !meshOk && !two2d });
  if (has('system/blockMeshDict')) steps.push({ key: 'bm', app: 'blockMesh', on: !meshOk });
  if (has('system/snappyHexMeshDict')) steps.push({ key: 'shm', app: 'snappyHexMesh', args: ['-overwrite'], on: !meshOk, meshPar: true });
  // 2D case from a CAD slice: the snappy mesh is rebuilt one cell thick from the back patch, front / back → empty
  if (has('system/snappyHexMeshDict') && two2d) {
    steps.push({ key: 'ext2d', app: 'extrudeMesh', name: 'extrudeMesh (2B: tek hücre kalınlık)', on: !meshOk });
    steps.push({ key: 'empty2d', fn: 'mesh2DEmpty', name: '2B: front / back → empty', on: !meshOk });
  }
  if (has('system/meshDict') && S.env.apps.includes('cartesianMesh')) steps.push({ key: 'cf', app: 'cartesianMesh', on: false });
  // CAD zone bodies (MRF / porous): their STLs become cellZones after the mesh; also when the mesh lacks them
  const cz = sm.cadzones;
  if (!cht && cz && cz.cellZones && has('system/topoSetDict.cadZones')) {
    const need = !meshOk || !cz.meshZones;
    steps.push({ key: 'cz', app: 'topoSet', args: ['-dict', 'system/topoSetDict.cadZones'], name: 'topoSet (CAD bölgeleri)', on: need });
    steps.push({ key: 'czCheck', fn: 'cadZonesCheck', name: 'CAD bölgeleri denetimi', on: need });
  }
  steps.push({ key: 'cm', app: 'checkMesh', on: !meshOk, allowFail: true });
  if (has('system/topoSetDict')) steps.push({ key: 'ts', app: 'topoSet', on: chtNeed });
  if (cht) {
    if (has('system/topoSetDict.cht')) steps.push({ key: 'chtRest', app: 'topoSet', args: ['-dict', 'system/topoSetDict.cht'], name: 'topoSet (zone\'suz hücreler → akışkan bölge)', on: chtNeed });
    steps.push({ key: 'split', app: 'splitMeshRegions', args: ['-cellZonesOnly', '-overwrite'], on: chtNeed });
    steps.push({ key: 'chtFields', fn: 'chtFields', name: 'bölge alanları ve arayüz koşulları', on: chtNeed });
    // splitMeshRegions hata vermeden yanlış ayırabilir (hücresiz bölge, duvar kalan arayüz): çözücüden önce denetlenir
    steps.push({ key: 'chtCheck', fn: 'chtCheck', name: 'bölge denetimi', on: chtNeed });
  }
  if (has('system/setFieldsDict')) steps.push({ key: 'sf', app: 'setFields', on: !(sm.times.length > 1) });
  const si = solverInfo();
  if (si && ['inc', 'comp'].includes(si.family) && si.steady) steps.push({ key: 'pf', app: 'potentialFoam', args: ['-writep', '-writephi'], on: false });
  if (sm.application) steps.push({ key: 'solver', app: sm.application, solver: true, on: true });
  // a copied tutorial prepares itself (mesh, regions, changeDictionary…) with Allrun.pre: offer it first and let it
  // replace the generic mesh steps
  if ((sm.scripts || []).includes('Allrun.pre')) {
    const pre = { key: 'allrunPre', script: 'Allrun.pre', name: 'Allrun.pre — tutorial hazırlık betiği (mesh, bölgeler, koşullar)', on: !meshOk || chtNeed };
    if (pre.on) for (const x of steps) if (x.key !== 'solver') x.on = false;
    steps.unshift(pre);
  }
  return steps;
}

export default async function render(root) {
  const sc = scope();
  const sm = S.summary;
  if (!opts || opts.case !== S.case) {
    opts = { case: S.case, steps: suggest(), parallel: false, np: S.env.settings.default_np || 4, validate: true, mode: 'auto', reconstruct: 'latest' };
  }
  // ---- pipeline
  const psec = section('Adımlar', { actions: [iconBtn('refresh', 'Önerileri yenile', async () => { await refreshSummary(); opts.steps = suggest(); navigate('run'); })] });
  const list = h('div.step-list');
  const drawSteps = () => {
    clear(list);
    for (const s of opts.steps) {
      const desc = STEP_DESC()[s.app] || (s.solver ? (solverInfo() ? solverInfo().desc : 'Çözücü') : s.fn === 'restore0' ? 'Başlangıç alanlarını 0.orig\'den kopyalar' : '');
      list.appendChild(h('div.step', toggle(s.on, (v) => { s.on = v; }),
        h('div.grow', h('div.step-name', s.name || `${s.app}${s.args ? ' ' + s.args.join(' ') : ''}`), desc ? h('div.step-desc', desc) : null),
        s.solver ? h('span.badge.info', 'çözücü') : null));
    }
  };
  drawSteps();
  psec.body.appendChild(list);
  psec.body.appendChild(h('div.form', { style: { marginTop: '8px' } },
    row('Paralel çalıştır', h('span.hstack', toggle(opts.parallel, (v) => { opts.parallel = v; }),
      input(String(opts.np), (v) => { opts.np = Math.max(1, parseInt(v, 10) || 1); }, { type: 'number', cls: 'num' }), h('span.muted', 'işlemci')),
    'decomposePar → mpirun -np N → reconstructPar otomatik eklenir. snappyHexMesh de paralel çalışır.'),
    row('Başlangıç', select([['auto', 'controlDict\'e göre'], ['latest', 'Kaldığı yerden devam (latestTime)'], ['fresh', 'Temiz başlat (eski zamanları sil)']], opts.mode, (v) => { opts.mode = v; })),
    row('Önce ön kontrol yap', toggle(opts.validate, (v) => { opts.validate = v; }), 'Kurulum hatalarını ve uygunsuz sınır koşullarını çalıştırmadan önce bulur ve bildirir; çalıştırmayı durdurmaz (Ayarlar’dan değiştirilebilir).'),
  ));
  const run = h('div.btn-row.end', { style: { marginTop: '8px' } },
    btn('Uzakta çalıştır…', () => navigate('remote'), { icon: 'link', title: 'Vakayı SSH ile uzak bir makinede ya da kümede (SLURM / PBS) çalıştır' }),
    btn('Çalıştır', () => start(), { primary: true, icon: 'play' }));
  psec.body.appendChild(run);
  root.appendChild(psec);
  if (preflightNote && Date.now() - preflightNote.at < 30 * 60 * 1000) {
    const all = [...preflightNote.errors, ...preflightNote.warnings];
    const ns = section('Son çalıştırmadaki ön kontrol bildirimleri', { open: preflightNote.errors.length > 0,
      badge: h('span.badge.' + (preflightNote.errors.length ? 'error' : 'warn'), String(all.length)),
      actions: [iconBtn('x', 'Kapat', () => { preflightNote = null; ns.remove(); })] },
    h('div.faint', 'Çalıştırma bu bildirimler nedeniyle durdurulmadı. Çözüm ıraksarsa ilk bakılacak yerler bunlardır.'),
    renderIssues(all));
    root.appendChild(ns);
  }

  // ---- monitor
  const msec = section('Canlı izleme', {});
  const jobCard = h('div.stack');
  const resBox = h('div.plot-box.tall');
  const coBox = h('div.plot-box', { style: { height: '160px', display: 'none' } });
  const mm = h('div.stat-grid');
  msec.body.append(jobCard, resBox, coBox, mm);
  root.appendChild(msec);
  const resPlot = new Plot(resBox, { title: 'Residual (başlangıç)', xLabel: 'iterasyon / zaman', yLabel: 'residual', logY: true, xIsTime: true });
  const coPlot = new Plot(coBox, { title: 'Courant sayısı', xLabel: 'zaman', yLabel: 'Co', logY: false, xIsTime: true });

  // ---- history
  const hsec = section('Geçmiş işler', { open: false });
  root.appendChild(hsec);

  let shown = null;
  let tmap = new Map();
  const showJob = async (j) => {
    shown = j;
    tmap = new Map();
    resPlot.clear();
    coPlot.clear();
    coBox.style.display = 'none';
    drawJobCard(j);
    try {
      const full = await api.get('job', { id: j.id });
      shown = full;
      drawJobCard(full);
      const mon = full.monitor;
      if (mon) feedSnapshot(mon);
      drawTargets(full.convergence);
    } catch { /* ignore */ }
  };
  // residualControl targets as dashed lines on the residual plot
  const drawTargets = (c) => {
    resPlot.clearAnnotations();
    if (!c || !c.fields) return;
    const byTol = new Map();
    for (const f of c.fields) if (f.target) byTol.set(f.target, [...(byTol.get(f.target) || []), f.field]);
    for (const [tol, names] of byTol) resPlot.addHLine(tol, `hedef ${names.join(',')} ${tol.toExponential(0)}`);
  };
  const refreshConv = async () => {
    if (!shown) return;
    try {
      const full = await api.get('job', { id: shown.id });
      shown = { ...shown, ...full, monitor: undefined, convergence: full.convergence };
      drawJobCard(shown);
      drawTargets(full.convergence);
    } catch { /* ignore */ }
  };
  const convTimer = setInterval(() => { if (shown && shown.status === 'running') refreshConv(); }, 10000);
  const feedSnapshot = (mon) => {
    const times = mon.timeValues || [];
    const xOf = (i) => (times[i] !== undefined ? times[i] : i);
    const series = [];
    for (const [f, pts] of Object.entries(mon.res || {})) series.push({ name: f, x: pts.map((p) => xOf(p[0])), y: pts.map((p) => p[1]) });
    resPlot.setSeries(series);
    if (mon.co && mon.co.length) {
      coBox.style.display = '';
      coPlot.setSeries([{ name: 'maks', x: mon.co.map((p) => xOf(Math.max(0, p[0] - 1))), y: mon.co.map((p) => p[2]) },
        { name: 'ort', x: mon.co.map((p) => xOf(Math.max(0, p[0] - 1))), y: mon.co.map((p) => p[1]) }]);
    }
    times.forEach((t, i) => tmap.set(i, t));
    drawMinMax(mon.minmax || {});
  };
  const drawMinMax = (m) => {
    clear(mm);
    for (const [k, v] of Object.entries(m)) {
      mm.appendChild(h('div.stat', { title: `hücre ${v.cell} @ (${v.location.map((x) => fmt(x, 3)).join(', ')})` },
        h('div.v', fmt(v.value, 4)), h('div.l', k)));
    }
  };
  const drawJobCard = (j) => {
    clear(jobCard);
    if (!j) { jobCard.appendChild(h('div.muted', 'Henüz iş yok.')); return; }
    const conv = j.convergence && !j.convergence.error ? j.convergence : null;
    let pct = jobPercent(j);
    if (conv && conv.converged) pct = 100;
    let eta = '';
    if (pct && pct > 0.5 && j.exec && j.status === 'running') eta = ' · kalan ≈ ' + duration(j.exec[1] * (100 - pct) / pct);   // exec = [tIndex, ExecutionTime, ClockTime]
    jobCard.append(
      h('div.hstack', h('b.grow', j.title), h('span.badge', { class: { running: 'info', done: 'ok', failed: 'error', stopped: 'warn', interrupted: 'warn' }[j.status] || '' }, { interrupted: 'yarıda kaldı' }[j.status] || j.status),
        j.orphan ? h('span.badge.warn', { title: 'Önceki sunucu oturumundan kalan çözücü yeniden bağlandı' }, 'yeniden bağlandı') : null,
        j.status === 'running' ? btn('Yaz ve durdur', () => api.post('jobs/stop', { id: j.id, mode: 'write' }), { small: true, icon: 'stop' }) : null,
        j.status === 'running' ? btn('Öldür', () => api.post('jobs/stop', { id: j.id, mode: 'kill' }), { small: true, danger: true }) : null,
        ['failed', 'stopped', 'done', 'interrupted'].includes(j.status) ? btn('Teşhis', async () => { await diagnoseJob(j); navigate('diagnostics'); }, { small: true, icon: 'bug' }) : null),
      pct != null ? h('div.hstack', h('div.progress.grow', { class: j.status === 'done' ? 'ok' : '' }, h('div', { style: { width: pct.toFixed(1) + '%' } })),
        h('span.mono.muted', conv && conv.converged ? `yakınsadı · t=${fmt(j.lastTime)} (endTime ${fmt(j.endTime)})` : `t=${fmt(j.lastTime)} / ${fmt(j.endTime)} (%${pct.toFixed(1)})${eta}`)) : null,
      j.error && j.status === 'interrupted' ? h('div.warn-box', j.error) : null,
      conv ? convCard(conv) : null,
      h('div.step-list', (j.steps || []).map((s) => h('div.step', { class: s.status },
        icon({ done: 'check', failed: 'errorc', running: 'play', stopped: 'stop', pending: 'clock', skipped: 'minus', interrupted: 'alert' }[s.status] || 'dots', 14),
        h('span.step-name', s.name + (s.parallel ? ` (np ${s.np})` : '')),
        h('span.faint', s.started ? duration((s.ended || Date.now() / 1000) - s.started) : (s.note || ''))))),
    );
  };
  const convCard = (c) => {
    const tone = { ok: 'ok', warn: 'warn', error: 'error', info: 'info' }[c.level] || 'info';
    const chips = [];
    for (const f of c.fields || []) {
      chips.push(h('span.badge', { class: f.met === true ? 'ok' : f.met === false ? 'warn' : '', title: `ilk ${fmt(f.first, 2)} → son ${fmt(f.last, 2)}${f.decades != null ? ` (${f.decades.toFixed(1)} dekad)` : ''}${f.target ? `, hedef ${f.target}` : ''}` },
        `${f.field} ${f.last.toExponential(1)}${f.target ? ' / ' + f.target.toExponential(0) : ''}`));
    }
    const mchips = (c.monitored || []).map((m) => h('span.badge', { class: m.settled ? 'ok' : 'warn', title: `${m.fo}: son pencere ortalaması ${fmt(m.mean, 5)}, önceki pencereye göre değişim %${(m.drift * 100).toFixed(2)}` },
      m.settled ? `${m.name} = ${fmt(m.last, 4)} ✓ oturdu` : `${m.name} = ${fmt(m.last, 4)} ↕ değişiyor`));
    return h('div.stack', { style: { gap: '4px' } },
      h('div.hstack', h('span.badge', { class: tone }, { converged: 'yakınsadı', 'targets-met': 'hedefler sağlandı', 'not-converged': 'yakınsamadı', diverged: 'ıraksadı', running: 'izleniyor', transient: 'geçici' }[c.verdict] || c.verdict), h('span.grow', c.text)),
      chips.length ? h('div.hstack', { style: { flexWrap: 'wrap', gap: '4px' } }, h('span.faint', 'Residual / hedef:'), ...chips) : null,
      mchips.length ? h('div.hstack', { style: { flexWrap: 'wrap', gap: '4px' } }, h('span.faint', 'İzlenen büyüklükler:'), ...mchips) : null);
  };
  const drawHistory = async () => {
    clear(hsec.body);
    const r = await api.get('jobs', { case: S.case });
    if (!r.jobs.length) hsec.body.appendChild(h('div.muted', 'İş yok.'));
    for (const j of r.jobs.slice(0, 30)) {
      const it = h('div.item', icon({ done: 'check', failed: 'errorc', running: 'play', stopped: 'stop' }[j.status] || 'clock', 14),
        h('div.item-main', h('div.item-title', j.title), h('div.item-sub', `${j.status} · ${ago(j.created)} · ${j.ended && j.started ? duration(j.ended - j.started) : ''}`)));
      it.addEventListener('click', () => showJob(j));
      hsec.body.appendChild(it);
    }
  };
  // initial job
  const cur = S.jobs.find((j) => j.case === S.case);
  if (cur) showJob(cur); else drawJobCard(null);
  drawHistory();
  sc.on('job', (j) => {
    if (j.case !== S.case) return;
    if (!shown || shown.id !== j.id) {
      if (j.status === 'running' && (!shown || shown.status !== 'running')) showJob(j);
    } else {
      shown = { ...shown, ...j };
      drawJobCard(shown);
    }
    if (!['running', 'queued'].includes(j.status)) { drawHistory(); if (shown && shown.id === j.id) refreshConv(); }
  });
  sc.on('monitor', (ev) => {
    if (!shown || ev.job !== shown.id) return;
    const d = ev.data;
    if (d.times) for (const [i, t] of d.times) tmap.set(i, t);
    const xOf = (i) => (tmap.has(i) ? tmap.get(i) : i);
    if (d.res) for (const [f, pts] of Object.entries(d.res)) resPlot.append(f, pts.map((p) => xOf(p[0])), pts.map((p) => p[1]));
    if (d.co && d.co.length) {
      coBox.style.display = '';
      coPlot.append('maks', d.co.map((p) => xOf(Math.max(0, p[0] - 1))), d.co.map((p) => p[2]));
      coPlot.append('ort', d.co.map((p) => xOf(Math.max(0, p[0] - 1))), d.co.map((p) => p[1]));
    }
    if (d.minmax) drawMinMax(d.minmax);
    if (d.lastTime != null) { shown.lastTime = d.lastTime; if (d.exec) shown.exec = d.exec; drawJobCard(shown); }
  });
  return () => { clearInterval(convTimer); sc.dispose(); resPlot.dispose(); coPlot.dispose(); };
}

async function start() {
  const sm = S.summary;
  let steps = opts.steps.filter((s) => s.on);
  if (!steps.length) { toast('Adım seçilmedi', 'warn'); return; }
  const solverOn = steps.some((s) => s.solver);
  if (opts.validate && solverOn) {
    const issues = await validateCase({ quiet: true });
    const errs = issues.filter((i) => i.severity === 'error');
    const meshPending = steps.some((s) => ['blockMesh', 'snappyHexMesh', 'cartesianMesh'].includes(s.app));
    const relevant = errs.filter((i) => !(meshPending && ['no-mesh', 'missing-patch-bc'].includes(i.id)) && !(steps.some((s) => s.fn === 'restore0') && i.id === 'no-0'));
    // decomposition warnings (np-small, np-mismatch, stale-decomp…) only matter when this run is parallel
    const par = opts.parallel && opts.np > 1;
    const warns = issues.filter((i) => i.severity === 'warning' && (par || !(i.where && i.where.panel === 'parallel')));
    if (relevant.length && S.env.settings.preflight_block) {
      const ok = await confirmDialog(h('div', h('p', `Ön kontrol ${relevant.length} hata buldu:`),
        h('ul.sugg', relevant.slice(0, 8).map((i) => h('li', i.title))), h('p.muted', 'Yine de çalıştırılsın mı? (Teşhis panelinde tek tıkla düzeltme önerileri var)')),
      { title: 'Ön kontrol', ok: 'Yine de çalıştır', danger: true });
      if (!ok) { navigate('diagnostics'); return; }
    } else if (relevant.length || warns.length) {
      preflightNote = { errors: relevant, warnings: warns, at: Date.now() };
      toast(`Ön kontrol: ${relevant.length} hata, ${warns.length} uyarı — çalıştırma sürüyor (ayrıntı: Çalıştır / Teşhis paneli)`, relevant.length ? 'error' : 'warn', 7000);
    } else preflightNote = null;
  }
  if (opts.mode === 'latest') {
    await setDict('system/controlDict', ['startFrom'], 'latestTime', { silent: true });
    // meshing steps never run when continuing: extrudeMesh on an already 2D mesh would extrude its back patch again
    steps = steps.filter((s) => !['blockMesh', 'snappyHexMesh', 'extrudeMesh', 'mesh2DEmpty', 'surfaceFeatureExtract', 'setFields', 'restore0', 'potentialFoam', 'cadZonesCheck'].includes(s.app || s.fn)
      && !(s.key === 'cz'));
  } else if (opts.mode === 'fresh') {
    if (!await confirmDialog('0 dışındaki tüm zaman klasörleri, processor* ve postProcessing silinecek. Devam?', { danger: true, ok: 'Sil ve başlat' })) return;
    await api.post('cases/clean', { case: S.case, what: ['times', 'processors', 'postProcessing'] });
    await setDict('system/controlDict', ['startFrom'], 'startTime', { silent: true });
  }
  const out = [];
  const par = opts.parallel && opts.np > 1;
  const allR = S.summary.cht ? ['-allRegions'] : [];   // multi-region: every region is decomposed / reconstructed
  let decomposed = false;
  for (const s of steps) {
    const st = { app: s.app, fn: s.fn, script: s.script, args: s.args ? [...s.args] : [], name: s.name, allowFail: s.allowFail };
    if (par && s.meshPar) {
      out.push({ app: 'blockMesh' }); // background mesh must exist before decomposition
      out.push({ app: 'decomposePar', args: ['-force'], np: opts.np });
      out.push({ ...st, parallel: true, np: opts.np });
      out.push({ app: 'reconstructParMesh', args: ['-constant'] });
      continue;
    }
    if (par && s.solver) {
      if (!decomposed) out.push({ app: 'decomposePar', args: ['-force', ...allR], np: opts.np, smart: true }); // server skips it when processor* is ahead (resume)
      decomposed = true;
      out.push({ ...st, parallel: true, np: opts.np });
      out.push({ app: 'reconstructPar', args: [...allR, ...(opts.reconstruct === 'latest' ? ['-latestTime'] : [])] });
      continue;
    }
    if (st.app === 'blockMesh' && par && steps.some((x) => x.meshPar)) continue; // added above
    out.push(st);
  }
  for (const s of out) { if (!s.fn) delete s.fn; if (!s.app) delete s.app; if (!s.script) delete s.script; if (!s.name) delete s.name; }
  await runSteps(out, out.map((s) => s.script || s.app || s.fn).filter((x) => !['checkMesh'].includes(x)).join(' → '));
  navigate('run');
}
