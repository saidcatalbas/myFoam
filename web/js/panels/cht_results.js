// Sonuçlar → çok bölgeli (CHT) vaka: enerji dengesi, arayüz ısısı, h / Nu, bölge sıcaklıkları ve en sıcak nokta
// (sunucu: server/cht_balance.py, GET /api/cht/balance, POST /api/cht/fluxfield)
import { api } from '../api.js';
import { S } from '../store.js';
import { h, btn, section, toast, row, input, clear, fmt, badge } from '../ui.js';
import { marker } from '../scene.js';

const C = { Tref: '', L: '', data: null };

const num = (x, d = 4) => (x == null || !isFinite(x) ? '—' : fmt(x, d));
const W = (x) => (x == null || !isFinite(x) ? '—' : fmt(x, 4));
const KIND = { fluid: 'akışkan', solid: 'katı' };
const CLS = { interface: 'arayüz', wall: 'duvar', open: 'giriş/çıkış' };
const TREF_SRC = { inlet: 'girişteki akışkanın kütle ağırlıklı sıcaklığı', user: 'kullanıcı değeri', fluidMean: 'akışkanın hacim ortalaması (giriş yok)', default: 'varsayılan' };

/**
 * getTime(): the selected result time; showField(name): select a field and colour the surfaces with it.
 */
export function chtSummarySection(getTime, showField) {
  const sec = section('Isı dengesi ve bölge sıcaklıkları', { open: true, cls: 'cht-res' });
  const out = h('div.stack');
  const run = async () => {
    const t = getTime();
    clear(out).appendChild(h('div.faint', 'Hesaplanıyor…'));
    try {
      C.data = await api.get('cht/balance', { case: S.case, time: t, Tref: C.Tref, L: C.L });
    } catch (e) {
      clear(out).appendChild(h('div.warn-box', e.message));
      return;
    }
    draw(out, C.data, run, showField);
  };
  sec.body.append(h('div.btn-row',
    btn('Hesapla', run, { small: true, icon: 'refresh', title: 'Seçili zaman için ısı dengesini yeniden hesaplar' }),
    btn('Isı akısına göre renklendir', async () => {
      const r = await api.post('cht/fluxfield', { case: S.case, time: getTime() });
      if (showField) await showField(r.field);
      toast('qWall [W/m²] yazıldı: pozitif değer, ısının katıdan çıkıp akışkana girdiği yerdir. Arayüzün iki yüzü aynı değeri gösterir.', 'ok', 8000);
    }, { small: true, icon: 'palette', title: 'Her bölge için <zaman>/<bölge>/qWall alanını yazar ve yüzeyleri duvar ısı akısıyla renklendirir' })), out);
  run().catch(() => {});
  return sec;
}

function draw(out, b, rerun, showField) {
  clear(out);
  out.appendChild(balanceCard(b));
  const solidChecks = sourceChecks(b);
  if (solidChecks) out.appendChild(solidChecks);
  if (b.interfaces.length) out.appendChild(interfaceTable(b));
  out.appendChild(wallTable(b, rerun));
  out.appendChild(regionTable(b));
  for (const n of b.notes || []) out.appendChild(h('div.faint', n));
}

