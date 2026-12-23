// CAD paneli kural mantığı (DOM'suz): seçime uyan işlemler, çizimden mesh'e yol şeridinin durumları, dışa aktarım imzası.
import { byId, parentOf, isSketch, isPartition, topLevel } from './model.js';

/**
 * Seçime uyan işlemler (gösterim sırasıyla). Koşullar paneldeki işlem fonksiyonlarının korumalarıyla aynıdır; uymayan
 * işlem listeye girmez. Kimlikler: sk_extrude, sk_revolve, sweep, loft, editSketch, fillet, pattern, tunnel, union,
 * subtract, intersect, partition, duplicate, delete.
 */
export function selectionActions(model, sel) {
  const nodes = [...new Set(sel || [])].map((id) => byId(model, id)).filter(Boolean);
  if (!nodes.length) return [];
  const sks = nodes.filter(isSketch);
  const bodies = nodes.filter((n) => !isSketch(n));
  if (!bodies.length) {
    if (sks.length === 1) return ['sk_extrude', 'sk_revolve', 'editSketch', 'delete'];
    if (sks.length === 2) return ['sweep', 'loft', 'delete'];
    return ['loft', 'delete'];
  }
  // bölme düğümü tek katı değildir: boolean / dizi / radyus / akış alanı / kopya önerilmez
  if (sks.length) return bodies.some(isPartition) ? ['delete'] : ['duplicate', 'delete'];
  const allTop = bodies.every((n) => !parentOf(model, n.id));
  if (bodies.some(isPartition)) {
    const parts = bodies.filter(isPartition);
    return allTop && parts.length === 1 && bodies.length > 1 ? ['partition', 'delete'] : ['delete'];
  }
  // görünür bölmeler: çıkarmayı çevirmek yalnız hiç yokken, yeni gövdeler en çok bir bölmeye eklenebilir (panelin kuralı)
  const existing = topLevel(model).filter((x) => isPartition(x) && !x.hidden).length;
  const out = [];
  if (bodies.length === 1) {
    const n = bodies[0];
    out.push('fillet', 'shell', 'mirror', 'pattern', 'align');
    if (allTop) out.push('tunnel');
    if (allTop && n.kind === 'boolean' && n.op === 'subtract' && !existing) out.push('partition');
  } else {
    const parents = new Set(bodies.map((n) => (parentOf(model, n.id) || {}).id || ''));
    if (parents.size === 1) out.push('union', 'subtract', 'intersect', 'align');
    if (allTop) out.push(...(existing <= 1 ? ['partition'] : []), 'tunnel');
  }
  out.push('duplicate', 'delete');
  return out;
}

/**
 * Dışa aktarım imzası (8 hane onaltılı FNV-1a): yalnız dışa aktarılan yüzeyi etkileyenlerden kurulur — birim, görünür
 * üst düzey gövdelerin değerlendirici anahtarları (geometri, kullanılan taslaklar, içe aktarılan dosyanın sürümü) ve
 * bölge ayarları, taslak dışı düğümlerin adları / yüz adları. Dosya adı, exported kaydı, kullanılmayan taslaklar,
 * kısıtlar ve gizli gövdelerin geometrisi sayılmaz. ev: model.js Evaluator.
 */
export function modelSig(model, ev) {
  const m = model || {};
  let top;
  try {
    // bölge rolü katının anahtarına girmez: imzaya ayrıca eklenir (rolsüz modelin imzası eski biçimde kalır)
    top = topLevel(m).filter((n) => !n.hidden).map((n) => `${n.id}:${ev.key(m, n.id)}:${JSON.stringify(n.parts || null)}${n.role ? ':' + JSON.stringify(n.role) : ''}`).join('+');
  } catch { top = 'hata'; }
  const names = (m.nodes || []).filter((n) => !isSketch(n)).map((n) => `${n.id}:${n.name}:${JSON.stringify(n.regions || null)}:${n.split ? 1 : 0}`).join(',');
  const s = `${m.unit || 'm'}|${top}|${names}`;
  let h = 0x811c9dc5;
  for (let i = 0; i < s.length; i++) { h ^= s.charCodeAt(i); h = Math.imul(h, 0x01000193) >>> 0; }
  return h.toString(16).padStart(8, '0');
}

