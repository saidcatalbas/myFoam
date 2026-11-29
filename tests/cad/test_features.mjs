// node tests/cad/test_features.mjs — CAD özellikleri: dirsek, kısmi döndürme, akış alanı, gruplar, notlar, birim ölçeği
import { Evaluator, newModel, newNode, toMesh, namedMesh, addTunnel, bounds, scaleMesh, regionName, groupOf } from '../../web/js/cad/model.js';

let fails = 0;
const ck = (name, ok, info = '') => { console.log(`${ok ? 'ok  ' : 'FAIL'} ${name} ${info}`); if (!ok) fails++; };
const at = (t, r = [0, 0, 0], s = [1, 1, 1]) => ({ tf: { t, r, s } });
const bool = (m, op, ids, extra = {}) => newNode(m, 'boolean', { op, children: ids, ...extra });
const mesh = (m) => { const ev = new Evaluator(); const me = namedMesh(m, toMesh(ev.result(m))); return { me, ev }; };
const regionAreas = (me) => {
  const area = {};
  const P = me.positions;
  for (let t = 0; t < me.tris.length / 3; t++) {
    const i = me.tris[3 * t], j = me.tris[3 * t + 1], k = me.tris[3 * t + 2];
    const u = [P[3 * j] - P[3 * i], P[3 * j + 1] - P[3 * i + 1], P[3 * j + 2] - P[3 * i + 2]];
    const v = [P[3 * k] - P[3 * i], P[3 * k + 1] - P[3 * i + 1], P[3 * k + 2] - P[3 * i + 2]];
    const a = Math.hypot(u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0]) / 2;
    const nm = me.regions[me.tags[t]];
    area[nm] = (area[nm] || 0) + a;
  }
  return area;
};

