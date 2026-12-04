// Geçmiş paneli: vaka kurulumunun anlık görüntüleri (system, constant, 0, 0.orig, .myfoam) — al, karşılaştır, tek tıkla geri dön
import { api } from '../api.js';
import { S, refreshSummary, refreshMesh, invalidateDicts, emit, scope } from '../store.js';
import { h, btn, icon, iconBtn, section, toast, modal, confirmDialog, promptDialog, toggle, row, input, select, clear, bytes, ago, empty, menu, debounce } from '../ui.js';

// panel state that survives re-rendering (selected snapshot, comparison target, open file diff)
const P = { case: null, sel: null, cmp: 'current', open: null };
const STATUS = {
  changed: { mark: '~', label: 'değişti' },
  added: { mark: '+', label: 'eklendi' },
  removed: { mark: '−', label: 'silindi' },
};

const when = (t) => new Date(t * 1000).toLocaleString(mfLocale());
const nDiff = (s) => { const d = s.diffCurrent || {}; return (d.added || 0) + (d.removed || 0) + (d.changed || 0); };

export default async function render(root, ctx) {
  const sc = scope();
  let snaps = [];
  let keepAuto = 20;
  let token = 0;        // newest list request
  let dtoken = 0;       // newest comparison request
  ctx.head.append(btn('Anlık görüntü al', () => createDialog(), { icon: 'plus', primary: true, small: true,
    title: 'Şimdiki kurulumu etiketli bir anlık görüntü olarak sakla' }));
  const list = h('div.list.hist-list');
  const lsec = section('Anlık görüntüler', { actions: [iconBtn('refresh', 'Yenile', () => load())] }, list);
  const detail = h('div.stack.hist-detail');
  const foot = h('div.faint');
  root.append(
    h('div.muted', 'myFoam vakanın kurulum dosyalarının (system, constant, 0, 0.orig ve .myfoam ayarları) anlık görüntülerini saklar. Çözücü değişikliği, şablon yenileme, 0.orig → 0 kopyalama ve geri yükleme gibi riskli işlemlerden önce otomatik görüntü alınır. "Geri dön" kurulumu o işlemden önceki hâline tek tıkla döndürür; dönmeden önce şimdiki durum da saklandığı için bu da geri alınabilir.'),
    lsec, detail, foot);

  async function load() {
    if (!S.case) return;
    const my = ++token;
    let r;
    try { r = await api.get('snapshots', { case: S.case }); } catch (e) {
      clear(list).appendChild(h('div.error-box', e.message || String(e)));
      return;
    }
    if (my !== token) return;
    snaps = r.snapshots || [];
    keepAuto = r.keepAuto || keepAuto;
    if (P.case !== S.case) { P.case = S.case; P.sel = null; P.cmp = 'current'; P.open = null; }
    if (P.sel && !snaps.some((s) => s.id === P.sel)) { P.sel = null; P.open = null; }
    if (P.cmp !== 'current' && !snaps.some((s) => s.id === P.cmp)) P.cmp = 'current';
    if (!P.sel && snaps.length) P.sel = snaps[0].id;
    drawList();
    foot.textContent = `Otomatik anlık görüntülerin son ${keepAuto} tanesi tutulur; elle alınanlar ve sabitlenenler otomatik silinmez. Tek tek dosya sürümleri için: Dosyalar → dosya → Geçmiş sürümler.`;
    await drawDetail();
  }

  function drawList() {
    clear(list);
    if (!snaps.length) {
      list.appendChild(empty('Henüz anlık görüntü yok. "Anlık görüntü al" ile şimdiki kurulumu saklayın; riskli işlemlerden önce myFoam kendisi de alır.', 'clock',
        btn('Şimdi anlık görüntü al', () => createDialog(), { small: true, primary: true, icon: 'plus' })));
      return;
    }
    for (const s of snaps) list.appendChild(item(s));
  }

  function item(s) {
    const nd = nDiff(s);
    const d = s.diffCurrent || {};
    const kind = s.auto ? (s.pinned ? 'otomatik · sabit' : 'otomatik') : 'elle';
    const it = h('div.item.hist-item', { class: (s.id === P.sel ? 'active' : '') + (s.auto ? ' auto' : ''), dataset: { snap: s.id } },
      icon(s.auto ? 'clock' : 'save', 16),
      h('div.item-main',
        h('div.item-title', { title: s.label || s.id }, s.label || s.id),
        h('div.item-sub', [when(s.time), ago(s.time), kind, `${s.nFiles} dosya`, bytes(s.bytes || 0), s.includeMesh ? 'mesh dahil' : null,
          s.app || null].filter(Boolean).join(' · '))),
      h('span.badge', { class: nd ? 'warn' : 'ok',
        title: nd ? `Şimdiki kuruluma göre: ${d.changed || 0} dosya değişti, ${d.added || 0} eklendi, ${d.removed || 0} silindi` : 'Şimdiki kurulum bu anlık görüntüyle aynı' },
      nd ? `${nd} fark` : 'aynı'),
      nd ? btn('Geri dön', () => restoreAll(s), { small: true, icon: 'undo', cls: 'hist-back',
        title: 'Kurulumu bu anlık görüntüdeki hâline getir (şimdiki durum önce otomatik saklanır)' }) : null,
      iconBtn('dots', 'İşlemler', (e) => itemMenu(e.currentTarget, s)));
    it.addEventListener('click', (e) => {
      if (e.target.closest('button')) return;
      if (P.sel === s.id) return;
      P.sel = s.id; P.cmp = 'current'; P.open = null;
      drawList(); drawDetail();
    });
    return it;
  }

  function itemMenu(anchor, s) {
    menu(anchor, [
      { label: 'Şimdiki kurulumla karşılaştır', icon: 'copy', onClick: () => { P.sel = s.id; P.cmp = 'current'; P.open = null; drawList(); drawDetail(); } },
      { label: 'Geri dön (tümünü geri yükle)', icon: 'undo', disabled: !nDiff(s), onClick: () => restoreAll(s).catch((e) => toast(e.message, 'error')) },
      { label: 'Etiketi değiştir…', onClick: async () => {
        const v = await promptDialog('Yeni etiket', s.label || '');
        if (v === null) return;
        await api.post('snapshots/update', { case: S.case, id: s.id, label: v });
        load();
      } },
      s.auto ? { label: s.pinned ? 'Sabitlemeyi kaldır' : 'Sabitle (otomatik temizlemede silinmesin)', icon: 'pin', onClick: async () => {
        await api.post('snapshots/update', { case: S.case, id: s.id, pinned: !s.pinned });
        load();
      } } : null,
      '-',
      { label: 'Sil…', icon: 'trash', danger: true, onClick: async () => {
        if (!await confirmDialog(`"${s.label || s.id}" anlık görüntüsü kalıcı olarak silinsin mi? Bu işlem geri alınamaz; vakanın kendi dosyaları değişmez.`, { danger: true, ok: 'Sil' })) return;
        await api.post('snapshots/delete', { case: S.case, id: s.id });
        toast('Anlık görüntü silindi', 'ok');
        load();
      } },
    ].filter(Boolean));
  }

  async function drawDetail() {
    const my = ++dtoken;
    const s = snaps.find((x) => x.id === P.sel);
    if (!s) { clear(detail); return; }
    const other = P.cmp === 'current' ? null : snaps.find((x) => x.id === P.cmp);
    // older → newer: a snapshot against the current state, or the older of two snapshots first
    const [a, b] = !other ? [s.id, 'current'] : (other.time < s.time ? [other.id, s.id] : [s.id, other.id]);
    let r;
    try { r = await api.get('snapshots/diff', { case: S.case, a, b }); } catch (e) {
      if (my === dtoken) clear(detail).appendChild(h('div.error-box', e.message || String(e)));
      return;
    }
    if (my !== dtoken) return;
    clear(detail);
    const vsNow = b === 'current';
    const cmpSel = select([['current', 'Şimdiki kurulum'], ...snaps.filter((x) => x.id !== s.id).map((x) => [x.id, `${x.label || x.id} — ${when(x.time)}`])],
      P.cmp, (v) => { P.cmp = v; P.open = null; drawDetail(); });
    const c = r.counts;
    const files = h('div.hist-files');
    const sec = section(`Karşılaştırma: ${s.label || s.id}`, { cls: 'hist-cmp' },
      h('div.form', row('Karşılaştır', cmpSel)),
      h('div.hist-dir', h('span.mono', r.a.label), icon('arrow', 13), h('span.mono', r.b.label)),
      h('div.hstack.hist-counts',
        h('span.badge.warn', `${c.changed} değişti`), h('span.badge.info', `${c.added} eklendi`), h('span.badge.error', `${c.removed} silindi`),
        h('span.badge', `${c.same} aynı`)),
      files);
    detail.appendChild(sec);
    if (s.skipped && s.skipped.length) {
      sec.body.appendChild(h('div.warn-box', `Bu anlık görüntüye alınmayan dosyalar (çok büyük): ${s.skipped.map((x) => x.path).join(', ')}`));
    }
    if (!r.files.length) {
      files.appendChild(h('div.ok-box', vsNow ? 'Fark yok: şimdiki kurulum bu anlık görüntüyle aynı.' : 'Fark yok: iki anlık görüntü aynı.'));
      return;
    }
    if (vsNow) {
      sec.body.appendChild(h('div.btn-row.end',
        btn('Hepsini geri yükle (bu görüntüye dön)', () => restoreAll(s), { primary: true, small: true, icon: 'undo',
          title: 'Değişen dosyalar geri yazılır, sonradan eklenenler kaldırılır; şimdiki durum önce otomatik saklanır' })));
    }
    for (const f of r.files) files.appendChild(fileRow(f, a, b, vsNow ? s : null));
  }

  function fileRow(f, a, b, snap) {
    const st = STATUS[f.status] || { mark: '?', label: f.status };
    const sizes = f.status === 'changed' ? `${bytes(f.sizeA)} → ${bytes(f.sizeB)}` : bytes(f.sizeA ?? f.sizeB ?? 0);
    const box = h('div.hist-diffbox');
    const key = `${a}|${b}|${f.path}`;
    const toggleDiff = async () => {
      if (box.firstChild) { clear(box); P.open = null; return; }
      P.open = key;
      box.appendChild(h('div.faint', 'yükleniyor…'));
      try {
        const d = await api.get('snapshots/filediff', { case: S.case, a, b, path: f.path });
        clear(box).appendChild(diffView(d));
      } catch (e) { clear(box).appendChild(h('div.error-box', e.message || String(e))); }
    };
    const restoreBtn = snap ? (f.status === 'added'
      ? btn('Kaldır', () => restoreFile(snap, f.path, true), { small: true, icon: 'trash',
        title: 'Bu dosya anlık görüntüde yoktu: kaldırılır (şimdiki durum önce otomatik saklanır)' })
      : btn('Geri yükle', () => restoreFile(snap, f.path, false), { small: true, icon: 'undo',
        title: 'Yalnızca bu dosyayı anlık görüntüdeki hâline getir (şimdiki durum önce otomatik saklanır)' })) : null;
    const head = h('div.hist-file', { class: f.status, title: `${f.path} — ${st.label}` },
      h('span.hist-mark', st.mark), h('span.mono.grow.hist-path', f.path), h('span.faint', sizes),
      btn('Fark', () => toggleDiff(), { small: true, ghost: true, title: 'Satır satır farkı göster' }), restoreBtn);
    head.addEventListener('click', (e) => { if (!e.target.closest('button')) toggleDiff(); });
    const wrap = h('div', head, box);
    if (P.open === key) toggleDiff();
    return wrap;
  }

  function diffView(d) {
    if (d.binary) return h('div.muted', 'İkili dosya: metin farkı gösterilemiyor.');
    if (d.tooBig) return h('div.muted', 'Dosya metin farkı göstermek için çok büyük.');
    if (!d.diff) return h('div.muted', 'İçerik aynı.');
    const pre = h('pre.hist-diff');
    for (const ln of d.diff.split('\n')) {
      if (!ln && pre.lastChild) continue;
      const cls = ln.startsWith('+++') || ln.startsWith('---') ? 'fh' : ln.startsWith('@@') ? 'hunk' : ln[0] === '+' ? 'add' : ln[0] === '-' ? 'del' : '';
      pre.appendChild(h('span', { class: cls }, ln + '\n'));
    }
    return h('div', pre, d.truncated ? h('div.faint', 'Fark çok uzun; ilk satırlar gösteriliyor.') : null);
  }

  async function afterRestore(r) {
    invalidateDicts();
    if (r.meshTouched) await refreshMesh().catch(() => {});
    await refreshSummary().catch(() => {});
    emit('files-changed', '*');
    await load();
  }

  async function restoreAll(s) {
    const r = await api.post('snapshots/restore', { case: S.case, id: s.id });
    await afterRestore(r);
    if (!r.restored.length && !r.removed.length) { toast('Kurulum zaten bu anlık görüntüyle aynı', 'info'); return; }
    toast(h('span', `"${s.label || s.id}" durumuna dönüldü: ${r.restored.length} dosya geri yüklendi, ${r.removed.length} dosya kaldırıldı. `,
      r.pre ? h('a.hist-undo', { href: '#', onclick: (e) => { e.preventDefault(); undo(r.pre); } }, 'Geri al') : null), 'ok', 9000);
    for (const n of r.notes || []) toast(n, 'warn', 9000);
  }

  async function restoreFile(s, path, remove) {
    const r = await api.post('snapshots/restore', { case: S.case, id: s.id, paths: [path] });
    await afterRestore(r);
    toast(h('span', remove ? `${path} kaldırıldı. ` : `${path} anlık görüntüdeki hâline getirildi. `,
      r.pre ? h('a.hist-undo', { href: '#', onclick: (e) => { e.preventDefault(); undo(r.pre); } }, 'Geri al') : null), 'ok', 7000);
  }

  async function undo(preId) {
    try {
      const r = await api.post('snapshots/restore', { case: S.case, id: preId });
      await afterRestore(r);
      toast('Geri alındı: kurulum geri yüklemeden önceki hâline döndü', 'ok');
    } catch (e) { toast(e.message || String(e), 'error'); }
  }

  function createDialog() {
    const st = { mesh: false };
    const inp = input('', null, { placeholder: 'ör. k-omega SST ile çalışan kurulum' });
    modal({
      title: 'Anlık görüntü al',
      body: h('div.form',
        row('Etiket', inp),
        row('Mesh\'i de dahil et', toggle(false, (v) => { st.mesh = v; }),
          'constant/polyMesh, constant/triSurface ve mesh bilgi alanları (cellLevel…) de saklanır; büyük olabilir. Kapalıyken yalnızca kurulum dosyaları saklanır.'),
        h('div.faint', 'Saklananlar: system/, constant/ (mesh hariç), 0/, 0.orig/ ve .myfoam ayarları. Önceki görüntüyle aynı dosyalar ek yer kaplamaz.')),
      actions: [{ label: 'Vazgeç' }, { label: 'Kaydet', primary: true, icon: 'save', onClick: async () => {
        const r = await api.post('snapshots/create', { case: S.case, label: inp.value.trim(), includeMesh: st.mesh });
        P.sel = r.snapshot.id; P.cmp = 'current'; P.open = null;
        toast(`Anlık görüntü alındı: ${r.snapshot.label || r.snapshot.id} (${r.snapshot.nFiles} dosya)`, 'ok');
        await load();
      } }],
    });
  }

  sc.on('files-changed', debounce(() => load(), 700));
  await load();
  return () => sc.dispose();
}
