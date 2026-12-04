// Extra sections of the Results panel: animation export (GIF / WebM), wall distribution along a cut (Cp, Cf) and
// signal spectrum (FFT). spectrumDialog() is also opened from the Plots panel.
// ctx: { st (scene.state), times, getFields(), update(), multi, region(), setView(v) }
import { api } from '../api.js';
import { S, regions } from '../store.js';
import { h, btn, section, row, input, select, toggle, vecInput, parseVec, clear, fmt, toast, modal } from '../ui.js';
import { Plot } from '../plot.js';
import { scene, refreshTree } from '../scene.js';
import { GifEncoder } from '../gif.js';

/** Details of the last animation export (read by UI checks): {kind, frames, size, width, height, bytes}. */
export const lastExport = {};

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const caseName = () => (S.summary && S.summary.name) || 'case';
const fileSafe = (s) => String(s).replace(/[^\w.-]+/g, '_');

function download(blob, name) {
  const url = URL.createObjectURL(blob);
  const a = h('a', { href: url, download: name, style: { display: 'none' } });
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 60000);
}

function blobToDataURL(blob) {
  return new Promise((resolve, reject) => {
    const fr = new FileReader();
    fr.onload = () => resolve(fr.result);
    fr.onerror = () => reject(fr.error);
    fr.readAsDataURL(blob);
  });
}

/** Store a PNG (Blob) as a report image of the open case. */
export async function addReportImage(blob, caption, kind = 'plot') {
  const data = await blobToDataURL(blob);
  const r = await api.post('report/image', { case: S.case, data, caption, kind });
  toast('Rapor görüntülerine eklendi', 'ok', 2500);
  return r;
}

export async function extraSections(ctx) {
  return [reportViewSection(ctx), animationSection(ctx), cutSection(ctx), signalSection()];
}

// =====================================================================================================
// current 3D view -> report image
// =====================================================================================================
function reportViewSection(ctx) {
  const sec = section('Rapor görüntüsü', { open: false });
  const cap = input('', null, { placeholder: 'açıklama (boşsa alan ve zaman yazılır)' });
  const add = async () => {
    const v = scene.v;
    if (!v.ids().some((id) => { const o = v.get(id); return o && o.visible; })) { toast('3B görünüm boş: önce Mesh veya Sonuç görünümünü seçin', 'warn'); return; }
    const blob = await v.screenshot({ scale: 1.5 });
    const st = ctx.st;
    const coloured = v.ids().some((id) => { const o = v.get(id); return o && o.visible && (o.activeColorBy === 'point' || o.activeColorBy === 'cell'); });
    const auto = coloured && st.field ? `${st.field}${st.comp && st.comp !== 'mag' ? ' (' + st.comp + ')' : ''}, t = ${st.time}` : `3B görünüm, t = ${st.time}`;
    await addReportImage(blob, cap.value.trim() || auto, 'view');
    cap.value = '';
  };
  sec.body.append(h('div.hstack.rep-add', cap, btn('Görünümü rapora ekle', add, { small: true, primary: true, icon: 'camera' })),
    h('div.muted', 'Rapor panelindeki "Görüntüler" bölümüne eklenir (renk ölçeği dahil).'));
  return sec;
}

