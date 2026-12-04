// Rapor paneli: tek tıkla vaka raporu (kendi kendine yeten HTML ve Word DOCX). Bölümler kullanıcı tarafından seçilir;
// residual grafiği sunucuda SVG olarak çizilir, DOCX için tarayıcıda PNG'ye çevrilip gönderilir. Görüntüler
// <vaka>/.myfoam/report/ altında, raporlar <vaka>/report/ altında saklanır.
import { api } from '../api.js';
import { S, scope } from '../store.js';
import { h, btn, icon, iconBtn, section, row, input, toggle, select, clear, toast, empty, bytes, ago, confirmDialog } from '../ui.js';
import { scene } from '../scene.js';
import { getLang } from '../i18n.js';

const SECTIONS = [
  { id: 'info', label: 'Vaka bilgisi', help: 'Çözücü, OpenFOAM ve myFoam sürümü, zaman dizinleri, vaka klasörü' },
  { id: 'mesh', label: 'Geometri ve mesh', help: 'Hücre / yüz / nokta sayıları, sınır kutusu, yamalar, checkMesh kalitesi ve y+' },
  { id: 'bc', label: 'Sınır koşulları', help: 'Her alan ve yama için sınır koşulu tipi ve değeri (tablo)' },
  { id: 'props', label: 'Fiziksel özellikler', help: 'Taşınım / termofiziksel özellikler, türbülans modeli, yerçekimi, referans değerler' },
  { id: 'numerics', label: 'Şemalar ve çözücü ayarları', help: 'fvSchemes, fvSolution (lineer çözücüler, algoritma, gevşetme), controlDict, fonksiyon nesneleri' },
  { id: 'convergence', label: 'Yakınsama', help: 'Residual grafiği (otomatik), residualControl hedefleri ve yakınsama kararı' },
  { id: 'results', label: 'Sonuçlar', help: 'Mühendislik özeti: debi dengesi, basınç düşüşü, kuvvetler, alan istatistikleri. Çok bölgeli (CHT) vakada bölge sıcaklıkları.' },
  { id: 'images', label: 'Görüntüler', help: 'Kaydedilmiş 3B görünümler ve grafikler (aşağıdaki listeden seçilenler)' },
];
const PREF_KEY = 'myfoam.report';

function loadPrefs() {
  try { return JSON.parse(localStorage.getItem(PREF_KEY)) || {}; } catch { return {}; }
}
function savePrefs(p) {
  try { localStorage.setItem(PREF_KEY, JSON.stringify(p)); } catch { /* storage blocked */ }
}

/** Report language: Turkish when the interface is Turkish, otherwise English. */
export function reportLang() { return getLang() === 'tr' ? 'tr' : 'en'; }

/** Rasterise an SVG string to a PNG data URL (white background). */
export async function svgToPng(svg, scale = 2) {
  const url = URL.createObjectURL(new Blob([svg], { type: 'image/svg+xml' }));
  try {
    const img = new Image();
    img.src = url;
    await img.decode();
    const w = img.naturalWidth || 860, hh = img.naturalHeight || 420;
    const c = document.createElement('canvas');
    c.width = Math.round(w * scale); c.height = Math.round(hh * scale);
    const g = c.getContext('2d');
    g.fillStyle = '#fff';
    g.fillRect(0, 0, c.width, c.height);
    g.drawImage(img, 0, 0, c.width, c.height);
    return c.toDataURL('image/png');
  } finally { URL.revokeObjectURL(url); }
}

function blobToDataURL(blob) {
  return new Promise((resolve, reject) => {
    const fr = new FileReader();
    fr.onload = () => resolve(fr.result);
    fr.onerror = () => reject(fr.error);
    fr.readAsDataURL(blob);
  });
}

function downloadLink(file) {
  const a = h('a', { href: api.downloadUrl(S.case, `report/${file}`), download: file, style: { display: 'none' } });
  document.body.appendChild(a);
  a.click();
  a.remove();
}

