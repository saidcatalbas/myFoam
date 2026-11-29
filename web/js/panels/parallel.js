// Paralel çalıştırma paneli
import { api } from '../api.js';
import { S, loadDict, setDict, invalidateDicts, runSteps, waitJob, refreshSummary, scope } from '../store.js';
import { h, btn, icon, section, toast, row, input, select, empty } from '../ui.js';
import { bindFields } from '../forms.js';
import { navigate } from '../actions.js';

const F = 'system/decomposeParDict';

export default async function render(root) {
  const sc = scope();
  const d = await loadDict(F, true);
  const nproc = S.env.nproc;
  root.appendChild(h('div.info-box', `Bu makinede ${nproc} mantıksal çekirdek var. Fiziksel çekirdek sayısını aşmamak genellikle en hızlısıdır. `,
    `Her işlemciye en az ~20-50 bin hücre düşmesi verimlidir${S.mesh && S.mesh.nCells ? ` (mevcut mesh: ${S.mesh.nCells.toLocaleString(mfLocale())} hücre → önerilen ≤ ${Math.max(1, Math.min(nproc, Math.round(S.mesh.nCells / 30000)))} işlemci)` : ''}.`));
  if (!d.exists) {
    root.appendChild(empty('decomposeParDict yok.', 'layers', btn('Oluştur', async () => {
      await api.post('template/dict', { case: S.case, kind: 'decomposePar', params: { n: S.env.settings.default_np || 4, method: 'scotch' } });
      invalidateDicts(F);
      navigate('parallel');
    }, { small: true })));
    return;
  }
  const data = d.data;
  const method = data.method || 'scotch';
  const fields = [
    { k: 'numberOfSubdomains', label: 'Alt bölge sayısı', type: 'num' },
    { k: 'method', label: 'Yöntem', type: 'sel', opts: Object.entries(S.catalog.DECOMP_METHODS).map(([k, v]) => [k, `${k} — ${v}`]) },
  ];
  if (method === 'simple' || method === 'hierarchical') {
    const ck = data.coeffs ? 'coeffs' : `${method}Coeffs`;
    fields.push({ k: 'n', path: [ck, 'n'], label: 'n (nx ny nz)', type: 'text', help: 'Çarpımı numberOfSubdomains olmalı, ör. (2 2 1).' },
      { k: 'order', path: [ck, 'order'], label: 'Sıra', type: 'text', when: () => method === 'hierarchical' });
  }
  root.appendChild(section('decomposeParDict', {}, bindFields(F, data, fields, { onChange: () => navigate('parallel') })));
  const sm = S.summary;
  const n = Number(data.numberOfSubdomains) || 1;
  root.appendChild(section('Durum ve işlemler', {},
    h('div.kv', h('span', 'processor klasörleri'), h('span', sm.processors.length ? `${sm.processors.length} (${sm.processors.length === n ? 'uyumlu' : 'UYUMSUZ'})` : 'yok'),
      h('span', 'Ayrıştırılmış zamanlar'), h('span', sm.processorTimes.join(', ') || '—'),
      h('span', 'Birleşik zamanlar'), h('span', sm.times.join(', ') || '—')),
    h('div.btn-row', { style: { marginTop: '8px' } },
      btn('decomposePar -force', async () => { const j = await runSteps([{ app: 'decomposePar', args: ['-force'], np: n }], 'decomposePar'); await waitJob(j.id); await refreshSummary(); navigate('parallel'); }, { small: true, icon: 'layers' }),
      btn('reconstructPar (son zaman)', async () => { const j = await runSteps([{ app: 'reconstructPar', args: ['-latestTime'] }], 'reconstructPar'); await waitJob(j.id); await refreshSummary(); navigate('parallel'); }, { small: true }),
      btn('reconstructPar (tümü)', async () => { const j = await runSteps([{ app: 'reconstructPar' }], 'reconstructPar'); await waitJob(j.id); await refreshSummary(); navigate('parallel'); }, { small: true }),
      btn('reconstructParMesh -constant', () => runSteps([{ app: 'reconstructParMesh', args: ['-constant'] }], 'reconstructParMesh'), { small: true }),
      btn('processor* sil', async () => { await api.post('cases/clean', { case: S.case, what: ['processors'] }); await refreshSummary(); navigate('parallel'); }, { small: true, danger: true }))),
  );
  root.appendChild(h('div.muted', 'Çalıştır panelinde "Paralel" seçildiğinde decomposePar → çözücü (mpirun -np N) → reconstructPar adımları otomatik eklenir ve numberOfSubdomains senkronlanır.'));
  sc.on('job', (j) => { if (j.case === S.case && !['running', 'queued'].includes(j.status)) refreshSummary(); });
  return () => sc.dispose();
}
