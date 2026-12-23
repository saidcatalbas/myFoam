// node tests/cad/test_constraints.mjs — taslak kısıt çözücüsü (web/js/cad/constraints.js): her kısıt ve ölçü tipinin
// çözümü, kısıtsız taslağın değişmemesi, ölçülü dikdörtgen, ağırlıklı sürükleme, yay yönünün korunması, tekil
// durumlar (NaN yok), çelişkide geometrinin korunması.
import { newSketchParams, addEnt, mkLine, rectEnts, entById, sweepOf, dist, findCorner, fillet, chamfer, trim, ends, transformEnts, mirror, handlesOf } from '../../web/js/cad/sketch.js';
import { Evaluator, newModel, newNode, toMesh, namedMesh } from '../../web/js/cad/model.js';
import { inferDistType, dimGeometry, dimAnchor, glyphAnchors } from '../../web/js/cad/consdraw.js';
import * as KCm from '../../web/js/cad/constraints.js';
import { solve, measure, refPoint, hasConstraints, analyzeDof, addConstraint, setValue, prune, afterTrim, keepCorner, governing, constraintRefsEnts, constraintLabel } from '../../web/js/cad/constraints.js';

let fails = 0;
const ck = (name, ok, info = '') => { console.log(`${ok ? 'ok  ' : 'FAIL'} ${name} ${info}`); if (!ok) fails++; };
const near = (a, b, tol = 1e-8) => Math.abs(a - b) <= tol * Math.max(1, Math.abs(b));
const nearP = (p, q, tol = 1e-8) => !!p && !!q && near(p[0], q[0], tol) && near(p[1], q[1], tol);
const sk = () => newSketchParams();
const add = (p, ...es) => es.flat().map((e) => addEnt(p, e).id);
const line = (a, b) => mkLine(a, b);
const circle = (c, r) => ({ type: 'circle', c, r });
const arc = (c, r, a0, a1) => ({ type: 'arc', c, r, a0, a1 });
const point = (p) => ({ type: 'point', p });
let kn = 0;
const con = (p, c) => { (p.constraints || (p.constraints = [])).push({ id: `k${++kn}`, ...c }); return p.constraints[p.constraints.length - 1]; };
const E = (id) => ({ e: id });
const P = (id, k) => ({ e: id, k });
const allFinite = (o) => JSON.stringify(o).indexOf('null') < 0;
const ent = (r, id) => entById(r.params, id);
const lenOf = (e) => dist(e.a, e.b);
const cross = (u, v) => u[0] * v[1] - u[1] * v[0];
const dirOf = (e) => { const l = lenOf(e); return [(e.b[0] - e.a[0]) / l, (e.b[1] - e.a[1]) / l]; };

/** tek kısıtlı küçük taslak çöz, ölçüyü denetle */
function solved(name, p, c, check) {
  const r = solve(p);
  const ok = r.ok && allFinite(r.params) && (!c || c.value === undefined || near(measure(r.params, c), c.value, 1e-8)) && (!check || check(r));
  ck(name, ok, r.ok ? (c && c.value !== undefined ? `measure=${measure(r.params, c)} want=${c.value}` : '') : `not solved: res=${r.maxResidual} conflicts=${r.conflicts}`);
  return r;
}