// =====================================================================================================
// animation export
// =====================================================================================================
function animationSection(ctx) {
  const sec = section('Animasyon dışa aktar (GIF / WebM)', { open: false });
  const times = ctx.times || [];
  const A = { from: times[0], to: times[times.length - 1], step: 1, fps: 5, width: 'view', format: 'gif', loop: true };
  const canWebm = typeof MediaRecorder !== 'undefined' && !!HTMLCanvasElement.prototype.captureStream;
  const prog = h('progress', { max: 1, value: 0, class: 'rep-progress' });
  const progText = h('span.muted');
  const progRow = h('div.hstack.rep-prog', { style: { display: 'none' } }, prog, progText);
  let cancel = false;
  const cancelBtn = btn('İptal', () => { cancel = true; }, { small: true, danger: true, icon: 'x' });
  cancelBtn.style.display = 'none';
  const nFrames = () => {
    const i0 = times.indexOf(A.from), i1 = times.indexOf(A.to);
    return i0 < 0 || i1 < 0 ? 0 : Math.floor(Math.abs(i1 - i0) / Math.max(1, A.step)) + 1;
  };
  const count = h('span.muted.rep-count');
  const recount = () => { count.textContent = `${nFrames()} kare`; };
  const run = async () => {
    if (times.length < 1) { toast('Zaman dizini yok', 'warn'); return; }
    cancel = false;
    progRow.style.display = '';
    cancelBtn.style.display = '';
    try {
      const r = await exportAnimation(ctx, A, (i, n, txt) => { prog.max = n; prog.value = i; progText.textContent = txt; }, () => cancel);
      if (r) {
        download(r.blob, r.name);
        toast(`Dışa aktarıldı: ${r.name} (${r.frames} kare)`, 'ok');
      } else toast('İptal edildi', 'warn');
    } finally {
      progRow.style.display = 'none';
      cancelBtn.style.display = 'none';
    }
  };
  const timeOpts = times.map((t) => [t, t]);
  sec.body.append(h('div.form',
    row('Başlangıç zamanı', select(timeOpts, A.from, (v) => { A.from = v; recount(); })),
    row('Bitiş zamanı', select(timeOpts, A.to, (v) => { A.to = v; recount(); })),
    row('Her n. zaman', h('span.hstack', input(String(A.step), (v) => { A.step = Math.max(1, Math.round(+v) || 1); recount(); }, { cls: 'num' }), count)),
    row('Kare hızı', input(String(A.fps), (v) => { A.fps = Math.min(60, Math.max(0.2, +v || 5)); }, { cls: 'num' }), null, { unit: 'fps' }),
    row('Genişlik', select([['view', 'Görünüm boyutu'], ['640', '640 px'], ['960', '960 px'], ['1280', '1280 px'], ['1920', '1920 px']], A.width, (v) => { A.width = v; })),
    row('Biçim', select([['gif', 'GIF (animasyonlu)'], ...(canWebm ? [['webm', 'WebM video']] : [])], A.format, (v) => { A.format = v; })),
    row('Sürekli döngü (GIF)', toggle(A.loop, (v) => { A.loop = v; })),
  ),
  h('div.muted', 'Her kare, Sonuçlar görünümünün (alan, kesit, oklar, renk ölçeği) o zamandaki hâlidir. Renk aralığı otomatikse her karede değişir; sabit tutmak için Gösterim → Renk aralığını elle girin.'),
  h('div.btn-row.end', progRow, cancelBtn, btn('Dışa aktar', run, { primary: true, small: true, icon: 'download' })));
  recount();
  return sec;
}

const WEBM_TYPES = ['video/webm;codecs=vp9', 'video/webm;codecs=vp8', 'video/webm'];

/** Number of encoded frames (SimpleBlock / BlockGroup elements) in a WebM. MediaRecorder writes the Segment and its
 *  Clusters with "unknown size", so those two are entered and everything else is skipped by its size. */
export function webmFrameCount(b) {
  let i = 0, n = 0;
  const vint = (keepMarker) => {
    const x = b[i];
    let len = 1, m = 0x80;
    while (len <= 8 && !(x & m)) { len++; m >>= 1; }
    if (len > 8 || i + len > b.length) return null;
    let v = keepMarker ? x : x & (m - 1), allOnes = (x & (m - 1)) === m - 1;
    for (let k = 1; k < len; k++) { v = v * 256 + b[i + k]; if (b[i + k] !== 0xff) allOnes = false; }
    i += len;
    return { v, unknown: !keepMarker && allOnes };
  };
  while (i < b.length) {
    const id = vint(true), size = id && vint(false);
    if (!size) break;
    if (id.v === 0x18538067 || id.v === 0x1f43b675) continue;  // Segment, Cluster: children follow
    if (id.v === 0xa3 || id.v === 0xa0) n++;                   // SimpleBlock, BlockGroup
    if (size.unknown) break;
    i += size.v;
  }
  return n;
}

/** The browser's video encoder can take a few seconds to start on its first use in a new profile, and frames that
 *  arrive meanwhile are silently dropped. Record a tiny stream until a frame really comes out (or `ms` passes). */
