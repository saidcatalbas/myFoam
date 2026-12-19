// myFoam CAD: hazır CFD şekilleri — NACA kanat profili, düz boru, T-bağlantı, venturi / lüle, kanatçıklı soğutucu.
// Çokgenler yerel koordinatlardadır; etiket = yüz anahtarı. Akış +x yönündedir. DOM'dan bağımsızdır (node ile test edilir).
import { polygon, union, triangulate2d, area2, selfIntersects } from './kernel.js';

export const SHAPE_KINDS = ['naca', 'pipe', 'tee', 'venturi', 'heatsink'];

const P = (v, tag, out) => { const p = polygon(v, tag); if (p) out.push(p); };
const num = (v) => Number(v);
function positive(v, what) {
  const x = num(v);
  if (!(isFinite(x) && x > 0)) throw new Error(`${what} pozitif olmalı`);
  return x;
}
function nonNeg(v, what) {
  const x = num(v ?? 0);
  if (!(isFinite(x) && x >= 0)) throw new Error(`${what} negatif olamaz`);
  return x;
}
const segs = (n, min = 3) => Math.max(min, Math.round(num(n) || 32));

// ---------------------------------------------------------------------------
// ortak yapı taşları
// ---------------------------------------------------------------------------

/**
 * Saat yönü tersine (alanı pozitif) 2B profili w0…w1 arasında çeker. map(u, v, w) yerel → şekil koordinatı
 * (yön koruyan bir eşleme olmalı). sideTag(k, a, b): k. kenarın yüz anahtarı.
 */
function prism(pts, w0, w1, sideTag, loTag, hiTag, out, map = (u, v, w) => [u, v, w]) {
  for (const [i, j, k] of triangulate2d(pts)) {
    P([map(pts[i][0], pts[i][1], w1), map(pts[j][0], pts[j][1], w1), map(pts[k][0], pts[k][1], w1)], hiTag, out);
    P([map(pts[k][0], pts[k][1], w0), map(pts[j][0], pts[j][1], w0), map(pts[i][0], pts[i][1], w0)], loTag, out);
  }
  for (let k = 0; k < pts.length; k++) {
    const a = pts[k], b = pts[(k + 1) % pts.length];
    P([map(a[0], a[1], w0), map(b[0], b[1], w0), map(b[0], b[1], w1), map(a[0], a[1], w1)], sideTag(k, a, b), out);
  }
}

/** x ekseni etrafında n segmentli halka (faz: ilk nokta +y yönünde) */
export function ringX(x, r, n) {
  return Array.from({ length: n }, (_, i) => {
    const a = (2 * Math.PI * i) / n;
    return [x, r * Math.cos(a), r * Math.sin(a)];
  });
}

const TAGS_IO = { inlet: 'inlet', outlet: 'outlet', wall: 'wall' };

/**
 * x ekseni boyunca dönel akış hacmi: istasyonlar [[x, r], …] (x artan ya da eşit, r > 0). İlk halka 'inlet',
 * son halka 'outlet', aradaki yüzler 'wall' (aynı x'teki iki halka arası basamak yüzüdür). map: yön koruyan
 * isteğe bağlı nokta eşlemesi; tags: bu üç yüzün etiketleri.
 */
function revolveX(st, n, out, map = null, tags = TAGS_IO) {
  const R = st.map(([x, r]) => ringX(x, r, n).map((q) => (map ? map(q) : q)));
  P(R[0].slice().reverse(), tags.inlet, out);
  P(R[R.length - 1], tags.outlet, out);
  for (let k = 0; k + 1 < R.length; k++) {
    for (let i = 0; i < n; i++) {
      const j = (i + 1) % n;
      P([R[k][i], R[k][j], R[k + 1][j], R[k + 1][i]], tags.wall, out);
    }
  }
}

/** Ardışık yinelenen ve aynı doğru üzerindeki noktaları atar (kapalı çokgen) */
function cleanPoly(pts, tol) {
  let a = pts.slice();
  let changed = true;
  while (changed && a.length > 3) {
    changed = false;
    for (let i = 0; i < a.length && a.length > 3; i++) {
      const p = a[(i - 1 + a.length) % a.length], q = a[i], r = a[(i + 1) % a.length];
      const dup = Math.abs(q[0] - p[0]) <= tol && Math.abs(q[1] - p[1]) <= tol;
      const cr = (q[0] - p[0]) * (r[1] - q[1]) - (q[1] - p[1]) * (r[0] - q[0]);
      const dt = (q[0] - p[0]) * (r[0] - q[0]) + (q[1] - p[1]) * (r[1] - q[1]);
      if (dup || (Math.abs(cr) <= tol * tol && dt >= 0)) { a.splice(i, 1); changed = true; i--; }
    }
  }
  return a;
}

