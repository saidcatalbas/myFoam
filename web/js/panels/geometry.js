// Geometri paneli: STL/OBJ/VTK yükleme, inceleme, dönüştürme, kenar çıkarma
import { api } from '../api.js';
import { S, refreshSummary, runSteps, waitJob, loadDict, invalidateDicts, scope } from '../store.js';
import { h, btn, icon, iconBtn, section, toast, modal, confirmDialog, input, row, vecInput, fmt, bytes, empty, clear, select, parseVec, menu } from '../ui.js';
import { loadSurface, removeByPrefix, scene } from '../scene.js';
import { navigate } from '../actions.js';

const EXT = ['.stl', '.stla', '.stlb', '.obj', '.vtk', '.vtp', '.gz', '.ftr', '.off', '.nas'];

export default async function render(root, ctx) {
  const sc = scope();
  root.appendChild(uploadBox());
  const listSec = section('Yüzeyler (constant/triSurface)', { actions: [iconBtn('refresh', 'Yenile', () => draw())] });
  const list = h('div.stack');
  listSec.body.appendChild(list);
  root.appendChild(listSec);
  const featSec = section('Kenar özellikleri (surfaceFeatureExtract)', { open: false });
  root.appendChild(featSec);
  root.appendChild(section('Bilgi', { open: false }, h('div.info-box',
    'snappyHexMesh, constant/triSurface içindeki kapalı (su geçirmez) yüzeylerle en iyi çalışır. Çok parçalı ASCII STL dosyalarındaki her "solid" ayrı bir bölge (region) olur ve ayrı yama olarak çıkarılabilir. ',
    'Geometri milimetre biriminde ise "Dönüştür → ölçek 0.001" ile metreye çevirin. OpenFOAM SI birimleri kullanır.')));

  async function draw() {
    await refreshSummary();
    clear(list);
    const files = (S.summary.surfaces || []).filter((f) => !f.endsWith('.eMesh'));
    if (!files.length) list.appendChild(empty('Henüz geometri yok. STL/OBJ dosyası yükleyin.', 'cube'));
    for (const f of files) list.appendChild(await surfaceCard(f));
    drawFeatures(featSec.body);
  }
  await draw();
  sc.on('files-changed', () => draw());
  return () => sc.dispose();

  function uploadBox() {
    const fileInp = h('input', { type: 'file', multiple: true, accept: EXT.join(','), style: { display: 'none' } });
    const drop = h('div.drop', icon('upload', 22), h('div', h('b', 'STL / OBJ / VTK sürükleyin'), ' ya da tıklayıp seçin'),
      h('div.faint', 'constant/triSurface/ içine kopyalanır'), fileInp);
    const prog = h('div.progress', { style: { display: 'none' } }, h('div', { style: { width: '0%' } }));
    drop.addEventListener('click', () => fileInp.click());
    drop.addEventListener('dragover', (e) => { e.preventDefault(); drop.classList.add('over'); });
    drop.addEventListener('dragleave', () => drop.classList.remove('over'));
    drop.addEventListener('drop', (e) => { e.preventDefault(); drop.classList.remove('over'); upload([...e.dataTransfer.files]); });
    fileInp.addEventListener('change', () => upload([...fileInp.files]));
    async function upload(files) {
      prog.style.display = 'block';
      for (const f of files) {
        const name = f.name.replace(/[^\w.\-]+/g, '_');
        try {
          const r = await api.upload(S.case, 'constant/triSurface/' + name, f, (p) => { prog.firstChild.style.width = (p * 100).toFixed(0) + '%'; });
          if (r.surfaceError) toast(`${name}: okunamadı (${r.surfaceError})`, 'warn');
          else toast(`${name} yüklendi (${r.surface ? r.surface.nTriangles + ' üçgen' : bytes(r.size)})`, 'ok');
          if (r.surface) unitHint(name, r.surface);
        } catch (e) { toast(`${name}: ${e.message}`, 'error'); }
      }
      prog.style.display = 'none';
      await draw();
    }
    return h('div.stack', drop, prog,
      h('div.btn-row', h('span.muted', 'CAD programınız yok mu?'),
        btn('CAD panelinde çiz', () => navigate('cad'), { small: true, icon: 'cad', title: 'Kutu, silindir, küre… ve boolean işlemleriyle geometri oluşturup buraya kaydedin' })));
  }
}

function unitHint(name, info) {
  const size = Math.max(...info.size);
  if (size > 50) {
    toast(`${name}: boyut ${fmt(size)} — milimetre olabilir. Dönüştür → ölçek 0.001 ile metreye çevirin.`, 'warn', 9000);
  }
}

