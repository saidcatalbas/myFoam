// Çok bölgeli (CHT) kurulum: bölgeler, malzemeler, ısı kaynakları, mesh'i bölgelere ayırma, arayüzler
import { api } from '../api.js';
import { S, refreshSummary, refreshMesh, runSteps, waitJob, setRegion, invalidateDicts } from '../store.js';
import { h, btn, iconBtn, section, toast, select, input, clear, empty, badge, fmt, row } from '../ui.js';
import { navigate } from '../actions.js';

const KIND = { fluid: 'akışkan', solid: 'katı' };

export default async function render(root, ctx) {
  let st;
  try {
    st = await api.get('cht', { case: S.case });
  } catch (e) {
    root.appendChild(h('div.error-box', e.message));
    return;
  }
  if (!st.isChtApp && !st.regions.length) {
    root.appendChild(empty('Bu vaka tek bölgeli. Katı–akışkan ısı transferi için iki yol var: CAD panelinde gövdeleri "Bölgelere ayır…" ile bölgelere ayırıp "Çok bölgeli olarak dışa aktar" derseniz bu vaka çok bölgeli vakaya dönüştürülür; ya da Vaka → Yeni vaka → chtMultiRegionSimpleFoam / chtMultiRegionFoam şablonuyla bölgeli bir vaka oluşturabilirsiniz.',
      'layers', h('span.hstack', btn('CAD paneli', () => navigate('cad'), { small: true, icon: 'cad', primary: true }), btn('Yeni vaka', () => navigate('case'), { small: true, icon: 'plus' }))));
    return;
  }
  root.appendChild(h('div.info-box',
    'Katı–akışkan eşlenik ısı transferinde her bölgenin kendi mesh\'i, alanları ve ayarları vardır. Akış: genel mesh\'i oluşturun → ',
    'her bölge bir hücre bölgesi (cellZone) olsun → "Bölgelere ayır" → sınır koşulları. Üst çubuktaki "Bölge" seçimi Fizik, Sınır Koşulları, ',
    'Başlangıç, Şemalar ve Çözüm Ayarları panellerinin hangi bölgeyi gösterdiğini belirler.'));
  for (const i of st.issues || []) root.appendChild(h(i.severity === 'error' ? 'div.error-box' : i.severity === 'warn' ? 'div.warn-box' : 'div.info-box', i.text));
  // CAD panelinden çok bölgeli model geldiyse bölge noktaları ve arayüz beklentisi oradan gelir; denetim adımı da eklenir
  const cad = st.cad || null;
  const splitSteps = () => st.splitSteps;        // sunucu listesi bölge denetimiyle (chtCheck) biter

  // ---- region table (editable copy)
  const rows = st.regions.map((r) => ({ name: r.name, kind: r.kind, material: r.material || (r.kind === 'solid' ? 'aluminium' : 'air'),
    T0: r.T0 ?? 300, power: r.power || 0, point: r.point ? r.point.join(' ') : '', _orig: r }));
  let rest = st.rest || '';
  const tbl = h('div.stack');
  const save = async () => {
    try {
      const body = { case: S.case, rest: rest || '', regions: rows.map((r) => ({ name: r.name.trim(), kind: r.kind, material: r.material,
        T0: r.T0, power: r.kind === 'solid' ? r.power : 0, point: r.point.trim() || null })) };
      const res = await api.post('cht/regions', body);
      toast(`Bölgeler kaydedildi${res.written && res.written.length ? ` (${res.written.length} dosya)` : ''}`, 'ok');
      invalidateDicts();
      await refreshSummary();
      ctx.rerender();
    } catch (e) { toast(e.message, 'error', 8000); }
  };
  const draw = () => {
    clear(tbl);
    const mats = st.materials;
    tbl.appendChild(h('div.cht-row.cht-head', h('span', 'Ad'), h('span', 'Tür'), h('span', 'Malzeme'), h('span', 'T₀ [K]'),
      h('span', 'Isı [W]'), h('span', 'Mesh'), h('span')));
    rows.forEach((r, i) => {
      const o = r._orig || {};
      const meshInfo = o.split ? badge('ayrıldı', 'ok') : o.zoneCells ? badge(`zone · ${fmtN(o.zoneCells)}`, 'info')
        : (rest === r.name ? badge('kalan hücreler', 'info') : badge(o.name ? 'zone yok' : 'yeni', o.name ? 'warn' : ''));
      tbl.appendChild(h('div.cht-row',
        input(r.name, (v) => { r.name = v; }, { cls: 'mono' }),
        select([['fluid', 'akışkan'], ['solid', 'katı']], r.kind, (v) => { r.kind = v; r.material = v === 'solid' ? 'aluminium' : 'air'; draw(); }),
        select(Object.entries(r.kind === 'solid' ? mats.solid : mats.fluid), r.material, (v) => { r.material = v; }),
        input(String(r.T0), (v) => { r.T0 = Number(v) || 300; }, { cls: 'num' }),
        r.kind === 'solid' ? input(String(r.power || 0), (v) => { r.power = Number(v) || 0; }, { cls: 'num', title: 'Bölgede düzgün dağılmış toplam ısı üretimi (fvOptions)' }) : h('span.faint', '—'),
        meshInfo,
        iconBtn('trash', 'Bölgeyi listeden çıkar (dosyaları silinmez)', () => { rows.splice(i, 1); draw(); })));
    });
    const restOpts = [['', '(yok — her hücre bir zone\'da)'], ...rows.filter((r) => r.kind === 'fluid').map((r) => [r.name, r.name])];
    tbl.appendChild(h('div.hstack.wrap',
      btn('Akışkan bölge', () => { rows.push({ name: uniqueName('fluid'), kind: 'fluid', material: 'air', T0: 300, power: 0, point: '' }); draw(); }, { small: true, icon: 'plus' }),
      btn('Katı bölge', () => { rows.push({ name: uniqueName('solid'), kind: 'solid', material: 'aluminium', T0: 300, power: 0, point: '' }); draw(); }, { small: true, icon: 'plus' }),
      h('span.grow'),
      btn('Kaydet', save, { small: true, primary: true, icon: 'check' })));
    tbl.appendChild(h('label.row', h('span.row-label', 'Zone\'suz hücreler →'), h('span.row-ctl', select(restOpts, rest, (v) => { rest = v; draw(); }))));
    tbl.appendChild(h('div.faint', 'Hiçbir hücre bölgesine (cellZone) girmeyen hücreler bu akışkan bölgeye katılır (ör. kanal içindeki hava).'));
  };
  const uniqueName = (base) => { let n = base; let k = 2; while (rows.some((r) => r.name === n)) n = base + k++; return n; };
  draw();
  root.appendChild(section('Bölgeler', { badge: h('span.badge', String(rows.length)) }, tbl));

  // ---- mesh zones and splitting
  const msec = section('Mesh ve bölgelere ayırma', {});
  if (!st.globalMesh && !st.split) {
    const dicts = S.summary.dicts || {};
    const fromCad = !!(st.cad && st.cad.file);
    msec.body.appendChild(h('div.warn-box', fromCad
      ? `Genel mesh yok. Bölgeler CAD modelinden (${st.cad.file}) geliyor: mesh'i Mesh panelinin snappyHexMesh sekmesindeki çok bölgeli sihirbazla oluşturun; mesh'ten sonra bölgelere ayırma kendiliğinden yapılır.`
      : 'Genel mesh yok. Önce blockMesh / snappyHexMesh ile mesh oluşturun.'));
    msec.body.appendChild(h('div.btn-row',
      fromCad ? btn('Çok bölgeli mesh sihirbazı', () => navigate('mesh', 'snappy'), { small: true, primary: true, icon: 'wand' }) : null,
      !fromCad && dicts['system/blockMeshDict'] && !dicts['system/snappyHexMeshDict'] ? btn('Mesh oluştur ve bölgelere ayır', async () => {
        const steps = [{ app: 'blockMesh' }, ...(dicts['system/topoSetDict'] ? [{ app: 'topoSet' }] : []), ...splitSteps()];
        const j = await runSteps(steps, 'mesh + bölgeler');
        const r = await waitJob(j.id);
        await refreshSummary(); await refreshMesh();
        if (r.status === 'done') toast('Mesh oluşturuldu ve bölgelere ayrıldı. Sıradaki adım: sınır koşulları.', 'ok', 6000);
        ctx.rerender();
      }, { small: true, primary: true, icon: 'layers', title: 'blockMesh → topoSet (katı bloklar) → bölgelere ayır → bölge alanları' }) : null,
      fromCad ? null : btn('Mesh paneline git', () => navigate('mesh'), { small: true, icon: 'grid' })));
  } else {
    const names = new Set(st.regions.map((r) => r.name));
    const zl = h('div.list');
    for (const z of st.zones) {
      zl.appendChild(h('div.item', h('div.item-main', h('div.item-title.mono', z.name), h('div.item-sub', `${fmtN(z.n)} hücre`)),
        names.has(z.name) ? badge('bölge', 'ok') : h('span.hstack',
          btn('katı ekle', () => { rows.push({ name: z.name, kind: 'solid', material: 'aluminium', T0: 300, power: 0, point: '' }); draw(); }, { small: true }),
          btn('akışkan ekle', () => { rows.push({ name: z.name, kind: 'fluid', material: 'air', T0: 300, power: 0, point: '' }); draw(); }, { small: true }))));
    }
    if (!st.zones.length) zl.appendChild(h('div.faint', 'Genel mesh\'te hücre bölgesi (cellZone) yok.'));
    msec.body.append(h('div.form-heading', 'Genel mesh\'teki hücre bölgeleri'), zl);
    if (st.unzoned) msec.body.appendChild(h('div.faint', `Zone'suz hücre: ${fmtN(st.unzoned)}${st.rest ? ` → ${st.rest}` : ' (bir akışkan bölgeye atanmalı)'}`));
    msec.body.appendChild(h('div.info-box',
      'Hücre bölgesi oluşturmanın yolları: (1) blockMesh + "Bölgeler & İşlemler" panelinde kutu/silindir seçip cellZone yapmak, ',
      '(2) snappyHexMesh ile her bölgeye aşağıdaki "Snappy bölge noktaları"ndan bir nokta vermek, (3) zone\'lu bir mesh içe aktarmak (Fluent, STAR…), ',
      '(4) CAD panelinde gövdeleri "Bölgelere ayır…" ile bölgelere ayırıp "Çok bölgeli olarak dışa aktar" demek (noktalar kendiliğinden hesaplanır).'));
    msec.body.appendChild(h('div.btn-row',
      btn(st.split ? 'Yeniden bölgelere ayır' : 'Bölgelere ayır', async () => {
        const j = await runSteps(splitSteps(), 'bölgelere ayır');
        const r = await waitJob(j.id);
        await refreshSummary(); await refreshMesh();
        if (r.status === 'done') toast('Mesh bölgelere ayrıldı; arayüzler ısıl olarak bağlandı', 'ok');
        ctx.rerender();
      }, { small: true, primary: !st.split, icon: 'layers', title: 'topoSet (zone\'suz hücreler) → splitMeshRegions -cellZonesOnly → bölge alanları' }),
      btn('Eksik alanları oluştur', async () => {
        const r = await api.post('action', { case: S.case, action: 'chtFields' });
        toast(r.message, 'ok', 6000); await refreshSummary(); ctx.rerender();
      }, { small: true, icon: 'wand', title: 'Bölge mesh\'lerine göre 0/<bölge>/ alanlarını oluşturur/tamamlar (mevcut koşullar korunur)' })));
  }
  root.appendChild(msec);

  // ---- snappy seed points
  if (S.summary.dicts && S.summary.dicts['system/snappyHexMeshDict'] || (S.summary.surfaces || []).length) {
    const ps = section('Snappy bölge noktaları', { open: rows.some((r) => r.point) && !cad },
      cad ? h('div.info-box', `Bu noktalar CAD modelinden (${cad.file}) kendiliğinden hesaplandı: her biri kendi bölgesinin en ferah yerindedir. Geometri değişirse elle düzeltmek yerine CAD panelinden yeniden dışa aktarın. `,
        btn('CAD paneli', () => navigate('cad'), { small: true, icon: 'cad', cls: 'box-btn' })) : null,
      h('div.faint', 'snappyHexMesh her noktadan ulaşılabilen hücreleri o bölgenin zone\'una koyar (locationsInMesh). Nokta, bölgenin içinde ve bir hücre yüzeyinin üstünde olmamalı. Kaydedince snappyHexMeshDict güncellenir; Mesh panelindeki sihirbaz da bu noktaları kullanır.'));
    for (const r of rows) {
      ps.body.appendChild(h('label.row', h('span.row-label.mono', r.name, h('span.faint', ` (${KIND[r.kind]})`)),
        h('span.row-ctl', input(r.point, (v) => { r.point = v; }, { placeholder: 'x y z (boş = yok)', cls: 'mono' }))));
    }
    ps.body.appendChild(h('div.btn-row', btn('Noktaları kaydet', save, { small: true, icon: 'check' })));
    root.appendChild(ps);
  }

  // ---- interfaces
  const split = st.regions.filter((r) => r.split);
  if (split.length) {
    const isec = section('Bölge arayüzleri', {});
    const seen = new Set();
    for (const r of split) {
      for (const p of r.interfaces) {
        const other = p.slice(r.name.length + 4);
        const key = [r.name, other].sort().join('|');
        if (seen.has(key)) continue;
        seen.add(key);
        isec.body.appendChild(h('div.item', h('div.item-main', h('div.item-title.mono', `${r.name} ⇄ ${other}`),
          h('div.item-sub', `${p} · ${other}_to_${r.name} — sıcaklık ve ısı akısı sürekli (turbulentTemperatureRadCoupledMixed)`)),
        btn('Sınır koşulu', () => { setRegion(r.name); navigate('boundary', `bc:${p}:T`); }, { small: true })));
      }
    }
    if (!seen.size) isec.body.appendChild(h('div.faint', 'Bölgeler birbirine değmiyor (arayüz yaması yok).'));
    isec.body.appendChild(h('div.faint', 'Temas direnci (ör. termal macun, oksit tabakası) için arayüz yamasında katman kalınlığı ve iletkenliği girin.'));
    root.appendChild(isec);
    if (st.regions.some((r) => r.kind === 'fluid' && r.split)) root.appendChild(radiationSection(ctx));
    const rsec = section('Bölge özeti', {});
    for (const r of st.regions) {
      rsec.body.appendChild(h('div.item', h('div.item-main', h('div.item-title.mono', r.name, h('span.faint', ` · ${KIND[r.kind]} · ${r.materialLabel || r.material || ''}`)),
        h('div.item-sub', `${r.patches.length} yama · alanlar: ${(r.fields || []).filter((f) => f !== 'cellToRegion').join(', ') || '—'}`,
          r.power ? h('span', ` · ısı kaynağı ${fmt(r.power)} W`) : null)),
      btn('Seç', () => setRegion(r.name), { small: true })));
    }
    root.appendChild(rsec);
  }
}