// ---------------------------------------------------------------------------------------------------------------
{ // geometrik kısıtlar
  let p = sk();
  let [l] = add(p, line([0, 0], [1, 0.3]));
  con(p, { type: 'horizontal', refs: [E(l)] });
  ck('hasConstraints', hasConstraints(p) && !hasConstraints(sk()));
  solved('horizontal line', p, null, (r) => near(ent(r, l).a[1], ent(r, l).b[1]));

  p = sk();
  let [pt, ci] = add(p, point([0.2, 0.1]), circle([0.5, 0.7], 0.2));
  con(p, { type: 'vertical', refs: [P(pt, 'p'), P(ci, 'c')] });
  solved('vertical two points', p, null, (r) => near(ent(r, pt).p[0], ent(r, ci).c[0]));

  p = sk();
  let [l1, l2] = add(p, line([0, 0], [1, 0.1]), line([0, 1], [1, 1.4]));
  con(p, { type: 'parallel', refs: [E(l1), E(l2)] });
  solved('parallel', p, null, (r) => Math.abs(cross(dirOf(ent(r, l1)), dirOf(ent(r, l2)))) < 1e-9);

  p = sk();
  [l1, l2] = add(p, line([0, 0], [1, 0.1]), line([2, 0], [2.3, 1]));
  con(p, { type: 'perpendicular', refs: [E(l1), E(l2)] });
  solved('perpendicular', p, null, (r) => { const u = dirOf(ent(r, l1)), v = dirOf(ent(r, l2)); return Math.abs(u[0] * v[0] + u[1] * v[1]) < 1e-9; });

  p = sk();
  [l, ] = add(p, line([0, 0], [2, 0]));
  let [c1] = add(p, circle([1, 0.45], 0.3));
  con(p, { type: 'tangent', refs: [E(l), E(c1)] });
  solved('tangent line-circle', p, null, (r) => { const e = ent(r, l), c = ent(r, c1); const d = Math.abs(cross([e.b[0] - e.a[0], e.b[1] - e.a[1]], [c.c[0] - e.a[0], c.c[1] - e.a[1]])) / lenOf(e); return near(d, c.r, 1e-9); });

  p = sk();
  let [a1, a2] = add(p, arc([0, 0], 1, 0, 90), arc([2.2, 0], 0.5, 90, 270));
  con(p, { type: 'tangent', refs: [E(a1), E(a2)] });
  solved('tangent arc-arc external', p, null, (r) => near(dist(ent(r, a1).c, ent(r, a2).c), ent(r, a1).r + ent(r, a2).r, 1e-9));

  p = sk();
  [c1] = add(p, circle([0, 0], 1));
  let [c2] = add(p, circle([0.3, 0.1], 0.5));
  con(p, { type: 'tangent', refs: [E(c1), E(c2)] });
  solved('tangent circle-circle internal', p, null, (r) => near(dist(ent(r, c1).c, ent(r, c2).c), Math.abs(ent(r, c1).r - ent(r, c2).r), 1e-9));

  p = sk();
  [l1, l2] = add(p, line([0, 0], [1, 0]), line([0, 1], [1.5, 1.2]));
  con(p, { type: 'equal', refs: [E(l1), E(l2)] });
  solved('equal lengths', p, null, (r) => near(lenOf(ent(r, l1)), lenOf(ent(r, l2)), 1e-9));

  p = sk();
  [c1, a1] = add(p, circle([0, 0], 1), arc([3, 0], 0.4, 0, 120));
  con(p, { type: 'equal', refs: [E(c1), E(a1)] });
  solved('equal radii (circle, arc)', p, null, (r) => near(ent(r, c1).r, ent(r, a1).r, 1e-9));

  p = sk();
  [c1, a1] = add(p, circle([0, 0], 1), arc([0.2, 0.1], 0.4, 0, 120));
  con(p, { type: 'concentric', refs: [E(c1), E(a1)] });
  solved('concentric', p, null, (r) => nearP(ent(r, c1).c, ent(r, a1).c, 1e-9));

  p = sk();
  [l, pt] = add(p, line([0, 0], [2, 1]), point([0.3, 0.9]));
  con(p, { type: 'midpoint', refs: [P(pt, 'p'), E(l)] });
  solved('midpoint', p, null, (r) => { const e = ent(r, l); return nearP(ent(r, pt).p, [(e.a[0] + e.b[0]) / 2, (e.a[1] + e.b[1]) / 2], 1e-9); });

  p = sk();
  const [q1, q2, ax] = add(p, point([-0.4, 0.3]), point([0.5, 0.2]), line([0, -1], [0.1, 1]));
  con(p, { type: 'symmetric', refs: [P(q1, 'p'), P(q2, 'p'), E(ax)] });
  solved('symmetric about line', p, null, (r) => {
    const A = ent(r, ax), u = dirOf(A), m = [(ent(r, q1).p[0] + ent(r, q2).p[0]) / 2, (ent(r, q1).p[1] + ent(r, q2).p[1]) / 2];
    const d = [ent(r, q2).p[0] - ent(r, q1).p[0], ent(r, q2).p[1] - ent(r, q1).p[1]];
    return Math.abs(d[0] * u[0] + d[1] * u[1]) < 1e-9 && Math.abs(cross(u, [m[0] - A.a[0], m[1] - A.a[1]])) < 1e-9;
  });

  p = sk();
  [pt, l, c1] = add(p, point([0.5, 0.4]), line([0, 0], [2, 0.2]), circle([5, 5], 1));
  const [pt2, pt3] = add(p, point([4.5, 5.2]), point([3, 0.3]));
  con(p, { type: 'onCurve', refs: [P(pt, 'p'), E(l)] });
  con(p, { type: 'onCurve', refs: [P(pt2, 'p'), E(c1)] });
  con(p, { type: 'onCurve', refs: [P(pt3, 'p'), { o: 'x' }] });
  solved('on curve: line, circle, x axis', p, null, (r) => {
    const e = ent(r, l), q = ent(r, pt).p;
    return Math.abs(cross([e.b[0] - e.a[0], e.b[1] - e.a[1]], [q[0] - e.a[0], q[1] - e.a[1]])) < 1e-9
      && near(dist(ent(r, pt2).p, ent(r, c1).c), ent(r, c1).r, 1e-9) && Math.abs(ent(r, pt3).p[1]) < 1e-12;
  });

  p = sk();
  [l] = add(p, line([1, 1], [2, 1.5]));
  con(p, { type: 'fix', refs: [P(l, 'a')], at: [1, 1] });
  con(p, { type: 'horizontal', refs: [E(l)] });
  solved('fix keeps the point', p, null, (r) => nearP(ent(r, l).a, [1, 1], 1e-12) && near(ent(r, l).b[1], 1, 1e-9));

  p = sk();
  [l, c1] = add(p, line([0.1, 0.05], [1, 1]), circle([1.2, 1.1], 0.3));
  con(p, { type: 'coincident', refs: [P(l, 'b'), P(c1, 'c')] });
  con(p, { type: 'coincident', refs: [P(l, 'a'), { o: 'origin' }] });
  solved('coincident: end-centre, end-origin', p, null, (r) => nearP(ent(r, l).b, ent(r, c1).c, 1e-12) && nearP(ent(r, l).a, [0, 0], 1e-12));
}

{ // ölçüler
  let p = sk();
  const [pa, pb] = add(p, point([0, 0]), point([1, 0.5]));
  let c = con(p, { type: 'distance', refs: [P(pa, 'p'), P(pb, 'p')], value: 2 });
  solved('distance point-point', p, c);

  p = sk();
  const [pt, l] = add(p, point([0.5, 0.7]), line([0, 0], [2, 0.1]));
  c = con(p, { type: 'distance', refs: [P(pt, 'p'), E(l)], value: 0.25 });
  solved('distance point-line', p, c);

  p = sk();
  const [l1] = add(p, line([0, 0], [1, 0.4]));
  c = con(p, { type: 'hdistance', refs: [P(l1, 'a'), P(l1, 'b')], value: 1.5 });
  const c2 = con(p, { type: 'vdistance', refs: [P(l1, 'a'), P(l1, 'b')], value: 0.25 });
  solved('hdistance + vdistance', p, c, (r) => near(measure(r.params, c2), 0.25, 1e-8) && ent(r, l1).b[0] > ent(r, l1).a[0] && ent(r, l1).b[1] > ent(r, l1).a[1]);

  p = sk();
  const [l2] = add(p, line([0, 0], [1, 1]));
  c = con(p, { type: 'length', refs: [E(l2)], value: 3 });
  solved('length', p, c);

  p = sk();
  const [a] = add(p, arc([0, 0], 1, 10, 100));
  c = con(p, { type: 'radius', refs: [E(a)], value: 0.4 });
  solved('radius (arc)', p, c, (r) => near(ent(r, a).r, 0.4, 1e-8));

  p = sk();
  const [ci] = add(p, circle([0, 0], 1));
  c = con(p, { type: 'diameter', refs: [E(ci)], value: 0.5 });
  solved('diameter', p, c, (r) => near(ent(r, ci).r, 0.25, 1e-8));

  p = sk();
  const [m1, m2] = add(p, line([0, 0], [1, 0]), line([0, 0], [0.5, 0.8]));
  c = con(p, { type: 'angle', refs: [E(m1), E(m2)], value: 30 });
  solved('angle', p, c);
}