async function warmUpEncoder(mime, ms = 10000) {
  const c = document.createElement('canvas');
  c.width = c.height = 64;
  const g = c.getContext('2d');
  const stream = c.captureStream(0), track = stream.getVideoTracks()[0];
  const rec = new MediaRecorder(stream, mime ? { mimeType: mime } : undefined);
  const chunks = [];
  let got = null;
  rec.ondataavailable = (e) => { if (e.data && e.data.size) chunks.push(e.data); if (got) got(); };
  rec.start();
  const t0 = performance.now();
  try {
    for (let k = 0; performance.now() - t0 < ms; k++) {
      g.fillStyle = k % 2 ? '#000' : '#fff';
      g.fillRect(0, 0, 64, 64);
      track.requestFrame();
      await sleep(100);
      await new Promise((r) => { got = r; rec.requestData(); setTimeout(r, 500); });
      got = null;
      if (webmFrameCount(new Uint8Array(await new Blob(chunks).arrayBuffer())) > 0) return true;
    }
    return false;
  } finally {
    if (rec.state !== 'inactive') rec.stop();
    track.stop();
  }
}

/** Render the selected times one by one and encode them. Returns {blob, name, frames} or null when cancelled. */
export async function exportAnimation(ctx, A, onProgress = () => {}, cancelled = () => false) {
  const times = ctx.times;
  let i0 = times.indexOf(A.from), i1 = times.indexOf(A.to);
  if (i0 < 0) i0 = 0;
  if (i1 < 0) i1 = times.length - 1;
  const dir = i1 >= i0 ? 1 : -1;
  const list = [];
  for (let i = i0; dir > 0 ? i <= i1 : i >= i1; i += dir * Math.max(1, A.step | 0 || 1)) list.push(times[i]);
  if (!list.length) throw new Error('Kare yok');
  const v = scene.v;
  if (!v.ids().some((id) => { const o = v.get(id); return o && o.visible; })) await ctx.setView(ctx.st.field ? 'field' : 'mesh');
  const W0 = v.canvas.width || 800, H0 = v.canvas.height || 600;
  let W = A.width === 'view' || !+A.width ? W0 : +A.width;
  let H = Math.round(W * H0 / W0);
  W -= W % 2; H -= H % 2;
  const scale = W / W0;
  const out = document.createElement('canvas');
  out.width = W; out.height = H;
  const g = out.getContext('2d', { willReadFrequently: A.format === 'gif' });
  const fps = Math.max(0.2, +A.fps || 5);
  const orig = ctx.st.time;
  const gif = A.format === 'gif' ? new GifEncoder(W, H, { loop: A.loop === false ? -1 : 0 }) : null;
  let rec = null, track = null, chunks = [], stopped = null;
  if (!gif) {
    const mime = WEBM_TYPES.find((m) => MediaRecorder.isTypeSupported(m));
    onProgress(0, list.length, 'Video kodlayıcı hazırlanıyor…');
    await warmUpEncoder(mime);
    const stream = out.captureStream(0);
    track = stream.getVideoTracks()[0];
    rec = new MediaRecorder(stream, mime ? { mimeType: mime, videoBitsPerSecond: 8e6 } : undefined);
    rec.ondataavailable = (e) => { if (e.data && e.data.size) chunks.push(e.data); };
    stopped = new Promise((r) => { rec.onstop = r; });
  }
  let done = 0, last = null;
  try {
    for (const t of list) {
      if (cancelled()) return null;
      onProgress(done, list.length, `Kare ${done + 1}/${list.length} (t = ${t})`);
      ctx.st.time = t;
      try { await ctx.update(); } catch (e) { throw new Error(`t = ${t}: ${e.message || e}`); }
      await sleep(0);
      const shot = last = await v.screenshot({ scale, canvas: true });
      g.fillStyle = '#fff';
      g.fillRect(0, 0, W, H);
      g.drawImage(shot, 0, 0, W, H);
      if (gif) {
        gif.addFrame(g.getImageData(0, 0, W, H).data, { delay: Math.round(100 / fps) });
      } else {
        // frame-exact WebM: the recorder only runs while one frame is shown for 1/fps s (paused while rendering)
        if (rec.state === 'inactive') { rec.start(); } else rec.resume();
        track.requestFrame();
        await sleep(1000 / fps);
        rec.pause();
      }
      done++;
      onProgress(done, list.length, `Kare ${done}/${list.length}`);
    }
    if (rec && last) {
      // WebM writes no duration for the last frame (the video ends where it starts): show it once more, briefly,
      // so the last real frame also lasts 1/fps. Redrawn, because an unchanged canvas may yield no frame.
      g.fillRect(0, 0, W, H);
      g.drawImage(last, 0, 0, W, H);
      rec.resume();
      track.requestFrame();
      await sleep(40);
      rec.pause();
    }
  } finally {
    ctx.st.time = orig;
    ctx.update().catch(() => {});
    if (rec && rec.state !== 'inactive') {
      if (rec.state === 'paused') rec.resume();
      rec.stop();
    }
  }
  const field = ctx.st.field || 'mesh';
  const base = fileSafe(`${caseName()}-${field}-${list[0]}-${list[list.length - 1]}`);
  let blob;
  if (gif) {
    const bytes = gif.finish();
    blob = new Blob([bytes], { type: 'image/gif' });
    Object.assign(lastExport, { kind: 'gif', frames: gif.frames, size: bytes.length, width: W, height: H, bytes });
  } else {
    await stopped;
    blob = new Blob(chunks, { type: 'video/webm' });
    const nf = webmFrameCount(new Uint8Array(await blob.arrayBuffer()));
    if (nf < done) {
      // frames were dropped (the encoder was still starting, or the machine was too busy): once more, then give up
      if (!A.retried) return exportAnimation(ctx, { ...A, retried: true }, onProgress, cancelled);
      throw new Error(`Tarayıcının video kodlayıcısı ${done} karenin yalnızca ${nf} tanesini kaydetti; yeniden deneyin ya da GIF seçin.`);
    }
    Object.assign(lastExport, { kind: 'webm', frames: done, encoded: nf, size: blob.size, width: W, height: H, bytes: new Uint8Array(await blob.slice(0, 64).arrayBuffer()) });
  }
  lastExport.blob = blob;
  return { blob, name: `${base}.${gif ? 'gif' : 'webm'}`, frames: done };
}

