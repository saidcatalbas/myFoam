// Teşhis paneli: ön kontrol + çalışma sonrası hata analizi + sistem sağlığı
import { api } from '../api.js';
import { S, scope } from '../store.js';
import { h, btn, icon, iconBtn, section, toast, clear, empty, select, fmt } from '../ui.js';
import { navigate, navigateWhere, validateCase, diagnoseJob, diagnoseLog, applyFix } from '../actions.js';
import { showLocation } from '../scene.js';

const STAGE = { setup: 'Kurulum', mesh: 'Mesh', run: 'Çözüm', post: 'Son işlem' };
const PANEL = { schemes: 'Şemalar', solution: 'Çözüm ayarları', control: 'Kontrol', boundary: 'Sınır koşulları', physics: 'Fizik', mesh: 'Mesh',
  geometry: 'Geometri', parallel: 'Paralel', initial: 'Başlangıç', files: 'Dosyalar', run: 'Çalıştır' };

export function renderIssues(list, { onFixed } = {}) {
  const wrap = h('div.stack');
  const order = { error: 0, warning: 1, info: 2 };
  const sorted = [...list].sort((a, b) => order[a.severity] - order[b.severity]);
  if (!sorted.length) wrap.appendChild(h('div.ok-box', 'Sorun bulunamadı.'));
  for (const i of sorted) wrap.appendChild(issueCard(i, onFixed));
  return wrap;
}

function issueCard(i, onFixed) {
  const w = i.where || {};
  const ic = { error: 'errorc', warning: 'alert', info: 'info' }[i.severity] || 'info';
  const card = h('div.issue', { class: i.severity });
  card.appendChild(h('div.issue-head', icon(ic, 16), h('div.issue-title', i.title),
    i.step ? h('span.badge', i.step) : null, i.source === 'validate' ? h('span.badge', 'ön kontrol') : null));
  // where breadcrumb
  const crumbs = [];
  if (w.stage) crumbs.push(h('span.crumb', STAGE[w.stage] || w.stage));
  if (w.file) crumbs.push(h('span.crumb.k', w.file));
  if (w.path && w.path.length) crumbs.push(h('span.crumb', w.path.join(' › ')));
  if (w.patch) crumbs.push(h('span.crumb', 'yama: ' + w.patch));
  if (w.field) crumbs.push(h('span.crumb', 'alan: ' + w.field));
  if (w.line) crumbs.push(h('span.crumb', `satır ${w.line}${w.lineTo && w.lineTo !== w.line ? '–' + w.lineTo : ''}`));
  if (w.location) crumbs.push(h('span.crumb.k', `konum (${w.location.map((x) => fmt(x, 4)).join(', ')})`));
  if (w.nearPatch) crumbs.push(h('span.crumb', 'yakın sınır: ' + w.nearPatch));
  if (w.logLine) crumbs.push(h('span.crumb', `log satırı ${w.logLine}`));
  if (crumbs.length) card.appendChild(h('div.where', h('span.faint', 'Nerede:'), ...crumbs));
  card.appendChild(h('div.issue-msg', i.message));
  if (i.suggestions && i.suggestions.length) card.appendChild(h('ul.sugg', i.suggestions.map((s) => h('li', s))));
  if (i.evidence) {
    const ev = h('details', h('summary.faint', 'Kanıt (log/dosya)'), h('pre.evidence', i.evidence));
    card.appendChild(ev);
  }
  const acts = h('div.btn-row');
  for (const f of i.fixes || []) {
    acts.appendChild(btn(f.label, async () => {
      await applyFix(f);
      if (f.kind !== 'navigate' && f.kind !== 'run' && !(f.kind === 'action' && f.action === 'showLocation')) {
        card.style.opacity = '0.5';
        card.querySelector('.issue-title').append(h('span.badge.ok', { style: { marginLeft: '8px' } }, 'uygulandı'));
        onFixed && onFixed(i, f);
      }
    }, { small: true, primary: f.kind !== 'navigate', icon: f.kind === 'run' ? 'play' : f.kind === 'navigate' ? 'arrow' : 'wand' }));
  }
  if (w.panel || w.file) {
    acts.appendChild(btn('Git' + (w.panel && PANEL[w.panel] ? ` (${PANEL[w.panel]})` : ''), () => navigateWhere(w), { small: true, icon: 'arrow' }));
  }
  if (w.file && w.line) acts.appendChild(btn('Dosyada göster', () => navigate('files', { file: w.file, line: w.line }), { small: true, icon: 'file' }));
  if (w.location) acts.appendChild(btn('3B\'de göster', () => showLocation(w.location, w.nearPatch ? `yakın: ${w.nearPatch}` : 'sorunlu bölge'), { small: true, icon: 'pin' }));
  if (acts.children.length) card.appendChild(acts);
  return card;
}