// ---- energy balance
function balanceCard(b) {
  const bal = b.balance;
  const p = bal.pct == null ? null : Math.abs(bal.pct);
  const pTxt = p == null ? '—' : fmt(p, 2);
  let head;
  let text;
  if (bal.verdict === 'ok') {
    head = badge(`Dengede (fark %${pTxt})`, 'ok');
    text = 'Giren ve çıkan ısı birbirini tutuyor: çözüm enerji açısından tutarlı.';
  } else if (bal.verdict === 'warn') {
    head = badge(`%${pTxt} fark: çözüm yakınsamamış olabilir`, 'warn');
    text = 'Giren ve çıkan ısı arasında fark var. Çözüm henüz yakınsamamış olabilir: daha fazla iterasyon çalıştırın ve artıkların düştüğünü kontrol edin.';
  } else if (bal.verdict === 'bad') {
    head = badge(`%${pTxt} fark: çözüm yakınsamamış olabilir`, 'error');
    text = 'Büyük fark: çözüm yakınsamamış ya da kurulumda bir sorun var (sınır koşulları, ışınım, ısı kaynakları). Sonuçlara güvenmeden önce nedenini bulun.';
  } else {
    head = badge('Isı akışı yok', '');
    text = 'Bu zamanda bölgeler arasında ya da sınırlardan anlamlı bir ısı geçişi yok.';
  }
  const card = h('div.card.cht-bal', { class: `v-${bal.verdict}` },
    h('div.card-head', h('span.card-title', `Enerji dengesi (t = ${b.time})`), head),
    h('div.stat-grid',
      h('div.stat', h('div.v', W(bal.in)), h('div.l', 'Giren ısı [W]')),
      h('div.stat', h('div.v', W(bal.out)), h('div.l', 'Çıkan ısı [W]')),
      h('div.stat', h('div.v', W(bal.imbalance)), h('div.l', 'Fark [W]')),
      h('div.stat', h('div.v', bal.pct == null ? '—' : fmt(bal.pct, 3)), h('div.l', 'Fark [%]'))),
    h('div.cht-verdict', text));
  if (!b.steady) {
    card.appendChild(h('div.faint', bal.storage
      ? `Zamana bağlı çözüm: fark, bölgelerde depolanan ısıyı da içerir. ${bal.storage.from} → ${b.time} arasındaki depolama ≈ ${W(bal.storage.W)} W.`
      : 'Zamana bağlı çözüm: fark, bölgelerde depolanan ısıyı da içerir (önceki zaman olmadığından depolama hesaplanamadı).'));
  }
  const ITEM = { source: 'Isı kaynağı', flow: 'Akışla taşınan', boundary: 'Dış sınır' };
  const rows = bal.items.map((it) => h('tr',
    h('td', ITEM[it.what] || it.what),
    h('td.mono', it.patch ? `${it.region} / ${it.patch}` : it.region),
    h('td.num', { class: it.W >= 0 ? 'cht-in' : 'cht-out' }, W(it.W)),
    h('td.faint', it.what === 'flow' ? `ṁ = ${num(Math.abs(it.mdot || 0), 4)} kg/s, T = ${num(it.Tbulk, 5)} K`
      : (it.Wrad ? `ışınım ${W(it.Wrad)} W` : ''))));
  card.appendChild(h('details.cht-details', h('summary', 'Kalemler (+ sisteme giren, − çıkan)'),
    h('div.tbl-scroll', h('table.tbl', h('tr', h('th', 'Kalem'), h('th', 'Yer'), h('th', 'Q [W]'), h('th', '')), rows)),
    h('div.faint', `Akışla taşınan ısı ṁ·cp·(T − Tref) ile hesaplanır (Tref = ${num(b.Tref, 5)} K). Bölge başına artık: kaynak + sınırlardan giren − akışla çıkan; yakınsamış çözümde ≈ 0.`),
    h('div.tbl-scroll', h('table.tbl', h('tr', h('th', 'Bölge'), h('th', 'Kaynak [W]'), h('th', 'Sınırlardan giren [W]'), h('th', 'Akışla çıkan [W]'), h('th', 'Artık [W]')),
      b.regions.map((g) => h('tr', h('td.mono', g.name), h('td.num', W(g.power)), h('td.num', W(g.Qboundary)), h('td.num', W(g.convOut)), h('td.num', W(g.residual))))))));
  return card;
}

/** Plain check of every heated solid: what it produces must leave through its surfaces. */
function sourceChecks(b) {
  const hs = b.regions.filter((g) => g.kind === 'solid' && g.power);
  if (!hs.length) return null;
  const box = h('div.stack.cht-src');
  for (const g of hs) {
    const outW = -g.Qboundary;
    const d = g.power ? Math.abs(outW - g.power) / Math.abs(g.power) * 100 : 0;
    box.appendChild(h('div', { class: d <= 2 ? 'cht-ok' : 'cht-warn' },
      `${g.name}: üretilen ${W(g.power)} W, yüzeylerinden çıkan ${W(outW)} W (fark %${fmt(d, 2)})`));
  }
  return box;
}

// ---- interfaces
function interfaceTable(b) {
  const tb = b.interfaces.map((i) => h('tr',
    h('td.mono', `${i.from} → ${i.to}`),
    h('td.num', W(i.Qfrom)), h('td.num', W(i.Qto)),
    h('td.num', { class: i.mismatchPct != null && i.mismatchPct > 2 ? 'cht-warn' : '' }, i.mismatchPct == null ? '—' : fmt(i.mismatchPct, 2)),
    h('td.num', num(i.area, 4))));
  return h('div.stack', h('div.form-heading', 'Arayüzlerden geçen ısı'),
    h('div.tbl-scroll', h('table.tbl', h('tr', h('th', 'Arayüz'), h('th', 'Çıkan taraf [W]'), h('th', 'Giren taraf [W]'), h('th', 'Fark [%]'), h('th', 'Alan [m²]')), tb)),
    h('div.faint', 'Arayüzden geçen ısı iki taraftan ayrı ayrı hesaplanır ve eşit olmalıdır; büyük fark, bölgeler arası bağlantının henüz yakınsamadığını gösterir. Yön: katıdan akışkana.'));
}

