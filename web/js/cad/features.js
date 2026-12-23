// myFoam CAD: taslak tabanlı katı özellikleri — çekme (delikli bölgeler, yön seçenekleri, eğim açısı), döndürme
// (taslağın x/y ekseni ya da bir çizgisi çevresinde, tam/kısmi), süpürme (yol boyunca dönmeyi en aza indiren
// çerçeveler, köşelerde gönye kesitleri) ve loft (kesitler arası düz yüzeyler). DOM'dan bağımsızdır.
//
// Çokgen etiketleri yüz anahtarlarıdır: yan yüzler taslak varlık kimliğiyle (e3 …; bir yay/eğrinin tüm
// segmentleri aynı anahtarı taşır, böylece tek yüz olarak adlandırılır ve çokgenleştirme ayarı değişince ad
// kaybolmaz), kapaklar 'bottom'/'top' (çekme, taslak normaline göre alt/üst) ya da 'start'/'end'.
import { polygon, triangulateRings } from './kernel.js';
import { analyze, planeFrame, toWorld, pathChain, loopArea, entById } from './sketch.js';

export const SKETCH_FEATURES = ['sk_extrude', 'sk_revolve', 'sweep', 'loft'];
export const isSketchFeature = (n) => !!n && SKETCH_FEATURES.includes(n.kind);

/** Özelliğin kullandığı taslak kimlikleri */
export function sketchRefs(n) {
  const p = (n && n.params) || {};
  if (n.kind === 'sk_extrude' || n.kind === 'sk_revolve') return [p.sketch].filter(Boolean);
  if (n.kind === 'sweep') return [p.profile, p.path].filter(Boolean);
  if (n.kind === 'loft') return (p.sections || []).filter(Boolean);
  return [];
}

const RAD = Math.PI / 180;
const v3 = {
  sub: (a, b) => [a[0] - b[0], a[1] - b[1], a[2] - b[2]],
  add: (a, b) => [a[0] + b[0], a[1] + b[1], a[2] + b[2]],
  mul: (a, s) => [a[0] * s, a[1] * s, a[2] * s],
  dot: (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2],
  cross: (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]],
  len: (a) => Math.hypot(a[0], a[1], a[2]),
  unit: (a) => { const l = Math.hypot(a[0], a[1], a[2]); return l > 0 ? [a[0] / l, a[1] / l, a[2] / l] : [0, 0, 0]; },
};

/** Rodrigues: v'yi birim eksen k çevresinde (cos, sin) kadar döndür */
function rot(v, k, c, s) {
  const kv = v3.cross(k, v), kd = v3.dot(k, v);
  return [v[0] * c + kv[0] * s + k[0] * kd * (1 - c), v[1] * c + kv[1] * s + k[1] * kd * (1 - c), v[2] * c + kv[2] * s + k[2] * kd * (1 - c)];
}

function getSketch(model, id) {
  if (!id) throw new Error('Taslak seçilmedi: Özellikler bölümünden bir taslak seçin');
  const s = (model.nodes || []).find((n) => n.id === id);
  if (!s || s.kind !== 'sketch') throw new Error('Başvurulan taslak bulunamadı (silinmiş olabilir)');
  return s;
}

/** Döngüyü istenen yöne çevir; anahtarlar kenarlarla birlikte taşınır (kenar i: pts[i] → pts[i+1]) */
function oriented(L, ccw) {
  if ((loopArea(L.pts) > 0) === ccw) return { pts: L.pts, keys: L.keys };
  const n = L.pts.length;
  return { pts: L.pts.slice().reverse(), keys: L.pts.map((_, i) => L.keys[(((n - 2 - i) % n) + n) % n]) };
}

/** Seçili (ya da tüm) geçerli bölgeler → [{ id, rings:[{pts, keys}] }] (dış saat yönü tersi, delikler saat yönü) */
function regionsOf(sk, sel, notes) {
  const an = analyze(sk.params);
  let rs = an.regions;
  if (Array.isArray(sel) && sel.length) rs = rs.filter((r) => sel.includes(r.id));
  const bad = rs.filter((r) => r.bad);
  rs = rs.filter((r) => !r.bad);
  if (an.openEnds.length || an.branches.length) notes.push(`"${sk.name}": ${an.openEnds.length} açık uç, ${an.branches.length} dallanma — kapalı olmayan çizgiler yok sayıldı`);
  if (bad.length) notes.push(`"${sk.name}": kendini kesen ${bad.length} bölge atlandı`);
  if (!rs.length) {
    if (!an.regions.length) throw new Error(`"${sk.name}" taslağında kapalı bölge yok`);
    throw new Error(bad.length ? `"${sk.name}" taslağındaki bölgeler kendini kesiyor` : 'Seçili bölge taslakta yok');
  }
  return rs.map((r) => ({ id: r.id, rings: [oriented(an.loops[r.outer], true), ...r.holes.map((h) => oriented(an.loops[h], false))] }));
}