async function surfaceCard(f) {
  const path = 'constant/triSurface/' + f;
  const card = h('div.card');
  const head = h('div.card-head', icon('cube', 16), h('span.card-title', f));
  const body = h('div.stack');
  card.append(head, body);
  let info = null;
  try {
    info = await api.get('surface/info', { case: S.case, path });
  } catch (e) {
    body.appendChild(h('div.warn-box', 'Okunamadı: ' + e.message));
    head.appendChild(iconBtn('trash', 'Sil', () => delSurface(f)));
    return card;
  }
  const shown = scene.v.ids('geometry').some((id) => id.startsWith(`surf:${path}:`));
  head.append(
    info.closed ? h('span.badge.ok', 'kapalı')
      : info.multiRegion && !info.openEdges ? h('span.badge.ok', { title: 'Çok bölgeli CAD yüzeyi: bölge arayüzlerinin kenarlarında üç yüz birleşir (beklenen); açık kenar yok' }, 'çok bölgeli, kapalı')
        : h('span.badge.warn', { title: `${info.openEdges} açık kenar, ${info.nonManifoldEdges} manifold olmayan kenar` }, 'açık'),
    iconBtn(shown ? 'eye' : 'eyeOff', 'Göster/gizle', async (e) => {
      const el = e.currentTarget;
      if (scene.v.ids('geometry').some((id) => id.startsWith(`surf:${path}:`))) { removeByPrefix(`surf:${path}:`); el.replaceChildren(icon('eyeOff', 16)); } else { await loadSurface(path); scene.v.fitView(); el.replaceChildren(icon('eye', 16)); }
    }),
    // çok bölgeli CAD yüzeyi: bölge noktaları ve kalınlıklar vakada kayıtlı; dosya yerinde dönüştürülürse onlarla uyuşmaz
    iconBtn('dots', 'İşlemler', (e) => menu(e.currentTarget, [
      info.multiRegion ? null : { label: 'Dönüştür (ölçek/öteleme/döndürme)…', icon: 'arrow', onClick: () => transformDialog(f, info) },
      { label: 'surfaceCheck çalıştır', icon: 'check', onClick: () => runSteps([{ app: 'surfaceCheck', args: [path] }], `surfaceCheck ${f}`) },
      { label: 'Bölgelere ayır (surfaceSplitByPatch)', onClick: () => runSteps([{ app: 'surfaceSplitByPatch', args: [path] }], 'surfaceSplitByPatch') },
      info.multiRegion ? null : { label: 'Yönlendirmeyi düzelt (surfaceOrient)', onClick: async () => { await backup(path); runSteps([{ app: 'surfaceOrient', args: [path, path, '(1e6 1e6 1e6)'] }], 'surfaceOrient'); } },
      info.multiRegion ? null : { label: 'Temizle (surfaceClean)', onClick: async () => { await backup(path); runSteps([{ app: 'surfaceClean', args: [path, '1e-8', '1e-8', path] }], 'surfaceClean'); } },
      { label: 'Geri al (son yedek)', icon: 'undo', onClick: () => undoLast(f) },
      { label: 'İndir', icon: 'download', onClick: () => window.open(api.downloadUrl(S.case, path)) },
      '-',
      { label: 'Sil', icon: 'trash', danger: true, onClick: () => delSurface(f) },
    ].filter(Boolean))),
  );
  const [mn, mx] = info.bounds;
  body.appendChild(h('div.kv',
    h('span', 'Üçgen / nokta'), h('span', `${info.nTriangles.toLocaleString(mfLocale())} / ${info.nPoints.toLocaleString(mfLocale())}`),
    h('span', 'Sınır kutusu'), h('span', `(${mn.map((x) => fmt(x)).join(' ')}) – (${mx.map((x) => fmt(x)).join(' ')})`),
    h('span', 'Boyut'), h('span', info.size.map((x) => fmt(x)).join(' × ') + ' m'),
    h('span', 'Alan / hacim'), h('span', `${fmt(info.area)} m² / ${info.volume != null ? fmt(info.volume) + ' m³' : '— (açık yüzey)'}`),
    h('span', 'Bölgeler'), h('span', info.regions.map((r) => `${r.name} (${r.nTriangles})`).join(', ')),
  ));
  const inverted = info.inverted === true || (typeof info.signedVolume === 'number' && info.signedVolume < 0);
  if (inverted) body.appendChild(h('div.warn-box', 'Normaller içe bakıyor — Yönlendirmeyi düzelt. ',
    btn('Yönlendirmeyi düzelt', async () => { await backup(path); const j = await runSteps([{ app: 'surfaceOrient', args: [path, path, '(1e6 1e6 1e6)'] }], 'surfaceOrient'); await waitJob(j.id); navigate('geometry'); }, { small: true })));
  body.appendChild(info.multiRegion ? h('div.kv.geo-unit', h('span', 'Birim'), h('span.hstack', h('span', 'metre (OpenFOAM SI)')),
    h('span', ''), h('span.faint', 'Bu dosya CAD panelinden çok bölgeli olarak yazıldı; bölge noktaları ve kalınlıklar modelle birlikte vakada kayıtlıdır. Ölçek, konum ya da birim değişecekse dosyayı burada dönüştürmeyin: CAD panelinde düzeltip ("Model birimi", gövde konumları) yeniden dışa aktarın. ',
      btn('CAD paneli', () => navigate('cad'), { small: true, icon: 'cad' }))) : unitRow(f, info));
  if (!info.closed && !(info.multiRegion && !info.openEdges)) body.appendChild(h('div.warn-box', `Yüzey kapalı değil: ${info.openEdges} açık kenar, ${info.nonManifoldEdges} manifold olmayan kenar. `,
    'snappyHexMesh "inside/outside" bölge inceltmesi ve locationInMesh için kapalı yüzey gerekir. CAD tarafında boşlukları kapatın.'));
  return card;
}

