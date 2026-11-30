// Çok bölgeli (CHT) kurulum: bölgeler, malzemeler, ısı kaynakları, mesh'i bölgelere ayırma, arayüzler
import { api } from '../api.js';
import { S, refreshSummary, refreshMesh, runSteps, waitJob, setRegion, invalidateDicts } from '../store.js';
import { h, btn, iconBtn, section, toast, select, input, clear, empty, badge, fmt } from '../ui.js';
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
    root.appendChild(empty('Bu vaka tek bölgeli. Katı–akışkan ısı transferi için Vaka → Yeni vaka → chtMultiRegionSimpleFoam / chtMultiRegionFoam şablonuyla bölgeli bir vaka oluşturun.',
      'layers', btn('Yeni vaka', () => navigate('case'), { small: true, icon: 'plus' })));
    return;
  }
  root.appendChild(h('div.info-box',
    'Katı–akışkan eşlenik ısı transferinde her bölgenin kendi mesh\'i, alanları ve ayarları vardır. Akış: genel mesh\'i oluşturun → ',
    'her bölge bir hücre bölgesi (cellZone) olsun → "Bölgelere ayır" → sınır koşulları. Üst çubuktaki "Bölge" seçimi Fizik, Sınır Koşulları, ',
    'Başlangıç, Şemalar ve Çözüm Ayarları panellerinin hangi bölgeyi gösterdiğini belirler.'));
  for (const i of st.issues || []) root.appendChild(h(i.severity === 'warn' ? 'div.warn-box' : 'div.info-box', i.text));

  // ---- region table (editable copy)
  const rows = st.regions.map((r) => ({ name: r.name, kind: r.kind, material: r.material || (r.kind === 'solid' ? 'aluminium' : 'air'),
    T0: r.T0 ?? 300, power: r.power || 0, point: r.point ? r.point.join(' ') : '', _orig: r }));
  let rest = st.rest || '';
  const tbl = h('div.stack');
  const save = async () => {
    try {
      const body = { case: S.case, rest: rest || null, regions: rows.map((r) => ({ name: r.name.trim(), kind: r.kind, material: r.material,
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
    msec.body.appendChild(h('div.warn-box', 'Genel mesh yok. Önce blockMesh / snappyHexMesh ile mesh oluşturun.'));
    msec.body.appendChild(h('div.btn-row',
      dicts['system/blockMeshDict'] && !dicts['system/snappyHexMeshDict'] ? btn('Mesh oluştur ve bölgelere ayır', async () => {
        const steps = [{ app: 'blockMesh' }, ...(dicts['system/topoSetDict'] ? [{ app: 'topoSet' }] : []), ...st.splitSteps];
        const j = await runSteps(steps, 'mesh + bölgeler');
        const r = await waitJob(j.id);
        await refreshSummary(); await refreshMesh();
        if (r.status === 'done') toast('Mesh oluşturuldu ve bölgelere ayrıldı. Sıradaki adım: sınır koşulları.', 'ok', 6000);
        ctx.rerender();
      }, { small: true, primary: true, icon: 'layers', title: 'blockMesh → topoSet (katı bloklar) → bölgelere ayır → bölge alanları' }) : null,
      btn('Mesh paneline git', () => navigate('mesh'), { small: true, icon: 'grid' })));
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
      '(2) snappyHexMesh ile her bölgeye aşağıdaki "Snappy bölge noktaları"ndan bir nokta vermek, (3) zone\'lu bir mesh içe aktarmak (Fluent, STAR…).'));
    msec.body.appendChild(h('div.btn-row',
      btn(st.split ? 'Yeniden bölgelere ayır' : 'Bölgelere ayır', async () => {
        const j = await runSteps(st.splitSteps, 'bölgelere ayır');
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
    const ps = section('Snappy bölge noktaları', { open: rows.some((r) => r.point) },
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