function signedVolume(polys) {
  let v = 0;
  for (const p of polys) {
    const a = p.v[0];
    for (let i = 1; i + 1 < p.v.length; i++) v += v3.dot(a, v3.cross(p.v[i], p.v[i + 1]));
  }
  return v / 6;
}

function flipAll(polys) { return polys.map((p) => polygon(p.v.slice().reverse(), p.tag)).filter(Boolean); }

function finish(polys, notes) {
  const V = signedVolume(polys);
  if (!(Math.abs(V) > 0)) throw new Error('Özelliğin hacmi sıfır');
  return { polys: V < 0 ? flipAll(polys) : polys, note: notes.length ? notes.join('; ') : null };
}

const push = (out, v, tag) => { const p = polygon(v, tag); if (p) out.push(p); };

/** Dört noktalı yüz: düzlemsel değilse iki üçgen */
function quad(out, a, b, c, d, tag, tol) {
  const pl = polygon([a, b, c, d], tag);
  if (pl && Math.abs(v3.dot(pl.n, d) - pl.w) <= tol && Math.abs(v3.dot(pl.n, a) - pl.w) <= tol && Math.abs(v3.dot(pl.n, b) - pl.w) <= tol && Math.abs(v3.dot(pl.n, c) - pl.w) <= tol) { out.push(pl); return; }
  push(out, [a, b, c], tag);
  push(out, [a, c, d], tag);
}

/** Kapak üçgenleri: rings2 (2B) ile aynı sıradaki 3B noktalar P3; want: dışa bakan normal */
function cap(out, rings2, P3, want, tag) {
  const flat = [];
  for (const r of P3) for (const q of r) flat.push(q);
  for (const [i, j, k] of triangulateRings(rings2)) {
    let v = [flat[i], flat[j], flat[k]];
    const n = v3.cross(v3.sub(v[1], v[0]), v3.sub(v[2], v[0]));
    if (v3.dot(n, want) < 0) v = v.reverse();
    push(out, v, tag);
  }
}

// ---------------------------------------------------------------------------------------------------------------
// çekme
// ---------------------------------------------------------------------------------------------------------------
/** Gönyeli ofset (sola, dl > 0): kenarlar paralel kalır */
function offsetRing(pts, dl) {
  const n = pts.length;
  const out = new Array(n);
  for (let i = 0; i < n; i++) {
    const a = pts[(i + n - 1) % n], b = pts[i], c = pts[(i + 1) % n];
    const l1 = Math.hypot(b[0] - a[0], b[1] - a[1]), l2 = Math.hypot(c[0] - b[0], c[1] - b[1]);
    const n1 = [-(b[1] - a[1]) / l1, (b[0] - a[0]) / l1], n2 = [-(c[1] - b[1]) / l2, (c[0] - b[0]) / l2];
    const k = 1 + n1[0] * n2[0] + n1[1] * n2[1];
    if (!(k > 1e-6)) throw new Error('Eğim açısı: profilde çok sivri bir köşe var');
    out[i] = [b[0] + (dl * (n1[0] + n2[0])) / k, b[1] + (dl * (n1[1] + n2[1])) / k];
  }
  return out;
}

function ringsCross(rings) {
  const segs = [];
  rings.forEach((r, ri) => r.forEach((p, i) => segs.push({ ri, i, n: r.length, a: p, b: r[(i + 1) % r.length] })));
  const o = (a, b, c) => (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0]);
  for (let s = 0; s < segs.length; s++) {
    for (let t = s + 1; t < segs.length; t++) {
      const A = segs[s], B = segs[t];
      if (A.ri === B.ri) { const d = Math.abs(A.i - B.i); if (d <= 1 || d === A.n - 1) continue; }
      const d1 = o(B.a, B.b, A.a), d2 = o(B.a, B.b, A.b), d3 = o(A.a, A.b, B.a), d4 = o(A.a, A.b, B.b);
      if (((d1 > 0 && d2 < 0) || (d1 < 0 && d2 > 0)) && ((d3 > 0 && d4 < 0) || (d3 < 0 && d4 > 0))) return true;
    }
  }
  return false;
}