async function delSurface(f) {
  if (!await confirmDialog(`${f} silinsin mi?`, { danger: true, ok: 'Sil' })) return;
  await api.post('file/delete', { case: S.case, path: 'constant/triSurface/' + f });
  removeByPrefix(`surf:constant/triSurface/${f}:`);
  toast('Silindi', 'ok');
  navigate('geometry');
}

function transformDialog(f, info) {
  const st = { scale: '(1 1 1)', translate: '(0 0 0)', rollPitchYaw: '(0 0 0)', centre: false };
  const [mn, mx] = info.bounds;
  const body = h('div.form',
    row('Ölçek (sx sy sz)', vecInput(st.scale, (v) => { st.scale = v; }), 'mm → m için 0.001'),
    row('Öteleme', vecInput(st.translate, (v) => { st.translate = v; }), null, { unit: 'm' }),
    row('Döndürme (roll pitch yaw)', vecInput(st.rollPitchYaw, (v) => { st.rollPitchYaw = v; }), 'Derece cinsinden x, y, z eksenleri etrafında', { unit: '°' }),
    h('div.btn-row',
      btn('Merkezi orijine taşı', () => {
        const c = mn.map((a, i) => -(a + mx[i]) / 2);
        st.translate = `(${c.map((x) => +x.toPrecision(8)).join(' ')})`;
        toast(`Öteleme = ${st.translate}`, 'info');
      }, { small: true }),
      btn('Tabanı z=0\'a oturt', () => { st.translate = `(0 0 ${-mn[2]})`; toast(`Öteleme = ${st.translate}`, 'info'); }, { small: true })),
    h('div.muted', 'İşlem sırası: ölçek → döndürme → öteleme. Dosya yerinde değiştirilir.'),
  );
  modal({ title: `Dönüştür: ${f}`, body, actions: [{ label: 'Vazgeç' }, { label: 'Uygula', primary: true, onClick: () => doTransform(f, st) }] });
}

/** Birim satırı: boyut her zaman metre kabul edilir; mm / cm / inç → m dönüştürme düğmeleri + yumuşak ipucu. */
function unitRow(f, info) {
  const size = Math.max(...info.size);
  let hint = null;
  if (size > 50) hint = `Boyut ${fmt(size)}: büyük olasılıkla milimetre. "mm → m" ile çevirin.`;
  else if (size > 0 && size < 1e-3) hint = `En büyük boyut ${fmt(size)} m (çok küçük): dosya zaten metreye çevrilmiş olabilir.`;
  const conv = (label, k) => btn(label, async () => {
    if (!await confirmDialog(`${f} dosyasının tüm boyutları ×${k} ile ölçeklensin mi? (öncesinde yedeklenir; "Geri al (son yedek)" ile dönülür)`, { ok: 'Ölçekle' })) return;
    doTransform(f, { scale: `(${k} ${k} ${k})` });
  }, { small: true, ghost: size < 5 && size > 1e-3 });
  return h('div.kv.geo-unit',
    h('span', 'Birim'), h('span.hstack', h('span', 'metre (OpenFOAM SI)'), conv('mm → m', 0.001), conv('cm → m', 0.01), conv('inç → m', 0.0254)),
    hint ? h('span', '') : null, hint ? h('span.faint', hint) : null);
}