// =====================================================================================================
// wall distribution along a cut (Cp, Cf …)
// =====================================================================================================
const Y_VARS = [['Cp', 'Cp'], ['Cf', 'Cf (|τw| / q∞)'], ['p', 'p'], ['wallShearStress_mag', '|τw|'], ['wallHeatFlux', 'duvar ısı akısı'], ['yPlus', 'y+'], ['T', 'T']];

function cutSection(ctx) {
  const sec = section('Yüzey dağılımı (Cp, Cf — duvar kesiti)', { open: false });
  const C = { patch: null, axis: 'z', normal: [0, 0, 1], origin: [0, 0, 0], pos: 0.5, pInf: 0, UInf: 1, rhoInf: 1,
    xVar: 's', yVar: 'Cp', neg: false, def: null, data: null };
  const box = h('div.plot-box.tall');
  const info = h('div.muted');
  const form = h('div.form');
  let plot = null;
  const region = () => {
    if (!ctx.multi) return '';
    const r = ctx.region();
    return r && r !== 'all' ? r : (regions().find((x) => x.split && x.kind === 'fluid') || {}).name || '';
  };
  const pb = () => (C.def && C.def.patchBounds[C.patch]) || (C.def ? { min: C.def.bounds[0], max: C.def.bounds[1] } : { min: [0, 0, 0], max: [1, 1, 1] });
  const normU = () => { const n = C.normal; const l = Math.hypot(...n) || 1; return n.map((x) => x / l); };
  // plane position from the slider: along the normal, across the patch's bounding box
  const span = () => {
    const b = pb();
    const n = normU();
    const cs = [0, 1, 2].map((i) => (b.min[i] + b.max[i]) / 2);
    const half = [0, 1, 2].reduce((a, i) => a + Math.abs(n[i]) * (b.max[i] - b.min[i]) / 2, 0);
    return { c: cs, half, n };
  };
  const originFromPos = () => { const { c, half, n } = span(); const d = (C.pos - 0.5) * 2 * half * 0.999; return c.map((x, i) => x + n[i] * d); };
  let originIn = null;
  let posSlider = null;

  const draw = () => {
    const d = C.data;
    if (!d) return;
    const P = d.points;
    if (!plot) plot = new Plot(box, { title: '', xLabel: '', yLabel: '' });
    const ys = P[C.yVar];
    if (!ys) { plot.setSeries([]); info.textContent = `${C.yVar} bu kesitte yok (alan yazılmamış)`; return; }
    const ser = [];
    for (let k = 0; k < d.chains.length; k++) {
      const x = [], y = [];
      for (let i = 0; i < P.x.length; i++) if (P.chain[i] === k) { x.push(P[C.xVar][i]); y.push(C.neg ? -ys[i] : ys[i]); }
      ser.push({ name: d.chains.length > 1 ? `${C.patch} (${k + 1})` : C.patch, x, y });
    }
    plot.setTitle(`${C.yVar} — ${C.patch}, t = ${d.time}`);
    plot.setLabels({ s: 'yay uzunluğu s [m]', u: 'düzlem içi eksen [m]', x: 'x [m]', y: 'y [m]', z: 'z [m]' }[C.xVar], (C.neg ? '−' : '') + C.yVar);
    plot.resetZoom();
    plot.setSeries(ser);
    const fin = ys.filter((v) => Number.isFinite(v));
    info.textContent = `${P.x.length} nokta · ${d.chains.length} kesit çizgisi${d.chains.some((c) => c.closed) ? ' (kapalı)' : ''} · ${C.yVar} min ${fmt(Math.min(...fin))}, maks ${fmt(Math.max(...fin))}` +
      (C.yVar === 'Cp' ? ` · q∞ = ${fmt(d.q)} (p∞ = ${fmt(C.pInf)}, U∞ = ${fmt(C.UInf)}, ρ∞ = ${fmt(C.rhoInf)})` : '');
  };
  const compute = async () => {
    if (!C.patch) { toast('Duvar yaması yok', 'warn'); return; }
    const d = await api.post('report/cut', { case: S.case, time: ctx.st.time, region: region(), patch: C.patch, origin: C.origin, normal: C.normal,
      pInf: C.pInf, UInf: C.UInf, rhoInf: C.rhoInf, csv: true });
    C.data = d;
    // the cut in 3D (post group: hidden when leaving Results)
    const pos = [], offs = [];
    for (const pl of d.lines) { offs.push(pos.length / 3); for (const p of pl) pos.push(...p); }
    if (pos.length >= 6) {
      scene.v.addLines('cut:line', { positions: new Float32Array(pos), polylines: new Uint32Array(offs), color: [1, 0.25, 0.65], width: 3, name: 'Kesit çizgisi', group: 'post' });
      refreshTree();
    }
    draw();
  };
  const init = async () => {
    try {
      C.def = await api.get('report/cut/defaults', { case: S.case, time: ctx.st.time, region: region() });
    } catch (e) { form.replaceChildren(h('div.muted', e.message)); return; }
    const d = C.def;
    if (!d.walls.length) { form.replaceChildren(h('div.muted', 'Bu mesh\'te duvar (wall) tipli yama yok.')); return; }
    C.patch = d.walls[0];
    C.normal = d.normal;
    C.axis = d.normal[0] ? 'x' : d.normal[1] ? 'y' : 'z';
    C.pInf = d.pInf; C.UInf = d.UInf; C.rhoInf = d.rhoInf;
    C.pos = 0.5;
    C.origin = originFromPos();
    const normIn = vecInput(C.normal, (v) => {
      const n = parseVec(v).map(Number);
      if (n.length === 3 && n.every(Number.isFinite) && Math.hypot(...n) > 0) { C.normal = n; C.axis = 'custom'; axisSel.value = 'custom'; setPos(C.pos); }
    });
    originIn = vecInput(C.origin, (v) => { const o = parseVec(v).map(Number); if (o.length === 3 && o.every(Number.isFinite)) C.origin = o; });
    posSlider = h('input.slider', { type: 'range', min: 0, max: 1000, value: 500 });
    const setPos = (p) => { C.pos = p; C.origin = originFromPos(); originIn.setValue(C.origin.map((x) => +x.toPrecision(6))); };
    posSlider.addEventListener('input', () => setPos(+posSlider.value / 1000));
    posSlider.addEventListener('change', () => compute().catch((e) => toast(e.message, 'error')));
    const axisSel = select([['x', 'X normal'], ['y', 'Y normal'], ['z', 'Z normal'], ['custom', 'Özel']], C.axis, (v) => {
      C.axis = v;
      if (v !== 'custom') { C.normal = { x: [1, 0, 0], y: [0, 1, 0], z: [0, 0, 1] }[v]; normIn.setValue(C.normal); }
      setPos(C.pos);
    });
    const yOpts = Y_VARS.filter(([k]) => k === 'Cp' ? d.fields.includes('p') : k === 'Cf' || k === 'wallShearStress_mag' ? d.fields.includes('wallShearStress') : d.fields.includes(k));
    form.replaceChildren(
      row('Duvar yaması', select(d.walls, C.patch, (v) => { C.patch = v; setPos(0.5); posSlider.value = 500; })),
      row('Kesit düzlemi', axisSel),
      row('Normal', normIn),
      row('Konum', posSlider, 'Düzlem, seçili yamanın sınır kutusu boyunca normal yönünde kaydırılır.'),
      row('Düzlem noktası', originIn),
      row('p∞', input(String(+(+C.pInf).toPrecision(6)), (v) => { C.pInf = +v || 0; }, { cls: 'num' }),
        d.kinematic ? 'Basınç kinematik (p/ρ): sıkıştırılamaz çözücü. p∞ genellikle çıkıştaki değerdir (0).' : 'Mutlak basınç [Pa].'),
      row('U∞', input(String(+(+C.UInf).toPrecision(6)), (v) => { C.UInf = +v || 1; }, { cls: 'num' }), null, { unit: 'm/s' }),
      row('ρ∞', input(String(C.rhoInf), (v) => { C.rhoInf = +v || 1; }, { cls: 'num' }),
        d.kinematic ? 'Kinematik basınçta ρ∞ = 1 bırakın: Cp = (p − p∞) / (½ U∞²).' : 'Cp = (p − p∞) / (½ ρ∞ U∞²)', { unit: 'kg/m³' }),
      row('Yatay eksen', select([['s', 'yay uzunluğu s'], ['u', 'düzlem içi eksen'], ['x', 'x'], ['y', 'y'], ['z', 'z']], C.xVar, (v) => { C.xVar = v; draw(); })),
      row('Dikey eksen', select(yOpts.length ? yOpts : [['Cp', 'Cp']], C.yVar, (v) => { C.yVar = v; draw(); })),
      row('Ters işaretle çiz (−Cp gösterimi)', toggle(C.neg, (v) => { C.neg = v; draw(); }), 'Aerodinamikte Cp çoğunlukla ters eksende (−Cp yukarı) çizilir.'),
    );
    if (!d.fields.includes('wallShearStress')) {
      form.appendChild(h('div.muted', 'Cf için önce OpenFOAM son işlem → postProcess fonksiyonu "wallShearStress" çalıştırın.'));
    }
  };
  const csv = () => {
    if (!C.data || !C.data.csv) { toast('Önce hesaplayın', 'warn'); return; }
    download(new Blob([C.data.csv], { type: 'text/csv' }), fileSafe(`${caseName()}-${C.patch}-kesit-t${C.data.time}.csv`));
  };
  const toReport = async () => {
    if (!plot || !C.data) { toast('Önce hesaplayın', 'warn'); return; }
    await addReportImage(await plot.toPNG({ theme: 'light' }), `${C.yVar} — ${C.patch}, t = ${C.data.time}`);
  };
  sec.body.append(form, h('div.btn-row.end',
    btn('CSV', csv, { small: true, icon: 'download' }),
    btn('Rapora ekle', toReport, { small: true, icon: 'file' }),
    btn('Hesapla', compute, { small: true, primary: true, icon: 'chart' })), box, info);
  let started = false;
  const head = sec.querySelector('.sec-head');
  head.addEventListener('click', () => { if (!started && sec.classList.contains('open')) { started = true; init(); } });
  return sec;
}