function extrudeLevels(p) {
  const d = Number(p.d);
  if (!(isFinite(d) && d !== 0)) throw new Error('Çekme mesafesi sıfır olamaz');
  const D = Math.abs(d);
  let z0, z1;
  if (p.dir === 'reverse') { z0 = -D; z1 = 0; }
  else if (p.dir === 'sym') { z0 = -D / 2; z1 = D / 2; }
  else if (p.dir === 'two') { z0 = -(Number(p.d2) || 0); z1 = D; }
  else { z0 = 0; z1 = D; }
  if (d < 0 && p.dir !== 'sym' && p.dir !== 'two') [z0, z1] = [-z1, -z0];
  if (!(z1 > z0)) throw new Error('Çekme aralığı boş (iki mesafenin toplamı pozitif olmalı)');
  return [z0, z1];
}

function extrude(model, n) {
  const p = n.params || {};
  const sk = getSketch(model, p.sketch);
  const notes = [];
  const regs = regionsOf(sk, p.regionSel, notes);
  const F = planeFrame(sk.params.plane);
  const [z0, z1] = extrudeLevels(p);
  const draft = Number(p.draft) || 0;
  if (Math.abs(draft) >= 89) throw new Error('Eğim açısı ±89°\'den küçük olmalı');
  const tn = Math.tan(draft * RAD);
  const levels = tn && z0 < 0 && z1 > 0 ? [z0, 0, z1] : [z0, z1];
  const out = [];
  let size = 0;
  for (const R of regs) for (const q of R.rings[0].pts) size = Math.max(size, Math.abs(q[0]), Math.abs(q[1]));
  const tol = 1e-9 * Math.max(size, z1 - z0, 1e-9);
  for (const R of regs) {
    const lev2 = levels.map((z) => {
      const dl = Math.abs(z) * tn;
      if (!dl) return R.rings.map((r) => r.pts);
      const rr = R.rings.map((r) => offsetRing(r.pts, dl));
      rr.forEach((r, i) => {
        if ((loopArea(r) > 0) !== (i === 0)) throw new Error('Eğim açısı bu profil için çok büyük (kesit kayboluyor)');
        const o = R.rings[i].pts;
        for (let k = 0; k < r.length; k++) {
          const a = o[k], b = o[(k + 1) % o.length], c = r[k], d = r[(k + 1) % r.length];
          if ((b[0] - a[0]) * (d[0] - c[0]) + (b[1] - a[1]) * (d[1] - c[1]) <= 0) throw new Error('Eğim açısı bu profil için çok büyük (kenar kayboluyor)');
        }
      });
      if (ringsCross(rr)) throw new Error('Eğim açısı bu profil için çok büyük (kesit kendini kesiyor)');
      return rr;
    });
    const lev3 = lev2.map((rr, li) => rr.map((r) => r.map((q) => toWorld(F, q[0], q[1], levels[li]))));
    for (let li = 0; li + 1 < levels.length; li++) {
      R.rings.forEach((ring, k) => {
        const A = lev3[li][k], B = lev3[li + 1][k], m = A.length;
        for (let i = 0; i < m; i++) {
          const j = (i + 1) % m;
          quad(out, A[i], A[j], B[j], B[i], ring.keys[i], tol);
        }
      });
    }
    cap(out, lev2[0], lev3[0], v3.mul(F.N, -1), 'bottom');
    cap(out, lev2[levels.length - 1], lev3[levels.length - 1], F.N, 'top');
  }
  return finish(out, notes);
}

// ---------------------------------------------------------------------------------------------------------------
// döndürme
// ---------------------------------------------------------------------------------------------------------------
function axisOf(sk, axis) {
  if (!axis || axis === 'y') return { A: [0, 0], D: [0, 1] };
  if (axis === 'x') return { A: [0, 0], D: [1, 0] };
  const e = entById(sk.params, axis);
  if (!e || e.type !== 'line') throw new Error('Döndürme ekseni bulunamadı (taslakta bir çizgi seçin)');
  const L = Math.hypot(e.b[0] - e.a[0], e.b[1] - e.a[1]);
  if (!(L > 0)) throw new Error('Eksen çizgisinin uzunluğu sıfır');
  return { A: e.a, D: [(e.b[0] - e.a[0]) / L, (e.b[1] - e.a[1]) / L] };
}