// ---- walls and interfaces: q, h, Nu
function wallTable(b, rerun) {
  const ps = b.patches.filter((p) => p.class !== 'open' && (p.class === 'interface' || Math.abs(p.Q) > 1e-12 || p.kind === 'fluid'));
  const hasRad = b.radiation;
  const tb = ps.map((p) => h('tr',
    h('td.mono', p.patch), h('td.mono', p.region), h('td', p.class === 'interface' && p.nbrRegion ? `arayüz → ${p.nbrRegion}` : (CLS[p.class] || p.class)),
    h('td.num', num(p.area, 4)), h('td.num', W(p.Q)), hasRad ? h('td.num', W(p.Qrad)) : null,
    h('td.num', num(p.qMean, 4)), h('td.num', num(Math.abs(p.qMin) > Math.abs(p.qMax) ? p.qMin : p.qMax, 4)), h('td.num', num(p.Tw, 5)), h('td.num', num(p.TwMax, 5)),
    h('td.num', num(p.h, 4)), h('td.num', num(p.Nu, 4))));
  const trefIn = input(C.Tref, (v) => { C.Tref = v.trim(); rerun(); }, { cls: 'num', placeholder: `${num(b.Tref, 5)} (otomatik)` });
  const lIn = input(C.L, (v) => { C.L = v.trim(); rerun(); }, { cls: 'num', placeholder: `${num(b.L, 4)} (otomatik)` });
  const lsrc = b.LSource && b.LSource.startsWith('inlet:') ? `giriş kesitinin hidrolik çapı (${b.LSource.slice(6)})`
    : (b.LSource === 'user' ? 'kullanıcı değeri' : 'alanın en küçük boyutu (giriş bulunamadı)');
  const fluid = b.regions.find((g) => g.kind === 'fluid');
  return h('div.stack',
    h('div.form-heading', 'Duvar ve arayüz ısı akısı, ısı taşınım katsayısı (h) ve Nusselt sayısı'),
    h('div.form',
      row('Referans sıcaklık Tref', trefIn, 'h = q / (Tw − Tref). Boş bırakılırsa girişteki akışkanın kütle ağırlıklı (bulk) sıcaklığı kullanılır. Bir ortam sıcaklığına göre h istiyorsanız o değeri girin.', { unit: 'K' }),
      row('Karakteristik uzunluk L', lIn, 'Nu = h·L / k_akışkan. Boş bırakılırsa giriş kesitinin hidrolik çapı (4·Alan / Çevre) kullanılır. Kanal ya da boru için hidrolik çap, düz levha için akış yönündeki uzunluk, silindir için çap uygundur.', { unit: 'm' })),
    // separate text nodes, so each phrase is translated on its own
    h('div.faint', `Tref = ${num(b.Tref, 5)} K (`, h('span', TREF_SRC[b.TrefSource] || b.TrefSource), `); L = ${num(b.L, 4)} m (`, h('span', lsrc), ')',
      fluid ? ['; ', h('span', `k_akışkan(Tref) = ${num(fluid.kappa, 4)} W/m·K`)] : null, '.'),
    h('div.tbl-scroll', h('table.tbl.cht-walls', h('tr', h('th', 'Yama'), h('th', 'Bölge'), h('th', 'Tür'), h('th', 'Alan [m²]'), h('th', 'Q [W]'),
      hasRad ? h('th', 'Işınım [W]') : null, h('th', 'q ort. [W/m²]'), h('th', 'q maks [W/m²]'), h('th', 'Tw ort. [K]'), h('th', 'Tw maks [K]'), h('th', 'h [W/m²K]'), h('th', 'Nu')), tb)),
    h('div.faint', 'Q ve q: pozitif = ısı o bölgeye giriyor, negatif = bölgeden çıkıyor. q maks, mutlak değerce en büyük yerel ısı akısıdır (işaretiyle). h ve Nu akışkan tarafında, yalnızca taşınımla geçen ısıdan (ışınım hariç) hesaplanır; ısı geçirmeyen duvarlarda boştur.'));
}

// ---- regions: temperatures and hot spots
function regionTable(b) {
  const tb = b.regions.map((g) => h('tr',
    h('td.mono', g.name), h('td', KIND[g.kind] || g.kind), h('td', g.material || '—'),
    h('td.num', num(g.Tmin, 5)), h('td.num', num(g.Tmax, 5)), h('td.num', num(g.Tmean, 5)), h('td.num', g.power ? W(g.power) : '—'),
    h('td', btn('En sıcak nokta', () => marker('max', g.maxAt, `en sıcak nokta: ${g.name} ${fmt(g.Tmax, 5)} K`, 'var(--danger)', true),
      { small: true, icon: 'pin', title: `(${g.maxAt.map((x) => fmt(x, 4)).join(' ')})` }))));
  const solids = b.regions.filter((g) => g.kind === 'solid');
  const hot = solids.length ? solids.reduce((a, c) => (c.Tmax > a.Tmax ? c : a)) : null;
  return h('div.stack',
    h('div.form-heading', 'Bölge sıcaklıkları'),
    hot ? h('div.cht-hot', `En sıcak katı: ${hot.name}, T maks = ${fmt(hot.Tmax, 5)} K (${fmt(hot.Tmax - 273.15, 4)} °C), konum (${hot.maxAt.map((x) => fmt(x, 4)).join(' ')})`) : null,
    h('div.tbl-scroll', h('table.tbl', h('tr', h('th', 'Bölge'), h('th', 'Tür'), h('th', 'Malzeme'), h('th', 'T min [K]'), h('th', 'T maks [K]'),
      h('th', 'T ort. [K]'), h('th', 'Isı kaynağı [W]'), h('th', '')), tb)),
    h('div.faint', 'Ortalama sıcaklık hücre hacmiyle ağırlıklıdır. "En sıcak nokta" düğmesi 3B görünümde en sıcak hücreyi işaretler.'));
}
