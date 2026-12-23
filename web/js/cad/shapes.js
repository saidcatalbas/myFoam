// myFoam CAD: hazır CFD şekilleri — NACA kanat profili, düz boru, T/Y-bağlantı, venturi / lüle, kanatçıklı soğutucu,
// geçiş / difüzör (daire ↔ dikdörtgen), kollektör / dağıtıcı ve helisel boru (serpantin).
// Çokgenler yerel koordinatlardadır; etiket = yüz anahtarı. Akış +x yönündedir (serpantinde eksen z). DOM'dan bağımsızdır.
import { polygon, union, triangulate2d, area2, selfIntersects } from './kernel.js';

export const SHAPE_KINDS = ['naca', 'pipe', 'tee', 'venturi', 'heatsink', 'transition', 'manifold', 'coil'];

const P = (v, tag, out) => { const p = polygon(v, tag); if (p) out.push(p); };
const sub3 = (a, b) => [a[0] - b[0], a[1] - b[1], a[2] - b[2]];
const add3 = (a, b) => [a[0] + b[0], a[1] + b[1], a[2] + b[2]];
const mul3 = (a, s) => [a[0] * s, a[1] * s, a[2] * s];
const dot3 = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
const crs3 = (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
const unit3 = (a) => { const l = Math.hypot(a[0], a[1], a[2]) || 1; return [a[0] / l, a[1] / l, a[2] / l]; };
function pushQuad(out, a, b, c, d, tag, tol) {
  const pl = polygon([a, b, c, d], tag);
  if (pl && [a, b, c, d].every((q) => Math.abs(dot3(pl.n, q) - pl.w) <= tol)) { out.push(pl); return; }
  P([a, b, c], tag, out);
  P([a, c, d], tag, out);
}
function unionTree(list) {
  let L = list.filter((x) => x && x.length);
  while (L.length > 1) {
    const nx = [];
    for (let i = 0; i < L.length; i += 2) nx.push(i + 1 < L.length ? union(L[i], L[i + 1]) : L[i]);
    L = nx;
  }
  return L[0] || [];
}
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
 * Birim veterli NACA 4 haneli profil: saat yönü tersine, burun (0,0). Kosinüs aralığı.
 * te: firar kenarı kalınlığı (% veter, 0 = kapalı keskin kenar; > 0 düz sonlu firar kenarı).
 */
export function nacaProfile(code, n = 60, te = 0) {
  const s = String(code ?? '').trim();
  if (!/^\d{4}$/.test(s)) throw new Error('NACA kodu 4 rakam olmalı (ör. 0012, 2412)');
  const m = Number(s[0]) / 100, p = Number(s[1]) / 10, t = Number(s.slice(2)) / 100;
  if (!(t > 0)) throw new Error('NACA kalınlığı (son iki rakam) sıfır olamaz');
  if (m > 0 && !(p > 0)) throw new Error('Kamberli NACA profilinde kamber konumu (ikinci rakam) sıfır olamaz');
  const teFrac = nonNeg(te, 'Firar kenarı kalınlığı') / 100;
  if (teFrac >= t) throw new Error('Firar kenarı kalınlığı profil kalınlığından küçük olmalı');
  const N = segs(n, 8);
  const yt = (x) => 5 * t * (0.2969 * Math.sqrt(x) - 0.1260 * x - 0.3516 * x * x + 0.2843 * x ** 3 - 0.1036 * x ** 4) + 0.5 * teFrac * x;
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
  if (teFrac > 0) {
    pts.push(side(1, -1));
    pts.push(side(1, 1));
  } else {
    pts.push([1, 0]);
  }
  for (let i = N - 1; i >= 1; i--) pts.push(side(xs(i), 1));  // üst yüzey: firar kenarından buruna
  return pts;
}

function naca(p, out) {
  const c = positive(p.c, 'Veter'), span = positive(p.span, 'Açıklık');
  const aoa = num(p.aoa) || 0;
  const pts0 = nacaProfile(p.code, p.n, p.te ?? 0);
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

/** T / Y-bağlantı: x ekseninde ana boru (0…L) ∪ x = pos·L'den angle açısıyla (90° = +y) Lb boyunda dal; dal ucu 'branch' */
function tee(p, out) {
  const D = positive(p.D, 'Ana boru çapı'), L = positive(p.L, 'Ana boru boyu');
  const d = positive(p.d, 'Dal çapı'), Lb = positive(p.Lb, 'Dal boyu');
  const deg = p.angle === undefined || p.angle === null ? 90 : num(p.angle);
  if (!(isFinite(deg) && deg >= 20 && deg <= 160)) throw new Error('Dal açısı 20° ile 160° arasında olmalı');
  const pos = p.pos === undefined || p.pos === null ? 0.5 : num(p.pos);
  if (!(isFinite(pos) && pos > 0 && pos < 1)) throw new Error('Dal konumu (boy oranı) 0 ile 1 arasında olmalı');
  if (d > D) throw new Error('Dal çapı ana boru çapından büyük olamaz');
  const rad = (deg * Math.PI) / 180;
  const ca = Math.cos(rad), sa = Math.sin(rad);
  const x0 = pos * L;
  const rFoot = (d / 2) / sa + (D / 2) * Math.abs(ca / sa);
  if (!(Lb > (D / 2) / sa + (d / 2) * Math.abs(ca / sa))) {
    throw new Error('Dal boyu (ana boru ekseninden) ana borunun dışına taşmalı');
  }
  if (!(x0 > rFoot && L - x0 > rFoot)) throw new Error('Dal ana boru uçlarına taşıyor: ana boru boyunu büyütün ya da dal konumunu ortalayın');
  const n = segs(p.n);
  const main = [], br = [];
  revolveX([[0, D / 2], [L, D / 2]], n, main);
  // dal: yerel x ekseninde (0…Lb), xy düzleminde deg açısıyla döndürülüp (x0, 0, 0)'a taşınır
  // yön koruyan rotasyon: (x, y, z) → (x0 + x·cos - y·sin, x·sin + y·cos, z)
  const map = ([x, y, z]) => [x0 + x * ca - y * sa, x * sa + y * ca, z];
  revolveX([[0, d / 2], [Lb, d / 2]], n, br, map, { inlet: 'wall', outlet: 'branch', wall: 'wall' });
  for (const q of union(main, br)) out.push(q);
}

function venturi(p, out) {
  const D1 = positive(p.D1, 'Giriş çapı'), d = positive(p.d, 'Boğaz çapı'), D2 = positive(p.D2, 'Çıkış çapı');
  if (d > D1 || d > D2) throw new Error('Boğaz çapı giriş ve çıkış çaplarından büyük olamaz');
  const L1 = nonNeg(p.L1, 'Giriş boyu'), Lc = nonNeg(p.Lc, 'Daralma boyu'), Lt = nonNeg(p.Lt, 'Boğaz boyu');
  const Ld = nonNeg(p.Ld, 'Genişleme boyu'), L2 = nonNeg(p.L2, 'Çıkış boyu');
  if (!(L1 + Lc + Lt + Ld + L2 > 0)) throw new Error('Toplam boy sıfır olamaz');
  const tol = 1e-12 * (L1 + Lc + Lt + Ld + L2 + D1 + D2);
  // x = 0 ya da x = Ltot ucunda iki farklı yarıçap bırakmak sıfır kalınlıklı flanş üretir
  if (L1 <= tol && Lc <= tol && Math.abs(D1 - d) > tol) {
    throw new Error('Giriş ve daralma boyları 0 iken giriş çapı boğaz çapıyla aynı olmalı');
  }
  if (Ld <= tol && L2 <= tol && Math.abs(D2 - d) > tol) {
    throw new Error('Genişleme ve çıkış boyları 0 iken çıkış çapı boğaz çapıyla aynı olmalı');
  }
  const raw = [[0, D1 / 2], [L1, D1 / 2], [L1 + Lc, d / 2], [L1 + Lc + Lt, d / 2], [L1 + Lc + Lt + Ld, D2 / 2], [L1 + Lc + Lt + Ld + L2, D2 / 2]];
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

// ---------------------------------------------------------------------------
// geçiş / difüzör / redüksiyon: daire ↔ dikdörtgen (ya da aynı türler arası), eksen +x
// ---------------------------------------------------------------------------
function sectionRingX(x, cy, cz, shape, D, W, H, N) {
  const out = [];
  if (shape === 'rect') {
    const q = N / 4;
    const hw = W / 2, hh = H / 2;
    const corners = [[hw, hh], [-hw, hh], [-hw, -hh], [hw, -hh]];
    for (let s = 0; s < 4; s++) {
      const a = corners[s], b = corners[(s + 1) % 4];
      for (let i = 0; i < q; i++) {
        const u = i / q;
        out.push([x, cy + a[0] + (b[0] - a[0]) * u, cz + a[1] + (b[1] - a[1]) * u]);
      }
    }
  } else {
    const r = D / 2;
    for (let i = 0; i < N; i++) {
      const a = Math.PI / 4 + (2 * Math.PI * i) / N;
      out.push([x, cy + r * Math.cos(a), cz + r * Math.sin(a)]);
    }
  }
  return out;
}

function transition(p, out) {
  const inShape = p.inShape === 'rect' ? 'rect' : 'circle';
  const outShape = p.outShape === 'rect' ? 'rect' : 'circle';
  const D1 = inShape === 'circle' ? positive(p.D1, 'Giriş çapı') : 0;
  const W1 = inShape === 'rect' ? positive(p.W1, 'Giriş genişliği') : 0;
  const H1 = inShape === 'rect' ? positive(p.H1, 'Giriş yüksekliği') : 0;
  const D2 = outShape === 'circle' ? positive(p.D2, 'Çıkış çapı') : 0;
  const W2 = outShape === 'rect' ? positive(p.W2, 'Çıkış genişliği') : 0;
  const H2 = outShape === 'rect' ? positive(p.H2, 'Çıkış yüksekliği') : 0;
  const L = positive(p.L, 'Geçiş boyu');
  const Lin = nonNeg(p.Lin, 'Giriş düz bölümü'), Lout = nonNeg(p.Lout, 'Çıkış düz bölümü');
  const dy = num(p.dy) || 0, dz = num(p.dz) || 0;
  if (!isFinite(dy) || !isFinite(dz)) throw new Error('Eksen kaydırması sayı olmalı');
  // her çeyrekte eşit nokta: dikdörtgen köşeleri dairenin ±45° / ±135° noktalarıyla bükülmesiz eşlenir
  const N = 4 * Math.max(4, Math.round(segs(p.n ?? 48, 16) / 4));
  const rings = [];
  if (Lin > 0) rings.push(sectionRingX(0, 0, 0, inShape, D1, W1, H1, N));
  rings.push(sectionRingX(Lin, 0, 0, inShape, D1, W1, H1, N));
  rings.push(sectionRingX(Lin + L, dy, dz, outShape, D2, W2, H2, N));
  if (Lout > 0) rings.push(sectionRingX(Lin + L + Lout, dy, dz, outShape, D2, W2, H2, N));
  const size = Math.max(L + Lin + Lout, D1, W1, H1, D2, W2, H2, 1e-9);
  const tol = 1e-9 * size;
  P(rings[0].slice().reverse(), 'inlet', out);
  P(rings[rings.length - 1], 'outlet', out);
  for (let s = 0; s + 1 < rings.length; s++) {
    const A = rings[s], B = rings[s + 1];
    for (let i = 0; i < N; i++) {
      const j = (i + 1) % N;
      pushQuad(out, A[i], A[j], B[j], B[i], 'wall', tol);
    }
  }
}

// ---------------------------------------------------------------------------
// kollektör / dağıtıcı: ana boru (+x) + nb adet eşit aralıklı dal (+y)
// ---------------------------------------------------------------------------
function manifold(p, out) {
  const D = positive(p.D, 'Ana boru çapı'), L = positive(p.L, 'Ana boru boyu');
  const d = positive(p.d, 'Dal çapı'), Lb = positive(p.Lb, 'Dal boyu');
  const nb = Math.round(num(p.nb));
  if (!(nb >= 2 && nb <= 32)) throw new Error('Dal sayısı 2 ile 32 arasında olmalı');
  if (d > D) throw new Error('Dal çapı ana boru çapından büyük olamaz');
  if (!(Lb > D / 2)) throw new Error('Dal boyu (ana boru ekseninden) ana borunun yarıçapından uzun olmalı');
  const pitch = L / nb;
  if (!(pitch > d * 1.02)) throw new Error('Dallar birbirine değiyor: ana boru boyunu büyütün, dal çapını ya da dal sayısını küçültün');
  const n = segs(p.n ?? 32, 8);
  const endTag = p.endCap ? 'wall' : 'outlet';
  const main = [];
  revolveX([[0, D / 2], [L, D / 2]], n, main, null, { inlet: 'inlet', outlet: endTag, wall: 'wall' });
  const parts = [main];
  for (let k = 0; k < nb; k++) {
    const xk = (k + 0.5) * pitch;
    const br = [];
    revolveX([[0, d / 2], [Lb, d / 2]], n, br, ([x, y, z]) => [xk - y, x, z], { inlet: 'wall', outlet: 'branches', wall: 'wall' });
    parts.push(br);
  }
  for (const q of unionTree(parts)) out.push(q);
}

// ---------------------------------------------------------------------------
// helisel boru (serpantin): z ekseni etrafında Rc yarıçaplı helis, boru çapı D
// ---------------------------------------------------------------------------
function coil(p, out) {
  const Rc = positive(p.Rc, 'Sargı yarıçapı'), D = positive(p.D, 'Boru çapı');
  const pitch = positive(p.pitch, 'Hatve (adım)'), turns = positive(p.turns, 'Sarım sayısı');
  const Lin = nonNeg(p.Lin, 'Giriş düz bölümü'), Lout = nonNeg(p.Lout, 'Çıkış düz bölümü');
  const r = D / 2;
  if (!(Rc > r * 1.05)) throw new Error('Sargı yarıçapı boru yarıçapından büyük olmalı');
  if (!(pitch > D * 1.02)) throw new Error('Hatve boru çapından büyük olmalı (sarımlar birbirine değmemeli)');
  const n = segs(p.n ?? 24, 6);
  const nt = segs(p.nt ?? 24, 8);
  const nStep = Math.max(4, Math.ceil(turns * nt));
  const twoPi = 2 * Math.PI;
  const station = (s) => {
    const th = twoPi * s;
    const c = Math.cos(th), sn = Math.sin(th);
    const C = [Rc * c, Rc * sn, pitch * s];
    const T = unit3([-twoPi * Rc * sn, twoPi * Rc * c, pitch]);
    const R = [-c, -sn, 0];                    // her zaman T'ye dik ve düzgün (bükülmesiz çerçeve)
    const B = crs3(T, R);
    return { C, T, R, B };
  };
  const ringAt = (st) => Array.from({ length: n }, (_, i) => {
    const a = (twoPi * i) / n, ca = Math.cos(a), sa = Math.sin(a);
    return add3(st.C, add3(mul3(st.R, r * ca), mul3(st.B, r * sa)));
  });
  const rings = [];
  const s0 = station(0);
  if (Lin > 0) rings.push(ringAt({ ...s0, C: sub3(s0.C, mul3(s0.T, Lin)) }));
  for (let k = 0; k <= nStep; k++) rings.push(ringAt(station((turns * k) / nStep)));
  const s1 = station(turns);
  if (Lout > 0) rings.push(ringAt({ ...s1, C: add3(s1.C, mul3(s1.T, Lout)) }));
  const size = Math.max(2 * Rc + D, pitch * turns + D, Lin, Lout, 1e-9);
  const tol = 1e-9 * size;
  P(rings[0].slice().reverse(), 'inlet', out);
  P(rings[rings.length - 1], 'outlet', out);
  for (let k = 0; k + 1 < rings.length; k++) {
    const A = rings[k], B = rings[k + 1];
    for (let i = 0; i < n; i++) {
      const j = (i + 1) % n;
      pushQuad(out, A[i], A[j], B[j], B[i], 'wall', tol);
    }
  }
}

/** Hazır şeklin çokgenleri (yerel koordinatlar, etiket = yüz anahtarı) */
export function shapePolys(kind, p) {
  const out = [];
  if (kind === 'naca') naca(p, out);
  else if (kind === 'pipe') pipe(p, out);
  else if (kind === 'tee') tee(p, out);
  else if (kind === 'venturi') venturi(p, out);
  else if (kind === 'heatsink') heatsink(p, out);
  else if (kind === 'transition') transition(p, out);
  else if (kind === 'manifold') manifold(p, out);
  else if (kind === 'coil') coil(p, out);
  else throw new Error(`bilinmeyen şekil ${kind}`);
  return out;
}