function revolve(model, n) {
  const p = n.params || {};
  const sk = getSketch(model, p.sketch);
  const notes = [];
  const regs = regionsOf(sk, p.regionSel, notes);
  const F = planeFrame(sk.params.plane);
  const { A, D } = axisOf(sk, p.axis);
  let size = 0, rmin = Infinity, rmax = -Infinity;
  for (const R of regs) for (const r of R.rings) for (const q of r.pts) {
    const rr = D[0] * (q[1] - A[1]) - D[1] * (q[0] - A[0]);
    rmin = Math.min(rmin, rr); rmax = Math.max(rmax, rr);
    size = Math.max(size, Math.hypot(q[0] - A[0], q[1] - A[1]));
  }
  const rtol = 1e-9 * Math.max(size, 1e-12);
  if (rmin < -rtol && rmax > rtol) throw new Error('Profil döndürme ekseninin iki yanına taşıyor');
  if (Math.max(Math.abs(rmin), Math.abs(rmax)) <= rtol) throw new Error('Profil döndürme ekseni üzerinde');
  const sg = rmax > rtol ? 1 : -1;
  const Aw = toWorld(F, A[0], A[1]);
  const Dw = v3.add(v3.mul(F.U, D[0]), v3.mul(F.V, D[1]));
  const R0 = v3.mul(v3.add(v3.mul(F.U, -D[1]), v3.mul(F.V, D[0])), sg);
  const R1 = v3.cross(Dw, R0);
  const ang0 = Number(p.angle);
  const full = !(ang0 > 0 && ang0 < 360);
  const ang = full ? 360 : ang0;
  const N = Math.max(3, Math.round(Number(p.n) || 48));
  const nseg = full ? N : Math.max(1, Math.ceil((N * ang) / 360 - 1e-9));
  const cs = [], sn = [];
  for (let i = 0; i <= nseg; i++) {
    const t = full && i === nseg ? 0 : (ang * i) / nseg;
    cs.push(Math.cos(t * RAD)); sn.push(Math.sin(t * RAD));
  }
  const out = [];
  const tol = 1e-9 * Math.max(size, 1e-9);
  for (const Rg of regs) {
    // (s, r) koordinatları: s eksen boyunca, r eksene uzaklık (≥ 0)
    const sr = Rg.rings.map((ring) => ring.pts.map((q) => {
      const dx = q[0] - A[0], dy = q[1] - A[1];
      const r = sg * (D[0] * dy - D[1] * dx);
      return [dx * D[0] + dy * D[1], r <= rtol ? 0 : r];
    }));
    // (s, r) düzleminde dış halka saat yönü tersi, delikler saat yönü olsun
    const rings = Rg.rings.map((ring, k) => {
      const ccw = loopArea(sr[k]) > 0;
      if (ccw === (k === 0)) return { sr: sr[k], keys: ring.keys };
      const m = ring.keys.length;
      return { sr: sr[k].slice().reverse(), keys: ring.keys.map((_, i) => ring.keys[(((m - 2 - i) % m) + m) % m]) };
    });
    const Q = rings.map((rg) => rg.sr.map(([s, r]) => {
      const base = v3.add(Aw, v3.mul(Dw, s));
      if (r === 0) { const one = base; return Array.from({ length: nseg + 1 }, () => one); }
      const arr = [];
      for (let i = 0; i <= nseg; i++) {
        if (full && i === nseg) { arr.push(arr[0]); break; }
        arr.push(v3.add(base, v3.add(v3.mul(R0, r * cs[i]), v3.mul(R1, r * sn[i]))));
      }
      return arr;
    }));
    rings.forEach((rg, k) => {
      const m = rg.sr.length;
      for (let e = 0; e < m; e++) {
        const a = e, b = (e + 1) % m;
        if (rg.sr[a][1] === 0 && rg.sr[b][1] === 0) continue;
        for (let i = 0; i < nseg; i++) {
          const v = [Q[k][a][i], Q[k][b][i], Q[k][b][i + 1], Q[k][a][i + 1]];
          const vv = v.filter((x, s) => x !== v[(s + 1) % 4]);
          if (vv.length >= 3) push(out, vv, rg.keys[e]);
        }
      }
    });
    if (!full) {
      const r2 = rings.map((rg) => rg.sr);
      const want0 = v3.mul(R1, -1);
      const want1 = v3.add(v3.mul(R0, -Math.sin(ang * RAD)), v3.mul(R1, Math.cos(ang * RAD)));
      cap(out, r2, Q.map((ring) => ring.map((arr) => arr[0])), want0, 'start');
      cap(out, r2, Q.map((ring) => ring.map((arr) => arr[nseg])), want1, 'end');
    }
  }
  void tol;
  return finish(out, notes);
}

