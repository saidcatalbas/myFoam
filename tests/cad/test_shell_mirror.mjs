// node tests/cad/test_shell_mirror.mjs — kabuk (shell), ayna (mirror), hizalama (align), alt-düğüm kopyalama/silme
// ve çocuk notu sızmama testleri
import {
  Evaluator, newModel, newNode, byId, toMesh, namedMesh, bounds, cloneSubtree, removeNode,
  isShell, isMirror, KINDS, DEFAULTS, presetRegions,
} from '../../web/js/cad/model.js';
import { applyShell } from '../../web/js/cad/shell.js';
import { alignDelta, ORIGIN_BB } from '../../web/js/cad/align.js';
import { bodyInfo } from '../../web/js/cad/measure.js';

let fails = 0, oks = 0;
const ck = (name, ok, info = '') => { console.log(`${ok ? 'ok  ' : 'FAIL'} ${name} ${info}`); if (!ok) fails++; else oks++; };
const near = (a, b, tol) => Math.abs(a - b) <= tol;
const throws = (fn) => { try { fn(); return false; } catch { return true; } };
const closed = (polys) => { const me = toMesh(polys); return me.nTriangles > 0 && me.nOpen === 0 && me.nNonManifold === 0; };
const vol = (polys) => bodyInfo(polys).volume;