// =====================================================================================================
// signal spectrum (FFT)
// =====================================================================================================
function signalSection() {
  const sec = section('Sinyal spektrumu (FFT: prob, kuvvet katsayıları)', { open: false });
  const body = h('div.stack');
  sec.body.appendChild(body);
  let started = false;
  const init = async () => {
    const r = await api.get('report/signals', { case: S.case });
    if (!r.signals.length) { body.replaceChildren(h('div.muted', 'postProcessing\'de zaman serisi yok (probes, forces, forceCoeffs … fonksiyon nesnelerini Kontrol & FO panelinden ekleyin).')); return; }
    let cur = r.signals[0];
    let col = pickColumn(cur.columns);
    const colBox = h('span');
    const drawCols = () => colBox.replaceChildren(select(cur.columns, col, (v) => { col = v; }));
    drawCols();
    body.replaceChildren(h('div.form',
      row('Dosya', select(r.signals.map((s, i) => [String(i), `${s.path} (${s.nRows} satır)`]), '0', (v) => { cur = r.signals[+v]; col = pickColumn(cur.columns); drawCols(); })),
      row('Sinyal', colBox)),
    h('div.btn-row.end', btn('Spektrum (FFT)', () => spectrumDialog({ path: cur.path, columns: cur.columns, column: col }), { small: true, primary: true, icon: 'chart' })));
  };
  sec.querySelector('.sec-head').addEventListener('click', () => { if (!started && sec.classList.contains('open')) { started = true; init().catch((e) => body.replaceChildren(h('div.muted', e.message))); } });
  return sec;
}