// ---------------------------------------------------------------------------------------------------------------
// süpürme
// ---------------------------------------------------------------------------------------------------------------
function sweep(model, n) {
  const p = n.params || {};
  if (!p.profile || !p.path) throw new Error('Süpürme için profil ve yol taslağı seçin');
  if (p.profile === p.path) throw new Error('Profil ve yol farklı taslaklar olmalı');
  const prof = getSketch(model, p.profile), path = getSketch(model, p.path);
  const notes = [];
  const regs = regionsOf(prof, p.regionSel, notes);
  const ch = pathChain(path.params);
  const Fp = planeFrame(path.params.plane);
  let P = ch.pts.map((q) => toWorld(Fp, q[0], q[1]));
  let size = 0;
  for (const q of P) size = Math.max(size, v3.len(v3.sub(q, P[0])));
  const ptol = 1e-9 * Math.max(size, 1e-9);
  P = P.filter((q, i) => i === 0 || v3.len(v3.sub(q, P[i - 1])) > ptol);
  if (ch.closed && P.length > 1 && v3.len(v3.sub(P[0], P[P.length - 1])) <= ptol) P.pop();
  const closed = ch.closed;
  const m = P.length;
  if (m < 2) throw new Error('Yol çok kısa');
  const segs = closed ? m : m - 1;
  const T = [];
  for (let k = 0; k < segs; k++) T.push(v3.unit(v3.sub(P[(k + 1) % m], P[k])));
  // ilk çerçeve: profil düzleminin x ekseni, yol teğetine dik düzleme izdüşürülür
  const align = !!p.align;
  const Fr = planeFrame(prof.params.plane);
  let R = v3.sub(Fr.U, v3.mul(T[0], v3.dot(Fr.U, T[0])));
  if (v3.len(R) < 1e-6) R = v3.sub(Fr.V, v3.mul(T[0], v3.dot(Fr.V, T[0])));
  R = v3.unit(R);
  if (!align && Math.abs(v3.dot(Fr.N, T[0])) < 0.98) notes.push('Profil düzlemi yolun başlangıcına dik değil: profil, yola dik düzleme izdüşürüldü');
  const Rs = [R], Ss = [v3.cross(T[0], R)];
  // align: profilin 2B sınır kutusu merkezi yolun başlangıcına (P[0]) taşınır ve profil yola tam dik yerleşir
  let pc = [0, 0];
  if (align) {
    let mnX = Infinity, mnY = Infinity, mxX = -Infinity, mxY = -Infinity;
    for (const Rg of regs) for (const q of Rg.rings[0].pts) {
      mnX = Math.min(mnX, q[0]); mnY = Math.min(mnY, q[1]);
      mxX = Math.max(mxX, q[0]); mxY = Math.max(mxY, q[1]);
    }
    if (isFinite(mnX)) pc = [(mnX + mxX) / 2, (mnY + mxY) / 2];
  }
  const transport = (Rv, Sv, ta, tb) => {
    const ax = v3.cross(ta, tb), s = v3.len(ax), c = v3.dot(ta, tb);
    if (c < -0.999) throw new Error('Yol kendi üzerine geri dönüyor (180° köşe)');
    if (s < 1e-15) return [Rv, Sv];
    const k = v3.mul(ax, 1 / s);
    return [rot(Rv, k, c, s), rot(Sv, k, c, s)];
  };
  for (let k = 1; k < segs; k++) {
    const [r, s] = transport(Rs[k - 1], Ss[k - 1], T[k - 1], T[k]);
    Rs.push(r); Ss.push(s);
  }
  let twisted = false;
  if (closed) {
    const [rEnd] = transport(Rs[segs - 1], Ss[segs - 1], T[segs - 1], T[0]);
    const phi = Math.atan2(v3.dot(v3.cross(Rs[0], rEnd), T[0]), v3.dot(Rs[0], rEnd));
    if (Math.abs(phi) > 1e-9) {
      twisted = true;
      let Ltot = 0;
      const cum = [0];
      for (let k = 0; k < segs; k++) { Ltot += v3.len(v3.sub(P[(k + 1) % m], P[k])); cum.push(Ltot); }
      for (let k = 1; k < segs; k++) {
        const a = -phi * (cum[k] / Ltot);
        Rs[k] = rot(Rs[k], T[k], Math.cos(a), Math.sin(a));
        Ss[k] = rot(Ss[k], T[k], Math.cos(a), Math.sin(a));
      }
    }
  }
  const out = [];
  const tol = 1e-9 * Math.max(size, 1e-9);
  for (const Rg of regs) {
    // profil noktaları → başlangıç çerçevesinde (b, c)
    const bc = Rg.rings.map((ring) => ring.pts.map((q) => {
      if (align) return [q[0] - pc[0], q[1] - pc[1]];
      const X = v3.sub(toWorld(Fr, q[0], q[1]), P[0]);
      return [v3.dot(X, Rs[0]), v3.dot(X, Ss[0])];
    }));
    const rings = Rg.rings.map((ring, k) => {
      if ((loopArea(bc[k]) > 0) === (k === 0)) return { bc: bc[k], keys: ring.keys };
      const mm = ring.keys.length;
      return { bc: bc[k].slice().reverse(), keys: ring.keys.map((_, i) => ring.keys[(((mm - 2 - i) % mm) + mm) % mm]) };
    });
    // istasyon kesitleri (iç köşelerde gönye düzlemi)
    const nst = closed ? m : m;
    const secs = [];
    for (let st = 0; st < nst; st++) {
      let inc, outg;
      if (closed) { inc = (st - 1 + segs) % segs; outg = st % segs; } else { inc = Math.max(0, st - 1); outg = Math.min(segs - 1, st); }
      const Rv = Rs[closed ? inc : st === 0 ? 0 : inc], Sv = Ss[closed ? inc : st === 0 ? 0 : inc], ti = T[closed ? inc : st === 0 ? 0 : inc];
      const miter = (closed || (st > 0 && st < m - 1));
      const B = miter ? v3.unit(v3.add(T[inc], T[outg])) : null;
      secs.push(rings.map((rg) => rg.bc.map(([b, c]) => {
        const w = v3.add(v3.mul(Rv, b), v3.mul(Sv, c));
        if (!miter) return v3.add(P[st], w);
        const s = -v3.dot(w, B) / v3.dot(ti, B);
        return v3.add(P[st], v3.add(w, v3.mul(ti, s)));
      })));
    }
    for (let k = 0; k < segs; k++) {
      const s0 = secs[k], s1 = secs[(k + 1) % nst];
      rings.forEach((rg, ri) => {
        const a = s0[ri], b = s1[ri], mm = a.length;
        for (let i = 0; i < mm; i++) {
          const j = (i + 1) % mm;
          if (twisted) { push(out, [a[i], a[j], b[j]], rg.keys[i]); push(out, [a[i], b[j], b[i]], rg.keys[i]); } else quad(out, a[i], a[j], b[j], b[i], rg.keys[i], tol * 10);
        }
      });
    }
    if (!closed) {
      const r2 = rings.map((rg) => rg.bc);
      cap(out, r2, secs[0], v3.mul(T[0], -1), 'start');
      cap(out, r2, secs[m - 1], T[segs - 1], 'end');
    }
  }
  return finish(out, notes);
}