/**
 * Yol şeridinin dört adımı: geometri, akış alanı, sınırlar, mesh.
 * info = { bodies, closed, nOpen, nNonManifold, nTriangles?, patches, multi: null | { regions, noIO, blockers },
 *          exported: null | { file, sig }, sig, surfaces, file?, hiddenOnly?, zones?, zoneFiles? } → [{ id, state: 'ok' | 'warn' | 'todo' | 'opt', text, others? }]
 * zones: bölge gövdesi sayısı (inceltme / MRF / gözenekli); zoneFiles: onların triSurface dosyaları (başka yüzey sayılmaz).
 * file: panelin dışa aktarım dosya adı (uzantısız); kayıt yokken (eski sürümde dışa aktarılmış model) bu dosya "başka
 * yüzey" sayılmaz. hiddenOnly: görünür gövde yok ama gizli gövde var.
 * others: mesh adımında, gönderilen dosya dışında constant/triSurface'teki yüzeyler (snappy sihirbazı hepsini kullanır).
 */
export function stepStates(info) {
  const { bodies = 0, closed = false, nOpen = 0, nNonManifold = 0, nTriangles = null, patches = [], multi = null, exported = null,
    sig = '', surfaces = [], file: ownFile = null, hiddenOnly = false, twoD = false, twoDFile = undefined, zones = 0, zoneFiles = [] } = info || {};
  if (!bodies) {
    const wait = { state: 'todo', text: 'Önce geometri' };
    return [
      { id: 'geo', state: 'todo', text: hiddenOnly ? 'Bütün gövdeler gizli: birini görünür yapın' : 'Gövde ekleyin ya da bir taslak çizip katıya çevirin' },
      { id: 'domain', ...wait }, { id: 'names', ...wait }, { id: 'mesh', ...wait, others: [] },
    ];
  }
  const hasIO = patches.includes('inlet') && patches.includes('outlet');
  const geo = nTriangles === 0 ? { state: 'warn', text: 'Sonuç boş: Sonuç bölümüne bakın' }
    // metinler tek kalıp olarak yazılır: arayüz çevirisi parça parça birleştirilmiş metni tanımaz
    : closed ? { state: 'ok', text: multi ? `${multi.regions} bölge · kapalı`
      : zones ? (twoD ? `${bodies} gövde · kapalı · 2B · +${zones} bölge` : `${bodies} gövde · kapalı · +${zones} bölge`)
        : twoD ? `${bodies} gövde · kapalı · 2B` : `${bodies} gövde · kapalı` }
    : { state: 'warn', text: nOpen || nNonManifold ? `Yüzey kapalı değil: ${nOpen} açık, ${nNonManifold} manifold-dışı kenar` : 'Kapalı olmayan bölge var: Sonuç bölümüne bakın' };
  let domain;
  if (multi) domain = { state: 'ok', text: `Çok bölgeli model: ${multi.regions} bölge` };
  else if (hasIO) domain = { state: 'ok', text: 'Akışkan hacmi modelde (inlet ve outlet yüzeyleri var)' };
  else domain = { state: 'opt', text: 'İsteğe bağlı: gövdenin etrafındaki akış kutusunu mesh adımı kurar' };
  let names;
  if (multi && multi.noIO && multi.noIO.length) names = { state: 'warn', text: `Giriş / çıkışı adsız akışkan bölge: ${multi.noIO.join(', ')}` };
  else if (!patches.length) names = { state: 'opt', text: 'Adsız yüzler duvar (wall) olur' };
  else if (hasIO || multi) names = { state: 'ok', text: patches.join(', ') };
  else names = { state: 'opt', text: `${patches.join(', ')} — adsız yüzler duvar (wall) olur` };
  const own = exported ? exported.file : ownFile;
  const file = own ? `${own}.stl` : null;
  const zf = new Set(zoneFiles);
  const others = surfaces.filter((f) => !/\.eMesh$/i.test(f) && f !== file && !zf.has(f));
  let mesh;
  if (multi && multi.blockers) mesh = { state: 'warn', text: 'Bölge sorunları var: Sonuç bölümüne bakın' };
  else if (!exported && file && surfaces.includes(file)) mesh = { state: 'todo', text: `${file} var, güncelliği bilinmiyor: yeniden gönderin` };
  else if (!exported) mesh = { state: 'todo', text: 'Henüz gönderilmedi' };
  else if (!surfaces.includes(file)) mesh = { state: 'warn', text: `${file} triSurface içinde yok: yeniden gönderin` };
  else if (twoD && twoDFile !== undefined && twoDFile !== file) mesh = { state: 'warn', text: '2B kaydı başka bir gönderimle değişti: yeniden gönderin' };
  else if (exported.sig !== sig) mesh = { state: 'warn', text: 'Model gönderimden sonra değişti: yeniden gönderin' };
  else mesh = { state: 'ok', text: `${file} gönderildi` };
  return [{ id: 'geo', ...geo }, { id: 'domain', ...domain }, { id: 'names', ...names }, { id: 'mesh', ...mesh, others }];
}
