// Doğrulama Vakaları: klasik doğrulama/onaylama problemleri. Her kart tek tıkla vakayı oluşturur, normal bir iş olarak
// çalıştırır (Çalıştır paneli / konsol), sonucu referans verisiyle karşılaştırır ve toleransa göre karar verir.
// Vaka açık olmadan da çalışır; son değerlendirme vakanın .myfoam/validation.json dosyasında saklanır.
import { api } from '../api.js';
import { S, scope, openCase, runSteps } from '../store.js';
import { h, btn, badge, toast, clear, fmt, ago, spinner, iconBtn, icon, confirmDialog } from '../ui.js';
import { Plot } from '../plot.js';
import { navigate } from '../actions.js';

const VERDICT = { pass: ['GEÇTİ', 'ok'], warn: ['UYARI', 'warn'], fail: ['KALDI', 'error'] };
const VERDICT_HELP = {
  pass: 'Tüm büyüklükler geçme toleransı içinde.',
  warn: 'En az bir büyüklük geçme toleransının dışında, uyarı toleransının içinde.',
  fail: 'En az bir büyüklük uyarı toleransının da dışında ya da değerlendirilemedi.',
};
const open = new Set();          // ids whose result is unfolded (kept while the panel is re-rendered)

function num(v, digits = 4) {
  if (v === null || v === undefined) return '—';
  if (typeof v !== 'number') return String(v);
  return fmt(v, digits);
}

function errText(m) {
  if (m.err === null || m.err === undefined) return '—';
  return m.rel ? `%${fmt(m.err * 100, 3)}` : fmt(m.err, 3);
}

function verdictBadge(v, big = false) {
  const [txt, cls] = VERDICT[v] || ['—', ''];
  const b = badge(txt, cls);
  if (big) b.classList.add('val-big');
  b.title = VERDICT_HELP[v] || '';
  return b;
}