// ---------------------------------------------------------------------------------------------------------------
// loft (dolu ya da eşleşen delikli kesitler; isteğe bağlı Catmull–Rom yumuşak geçiş)
// ---------------------------------------------------------------------------------------------------------------
function ringCentroid2(pts) {
  let A = 0, cx = 0, cy = 0;
  for (let i = 0; i < pts.length; i++) {
    const a = pts[i], b = pts[(i + 1) % pts.length], c = a[0] * b[1] - b[0] * a[1];
    A += c; cx += (a[0] + b[0]) * c; cy += (a[1] + b[1]) * c;
  }
  return Math.abs(A) > 1e-30 ? [cx / (3 * A), cy / (3 * A)] : pts[0].slice();
}

/** Merkezcil Catmull–Rom eğrisi (3B noktalar, her aralık sub parçaya bölünür) */
function smoothStations(rings3, sub = 4) {
  const K = rings3.length, M = rings3[0].length;
  const out = [];
  const cr = (p0, p1, p2, p3, u) => {
    const u2 = u * u, u3 = u2 * u;
    return [0, 1, 2].map((c) => 0.5 * (
      2 * p1[c] + (-p0[c] + p2[c]) * u + (2 * p0[c] - 5 * p1[c] + 4 * p2[c] - p3[c]) * u2
      + (-p0[c] + 3 * p1[c] - 3 * p2[c] + p3[c]) * u3
    ));
  };
  for (let i = 0; i + 1 < K; i++) {
    out.push(rings3[i]);
    const i0 = Math.max(0, i - 1), i3 = Math.min(K - 1, i + 2);
    for (let s = 1; s < sub; s++) {
      const u = s / sub;
      const st = new Array(M);
      for (let k = 0; k < M; k++) st[k] = cr(rings3[i0][k], rings3[i][k], rings3[i + 1][k], rings3[i3][k], u);
      out.push(st);
    }
  }
  out.push(rings3[K - 1]);
  return out;
}

