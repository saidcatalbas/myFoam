// Uzak Çalıştırma: açık vakayı SSH ile uzak bir Linux makinesinde ya da kümede (SLURM / PBS) çalıştırır,
// ilerlemeyi izler ve sonuçları bu vakaya indirir (Sonuçlar / Grafikler panelleri olduğu gibi çalışır).
import { api } from '../api.js';
import { S, refreshSummary, refreshMesh, trackJob, emit } from '../store.js';
import { h, btn, iconBtn, section, toast, row, input, select, toggle, clear, empty, badge, fmt, ago, modal, confirmDialog } from '../ui.js';
import { Plot } from '../plot.js';
import { navigate } from '../actions.js';

const STATE = {
  submitted: ['gönderildi', 'info'], pending: ['kuyrukta', 'info'], running: ['çalışıyor', 'info'], done: ['bitti', 'ok'],
  failed: ['başarısız', 'error'], cancelled: ['iptal edildi', 'warn'], unknown: ['bilinmiyor', 'warn'], missing: ['uzak klasör yok', 'error'],
  superseded: ['yeniden gönderildi', ''],
};
const ACTIVE = new Set(['submitted', 'pending', 'running', 'unknown']);
const SCHED = [['none', 'Yok: doğrudan çalıştır (nohup)'], ['slurm', 'SLURM (sbatch)'], ['pbs', 'PBS / Torque (qsub)']];
const SCHED_SHORT = { none: 'doğrudan', slurm: 'SLURM', pbs: 'PBS' };
const LS_PROFILE = 'myfoam.remote.profile';
const POLL_MS = 5000;

const stateBadge = (s) => { const [l, k] = STATE[s] || [s || '?', '']; return badge(l, k); };
const joinCmd = (list) => (list || []).map((x) => (/\s/.test(x) ? `"${x}"` : x)).join(' ');

/** Error box with the server's hint and details (ssh stderr, scheduler output). */
function errorBox(e) {
  const d = (e && e.data) || {};
  return h('div.error-box.rmt-err', h('b', e.message || String(e)), d.hint ? h('div', d.hint) : null,
    d.detail ? h('details', h('summary.faint', 'Ayrıntı'), h('pre.evidence', d.detail)) : null);
}

