// Sonuçlar → Parçacıklar: Lagrangian bulutlarını (MPPICFoam, DPMFoam, kinematicParcelFoam, sprayFoam …) 3B görünümde
// nokta olarak gösterir; renk = çap d, hız |U| ya da bulutun başka bir alanı. Veri: GET /api/mphys/particles (ext_mphys.py).
// Renk ölçeği görüntüleyicide ortak olduğundan, parçacıklar renkliyken sınır yüzeyleri (varsayılan) yarı saydam ve düz
// renge alınır; panelden çıkınca noktalar kaldırılır ve sınırların saydamlığı/renklendirmesi geri yüklenir.
import { api } from '../api.js';
import { S, on } from '../store.js';
import { h, section, row, select, toggle, input, fmt } from '../ui.js';
import { scene, refreshTree } from '../scene.js';

const P = { on: true, cloud: '', color: 'd', size: 4, bounds: 'transparent', max: 200000 };   // panel ziyaretleri arasında kalır
const ID_PREFIX = 'particles:';
const LABELS = { d: ['Çap d', 'm'], U: ['Hız |U|', 'm/s'], T: ['Sıcaklık T', 'K'], age: ['Yaş', 's'], rho: ['Yoğunluk ρ', 'kg/m³'],
  nParticle: ['Parsel başına parçacık', ''], Cp: ['Özgül ısı Cp', 'J/(kg·K)'], mass0: ['İlk kütle', 'kg'], tTurb: ['Türbülans zamanı', 's'],
  UTurb: ['Türbülans hızı', 'm/s'], dTarget: ['Hedef çap', 'm'], typeId: ['Tip no', ''], active: ['Etkin', ''] };
const SKIP = new Set(['origId', 'origProcId']);

const label = (f) => (LABELS[f] ? LABELS[f][0] : f);
const unit = (f) => (LABELS[f] ? LABELS[f][1] : '');
let instances = 0;

/**
 * The "Parçacıklar" section of the Results panel, or null when the case has no Lagrangian solver and no cloud output.
 * @param {{st: object, times?: string[]}} ctx  st = scene.state (its .time follows the Results time selector)
 */