/** Aynı halka katmanını (dış ya da k. delik) bütün kesitlerde ortak yay uzunluğunda yeniden örnekle */
function buildLoftLayer(secs, ringIdx, wantCCW) {
  const K = secs.length;
  const layer = secs.map((s) => {
    let pts = s.rings[ringIdx].pts.slice();
    let keys = s.rings[ringIdx].keys.slice();
    // yön: kesitin normali loft yönüne göre (dış CCW, delik CW)
    const flip = (v3.dot(s.F.N, s.dir) < 0) !== !wantCCW;
    if ((loopArea(pts) > 0) !== !flip) {
      const m = pts.length;
      keys = pts.map((_, j) => keys[(((m - 2 - j) % m) + m) % m]);
      pts = pts.slice().reverse();
    }
    const c2 = ringCentroid2(pts);
    return { F: s.F, pts, keys, c3: toWorld(s.F, c2[0], c2[1]) };
  });
  const relDir = (s, q) => v3.unit(v3.sub(toWorld(s.F, q[0], q[1]), s.c3));
  for (let i = 1; i < K; i++) {
    const prev = layer[i - 1], s = layer[i];
    const ref = relDir(prev, prev.pts[0]);
    let best = 0, bd = -Infinity;
    s.pts.forEach((q, j) => { const d = v3.dot(relDir(s, q), ref); if (d > bd) { bd = d; best = j; } });
    if (best) { s.pts = s.pts.slice(best).concat(s.pts.slice(0, best)); s.keys = s.keys.slice(best).concat(s.keys.slice(0, best)); }
  }
  for (const s of layer) {
    const m = s.pts.length;
    const L = [0];
    for (let j = 0; j < m; j++) L.push(L[j] + Math.hypot(s.pts[(j + 1) % m][0] - s.pts[j][0], s.pts[(j + 1) % m][1] - s.pts[j][1]));
    s.t = L.map((x) => x / L[m]);
  }
  let all = [];
  for (const s of layer) for (let j = 0; j < s.pts.length; j++) all.push(s.t[j]);
  all.sort((a, b) => a - b);
  all = all.filter((x, i) => i === 0 || x - all[i - 1] > 1e-9);
  const keys0 = [];
  const rings2 = layer.map((s, si) => {
    const out = [];
    let j = 0;
    for (const t of all) {
      while (j < s.pts.length - 1 && s.t[j + 1] <= t + 1e-12) j++;
      const a = s.pts[j], b = s.pts[(j + 1) % s.pts.length];
      const span = s.t[j + 1] - s.t[j];
      const u = span > 0 ? Math.min(1, Math.max(0, (t - s.t[j]) / span)) : 0;
      out.push(Math.abs(t - s.t[j]) <= 1e-12 ? a : [a[0] + (b[0] - a[0]) * u, a[1] + (b[1] - a[1]) * u]);
      if (si === 0) keys0.push(s.keys[j]);
    }
    return out;
  });
  const rings3 = rings2.map((r, i) => r.map((q) => toWorld(layer[i].F, q[0], q[1])));
  return { rings2, rings3, keys0 };
}

