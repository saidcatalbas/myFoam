/**
 * Mesh'e gönderilecek paket: ana yüzey (bölge gövdeleri hariç) ve bölge gövdelerinin (inceltme / MRF / gözenekli)
 * ayrı STL'leri, rol verileriyle birlikte. Bütün uzunluklar SI (model mm ise 0.001 ile çarpılır). Arayüz ve Parametrik
 * Çalışma'nın geometri işçisi aynı işlevi kullanır.
 */
import {
  topLevel, isZoneBody, isTwoD, namedMesh, toMesh, toSTL, scaleMesh, word, mrfAxis, prim, bounds, pointInSolid,
} from './model.js';
import { intersect, transform, translation } from './kernel.js';
import { bodyInfo } from './measure.js';

const unitScale = (model) => (model && model.unit === 'mm' ? 0.001 : 1);
const norm = (v) => { const l = Math.hypot(...v) || 1; return v.map((x) => x / l); };
const dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
const si = (v, uf) => v.map((x) => +(x * uf).toPrecision(12));

/** dir'e dik ilk eksen (z, y, x sırasıyla); hiçbiri tam dik değilse en az eğik olanın dik bileşeni */
function perpAxis(e1) {
  const cands = [[0, 0, 1], [0, 1, 0], [1, 0, 0]];
  for (const c of cands) if (Math.abs(dot(e1, c)) < 1e-9) return c;
  let best = cands[0];
  for (const c of cands) if (Math.abs(dot(e1, c)) < Math.abs(dot(e1, best))) best = c;
  const d = dot(e1, best);
  return norm(best.map((x, i) => x - d * e1[i]));
}

/** Katının dir doğrultusundaki boyu (model birimi) */
function extentAlong(polys, dir) {
  let lo = Infinity, hi = -Infinity;
  for (const p of polys) for (const v of p.v) { const s = dot(v, dir); lo = Math.min(lo, s); hi = Math.max(hi, s); }
  return hi > lo ? hi - lo : 0;
}

/** Ağın bütün üçgenleri tek yamada (bölge STL'i tek "solid <ad>") */
function singleRegion(me, name) { return { ...me, regions: [name], tags: new Int32Array(me.tags.length) }; }

/** Ana yüzeyin her yaması için: üçgen merkezlerinin tamamı bölge katısının içinde mi */
function splitPatches(named, polys) {
  const [mn, mx] = bounds(polys);
  const P = named.positions, T = named.tris;
  const inside = new Array(named.regions.length).fill(true);
  const seen = new Array(named.regions.length).fill(false);
  for (let t = 0; t < named.tags.length; t++) {
    const r = named.tags[t];
    seen[r] = true;
    if (!inside[r]) continue;
    const c = [0, 1, 2].map((k) => (P[3 * T[3 * t] + k] + P[3 * T[3 * t + 1] + k] + P[3 * T[3 * t + 2] + k]) / 3);
    if (c.some((x, k) => x < mn[k] || x > mx[k]) || !pointInSolid(polys, c)) inside[r] = false;
  }
  const rotating = [], nonRotating = [];
  named.regions.forEach((nm, r) => { if (seen[r]) (inside[r] ? rotating : nonRotating).push(nm); });
  return { rotating: [...new Set(rotating)], nonRotating: [...new Set(nonRotating.filter((x) => !rotating.includes(x)))] };
}

/**
 * Paketi kur. opts.file: ana dosya adı (uzantısız); opts.named: hazır ana ağ (namedMesh; yoksa hesaplanır).
 * → { file, stl, info: { nTriangles, nOpen, nNonManifold, patches }, twoD: { z0, z1 } | null, zones: [...], errors, warnings }
 */