// ---------------------------------------------------------------------------------------------------------------
// 1. Kabuk (applyShell) — içe / dışa, açık yüzlü / kapalı, eğri yüzey (silindir, dirsek), kalınlık sınırı
// ---------------------------------------------------------------------------------------------------------------
{
  const m = newModel('s');
  const b = newNode(m, 'box', { name: 'kutu', params: { size: [1, 1, 1] } });
  const ev = new Evaluator();
  const S = ev.solid(m, b.id);

  // kapalı içe kabuk: V = 1 - (1 - 2t)^3
  const r0 = applyShell(S, { t: 0.1, dir: 'inward', openFaces: [], wallTag: 'sh|inner' });
  const V0 = 1 - 0.8 ** 3;
  ck('shell inward closed box: closed', closed(r0.polys));
  ck('shell inward closed box: exact volume', near(vol(r0.polys), V0, 1e-6), `${vol(r0.polys)} vs ${V0}`);
  ck('shell inward closed box: inner wall tagged', r0.polys.some((p) => p.tag === 'sh|inner'));

  // üst yüzü açık içe kabuk (açık kutu): V = 1 - 0.8*0.8*0.9
  const r1 = applyShell(S, { t: 0.1, dir: 'inward', openFaces: [`${b.id}|zmax`], wallTag: 'sh|inner' });
  const V1 = 1 - 0.8 * 0.8 * 0.9;
  ck('shell inward 1 open face (cup): closed', closed(r1.polys));
  ck('shell inward 1 open face (cup): exact volume', near(vol(r1.polys), V1, 1e-6), `${vol(r1.polys)} vs ${V1}`);

  // iki karşıt yüzü açık içe kabuk (dikdörtgen kanal): V = 1 - 0.8^2 * 1 = 0.36
  const r2 = applyShell(S, { t: 0.1, dir: 'inward', openFaces: [`${b.id}|xmin`, `${b.id}|xmax`], wallTag: 'sh|inner' });
  const V2 = 1 - 0.8 * 0.8;
  ck('shell inward 2 open faces (duct): closed', closed(r2.polys));
  ck('shell inward 2 open faces (duct): exact volume', near(vol(r2.polys), V2, 1e-6), `${vol(r2.polys)} vs ${V2}`);

  // dışa kabuk (CHT katı cidarı): kapalı kutu etrafı V = 1.2^3 - 1 = 0.728
  const r3 = applyShell(S, { t: 0.1, dir: 'outward', openFaces: [], wallTag: 'sh|outer' });
  const V3 = 1.2 ** 3 - 1;
  ck('shell outward closed box: closed', closed(r3.polys));
  ck('shell outward closed box: exact volume', near(vol(r3.polys), V3, 1e-6), `${vol(r3.polys)} vs ${V3}`);

  // silindir etrafına dışa açık cidar (üst + alt açık: boru cidarı!)
  const c = newNode(m, 'cylinder', { name: 'boru', params: { r: 0.2, h: 1, n: 32 } });
  const Sc = ev.solid(m, c.id);
  const rc = applyShell(Sc, { t: 0.05, dir: 'outward', openFaces: [`${c.id}|top`, `${c.id}|bottom`], wallTag: 'sh|outer' });
  const Vc = Math.PI * (0.25 ** 2 - 0.2 ** 2) * 1;
  ck('shell outward open cylinder (pipe wall): closed', closed(rc.polys));
  ck('shell outward open cylinder: volume ≈ analytic', near(vol(rc.polys), Vc, 0.03 * Vc), `${vol(rc.polys)} vs ${Vc}`);

  // dirsek (bend) etrafına dışa kabuk (giriş + çıkış açık)
  const mb = newModel('b');
  const bd = newNode(mb, 'bend', { params: { R: 0.3, r: 0.08, angle: 90, n: 24, m: 12, Lin: 0.1, Lout: 0.1 } });
  const Sb = new Evaluator().solid(mb, bd.id);
  const rb = applyShell(Sb, { t: 0.015, dir: 'outward', openFaces: [`${bd.id}|inlet`, `${bd.id}|outlet`], wallTag: 'sh|outer' });
  const Lbend = 0.3 * Math.PI / 2 + 0.2;
  const Vb = Math.PI * (0.095 ** 2 - 0.08 ** 2) * Lbend;
  ck('shell outward bend (pipe wall): closed', closed(rb.polys));
  ck('shell outward bend: volume ≈ analytic', near(vol(rb.polys), Vb, 0.05 * Vb), `${vol(rb.polys)} vs ${Vb}`);

  // çok kalın içe kabuk ve t <= 0 → gövde korunur, not döner
  const rBig = applyShell(S, { t: 0.55, dir: 'inward', openFaces: [] });
  ck('shell inward too thick keeps body with note', !!rBig.note && near(vol(rBig.polys), vol(S), 1e-12), rBig.note);
  const rZero = applyShell(S, { t: 0, dir: 'inward', openFaces: [] });
  ck('shell non-positive t keeps body with note', !!rZero.note && near(vol(rZero.polys), vol(S), 1e-12), rZero.note);
  const rAllOpen = applyShell(S, { t: 0.1, dir: 'inward', openFaces: ['xmin', 'xmax', 'ymin', 'ymax', 'zmin', 'zmax'].map((k) => `${b.id}|${k}`) });
  ck('shell all faces open keeps body with note', !!rAllOpen.note && near(vol(rAllOpen.polys), vol(S), 1e-12), rAllOpen.note);
}

// ---------------------------------------------------------------------------------------------------------------
// 2. Kabuk model düğümü (shell): kayıt, kopyalama, silme, çocuk notu sızmama
// ---------------------------------------------------------------------------------------------------------------
{
  const m = newModel('sn');
  const b = newNode(m, 'box', { params: { size: [1, 1, 1] } });
  const sh = newNode(m, 'shell', { children: [b.id], params: { t: 0.1, dir: 'inward', openFaces: [`${b.id}|zmax`] } });
  ck('shell node registered', !!KINDS.shell && isShell(sh) && !isShell(b) && /^kabuk\d+$/.test(sh.name));
  const ev = new Evaluator();
  const P = ev.solid(m, sh.id);
  ck('shell node evaluates closed', closed(P) && near(vol(P), 1 - 0.8 * 0.8 * 0.9, 1e-6), `${vol(P)}`);
  const cid = cloneSubtree(m, sh.id);
  const csh = byId(m, cid), cb = byId(m, csh.children[0]);
  ck('shell clone remaps openFaces', csh.params.openFaces[0] === `${cb.id}|zmax`, JSON.stringify(csh.params.openFaces));
  ck('shell clone volume matches', near(vol(ev.solid(m, cid)), vol(P), 1e-9));
  const bk = cloneSubtree(m, b.id);
  ck('clone child of shell does not add 2nd child', sh.children.length === 1 && !sh.children.includes(bk));
  removeNode(m, cb.id);
  ck('empty shell node removed when child deleted', !byId(m, cid));
}

