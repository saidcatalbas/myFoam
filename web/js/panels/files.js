// Dosyalar paneli: dosya ağacı + kod editörü + log görüntüleyici
import { api } from '../api.js';
import { S, invalidateDicts, refreshMesh, refreshSummary, scope, emit } from '../store.js';
import { h, btn, icon, iconBtn, section, toast, clear, bytes, ago, confirmDialog, promptDialog, modal, menu, empty } from '../ui.js';
import { CodeEditor } from '../editor.js';
import { LogView } from '../logview.js';
import { navigate } from '../actions.js';

let current = null;
const openDirs = new Set(['system', 'constant', '0']);

export default async function render(root, ctx) {
  const sc = scope();
  const treeBox = h('div.tree');
  const pathEl = h('span.mono.grow', '—');
  const status = h('span.faint');
  const edHost = h('div.editor-box');
  let ed = null;
  let lv = null;
  const bar = h('div.hstack', icon('file', 14), pathEl, status,
    iconBtn('save', 'Kaydet (Ctrl+S)', () => save()),
    iconBtn('check', 'OpenFOAM ile doğrula (foamDictionary)', () => verify()),
    iconBtn('undo', 'Geçmiş sürümler', () => historyDialog()),
    iconBtn('download', 'İndir', () => current && window.open(api.downloadUrl(S.case, current))),
    iconBtn('dots', 'Diğer', (e) => menu(e.currentTarget, [
      { label: 'Yeni dosya…', icon: 'plus', onClick: newFile },
      { label: 'Yeniden adlandır…', disabled: !current, onClick: rename },
      { label: 'Kopyala…', icon: 'copy', disabled: !current, onClick: copy },
      '-',
      { label: 'Sil', icon: 'trash', danger: true, disabled: !current, onClick: del },
    ])));
  root.append(section('Vaka dosyaları', { actions: [iconBtn('refresh', 'Yenile', () => loadTree())] }, treeBox), bar, edHost);

  async function loadTree() {
    const r = await api.get('tree', { case: S.case });
    clear(treeBox);
    drawNodes(treeBox, r.tree);
  }
  function drawNodes(host, nodes) {
    for (const n of nodes) {
      if (n.dir) {
        const open = openDirs.has(n.path);
        const row = h('div.tree-node', icon(open ? 'chevD' : 'chevR', 12), icon('folder', 13), h('span', n.name));
        const kids = h('div.tree-kids', { style: { display: open ? '' : 'none' } });
        row.addEventListener('click', async () => {
          const o = kids.style.display === 'none';
          kids.style.display = o ? '' : 'none';
          row.firstChild.replaceWith(icon(o ? 'chevD' : 'chevR', 12));
          if (o) openDirs.add(n.path); else openDirs.delete(n.path);
          if (o && n.lazy && !kids.children.length) {
            const r = await api.get('tree', { case: S.case, path: n.path });
            drawNodes(kids, r.tree);
          }
        });
        host.append(row, kids);
        if (n.children) drawNodes(kids, n.children);
      } else {
        const row = h('div.tree-node', { class: n.path === current ? 'active' : '', title: `${n.path} · ${bytes(n.size)} · ${ago(n.mtime)}` },
          h('span', { style: { width: '12px' } }), icon(/^log/.test(n.name) ? 'terminal' : 'file', 13), h('span', n.name), h('span.sz', bytes(n.size)));
        row.addEventListener('click', () => open(n.path));
        host.appendChild(row);
      }
    }
  }

  async function open(path, line) {
    if (ed && ed.isDirty() && !await confirmDialog(`${current} kaydedilmedi. Değişiklikler atılsın mı?`)) return;
    current = path;
    pathEl.textContent = path;
    for (const el of treeBox.querySelectorAll('.tree-node')) el.classList.toggle('active', el.title.startsWith(path + ' '));
    const isLog = /(^|\/)log[.-]/.test(path) || path.endsWith('.log');
    const r = await api.get('file', { case: S.case, path, ...(isLog ? { tail: 3000000 } : {}) });
    status.textContent = `${bytes(r.size)}${r.truncated ? ' (kısaltıldı)' : ''}${r.foamBinary ? ' · binary format' : ''}`;
    if (ed) { ed.dispose(); ed = null; }
    if (lv) { lv.dispose(); lv = null; }
    clear(edHost);
    if (isLog) {
      lv = new LogView(edHost, { follow: false });
      lv.setText(r.text);
      if (line) lv.gotoLine(line);
      return;
    }
    const lang = /\.(sh|bash)$|Allrun|Allclean/.test(path) ? 'shell' : (r.binary || /\.(stl|obj|vtk|vtp|csv|dat|xy)$/i.test(path) ? 'plain' : 'foam');
    const ro = r.binary || r.foamBinary || r.truncated || r.size > 8_000_000;
    ed = new CodeEditor(edHost, { value: r.text, language: lang, readOnly: ro, onSave: () => save() });
    if (ro) status.textContent += ' · salt okunur';
    if (line) setTimeout(() => ed.gotoLine(line, { flash: true }), 50);
  }

  async function save() {
    if (!ed || !current) return;
    const r = await api.put('file', { case: S.case, path: current }, ed.getValue());
    ed.markClean();
    invalidateDicts(current);
    if (r.errors && r.errors.length) {
      ed.setMarkers(r.errors.map((e) => ({ line: e.line || 1, severity: 'error', message: e.message })));
      toast(`Kaydedildi ama sözdizimi hatası var: ${r.errors[0].message}`, 'warn', 6000);
    } else {
      ed.clearMarkers();
      toast('Kaydedildi', 'ok', 1500);
    }
    if (current.includes('polyMesh')) refreshMesh();
    refreshSummary();
    emit('files-changed', current);
  }

  async function verify() {
    if (!current) return;
    if (ed && ed.isDirty()) await save();
    const r = await api.post('foamDictionary', { case: S.case, path: current });
    if (r.rc === 0) { toast('OpenFOAM dosyayı sorunsuz okudu ✓', 'ok'); ed && ed.clearMarkers(); return; }
    const markers = r.issues.filter((i) => i.where && i.where.line).map((i) => ({ line: i.where.line, severity: 'error', message: i.title + ': ' + i.message }));
    if (ed && markers.length) { ed.setMarkers(markers); ed.gotoLine(markers[0].line); }
    modal({ title: 'foamDictionary hatası', body: h('div.stack', ...r.issues.map((i) => h('div.error-box', h('b', i.title), h('div', i.message))),
      h('pre.evidence', r.output.slice(-4000))), wide: true });
  }

  async function historyDialog() {
    if (!current) return;
    const r = await api.get('history', { case: S.case, path: current });
    const body = h('div.list');
    if (!r.versions.length) body.appendChild(h('div.muted', 'Bu dosyanın kayıtlı eski sürümü yok. (myFoam her değişiklikten önce otomatik yedek alır.)'));
    const m = modal({ title: `Geçmiş: ${current}`, body });
    for (const v of r.versions) {
      body.appendChild(h('div.item', icon('clock', 14), h('div.item-main', h('div.item-title', new Date(v.time * 1000).toLocaleString(mfLocale())), h('div.item-sub', bytes(v.size))),
        btn('Geri yükle', async () => {
          await api.post('history/restore', { case: S.case, path: current, id: v.id });
          invalidateDicts(current);
          toast('Geri yüklendi', 'ok');
          m.close();
          open(current);
        }, { small: true })));
    }
  }

  async function newFile() {
    const p = await promptDialog('Yeni dosya yolu (vaka içinde)', 'system/');
    if (!p) return;
    await api.put('file', { case: S.case, path: p }, '');
    await loadTree();
    open(p);
  }
  async function rename() {
    const p = await promptDialog('Yeni yol', current);
    if (!p || p === current) return;
    await api.post('file/rename', { case: S.case, path: current, to: p });
    current = p;
    await loadTree();
    open(p);
  }
  async function copy() {
    const p = await promptDialog('Kopya yolu', current + '.copy');
    if (!p) return;
    await api.post('file/copy', { case: S.case, path: current, to: p });
    await loadTree();
  }
  async function del() {
    if (!await confirmDialog(`${current} silinsin mi? (yedeği geçmişte kalır)`, { danger: true, ok: 'Sil' })) return;
    await api.post('file/delete', { case: S.case, path: current });
    invalidateDicts(current);
    current = null;
    if (ed) { ed.dispose(); ed = null; }
    clear(edHost);
    await loadTree();
  }

  await loadTree();
  const f = ctx.focus && typeof ctx.focus === 'object' && !Array.isArray(ctx.focus) ? ctx.focus : null;
  if (f && f.file) await open(f.file, f.line);
  else if (current) await open(current);
  else edHost.appendChild(empty('Düzenlemek için bir dosya seçin. Değişiklikler kaydedilmeden önce otomatik yedeklenir.', 'file'));
  return () => { sc.dispose(); if (ed) ed.dispose(); if (lv) lv.dispose(); };
}