{ // bend primitive: volume = pi r^2 * R * theta, closed
  const m = newModel('t'); newNode(m, 'bend', { name: 'dirsek', split: true, params: { R: 0.5, r: 0.1, angle: 90, n: 48, m: 24 } });
  const { me } = mesh(m);
  const V = Math.PI * 0.01 * 0.5 * Math.PI / 2;
  ck('bend closed', me.nOpen === 0 && me.nNonManifold === 0, `open=${me.nOpen}`);
  ck('bend volume', Math.abs(me.volume - V) < 0.01 * V, `${me.volume} vs ${V}`);
  ck('bend regions', ['dirsek_inlet', 'dirsek_outlet', 'dirsek_wall'].every((r) => me.regions.includes(r)), me.regions.join(','));
}
{ // elbow = bend + cylinder with the same n: no sliver at the joint
  const m = newModel('t'); const r = 0.1, R = 0.5, n = 48;
  const b = newNode(m, 'bend', { name: 'b', params: { R, r, angle: 90, n, m: 24 } });
  const c1 = newNode(m, 'cylinder', { name: 'c1', split: true, regions: { top: 'inlet' }, params: { r, h: 1, n }, ...at([R, -0.5, 0], [90, 0, 0]) });
  bool(m, 'union', [b.id, c1.id], { name: 'elbow' });
  const { me, ev } = mesh(m);
  ck('elbow closed', me.nOpen === 0 && me.nNonManifold === 0 && !ev.errors.size, `open=${me.nOpen} nm=${me.nNonManifold} err=${[...ev.errors.values()]}`);
  const area = regionAreas(me);
  const disk = 0.5 * n * r * r * Math.sin(2 * Math.PI / n);
  const tot = Object.entries(area).filter(([k]) => /inlet|c1_bottom|b_inlet/.test(k)).map(([k, v]) => `${k}=${v.toExponential(2)}`).join(' ');
  ck('elbow no stray junction faces', !me.regions.includes('b_inlet') && !me.regions.includes('c1_bottom'), `${me.regions.join(',')} | ${tot}`);
  ck('elbow inlet disk exact', Math.abs((area.inlet || 0) - disk) < 1e-6, `${area.inlet} vs ${disk}`);
}
{ // partial revolve: quarter of a solid cylinder, with caps
  const m = newModel('t'); newNode(m, 'revolve', { name: 'q', split: true, params: { pts: [[0, 0], [1, 0], [1, 1], [0, 1]], n: 64, angle: 90 } });
  const { me, ev } = mesh(m);
  ck('revolve90 closed', me.nOpen === 0 && me.nNonManifold === 0 && !ev.errors.size, `open=${me.nOpen} nm=${me.nNonManifold} err=${[...ev.errors.values()]}`);
  const V = Math.PI / 4;
  ck('revolve90 volume', Math.abs(me.volume - V) < 5e-3 * V, `${me.volume} vs ${V}`);
  ck('revolve90 caps', me.regions.includes('q_capA') && me.regions.includes('q_capB'), me.regions.join(','));
}
{ // partial revolve: half annulus (profile off the axis)
  const m = newModel('t'); newNode(m, 'revolve', { name: 'r', params: { pts: [[0.5, 0], [1, 0], [1, 0.4], [0.5, 0.4]], n: 96, angle: 180 } });
  const { me } = mesh(m);
  const V = Math.PI * (1 - 0.25) * 0.4 / 2;
  ck('revolve180 annulus', me.nOpen === 0 && me.nNonManifold === 0 && Math.abs(me.volume - V) < 5e-3 * V, `${me.volume} vs ${V} open=${me.nOpen}`);
}
{ // external tunnel around a sphere
  const m = newModel('t'); const s = newNode(m, 'sphere', { name: 'top', params: { r: 0.5, n: 32 } });
  const ev0 = new Evaluator(); const bb = bounds(ev0.solid(m, s.id));
  const { tunnel } = addTunnel(m, [s.id], bb, { up: 2, down: 4, side: 2, top: 2, ground: true, symmetry: true });
  const { me, ev } = mesh(m);
  const names = new Set(me.regions);
  ck('tunnel regions', ['inlet', 'outlet', 'sides', 'ground', 'symmetry'].every((r) => names.has(r)), me.regions.join(','));
  ck('tunnel closed', me.nOpen === 0 && me.nNonManifold === 0 && !ev.errors.size, `open=${me.nOpen}`);
  const sz = tunnel.params.size;
  ck('tunnel size', Math.abs(sz[0] - 7) < 0.05 && Math.abs(sz[1] - 2.5) < 0.05, sz.join(' '));
}
{ // internal variant
  const m = newModel('t'); const s = newNode(m, 'cylinder', { params: { r: 0.2, h: 1, n: 24 } });
  const ev0 = new Evaluator(); const bb = bounds(ev0.solid(m, s.id));
  addTunnel(m, [s.id], bb, { mode: 'internal', offset: 0.1 });
  const { me } = mesh(m);
  ck('internal tunnel', me.nOpen === 0 && ['inlet', 'outlet', 'walls'].every((r) => me.regions.includes(r)), me.regions.join(','));
}
{ // groups: airfoil-like extrude, '@sides' naming gives 2 wing regions
  const N = 60; const pts = []; for (let i = 0; i < N; i++) { const a = 2 * Math.PI * i / N; pts.push([Math.cos(a), 0.3 * Math.sin(a)]); }
  const m = newModel('t'); const e = newNode(m, 'extrude', { name: 'kanat', split: true, params: { pts, h: 0.2 }, regions: { '@sides': 'wing', '@caps': 'frontAndBack' } });
  const { me } = mesh(m);
  ck('group names', me.regions.length === 2 && me.regions.includes('wing') && me.regions.includes('frontAndBack'), me.regions.join(','));
  ck('group override priority', regionName({ ...e, regions: { '@sides': 'wing', side3: 'le' } }, 'side3') === 'le' && groupOf(e, 'top') === '@caps');
}
{ // notes: disjoint subtract / empty result
  const m = newModel('t'); const a = newNode(m, 'box'); const b = newNode(m, 'box', at([5, 0, 0])); const bn = bool(m, 'subtract', [a.id, b.id]);
  const { ev } = mesh(m);
  ck('note disjoint subtract', /kesişmiyor/.test(ev.notes.get(bn.id) || ''), ev.notes.get(bn.id));
  const m2 = newModel('t'); const a2 = newNode(m2, 'box'); const b2 = newNode(m2, 'box'); const bn2 = bool(m2, 'subtract', [a2.id, b2.id]);
  const r2 = mesh(m2); ck('note empty result', /boş/.test(r2.ev.notes.get(bn2.id) || ''), r2.ev.notes.get(bn2.id));
}
{ // unit scaling
  const m = newModel('t'); newNode(m, 'box', { params: { size: [100, 50, 20] } });
  const { me } = mesh(m); const s = scaleMesh(me, 0.001);
  ck('scaleMesh mm->m', Math.abs(Math.max(...s.positions) - 0.05) < 1e-9, `${Math.max(...s.positions)}`);
}
console.log(fails ? `${fails} HATA` : 'TÜM ÖZELLİK TESTLERİ GEÇTİ');
process.exit(fails ? 1 : 0);