// ---------------------------------------------------------------------------------------------------------------
// 3. Ayna (mirror): XY / XZ / YZ, ofset, keepOriginal true / false, asimetrik şekil, kopya / silme
// ---------------------------------------------------------------------------------------------------------------
{
  const m = newModel('mr');
  // x in [0.5, 1.5], y in [0, 1], z in [0, 1] (YZ düzleminden ayrı)
  const b = newNode(m, 'box', { params: { size: [1, 1, 1] }, tf: { t: [1, 0.5, 0.5], r: [0, 0, 0], s: [1, 1, 1] } });
  const mr = newNode(m, 'mirror', { children: [b.id], params: { plane: 'YZ', offset: 0, keepOriginal: true } });
  ck('mirror node registered', !!KINDS.mirror && isMirror(mr) && !isMirror(b) && /^ayna\d+$/.test(mr.name));
  const ev = new Evaluator();
  const P1 = ev.solid(m, mr.id);
  const bb1 = bounds(P1);
  ck('mirror YZ keepOriginal disjoint: closed, 2x volume', closed(P1) && near(vol(P1), 2, 1e-9), `${vol(P1)}`);
  ck('mirror YZ keepOriginal bounds [-1.5, 1.5]', near(bb1[0][0], -1.5, 1e-9) && near(bb1[1][0], 1.5, 1e-9), JSON.stringify(bb1));

  // keepOriginal = false: yalnız ayna kopyası, normal yönü doğru (pozitif hacim!)
  mr.params = { plane: 'YZ', offset: 0, keepOriginal: false };
  const P2 = ev.solid(m, mr.id);
  const bb2 = bounds(P2);
  ck('mirror YZ copy only: closed, positive 1x volume', closed(P2) && near(vol(P2), 1, 1e-9), `${vol(P2)}`);
  ck('mirror YZ copy only bounds [-1.5, -0.5]', near(bb2[0][0], -1.5, 1e-9) && near(bb2[1][0], -0.5, 1e-9), JSON.stringify(bb2));

  // temas eden ayna (x in [0, 1], YZ offset = 0): birleşimde tek kapalı katı (iç ara yüz yok, hacim 2)
  b.tf.t = [0.5, 0.5, 0.5];
  mr.params = { plane: 'YZ', offset: 0, keepOriginal: true };
  const P3 = ev.solid(m, mr.id);
  ck('mirror YZ touching plane: closed, 2x volume', closed(P3) && near(vol(P3), 2, 1e-9), `${vol(P3)}`);

  // ofsetli XY ayna (z = 2): [0, 1] → [3, 4]
  mr.params = { plane: 'XY', offset: 2, keepOriginal: false };
  const P4 = ev.solid(m, mr.id);
  const bb4 = bounds(P4);
  ck('mirror XY offset=2: z in [3, 4]', closed(P4) && near(bb4[0][2], 3, 1e-9) && near(bb4[1][2], 4, 1e-9), JSON.stringify(bb4));

  // XZ ayna asimetrik kama (wedge): pozitif hacim korunur
  const mw = newModel('w');
  const w = newNode(mw, 'wedge', { params: { size: [1, 0.6, 0.4] }, tf: { t: [0, 1, 0], r: [0, 0, 0], s: [1, 1, 1] } });
  const mrw = newNode(mw, 'mirror', { children: [w.id], params: { plane: 'XZ', offset: 0, keepOriginal: true } });
  const evw = new Evaluator();
  const Pw = evw.solid(mw, mrw.id);
  ck('mirror XZ asymmetric wedge: closed, 2x volume', closed(Pw) && near(vol(Pw), 2 * vol(evw.solid(mw, w.id)), 1e-9), `${vol(Pw)}`);

  // kopyalama ve silme
  const cid = cloneSubtree(m, mr.id);
  const cmr = byId(m, cid);
  ck('mirror clone keeps params', cmr.kind === 'mirror' && cmr.params.offset === 2);
  removeNode(m, cmr.children[0]);
  ck('empty mirror removed when child deleted', !byId(m, cid));
}