{ // kısıtsız taslak ve bağlı olmayan varlıklar
  const p = sk();
  add(p, rectEnts([0, 0], [1, 1]), circle([3, 3], 0.5), arc([5, 0], 1, 30, 200));
  const before = JSON.stringify(p);
  const r = solve(p);
  ck('unconstrained sketch is returned unchanged', r.ok && JSON.stringify(r.params) === before && JSON.stringify(p) === before);

  const q = sk();
  const [l] = add(q, line([0, 0], [1, 0.3]));
  const [ci] = add(q, circle([3, 3], 0.5));
  con(q, { type: 'horizontal', refs: [E(l)] });
  const r2 = solve(q);
  ck('unrelated entity untouched', r2.ok && JSON.stringify(ent(r2, ci)) === JSON.stringify(entById(q, ci)));
}

{ // ölçülü dikdörtgen: köşe orijinde, 2 × 1
  const p = sk();
  const [b, rgt, t, lft] = add(p, rectEnts([0.1, 0.2], [1.7, 1.1]));
  con(p, { type: 'horizontal', refs: [E(b)] });
  con(p, { type: 'horizontal', refs: [E(t)] });
  con(p, { type: 'vertical', refs: [E(rgt)] });
  con(p, { type: 'vertical', refs: [E(lft)] });
  con(p, { type: 'hdistance', refs: [P(b, 'a'), P(b, 'b')], value: 2 });
  con(p, { type: 'vdistance', refs: [P(rgt, 'a'), P(rgt, 'b')], value: 1 });
  con(p, { type: 'coincident', refs: [P(b, 'a'), { o: 'origin' }] });
  const r = solve(p);
  const C = [ent(r, b).a, ent(r, b).b, ent(r, t).a, ent(r, t).b];
  ck('dimensioned rectangle', r.ok && nearP(C[0], [0, 0], 1e-9) && nearP(C[1], [2, 0], 1e-9) && nearP(C[2], [2, 1], 1e-9) && nearP(C[3], [0, 1], 1e-9), JSON.stringify(C));
  ck('implicit corners stay joined', r.ok && nearP(ent(r, rgt).a, ent(r, b).b, 1e-12) && nearP(ent(r, lft).b, ent(r, b).a, 1e-12));
}

{ // ağırlıklı sürükleme: yatay/dikey dikdörtgenin sağ üst köşesi hedefe, sol alt yerinde
  const p = sk();
  const [b, rgt, t, lft] = add(p, rectEnts([0, 0], [1, 1]));
  for (const id of [b, t]) con(p, { type: 'horizontal', refs: [E(id)] });
  for (const id of [rgt, lft]) con(p, { type: 'vertical', refs: [E(id)] });
  const r = solve(p, { drag: { ref: P(t, 'a'), to: [3, 2] } });
  ck('drag corner follows the mouse', r.ok && nearP(ent(r, t).a, [3, 2], 1e-6), JSON.stringify(ent(r, t).a));
  ck('drag keeps the opposite corner', r.ok && nearP(ent(r, b).a, [0, 0], 1e-6) && nearP(ent(r, b).b, [3, 0], 1e-6), JSON.stringify([ent(r, b).a, ent(r, b).b]));
  const w = solve(p, { drag: { ref: P(t, 'a'), to: [3, 2] }, weights: { [b]: 1e4 } });
  ck('weights keep the bottom edge', w.ok && nearP(ent(w, b).a, [0, 0], 1e-3));
}

{ // Review 1: yayın yarıçapı değişince süpürme yönü ve açısı korunur
  const p = sk();
  const [a] = add(p, arc([0, 0], 1, 0, 90));
  const c = con(p, { type: 'radius', refs: [E(a)], value: 2 });
  const r = solve(p);
  const sw = r.ok ? sweepOf(ent(r, a)) : NaN;
  ck('arc keeps its sweep when the radius changes', r.ok && near(measure(r.params, c), 2, 1e-8) && sw > 80 && sw < 100, `sweep=${sw}`);
  const q = sk();
  const [a2, l] = add(q, arc([0, 0], 1, 0, 90), line([0, 1], [-1, 1]));
  con(q, { type: 'horizontal', refs: [E(l)] });
  const c2 = con(q, { type: 'length', refs: [E(l)], value: 0.3 });
  const r2 = solve(q);
  const sw2 = r2.ok ? sweepOf(ent(r2, a2)) : NaN;
  ck('arc joined to a dimensioned line keeps its direction', r2.ok && near(measure(r2.params, c2), 0.3, 1e-8) && sw2 > 45 && sw2 < 135, `sweep=${sw2}`);
}