function fmtN(n) { return n == null ? '?' : Number(n).toLocaleString(globalThis.mfLocale ? globalThis.mfLocale() : 'tr-TR'); }

// ---------------------------------------------------------------------------
// thermal radiation per fluid region (constant/<fluid>/radiationProperties + boundaryRadiationProperties)
// ---------------------------------------------------------------------------
const RAD_MODELS = [['none', 'Yok'], ['fvDOM', 'fvDOM — saydam gaz (önerilen)'], ['P1', 'P1 — soğurucu ortam']];
const PATCH_CLASS = { interface: 'arayüz', wall: 'duvar', open: 'açıklık' };

function radiationSection(ctx) {
  const sec = section('Isıl ışınım', { open: false, cls: 'cht-rad' });
  sec.body.appendChild(h('div.faint', 'Yükleniyor…'));
  const load = async () => {
    try {
      const st = await api.get('cht/radiation', { case: S.case });
      drawRadiation(sec, st, load);
      if (st.regions.some((r) => r.model !== 'none')) sec.classList.add('open');
    } catch (e) {
      clear(sec.body);
      sec.body.appendChild(h('div.error-box', e.message));
    }
  };
  load();
  return sec;
}

function drawRadiation(sec, st, reload) {
  const body = clear(sec.body);
  body.appendChild(h('div.info-box',
    'Isıl ışınım, sıcak yüzeylerin birbirine ve çevreye ışıma yoluyla ısı vermesidir. Doğal taşınımın zayıf olduğu ya da ',
    'yüzey sıcaklıklarının yüksek olduğu durumlarda toplam ısı kaybının büyük bir kısmı ışınımla olabilir. Işınım yalnızca ',
    'akışkan bölgede çözülür; katılar opaktır ve yüzey yayıcılıklarıyla hesaba katılır. Hava gibi saydam gazlarda fvDOM ',
    'kullanın; P1 yalnızca soğurucu (optik olarak kalın) ortamlar içindir. Çözümden sonra Sonuçlar panelindeki enerji ',
    'dengesiyle ısının nereye gittiğini kontrol edin.'));
  const fluids = st.regions.filter((r) => r.split);
  if (!fluids.length) {
    body.appendChild(h('div.faint', 'Bölgelere ayrılmış akışkan bölge yok.'));
    return;
  }
  const finishOpts = st.finishes.map(([label, e]) => [String(e) + '|' + label, `${label} (${e})`]);
  for (const r of fluids) {
    const d = { model: r.model, absorption: r.absorption || 0, nPhi: r.nPhi || 2, nTheta: r.nTheta || 2,
      solverFreq: r.solverFreq || 1, em: Object.fromEntries(r.patches.map((p) => [p.patch, p.emissivity])) };
    const box = h('div.cht-rad-region');
    let absBeforeP1 = null;   // P1 needs a > 0: the value it replaced comes back when another model is picked
    const draw = () => {
      clear(box);
      box.appendChild(h('div.cht-rad-name', h('span.mono', r.name), h('span.faint', ' — akışkan bölge')));
      box.appendChild(row('Işınım modeli', select(RAD_MODELS, d.model, (v) => {
        d.model = v;
        if (v === 'P1' && !(d.absorption > 0)) { absBeforeP1 = d.absorption; d.absorption = 0.5; }
        else if (v !== 'P1' && absBeforeP1 !== null) { d.absorption = absBeforeP1; absBeforeP1 = null; }
        draw();
      }), 'fvDOM ışınım yoğunluğunu belirli yönlerde çözer ve saydam havada doğrudur. P1 tek bir alan (G) çözer; yalnızca ışınımı soğuran ortamlarda (duman, yanma gazı) güvenilirdir.'));
      if (d.model !== 'none') {
        box.appendChild(row('Soğurma katsayısı a', input(String(d.absorption), (v) => { d.absorption = Number(v) || 0; }, { cls: 'num' }),
          'Akışkanın ışınımı soğurma katsayısı. Kuru hava pratikte saydamdır (0). P1 için 0\'dan büyük olmalı (ör. 0.5).', { unit: '1/m' }));
        if (d.model === 'fvDOM') {
          box.appendChild(row('Yön sayısı (nPhi × nTheta)', h('span.hstack',
            input(String(d.nPhi), (v) => { d.nPhi = Math.max(1, parseInt(v, 10) || 2); }, { cls: 'num' }),
            h('span.faint', '×'),
            input(String(d.nTheta), (v) => { d.nTheta = Math.max(1, parseInt(v, 10) || 2); }, { cls: 'num' })),
          '3B\'de 4·nPhi·nTheta ışın yönü çözülür: 2×2 = 16 yön hızlıdır; daha fazla yön daha doğru ama daha yavaştır.'));
        }
        box.appendChild(row('Çözüm sıklığı', input(String(d.solverFreq), (v) => { d.solverFreq = Math.max(1, parseInt(v, 10) || 1); }, { cls: 'num' }),
          'Işınımın kaç iterasyonda bir çözüleceği. 1 önerilir: daha seyrek çözüm, ısıtılan katılarda salınıma yol açabilir.', { unit: 'iter.' }));
        const tb = h('tbody');
        for (const p of r.patches) {
          const inp = input(String(d.em[p.patch]), (v) => { d.em[p.patch] = v; }, { cls: 'num' });
          const fin = select(finishOpts, '', (v) => {
            if (!v) return;
            const e = v.split('|')[0];
            d.em[p.patch] = e;
            inp.value = e;
          }, { placeholder: 'Yüzey seç…' });
          const cls = p.class === 'interface' && p.nbr ? `arayüz → ${p.nbr}` : (PATCH_CLASS[p.class] || p.class);
          const defTitle = p.nbrMaterial ? `${p.nbr} malzemesinin (${p.nbrMaterial}) tipik değeri` : '';
          tb.appendChild(h('tr', h('td', h('div.mono', p.patch), h('div.faint', cls)), h('td.cht-rad-em', inp), h('td', fin),
            h('td.num', { title: defTitle }, fmt(p.default, 3),
              iconBtn('undo', 'Varsayılana döndür', () => { d.em[p.patch] = String(p.default); inp.value = String(p.default); }))));
        }
        box.appendChild(h('div.tbl-scroll', h('table.tbl.cht-rad-tbl',
          h('thead', h('tr', h('th', 'Yama'), h('th', 'Yayıcılık ε'), h('th', 'Yüzey'), h('th', 'Varsayılan'))), tb)));
        box.appendChild(h('div.faint', 'Yayıcılık 0–1 arasıdır: parlak metal ≈ 0.05, oksitli/eloksallı metal 0.6–0.8, boya, plastik ve devre kartı ≈ 0.9. Arayüzlerde katının yüzeyi esas alınır (varsayılan, katının malzemesinden gelir). Açıklıklar (giriş/çıkış) kara cisim (1) sayılır: ışınım oradan dışarı çıkar.'));
      }
      for (const w of r.warnings || []) box.appendChild(h('div.warn-box', w));
      box.appendChild(h('div.btn-row', btn('Uygula', async () => {
        const em = {};
        for (const [k, v] of Object.entries(d.em)) em[k] = Number(v);
        const res = await api.post('cht/radiation', { case: S.case, region: r.name, model: d.model, emissivity: em,
          absorption: d.absorption, nPhi: d.nPhi, nTheta: d.nTheta, solverFreq: d.solverFreq });
        toast(d.model === 'none' ? `${r.name}: ışınım kapatıldı` : `${r.name}: ${d.model} ışınımı ayarlandı (${(res.changed || []).length} dosya)`, 'ok', 6000);
        invalidateDicts();
        await refreshSummary();
        await reload();
      }, { small: true, primary: true, icon: 'check', title: 'radiationProperties, boundaryRadiationProperties, G/IDefault ve qr alanları ile arayüz koşullarını yazar' })));
    };
    draw();
    body.appendChild(box);
  }
}