// ---------------------------------------------------------------------------
// NACA 4 haneli profil
// ---------------------------------------------------------------------------

/**
 * Birim veterli NACA 4 haneli profil: saat yönü tersine, burun (0,0) ve firar kenarı (1,0) tek nokta.
 * Kosinüs aralığı, kapalı firar kenarı (son katsayı −0.1036). n: yüzey başına aralık sayısı.
 */
export function nacaProfile(code, n = 60) {
  const s = String(code ?? '').trim();
  if (!/^\d{4}$/.test(s)) throw new Error('NACA kodu 4 rakam olmalı (ör. 0012, 2412)');
  const m = Number(s[0]) / 100, p = Number(s[1]) / 10, t = Number(s.slice(2)) / 100;
  if (!(t > 0)) throw new Error('NACA kalınlığı (son iki rakam) sıfır olamaz');
  if (m > 0 && !(p > 0)) throw new Error('Kamberli NACA profilinde kamber konumu (ikinci rakam) sıfır olamaz');
  const N = segs(n, 8);
  const yt = (x) => 5 * t * (0.2969 * Math.sqrt(x) - 0.1260 * x - 0.3516 * x * x + 0.2843 * x ** 3 - 0.1036 * x ** 4);
  const camber = (x) => {
    if (!(m > 0)) return [0, 0];
    if (x < p) return [(m / (p * p)) * (2 * p * x - x * x), ((2 * m) / (p * p)) * (p - x)];
    return [(m / ((1 - p) ** 2)) * (1 - 2 * p + 2 * p * x - x * x), ((2 * m) / ((1 - p) ** 2)) * (p - x)];
  };
  const side = (x, sgn) => {
    const [yc, dy] = camber(x);
    const th = Math.atan(dy), y = yt(x);
    return [x - sgn * y * Math.sin(th), yc + sgn * y * Math.cos(th)];
  };
  const xs = (i) => (1 - Math.cos((Math.PI * i) / N)) / 2;
  const pts = [[0, 0]];
  for (let i = 1; i < N; i++) pts.push(side(xs(i), -1));      // alt yüzey: burundan firar kenarına
  pts.push([1, 0]);
  for (let i = N - 1; i >= 1; i--) pts.push(side(xs(i), 1));  // üst yüzey: firar kenarından buruna
  return pts;
}

function naca(p, out) {
  const c = positive(p.c, 'Veter'), span = positive(p.span, 'Açıklık');
  const aoa = num(p.aoa) || 0;
  const pts0 = nacaProfile(p.code, p.n);
  // hücum açısı: ¼ veter noktası etrafında; pozitif açı burnu +y'ye kaldırır (z etrafında −aoa dönüş)
  const a = (-aoa * Math.PI) / 180, ca = Math.cos(a), sa = Math.sin(a);
  const pts = pts0.map(([x, y]) => {
    const X = c * x - c / 4, Y = c * y;
    return [c / 4 + X * ca - Y * sa, X * sa + Y * ca];
  });
  if (selfIntersects(pts)) throw new Error('NACA profili kendini kesiyor (kodu ya da nokta sayısını değiştirin)');
  if (!(area2(pts) > 0)) throw new Error('NACA profili boş');
  prism(pts, -span / 2, span / 2, () => 'surface', 'tips', 'tips', out);
}

// ---------------------------------------------------------------------------
// düz boru ve venturi / lüle (x ekseninde, giriş x=0)
// ---------------------------------------------------------------------------
function pipe(p, out) {
  const D = positive(p.D, 'Çap'), L = positive(p.L, 'Boy');
  revolveX([[0, D / 2], [L, D / 2]], segs(p.n), out);
}

/** T-bağlantı: x ekseninde ana boru (0…L) ∪ x = L/2'den +y yönünde dal (eksenden Lb boyunda); dal ucu 'branch' */
function tee(p, out) {
  const D = positive(p.D, 'Ana boru çapı'), L = positive(p.L, 'Ana boru boyu');
  const d = positive(p.d, 'Dal çapı'), Lb = positive(p.Lb, 'Dal boyu');
  if (d > D) throw new Error('Dal çapı ana boru çapından büyük olamaz');
  if (!(Lb > D / 2)) throw new Error('Dal boyu (ana boru ekseninden) ana borunun yarıçapından uzun olmalı');
  if (!(L > d)) throw new Error('Ana boru boyu dal çapından uzun olmalı');
  const n = segs(p.n);
  const main = [], br = [];
  revolveX([[0, D / 2], [L, D / 2]], n, main);
  // dal: x ekseninde kurulur, z etrafında +90° döndürülüp x = L/2'ye taşınır; eksendeki başlangıç kapağı ana borunun içinde kalır
  revolveX([[0, d / 2], [Lb, d / 2]], n, br, ([x, y, z]) => [L / 2 - y, x, z], { inlet: 'wall', outlet: 'branch', wall: 'wall' });
  for (const q of union(main, br)) out.push(q);
}

