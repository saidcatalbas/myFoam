// Fizik & Model → çoklu fizik vakaları (Lagrangian parçacık, yanma, kavitasyon, faz değişimi).
// Ana parametreler: parçacık bulutu (püskürtme, boyut dağılımı, duvar etkileşimi), yanma/kimya modeli ve reaksiyon
// katsayıları, kavitasyon modeli ve buhar basıncı, doyma sıcaklığı ve faz değişimi katsayıları, fazların özellikleri.
// Veri: GET /api/mphys/setup, yazma: POST /api/mphys/set (server/ext_mphys.py, yedek alınarak).
// Bu çözücülerin genel şablonu yoktur: türbülans "Uygula" (fvSchemes/fvSolution'ı yeniden üretir) ve termo ön ayarları
// (thermophysicalProperties'i tek gazla değiştirir) bu vakaları bozacağından Fizik panelinin genel bölümleri gösterilmez.
import { api } from '../api.js';
import { S, invalidateDicts } from '../store.js';
import { h, btn, section, row, toast, clear } from '../ui.js';
import { control } from '../forms.js';
import { navigate } from '../actions.js';

const FAMILIES = ['lagrangian', 'reacting', 'cavitation', 'phaseChange'];
const FAMILY_LABEL = { lagrangian: 'Lagrangian parçacık', reacting: 'Yanma / reaksiyonlu akış', cavitation: 'Kavitasyon', phaseChange: 'Faz değişimi (buharlaşma / yoğuşma)' };

export function isMphys(sinfo) {
  return Boolean(sinfo && (sinfo.mphys || FAMILIES.includes(sinfo.family)));
}

/**
 * Renders the multiphysics sections into root when the case's solver belongs to one of the families above.
 * @returns {Promise<boolean>} true when handled (the caller then skips its generic turbulence/transport/thermo sections)
 */
export async function mphysPhysics(root, sinfo) {
  if (!isMphys(sinfo)) return false;
  const host = h('div.mphys-phys');
  root.appendChild(host);
  host.appendChild(h('div.muted', 'yükleniyor…'));
  try {
    draw(host, await api.get('mphys/setup', { case: S.case }));
  } catch (e) {
    clear(host);
    host.appendChild(h('div.warn-box', `Çoklu fizik ayarları okunamadı: ${e.message}`));
  }
  return true;
}

function draw(host, spec) {
  clear(host);
  const fam = spec.family;
  host.appendChild(h('div.info-box.mphys-note',
    h('b', `${FAMILY_LABEL[fam] || fam} vakası. `),
    'Bu çözücünün genel şablonu yok: ana parametreler aşağıda; diğer her şey (şemalar, çözücü ayarları, türbülans) ',
    'Şemalar / Çözüm panellerinden ve Dosyalar\'dan düzenlenir. Değişiklikten önce dosyanın yedeği alınır.'));
  if (!spec.sections.length) {
    host.appendChild(h('div.empty', 'Düzenlenebilir parametre bulunamadı.', btn('Dosyalar', () => navigate('files'), { small: true, icon: 'file' })));
    return;
  }
  for (const s of spec.sections) {
    const file = s.editFile || s.file;
    const acts = file ? [btn('Dosya', () => navigate('files', { file }), { small: true, icon: 'file', title: `${file} dosyasını düzenle` })] : [];
    const sec = section(s.title, { open: true, id: `mphys-${s.id}`, actions: acts });
    const form = h('div.form');
    for (const it of s.items) form.appendChild(item(host, it));
    sec.body.appendChild(form);
    host.appendChild(sec);
  }
}

function item(host, it) {
  if (it.heading) return h('div.form-heading', it.heading);
  if (it.type === 'info') return it.label ? row(it.label, h('span.mono.mphys-info', it.value)) : h('div.muted.mphys-info', it.value);
  const f = { k: it.path[it.path.length - 1], label: it.label, type: it.type, opts: it.opts };
  const ctl = control(f, it.value ?? undefined, (v) => change(host, it, v));
  return row(it.label, ctl, it.help, { unit: it.unit, focus: `${it.file}:${it.path.join('/')}` });
}

async function change(host, it, v) {
  const value = String(v ?? '').trim();
  if (!value) { toast(`'${it.label}': değer gerekli`, 'warn'); return; }
  if (value === String(it.value ?? '')) return;
  try {
    const r = await api.post('mphys/set', { case: S.case, changes: [{ file: it.file, path: it.path, value }] });
    invalidateDicts(it.file);
    toast(`${it.label} = ${value}  (${it.file})`, 'ok', 2500);
    // a model / distribution switch adds its coefficient dictionary: redraw from the server's new description
    const open = new Set([...host.querySelectorAll('section.sec.open')].map((x) => x.dataset.sec));
    draw(host, r.setup);
    for (const sec of host.querySelectorAll('section.sec')) sec.classList.toggle('open', open.has(sec.dataset.sec));
  } catch (e) {
    toast(`Kaydedilemedi (${it.path.join('/')}): ${e.message}`, 'error');
  }
}