function loft(model, n) {
  const p = n.params || {};
  const ids = (p.sections || []).filter(Boolean);
  if (ids.length < 2) throw new Error('Loft için en az iki kesit taslağı seçin');
  if (new Set(ids).size !== ids.length) throw new Error('Aynı taslak loft\'ta iki kez kullanılamaz');
  const notes = [];
  const secs = ids.map((id) => {
    const sk = getSketch(model, id);
    const regs = regionsOf(sk, null, notes);
    if (regs.length !== 1) throw new Error(`"${sk.name}": loft kesitinde tek bir kapalı bölge olmalı`);
    const F = planeFrame(sk.params.plane);
    const c2 = ringCentroid2(regs[0].rings[0].pts);
    return { sk, F, rings: regs[0].rings, c2, c3: toWorld(F, c2[0], c2[1]) };
  });
  const nRings = secs[0].rings.length;
  for (const s of secs) {
    if (s.rings.length !== nRings) {
      throw new Error(`"${s.sk.name}": bütün loft kesitlerinde aynı sayıda delik olmalı (${nRings - 1} delik bekleniyor, ${s.rings.length - 1} var)`);
    }
  }
  const K = secs.length;
  secs.forEach((s, i) => {
    const d = i < K - 1 ? v3.sub(secs[i + 1].c3, s.c3) : v3.sub(s.c3, secs[i - 1].c3);
    if (v3.len(d) < 1e-12) throw new Error('Loft kesitleri aynı yerde');
    s.dir = v3.unit(d);
  });
  // çok delikli kesitlerde delikleri önceki kesitin delik merkezlerine en yakın sırada eşle
  if (nRings > 2) {
    for (let i = 1; i < K; i++) {
      const prevC = secs[i - 1].rings.slice(1).map((r) => toWorld(secs[i - 1].F, ...ringCentroid2(r.pts)));
      const avail = secs[i].rings.slice(1).map((r) => ({ r, c3: toWorld(secs[i].F, ...ringCentroid2(r.pts)) }));
      const ordered = [secs[i].rings[0]];
      for (const pc of prevC) {
        let bi = 0, bd = Infinity;
        avail.forEach((a, idx) => { const dd = v3.len(v3.sub(a.c3, pc)); if (dd < bd) { bd = dd; bi = idx; } });
        ordered.push(avail.splice(bi, 1)[0].r);
      }
      secs[i].rings = ordered;
    }
  }
  const layers = [];
  for (let ri = 0; ri < nRings; ri++) layers.push(buildLoftLayer(secs, ri, ri === 0));
  const useSmooth = !!p.smooth && K >= 3;
  const stations = layers.map((L) => (useSmooth ? smoothStations(L.rings3, 4) : L.rings3));
  let size = 0;
  for (const st of stations[0]) for (const q of st) size = Math.max(size, v3.len(v3.sub(q, stations[0][0][0])));
  const tol = 1e-9 * Math.max(size, 1e-9);
  const out = [];
  layers.forEach((L, ri) => {
    const st = stations[ri];
    const M = st[0].length;
    for (let i = 0; i + 1 < st.length; i++) {
      const A = st[i], B = st[i + 1];
      for (let k = 0; k < M; k++) {
        const k2 = (k + 1) % M;
        quad(out, A[k], A[k2], B[k2], B[k], L.keys0[k], tol);
      }
    }
  });
  // kapaklar: başlangıç ve bitiş kesitleri (dış halka + varsa delikler)
  const capFor = (si, want, tag) => {
    const r2 = layers.map((L) => L.rings2[si]);
    const r3 = layers.map((L) => L.rings3[si]);
    // triangulateRings: dış halka CCW, delikler CW olmalı
    const norm2 = [], norm3 = [];
    r2.forEach((pts, ri) => {
      const wantPos = ri === 0;
      if ((loopArea(pts) > 0) === wantPos) { norm2.push(pts); norm3.push(r3[ri]); }
      else { norm2.push(pts.slice().reverse()); norm3.push(r3[ri].slice().reverse()); }
    });
    cap(out, norm2, norm3, want, tag);
  };
  capFor(0, v3.mul(secs[0].dir, -1), 'start');
  capFor(K - 1, secs[K - 1].dir, 'end');
  return finish(out, notes);
}

/** Özelliğin yerel çokgenleri (etiket = yüz anahtarı) ve notu */
export function buildFeature(model, n) {
  if (n.kind === 'sk_extrude') return extrude(model, n);
  if (n.kind === 'sk_revolve') return revolve(model, n);
  if (n.kind === 'sweep') return sweep(model, n);
  if (n.kind === 'loft') return loft(model, n);
  throw new Error(`bilinmeyen özellik ${n.kind}`);
}

/** Özelliğin yüz anahtarları (özellikler paneli / adlandırma için) */
export function featureFaceKeys(model, n) {
  try {
    const p = n.params || {};
    const keysOf = (sk, sel) => {
      const an = analyze(sk.params);
      let rs = an.regions.filter((r) => !r.bad);
      if (Array.isArray(sel) && sel.length) rs = rs.filter((r) => sel.includes(r.id));
      const out = [];
      for (const r of rs) for (const li of [r.outer, ...r.holes]) for (const id of an.loops[li].ents) if (!out.includes(id)) out.push(id);
      return out;
    };
    if (n.kind === 'sk_extrude') return [...keysOf(getSketch(model, p.sketch), p.regionSel), 'bottom', 'top'];
    if (n.kind === 'sk_revolve') {
      const a = Number(p.angle);
      return [...keysOf(getSketch(model, p.sketch), p.regionSel), ...(a > 0 && a < 360 ? ['start', 'end'] : [])];
    }
    if (n.kind === 'sweep') {
      let open = true;
      try { open = !pathChain(getSketch(model, p.path).params).closed; } catch { /* yol hatalı */ }
      return [...keysOf(getSketch(model, p.profile), p.regionSel), ...(open ? ['start', 'end'] : [])];
    }
    if (n.kind === 'loft') return [...keysOf(getSketch(model, (p.sections || [])[0]), null), 'start', 'end'];
  } catch { /* taslak yok */ }
  return [];
}