{ // Review 3: aynı yerdeki iki merkez arasına uzaklık; sıfır uzunluklu çizgi — NaN yok
  const p = sk();
  const [c1, c2] = add(p, circle([0, 0], 0.2), circle([0, 0], 0.3));
  const c = con(p, { type: 'distance', refs: [P(c1, 'c'), P(c2, 'c')], value: 0.5 });
  const r = solve(p);
  ck('distance between coincident centres', r.ok && allFinite(r.params) && near(measure(r.params, c), 0.5, 1e-8), `${r.ok} ${measure(r.params, c)}`);
  const q = sk();
  const [z] = add(q, line([1, 1], [1, 1]));
  con(q, { type: 'horizontal', refs: [E(z)] });
  con(q, { type: 'parallel', refs: [E(z), { o: 'x' }] });
  const r2 = solve(q);
  ck('zero-length line gives no NaN', allFinite(r2.params));
}

{ // çelişki: geometri değişmez, çelişen kısıtlar bildirilir
  const p = sk();
  const [l] = add(p, line([0, 0], [1, 0]));
  con(p, { type: 'horizontal', refs: [E(l)] });
  con(p, { type: 'length', refs: [E(l)], value: 1 });
  con(p, { type: 'hdistance', refs: [P(l, 'a'), P(l, 'b')], value: 2 });
  const before = JSON.stringify(p.ents);
  const r = solve(p);
  ck('conflict: not solved', !r.ok && r.conflicts.length > 0, JSON.stringify(r.conflicts));
  ck('conflict: geometry unchanged', JSON.stringify(r.params.ents) === before && JSON.stringify(p.ents) === before);
  const q = sk();
  const [m] = add(q, line([0, 0], [1, 0]));
  con(q, { type: 'fix', refs: [P(m, 'a')], at: [0, 0] });
  con(q, { type: 'fix', refs: [P(m, 'b')], at: [1, 0] });
  con(q, { type: 'coincident', refs: [P(m, 'a'), P(m, 'b')] });
  const r2 = solve(q);
  ck('conflict: two fixed points made coincident', !r2.ok && r2.conflicts.includes(q.constraints[2].id));
  ck('refPoint origin / handle', nearP(refPoint(q.ents, { o: 'origin' }), [0, 0]) && nearP(refPoint(q.ents, P(m, 'b')), [1, 0]));
}

{ // süre bütçesi: 50 dikdörtgen (200 çizgi), her biri H/V ve iki ölçülü, sürükleme çözümü
  const p = sk();
  const ids = [];
  for (let i = 0; i < 50; i++) {
    const x = (i % 10) * 2, y = Math.floor(i / 10) * 2;
    const [b, rgt, t, lft] = add(p, rectEnts([x, y], [x + 1, y + 1]));
    con(p, { type: 'horizontal', refs: [E(b)] }); con(p, { type: 'horizontal', refs: [E(t)] });
    con(p, { type: 'vertical', refs: [E(rgt)] }); con(p, { type: 'vertical', refs: [E(lft)] });
    ids.push(t);
  }
  const t0 = performance.now();
  const r = solve(p, { drag: { ref: P(ids[0], 'a'), to: [1.3, 1.2] } });
  const ms = performance.now() - t0;
  ck('drag solve on 200 lines < 40 ms', r.ok && ms < 40, `${ms.toFixed(1)} ms`);
}

// ---------------------------------------------------------------------------------------------------------------
// Görev 2: serbestlik analizi, kısıt ekleme, değer, bakım
// ---------------------------------------------------------------------------------------------------------------
const clone = (o) => JSON.parse(JSON.stringify(o));
const addC = (p, c) => { const r = addConstraint(p, c); if (!r.ok) throw new Error(`addConstraint ${c.type}: ${r.reason}`); return [r.params, r.id]; };
function sk2() { const p = sk(); add(p, circle([0, 0], 1)); return p; }