async function backup(path) {
  try { await api.post('surface/backup', { case: S.case, path }); } catch (e) { toast('Yedek alınamadı: ' + e.message, 'warn'); }
}

async function undoLast(f) {
  const path = 'constant/triSurface/' + f;
  try {
    const r = await api.get('history', { case: S.case, path });
    if (!r.versions.length) { toast('Geri alınacak yedek yok', 'info'); return; }
    await api.post('history/restore', { case: S.case, path, id: r.versions[0].id });
    removeByPrefix(`surf:${path}:`);
    toast('Son yedek geri yüklendi (tekrar basarsanız işlem öncesine döner)', 'ok', 4000);
    navigate('geometry');
  } catch (e) { toast(e.message, 'error'); }
}

async function doTransform(f, st) {
  const path = 'constant/triSurface/' + f;
  const isId = (v, d) => !v || parseVec(v).every((x) => +x === d);
  // surfaceTransformPoints tek çağrıda -translate'i ölçekten ÖNCE uygular (denendi: (x+t)*s); bu yüzden birden çok işlem
  // varken sırayla (ölçek → döndürme → öteleme) ama TEK iş olarak çalıştırılır. Başlamadan önce dosya yedeklenir.
  const steps = [];
  if (!isId(st.scale, 1)) steps.push({ app: 'surfaceTransformPoints', args: ['-scale', st.scale, path, path], name: 'ölçek' });
  if (st.rollPitchYaw && !isId(st.rollPitchYaw, 0)) steps.push({ app: 'surfaceTransformPoints', args: ['-rollPitchYaw', st.rollPitchYaw, path, path], name: 'döndür' });
  if (!isId(st.translate, 0)) steps.push({ app: 'surfaceTransformPoints', args: ['-translate', st.translate, path, path], name: 'ötele' });
  if (!steps.length) { toast('Değişiklik yok', 'info'); return; }
  await backup(path);
  const j = await runSteps(steps, `Dönüştür ${f}`);
  const r = await waitJob(j.id);
  if (r.status === 'done') {
    toast('Dönüştürüldü (yedek alındı: İşlemler → Geri al)', 'ok');
    if (scene.v.ids('geometry').some((id) => id.startsWith(`surf:${path}:`))) await loadSurface(path);
    navigate('geometry');
  }
}

async function drawFeatures(host) {
  clear(host);
  const files = (S.summary.surfaces || []).filter((f) => !f.endsWith('.eMesh') && EXT.some((e) => f.toLowerCase().endsWith(e)));
  const emesh = (S.summary.surfaces || []).filter((f) => f.endsWith('.eMesh'));
  const d = await loadDict('system/surfaceFeatureExtractDict', true);
  const data = d.exists ? d.data : {};
  let angle = '150';
  for (const v of Object.values(data || {})) if (v && v.includedAngle) angle = v.includedAngle;
  const angInp = input(angle, (v) => { angle = v; }, { cls: 'num' });
  host.append(
    h('div.muted', 'Keskin kenarlar (yüzey normalleri arasındaki açı > 180° − includedAngle) .eMesh dosyasına çıkarılır; snappy bunları "features" ile yakalar.'),
    row('includedAngle', angInp, '150: 30°\'den keskin kenarlar. Daha küçük açı → daha az kenar.', { unit: '°' }),
    h('div.btn-row',
      btn('Sözlüğü oluştur ve çalıştır', async () => {
        if (!files.length) { toast('Önce geometri yükleyin', 'warn'); return; }
        await api.post('template/dict', { case: S.case, kind: 'surfaceFeatureExtract', params: { files, angle: Number(angle) || 150 } });
        invalidateDicts('system/surfaceFeatureExtractDict');
        const j = await runSteps([{ app: 'surfaceFeatureExtract' }], 'surfaceFeatureExtract');
        const r = await waitJob(j.id);
        if (r.status === 'done') { await refreshSummary(); drawFeatures(host); }
      }, { icon: 'play', primary: true, small: true }),
      d.exists ? btn('Sözlüğü düzenle', () => navigate('files', { file: 'system/surfaceFeatureExtractDict' }), { small: true, icon: 'file' }) : null),
  );
  if (emesh.length) {
    host.appendChild(h('div.form-heading', 'Çıkarılan kenarlar'));
    for (const e of emesh) {
      const p = 'constant/triSurface/' + e;
      host.appendChild(h('div.hstack', icon('link', 14), h('span.grow.mono', e),
        btn('Göster', () => loadSurface(p), { small: true, icon: 'eye' })));
    }
  }
}