// ---------------------------------------------------------------------------------------------------------------
// 4. Çocuk notu üst düğüme sızmaz (pattern / fillet / shell / mirror)
// ---------------------------------------------------------------------------------------------------------------
{
  const m = newModel('nl');
  const a = newNode(m, 'box');
  const b = newNode(m, 'box', { tf: { t: [5, 0, 0], r: [0, 0, 0], s: [1, 1, 1] } });
  const sub = newNode(m, 'boolean', { op: 'subtract', children: [a.id, b.id] }); // "kesişmiyor" notu üretir
  const mr = newNode(m, 'mirror', { children: [sub.id], params: { plane: 'YZ', offset: 0, keepOriginal: false } });
  const ev = new Evaluator();
  ev.solid(m, mr.id);
  ck('child note stays on boolean, does not leak to mirror', /kesişmiyor/.test(ev.notes.get(sub.id) || '') && !ev.notes.get(mr.id),
    `sub=${ev.notes.get(sub.id)} mr=${ev.notes.get(mr.id)}`);
}

// ---------------------------------------------------------------------------------------------------------------
// 5. Hizalama / Temas ettirme (alignDelta)
// ---------------------------------------------------------------------------------------------------------------
{
  const src = [[0, 0, 0], [1, 2, 3]];
  const ref = [[10, 20, 30], [14, 26, 36]];
  const d1 = alignDelta(src, ref, { x: 'min', y: 'center', z: 'max' });
  ck('align min/center/max', near(d1[0], 10, 1e-12) && near(d1[1], 22, 1e-12) && near(d1[2], 33, 1e-12), JSON.stringify(d1));
  const d2 = alignDelta(src, ref, { x: 'before', y: 'after', z: 'keep', gap: 0.5 });
  ck('align before/after with gap', near(d2[0], 8.5, 1e-12) && near(d2[1], 26.5, 1e-12) && near(d2[2], 0, 1e-12), JSON.stringify(d2));
  const d3 = alignDelta(src, ORIGIN_BB, { x: 'center', y: 'min', z: 'after', gap: 0 });
  ck('align to origin', near(d3[0], -0.5, 1e-12) && near(d3[1], 0, 1e-12) && near(d3[2], 0, 1e-12), JSON.stringify(d3));
}

// ---------------------------------------------------------------------------------------------------------------
// 6. Yeni hazır şekillerin varsayılan ve yüz adları kayıtlı
// ---------------------------------------------------------------------------------------------------------------
for (const k of ['transition', 'manifold', 'coil']) {
  const m = newModel(k);
  const p = JSON.parse(JSON.stringify(DEFAULTS[k]));
  newNode(m, k, { params: p, regions: presetRegions(k, p) });
  const me = namedMesh(m, toMesh(new Evaluator().result(m)));
  ck(`ready shape ${k} default closed`, me.nTriangles > 0 && me.nOpen === 0 && me.nNonManifold === 0 && me.volume > 0, `tri=${me.nTriangles} V=${me.volume}`);
}

console.log(`\n${oks} ok, ${fails} FAIL`);
process.exit(fails ? 1 : 0);