{ // serbestlik derecesi
  let p = sk();
  add(p, line([0, 0], [1, 0.3]));
  let a = analyzeDof(p);
  ck('free line: 4 DOF, status none', a.dof === 4 && a.status === 'none', JSON.stringify({ dof: a.dof, s: a.status }));
  p = sk(); add(p, circle([0, 0], 1));
  ck('free circle: 3 DOF', analyzeDof(p).dof === 3);
  p = sk(); add(p, arc([0, 0], 1, 0, 90));
  ck('free arc: 5 DOF', analyzeDof(p).dof === 5);
  p = sk(); add(p, arc([0, 0], 1, 0, 90), line([0, 1], [-1, 1]));
  ck('line joined to arc: 7 DOF', analyzeDof(p).dof === 7, String(analyzeDof(p).dof));

  p = sk();
  const [b, rgt, t, lft] = add(p, rectEnts([0.1, 0.2], [1.7, 1.1]));
  let id;
  for (const e of [b, t]) [p] = addC(p, { type: 'horizontal', refs: [E(e)] });
  for (const e of [rgt, lft]) [p] = addC(p, { type: 'vertical', refs: [E(e)] });
  a = analyzeDof(p);
  ck('H/V rectangle: 4 DOF, under', a.dof === 4 && a.status === 'under', JSON.stringify({ dof: a.dof, s: a.status }));
  [p, id] = addC(p, { type: 'hdistance', refs: [P(b, 'a'), P(b, 'b')], value: 2 });
  [p] = addC(p, { type: 'vdistance', refs: [P(rgt, 'a'), P(rgt, 'b')], value: 1 });
  ck('dimensioned rectangle: 2 DOF', analyzeDof(p).dof === 2);
  ck('addConstraint gives ids k<n> and kseq', id === 'k5' && p.kseq === 6 && p.constraints.length === 6, `${id} ${p.kseq}`);
  [p] = addC(p, { type: 'coincident', refs: [P(b, 'a'), { o: 'origin' }] });
  a = analyzeDof(p);
  ck('rectangle at the origin: fully defined', a.dof === 0 && a.status === 'full' && [b, rgt, t, lft].every((e) => a.fullEnts.has(e)), JSON.stringify({ dof: a.dof, s: a.status, full: [...a.fullEnts] }));
  ck('solved by addConstraint', nearP(entById(p, t).a, [2, 1], 1e-9), JSON.stringify(entById(p, t).a));

  // gereksiz ve çelişen kısıt reddedilir, girdi değişmez
  const before = JSON.stringify(p);
  const red = addConstraint(p, { type: 'parallel', refs: [E(b), E(t)] });
  ck('redundant parallel is refused', !red.ok && red.reason === 'redundant' && JSON.stringify(p) === before, JSON.stringify(red.reason));
  const con = addConstraint(p, { type: 'length', refs: [E(b)], value: 5 });
  ck('conflicting length is refused', !con.ok && con.reason === 'conflict' && JSON.stringify(p) === before, JSON.stringify(con.reason));
  const coin = addConstraint(p, { type: 'coincident', refs: [P(b, 'b'), P(rgt, 'a')] });
  ck('coincident inside an implicit group is redundant', !coin.ok && coin.reason === 'redundant');
  const refd = addConstraint(p, { type: 'length', refs: [E(b)], driving: false });
  ck('reference dimension is accepted with the measured value', refd.ok && near(refd.params.constraints.at(-1).value, 2, 1e-9) && analyzeDof(refd.params).status === 'full');
  ck('invalid refs are refused', addConstraint(p, { type: 'radius', refs: [E(b)], value: 1 }).reason === 'invalid' && addConstraint(p, { type: 'horizontal', refs: [E('e99')] }).reason === 'invalid');

  // değer değiştirme
  const w = p.constraints.find((c) => c.type === 'hdistance').id;
  const sv3 = setValue(p, w, 3);
  ck('setValue moves the geometry', sv3.ok && nearP(entById(sv3.params, b).b, [3, 0], 1e-9) && nearP(entById(sv3.params, t).a, [3, 1], 1e-9));
  ck('setValue rejects negative distances (Review 2)', setValue(p, w, -1).reason === 'invalid' && !setValue(p, w, -1).ok);
  const qL = clone(p); qL.constraints.push({ id: 'k99', type: 'length', refs: [E(lft)], value: 1 });
  ck('setValue rejects length 0', setValue(qL, 'k99', 0).reason === 'invalid');
  const qa = sk(); const [m1, m2] = add(qa, line([0, 0], [1, 0]), line([0, 0], [0.5, 0.8]));
  const [qa2, ka] = addC(qa, { type: 'angle', refs: [E(m1), E(m2)] });
  ck('angle filled from geometry', near(qa2.constraints[0].value, measure(qa, qa2.constraints[0]), 1e-12));
  ck('setValue rejects angle 200 and 0', setValue(qa2, ka, 200).reason === 'invalid' && setValue(qa2, ka, 0).reason === 'invalid' && setValue(qa2, ka, 120).ok);
  {
    // açı değişince gerçekten yazılan açıya gidilmeli (sin(θ − v) = 0'ın θ = v + 180° kökü de çözüm sayılmamalı)
    const q0 = sk(); const [h1, h2] = add(q0, line([0, 0], [1, 0]), line([0, 0], [Math.cos(30 * Math.PI / 180), Math.sin(30 * Math.PI / 180)]));
    const push = (c) => { (q0.constraints || (q0.constraints = [])).push({ id: `k${++kn}`, ...c }); };
    push({ type: "fix", refs: [P(h1, "a")] }); push({ type: "fix", refs: [P(h1, "b")] });
    push({ type: "coincident", refs: [P(h2, "a"), P(h1, "a")] }); push({ type: "length", refs: [E(h2)], value: 1 });
    const [q1, kq] = addC(q0, { type: 'angle', refs: [E(h1), E(h2)] });
    const res = [];
    for (const [from, to] of [[30, 120], [30, 170], [30, 150]]) {
      const a = setValue(q1, kq, from), b = a.ok && setValue(a.params, kq, to);
      res.push([to, b && b.ok ? measure(b.params, b.params.constraints.find((c) => c.id === kq)) : null]);
    }
    const a150 = setValue(q1, kq, 150), b10 = a150.ok && setValue(a150.params, kq, 10);
    res.push([10, b10 && b10.ok ? measure(b10.params, b10.params.constraints.find((c) => c.id === kq)) : null]);
    ck('angle setValue reaches the typed angle (30→120, 30→170, 30→150, 150→10)', res.every(([t, m]) => m !== null && near(m, t, 1e-6)), JSON.stringify(res));
  }
  ck('governing: no dimension → null', governing(qa2, m1, 'length') === null && governing(p, b, 'length') === null);
  const [pl, kl] = addC(qa2, { type: 'length', refs: [E(m1)], value: 1 });
  ck('governing: line length', governing(pl, m1, 'length')?.id === kl);
  const [pg, kg] = addC(sk2(), { type: 'diameter', refs: [E('e1')], value: 2 });
  ck('governing: radius field → diameter dimension', governing(pg, 'e1', 'radius')?.id === kg);
  ck('constraintRefsEnts / constraintLabel', JSON.stringify(constraintRefsEnts({ refs: [P('e3', 'a'), E('e4'), { o: 'x' }, P('e3', 'b')] })) === '["e3","e4"]'
    && constraintLabel({ type: 'length', value: 2.5 }) === 'Uzunluk 2.5' && constraintLabel({ type: 'angle', value: 30, driving: false }) === '(Açı 30°)'
    && constraintLabel({ type: 'horizontal' }) === 'Yatay', constraintLabel({ type: 'angle', value: 30, driving: false }));
}

{ // Review 4: büyük taslak analiz edilmez
  const p = sk();
  for (let i = 0; i < 400; i++) add(p, line([i, 0], [i + 0.5, 1]));
  p.constraints = [{ id: 'k1', type: 'horizontal', refs: [E('e1')] }]; p.kseq = 1;
  const t0 = performance.now();
  const a = analyzeDof(p);
  const ms = performance.now() - t0;
  ck('400 lines: analysis skipped quickly', a.status === 'skipped' && ms < 50, `${a.status} ${ms.toFixed(1)} ms`);
}

