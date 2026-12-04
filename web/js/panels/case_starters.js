// "Hazır başlangıç vakaları": ready, parametrised starter cases (server/starters.py registry, /api/starters) inside the
// new-case wizard. drawStarters() renders the list + parameter form, createStarter() creates the case, opens it and
// offers to run the returned pipeline (mesh → … → solver).
import { api } from '../api.js';
import { S, openCase, runSteps } from '../store.js';
import { h, btn, icon, toast, modal, input, select, row, clear, empty, toggle } from '../ui.js';
import { navigate } from '../actions.js';

let cache = null;

async function list() {
  if (!cache) cache = (await api.get('starters')).starters || [];
  return cache;
}

/** List grouped by category; selecting one shows its parameter form. st.starter / st.sparams hold the choice. */
export async function drawStarters(root, st) {
  root.appendChild(h('div.muted', 'yükleniyor…'));
  let items;
  try { items = await list(); } catch (e) { clear(root); root.appendChild(empty(`Başlangıç vakaları alınamadı: ${e.message}`, 'alert')); return; }
  clear(root);
  if (!items.length) { root.appendChild(empty('Kayıtlı başlangıç vakası yok.', 'info')); return; }
  if (!st.sparams) st.sparams = {};
  const byCat = {};
  for (const s of items) (byCat[s.cat || 'Diğer'] = byCat[s.cat || 'Diğer'] || []).push(s);
  const form = h('div.stack.starter-form');
  const cards = [];
  const pick = (s) => {
    if (st.starter !== s.id) st.sparams = {};
    st.starter = s.id;
    for (const [c, id] of cards) c.classList.toggle('active', id === s.id);
    drawForm(form, s, st);
  };
  root.appendChild(h('div.info-box', h('span', 'Hazır başlangıç vakası mesh\'iyle, sınır koşullarıyla ve çözücü ayarlarıyla birlikte eksiksiz üretilir; '),
    h('span', 'aşağıdaki parametreler geometriyi ve fiziği gerçekten değiştirir. Oluşturduktan sonra adımları (mesh → … → çözücü) tek tıkla çalıştırabilirsiniz.')));
  for (const [cat, list2] of Object.entries(byCat)) {
    root.appendChild(h('div.form-heading', cat));
    root.appendChild(h('div.cards', list2.map((s) => {
      const c = h('div.pick-card.starter-card', { class: st.starter === s.id ? 'active' : '' },
        h('div.hstack', icon(s.icon || 'rocket', 15), h('b', s.title)), h('span', s.desc), h('span', h('i', s.solver)));
      c.addEventListener('click', () => pick(s));
      cards.push([c, s.id]);
      return c;
    })));
  }
  root.appendChild(form);
  const cur = items.find((s) => s.id === st.starter);
  if (cur) drawForm(form, cur, st);
  else form.appendChild(h('div.faint', 'Bir başlangıç vakası seçin.'));
}

function drawForm(form, s, st) {
  clear(form);
  const box = h('div.form');
  for (const p of s.params || []) {
    if (st.sparams[p.key] === undefined) st.sparams[p.key] = p.default;
    const set = (v) => { st.sparams[p.key] = v; };
    let ctl;
    if (p.kind === 'select') ctl = select((p.options || []).map((o) => (Array.isArray(o) ? o : [o, o])), st.sparams[p.key], set);
    else if (p.kind === 'bool') ctl = toggle(st.sparams[p.key], set);
    else ctl = input(String(st.sparams[p.key] ?? ''), set, { cls: p.kind === 'text' ? '' : 'num', live: 80 });
    box.appendChild(row(p.label, ctl, p.help || null, { unit: p.unit || '' }));
  }
  if (!(s.params || []).length) box.appendChild(h('div.faint', 'Bu başlangıç vakasının parametresi yok.'));
  form.append(h('div.form-heading', `${s.title} — parametreler`), box);
}

/** Create the chosen starter (modal action). Returns false to keep the wizard open on a missing choice. */
export async function createStarter(st) {
  const items = await list();
  const s = items.find((x) => x.id === st.starter);
  if (!s) { toast('Bir başlangıç vakası seçin', 'warn'); return false; }
  const name = (st.name || '').trim() || s.id.replace(/^[a-z]+_/, '');
  const r = await api.post('starters/create', { name, starter: s.id, params: st.sparams || {} });
  await openCase(r.path);
  toast(`Vaka oluşturuldu: ${r.path}`, 'ok');
  offerRun(r, s);
  return true;
}

function stepLabel(x) {
  const name = x.name || x.script || x.app || x.fn || '?';
  const args = (x.args || []).join(' ');
  return args ? `${name} ${args}` : name;
}

function offerRun(r, s) {
  const steps = r.steps || [];
  const body = h('div.stack',
    r.notes ? h('div.info-box', r.notes) : null,
    steps.length ? h('div', h('div.form-heading', 'Çalıştırılacak adımlar'),
      h('ol.starter-steps', steps.map((x) => h('li', h('span.mono', stepLabel(x)), x.allowFail ? h('span.faint', ' (hata verirse devam edilir)') : null)))) : null,
    h('div.faint', 'Adımlar bir iş olarak Çalıştır panelinde izlenir. Ayarları önce gözden geçirmek isterseniz "Sonra"yı seçin; aynı adımlar Çalıştır panelinde de önerilir.'));
  modal({
    title: `${s.title} — vaka hazır`, body, wide: true,
    actions: [
      { label: 'Sonra', onClick: () => navigate('mesh') },
      ...(steps.length ? [{ label: 'Çalıştır', primary: true, icon: 'play', onClick: async () => {
        await runSteps(steps, s.title);
        navigate('run');
      } }] : []),
    ],
  });
}