export default async function render(root) {
  const sc = scope();
  const caseName = (S.summary && S.summary.name) || '';
  const prefs = loadPrefs();
  const P = {
    sections: new Set(prefs.sections || SECTIONS.map((s) => s.id)),
    formats: prefs.formats || 'both',
    author: prefs.author || '',
    title: '',
    notes: '',
    exclude: new Set(),        // image files left out of the report
    rho: ((prefs.rho || {})[S.case]) || '',
  };
  const save = () => {
    const rho = { ...(loadPrefs().rho || {}) };
    if (P.rho) rho[S.case] = P.rho; else delete rho[S.case];
    savePrefs({ ...loadPrefs(), sections: [...P.sections], formats: P.formats, author: P.author, rho });
  };
  let info = await api.get('report/info', { case: S.case });
  const avail = Object.fromEntries(info.sections.map((s) => [s.id, s.available]));

  root.appendChild(h('div.rep-intro.muted',
    'Vakanın kurulumunu, mesh\'ini, yakınsamasını ve sonuçlarını tek bir belgede toplar. Rapor dosyaları vaka klasöründe "report" altına yazılır; HTML tek dosyadır (görüntüler içinde), DOCX Word\'de açılır.'));
  if (S.summary && S.summary.runningJob) root.appendChild(h('div.warn-box', 'Bu vakada şu an bir iş çalışıyor: rapor o anki durumu gösterir.'));

  // ---- sections
  const secSec = section('Rapor içeriği', {});
  const secList = h('div.rep-sections');
  for (const s of SECTIONS) {
    const on = P.sections.has(s.id) && avail[s.id] !== false;
    if (!on) P.sections.delete(s.id);
    secList.appendChild(h('div.rep-sec-row', { class: avail[s.id] === false ? 'na' : '' },
      toggle(on, (v) => { if (v) P.sections.add(s.id); else P.sections.delete(s.id); save(); }, { title: s.help }),
      h('div.rep-sec-text', h('div.rep-sec-label', s.label, avail[s.id] === false ? h('span.rep-na', 'veri yok') : null), h('div.muted', s.help))));
  }
  secSec.body.appendChild(secList);
  root.appendChild(secSec);

  // ---- title, author, notes, format
  const metaSec = section('Başlık, notlar ve biçim', {});
  const notes = h('textarea.inp.rep-notes', { rows: 4, placeholder: 'İsteğe bağlı: amaç, varsayımlar, yorumlar … (raporun başına "Notlar" olarak eklenir)' });
  notes.addEventListener('input', () => { P.notes = notes.value; });
  metaSec.body.appendChild(h('div.form',
    row('Başlık', input('', (v) => { P.title = v; }, { placeholder: caseName ? `Vaka raporu: ${caseName}` : 'Vaka raporu', live: 200 })),
    row('Hazırlayan', input(P.author, (v) => { P.author = v; save(); }, { placeholder: 'isteğe bağlı', live: 300 })),
    row('Referans yoğunluk ρ', input(P.rho, (v) => { P.rho = v.trim(); save(); }, { cls: 'num', placeholder: 'vakadan' }),
      'Sıkıştırılamaz çözücülerde basınç kinematiktir (p/ρ). Bir yoğunluk girerseniz Sonuçlar bölümünde basınç farkları Pa, kuvvetler N olarak da verilir. Boş: vakadaki değer kullanılır.', { unit: 'kg/m³' }),
    row('Biçim', select([['both', 'HTML + Word (DOCX)'], ['html', 'Yalnızca HTML'], ['docx', 'Yalnızca Word (DOCX)']], P.formats, (v) => { P.formats = v; save(); })),
    row('Rapor dili', h('span.muted', reportLang() === 'tr' ? 'Türkçe (arayüz dili)' : 'İngilizce (arayüz dili Türkçe değil)'),
      'Rapor metni arayüz dilini izler: Türkçe arayüzde Türkçe, diğer dillerde İngilizce.')),
  h('div.rep-notes-wrap', h('div.row-label', 'Notlar'), notes));
  root.appendChild(metaSec);

  // ---- images
  const imgSec = section('Görüntüler', { badge: h('span.badge.rep-img-count', String(info.images.length)) });
  const caption = input('', null, { placeholder: 'Görüntü açıklaması (isteğe bağlı)' });
  const imgList = h('div.rep-images');
  const drawImages = (items) => {
    info.images = items;
    imgSec.querySelector('.rep-img-count').textContent = String(items.length);
    clear(imgList);
    if (!items.length) {
      imgList.appendChild(h('div.muted', 'Henüz görüntü yok. Sonuçlar panelinde görünümü ayarlayıp buradan ekleyin; Cp dağılımı ve spektrum grafikleri "Rapora ekle" ile gelir.'));
      return;
    }
    for (const it of items) {
      const cap = input(it.caption || '', async (v) => { await api.post('report/image/caption', { case: S.case, file: it.file, caption: v }); it.caption = v; }, { placeholder: 'açıklama' });
      const src = api.downloadUrl(S.case, `.myfoam/report/${it.file}`);
      imgList.appendChild(h('div.rep-img', { class: P.exclude.has(it.file) ? 'off' : '', dataset: { file: it.file } },
        h('a.rep-thumb', { href: src, target: '_blank', title: 'Tam boyut' }, h('img', { src, alt: it.caption || it.file, loading: 'lazy' })),
        h('div.rep-img-main',
          cap,
          h('div.muted', `${it.kind === 'plot' ? 'grafik' : it.kind === 'view' ? '3B görünüm' : 'görüntü'} · ${it.w}×${it.h} · ${bytes(it.size || 0)} · ${ago(it.created)}`)),
        h('div.rep-img-acts',
          toggle(!P.exclude.has(it.file), (v) => {
            if (v) P.exclude.delete(it.file); else P.exclude.add(it.file);
            imgList.querySelector(`[data-file="${CSS.escape(it.file)}"]`)?.classList.toggle('off', !v);
          }, { title: 'Rapora dahil et' }),
          iconBtn('trash', 'Görüntüyü sil', async () => {
            if (!(await confirmDialog(`"${it.caption || it.file}" silinsin mi?`, { title: 'Görüntüyü sil', ok: 'Sil', danger: true }))) return;
            const r = await api.post('report/image/delete', { case: S.case, file: it.file });
            drawImages(r.images);
          }))));
    }
  };
  const addView = async () => {
    const v = scene.v;
    if (!v || !v.ids().some((id) => { const o = v.get(id); return o && o.visible; })) {
      toast('3B görünüm boş: önce Sonuçlar veya Mesh panelinde bir şey gösterin', 'warn');
      return;
    }
    const blob = await v.screenshot({ scale: 1.5 });
    const data = await blobToDataURL(blob);
    const r = await api.post('report/image', { case: S.case, data, caption: caption.value.trim(), kind: 'view' });
    caption.value = '';
    drawImages(r.images);
    toast('Görünüm eklendi', 'ok', 2500);
  };
  imgSec.body.append(
    h('div.hstack.rep-add', caption, btn('Geçerli 3B görünümü ekle', addView, { small: true, primary: true, icon: 'camera' })),
    h('div.muted', 'Görünüm, 3B pencerede şu an görünen her şeyi (renk ölçeği dahil) yakalar. İpucu: Sonuçlar panelinde alanı/kesiti ayarlayın, sonra bu panele dönüp ekleyin ya da oradaki "Görünümü rapora ekle" düğmesini kullanın.'),
    imgList);
  drawImages(info.images);
  root.appendChild(imgSec);

  // ---- generate
  const status = h('div.rep-status.muted');
  const generate = async () => {
    const sections = SECTIONS.map((s) => s.id).filter((id) => P.sections.has(id));
    if (!sections.length) { toast('En az bir bölüm seçin', 'warn'); return; }
    const formats = P.formats === 'both' ? ['html', 'docx'] : [P.formats];
    const lang = reportLang();
    const rho = Number(String(P.rho).replace(',', '.'));
    if (P.rho && !(rho > 0)) { toast('Yoğunluk pozitif bir sayı olmalı', 'warn'); return; }
    const charts = {};
    if (sections.includes('convergence') && formats.includes('docx')) {
      status.textContent = 'Grafikler hazırlanıyor …';
      try {
        const r = await api.get('report/charts', { case: S.case, lang });
        for (const [id, c] of Object.entries(r.charts || {})) {
          try { charts[id] = await svgToPng(c.svg); } catch (e) { console.warn('chart', id, e); }
        }
      } catch (e) { console.warn('charts', e); }
    }
    status.textContent = 'Rapor oluşturuluyor …';
    const t0 = performance.now();
    try {
      const r = await api.post('report/generate', { case: S.case, sections, formats, lang, title: P.title, author: P.author, notes: P.notes,
        images: info.images.filter((it) => !P.exclude.has(it.file)).map((it) => it.file), charts, refs: P.rho ? { rho } : {} });
      status.textContent = `Hazır (${((performance.now() - t0) / 1000).toFixed(1)} s): ${r.files.map((f) => f.file).join(', ')}`;
      drawReports(r.reports, r.files.map((f) => f.file));
      toast('Rapor oluşturuldu', 'ok');
      const html = r.files.find((f) => f.kind === 'html');
      if (html && P.openAfter) openHtml(html.file);
    } catch (e) {
      status.textContent = '';
      throw e;
    }
  };
  const genSec = h('div.rep-generate',
    h('div.hstack', btn('Rapor oluştur', generate, { primary: true, icon: 'file', cls: 'rep-gen-btn' }),
      h('label.hstack.muted', toggle(prefs.openAfter !== false, (v) => { P.openAfter = v; savePrefs({ ...loadPrefs(), openAfter: v }); }), 'oluşunca HTML\'i aç')),
    status);
  P.openAfter = prefs.openAfter !== false;
  root.appendChild(genSec);

  // ---- generated reports
  const repSec = section('Oluşturulan raporlar', { actions: [iconBtn('refresh', 'Yenile', async () => drawReports((await api.get('report/files', { case: S.case })).reports))] });
  const repList = h('div.list.rep-files');
  repSec.body.appendChild(repList);
  root.appendChild(repSec);

  async function openHtml(file) {
    const r = await api.get('report/html', { case: S.case, file });
    const url = URL.createObjectURL(new Blob([r.html], { type: 'text/html' }));
    const w = window.open(url, '_blank');
    if (!w) toast('Açılır pencere engellendi: raporu "İndir" ile kaydedin', 'warn');
    setTimeout(() => URL.revokeObjectURL(url), 120000);
  }
  function drawReports(items, fresh = []) {
    clear(repList);
    if (!items.length) { repList.appendChild(empty('Henüz rapor yok.', 'file')); return; }
    for (const it of items) {
      repList.appendChild(h('div.item.rep-file', { class: fresh.includes(it.file) ? 'active' : '' },
        icon(it.kind === 'docx' ? 'file' : 'code', 14),
        h('div.item-main', h('div.item-title', it.file), h('div.item-sub', `${it.kind === 'docx' ? 'Word (DOCX)' : 'HTML'} · ${bytes(it.size)} · ${ago(it.mtime)}`)),
        h('div.btn-row',
          it.kind === 'html' ? btn('Aç', () => openHtml(it.file), { small: true, icon: 'external' }) : null,
          btn('İndir', () => downloadLink(it.file), { small: true, icon: 'download' }),
          iconBtn('trash', 'Raporu sil', async () => {
            if (!(await confirmDialog(`${it.file} silinsin mi? Bu işlem geri alınamaz.`, { title: 'Raporu sil', ok: 'Sil', danger: true }))) return;
            const r = await api.post('report/delete', { case: S.case, file: it.file });
            drawReports(r.reports);
          }))));
    }
  }
  drawReports(info.reports);
  return () => sc.dispose();
}