{ // bakım: keepCorner, afterTrim, prune (Review 5)
  let p = sk();
  const [b, rgt, t, lft] = add(p, rectEnts([0, 0], [2, 1]));
  for (const e of [b, t]) [p] = addC(p, { type: 'horizontal', refs: [E(e)] });
  for (const e of [rgt, lft]) [p] = addC(p, { type: 'vertical', refs: [E(e)] });
  let kw; [p, kw] = addC(p, { type: 'hdistance', refs: [P(b, 'a'), P(b, 'b')], value: 2 });
  [p] = addC(p, { type: 'vdistance', refs: [P(rgt, 'a'), P(rgt, 'b')], value: 1 });
  [p] = addC(p, { type: 'coincident', refs: [P(b, 'a'), { o: 'origin' }] });
  void t; void lft;
  // köşe yuvarlama: sanal köşe ölçüleri taşır
  const before = clone(p);
  const corner = findCorner(p, [2, 0], 0.01);
  const fa = fillet(p, corner, 0.25);
  keepCorner(before, p, corner);
  const vc = p.ents.find((e) => e.type === 'point' && e.cons);
  ck('fillet keeps a construction point at the old corner', !!vc && nearP(vc.p, [2, 0], 1e-12));
  ck('width dimension now ends at the virtual corner', !!vc && JSON.stringify(p.constraints.find((c) => c.id === kw).refs[1]) === JSON.stringify(P(vc.id, 'p')));
  ck('virtual corner stays on both edges', !!vc && p.constraints.filter((c) => c.type === 'onCurve' && c.refs[0].e === vc.id).length === 2);
  [p] = addC(p, { type: 'tangent', refs: [E(fa.id), E(b)] });
  [p] = addC(p, { type: 'tangent', refs: [E(fa.id), E(rgt)] });
  [p] = addC(p, { type: 'radius', refs: [E(fa.id)] });
  const r3 = setValue(p, kw, 3);
  const A = r3.ok && entById(r3.params, fa.id), Bq = r3.ok && entById(r3.params, b), Rq = r3.ok && entById(r3.params, rgt);
  const [S0, E0] = A ? ends(A) : [null, null];
  ck('after the width changes the fillet stays tangent and attached', r3.ok && near(A.r, 0.25, 1e-9) && nearP(entById(r3.params, vc.id).p, [3, 0], 1e-9)
    && (nearP(S0, Bq.b, 1e-9) || nearP(S0, Rq.a, 1e-9)) && (nearP(E0, Bq.b, 1e-9) || nearP(E0, Rq.a, 1e-9)) && Math.abs(sweepOf(A) - 90) < 1e-6,
    r3.ok ? JSON.stringify({ c: A.c, r: A.r, sw: sweepOf(A) }) : JSON.stringify(r3.conflicts));
  ck('fully defined after fillet + radius', r3.ok && analyzeDof(r3.params).status === 'full', r3.ok ? `${analyzeDof(r3.params).status} ${analyzeDof(r3.params).dof}` : '');

  // pah: kenar uzunluğu sanal köşeye uzaklık olur
  let q = sk();
  const [qb, , qt] = add(q, rectEnts([0, 0], [2, 1]));
  [q] = addC(q, { type: 'length', refs: [E(qb)], value: 2 });
  [q] = addC(q, { type: 'equal', refs: [E(qt), E(qb)] });
  const qbef = clone(q);
  const cq = findCorner(q, [2, 0], 0.01);
  chamfer(q, cq, 0.2);
  keepCorner(qbef, q, cq);
  const vq = q.ents.find((e) => e.type === 'point' && e.cons);
  const cl = q.constraints.find((c) => c.type === 'distance');
  ck('equal on the shortened edge is dropped', !q.constraints.some((c) => c.type === 'equal'));
  ck('chamfer turns the edge length into a distance to the virtual corner', !!vq && !q.constraints.some((c) => c.type === 'length') && !!cl && near(cl.value, 2) && solve(q).ok);

  // kırpma: kırpılan kenarın uzunluk ölçüsü ve yeri değişen uç düşer, yön kısıtı kalır
  let u = sk();
  const [u1] = add(u, line([0, 0], [2, 0]), line([1, -1], [1, 1]));
  [u] = addC(u, { type: 'horizontal', refs: [E(u1)] });
  [u] = addC(u, { type: 'length', refs: [E(u1)], value: 2 });
  [u] = addC(u, { type: 'fix', refs: [P(u1, 'b')], at: [2, 0] });
  const ubef = clone(u);
  trim(u, u1, [1.8, 0]);
  afterTrim(ubef, u, u1);
  ck('trim drops the length and the moved end, keeps horizontal', u.constraints.length === 1 && u.constraints[0].type === 'horizontal' && solve(u).ok, JSON.stringify(u.constraints.map((c) => c.type)));

  // prune: silinen varlık; son kısıt gidince alanlar kalkar
  let v = sk();
  const [v1] = add(v, line([0, 0], [1, 0.2]));
  [v] = addC(v, { type: 'horizontal', refs: [E(v1)] });
  v.ents = [];
  prune(v);
  ck('prune removes dangling constraints and the empty fields', !('constraints' in v) && !('kseq' in v));
}