function venturi(p, out) {
  const D1 = positive(p.D1, 'Giriş çapı'), d = positive(p.d, 'Boğaz çapı'), D2 = positive(p.D2, 'Çıkış çapı');
  if (d > D1 || d > D2) throw new Error('Boğaz çapı giriş ve çıkış çaplarından büyük olamaz');
  const L1 = nonNeg(p.L1, 'Giriş boyu'), Lc = nonNeg(p.Lc, 'Daralma boyu'), Lt = nonNeg(p.Lt, 'Boğaz boyu');
  const Ld = nonNeg(p.Ld, 'Genişleme boyu'), L2 = nonNeg(p.L2, 'Çıkış boyu');
  if (!(L1 + Lc + Lt + Ld + L2 > 0)) throw new Error('Toplam boy sıfır olamaz');
  const raw = [[0, D1 / 2], [L1, D1 / 2], [L1 + Lc, d / 2], [L1 + Lc + Lt, d / 2], [L1 + Lc + Lt + Ld, D2 / 2], [L1 + Lc + Lt + Ld + L2, D2 / 2]];
  const tol = 1e-12 * (L1 + Lc + Lt + Ld + L2 + D1);
  const st = [];
  for (const q of raw) {
    const l = st[st.length - 1];
    if (l && Math.abs(l[0] - q[0]) <= tol && Math.abs(l[1] - q[1]) <= tol) continue;
    // aynı yarıçaplı ardışık bölümler tek bölüm olur (lülede boğaz ile çıkış birleşir)
    if (st.length >= 2 && Math.abs(l[1] - q[1]) <= tol && Math.abs(st[st.length - 2][1] - l[1]) <= tol) { l[0] = q[0]; continue; }
    st.push(q.slice());
  }
  if (st.length < 2 || !(st[st.length - 1][0] > st[0][0])) throw new Error('Toplam boy sıfır olamaz');
  revolveX(st, segs(p.n), out);
}

// ---------------------------------------------------------------------------
// kanatçıklı soğutucu: y–z düzleminde tarak kesit, x boyunca 0…Lx; taban z=0
// ---------------------------------------------------------------------------
function heatsink(p, out) {
  const W = positive(p.W, 'Taban genişliği'), Lx = positive(p.Lx, 'Boy'), tb = positive(p.tb, 'Taban kalınlığı');
  const tf = positive(p.tf, 'Kanatçık kalınlığı'), hf = positive(p.hf, 'Kanatçık yüksekliği');
  const nf = Math.round(num(p.nf));
  if (!(nf >= 1)) throw new Error('Kanatçık sayısı en az 1 olmalı');
  if (nf * tf >= W) throw new Error('Kanatçıklar tabana sığmıyor (sayı × kalınlık < taban genişliği olmalı)');
  const fins = Array.from({ length: nf }, (_, k) => {
    const y0 = nf === 1 ? -tf / 2 : -W / 2 + (k * (W - tf)) / (nf - 1);
    return [y0, y0 + tf];
  });
  const raw = [[-W / 2, 0], [W / 2, 0], [W / 2, tb]];
  for (let k = nf - 1; k >= 0; k--) {
    const [y0, y1] = fins[k];
    raw.push([y1, tb], [y1, tb + hf], [y0, tb + hf], [y0, tb]);
  }
  raw.push([-W / 2, tb]);
  const pts = cleanPoly(raw, 1e-12 * W);
  // (u, v, w) = (y, z, x) → (x, y, z): devirli permütasyon, yönü korur
  prism(pts, 0, Lx, (k, a, b) => (a[1] === 0 && b[1] === 0 ? 'base' : 'fins'), 'fins', 'fins', out, (u, v, w) => [w, u, v]);
}

/** Hazır şeklin çokgenleri (yerel koordinatlar, etiket = yüz anahtarı) */
export function shapePolys(kind, p) {
  const out = [];
  if (kind === 'naca') naca(p, out);
  else if (kind === 'pipe') pipe(p, out);
  else if (kind === 'tee') tee(p, out);
  else if (kind === 'venturi') venturi(p, out);
  else if (kind === 'heatsink') heatsink(p, out);
  else throw new Error(`bilinmeyen şekil ${kind}`);
  return out;
}
