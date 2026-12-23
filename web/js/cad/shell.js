// myFoam CAD: katılarda kabuk / et kalınlığı (shell — içe oyma ya da dışa sarma, isteğe bağlı açık yüzlerle).
// DOM'dan bağımsızdır (node ile test edilir).
//
// Çalışma biçimi: kapalı katının her yüzü normali boyunca ±t ötelenir; köşelerde komşu yüz düzlemlerinin kesişimi
// (1–3 farklı düzlemde tam çözüm, 4+ düzlemde en küçük kareler) bulunur ve sivri kamalarda taşma sınırlanır.
// Açık seçilen yüzler kesici gövdede dışarı uzatılarak çıkarma işleminin o yüzleri temizce delmesi sağlanır.
// İçe (inward): katı − iç_boşluk; dışa (outward): dış_kabuk − uzatılmış_katı (boru/kanal cidarı, CHT için ideal).
import { polygon, subtract, toMesh } from './kernel.js';

const sub = (a, b) => [a[0] - b[0], a[1] - b[1], a[2] - b[2]];
const add = (a, b) => [a[0] + b[0], a[1] + b[1], a[2] + b[2]];
const mul = (a, s) => [a[0] * s, a[1] * s, a[2] * s];
const dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
const cross = (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
const len = (a) => Math.hypot(a[0], a[1], a[2]);
const unit = (a) => { const l = len(a); return l > 0 ? [a[0] / l, a[1] / l, a[2] / l] : [0, 0, 0]; };

const MAX_MITER = 4.0;      // çok sivri kamalarda köşe taşma sınırı (× en büyük yüz ötelemesi)

/** 3×3 doğrusal sistem: R[i] · x = b[i] (Cramer); tekilse null */
function solve3(R, b) {
  const det = dot(R[0], cross(R[1], R[2]));
  if (!(Math.abs(det) > 1e-7)) return null;
  const c0 = cross(R[1], R[2]), c1 = cross(R[2], R[0]), c2 = cross(R[0], R[1]);
  return mul(add(mul(c0, b[0]), add(mul(c1, b[1]), mul(c2, b[2]))), 1 / det);
}

/** 3×3 simetrik pozitif tanımlı sistem (A x = b) çözümü (Cholesky / Gauss) */
function solveSym3(A, b) {
  const M = [
    [A[0], A[1], A[2], b[0]],
    [A[1], A[3], A[4], b[1]],
    [A[2], A[4], A[5], b[2]],
  ];
  for (let c = 0; c < 3; c++) {
    let piv = c;
    for (let r = c + 1; r < 3; r++) if (Math.abs(M[r][c]) > Math.abs(M[piv][c])) piv = r;
    if (Math.abs(M[piv][c]) < 1e-14) return null;
    if (piv !== c) [M[c], M[piv]] = [M[piv], M[c]];
    const d = M[c][c];
    for (let r = c + 1; r < 3; r++) {
      const f = M[r][c] / d;
      for (let k = c; k < 4; k++) M[r][k] -= f * M[c][k];
    }
  }
  const x = [0, 0, 0];
  for (let r = 2; r >= 0; r--) {
    let s = M[r][3];
    for (let k = r + 1; k < 3; k++) s -= M[r][k] * x[k];
    x[r] = s / M[r][r];
  }
  return x;
}

/**
 * Bir köşede buluşan tekil yüz düzlemlerinden (n_r · Δp = d_r) köşe ötelemesini hesapla.
 * 1–3 düzlemde tam kesişim, daha fazlasında ya da tekil durumda sönümlü en küçük kareler.
 */
function vertexDisplacement(planes) {
  if (!planes.length) return [0, 0, 0];
  let maxD = 0;
  for (const p of planes) maxD = Math.max(maxD, Math.abs(p.d));
  if (!(maxD > 0)) return [0, 0, 0];
  let dp = null;
  if (planes.length === 1) {
    dp = mul(planes[0].n, planes[0].d);
  } else if (planes.length === 2) {
    const [p0, p1] = planes;
    const c = dot(p0.n, p1.n);
    const den = 1 - c * c;
    if (den > 1e-8) {
      const a = (p0.d - c * p1.d) / den;
      const b = (p1.d - c * p0.d) / den;
      dp = add(mul(p0.n, a), mul(p1.n, b));
    }
  } else if (planes.length === 3) {
    dp = solve3([planes[0].n, planes[1].n, planes[2].n], [planes[0].d, planes[1].d, planes[2].d]);
  }
  if (!dp || len(dp) > MAX_MITER * maxD) {
    // normal denklemler: (Σ n_r n_rᵀ + λ I) dp = Σ d_r n_r (λ: tekilliğe ve sivri köşelere karşı)
    const A = [0, 0, 0, 0, 0, 0];
    const b = [0, 0, 0];
    for (const { n, d } of planes) {
      A[0] += n[0] * n[0]; A[1] += n[0] * n[1]; A[2] += n[0] * n[2];
      A[3] += n[1] * n[1]; A[4] += n[1] * n[2]; A[5] += n[2] * n[2];
      b[0] += d * n[0]; b[1] += d * n[1]; b[2] += d * n[2];
    }
    const tr = A[0] + A[3] + A[5];
    for (const lam of [1e-7 * tr, 1e-4 * tr, 0.05 * tr, 0.5 * tr]) {
      const cand = solveSym3([A[0] + lam, A[1], A[2], A[3] + lam, A[4], A[5] + lam], b);
      if (cand && len(cand) <= MAX_MITER * maxD) { dp = cand; break; }
    }
    if (!dp) {
      // son çare: ortalama normal boyunca öteleme
      let avg = [0, 0, 0];
      for (const { n, d } of planes) avg = add(avg, mul(n, d));
      dp = mul(avg, 1 / planes.length);
    }
  }
  const l = len(dp);
  if (l > MAX_MITER * maxD) dp = mul(dp, (MAX_MITER * maxD) / l);
  return dp;
}

/** Kaynaklı ağın yüzlerini dispOf(tag) kadar normali boyunca öteleyerek yeni kapalı çokgen kümesi kurar. */
function offsetMesh(me, dispOf, tagOf) {
  const P = me.positions, T = me.tris, nT = T.length / 3;
  const size = Math.max(...me.bounds[1].map((x, i) => x - me.bounds[0][i]), 1e-12);
  const pt = (i) => [P[3 * i], P[3 * i + 1], P[3 * i + 2]];
  const vPlanes = Array.from({ length: me.nPoints }, () => []);
  const tNorm = new Array(nT);
  const dTol = 1e-9 * size;
  for (let t = 0; t < nT; t++) {
    const a = T[3 * t], b = T[3 * t + 1], c = T[3 * t + 2];
    const pa = pt(a), pb = pt(b), pc = pt(c);
    const n = unit(cross(sub(pb, pa), sub(pc, pa)));
    tNorm[t] = n;
    if (len(n) < 0.5) continue;
    const d = dispOf(me.regions[me.tags[t]]);
    for (const v of [a, b, c]) {
      const list = vPlanes[v];
      // aynı düzlemde ve aynı ötelemedeki üçgenleri bir kez say (düz yüz üçgen sayısıyla ağırlık kazanmasın)
      let dup = false;
      for (const q of list) {
        if (dot(q.n, n) > 1 - 1e-6 && Math.abs(q.d - d) <= dTol) { dup = true; break; }
      }
      if (!dup) list.push({ n, d });
    }
  }
  const Q = new Array(me.nPoints);
  for (let v = 0; v < me.nPoints; v++) Q[v] = add(pt(v), vertexDisplacement(vPlanes[v]));

  // ters dönen yüz / kenar denetimi: kalınlık ince bir yerden büyükse öteleme kendini keser
  let flipped = 0;
  const polys = [];
  for (let t = 0; t < nT; t++) {
    const a = T[3 * t], b = T[3 * t + 1], c = T[3 * t + 2];
    const pa = pt(a), pb = pt(b), pc = pt(c);
    const qa = Q[a], qb = Q[b], qc = Q[c];
    const nn = cross(sub(qb, qa), sub(qc, qa));
    const nl = len(nn);
    if (!(nl > 1e-14 * size * size) || dot(nn, tNorm[t]) <= 0) { flipped++; continue; }
    // kenar yönü ters döndüyse ince duvar / kanal kendi içinden geçmiştir
    for (const [u, w, qu, qw] of [[pa, pb, qa, qb], [pb, pc, qb, qc], [pc, pa, qc, qa]]) {
      if (dot(sub(qw, qu), sub(w, u)) <= 0) flipped++;
    }
    const origTag = me.regions[me.tags[t]];
    const pg = polygon([qa, qb, qc], tagOf ? tagOf(origTag) : origTag);
    if (pg) polys.push(pg);
  }
  return { polys, flipped };
}

const isClosed = (polys) => { const m = toMesh(polys); return m.nTriangles > 0 && m.nOpen === 0 && m.nNonManifold === 0 && m.volume > 0; };

/**
 * Katıya kabuk / et kalınlığı uygula.
 *   t         : duvar kalınlığı (> 0)
 *   dir       : 'inward' (içe oy, dış ölçüler korunur) | 'outward' (dışa sar, iç hacim korunur)
 *   openFaces : açık bırakılacak kaynak yüz etiketleri (ör. ['n1|inlet', 'n1|outlet'])
 *   wallTag   : yeni oluşturulan iç/dış kabuk duvarının yüz etiketi
 * Dönüş: { polys, note } — kalınlık fazla büyükse ya da sonuç kapalı değilse gövde korunur ve not döner.
 */
export function applyShell(polys, { t, dir = 'inward', openFaces = [], wallTag = 'shell|wall' } = {}) {
  if (!polys || !polys.length) return { polys: [], note: null };
  const th = Number(t);
  if (!(th > 0) || !isFinite(th)) return { polys, note: 'Et kalınlığı sıfırdan büyük olmalı' };
  const me = toMesh(polys);
  if (!me.nTriangles || me.nOpen || me.nNonManifold) {
    return { polys, note: 'Kabuk işlemi için kapalı bir gövde gerekir: gövde olduğu gibi kaldı' };
  }
  const size = Math.max(...me.bounds[1].map((x, i) => x - me.bounds[0][i]), 1e-12);
  const openSet = new Set(openFaces || []);
  const present = new Set(me.regions);
  const missing = [...openSet].filter((k) => !present.has(k));
  const validOpen = new Set([...openSet].filter((k) => present.has(k)));
  if (validOpen.size === present.size) {
    return { polys, note: 'Bütün yüzler açık seçildi: kabuk duvarı kalmaz' };
  }
  const ext = Math.max(0.25 * th, 1e-4 * size);
  let out;
  if (dir === 'outward') {
    const outer = offsetMesh(me, (tag) => (validOpen.has(tag) ? 0 : th), (tag) => (validOpen.has(tag) ? tag : wallTag));
    if (outer.flipped || !isClosed(outer.polys)) {
      return { polys, note: 'Dışa kabuk oluşturulamadı (köşe/eğrilik için kalınlık çok büyük olabilir): kalınlığı küçültün' };
    }
    let punch = polys;
    if (validOpen.size) {
      const pu = offsetMesh(me, (tag) => (validOpen.has(tag) ? ext : 0), (tag) => tag);
      if (pu.flipped || !isClosed(pu.polys)) {
        return { polys, note: 'Açık yüzler delinemedi: farklı kalınlık deneyin' };
      }
      punch = pu.polys;
    }
    out = subtract(outer.polys, punch);
  } else {
    const inner = offsetMesh(me, (tag) => (validOpen.has(tag) ? ext : -th), () => wallTag);
    if (inner.flipped || !isClosed(inner.polys)) {
      return { polys, note: 'Et kalınlığı gövdenin en ince yerinden büyük (yüzler çakışıyor): kalınlığı küçültün' };
    }
    const im = toMesh(inner.polys);
    if (!validOpen.size && im.volume >= me.volume) {
      return { polys, note: 'Et kalınlığı bu gövde için çok büyük: kalınlığı küçültün' };
    }
    out = subtract(polys, inner.polys);
  }
  if (!isClosed(out)) {
    return { polys, note: 'Kabuk sonucu kapalı kalmadı (kalınlığı biraz değiştirmeyi deneyin): gövde olduğu gibi kaldı' };
  }
  const om = toMesh(out);
  if (dir !== 'outward' && om.volume >= me.volume * (1 - 1e-9)) {
    return { polys, note: 'Kabuk boşluk açamadı: et kalınlığını küçültün' };
  }
  const note = missing.length ? `Seçili ${missing.length} açık yüz artık gövdede bulunamadı (gövde değişmiş olabilir)` : null;
  return { polys: out, note };
}