// ---------------------------------------------------------------------------------------------------------------
// Son inceleme düzeltmeleri
// ---------------------------------------------------------------------------------------------------------------
{
  // sürüklenen uç başka bir ucun üzerinden geçerken onu kapıp götürmemeli (gruplar sürükleme başındaki geometriden)
  let p = sk();
  const [A, B, C] = add(p, line([0, 0], [1, 0]), line([1.5, 0.5], [2.5, 0.5]), line([0, 3], [1, 3.4]));
  [p] = addC(p, { type: 'horizontal', refs: [E(C)] });
  const start = clone(p);
  let cur = p;
  for (const to of [[1.2, 0.3], [1.5, 0.5], [1.5, 1.2], [1.2, 0.5]]) {
    const r = solve(cur, { drag: { ref: P(A, 'b'), to }, joinFrom: start });
    if (r.ok) cur = r.params;
  }
  ck('constrained drag does not pick up an end it passes over', nearP(entById(cur, A).b, [1.2, 0.5], 1e-6) && nearP(entById(cur, B).a, [1.5, 0.5], 1e-9),
    JSON.stringify([entById(cur, A).b, entById(cur, B).a]));

  // genişliği 0 yapmak köşeleri kalıcı olarak birleştirmemeli: reddedilir
  let q = sk();
  const [b, rt, t, lf] = add(q, rectEnts([0, 0], [2, 1]));
  [q] = addC(q, { type: 'horizontal', refs: [E(b)] });
  [q] = addC(q, { type: 'vertical', refs: [E(rt)] });
  [q] = addC(q, { type: 'horizontal', refs: [E(t)] });
  [q] = addC(q, { type: 'vertical', refs: [E(lf)] });
  const [q2, kw] = addC(q, { type: 'hdistance', refs: [P(b, 'a'), P(b, 'b')] });
  const z = setValue(q2, kw, 0);
  ck('setting a width to 0 (two corners would merge) is refused', !z.ok && z.reason === 'conflict');
  ck('the sketch can still take another width afterwards', setValue(q2, kw, 3).ok);

  // yerinde döndürme / aynalama: kısıt yönleri yeni geometriden, aynalanan yayın s/e başvuruları takas
  const holdAll = (sk0, ids) => ids.flatMap((id) => handlesOf(entById(sk0, id), true).map(([k, pt]) => ({ ref: { e: id, k }, to: pt.slice() })));
  const keepsAll = (r, sk0, ids) => r.ok && ids.every((id) => handlesOf(entById(sk0, id), true).every(([k, pt]) => nearP(refPoint(r.params.ents, { e: id, k }), pt, 1e-7)));
  const rids = [b, rt, t, lf];
  const vd = addConstraint(q2, { type: 'vdistance', refs: [P(lf, 'b'), P(lf, 'a')] });
  const r0 = vd.params;
  transformEnts(r0, rids, { rot: 180, cx: 1, cy: 0.5 });
  ck('precondition: a 180° rotation breaks the stored directions', !keepsAll(solve(clone(r0), { drag: holdAll(r0, rids) }), r0, rids));
  const fixedRot = clone(r0);
  ck('afterTransform exists', typeof KCm.afterTransform === 'function');
  if (typeof KCm.afterTransform === 'function') KCm.afterTransform(fixedRot, rids);
  ck('180° in-place rotation of a dimensioned rectangle is accepted', keepsAll(solve(fixedRot, { drag: holdAll(fixedRot, rids) }), fixedRot, rids));

  let m = sk();
  const [ax, ar, ln] = add(m, line([0, -5], [0, 5]), arc([2, 0], 1, 0, 90), line([3, 0], [3, -2]));
  [m] = addC(m, { type: 'vdistance', refs: [P(ar, 's'), P(ln, 'b')] });
  [m] = addC(m, { type: 'tangent', refs: [E(ln), E(ar)] });
  mirror(m, [ar, ln], ax, false);
  if (typeof KCm.afterTransform === 'function') KCm.afterTransform(m, [ar, ln], { mirrored: true });
  ck('mirroring swaps the arc end refs (s ↔ e)', m.constraints[0].refs[0].k === 'e');
  ck('in-place mirror of an arc and a tangent line is accepted', keepsAll(solve(m, { drag: holdAll(m, [ar, ln]) }), m, [ar, ln]));
}

// ---------------------------------------------------------------------------------------------------------------
// Görev 3: model — ölçü değişince katı değişir; ölçü yazısının yeri önbelleği bozmaz
// ---------------------------------------------------------------------------------------------------------------
{
  let p = sk();
  const [b, rgt, t, lft] = add(p, rectEnts([0, 0], [2, 1]));
  for (const e of [b, t]) [p] = addC(p, { type: 'horizontal', refs: [E(e)] });
  for (const e of [rgt, lft]) [p] = addC(p, { type: 'vertical', refs: [E(e)] });
  let kw; [p, kw] = addC(p, { type: 'hdistance', refs: [P(b, 'a'), P(b, 'b')], value: 2 });
  [p] = addC(p, { type: 'vdistance', refs: [P(rgt, 'a'), P(rgt, 'b')], value: 1 });
  [p] = addC(p, { type: 'coincident', refs: [P(b, 'a'), { o: 'origin' }] });
  const m = newModel('k');
  const s = newNode(m, 'sketch', { params: p });
  const f = newNode(m, 'sk_extrude', { params: { sketch: s.id, d: 0.5 } });
  const ev = new Evaluator();
  const v0 = namedMesh(m, toMesh(ev.result(m))).volume;
  ck('extrude of the dimensioned sketch', near(v0, 1, 1e-9), String(v0));
  const k0 = ev.key(m, f.id);
  s.params.constraints.find((c) => c.id === kw).pos = [1, -0.3];
  ck('moving a dimension label keeps the cache key', ev.key(m, f.id) === k0);
  const r = setValue(s.params, kw, 3);
  s.params = r.params;
  const v1 = namedMesh(m, toMesh(ev.result(m))).volume;
  ck('changing the width dimension changes the solid', r.ok && ev.key(m, f.id) !== k0 && near(v1, 1.5, 1e-9), String(v1));
}