export default async function render(root, ctx) {
  let P;
  try {
    P = await api.get('remote/profiles');
  } catch (e) {
    root.appendChild(errorBox(e));
    return;
  }
  let disposed = false;
  let pollTimer = null;
  let plot = null;

  root.appendChild(h('div.info-box',
    'Vakayı SSH ile uzak bir Linux makinesinde ya da kümede (SLURM / PBS) çalıştırır: dosyalar yüklenir, iş başlatılır, ilerleme buradan izlenir ve sonuçlar bu vakaya indirilir. İndirilen sonuçlar Sonuçlar ve Grafikler panellerinde yerel sonuçlar gibi açılır. Yalnızca anahtarla giriş desteklenir: myFoam parola saklamaz, özel anahtarı okumaz; yalnızca anahtar dosyasının yolunu ssh\'ye verir.'));
  if (!P.ssh) {
    root.appendChild(h('div.warn-box', 'Windows OpenSSH istemcisi (ssh.exe) bulunamadı. Ayarlar → Sistem → İsteğe bağlı özellikler → OpenSSH İstemcisi ile ekleyin ya da profilde özel bağlantı komutu kullanın.'));
  }

  // ------------------------------------------------------------------ profile
  const blank = () => ({
    name: '', host: '', port: 22, identity: '', workdir: P.defaults.workdir, bashrc: P.defaults.bashrc, scheduler: 'none',
    np: (S.env && S.env.settings && S.env.settings.default_np) || 4, mpirun: P.defaults.mpirun, prelude: '',
    batch: { partition: '', nodes: '', time: '', account: '', extra: '' }, acceptNewHostKey: false, connectTimeout: 15, transport: [],
  });
  let profiles = P.profiles || [];
  let cur = null;           // saved name of the edited profile (null = new)
  let f = null;             // edit copy
  let dirty = false;
  const pick = (name) => {
    const p = profiles.find((x) => x.name === name);
    cur = p ? p.name : null;
    f = p ? JSON.parse(JSON.stringify(p)) : blank();
    f.batch = { partition: '', nodes: '', time: '', account: '', extra: '', ...(f.batch || {}) };
    f.transportText = joinCmd(f.transport);
    dirty = false;
    try { if (cur) localStorage.setItem(LS_PROFILE, cur); } catch { /* storage blocked */ }
  };
  let saved = '';
  try { saved = localStorage.getItem(LS_PROFILE) || ''; } catch { /* storage blocked */ }
  pick(profiles.some((p) => p.name === saved) ? saved : (profiles[0] && profiles[0].name));

  const psec = section('Bağlantı profili', { cls: 'rmt-profile' });
  const testBox = h('div.stack');
  root.appendChild(psec);

  const set = (k, v) => { f[k] = v; dirty = true; };
  const setB = (k, v) => { f.batch[k] = v; dirty = true; };
  const ta = (value, onChange, rows, ph) => {
    const el = h('textarea.inp.rmt-ta', { rows, spellcheck: false, placeholder: ph || '', value: value || '' });
    el.addEventListener('change', () => onChange(el.value));
    return el;
  };
  const body = () => {
    const out = { ...f, transport: f.transportText || '' };
    delete out.transportText;
    return out;
  };
  const saveProfile = async () => {
    const r = await api.post('remote/profiles/save', { profile: body(), oldName: cur });
    profiles = r.profiles;
    pick(r.profile.name);
    toast(`Profil kaydedildi: ${r.profile.name}`, 'ok');
    drawProfile();
    drawSend();
    return r.profile;
  };

  function drawProfile() {
    const b = psec.body;
    clear(b);
    const opts = profiles.map((p) => [p.name, `${p.name} · ${p.transport && p.transport.length ? 'özel komut' : p.host} · ${SCHED_SHORT[p.scheduler]}`]);
    opts.push(['', '+ Yeni profil']);
    b.appendChild(h('div.hstack.rmt-pick',
      select(opts, cur || '', (v) => { pick(v || null); drawProfile(); drawSend(); }),
      cur ? iconBtn('trash', 'Profili sil', async () => {
        if (!await confirmDialog(`"${cur}" profili silinsin mi? (Uzak dosyalar ve iş kayıtları silinmez.)`, { danger: true, ok: 'Sil' })) return;
        const r = await api.post('remote/profiles/delete', { name: cur });
        profiles = r.profiles;
        pick(profiles[0] && profiles[0].name);
        drawProfile();
        drawSend();
      }) : null));
    const form = h('div.form');
    form.append(
      row('Profil adı', input(f.name, (v) => set('name', v.trim()), { placeholder: 'ör. hpc-merkez' })),
      row('Sunucu', input(f.host, (v) => set('host', v.trim()), { placeholder: 'kullanıcı@sunucu', cls: 'mono' }),
        'SSH ile bağlanılacak makine. Anahtarla parolasız giriş (ya da ssh-agent) kurulmuş olmalı.'),
      row('Port', input(String(f.port || 22), (v) => set('port', v), { cls: 'num' })),
      row('Anahtar dosyası', input(f.identity, (v) => set('identity', v.trim()), { placeholder: 'boş: ssh varsayılanı (~/.ssh/id_*)', cls: 'mono' }),
        'Özel anahtar dosyasının yolu (ör. C:\\Users\\ad\\.ssh\\id_ed25519). myFoam dosyayı okumaz; yolu ssh -i ile verir. Parola korumalı anahtarlar için ssh-agent kullanın.'),
      row('Uzak çalışma klasörü', input(f.workdir, (v) => set('workdir', v.trim()), { placeholder: P.defaults.workdir, cls: 'mono' }),
        'Vakalar bu klasörün altında kendi adlarıyla açılır. / ya da ~/ ile başlamalı, boşluk içermemeli.'),
      row('OpenFOAM bashrc', input(f.bashrc, (v) => set('bashrc', v.trim()), { placeholder: 'boş: kaynak gösterilmez (module load kullanılıyorsa)', cls: 'mono' }),
        'Uzak makinede OpenFOAM ortamını yükleyen dosya. Kümelerde genellikle ön komutlardaki "module load openfoam" yeterlidir; o zaman boş bırakın.'),
      row('Ön komutlar', ta(f.prelude, (v) => set('prelude', v), 3, 'ör. module load openmpi openfoam/v2606'),
        'Her uzak komuttan ve çalıştırma betiğinden önce çalışır (module load, export …). Kendi makinenizde çalışacak kabuk komutlarıdır.'),
      row('Zamanlayıcı', select(SCHED, f.scheduler, (v) => { set('scheduler', v); drawProfile(); })),
      row('İşlemci sayısı', input(String(f.np || 1), (v) => set('np', v), { cls: 'num' }),
        '1: seri çalıştırma. 1\'den büyükse decomposePar → mpirun → reconstructPar.'),
      row('MPI komutu', input(f.mpirun, (v) => set('mpirun', v.trim()), { placeholder: P.defaults.mpirun, cls: 'mono' }),
        '{np} işlemci sayısıyla değiştirilir. Örnekler: mpirun -np {np} · srun -n {np} · mpirun --oversubscribe -np {np}'));
    if (f.scheduler !== 'none') {
      const isPbs = f.scheduler === 'pbs';
      form.append(h('div.form-heading', isPbs ? 'PBS seçenekleri' : 'SLURM seçenekleri'),
        row(isPbs ? 'Kuyruk' : 'Bölüm (partition)', input(f.batch.partition, (v) => setB('partition', v.trim()), { cls: 'mono' })),
        row('Düğüm sayısı', input(String(f.batch.nodes || ''), (v) => setB('nodes', v), { cls: 'num', placeholder: 'boş: zamanlayıcı seçer' })),
        row('Süre sınırı', input(f.batch.time, (v) => setB('time', v.trim()), { cls: 'mono', placeholder: 'SS:DD:ss (ör. 02:00:00)' })),
        row('Hesap / proje', input(f.batch.account, (v) => setB('account', v.trim()), { cls: 'mono' })),
        row('Ek satırlar', ta(f.batch.extra, (v) => setB('extra', v), 3, isPbs ? 'ör. -l mem=8gb' : 'ör. --mem=8G'),
          isPbs ? 'Her satır bir #PBS yönergesi olur ("#" ile başlamıyorsa "#PBS " eklenir).' : 'Her satır bir #SBATCH yönergesi olur ("#" ile başlamıyorsa "#SBATCH " eklenir).'));
    }
    const adv = h('details.rmt-adv', h('summary', 'Gelişmiş'),
      h('div.form',
        row('Yeni sunucu anahtarını kabul et', toggle(f.acceptNewHostKey, (v) => set('acceptNewHostKey', v)),
          'İlk bağlantıda sunucunun anahtarı known_hosts\'a eklenir (StrictHostKeyChecking=accept-new). Değişmiş bir anahtar yine reddedilir.'),
        row('Bağlantı zaman aşımı [s]', input(String(f.connectTimeout || 15), (v) => set('connectTimeout', v), { cls: 'num' })),
        row('Özel bağlantı komutu', input(f.transportText, (v) => set('transportText', v.trim()), { cls: 'mono', placeholder: 'boş: ssh (BatchMode, port, anahtar)' }),
          'Uzak tarafta tek bir kabuk komutu çalıştıran komut öneki; "ssh sunucu KOMUT" gibi davranmalı. Boşsa yukarıdaki ayarlarla ssh kullanılır. Deneme için: wsl.exe -d Ubuntu-24.04 -e bash -c')));
    form.appendChild(adv);
    b.appendChild(form);
    b.appendChild(h('div.btn-row',
      btn('Kaydet', saveProfile, { primary: true, icon: 'save', small: true }),
      btn('Bağlantıyı sına', testConn, { icon: 'link', small: true, title: 'Bağlanır, OpenFOAM ortamını yükler, sürümü ve araçları denetler' })));
    b.appendChild(testBox);
  }

  async function testConn() {
    clear(testBox);
    testBox.appendChild(h('div.faint', 'Bağlanılıyor…'));
    try {
      const r = await api.post('remote/test', { profile: body() });
      clear(testBox);
      testBox.appendChild(h(r.ok ? 'div.ok-box' : 'div.warn-box', r.ok ? `Bağlantı tamam (${fmt(r.seconds, 3)} s)` : 'Bağlantı kuruldu ama eksikler var'));
      const kv = h('div.kv',
        h('span', 'Sunucu'), h('span', `${r.user || '?'}@${r.host || '?'} · ${r.os || ''}`),
        h('span', 'Çekirdek'), h('span', String(r.nproc || '?')),
        h('span', 'OpenFOAM'), h('span', r.version || '—'),
        h('span', 'Çözücüler'), h('span', r.solver ? r.solver.replace(/\/simpleFoam$/, '') : '—'),
        h('span', 'mpirun'), h('span', r.mpirun || '—'));
      if (f.scheduler === 'slurm') kv.append(h('span', 'sbatch'), h('span', r.sbatch || '—'));
      if (f.scheduler === 'pbs') kv.append(h('span', 'qsub'), h('span', r.qsub || '—'));
      kv.append(h('span', 'Uzak klasör'), h('span', r.workdirOk ? `${f.workdir} (yazılabilir${r.freeKB ? `, boş ${fmt(r.freeKB / 1048576, 3)} GB` : ''})` : `${f.workdir} (yazılamıyor)`),
        h('span', 'Bağlantı'), h('span', r.transport));
      testBox.appendChild(kv);
      for (const w of r.warnings || []) testBox.appendChild(h('div.warn-box', w));
    } catch (e) {
      clear(testBox);
      testBox.appendChild(errorBox(e));
    }
  }

  // ------------------------------------------------------------------ send
  let jobsInfo = { jobs: [], case: { name: '', solver: '', hasMesh: false, regions: [], meshSteps: [] } };
  const sopt = { remoteName: '', np: '', solver: '', includeMesh: true };
  const ssec = section('Gönder', { cls: 'rmt-send' });
  root.appendChild(ssec);

  function sendBody() {
    return { case: S.case, profile: cur, remoteName: sopt.remoteName || undefined, np: sopt.np || undefined,
      solver: sopt.solver || undefined, includeMesh: jobsInfo.case.hasMesh ? sopt.includeMesh : false };
  }
  async function ensureSaved() {
    if (!cur || dirty) {
      const p = await saveProfile();
      return p.name;
    }
    return cur;
  }

  function drawSend() {
    const b = ssec.body;
    clear(b);
    const c = jobsInfo.case;
    if (!profiles.length && !cur) {
      b.appendChild(h('div.faint', 'Önce yukarıda bir bağlantı profili oluşturup kaydedin.'));
      return;
    }
    const prof = profiles.find((p) => p.name === cur) || f;
    const name = sopt.remoteName || c.name;
    const rdir = `${(prof.workdir || '').replace(/\/+$/, '')}/${name}`;
    const form = h('div.form',
      row('Uzak vaka adı', input(sopt.remoteName, (v) => { sopt.remoteName = v.trim(); drawSend(); }, { placeholder: c.name, cls: 'mono' }),
        'Uzak klasör: çalışma klasörü/ad. Aynı ad yeniden gönderilirse eski içerik silinir (yalnızca myFoam\'ın açtığı klasörlerde).'),
      h('div.faint.mono.rmt-path', rdir),
      row('İşlemci sayısı', input(sopt.np, (v) => { sopt.np = v.trim(); }, { cls: 'num', placeholder: String(prof.np || 1) })),
      row('Çözücü', input(sopt.solver, (v) => { sopt.solver = v.trim(); }, { cls: 'mono', placeholder: c.solver || '' })),
      row('Mesh\'i yükle', c.hasMesh ? toggle(sopt.includeMesh, (v) => { sopt.includeMesh = v; drawSend(); }) : h('span.faint', 'yerel mesh yok'),
        'Kapalıysa mesh uzak makinede vakanın sözlükleriyle üretilir (blockMesh / snappyHexMesh) ve sonuçlarla birlikte indirilir.'));
    b.appendChild(form);
    if (!c.hasMesh || !sopt.includeMesh) {
      b.appendChild(c.meshSteps.length
        ? h('div.info-box', `Mesh uzakta üretilecek: ${c.meshSteps.join(' → ')}`)
        : h('div.warn-box', 'Vakada mesh yok ve mesh üretecek sözlük de yok (blockMeshDict / snappyHexMeshDict).'));
    }
    if (dirty) b.appendChild(h('div.faint', 'Profilde kaydedilmemiş değişiklikler var; göndermeden önce kaydedilir.'));
    b.appendChild(h('div.btn-row',
      btn('Betiği göster', async () => {
        await ensureSaved();
        const r = await api.post('remote/script', sendBody()).catch((e) => { toast(e.message, 'error', 8000); throw e; });
        modal({ title: `${r.remoteDir} · ${SCHED_SHORT[r.scheduler]} · np=${r.np}`, wide: true,
          body: h('div.stack', h('div.faint.mono', r.transport), h('pre.evidence.rmt-script', r.script)) });
      }, { icon: 'file', small: true }),
      btn('Yükle ve başlat', async () => {
        await ensureSaved();
        try {
          const j = await api.post('remote/submit', sendBody());
          emit('job-started', j);
          const res = await trackJob(j);
          await loadJobs();
          if (res.status === 'done') {
            toast('Uzak iş başlatıldı', 'ok');
            if (jobsInfo.jobs[0]) selectJob(jobsInfo.jobs[0].id);
          } else {
            toast(`Uzak çalıştırma başlatılamadı: ${res.error || res.status}`, 'error', 10000);
          }
        } catch (e) {
          clear(sendErr);
          sendErr.appendChild(errorBox(e));
        }
      }, { primary: true, icon: 'upload', small: true, title: 'Vaka dosyalarını yükler ve işi başlatır (sonuçlar, loglar ve processor* yüklenmez)' })));
    const sendErr = h('div');
    b.appendChild(sendErr);
  }

  // ------------------------------------------------------------------ jobs + monitor
  const jsec = section('Uzak işler', { cls: 'rmt-jobs', actions: [iconBtn('refresh', 'Listeyi yenile', () => loadJobs())] });
  const list = h('div.list');
  const mon = h('div.stack.rmt-mon');
  jsec.body.append(list, mon);
  root.appendChild(jsec);
  let selected = null;
  let lastState = {};

  async function loadJobs() {
    try {
      jobsInfo = await api.get('remote/jobs', { case: S.case });
    } catch (e) {
      clear(list);
      list.appendChild(errorBox(e));
      return;
    }
    drawList();
    drawSend();
  }

  function drawList() {
    clear(list);
    if (!jobsInfo.jobs.length) {
      list.appendChild(empty('Bu vaka için uzak iş yok.', 'link'));
      return;
    }
    for (const j of jobsInfo.jobs) {
      const active = ACTIVE.has(j.state);
      const it = h('div.item.rmt-item', { class: selected === j.id ? 'sel' : '' },
        stateBadge(j.state),
        h('div.item-main',
          h('div.item-title', `${SCHED_SHORT[j.scheduler] || j.scheduler} ${j.jobId} · ${j.profile}`),
          h('div.item-sub.mono', `${j.remoteDir} · np ${j.np} · ${ago(j.submitted)}${j.latestTime ? ` · t=${j.latestTime}` : ''}${j.downloaded ? ' · indirildi' : ''}`)),
        iconBtn('refresh', 'Durumu yenile', () => refresh(j.id)),
        active ? iconBtn('stop', 'İptal et', () => cancelJob(j)) : null,
        j.state !== 'superseded' ? iconBtn('download', 'Sonuçları indir', () => downloadDialog(j)) : null,
        iconBtn('trash', 'Kaydı listeden kaldır (uzak dosyalar silinmez)', () => forget(j)));
      it.addEventListener('click', (e) => { if (!e.target.closest('button')) selectJob(j.id); });
      list.appendChild(it);
    }
  }

  function selectJob(id) {
    selected = id;
    drawList();
    clear(mon);
    if (plot) { plot.dispose(); plot = null; }
    const j = jobsInfo.jobs.find((x) => x.id === id);
    if (!j) return;
    const head = h('div.hstack.rmt-mon-head');
    const resBox = h('div.plot-box.rmt-plot');
    const tail = h('pre.evidence.rmt-tail');
    const stepTail = h('pre.evidence.rmt-tail');
    mon.append(head, resBox, h('div.form-heading', 'Çalıştırma günlüğü'), tail, h('div.form-heading', 'Son adımın logu'), stepTail);
    plot = new Plot(resBox, { title: 'Residual (uzak)', xLabel: 'zaman', yLabel: 'residual', logY: true, xIsTime: true });
    mon.parts = { head, tail, stepTail };
    drawHead(j, null);
    refresh(id);
  }

  function drawHead(j, st) {
    const p = mon.parts;
    if (!p) return;
    clear(p.head);
    p.head.append(stateBadge(st ? st.state : j.state), h('b.grow.mono', `${j.remoteDir}`),
      st && st.step ? h('span.faint', `adım: ${st.step}`) : null,
      st && st.latestTime ? h('span.faint', `t=${st.latestTime}`) : null,
      st && st.sched ? h('span.faint', `zamanlayıcı: ${st.sched}`) : null,
      ACTIVE.has(st ? st.state : j.state) ? btn('İptal', () => cancelJob(j), { small: true, danger: true, icon: 'stop' }) : null,
      (st ? st.state : j.state) !== 'superseded' ? btn('İndir', () => downloadDialog(j), { small: true, icon: 'download' }) : null);
  }

  async function refresh(id) {
    clearTimeout(pollTimer);
    if (disposed) return;
    let st;
    try {
      st = await api.post('remote/status', { case: S.case, id });
    } catch (e) {
      if (selected === id && mon.parts) { clear(mon.parts.tail); mon.parts.tail.textContent = (e.message || String(e)) + ((e.data && e.data.hint) ? '\n' + e.data.hint : ''); }
      toast(e.message || String(e), 'error', 6000);
      return;
    }
    if (disposed) return;
    const idx = jobsInfo.jobs.findIndex((x) => x.id === id);
    if (idx >= 0) jobsInfo.jobs[idx] = st.job;
    const prev = lastState[id];
    lastState[id] = st.state;
    drawList();
    if (selected === id && mon.parts) {
      drawHead(st.job, st);
      mon.parts.tail.textContent = st.tail || '';
      mon.parts.stepTail.textContent = st.stepTail || '';
      mon.parts.tail.scrollTop = mon.parts.tail.scrollHeight;
      mon.parts.stepTail.scrollTop = mon.parts.stepTail.scrollHeight;
      const m = st.monitor;
      if (m && plot) {
        const times = m.timeValues || [];
        const xOf = (i) => (times[i] !== undefined ? times[i] : i);
        plot.setSeries(Object.entries(m.res || {}).map(([fld, pts]) => ({ name: fld, x: pts.map((q) => xOf(q[0])), y: pts.map((q) => q[1]) })));
      }
    }
    if (prev && ACTIVE.has(prev) && !ACTIVE.has(st.state)) {
      if (st.state === 'done') toast('Uzak iş bitti: sonuçları indirebilirsiniz', 'ok', 8000);
      else toast(`Uzak iş sona erdi: ${STATE[st.state] ? STATE[st.state][0] : st.state}`, 'warn', 8000);
    }
    if (selected === id && ACTIVE.has(st.state)) pollTimer = setTimeout(() => refresh(id), POLL_MS);
  }

  async function cancelJob(j) {
    if (!await confirmDialog(`Uzak iş ${j.jobId} iptal edilsin mi? (${j.remoteDir})`, { danger: true, ok: 'İptal et' })) return;
    try {
      await api.post('remote/cancel', { case: S.case, id: j.id });
      toast('Uzak iş iptal edildi', 'warn');
    } catch (e) { toast(e.message, 'error', 8000); }
    await loadJobs();
    if (selected === j.id) refresh(j.id);
  }

  async function forget(j) {
    if (!await confirmDialog(`Kayıt listeden kaldırılsın mı? Uzak klasör (${j.remoteDir}) silinmez.`, { ok: 'Kaldır' })) return;
    await api.post('remote/forget', { case: S.case, id: j.id });
    if (selected === j.id) { selected = null; clear(mon); if (plot) { plot.dispose(); plot = null; } }
    await loadJobs();
  }

  function downloadDialog(j) {
    const o = { times: 'latest', mesh: !jobsInfo.case.hasMesh || Boolean(j.meshOnRemote) };
    modal({
      title: 'Sonuçları indir',
      body: h('div.form',
        h('div.faint.mono', j.remoteDir),
        row('Zamanlar', select([['latest', 'Yalnızca son zaman'], ['all', 'Tüm zamanlar']], o.times, (v) => { o.times = v; })),
        row('Mesh', toggle(o.mesh, (v) => { o.mesh = v; }), 'constant/polyMesh (uzakta üretildiyse ya da yerelde yoksa gerekir).'),
        h('div.faint', 'postProcessing ve loglar da indirilir; processor* klasörleri indirilmez. Aynı adlı yerel dosyaların üzerine yazılır (eski çözücü logları log.X.1 olarak saklanır).')),
      actions: [
        { label: 'Vazgeç' },
        { label: 'İndir', primary: true, icon: 'download', onClick: () => { doDownload(j, o); } },
      ],
    });
  }

  async function doDownload(j, o) {
    try {
      const job = await api.post('remote/download', { case: S.case, id: j.id, times: o.times, mesh: o.mesh });
      emit('job-started', job);
      const res = await trackJob(job);
      await refreshSummary();
      await refreshMesh();
      await loadJobs();
      if (res.status === 'done') {
        toast(h('span', 'Sonuçlar indirildi. ', h('a', { href: '#', onclick: (e) => { e.preventDefault(); navigate('results'); } }, 'Sonuçlar paneline git')), 'ok', 8000);
      } else {
        toast(`İndirme başarısız: ${res.error || res.status}`, 'error', 10000);
      }
    } catch (e) { toast(e.message, 'error', 8000); }
  }

  drawProfile();
  drawSend();
  await loadJobs();
  const first = jobsInfo.jobs.find((x) => ACTIVE.has(x.state)) || jobsInfo.jobs[0];
  if (first) selectJob(first.id);

  return () => {
    disposed = true;
    clearTimeout(pollTimer);
    if (plot) plot.dispose();
  };
}