export function buildPackage(model, ev, opts = {}) {
  const uf = unitScale(model);
  const file = word(opts.file || model.name || 'model');
  const errors = [], warnings = [];
  const named = opts.named || namedMesh(model, toMesh(ev.result(model)));
  const stl = toSTL(scaleMesh(named, uf), file);
  const info = { nTriangles: named.nTriangles, nOpen: named.nOpen, nNonManifold: named.nNonManifold, patches: named.regions.slice() };
  const two = isTwoD(model) && named.nTriangles > 0;
  const zb = two ? [named.bounds[0][2], named.bounds[1][2]] : null;      // dilim, model biriminde
  const twoD = two ? { z0: zb[0] * uf, z1: zb[1] * uf } : null;
  // gizli bölge gövdeleri gönderilmez (gizli gövdeler gibi); panel göndermeden önce adlarıyla sorar, çünkü vakadaki
  // MRF / gözenekli / inceltme girdileri bu gönderimle silinir
  const hiddenZones = topLevel(model).filter((n) => n.hidden && isZoneBody(n)).map((n) => ({ name: n.name, kind: n.role.kind }));
  const out = { file, stl, info, twoD, zones: [], hiddenZones, errors, warnings };
  if (!named.nTriangles) errors.push('Dışa aktarılacak gövde yok (bölge gövdeleri ana yüzeye girmez)');

  const zoneNodes = topLevel(model).filter((n) => !n.hidden && isZoneBody(n));
  if (!zoneNodes.length) return out;
  if (model.nodes.some((n) => n.kind === 'partition')) {
    errors.push('Bölme olan modelde bölge gövdesi kullanılamaz: rolleri kaldırın ya da bölmeyi çözün');
    return out;
  }
  // ad: OpenFOAM sözcüğü; ana yüzeyin yama adlarıyla ya da dosya adıyla çakışırsa _zone eki; büyük/küçük harf
  // ayrımsız tekil (Windows dosya adları)
  const taken = new Set([...named.regions, file, `${file}_2d`].map((s) => s.toLowerCase()));
  const solids = [];
  for (const n of zoneNodes) {
    const base = word(n.name || n.id);
    let name = taken.has(base.toLowerCase()) ? `${base}_zone` : base;
    for (let k = 2; taken.has(name.toLowerCase()); k++) name = `${base}_zone${k}`;
    taken.add(name.toLowerCase());
    let polys;
    try { polys = ev.solid(model, n.id); } catch (e) { errors.push(`${n.name}: ${e.message}`); continue; }
    const zm0 = polys.length ? toMesh(polys) : null;
    if (!zm0 || !zm0.nTriangles || zm0.nOpen || zm0.nNonManifold) { errors.push(`Bölge gövdesi kapalı değil: ${n.name}`); continue; }
    const role = n.role;
    if (two) {
      const [mn, mx] = bounds(polys);
      const tol = 1e-6 * Math.max(1e-12, zb[1] - zb[0], ...mx.map((x, i) => x - mn[i]));
      if (mn[2] > zb[0] + tol || mx[2] < zb[1] - tol) { errors.push(`Bölge gövdesi dilimi boydan boya kesmiyor: ${n.name}`); continue; }
      if (role.kind === 'mrf') {
        const ax = mrfAxis(model, ev, n.id).axis;
        if (Math.abs(Math.abs(ax[2]) - 1) > 1e-9) { errors.push(`2B'de dönen bölgenin ekseni z olmalı: ${n.name}`); continue; }
      }
      // dilim kutusuyla kırp (x / y'de gövdeden geniş)
      const pad = 1 + Math.max(...mx.map((x, i) => x - mn[i]));
      const size = [mx[0] - mn[0] + 2 * pad, mx[1] - mn[1] + 2 * pad, zb[1] - zb[0]];
      const ctr = [(mn[0] + mx[0]) / 2, (mn[1] + mx[1]) / 2, (zb[0] + zb[1]) / 2];
      polys = intersect(polys, transform(prim('box', { size }), translation(ctr)));
    }
    const zm = two ? toMesh(polys) : zm0;
    if (two && (!zm || !zm.nTriangles || zm.nOpen || zm.nNonManifold)) {
      errors.push(`Bölge gövdesi 2B dilime kırpılınca kapalı kalmadı: ${n.name}`);
      continue;
    }
    const z = { name, file: `${name}.stl`, stl: toSTL(scaleMesh(singleRegion(zm, name), uf), name), kind: role.kind, level: Math.max(0, Math.round(Number(role.level) || 0)), node: n.id };
    if (role.kind === 'mrf') {
      const { axis, origin } = mrfAxis(model, ev, n.id);
      z.mrf = { omega: (Number(role.rpm) || 0) * 2 * Math.PI / 60, axis: norm(axis), origin: si(origin, uf), ...splitPatches(named, polys) };
    } else if (role.kind === 'porous') {
      const e1 = norm(Array.isArray(role.dir) ? role.dir.map(Number) : [1, 0, 0]);
      const L = Number(role.L) > 0 ? Number(role.L) : extentAlong(polys, e1);
      z.porous = { dp: Number(role.dp), U: Number(role.U), L: +(L * uf).toPrecision(12), model: role.model === 'viscous' ? 'viscous' : 'inertial',
        aniso: Number(role.aniso), rho: Number(role.rho), e1, e3: perpAxis(e1) };
    }
    out.zones.push(z);
    solids.push({ name: n.name, polys });
  }
  // kesişen bölge gövdeleri: ortak hücreler yalnız bir cellZone'a girebilir
  for (let i = 0; i < solids.length; i++) for (let j = i + 1; j < solids.length; j++) {
    const A = solids[i], B = solids[j];
    const [a0, a1] = bounds(A.polys), [b0, b1] = bounds(B.polys);
    if ([0, 1, 2].some((k) => a0[k] >= b1[k] || b0[k] >= a1[k])) continue;
    const v = bodyInfo(intersect(A.polys, B.polys)).volume;
    const ref = Math.min(bodyInfo(A.polys).volume, bodyInfo(B.polys).volume);
    if (v > 1e-6 * ref) warnings.push(`Bölge gövdeleri kesişiyor: ${A.name}, ${B.name} (ortak hücreler yalnız birinin bölgesine girer)`);
  }
  return out;
}