export async function particlesSection(ctx = {}) {
  const st = ctx.st || scene.state;
  let info;
  try { info = await api.get('mphys/info', { case: S.case }); } catch { return null; }
  const cloudTimes = info.clouds || {};
  const tList = Object.keys(cloudTimes).sort((a, b) => Number(a) - Number(b));   // integer-like keys come first in JS objects
  if (info.family !== 'lagrangian' && !tList.length) return null;

  const sec = section('Parçacıklar', { open: true, id: 'particles' });
  const status = h('div.muted.mphys-pstatus');
  const stats = h('div.mphys-pstats');
  const cloudSlot = h('span');
  const colorSlot = h('span');
  let meta = null;
  let lastKey = '';
  let busy = false;
  let pending = false;
  const saved = new Map();    // patch id -> {opacity, colorBy} before we changed it
  const tag = `@${++instances}`;   // a re-rendered panel must not remove the points of its successor
  const mine = () => scene.v.ids().filter((id) => id.startsWith(ID_PREFIX) && id.endsWith(tag));
  const removePoints = () => { for (const id of mine()) scene.v.remove(id); };

  const allClouds = () => [...new Set(Object.values(cloudTimes).flat())];
  const drawCloudSel = () => {
    const names = (meta && meta.clouds && meta.clouds.length) ? meta.clouds : allClouds();
    cloudSlot.replaceChildren(names.length > 1
      ? select(names, P.cloud || names[0], (v) => { P.cloud = v; reload(); })
      : h('span.mono', names[0] || '—'));
  };
  const drawColorSel = () => {
    const fl = ((meta && meta.fields) || []).filter((f) => !SKIP.has(f.name));
    const names = fl.map((f) => f.name);
    const opts = [];
    for (const f of ['d', 'U']) if (names.includes(f) || !names.length) opts.push([f, label(f)]);
    for (const f of fl) if (f.name !== 'd' && f.name !== 'U') opts.push([f.name, label(f.name) + (f.ncomp > 1 ? ' (büyüklük)' : '')]);
    opts.push(['', 'Düz renk']);
    colorSlot.replaceChildren(select(opts, P.color, (v) => { P.color = v; reload(); }));
  };

  // ---- boundary surfaces while particles are shown (one global colour range in the viewer)
  const patchIds = () => scene.v.ids('patches');
  const styleBounds = () => {
    if (!mine().length || P.bounds === 'keep') { restoreBounds(); return; }
    const coloured = Boolean(P.color && meta && meta.field);
    for (const id of patchIds()) {
      const o = scene.v.get(id);
      if (!o) continue;
      const prev = saved.get(id);
      // a reloaded boundary (time/field change) brings a fresh colorBy but inherits our opacity
      saved.set(id, { opacity: prev ? prev.opacity : o.opacity, colorBy: o.colorBy === 'solid' && prev ? prev.colorBy : o.colorBy });
      scene.v.setOpacity(id, Math.min(o.opacity, 0.25));
      if (coloured) scene.v.setColorBy(id, 'solid');
    }
    if (coloured) {
      const [lab, u] = [label(meta.field), unit(meta.field)];
      scene.v.setScalarRange(null);
      scene.v.setLegend({ title: `Parçacık: ${lab}${u ? ` [${u}]` : ''}  (t=${meta.time})`, visible: true });
    }
  };
  const restoreBounds = () => {
    for (const [id, s] of saved) {
      if (!scene.v.has(id)) continue;
      scene.v.setOpacity(id, s.opacity);
      scene.v.setColorBy(id, s.colorBy);
    }
    saved.clear();
  };

  const draw = (pkg) => {
    removePoints();
    meta = pkg.meta;
    const o = pkg.objects && pkg.objects[0];
    if (o && P.on) {
      scene.v.addPoints(ID_PREFIX + o.name + tag, { positions: o.positions, scalars: P.color && o.scalars ? o.scalars : undefined, size: P.size,
        color: [0.95, 0.55, 0.15], name: `Parçacıklar · ${o.name}`, group: 'post', pickable: false,
        colorBy: P.color && o.scalars ? 'auto' : 'solid' });
    }
    if (!o || !P.color || !meta.field) restoreBoundsColorOnly();
    styleBounds();
    refreshTree();
    drawCloudSel();
    drawColorSel();
    showStats();
  };
  // particles in solid colour: give the patches their colouring back but keep them see-through
  const restoreBoundsColorOnly = () => {
    for (const [id, s] of saved) if (scene.v.has(id)) scene.v.setColorBy(id, s.colorBy);
  };

  const showStats = () => {
    const m = meta || {};
    const s = m.stats || {};
    if (!m.cloud) {
      const near = tList.length ? ` Parçacık olan zamanlar: ${tList.length} (ilk t=${tList[0]}, son t=${tList[tList.length - 1]}).` : ' Henüz parçacık çıktısı yok — çözücüyü çalıştırın.';
      status.textContent = `t=${m.time ?? st.time} zamanında parçacık yok.${near}`;
      stats.replaceChildren();
      return;
    }
    status.textContent = m.approx ? 'Konumlar hücre merkezlerinden (yaklaşık): bu zamanda yalnızca "coordinates" dosyası var.' : '';
    const kv = (k, v) => h('div.mphys-kv', h('span.muted', k), h('b.mono', v));
    stats.replaceChildren(...[
      kv('Parsel', `${s.n ?? 0}${m.n < m.nTotal ? ` (gösterilen ${m.n})` : ''}`),
      s.dMean !== undefined ? kv('d ort.', `${fmt(s.dMean * 1e6, 4)} µm`) : null,
      s.dMin !== undefined ? kv('d min–maks', `${fmt(s.dMin * 1e6, 3)} – ${fmt(s.dMax * 1e6, 3)} µm`) : null,
      s.UMean !== undefined ? kv('|U| ort. / maks', `${fmt(s.UMean, 3)} / ${fmt(s.UMax, 3)} m/s`) : null,
      m.field && m.range ? kv(`${label(m.field)} aralığı`, `${fmt(m.range[0], 4)} – ${fmt(m.range[1], 4)}${unit(m.field) ? ' ' + unit(m.field) : ''}`) : null,
      m.fieldError ? h('div.warn-box', m.fieldError) : null,
    ].filter(Boolean));
  };

  async function load() {
    if (!P.on) { removePoints(); restoreBounds(); refreshTree(); status.textContent = 'Kapalı.'; stats.replaceChildren(); return; }
    const t = st.time;
    lastKey = `${t}|${P.cloud}|${P.color}|${P.max}`;
    const pkg = await api.get('mphys/particles', { case: S.case, time: t, cloud: P.cloud, color: P.color, max: P.max });
    if (dead) return;
    draw(pkg);
  }
  async function reload() {
    if (busy) { pending = true; return; }
    busy = true;
    try {
      do { pending = false; await load(); } while (pending);
    } catch (e) {
      status.textContent = 'Parçacıklar yüklenemedi: ' + e.message;
    } finally { busy = false; }
  }

  sec.body.append(h('div.form',
    row('Parçacıkları göster', toggle(P.on, (v) => { P.on = v; reload(); })),
    row('Bulut', cloudSlot),
    row('Renk', colorSlot, 'Çap d ya da hız |U| ile renklendirme; "Düz renk" turuncu noktalar çizer ve sınır yüzeylerinin renklerini korur.'),
    row('Nokta boyutu', input(String(P.size), (v) => {
      P.size = Math.max(1, Math.min(30, +v || 4));
      for (const id of mine()) scene.v.setPointSize(id, P.size);
    }, { cls: 'num' }), 'Ekran pikseli.', { unit: 'px' }),
    row('Sınır yüzeyleri', select([['transparent', 'Yarı saydam, düz renk'], ['keep', 'Değiştirme (ortak renk ölçeği)']], P.bounds,
      (v) => { P.bounds = v; if (v === 'keep') restoreBounds(); styleBounds(); }),
    'Görüntüleyicide tek renk ölçeği var: parçacıklar renkliyken sınırlar düz renge alınır. Yalnızca parçacıkları görmek için yukarıda Görünüm → Boş seçin.'),
    row('En çok nokta', input(String(P.max), (v) => { P.max = Math.max(100, Math.min(2000000, Math.round(+v) || 200000)); reload(); }, { cls: 'num' }),
      'Daha çok parsel varsa eşit aralıklı bir alt küme gösterilir.'),
  ), status, stats);
  drawCloudSel();
  drawColorSel();

  // follow the Results time selector / animation; re-style reloaded boundaries; clean up when the panel goes away
  let timer = null;
  let dead = false;
  const offs = [];
  const cleanup = () => {
    if (dead) return;
    dead = true;
    clearInterval(timer);
    offs.forEach((f) => f());
    offs.length = 0;
    removePoints();
    restoreBounds();
    refreshTree();
  };
  offs.push(on('scene-boundary', () => { if (sec.isConnected) setTimeout(styleBounds, 0); }));
  offs.push(on('panel', (id) => { if (id !== 'results' || !sec.isConnected) cleanup(); }));
  offs.push(on('case', cleanup));
  timer = setInterval(() => {
    if (!sec.isConnected) { cleanup(); return; }
    if (P.on && `${st.time}|${P.cloud}|${P.color}|${P.max}` !== lastKey) reload();
    // the Results view switch ("Boş") hides the legend without a boundary reload: show the particle legend again
    else if (P.on && meta && meta.field && P.bounds !== 'keep' && mine().length && scene.v._legend && !scene.v._legend.visible) styleBounds();
  }, 400);
  reload();
  return sec;
}