// ---------------------------------------------------------------------------------------------------------------
// Görev 4–5: çizim yerleşimi (DOM'suz)
// ---------------------------------------------------------------------------------------------------------------
{
  ck('two-point dimension: label beside → vertical, above → horizontal, diagonal → aligned',
    inferDistType([0, 0], [2, 1], [3, 0.5]) === 'vdistance' && inferDistType([0, 0], [2, 1], [1, 2]) === 'hdistance' && inferDistType([0, 0], [2, 1], [3, 2]) === 'distance');
  const p = sk();
  const [l, ci, ar] = add(p, line([0, 0], [2, 0]), circle([5, 0], 1), arc([0, 5], 1, 0, 90));
  const px = 0.01;
  const g = dimGeometry(p, { type: 'length', refs: [E(l)], value: 2, pos: [0, 0.5] }, px);
  ck('length dimension: line offset to the label, text 2', !!g && g.text === '2' && g.lines.some(([a, b]) => nearP(a, [0, 0.5]) && nearP(b, [2, 0.5])) && g.arrows.length === 2);
  ck('label position is relative to the measured geometry (line midpoint)', !!g && nearP(g.at, [1, 0.5]) && nearP(dimAnchor(p, { type: 'length', refs: [E(l)] }), [1, 0]));
  const moved = { ...p, ents: p.ents.map((e) => (e.id === l ? { ...e, a: [10, 0], b: [12, 0] } : e)) };
  const gm = dimGeometry(moved, { type: 'length', refs: [E(l)], value: 2, pos: [0, 0.5] }, px);
  ck('label follows the line when it moves', !!gm && nearP(gm.at, [11, 0.5]));
  const gr = dimGeometry(p, { type: 'radius', refs: [E(ar)], value: 1 }, px);
  ck('radius dimension text R1', !!gr && gr.text === 'R1');
  const gd = dimGeometry(p, { type: 'diameter', refs: [E(ci)], value: 2, driving: false }, px);
  ck('reference diameter text (Ø2)', !!gd && gd.text === '(Ø2)');
  const ga = dimGeometry(p, { type: 'angle', refs: [E(l), { o: 'y' }], value: 90 }, px);
  ck('angle dimension has an arc', !!ga && ga.arcs.length === 1 && ga.text === '90°');
  const ge = dimGeometry(p, { type: 'angle', refs: [E(l), { o: 'y' }], value: 90, pos: [1, -1] }, px);
  ck('angle label outside the sector gets an extension arc to the label', !!ge && ge.arcs.length === 2 && near(ge.arcs[1].a0, 315, 1e-9) && near(ge.arcs[1].a1 % 360, 0, 1e-9), JSON.stringify(ge && ge.arcs));
  ck('angle between parallel lines is not drawn', dimGeometry(p, { type: 'angle', refs: [E(l), { o: 'x' }], value: 90 }, px) === null);
  const an = glyphAnchors(p, { type: 'parallel', refs: [E(l), { o: 'x' }] });
  ck('glyph anchors: line midpoint, none for an axis', an.length === 1 && nearP(an[0], [1, 0]));
  ck('glyph anchors: coincident at the point', JSON.stringify(glyphAnchors(p, { type: 'coincident', refs: [P(l, 'b'), P(ci, 'c')] })) === '[[2,0]]');
  // 1.13.0: origin ilk referansken H/V glyph anchors varlık noktasına yerleşir (boş dönmez)
  const anOrig = glyphAnchors(p, { type: 'horizontal', refs: [{ o: 'origin' }, P(l, 'b')] });
  ck('glyph anchors: H/V with origin first ref', anOrig.length === 1 && nearP(anOrig[0], [2, 0]), JSON.stringify(anOrig));
}

// ---------------------------------------------------------------------------------------------------------------
// 1.13.0: kısmi fazlalık kabulü (2 denklemden 1'i yeni kısıt getiriyorsa) + afterTrim yön kısıtlarını yeni parçaya kopyalar
// ---------------------------------------------------------------------------------------------------------------
{
  let p = sk();
  const [l1] = add(p, line([0, 0], [2, 0]));
  [p] = addC(p, { type: 'fix', refs: [P(l1, 'a')] });
  [p] = addC(p, { type: 'horizontal', refs: [E(l1)] });
  // b'nin y'si zaten yatay kısıtla 0'a kilitli (DOF=1), fix(b) 2 denklemli ama x'i kısıtlayıp DOF 1→0 yapıyor → kabul edilmeli
  const rf = addConstraint(p, { type: 'fix', refs: [P(l1, 'b')] });
  ck('partial redundancy accepted when DOF drops >= 1', rf.ok && analyzeDof(rf.params).dof === 0, JSON.stringify(rf.reason || analyzeDof(rf.params)));
  // zaten DOF=0 iken ikinci fix reddedilir
  const rf2 = addConstraint(rf.params, { type: 'fix', refs: [P(l1, 'b')] });
  ck('full redundancy still refused', !rf2.ok && rf2.reason === 'redundant', JSON.stringify(rf2.reason));

  // afterTrim: çizgi ortadan kesilince iki parça oluşur; horizontal kısıtı yeni parçaya da kopyalanır
  let t = sk();
  const [tl] = add(t, line([0, 0], [4, 0]), line([1, -1], [1, 1]), line([3, -1], [3, 1]));
  [t] = addC(t, { type: 'horizontal', refs: [E(tl)] });
  const bef = clone(t);
  trim(t, tl, [2, 0]);
  afterTrim(bef, t, tl);
  const hs = (t.constraints || []).filter((c) => c.type === 'horizontal');
  ck('afterTrim copies horizontal to split line piece', hs.length === 2, JSON.stringify(hs));
}

if (fails) { console.log(`\n${fails} KISIT TESTİ BAŞARISIZ`); process.exit(1); }
console.log('\nTÜM KISIT TESTLERİ GEÇTİ');