export default async function render(root, ctx) {
  const sc = scope();
  const plots = new Set();
  const cards = new Map();
  let data;
  try {
    data = await api.get('validation/list');
  } catch (e) {
    root.appendChild(h('div.error-box', h('b', 'Doğrulama kütüphanesi yüklenemedi: '), e.message));
    return () => sc.dispose();
  }

  if (ctx && ctx.head) ctx.head.appendChild(iconBtn('refresh', 'Listeyi yenile', () => reload()));

  root.appendChild(h('div.stack.val-intro',
    h('div.muted', 'Klasik doğrulama problemleri: her kart vakayı tek tıkla oluşturur, normal bir iş olarak çalıştırır ',
      '(Çalıştır paneli ve konsolda izlenir), sonucu yayımlanmış referans verisiyle ya da analitik çözümle karşılaştırır ',
      've belirtilen toleransa göre karar verir.'),
    h('div.faint', 'Yeni vakalar şu klasöre oluşturulur: ', h('span.mono', data.root || '')),
  ));
  const list = h('div.val-list');
  root.appendChild(list);

  for (const lib of data.cases) {
    const c = makeCard(lib);
    cards.set(lib.id, c);
    list.appendChild(c.el);
  }
  applyInstances(data.instances || {});

  // live progress of running validation jobs
  let raf = 0;
  const refreshProgress = () => {
    if (raf) return;
    raf = requestAnimationFrame(() => { raf = 0; for (const c of cards.values()) c.progress(); });
  };
  sc.on('job', (j) => {
    for (const c of cards.values()) {
      if (c.jobId !== j.id) continue;
      c.progress();
      if (!['running', 'queued'].includes(j.status)) c.finished(j);
    }
  });
  sc.on('monitor', refreshProgress);

  async function reload() {
    try {
      const d = await api.get('validation/list');
      applyInstances(d.instances || {});
    } catch (e) { toast(e.message || String(e), 'error'); }
  }

  function applyInstances(inst) {
    for (const [id, c] of cards) {
      const all = inst[id] || [];
      c.setInstance(all[0] || null, all.length);
    }
  }

  // ---------------------------------------------------------------------------------------------------
  function makeCard(lib) {
    const el = h('div.val-card', { dataset: { focus: 'validation:' + lib.id } });
    const headBadges = h('span.hstack.val-badges');
    const instLine = h('div.val-inst');
    const actions = h('div.btn-row.val-actions');
    const prog = h('div.val-progress');
    const resBox = h('div.val-result');
    const c = { el, lib, inst: null, count: 0, jobId: null, result: null };

    el.append(
      h('div.val-head', h('div.val-title', lib.title), headBadges),
      h('div.val-desc', lib.checks),
      h('div.kv.val-kv',
        h('span', 'Kurulum'), h('span', lib.setup || ''),
        h('span', 'Çözücü'), h('span', lib.solver),
        h('span', 'Mesh'), h('span', lib.mesh),
        h('span', 'Beklenen süre'), h('span', lib.runtime),
        h('span', 'Tolerans'), h('span', lib.tolerance)),
      // one span per sentence-level citation, so each is translated on its own (the cylinder has two)
      h('div.val-cite', h('b', 'Kaynak: '), ...[].concat(lib.citation).flatMap((c, i) => (i ? [' ', h('span', c)] : [h('span', c)]))),
      instLine, actions, prog, resBox,
    );

    function drawBadges() {
      clear(headBadges);
      if (lib.long) headBadges.appendChild(badge('uzun çalışma', 'warn'));
      const v = c.inst && c.inst.verdict;
      if (c.jobId && isRunning()) headBadges.appendChild(badge('çalışıyor', 'info'));
      else if (v) headBadges.appendChild(verdictBadge(v));
    }

    function job() { return c.jobId ? S.jobs.find((x) => x.id === c.jobId) : null; }
    function isRunning() { const j = job(); return !!(j && ['running', 'queued'].includes(j.status)); }

    function drawActions() {
      clear(actions);
      clear(instLine);
      const running = isRunning();
      actions.appendChild(btn(c.inst ? 'Yeni vaka oluştur ve çalıştır' : 'Oluştur ve çalıştır', createAndRun,
        { icon: 'play', primary: !c.inst, disabled: running,
          title: 'Vakayı vaka klasöründe yeni bir adla oluşturur ve iş olarak çalıştırır' }));
      if (!c.inst) return;
      instLine.append(icon('folder', 13), h('span.mono', c.inst.name),
        h('span.faint', ` · ${ago(c.inst.created)}`),
        c.count > 1 ? h('span.faint', ` · bu türden ${c.count} vaka var, en yenisi gösteriliyor`) : null);
      actions.append(
        btn('Yeniden çalıştır', rerun, { icon: 'refresh', disabled: running, title: 'Önceki sonuçları silip aynı vakayı yeniden çalıştırır' }),
        btn('Yeniden değerlendir', reevaluate, { icon: 'check', disabled: running, title: 'Yazılmış sonuçları referansla yeniden karşılaştırır (çözücü çalışmaz)' }),
        btn('Vakayı aç', async () => { await openCase(c.inst.path); navigate('results'); }, { icon: 'folder', title: 'Vakayı açar ve Sonuçlar paneline geçer' }),
        btn(open.has(lib.id) ? 'Sonucu gizle' : 'Sonucu göster', toggleResult, { icon: open.has(lib.id) ? 'chevD' : 'chevR', ghost: true }),
      );
    }

    c.setInstance = (inst, count) => {
      const changed = !c.inst || !inst || c.inst.path !== inst.path || c.inst.evaluatedAt !== inst.evaluatedAt;
      c.inst = inst;
      c.count = count;
      if (inst && inst.running && !c.jobId) {
        c.jobId = inst.running.id;
        if (!S.jobs.some((x) => x.id === inst.running.id)) S.jobs.unshift(inst.running);
      }
      drawBadges();
      drawActions();
      c.progress();
      if (inst && open.has(lib.id) && changed) loadResult();
      if (!inst) clear(resBox);
    };

    c.progress = () => {
      clear(prog);
      const j = job();
      if (!j || !['running', 'queued'].includes(j.status)) return;
      const steps = j.steps || [];
      const cur = steps[j.current];
      let pct = null;
      if (j.lastTime != null && j.endTime) {
        pct = Math.min(100, Math.max(0, ((j.lastTime - (j.startTime || 0)) / (j.endTime - (j.startTime || 0))) * 100));
      }
      const stepNo = Math.max(1, (j.current ?? 0) + 1);
      prog.append(
        h('div.hstack', spinner(),
          h('span', `Adım ${stepNo}/${steps.length}: ${cur ? cur.name : '…'}`),
          pct != null ? h('span.faint', `t = ${fmt(j.lastTime)} / ${fmt(j.endTime)} (%${pct.toFixed(0)})`) : null,
          h('span.grow'),
          btn('Konsolda izle', async () => { if (S.case !== j.case) await openCase(j.case); navigate('run'); }, { small: true, ghost: true }),
          btn('Durdur', () => api.post('jobs/stop', { id: j.id, mode: 'kill' }), { small: true, danger: true, icon: 'stop' })),
        pct != null ? h('div.progress', h('div', { style: { width: pct + '%' } })) : null,
      );
      drawBadges();
    };

    c.finished = async (j) => {
      c.jobId = null;
      await reload();
      open.add(lib.id);
      await loadResult();
      const v = c.result && c.result.verdict;
      if (j.status !== 'done') toast(`${lib.title}: iş ${j.status === 'stopped' ? 'durduruldu' : 'başarısız'} — konsoldaki loga bakın`, 'error', 8000);
      else if (v) toast(`${lib.title}: ${VERDICT[v][0]}`, v === 'pass' ? 'ok' : v === 'warn' ? 'warn' : 'error', 6000);
      drawActions();
    };

    async function createAndRun() {
      if (lib.long && !(await confirmLong())) return;
      const r = await api.post('validation/create', { id: lib.id });
      await openCase(r.path);
      const j = await runSteps(r.steps, r.title);
      c.jobId = j.id;
      c.inst = { path: S.case, name: r.summary && r.summary.name ? r.summary.name : r.path.split(/[\\/]/).pop(), created: Date.now() / 1000 };
      c.count += 1;
      c.result = null;
      clear(resBox);
      drawBadges();
      drawActions();
      c.progress();
    }

    async function rerun() {
      const r = await api.post('validation/run', { case: c.inst.path, submit: false });
      await openCase(c.inst.path);
      const j = await runSteps(r.steps, r.title);
      c.jobId = j.id;
      c.result = null;
      clear(resBox);
      drawBadges();
      drawActions();
      c.progress();
    }

    async function reevaluate() {
      const res = await api.post('validation/evaluate', { case: c.inst.path });
      c.result = res;
      c.inst.verdict = res.verdict;
      c.inst.evaluatedAt = res.evaluatedAt;
      open.add(lib.id);
      drawBadges();
      drawActions();
      drawResult();
      if (res.verdict) toast(`${lib.title}: ${VERDICT[res.verdict][0]}`, res.verdict === 'pass' ? 'ok' : res.verdict === 'warn' ? 'warn' : 'error');
    }

    async function toggleResult() {
      if (open.has(lib.id)) { open.delete(lib.id); clear(resBox); drawActions(); return; }
      open.add(lib.id);
      drawActions();
      await loadResult();
    }

    async function loadResult() {
      if (!c.inst) return;
      try {
        const st = await api.get('validation/status', { case: c.inst.path });
        c.result = st.result;
      } catch (e) {
        c.result = { error: e.message };
      }
      drawResult();
    }

    function drawResult() {
      for (const p of [...plots]) { if (p._valCard === lib.id) { p.dispose(); plots.delete(p); } }
      clear(resBox);
      if (!open.has(lib.id)) return;
      const r = c.result;
      if (!r) {
        resBox.appendChild(h('div.muted', isRunning() ? 'Çalışma bitince sonuç burada görünecek.'
          : 'Bu vaka henüz değerlendirilmedi: çalıştırın ya da "Yeniden değerlendir"e basın.'));
        return;
      }
      if (r.error) {
        resBox.appendChild(h('div.error-box', h('b', 'Değerlendirilemedi: '), r.error));
        return;
      }
      const v = r.verdict;
      resBox.appendChild(h('div.val-verdict', { class: (VERDICT[v] || [])[1] || '' },
        verdictBadge(v, true),
        h('span', VERDICT_HELP[v] || ''),
        h('span.grow'),
        h('span.faint', `t = ${r.time ?? '—'}${r.nCells ? ` · ${r.nCells} hücre` : ''} · ${r.evaluatedAt ? ago(r.evaluatedAt) : ''}`)));
      const unit = (m, v) => (m.unit && v != null ? ' ' + m.unit : '');
      const mlist = h('div.val-metrics');
      for (const m of r.metrics || []) {
        if (m.verdict === 'info') {
          mlist.appendChild(h('div.val-metric.info', h('span.val-mv'),
            h('div', h('span.val-ml', m.label + ': '), h('span.mono', num(m.value, m.digits) + unit(m, m.value)),
              m.note ? h('div.faint', m.note) : null)));
          continue;
        }
        mlist.appendChild(h('div.val-metric', verdictBadge(m.verdict),
          h('div',
            h('div.val-ml', m.label),
            h('div.val-mnums',
              h('span', 'myFoam ', h('b.mono', num(m.value, m.digits) + unit(m, m.value))),
              m.ref != null ? h('span', 'referans ', h('b.mono', num(m.ref, m.digits) + unit(m, m.ref))) : null,
              h('span', { title: m.errLabel || '' }, 'hata ', h('b.mono', errText(m)), m.errLabel ? h('span.faint', ` (${m.errLabel})`) : null)),
            h('div.faint', 'Tolerans: ', m.tolText || ''),
            m.note ? h('div.faint', m.note) : null)));
      }
      resBox.appendChild(mlist);
      for (const n of r.notes || []) resBox.appendChild(h('div.warn-box', n));
      for (const p of r.plots || []) {
        const box = h('div.plot-box.val-plot');
        resBox.appendChild(box);
        const plot = new Plot(box, { title: p.title, xLabel: p.xLabel, yLabel: p.yLabel });
        plot._valCard = lib.id;
        plots.add(plot);
        plot.setSeries((p.series || []).map((s, i) => ({
          name: s.name, x: s.x.map((x) => (x === null ? NaN : x)), y: s.y.map((y) => (y === null ? NaN : y)),
          dash: s.ref ? [7, 4] : (s.dash || undefined),
          width: s.ref ? 2 : 1.6,
          color: s.ref ? 'var(--plt-c1, #ff9f43)' : (i === 0 ? 'var(--plt-c0, #4c9eff)' : undefined),
        })));
        for (const v of p.vlines || []) if (v.x != null) plot.addVLine(v.x, v.label || '', 'var(--text-dim)');
        for (const hl of p.hlines || []) if (hl.y != null) plot.addHLine(hl.y, hl.label || '', 'var(--text-faint)');
      }
      for (const t of r.tables || []) {
        const det = h('details.val-table', h('summary', t.title),
          h('div.tbl-scroll', h('table.tbl', h('tr', t.head.map((x) => h('th', x))),
            t.rows.map((row) => h('tr', row.map((x) => h('td.num', typeof x === 'number' ? fmt(x, 5) : String(x ?? '—'))))))));
        resBox.appendChild(det);
      }
      resBox.appendChild(h('div.faint', 'Kesik çizgi: referans. Ayrıntılı alanlar için "Vakayı aç" → Sonuçlar.'));
    }

    drawBadges();
    drawActions();
    return c;
  }

  function confirmLong() {
    return confirmDialog('Bu vaka uzun sürer (kartta belirtilen süre, tek çekirdekte). Çalışma arka planda sürer; panelden ayrılabilirsiniz, sonuç vakaya kaydedilir. Başlatılsın mı?',
      { title: 'Uzun çalışma', ok: 'Başlat' });
  }

  return () => {
    sc.dispose();
    for (const p of plots) p.dispose();
    plots.clear();
  };
}
