// myFoam — opt-in update check (Settings dialog). myFoam never goes online by itself: the release feed is queried
// only when the user presses "Güncellemeleri denetle", and a new myFoam.exe is downloaded only on "İndir ve kur"
// (the server verifies its SHA-256 before swapping it in; see server/updater.py).
import { api } from './api.js';
import { h, btn, clear, icon, toast } from './ui.js';

/** The "Güncellemeler" block of the Settings dialog. */
export function updateBox() {
  const info = h('div.faint.upd-info');
  const out = h('div.upd-out');
  const box = h('div.upd-box',
    h('div.upd-head',
      h('span.upd-title', icon('download', 15), h('span', 'Güncellemeler')),
      btn('Güncellemeleri denetle', () => check(out), { icon: 'refresh', small: true })),
    h('div.faint.upd-note', 'myFoam kendiliğinden internete bağlanmaz. Yalnızca bu düğmeye bastığınızda GitHub\'daki son sürüm bilgisi sorgulanır.'),
    info, out);
  api.get('update/status').then((s) => {
    info.append(h('span', `Kurulu sürüm: ${s.current}`));
    if (s.mode !== 'exe' && s.reason) info.append(h('div', s.reason));
  }).catch(() => {});
  return box;
}

async function check(out) {
  clear(out).append(h('div.faint', 'Denetleniyor…'));
  let r;
  try {
    r = await api.post('update/check', {});
  } catch (e) {
    clear(out).append(h('div.upd-msg.err', icon('alert', 14), h('span', e.message)));
    return;
  }
  clear(out);
  if (!r.newer) {
    out.append(h('div.upd-msg.ok', icon('check', 14), h('span', `myFoam güncel (son yayın: ${r.latest || r.tag}).`)));
    return;
  }
  out.append(h('div.upd-msg.new', icon('info', 14), h('b', `Yeni sürüm var: ${r.latest}`)));
  // release notes come from the feed: shown as plain text, never as HTML
  if (r.notes) out.append(h('pre.upd-notes', r.notes));
  const acts = h('div.upd-actions');
  if (r.page) acts.append(h('a.upd-link', { href: r.page, target: '_blank', rel: 'noopener noreferrer' }, 'Yayın sayfasını aç'));
  if (r.assetProblem) acts.append(h('div.faint', r.assetProblem));
  else if (!r.canInstall) acts.append(h('div.faint', r.reason || 'Bu kurulumda otomatik güncelleme yapılamaz.'));
  else acts.append(btn('İndir ve kur', () => install(out, r), { icon: 'download', primary: true, small: true }));
  out.append(acts);
}

async function install(out, rel) {
  const res = await api.post('update/install', { tag: rel.tag });
  clear(out).append(h('div.upd-msg.ok', icon('check', 14), h('span', `myFoam ${res.installed} kuruldu ve doğrulandı (SHA-256). Yeniden başlatınca etkinleşir.`)));
  if (res.canRestart) {
    out.append(h('div.upd-actions', btn('Şimdi yeniden başlat', () => restart(out), { icon: 'refresh', primary: true, small: true })));
  } else {
    out.append(h('div.faint', 'myFoam\'u kapatıp yeniden açın.'));
  }
}

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
async function alive() {
  try { await api.get('update/status'); return true; } catch { return false; }
}

async function restart(out) {
  await api.post('update/restart', {});
  clear(out).append(h('div.upd-msg.new', icon('refresh', 14), h('span', 'myFoam yeniden başlatılıyor…')));
  toast('myFoam yeniden başlatılıyor…', 'info', 8000);
  // wait until this server is gone (the launcher then starts the new exe, which opens its own window) …
  for (let i = 0; i < 40 && await alive(); i++) await sleep(250);
  await sleep(1500);
  window.close();
  // … a normal browser tab can't close itself: reload once the new server answers
  for (let i = 0; i < 240; i++) {
    await sleep(500);
    if (await alive()) { location.reload(); return; }
  }
  clear(out).append(h('div.upd-msg.err', icon('alert', 14), h('span', 'Sunucu yeniden başlamadı: myFoam\'u kendiniz açın.')));
}