function pickColumn(cols) {
  // lift oscillates at the shedding frequency, drag at twice of it: prefer Cl
  for (const c of ['Cl', 'Cl(f)', 'Cd', 'CmPitch', 'total_y', 'total_x']) if (cols.includes(c)) return c;
  return cols.find((c) => /^(p|0|c1)$/.test(c)) || cols[0];
}

/**
 * Amplitude spectrum of one column of a postProcessing table.
 * @param {{path: string, columns?: string[], column?: string, table?: object}} o table: /api/pp/table result (for the time range)
 */
export async function spectrumDialog(o) {
  let columns = o.columns;
  let tcol = null;
  if (o.table && o.table.columns && o.table.columns.length) {
    columns = columns || o.table.columns.slice(1).map((c) => c.name);
    tcol = o.table.columns[0].values.filter((v) => typeof v === 'number' && isFinite(v));
  }
  if (!columns || !columns.length) { toast('Sinyal sütunu yok', 'warn'); return; }
  const F = { column: o.column && columns.includes(o.column) ? o.column : pickColumn(columns), tStart: '', detrend: 'linear', window: 'hann', L: '', U: '', logY: false };
  if (tcol && tcol.length > 8) {
    const t0 = Math.min(...tcol), t1 = Math.max(...tcol);
    F.tStart = String(+(t0 + 0.2 * (t1 - t0)).toPrecision(6));
  }
  try {
    const fr = await api.get('flowref', { case: S.case });
    if (fr.U) F.U = String(+(+fr.U).toPrecision(6));
    if (fr.L) F.L = String(+(+fr.L).toPrecision(6));
  } catch { /* no reference values */ }
  const box = h('div.plot-box.tall');
  const info = h('div.rep-fft-info');
  const peaks = h('div');
  let plot = null;
  let last = null;
  const compute = async () => {
    const r = await api.post('report/fft', { case: S.case, path: o.path, column: F.column, tStart: F.tStart, detrend: F.detrend, window: F.window, L: F.L, U: F.U });
    last = r;
    if (!plot) plot = new Plot(box, { title: '', xLabel: 'frekans f [Hz]', yLabel: 'genlik' });
    plot.setTitle(`Genlik spektrumu — ${F.column}`);
    plot.setLogY(F.logY);
    plot.clearAnnotations();
    plot.resetZoom();
    plot.setSeries([{ name: F.column, x: r.f, y: r.amp }]);
    if (r.fDominant) {
      plot.addVLine(r.fDominant, `f = ${fmt(r.fDominant)} Hz`, 'var(--danger)');
      // show the interesting part (up to a few times the highest peak), not the whole range up to Nyquist
      const fTop = Math.max(4 * r.fDominant, ...r.peaks.map((p) => 1.3 * p.f));
      if (fTop < r.fNyquist) plot.setXRange(0, fTop);
    }
    clear(info);
    info.append(
      h('div.stat-grid',
        h('div.stat', h('div.v', r.fDominant ? fmt(r.fDominant, 5) : '—'), h('div.l', 'baskın frekans [Hz]')),
        h('div.stat', h('div.v', r.period ? fmt(r.period, 4) : '—'), h('div.l', 'periyot [s]')),
        h('div.stat', h('div.v', r.ampDominant != null ? fmt(r.ampDominant, 4) : '—'), h('div.l', 'genlik')),
        h('div.stat', h('div.v', r.St != null ? fmt(r.St, 4) : '—'), h('div.l', 'Strouhal St = f·L/U'))),
      h('div.muted', `Δf = ${fmt(r.df)} Hz · fs = ${fmt(r.fs)} Hz · ${r.n} örnek (düzgün aralık) · t = ${fmt(r.tStart)} … ${fmt(r.tEnd)} s · ortalama ${fmt(r.mean)} · RMS ${fmt(r.rms)}`
        + (r.resample && !r.resample.wasUniform ? ' · zaman adımı değişken: doğrusal yeniden örneklendi' : '')),
      r.cycles != null && r.cycles < 5 ? h('div.warn-box', `Seçilen aralıkta baskın frekansın yalnızca ${fmt(r.cycles, 2)} periyodu var; daha uzun bir sinyal frekans çözünürlüğünü artırır.`) : null);
    clear(peaks);
    if (r.peaks.length) {
      peaks.appendChild(h('table.tbl', h('tr', h('th', 'Tepe'), h('th', 'f [Hz]'), h('th', 'genlik'), h('th', 'St')),
        r.peaks.map((p, i) => h('tr', h('td', String(i + 1)), h('td.num', fmt(p.f, 5)), h('td.num', fmt(p.amp, 4)), h('td.num', p.St != null ? fmt(p.St, 4) : '—')))));
    }
  };
  const csv = () => {
    if (!last) return;
    const lines = ['f_Hz,amplitude', ...last.f.map((f, i) => `${f},${last.amp[i]}`)];
    download(new Blob([lines.join('\n') + '\n'], { type: 'text/csv' }), fileSafe(`${caseName()}-${F.column}-spektrum.csv`));
  };
  const body = h('div.stack', h('div.form',
    row('Sinyal', select(columns, F.column, (v) => { F.column = v; })),
    row('Başlangıç zamanı', input(F.tStart, (v) => { F.tStart = v; }, { cls: 'num', placeholder: 'tümü' }), 'İlk geçiş bölümünü atmak için: bu zamandan önceki örnekler kullanılmaz.', { unit: 's' }),
    row('Trend giderme', select([['linear', 'doğrusal'], ['mean', 'ortalama'], ['none', 'yok']], F.detrend, (v) => { F.detrend = v; })),
    row('Pencere', select([['hann', 'Hann'], ['none', 'dikdörtgen (yok)']], F.window, (v) => { F.window = v; })),
    row('L (Strouhal)', input(F.L, (v) => { F.L = v; }, { cls: 'num' }), 'Karakteristik uzunluk, ör. silindir çapı.', { unit: 'm' }),
    row('U (Strouhal)', input(F.U, (v) => { F.U = v; }, { cls: 'num' }), null, { unit: 'm/s' }),
    row('Logaritmik genlik', toggle(F.logY, (v) => { F.logY = v; if (plot) plot.setLogY(v); }))),
  box, info, peaks);
  modal({ title: `Spektrum (FFT) — ${o.path}`, body, wide: true, onClose: () => plot && plot.dispose(),
    actions: [
      { label: 'CSV', icon: 'download', onClick: () => { csv(); return false; } },
      { label: 'Rapora ekle', icon: 'file', onClick: async () => { if (plot && last) await addReportImage(await plot.toPNG({ theme: 'light' }), `Genlik spektrumu — ${F.column} (${o.path})`); return false; } },
      { label: 'Kapat' },
      { label: 'Hesapla', primary: true, onClick: async () => { await compute(); return false; } }] });
  compute().catch((e) => toast(e.message, 'error'));
}