export default async function render(root) {
  const sc = scope();
  const bar = h('div.btn-row',
    btn('Ön kontrol (kurulum)', async () => { await validateCase(); draw(); }, { icon: 'check', primary: true, small: true }),
    btn('Son işi teşhis et', async () => {
      const j = S.jobs.find((x) => x.case === S.case && !['running', 'queued'].includes(x.status));
      if (!j) { toast('Bitmiş iş yok', 'info'); return; }
      await diagnoseJob(j);
      draw();
    }, { icon: 'bug', small: true }),
    btn('Log seç…', async (e) => {
      const anchor = e.currentTarget;
      const r = await api.get('pp/list', { case: S.case });
      const { menu } = await import('../ui.js');
      menu(anchor,r.logs.slice(0, 20).map((l) => ({ label: l.name, icon: 'terminal', onClick: async () => { await diagnoseLog(l.path); draw(); } })));
    }, { icon: 'terminal', small: true }));
  const content = h('div.stack');
  root.append(bar, content);

  function draw() {
    clear(content);
    const v = S.issues.validate;
    const d = S.issues.diagnose;
    if (!v.length && !d.length) {
      content.appendChild(empty('Henüz analiz yok. "Ön kontrol" kurulumu, "Son işi teşhis et" ise son çalıştırmanın logunu inceler. Başarısız işler otomatik teşhis edilir.', 'bug'));
    }
    if (d.length) {
      const src = d[0].jobTitle ? `iş: ${d[0].jobTitle}` : d[0].log ? `log: ${d[0].log}` : '';
      content.appendChild(section(`Çalışma teşhisi ${src ? '— ' + src : ''}`, { badge: counts(d) }, renderIssues(d)));
    }
    if (v.length) content.appendChild(section('Ön kontrol', { badge: counts(v) }, renderIssues(v, { onFixed: () => {} }),
      h('div.btn-row', btn('Yeniden kontrol et', async () => { await validateCase(); draw(); }, { small: true, icon: 'refresh' }))));
    content.appendChild(healthSection());
  }
  draw();
  sc.on('issues', draw);
  if (!S.issues.validate.length) validateCase({ quiet: true }).catch(() => {});
  return () => sc.dispose();
}

function counts(list) {
  const e = list.filter((i) => i.severity === 'error').length;
  const w = list.filter((i) => i.severity === 'warning').length;
  return h('span.hstack', e ? h('span.badge.error', `${e} hata`) : null, w ? h('span.badge.warn', `${w} uyarı`) : null, !e && !w ? h('span.badge.ok', 'temiz') : null);
}

function healthSection() {
  const env = S.env;
  const items = [];
  const add = (ok, text) => items.push(h('div.hstack', icon(ok === true ? 'check' : ok === false ? 'errorc' : 'alert', 14), h('span', text)));
  add(env.ok, `OpenFOAM ${env.version} ortamı ${env.ok ? 'yüklü' : 'BULUNAMADI'} (${env.bashrc || '-'})`);
  add(!!env.mpirun, `MPI (mpirun): ${env.mpirun || 'yok — paralel çalıştırma yapılamaz'}`);
  add(true, `${env.nproc} çekirdek · ${env.numApps} OpenFOAM uygulaması`);
  if (S.summary) {
    add(!S.summary.onMntC ? true : null, S.summary.onMntC ? 'Vaka Windows diskinde (/mnt) — G/Ç yavaş olabilir' : env.native ? 'Yerli Windows çalışma ortamı (WSL gerekmez)' : 'Vaka Linux dosya sisteminde (hızlı)');
    if (S.mesh && S.mesh.exists) add(true, `Mesh: ${S.mesh.nCells.toLocaleString(mfLocale())} hücre, ${S.mesh.patches.length} yama${S.mesh.is2D ? ' (2B)' : ''}`);
    else add(false, 'Mesh yok');
  }
  add(env.paraview ? true : null, env.paraview ? 'ParaView mevcut' : 'ParaView yok (gerekmez — 3B görünüm yerleşik; dışa aktarmak için Sonuçlar → VTK)');
  return section('Sistem sağlığı', { open: false }, h('div.stack', items));
}
