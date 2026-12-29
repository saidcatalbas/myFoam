/**
 * @file viewer3d.js — myFoam 3D viewport (geometry, meshes, CFD results).
 *
 * Self-contained ES module: vanilla JS, raw WebGL2, no dependencies, no build step.
 *
 * Design notes
 *  - Render on demand: every mutation marks the view dirty and schedules one requestAnimationFrame.
 *  - Every object is stored on the GPU relative to its own bounding-box centre ("RTC"), and the
 *    model-view matrix is composed in float64 on the CPU, so data far from the origin does not jitter.
 *  - Perspective views write a logarithmic depth in the fragment shader, so scenes from 1e-4 m to
 *    1e4 m neither z-fight nor clip, whatever the zoom level (also when the camera is inside the
 *    domain). Orthographic views use tight linear depth.
 *  - Surfaces are lit with flat normals derived from screen-space derivatives (no normal buffers),
 *    headlight + ambient, two-sided.
 *  - Scalars are mapped in the fragment shader through a 256x1 colormap texture with a global range
 *    (point scalars are interpolated before mapping). Non-finite values are drawn in the NaN colour.
 *  - Cell (per-triangle) scalars live in an R32F texture indexed by gl_VertexID/3 over a
 *    de-indexed copy of the positions; per-vertex scalars use a plain vertex attribute.
 *  - Picking is CPU-side: per-mesh BVH (built lazily / at idle time) + Möller–Trumbore, and a
 *    screen-space tolerance test for lines, points and glyph bases.
 *  - Clip plane: fragments on the side the normal points to are removed,
 *    i.e. dot(p - origin, normal) > 0 is clipped away.
 *  - setView('+x') follows ParaView: look along +X (camera on the -X side).
 */

// ============================================================================
// Constants
// ============================================================================

const DEG = Math.PI / 180;
/** Non-finite scalars are replaced by this value before upload (shader paints it with the NaN colour). */
const NAN_SENTINEL = -3.0e38;
/** Relative depth offsets (fraction of view distance in perspective, of depth range in ortho). */
const SURF_BIAS = 4e-6;
const SURF_SLOPE = 1.0;
const LINE_BIAS = -1.5e-4;
const POINT_BIAS = -1.0e-4;
const EDGE_ALPHA = 0.55;
const LEAF_SIZE = 8;

const DEFAULT_COLORS = {
  mesh: [0.75, 0.78, 0.82],
  lines: [0.9, 0.91, 0.94],
  points: [0.98, 0.62, 0.22],
  glyphs: [0.86, 0.88, 0.92],
};

const REPRESENTATIONS = ['surface', 'surfaceEdges', 'wireframe', 'points'];
const COLOR_BY = ['solid', 'point', 'cell', 'auto'];

const AXIS_COLORS = ['#e5534b', '#46b450', '#4593f5'];

const VIEW_DIRS = {
  '+x': [1, 0, 0], '-x': [-1, 0, 0],
  '+y': [0, 1, 0], '-y': [0, -1, 0],
  '+z': [0, 0, 1], '-z': [0, 0, -1],
  iso: [-1 / Math.sqrt(3), -1 / Math.sqrt(3), -1 / Math.sqrt(3)],
};

const DEFAULT_OPTS = {
  antialias: true,
  maxPixelRatio: 2,
  fov: 30,
  up: 'y',
  projection: 'perspective',
  colormap: 'coolwarm',
  background: null,
  edgeColor: null,
  nanColor: [0.55, 0.55, 0.58],
  showAxes: true,
  interactive: true,
  autoFit: true,
  pickTolerance: 6,
  hoverDelay: 50,
};

// ============================================================================
// Colormaps
// ============================================================================

// 6th-order polynomial fits (CC0, Matt Zucker) — corrected below so they are exact at the
// reference samples (10 evenly spaced matplotlib/viridisLite values).
const CMAP_POLY = {
  viridis: [[0.2777273272234177, 0.005407344544966578, 0.3340998053353061], [0.1050930431085774, 1.404613529898575, 1.384590162594685], [-0.3308618287255563, 0.214847559468213, 0.09509516302823659], [-4.634230498983486, -5.799100973351585, -19.33244095627987], [6.228269936347081, 14.17993336680509, 56.69055260068105], [4.776384997670288, -13.74514537774601, -65.35303263337234], [-5.435455855934631, 4.645852612178535, 26.3124352495832]],
  plasma: [[0.05873234392399702, 0.02333670892565664, 0.5433401826748754], [2.176514634195958, 0.2383834171260182, 0.7539604599784036], [-2.689460476458034, -7.455851135738909, 3.110799939717086], [6.130348345893603, 42.3461881477227, -28.51885465332158], [-11.10743619062271, -82.66631109428045, 60.13984767418263], [10.02306557647065, 71.41361770095349, -54.07218655560067], [-3.658713842777788, -22.93153465461149, 18.19190778539828]],
  inferno: [[0.0002189403691192265, 0.001651004631001012, -0.01948089843709184], [0.1065134194856116, 0.5639564367884091, 3.932712388889277], [11.60249308247187, -3.972853965665698, -15.9423941062914], [-41.70399613139459, 17.43639888205313, 44.35414519872813], [77.162935699427, -33.40235894210092, -81.80730925738993], [-71.31942824499214, 32.62606426397723, 73.20951985803202], [25.13112622477341, -12.24266895238567, -23.07032500287172]],
  magma: [[-0.002136485053939582, -0.000749655052795221, -0.005386127855323933], [0.2516605407371642, 0.6775232436837668, 2.494026599312351], [8.353717279216625, -3.577719514958484, 0.3144679030132573], [-27.66873308576866, 14.26473078096533, -13.64921318813922], [52.17613981234068, -27.94360607168351, 12.94416944238394], [-50.76852536473588, 29.04658282127291, 4.23415299384598], [18.65570506591883, -11.48977351997711, -5.601961508734096]],
};

const CMAP_SAMPLES = {
  viridis: '440154 482878 3e4a89 31688e 26828e 1f9e89 35b779 6dcd59 b4de2c fde725',
  plasma: '0d0887 47039f 7301a8 9c179e bd3786 d8576b ed7953 fa9e3b fdc926 f0f921',
  inferno: '000004 1b0c42 4b0c6b 781c6d a52c60 cf4446 ed6925 fb9a06 f7d03c fcffa4',
  magma: '000004 180f3e 451077 721f81 9f2f7f cd4071 f1605d fd9567 fec98d fcfdbf',
  turbo: '30123b 4662d7 36aaf9 1ae4b6 72fe5e c8ef34 faba39 f66b19 cb2a04 7a0403',
};

// Moreland's "Cool to Warm" diverging map (33 samples, sRGB 0..255).
const COOLWARM = [
  [59, 76, 192], [68, 90, 204], [77, 104, 215], [87, 117, 225], [98, 130, 234], [108, 142, 241],
  [119, 154, 247], [130, 165, 251], [141, 176, 254], [152, 185, 255], [163, 194, 255], [174, 201, 253],
  [184, 208, 249], [194, 213, 244], [204, 217, 238], [213, 219, 230], [221, 221, 221], [229, 216, 209],
  [236, 211, 197], [241, 204, 185], [245, 196, 173], [247, 187, 160], [247, 177, 148], [247, 166, 135],
  [244, 154, 123], [241, 141, 111], [236, 127, 99], [229, 112, 88], [222, 96, 77], [213, 80, 66],
  [203, 62, 56], [192, 40, 47], [180, 4, 38],
];

function hexRgb(h) {
  return [parseInt(h.slice(0, 2), 16) / 255, parseInt(h.slice(2, 4), 16) / 255, parseInt(h.slice(4, 6), 16) / 255];
}

function polyEval(c, t) {
  const o = [0, 0, 0];
  for (let k = 0; k < 3; k++) {
    let v = c[6][k];
    for (let i = 5; i >= 0; i--) v = c[i][k] + t * v;
    o[k] = v;
  }
  return o;
}

function turboPoly(x) {
  const x2 = x * x, x3 = x2 * x, x4 = x2 * x2, x5 = x4 * x;
  return [
    0.13572138 + 4.6153926 * x - 42.66032258 * x2 + 132.13108234 * x3 - 152.94239396 * x4 + 59.28637943 * x5,
    0.09140261 + 2.19418839 * x + 4.84296658 * x2 - 14.18503333 * x3 + 4.27729857 * x4 + 2.82956604 * x5,
    0.1066733 + 12.64194608 * x - 60.58204836 * x2 + 110.36276771 * x3 - 89.90310912 * x4 + 27.34824973 * x5,
  ];
}

/** Smooth fit + linear interpolation of the residual at the reference samples (exact at samples). */
function correctedFit(fit, samples) {
  const ref = samples.split(' ').map(hexRgb);
  const n = ref.length - 1;
  const res = ref.map((r, i) => { const f = fit(i / n); return [r[0] - f[0], r[1] - f[1], r[2] - f[2]]; });
  return (t) => {
    const f = fit(t);
    const x = t * n, i = Math.min(n - 1, Math.floor(x)), a = x - i;
    const r0 = res[i], r1 = res[i + 1];
    return [f[0] + r0[0] + (r1[0] - r0[0]) * a, f[1] + r0[1] + (r1[1] - r0[1]) * a, f[2] + r0[2] + (r1[2] - r0[2]) * a];
  };
}

function tableFn(table) {
  const n = table.length - 1;
  return (t) => {
    const x = t * n, i = Math.min(n - 1, Math.floor(x)), a = x - i;
    const c0 = table[i], c1 = table[i + 1];
    return [(c0[0] + (c1[0] - c0[0]) * a) / 255, (c0[1] + (c1[1] - c0[1]) * a) / 255, (c0[2] + (c1[2] - c0[2]) * a) / 255];
  };
}

function hsv(h, s, v) {
  const i = Math.floor(h * 6), f = h * 6 - i, p = v * (1 - s), q = v * (1 - f * s), t = v * (1 - (1 - f) * s);
  switch (((i % 6) + 6) % 6) {
    case 0: return [v, t, p];
    case 1: return [q, v, p];
    case 2: return [p, v, t];
    case 3: return [p, q, v];
    case 4: return [t, p, v];
    default: return [v, p, q];
  }
}

const clamp01 = (x) => (x < 0 ? 0 : x > 1 ? 1 : x);

const CMAP_FUNCS = {
  viridis: correctedFit((t) => polyEval(CMAP_POLY.viridis, t), CMAP_SAMPLES.viridis),
  turbo: correctedFit(turboPoly, CMAP_SAMPLES.turbo),
  jet: (t) => [clamp01(Math.min(4 * t - 1.5, -4 * t + 4.5)), clamp01(Math.min(4 * t - 0.5, -4 * t + 3.5)), clamp01(Math.min(4 * t + 0.5, -4 * t + 2.5))],
  coolwarm: tableFn(COOLWARM),
  plasma: correctedFit((t) => polyEval(CMAP_POLY.plasma, t), CMAP_SAMPLES.plasma),
  inferno: correctedFit((t) => polyEval(CMAP_POLY.inferno, t), CMAP_SAMPLES.inferno),
  magma: correctedFit((t) => polyEval(CMAP_POLY.magma, t), CMAP_SAMPLES.magma),
  grayscale: (t) => [t, t, t],
  // ParaView "Blue to Red Rainbow" (HSV, hue 240° -> 0°), the classic Fluent-style CFD map.
  blueRed: (t) => hsv((1 - t) * (2 / 3), 1, 1),
};

/** Names of the built-in colormaps (append '_r' to any of them for the reversed map). */
export const COLORMAPS = Object.keys(CMAP_FUNCS);

/**
 * Build a 256-entry RGBA8 lookup table for a colormap.
 * @param {string} name colormap name, optionally suffixed with '_r' (reversed)
 * @returns {Uint8Array} 1024 bytes (RGBA x 256)
 */
export function buildColormap(name) {
  let base = String(name), rev = false;
  if (base.endsWith('_r')) { rev = true; base = base.slice(0, -2); }
  const fn = CMAP_FUNCS[base];
  if (!fn) throw new Error(`Viewer3D: unknown colormap '${name}' (available: ${COLORMAPS.join(', ')}; append _r to reverse)`);
  const out = new Uint8Array(1024);
  for (let i = 0; i < 256; i++) {
    const t = i / 255;
    const c = fn(rev ? 1 - t : t);
    out[i * 4] = Math.round(clamp01(c[0]) * 255);
    out[i * 4 + 1] = Math.round(clamp01(c[1]) * 255);
    out[i * 4 + 2] = Math.round(clamp01(c[2]) * 255);
    out[i * 4 + 3] = 255;
  }
  return out;
}

function lutAt(lut, t) {
  const x = clamp01(t) * 255, i = Math.min(254, Math.floor(x)), a = x - i, o = i * 4;
  return [
    lut[o] + (lut[o + 4] - lut[o]) * a,
    lut[o + 1] + (lut[o + 5] - lut[o + 1]) * a,
    lut[o + 2] + (lut[o + 6] - lut[o + 2]) * a,
  ];
}

// ============================================================================
// Number formatting / ticks
// ============================================================================

function stripZeros(m) {
  return m.indexOf('.') >= 0 ? m.replace(/0+$/, '').replace(/\.$/, '') : m;
}

function expFormat(v, digits) {
  const parts = v.toExponential(Math.max(0, Math.min(digits, 3) - 1)).split('e');
  let e = parts[1];
  if (e[0] === '+') e = e.slice(1);
  return stripZeros(parts[0]) + 'e' + e;
}

/**
 * Format a number compactly for legends and readouts: 1.23e-5, 101325, 0.5, 2.5e7.
 * @param {number} v
 * @param {number} [digits=6] maximum significant digits in fixed notation
 * @returns {string}
 */
export function formatNumber(v, digits = 6) {
  if (v === null || v === undefined) return '';
  v = Number(v);
  if (Number.isNaN(v)) return 'NaN';
  if (!Number.isFinite(v)) return v > 0 ? '∞' : '-∞';
  if (v === 0) return '0';
  const a = Math.abs(v);
  if (a >= 1e6 || a < 1e-3) return expFormat(v, digits);
  const s = v.toPrecision(digits);
  if (s.indexOf('e') >= 0) return expFormat(v, digits);
  return stripZeros(s);
}

function niceTicks(lo, hi, target) {
  const span = hi - lo;
  if (!(span > 0) || !Number.isFinite(span)) return [];
  const raw = span / Math.max(1, target);
  const mag = Math.pow(10, Math.floor(Math.log10(raw)));
  const r = raw / mag;
  const step = (r < 1.5 ? 1 : r < 3 ? 2 : r < 7 ? 5 : 10) * mag;
  const out = [];
  const k0 = Math.ceil(lo / step - 1e-9), k1 = Math.floor(hi / step + 1e-9);
  for (let k = k0; k <= k1 && out.length < 50; k++) {
    const v = k * step;
    out.push(Math.abs(v) < step * 1e-9 ? 0 : v);
  }
  return out;
}

// ============================================================================
// Small math helpers (float64, allocation-free where it matters)
// ============================================================================

function qMul(a, b, o) {
  const ax = a[0], ay = a[1], az = a[2], aw = a[3];
  const bx = b[0], by = b[1], bz = b[2], bw = b[3];
  o[0] = aw * bx + ax * bw + ay * bz - az * by;
  o[1] = aw * by - ax * bz + ay * bw + az * bx;
  o[2] = aw * bz + ax * by - ay * bx + az * bw;
  o[3] = aw * bw - ax * bx - ay * by - az * bz;
  return o;
}

function qNormalize(q) {
  const l = Math.hypot(q[0], q[1], q[2], q[3]) || 1;
  q[0] /= l; q[1] /= l; q[2] /= l; q[3] /= l;
  return q;
}

function qAxisAngle(x, y, z, ang, o) {
  const l = Math.hypot(x, y, z) || 1, s = Math.sin(ang / 2) / l;
  o[0] = x * s; o[1] = y * s; o[2] = z * s; o[3] = Math.cos(ang / 2);
  return o;
}

function qRot(q, x, y, z, o) {
  const qx = q[0], qy = q[1], qz = q[2], qw = q[3];
  const tx = 2 * (qy * z - qz * y), ty = 2 * (qz * x - qx * z), tz = 2 * (qx * y - qy * x);
  o[0] = x + qw * tx + (qy * tz - qz * ty);
  o[1] = y + qw * ty + (qz * tx - qx * tz);
  o[2] = z + qw * tz + (qx * ty - qy * tx);
  return o;
}

/** Quaternion from an orthonormal basis given as matrix columns (right, up, back). */
function qFromBasis(r, u, b, o) {
  const m00 = r[0], m10 = r[1], m20 = r[2], m01 = u[0], m11 = u[1], m21 = u[2], m02 = b[0], m12 = b[1], m22 = b[2];
  const tr = m00 + m11 + m22;
  let x, y, z, w;
  if (tr > 0) {
    const s = Math.sqrt(tr + 1) * 2;
    w = 0.25 * s; x = (m21 - m12) / s; y = (m02 - m20) / s; z = (m10 - m01) / s;
  } else if (m00 > m11 && m00 > m22) {
    const s = Math.sqrt(1 + m00 - m11 - m22) * 2;
    w = (m21 - m12) / s; x = 0.25 * s; y = (m01 + m10) / s; z = (m02 + m20) / s;
  } else if (m11 > m22) {
    const s = Math.sqrt(1 + m11 - m00 - m22) * 2;
    w = (m02 - m20) / s; x = (m01 + m10) / s; y = 0.25 * s; z = (m12 + m21) / s;
  } else {
    const s = Math.sqrt(1 + m22 - m00 - m11) * 2;
    w = (m10 - m01) / s; x = (m02 + m20) / s; y = (m12 + m21) / s; z = 0.25 * s;
  }
  o[0] = x; o[1] = y; o[2] = z; o[3] = w;
  return qNormalize(o);
}

function cross(a, b) {
  return [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
}

function normalize3(v) {
  const l = Math.hypot(v[0], v[1], v[2]);
  return l > 0 ? [v[0] / l, v[1] / l, v[2] / l] : [0, 0, 0];
}

const _qa = [0, 0, 0, 1];
const _t3 = [0, 0, 0];
const _corner = [0, 0, 0];

function boxCorner(b, i, o) {
  o[0] = i & 1 ? b.max[0] : b.min[0];
  o[1] = i & 2 ? b.max[1] : b.min[1];
  o[2] = i & 4 ? b.max[2] : b.min[2];
  return o;
}

function unionBounds(acc, b) {
  if (!acc) return { min: b.min.slice(), max: b.max.slice() };
  for (let k = 0; k < 3; k++) {
    if (b.min[k] < acc.min[k]) acc.min[k] = b.min[k];
    if (b.max[k] > acc.max[k]) acc.max[k] = b.max[k];
  }
  return acc;
}

/** Ray vs AABB (float64). Returns entry distance or Infinity. */
function rayBox(o, d, b, tMin, tMax) {
  let tn = tMin, tf = tMax;
  for (let k = 0; k < 3; k++) {
    const inv = 1 / (d[k] || 1e-300);
    let t1 = (b.min[k] - o[k]) * inv, t2 = (b.max[k] - o[k]) * inv;
    if (t1 > t2) { const tmp = t1; t1 = t2; t2 = tmp; }
    if (t1 > tn) tn = t1;
    if (t2 < tf) tf = t2;
    if (tf < tn) return Infinity;
  }
  return tn;
}

// ============================================================================
// Data helpers
// ============================================================================

function toF32(a, what) {
  if (a === null || a === undefined) return null;
  if (a instanceof Float32Array) return a;
  if (ArrayBuffer.isView(a) || Array.isArray(a)) return new Float32Array(a);
  throw new TypeError(`Viewer3D: ${what} must be a Float32Array (or array-like)`);
}

function toU32(a, what) {
  if (a === null || a === undefined) return null;
  if (a instanceof Uint32Array) return a;
  if (ArrayBuffer.isView(a) || Array.isArray(a)) return Uint32Array.from(a);
  throw new TypeError(`Viewer3D: ${what} must be a Uint32Array (or array-like)`);
}

function checkIndexRange(idx, n, what) {
  let mx = 0;
  for (let i = 0, m = idx.length; i < m; i++) if (idx[i] > mx) mx = idx[i];
  if (idx.length && mx >= n) throw new RangeError(`Viewer3D: ${what} references vertex ${mx} but only ${n} vertices exist`);
}

/** Replace non-finite values by the NaN sentinel (copying only if needed) and compute the finite range. */
function sanitizeScalars(a) {
  let min = Infinity, max = -Infinity, bad = false;
  for (let i = 0, n = a.length; i < n; i++) {
    const v = a[i];
    if (v - v === 0) { if (v < min) min = v; if (v > max) max = v; } else bad = true;
  }
  let data = a;
  if (bad) {
    data = new Float32Array(a);
    for (let i = 0, n = data.length; i < n; i++) { const v = data[i]; if (!(v - v === 0)) data[i] = NAN_SENTINEL; }
  }
  return { data, range: min <= max ? [min, max] : null };
}

function computeBounds(p, nV) {
  let x0 = Infinity, y0 = Infinity, z0 = Infinity, x1 = -Infinity, y1 = -Infinity, z1 = -Infinity;
  for (let i = 0, n = nV * 3; i < n; i += 3) {
    const x = p[i], y = p[i + 1], z = p[i + 2];
    if (x < x0) x0 = x; if (x > x1) x1 = x;
    if (y < y0) y0 = y; if (y > y1) y1 = y;
    if (z < z0) z0 = z; if (z > z1) z1 = z;
  }
  if (!(x0 <= x1 && y0 <= y1 && z0 <= z1)) return { min: [0, 0, 0], max: [0, 0, 0] };
  return { min: [x0, y0, z0], max: [x1, y1, z1] };
}

function boundsCenter(b) {
  return [(b.min[0] + b.max[0]) / 2, (b.min[1] + b.max[1]) / 2, (b.min[2] + b.max[2]) / 2];
}

function relativePositions(p, c, nV) {
  const out = new Float32Array(nV * 3);
  const cx = c[0], cy = c[1], cz = c[2];
  for (let i = 0, n = nV * 3; i < n; i += 3) {
    out[i] = p[i] - cx; out[i + 1] = p[i + 1] - cy; out[i + 2] = p[i + 2] - cz;
  }
  return out;
}

/**
 * Unique (or boundary-only) edges of an indexed triangle list, as vertex-index pairs.
 * Uses a CSR adjacency keyed on the lower vertex index: O(T), no hashing.
 */
function triangleEdges(idx, nV, boundaryOnly) {
  const nT = (idx.length / 3) | 0;
  const start = new Uint32Array(nV + 1);
  for (let t = 0; t < nT; t++) {
    const a = idx[3 * t], b = idx[3 * t + 1], c = idx[3 * t + 2];
    start[(a < b ? a : b) + 1]++; start[(b < c ? b : c) + 1]++; start[(c < a ? c : a) + 1]++;
  }
  for (let v = 0; v < nV; v++) start[v + 1] += start[v];
  const fill = start.slice(0, nV);
  const nbr = new Uint32Array(3 * nT);
  for (let t = 0; t < nT; t++) {
    const a = idx[3 * t], b = idx[3 * t + 1], c = idx[3 * t + 2];
    if (a < b) nbr[fill[a]++] = b; else nbr[fill[b]++] = a;
    if (b < c) nbr[fill[b]++] = c; else nbr[fill[c]++] = b;
    if (c < a) nbr[fill[c]++] = a; else nbr[fill[a]++] = c;
  }
  const out = new Uint32Array(6 * nT);
  let n = 0;
  for (let v = 0; v < nV; v++) {
    const s = start[v], e = start[v + 1];
    for (let i = s + 1; i < e; i++) { // insertion sort (valence is small)
      const x = nbr[i];
      let j = i - 1;
      while (j >= s && nbr[j] > x) { nbr[j + 1] = nbr[j]; j--; }
      nbr[j + 1] = x;
    }
    let i = s;
    while (i < e) {
      const h = nbr[i];
      let j = i + 1;
      while (j < e && nbr[j] === h) j++;
      if (h !== v && (!boundaryOnly || j - i === 1)) { out[n++] = v; out[n++] = h; }
      i = j;
    }
  }
  return out.slice(0, n);
}

/** Edges of a non-indexed triangle soup (3 per triangle). */
function soupEdges(nT) {
  const out = new Uint32Array(6 * nT);
  for (let t = 0; t < nT; t++) {
    const a = 3 * t, o = 6 * t;
    out[o] = a; out[o + 1] = a + 1; out[o + 2] = a + 1; out[o + 3] = a + 2; out[o + 4] = a + 2; out[o + 5] = a;
  }
  return out;
}

function buildArrow(sides) {
  const rs = 0.03, rt = 0.09, x1 = 0.7;
  const v = [];
  const P = (x, r, a) => v.push(x, r * Math.cos(a), r * Math.sin(a));
  for (let i = 0; i < sides; i++) {
    const a0 = (i / sides) * 2 * Math.PI, a1 = ((i + 1) / sides) * 2 * Math.PI;
    P(0, rs, a0); P(x1, rs, a0); P(x1, rs, a1); // shaft
    P(0, rs, a0); P(x1, rs, a1); P(0, rs, a1);
    v.push(0, 0, 0); P(0, rs, a1); P(0, rs, a0); // base cap
    P(x1, rs, a0); P(x1, rt, a0); P(x1, rt, a1); // cone base ring
    P(x1, rs, a0); P(x1, rt, a1); P(x1, rs, a1);
    P(x1, rt, a0); v.push(1, 0, 0); P(x1, rt, a1); // cone
  }
  return new Float32Array(v);
}

// ============================================================================
// BVH (per mesh, for picking)
// ============================================================================

// NOTE: buildBVH must stay self-contained (no references to module scope): its source text is also
// used to spawn the background build worker.
function buildBVH(pos, idx, nT, leaf) {
  const t0 = performance.now();
  const LEAF = leaf || 8;
  // Centroids are kept in three arrays permuted together with `order`, so every partition pass
  // streams through memory sequentially (random access here was the dominant cost).
  const cx = new Float32Array(nT), cy = new Float32Array(nT), cz = new Float32Array(nT);
  const order = new Uint32Array(nT);
  for (let t = 0; t < nT; t++) {
    let a, b, c;
    if (idx) { a = idx[3 * t] * 3; b = idx[3 * t + 1] * 3; c = idx[3 * t + 2] * 3; } else { a = 9 * t; b = a + 3; c = a + 6; }
    cx[t] = pos[a] + pos[b] + pos[c];
    cy[t] = pos[a + 1] + pos[b + 1] + pos[c + 1];
    cz[t] = pos[a + 2] + pos[b + 2] + pos[c + 2];
    order[t] = t;
  }
  const axes = [cx, cy, cz];
  let cap = Math.max(16, Math.ceil(nT / LEAF) * 4);
  let meta = new Uint32Array(cap * 2);
  let nNodes = 1;
  const stack = [0, nT, 0];
  while (stack.length) {
    const node = stack.pop(), end = stack.pop(), start = stack.pop();
    const count = end - start;
    if (count <= LEAF) { meta[2 * node] = start; meta[2 * node + 1] = count; continue; }
    let x0 = Infinity, y0 = Infinity, z0 = Infinity, x1 = -Infinity, y1 = -Infinity, z1 = -Infinity;
    for (let i = start; i < end; i++) {
      const x = cx[i], y = cy[i], z = cz[i];
      if (x < x0) x0 = x; if (x > x1) x1 = x;
      if (y < y0) y0 = y; if (y > y1) y1 = y;
      if (z < z0) z0 = z; if (z > z1) z1 = z;
    }
    let axis = 0, ext = x1 - x0, lo = x0, hi = x1;
    if (y1 - y0 > ext) { axis = 1; ext = y1 - y0; lo = y0; hi = y1; }
    if (z1 - z0 > ext) { axis = 2; ext = z1 - z0; lo = z0; hi = z1; }
    let mid = (start + end) >> 1;
    if (ext > 0) {
      const split = (lo + hi) / 2, key = axes[axis];
      let i = start, j = end - 1;
      while (i <= j) {
        if (key[i] < split) i++;
        else {
          let tmp = order[i]; order[i] = order[j]; order[j] = tmp;
          tmp = cx[i]; cx[i] = cx[j]; cx[j] = tmp;
          tmp = cy[i]; cy[i] = cy[j]; cy[j] = tmp;
          tmp = cz[i]; cz[i] = cz[j]; cz[j] = tmp;
          j--;
        }
      }
      if (i > start && i < end) mid = i;
    }
    if (nNodes + 2 > cap) { cap *= 2; const m2 = new Uint32Array(cap * 2); m2.set(meta); meta = m2; }
    const left = nNodes;
    nNodes += 2;
    meta[2 * node] = left; meta[2 * node + 1] = 0;
    stack.push(start, mid, left, mid, end, left + 1);
  }
  const bb = new Float32Array(nNodes * 6);
  for (let n = nNodes - 1; n >= 0; n--) {
    const cnt = meta[2 * n + 1], o = n * 6;
    if (cnt > 0) {
      let x0 = Infinity, y0 = Infinity, z0 = Infinity, x1 = -Infinity, y1 = -Infinity, z1 = -Infinity;
      for (let i = meta[2 * n], e = i + cnt; i < e; i++) {
        const t = order[i];
        for (let k = 0; k < 3; k++) {
          const p = (idx ? idx[3 * t + k] : 3 * t + k) * 3, x = pos[p], y = pos[p + 1], z = pos[p + 2];
          if (x < x0) x0 = x; if (x > x1) x1 = x;
          if (y < y0) y0 = y; if (y > y1) y1 = y;
          if (z < z0) z0 = z; if (z > z1) z1 = z;
        }
      }
      bb[o] = x0; bb[o + 1] = y0; bb[o + 2] = z0; bb[o + 3] = x1; bb[o + 4] = y1; bb[o + 5] = z1;
    } else {
      const l = meta[2 * n] * 6, r = l + 6;
      bb[o] = Math.min(bb[l], bb[r]); bb[o + 1] = Math.min(bb[l + 1], bb[r + 1]); bb[o + 2] = Math.min(bb[l + 2], bb[r + 2]);
      bb[o + 3] = Math.max(bb[l + 3], bb[r + 3]); bb[o + 4] = Math.max(bb[l + 4], bb[r + 4]); bb[o + 5] = Math.max(bb[l + 5], bb[r + 5]);
    }
  }
  return { bb, meta: meta.slice(0, nNodes * 2), order, nNodes, ms: performance.now() - t0 };
}

let _bvhWorkerUrl = null;

/** Blob URL of a worker that runs buildBVH off the main thread ('' if unavailable). */
function bvhWorkerUrl() {
  if (_bvhWorkerUrl === null) {
    try {
      const src = `'use strict';\n${buildBVH.toString()}\n` +
        'self.onmessage = (e) => {\n' +
        '  const d = e.data;\n' +
        '  const b = buildBVH(d.pos, d.idx, d.nT, d.leaf);\n' +
        '  self.postMessage({ id: d.id, bb: b.bb, meta: b.meta, order: b.order, nNodes: b.nNodes, ms: b.ms }, [b.bb.buffer, b.meta.buffer, b.order.buffer]);\n' +
        '};\n';
      _bvhWorkerUrl = URL.createObjectURL(new Blob([src], { type: 'text/javascript' }));
    } catch (_) {
      _bvhWorkerUrl = '';
    }
  }
  return _bvhWorkerUrl;
}

const _bvhNodes = new Int32Array(2048);
const _bvhDist = new Float64Array(2048);

/**
 * Nearest ray hit against a BVH. out = [t, tri, u, v]; returns true on hit.
 * clip: [nx, ny, nz, w] world-space plane (hits with n·p + w > 0 are rejected) or null.
 */
function raycastBVH(bvh, pos, idx, o, d, tMin, tMax, clip, out) {
  const bb = bvh.bb, meta = bvh.meta, order = bvh.order;
  const ox = o[0], oy = o[1], oz = o[2], dx = d[0], dy = d[1], dz = d[2];
  const ix = 1 / (dx || 1e-300), iy = 1 / (dy || 1e-300), iz = 1 / (dz || 1e-300);
  let best = tMax, bestTri = -1, bu = 0, bv = 0;
  const entry = (n) => {
    const b = n * 6;
    let t1 = (bb[b] - ox) * ix, t2 = (bb[b + 3] - ox) * ix;
    let tn = t1 < t2 ? t1 : t2, tf = t1 < t2 ? t2 : t1;
    t1 = (bb[b + 1] - oy) * iy; t2 = (bb[b + 4] - oy) * iy;
    if (t1 > t2) { const s = t1; t1 = t2; t2 = s; }
    if (t1 > tn) tn = t1; if (t2 < tf) tf = t2;
    t1 = (bb[b + 2] - oz) * iz; t2 = (bb[b + 5] - oz) * iz;
    if (t1 > t2) { const s = t1; t1 = t2; t2 = s; }
    if (t1 > tn) tn = t1; if (t2 < tf) tf = t2;
    if (tf < tn || tf < tMin || tn > best) return Infinity;
    return tn;
  };
  let sp = 0;
  const e0 = entry(0);
  if (e0 === Infinity) return false;
  _bvhNodes[sp] = 0; _bvhDist[sp] = e0; sp++;
  while (sp > 0) {
    sp--;
    if (_bvhDist[sp] > best) continue;
    const n = _bvhNodes[sp];
    const cnt = meta[2 * n + 1];
    if (cnt > 0) {
      for (let i = meta[2 * n], e = i + cnt; i < e; i++) {
        const t = order[i];
        let a, b, c;
        if (idx) { a = idx[3 * t] * 3; b = idx[3 * t + 1] * 3; c = idx[3 * t + 2] * 3; } else { a = 9 * t; b = a + 3; c = a + 6; }
        const ax = pos[a], ay = pos[a + 1], az = pos[a + 2];
        const e1x = pos[b] - ax, e1y = pos[b + 1] - ay, e1z = pos[b + 2] - az;
        const e2x = pos[c] - ax, e2y = pos[c + 1] - ay, e2z = pos[c + 2] - az;
        const px = dy * e2z - dz * e2y, py = dz * e2x - dx * e2z, pz = dx * e2y - dy * e2x;
        const det = e1x * px + e1y * py + e1z * pz;
        if (det === 0 || det !== det) continue;
        const inv = 1 / det;
        const sx = ox - ax, sy = oy - ay, sz = oz - az;
        const u = (sx * px + sy * py + sz * pz) * inv;
        if (u < -1e-7 || u > 1 + 1e-7) continue;
        const qx = sy * e1z - sz * e1y, qy = sz * e1x - sx * e1z, qz = sx * e1y - sy * e1x;
        const v = (dx * qx + dy * qy + dz * qz) * inv;
        if (v < -1e-7 || u + v > 1 + 1e-7) continue;
        const tt = (e2x * qx + e2y * qy + e2z * qz) * inv;
        if (tt < tMin || tt >= best) continue;
        if (clip && clip[0] * (ox + dx * tt) + clip[1] * (oy + dy * tt) + clip[2] * (oz + dz * tt) + clip[3] > 0) continue;
        best = tt; bestTri = t; bu = u; bv = v;
      }
    } else if (sp + 2 <= _bvhNodes.length) {
      const l = meta[2 * n], r = l + 1;
      const el = entry(l), er = entry(r);
      if (el <= er) {
        if (er !== Infinity) { _bvhNodes[sp] = r; _bvhDist[sp] = er; sp++; }
        if (el !== Infinity) { _bvhNodes[sp] = l; _bvhDist[sp] = el; sp++; }
      } else {
        if (el !== Infinity) { _bvhNodes[sp] = l; _bvhDist[sp] = el; sp++; }
        if (er !== Infinity) { _bvhNodes[sp] = r; _bvhDist[sp] = er; sp++; }
      }
    }
  }
  if (bestTri < 0) return false;
  out[0] = best; out[1] = bestTri; out[2] = bu; out[3] = bv;
  return true;
}

// ============================================================================
// CSS colour parsing
// ============================================================================

let _cssCtx = null;

function cssCtx() {
  if (!_cssCtx) _cssCtx = document.createElement('canvas').getContext('2d');
  return _cssCtx;
}

/** Parse any CSS colour (or an [r,g,b] 0..1 array) to [r,g,b] in 0..1. */
function toRgb(c, fallback) {
  if (Array.isArray(c) || ArrayBuffer.isView(c)) return [clamp01(+c[0]), clamp01(+c[1]), clamp01(+c[2])];
  if (typeof c !== 'string' || !c.trim()) return fallback ? fallback.slice() : [0, 0, 0];
  const ctx = cssCtx();
  ctx.fillStyle = '#000000';
  ctx.fillStyle = c.trim();
  const s = ctx.fillStyle;
  if (s[0] === '#') return hexRgb(s.slice(1));
  const m = s.match(/[\d.]+/g);
  return m ? [m[0] / 255, m[1] / 255, m[2] / 255] : (fallback ? fallback.slice() : [0, 0, 0]);
}

function rgbCss(c, a = 1) {
  return `rgba(${Math.round(c[0] * 255)},${Math.round(c[1] * 255)},${Math.round(c[2] * 255)},${a})`;
}

const luminance = (c) => 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2];

// ============================================================================
// Shaders
// ============================================================================

const GLSL_HEAD = `#version 300 es
precision highp float;
precision highp int;
`;

// Note: vCell is deliberately NOT 'flat' — it is constant over each (de-indexed) triangle anyway, and
// ANGLE/D3D11 emulates GLES provoking-vertex semantics for flat varyings by rewriting index buffers on
// the CPU every draw (measured: ~40 ms/frame for 1.5M triangles).
const VARYINGS = `
out vec3 vEye;
out vec3 vLocal;
out float vScalar;
out float vCell;
out float vAcross;
`;

const MESH_VS = GLSL_HEAD + `
layout(location = 0) in vec3 aPos;
layout(location = 1) in float aScalar;
uniform mat4 uMV;
uniform mat4 uP;
uniform int uMode;
uniform highp sampler2D uCellTex;
uniform int uCellW;
uniform float uPointSize;
${VARYINGS}
void main() {
  vec4 e = uMV * vec4(aPos, 1.0);
  vEye = e.xyz;
  vLocal = aPos;
  vScalar = aScalar;
  vAcross = 0.0;
  float c = 0.0;
  if (uMode == 2) {
    int t = gl_VertexID / 3;
    c = texelFetch(uCellTex, ivec2(t % uCellW, t / uCellW), 0).r;
  }
  vCell = c;
  gl_PointSize = uPointSize;
  gl_Position = uP * e;
}`;

const GLYPH_VS = GLSL_HEAD + `
layout(location = 0) in vec3 aPos;
layout(location = 1) in float aScalar;
layout(location = 2) in vec3 aOffset;
layout(location = 3) in vec3 aVec;
uniform mat4 uMV;
uniform mat4 uP;
uniform float uGlyphScale;
${VARYINGS}
void main() {
  float m = length(aVec);
  bool ok = m > 0.0 && m < 1.0e37;
  vec3 dir = ok ? aVec / m : vec3(1.0, 0.0, 0.0);
  vec3 ref = abs(dir.z) < 0.9 ? vec3(0.0, 0.0, 1.0) : vec3(1.0, 0.0, 0.0);
  vec3 b1 = normalize(cross(ref, dir));
  vec3 b2 = cross(dir, b1);
  float L = ok ? m * uGlyphScale : 0.0;
  vec3 p = aOffset + (dir * aPos.x + b1 * aPos.y + b2 * aPos.z) * L;
  vec4 e = uMV * vec4(p, 1.0);
  vEye = e.xyz;
  vLocal = aOffset;
  vScalar = aScalar;
  vCell = 0.0;
  vAcross = 0.0;
  gl_Position = ok ? uP * e : vec4(2.0, 2.0, 2.0, 1.0);
}`;

// Screen-space expanded line segments (instanced quads) with tube shading.
const LINE_VS = GLSL_HEAD + `
layout(location = 0) in vec2 aCorner;
layout(location = 1) in vec3 aA;
layout(location = 2) in vec3 aB;
layout(location = 3) in float aSA;
layout(location = 4) in float aSB;
layout(location = 5) in float aValid;
uniform mat4 uMV;
uniform mat4 uP;
uniform vec2 uViewport;
uniform float uWidth;
uniform int uOrtho;
uniform float uNear;
${VARYINGS}
void main() {
  vec4 eA = uMV * vec4(aA, 1.0);
  vec4 eB = uMV * vec4(aB, 1.0);
  bool valid = aValid > 0.5;
  if (uOrtho == 0) {
    float zn = -uNear;
    bool inA = eA.z <= zn;
    bool inB = eB.z <= zn;
    if (!inA && !inB) valid = false;
    else if (!inA) eA = mix(eA, eB, (zn - eA.z) / (eB.z - eA.z));
    else if (!inB) eB = mix(eB, eA, (zn - eB.z) / (eA.z - eB.z));
  }
  vec4 cA = uP * eA;
  vec4 cB = uP * eB;
  vec2 half_ = uViewport * 0.5;
  vec2 sA = cA.xy / cA.w * half_;
  vec2 sB = cB.xy / cB.w * half_;
  vec2 dv = sB - sA;
  float len = length(dv);
  vec2 dir = len > 1.0e-6 ? dv / len : vec2(1.0, 0.0);
  vec2 nrm = vec2(-dir.y, dir.x);
  bool isB = aCorner.x > 0.5;
  vec4 c = isB ? cB : cA;
  vec2 off = nrm * aCorner.y * (uWidth * 0.5) + dir * ((isB ? 0.5 : -0.5) * uWidth);
  c.xy += off / half_ * c.w;
  vEye = isB ? eB.xyz : eA.xyz;
  vLocal = isB ? aB : aA;
  vScalar = isB ? aSB : aSA;
  vCell = 0.0;
  vAcross = aCorner.y;
  gl_Position = valid ? c : vec4(2.0, 2.0, 2.0, 1.0);
}`;

const SURF_FS = GLSL_HEAD + `
in vec3 vEye;
in vec3 vLocal;
in float vScalar;
in float vCell;
in float vAcross;
uniform int uMode;      // 0 solid, 1 interpolated scalar, 2 flat cell scalar
uniform int uPrim;      // 0 lit surface, 1 unlit line, 2 round point, 3 tube line
uniform vec4 uColor;
uniform sampler2D uCmap;
uniform vec2 uRange;    // min, 1/(max-min)
uniform float uBands;
uniform vec3 uNanColor;
uniform vec4 uClip;     // plane in object-local coordinates
uniform int uClipOn;
uniform vec4 uTint;     // rgb, amount
uniform int uOrtho;
uniform vec3 uDepth;    // near, 1/log2(far/near), logarithmic?
uniform float uBias;    // relative depth bias (+ = away from camera)
uniform float uSlope;   // slope-scaled offset factor
out vec4 outColor;

vec3 mapScalar(float s) {
  if (isnan(s) || isinf(s) || s < -1.0e37) return uNanColor;
  float t = clamp((s - uRange.x) * uRange.y, 0.0, 1.0);
  if (uBands > 0.5) t = (min(floor(t * uBands), uBands - 1.0) + 0.5) / uBands;
  return texture(uCmap, vec2(t * 0.99609375 + 0.001953125, 0.5)).rgb;
}

void main() {
  vec3 dx = dFdx(vEye);
  vec3 dy = dFdy(vEye);
  float d;
  if (uDepth.z > 0.5) d = log2(max(-vEye.z, uDepth.x) / uDepth.x) * uDepth.y;
  else d = gl_FragCoord.z;
  float slope = fwidth(d);
  if (uClipOn == 1 && dot(uClip.xyz, vLocal) + uClip.w > 0.0) discard;
  vec3 base = uMode == 1 ? mapScalar(vScalar) : (uMode == 2 ? mapScalar(vCell) : uColor.rgb);
  vec3 col = base;
  if (uPrim == 0) {
    vec3 n = normalize(cross(dx, dy));
    vec3 v = uOrtho == 1 ? vec3(0.0, 0.0, 1.0) : normalize(-vEye);
    float ndv = abs(dot(n, v));
    col = base * (0.30 + 0.70 * ndv) + vec3(0.07 * pow(ndv, 32.0));
    d += slope * uSlope;
  } else if (uPrim == 2) {
    vec2 pc = gl_PointCoord * 2.0 - 1.0;
    float r2 = dot(pc, pc);
    if (r2 > 1.0) discard;
    float nz = sqrt(1.0 - r2);
    col = base * (0.45 + 0.55 * nz) + vec3(0.12 * pow(nz, 24.0));
  } else if (uPrim == 3) {
    float a = clamp(abs(vAcross), 0.0, 1.0);
    float nz = sqrt(1.0 - a * a);
    col = base * (0.62 + 0.48 * nz) + vec3(0.10 * pow(nz, 16.0));
  }
  if (uDepth.z > 0.5) d += uBias * 1.442695 * uDepth.y;
  else d += uBias;
  col = mix(col, uTint.rgb, uTint.a);
  gl_FragDepth = clamp(d, 0.0, 1.0);
  outColor = vec4(min(col, vec3(1.0)), uColor.a);
}`;

const BG_VS = `#version 300 es
out vec2 vUv;
void main() {
  vec2 p = vec2(float((gl_VertexID << 1) & 2), float(gl_VertexID & 2));
  vUv = p;
  gl_Position = vec4(p * 2.0 - 1.0, 0.0, 1.0);
}`;

const BG_FS = `#version 300 es
precision highp float;
in vec2 vUv;
uniform vec3 uTop;
uniform vec3 uBottom;
out vec4 outColor;
float hash(vec2 p) { return fract(sin(dot(p, vec2(12.9898, 78.233))) * 43758.5453); }
void main() {
  vec3 c = mix(uBottom, uTop, clamp(vUv.y, 0.0, 1.0));
  c += (hash(gl_FragCoord.xy) - 0.5) / 255.0;
  outColor = vec4(c, 1.0);
}`;

const FS_UNIFORMS = ['uMode', 'uPrim', 'uColor', 'uCmap', 'uRange', 'uBands', 'uNanColor', 'uClip', 'uClipOn', 'uTint', 'uOrtho', 'uDepth', 'uBias', 'uSlope'];

function compileShader(gl, type, src) {
  const sh = gl.createShader(type);
  gl.shaderSource(sh, src);
  gl.compileShader(sh);
  if (!gl.getShaderParameter(sh, gl.COMPILE_STATUS) && !gl.isContextLost()) {
    const log = gl.getShaderInfoLog(sh);
    gl.deleteShader(sh);
    throw new Error('Viewer3D: shader compile failed: ' + log);
  }
  return sh;
}

function makeProgram(gl, vsSrc, fsSrc, uniforms) {
  const p = gl.createProgram();
  const vs = compileShader(gl, gl.VERTEX_SHADER, vsSrc);
  const fs = compileShader(gl, gl.FRAGMENT_SHADER, fsSrc);
  gl.attachShader(p, vs);
  gl.attachShader(p, fs);
  gl.linkProgram(p);
  if (!gl.getProgramParameter(p, gl.LINK_STATUS) && !gl.isContextLost()) {
    throw new Error('Viewer3D: program link failed: ' + gl.getProgramInfoLog(p));
  }
  gl.deleteShader(vs);
  gl.deleteShader(fs);
  const u = {};
  for (const n of uniforms) u[n] = gl.getUniformLocation(p, n);
  return { p, u, frame: -1 };
}

const byDepthDesc = (a, b) => b._sortKey - a._sortKey;

function el(tag, cls) {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  return e;
}

function roundRect(ctx, x, y, w, h, r) {
  ctx.beginPath();
  ctx.moveTo(x + r, y);
  ctx.arcTo(x + w, y, x + w, y + h, r);
  ctx.arcTo(x + w, y + h, x, y + h, r);
  ctx.arcTo(x, y + h, x, y, r);
  ctx.arcTo(x, y, x + w, y, r);
  ctx.closePath();
}

// ============================================================================
// Viewer3D
// ============================================================================

/**
 * WebGL2 3D viewer for CFD geometry, meshes and results.
 *
 * Events (subscribe with {@link Viewer3D#on}):
 *  - 'pick'   (hit|null, PointerEvent) — click without drag
 *  - 'hover'  (hit|null, PointerEvent) — throttled pointer move (only computed while listened to)
 *  - 'camera' (cameraState)            — after a frame in which the camera changed
 */
// interface language (web/js/i18n.js sets globalThis.mfT)
const tt = (s) => (globalThis.mfT ? globalThis.mfT(s) : s);

export class Viewer3D {
  /**
   * @param {HTMLElement} container element the viewer fills (resizes with it)
   * @param {object} [opts]
   * @param {boolean} [opts.antialias=true] MSAA on the default framebuffer
   * @param {number} [opts.maxPixelRatio=2] cap for devicePixelRatio
   * @param {number} [opts.fov=30] vertical field of view in degrees
   * @param {'y'|'z'} [opts.up='y'] turntable up axis
   * @param {'perspective'|'orthographic'} [opts.projection='perspective']
   * @param {string} [opts.colormap='coolwarm']
   * @param {{top:any,bottom:any}|null} [opts.background=null] null = CSS --viewport-top/--viewport-bottom
   * @param {number[]|string|null} [opts.edgeColor=null] null = automatic (dark on light surfaces)
   * @param {number[]} [opts.nanColor]
   * @param {boolean} [opts.showAxes=true]
   * @param {boolean} [opts.interactive=true] mouse/touch camera controls
   * @param {boolean} [opts.autoFit=true] fit the view when the first object is added
   * @param {number} [opts.pickTolerance=6] CSS px tolerance for picking lines/points/glyphs
   * @param {number} [opts.hoverDelay=50] ms throttle for 'hover'
   */
  constructor(container, opts = {}) {
    this._onLang = () => this._invalidate && this._invalidate();
    window.addEventListener('myfoam:lang', this._onLang);
    if (!container || container.nodeType !== 1) throw new TypeError('Viewer3D: container must be an HTMLElement');
    this.container = container;
    this.opts = Object.assign({}, DEFAULT_OPTS, opts);
    this.gl = null;

    this._objects = new Map();
    this._list = [];
    this._transList = [];
    this._markers = new Map();
    this._listeners = new Map();
    this._disposed = false;
    this._lost = false;
    this._raf = 0;
    this._frameId = 0;
    this._curProg = null;
    this._autoFitPending = false;

    this._cmapName = '';
    this._lut = null;
    this._lutCanvas = null;
    this._manualRange = null;
    this._autoRange = null;
    this._rangeDirty = true;
    this._rangeU = [0, 1];
    this._bands = 0;
    this._nanColor = toRgb(this.opts.nanColor, [0.55, 0.55, 0.58]);
    this._edgeColor = this.opts.edgeColor ? toRgb(this.opts.edgeColor) : null;
    this._legend = { title: '', visible: true, format: null };
    this._legendKey = '';
    this._legendLayoutCache = null;
    this._axesKey = '';
    this._themeVer = 0;
    this._clip = null;
    this._highlight = null;
    this._bgOverride = null;
    this._showAxes = this.opts.showAxes !== false;
    this._showBBox = false;
    this._boundsDirty = true;
    this._visBounds = null;
    this._bboxKey = '';

    this._cam = {
      eye: [3, 3, 3], q: [0, 0, 0, 1], dist: 5, pivot: [0, 0, 0],
      fov: Math.min(120, Math.max(5, +this.opts.fov || 30)) * DEG,
      persp: this.opts.projection !== 'orthographic',
      up: this.opts.up === 'z' ? 'z' : 'y',
    };
    this._camVersion = 1;
    this._camEmitted = 1;
    this._R = [1, 0, 0]; this._U = [0, 1, 0]; this._B = [0, 0, 1];
    this._P = new Float32Array(16);
    this._MV = new Float32Array(16);
    this._fr = { W: 1, H: 1, aspect: 1, near: 0.01, far: 100, invLog: 1, persp: true, tanY: 0.27, pixelScale: 1 };
    this._cssW = 0; this._cssH = 0; this._dpr = 1;

    this._drag = null;
    this._touches = new Map();
    this._pinch = null;
    this._hoverTimer = 0;
    this._hoverEvt = null;
    this._hoverWasHit = false;
    this._bvhTimer = 0;
    this._bvhWorker = undefined; // lazily created; null = unavailable
    this._bvhJob = null;
    this._bvhJobId = 0;
    this._pivotTimer = 0;
    this._projBuf = null;
    this._hitOut = [0, 0, 0, 0];
    this._rayO = [0, 0, 0];
    this._rayD = [0, 0, 0];
    this._rayTMin = 0;
    this._stats = { lastFrameMs: 0 };

    this._onPointerDown = this._onPointerDown.bind(this);
    this._onPointerMove = this._onPointerMove.bind(this);
    this._onPointerUp = this._onPointerUp.bind(this);
    this._onPointerLeave = this._onPointerLeave.bind(this);
    this._onWheel = this._onWheel.bind(this);
    this._onDblClick = this._onDblClick.bind(this);
    this._onContextMenu = (e) => e.preventDefault();
    this._onLost = this._onLost.bind(this);
    this._onRestored = this._onRestored.bind(this);
    this._onDpr = this._onDpr.bind(this);
    this._frame = this._frame.bind(this);
    this._doHover = this._doHover.bind(this);

    this._buildDom();
    this._readTheme();
    if (this.opts.background) this._bgOverride = { top: toRgb(this.opts.background.top), bottom: toRgb(this.opts.background.bottom) };
    this.setColormap(this.opts.colormap);
    this._initGL();
    this._bindEvents();
    this._observe();
    this._lookFrom(VIEW_DIRS.iso);
  }

  // --------------------------------------------------------------------------
  // DOM / theme / GL setup
  // --------------------------------------------------------------------------

  _buildDom() {
    const c = this.container;
    if (getComputedStyle(c).position === 'static') c.style.position = 'relative';
    this.root = el('div', 'v3d-root');
    this.canvas = el('canvas', 'v3d-canvas');
    this._markerLayer = el('div', 'v3d-markers');
    this._pivotEl = el('div', 'v3d-pivot v3d-hidden');
    this._axesCanvas = el('canvas', 'v3d-axes');
    this._legendCanvas = el('canvas', 'v3d-legend v3d-hidden');
    this._msgEl = el('div', 'v3d-message v3d-hidden');
    this.root.append(this.canvas, this._markerLayer, this._pivotEl, this._axesCanvas, this._legendCanvas, this._msgEl);
    c.appendChild(this.root);
  }

  _readTheme() {
    const cs = getComputedStyle(this.root);
    const get = (n, d) => (cs.getPropertyValue(n) || '').trim() || d;
    const t = {
      top: toRgb(get('--viewport-top', '#F2EFE9')),
      bottom: toRgb(get('--viewport-bottom', '#E4DFD6')),
      text: get('--text', '#161614'),
      textDim: get('--text-dim', '#57534E'),
      panel: get('--panel', '#FCFBF9'),
      border: get('--border-strong', get('--border', '#C9C2B6')),
      accent: get('--accent', '#0F5C6E'),
      font: get('--font', '"IBM Plex Sans", system-ui, sans-serif'),
      mono: get('--mono', '"IBM Plex Mono", monospace'),
      fsSm: parseFloat(get('--fs-sm', '12')) || 12,
      fsXs: parseFloat(get('--fs-xs', '11')) || 11,
    };
    t.accentRgb = toRgb(t.accent);
    t.textDimRgb = toRgb(t.textDim);
    t.light = luminance([(t.top[0] + t.bottom[0]) / 2, (t.top[1] + t.bottom[1]) / 2, (t.top[2] + t.bottom[2]) / 2]) > 0.5;
    this._theme = t;
    this._themeVer++;
  }

  _initGL() {
    const gl = this.canvas.getContext('webgl2', {
      antialias: this.opts.antialias !== false, alpha: false, depth: true, stencil: false,
      premultipliedAlpha: true, preserveDrawingBuffer: false, powerPreference: 'high-performance',
    });
    if (!gl) {
      this._showMessage('WebGL2 is not available — the 3D view cannot be displayed.');
      this.gl = null;
      return false;
    }
    this.gl = gl;
    if (gl.isContextLost()) return false;
    this._progMesh = makeProgram(gl, MESH_VS, SURF_FS, FS_UNIFORMS.concat(['uMV', 'uP', 'uCellTex', 'uCellW', 'uPointSize']));
    this._progGlyph = makeProgram(gl, GLYPH_VS, SURF_FS, FS_UNIFORMS.concat(['uMV', 'uP', 'uGlyphScale']));
    this._progLine = makeProgram(gl, LINE_VS, SURF_FS, FS_UNIFORMS.concat(['uMV', 'uP', 'uViewport', 'uWidth', 'uNear']));
    this._progBg = makeProgram(gl, BG_VS, BG_FS, ['uTop', 'uBottom']);

    this._maxTex = gl.getParameter(gl.MAX_TEXTURE_SIZE);
    this._maxRb = gl.getParameter(gl.MAX_RENDERBUFFER_SIZE);
    this._maxViewport = gl.getParameter(gl.MAX_VIEWPORT_DIMS);
    this._maxSamples = gl.getParameter(gl.MAX_SAMPLES) || 0;
    this._pointRange = gl.getParameter(gl.ALIASED_POINT_SIZE_RANGE);

    gl.bindVertexArray(null);
    this._cmapTex = gl.createTexture();
    gl.bindTexture(gl.TEXTURE_2D, this._cmapTex);
    gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA8, 256, 1, 0, gl.RGBA, gl.UNSIGNED_BYTE, this._lut);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);

    this._dummyTex = gl.createTexture();
    gl.bindTexture(gl.TEXTURE_2D, this._dummyTex);
    gl.texImage2D(gl.TEXTURE_2D, 0, gl.R32F, 1, 1, 0, gl.RED, gl.FLOAT, new Float32Array([0]));
    this._nearestParams();
    gl.bindTexture(gl.TEXTURE_2D, null);

    this._emptyVao = gl.createVertexArray();
    this._zeroBuf = this._buf(gl.ARRAY_BUFFER, new Float32Array([0]));
    this._oneBuf = this._buf(gl.ARRAY_BUFFER, new Float32Array([1]));
    this._cornerBuf = this._buf(gl.ARRAY_BUFFER, new Float32Array([0, -1, 0, 1, 1, -1, 1, 1]));
    const arrow = buildArrow(12);
    this._arrowBuf = this._buf(gl.ARRAY_BUFFER, arrow);
    this._arrowCount = arrow.length / 3;

    this._bboxPos = new Float32Array(24);
    this._bboxBuf = gl.createBuffer();
    gl.bindBuffer(gl.ARRAY_BUFFER, this._bboxBuf);
    gl.bufferData(gl.ARRAY_BUFFER, this._bboxPos.byteLength, gl.DYNAMIC_DRAW);
    const bidx = new Uint32Array([0, 1, 2, 3, 4, 5, 6, 7, 0, 2, 1, 3, 4, 6, 5, 7, 0, 4, 1, 5, 2, 6, 3, 7]);
    this._bboxIdx = this._buf(gl.ELEMENT_ARRAY_BUFFER, bidx);
    this._bboxVao = this._vao([{ buf: this._bboxBuf, loc: 0, size: 3 }, { buf: null, loc: 1, size: 1, fill: 0 }], this._bboxIdx);
    this._bboxKey = '';

    gl.pixelStorei(gl.UNPACK_ALIGNMENT, 4);
    this._uploadColormap();
    for (const obj of this._list) this._upload(obj);
    return true;
  }

  _nearestParams() {
    const gl = this.gl;
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.NEAREST);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.NEAREST);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
  }

  _bindEvents() {
    const c = this.canvas;
    c.addEventListener('pointerdown', this._onPointerDown);
    c.addEventListener('pointermove', this._onPointerMove);
    c.addEventListener('pointerup', this._onPointerUp);
    c.addEventListener('pointercancel', this._onPointerUp);
    c.addEventListener('pointerleave', this._onPointerLeave);
    c.addEventListener('wheel', this._onWheel, { passive: false });
    c.addEventListener('dblclick', this._onDblClick);
    c.addEventListener('contextmenu', this._onContextMenu);
    c.addEventListener('webglcontextlost', this._onLost);
    c.addEventListener('webglcontextrestored', this._onRestored);
  }

  _observe() {
    this._ro = new ResizeObserver((entries) => {
      const r = entries[entries.length - 1].contentRect;
      this._setSize(r.width, r.height);
    });
    this._ro.observe(this.root);
    const r = this.root.getBoundingClientRect();
    this._setSize(r.width, r.height);
    this._mo = new MutationObserver(() => this.refreshTheme());
    this._mo.observe(document.documentElement, { attributes: true, attributeFilter: ['data-theme', 'class', 'style'] });
    this._watchDpr();
  }

  _watchDpr() {
    if (this._dprMql) this._dprMql.removeEventListener('change', this._onDpr);
    this._dprMql = window.matchMedia(`(resolution: ${window.devicePixelRatio || 1}dppx)`);
    this._dprMql.addEventListener('change', this._onDpr);
  }

  _onDpr() {
    if (this._disposed) return;
    this._watchDpr();
    this._setSize(this._cssW, this._cssH);
  }

  _setSize(w, h) {
    if (this._disposed) return;
    this._cssW = w; this._cssH = h;
    this._dpr = Math.min(window.devicePixelRatio || 1, Math.max(0.5, +this.opts.maxPixelRatio || 2));
    const W = Math.max(1, Math.round(w * this._dpr)), H = Math.max(1, Math.round(h * this._dpr));
    if (this.canvas.width !== W || this.canvas.height !== H) {
      this.canvas.width = W;
      this.canvas.height = H;
    }
    this._legendKey = '';
    this._axesKey = '';
    if (w > 0 && h > 0) this.renderNow();
  }

  _showMessage(text) {
    if (text) { this._msgEl.textContent = text; this._msgEl.classList.remove('v3d-hidden'); }
    else this._msgEl.classList.add('v3d-hidden');
  }

  _onLost(e) {
    e.preventDefault();
    this._lost = true;
    if (this._raf) { cancelAnimationFrame(this._raf); this._raf = 0; }
    for (const obj of this._list) obj.gpu = null;
    console.warn('Viewer3D: WebGL context lost — waiting for restore');
    this._showMessage('Graphics context lost — restoring…');
  }

  _onRestored() {
    this._lost = false;
    this._curProg = null;
    try {
      this._initGL();
      this._showMessage(null);
      console.warn('Viewer3D: WebGL context restored');
      this.requestRender();
    } catch (err) {
      console.error(err);
      this._showMessage('Graphics context could not be restored.');
    }
  }

  // --------------------------------------------------------------------------
  // GL resource helpers
  // --------------------------------------------------------------------------

  _buf(target, data, usage) {
    const gl = this.gl;
    gl.bindVertexArray(null);
    const b = gl.createBuffer();
    gl.bindBuffer(target, b);
    gl.bufferData(target, data, usage || gl.STATIC_DRAW);
    return b;
  }

  /**
   * attribs: [{buf, loc, size, type, stride, offset, divisor, fill}]
   * An entry without a buffer but with `fill` (0 or 1) is bound to a 1-element constant buffer with a
   * huge instance divisor, so every vertex/instance reads element 0. Never leave a shader-used
   * attribute disabled: ANGLE/D3D11 expands "current value" attributes per vertex on every draw
   * (measured ~500 ms/frame for a 4.5M-vertex draw).
   */
  _vao(attribs, elemBuf) {
    const gl = this.gl;
    const v = gl.createVertexArray();
    gl.bindVertexArray(v);
    for (const a of attribs) {
      if (a.buf) {
        gl.bindBuffer(gl.ARRAY_BUFFER, a.buf);
        gl.enableVertexAttribArray(a.loc);
        gl.vertexAttribPointer(a.loc, a.size, a.type || gl.FLOAT, false, a.stride || 0, a.offset || 0);
        if (a.divisor) gl.vertexAttribDivisor(a.loc, a.divisor);
      } else if (a.fill !== undefined) {
        gl.bindBuffer(gl.ARRAY_BUFFER, a.fill ? this._oneBuf : this._zeroBuf);
        gl.enableVertexAttribArray(a.loc);
        gl.vertexAttribPointer(a.loc, 1, gl.FLOAT, false, 0, 0);
        gl.vertexAttribDivisor(a.loc, 0x40000000);
      }
    }
    if (elemBuf) gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, elemBuf);
    gl.bindVertexArray(null);
    gl.bindBuffer(gl.ARRAY_BUFFER, null);
    return v;
  }

  _del(r) {
    const gl = this.gl;
    if (!r || !gl) return;
    if (r instanceof WebGLBuffer) gl.deleteBuffer(r);
    else if (r instanceof WebGLVertexArrayObject) gl.deleteVertexArray(r);
    else if (r instanceof WebGLTexture) gl.deleteTexture(r);
  }

  _freeGpu(g) {
    if (!g || !this.gl || this._lost) return;
    for (const k in g) this._del(g[k]);
  }

  _uploadColormap() {
    const gl = this.gl;
    if (!gl || this._lost || !this._cmapTex) return;
    gl.activeTexture(gl.TEXTURE2);
    gl.bindTexture(gl.TEXTURE_2D, this._cmapTex);
    gl.texSubImage2D(gl.TEXTURE_2D, 0, 0, 0, 256, 1, gl.RGBA, gl.UNSIGNED_BYTE, this._lut);
    gl.bindTexture(gl.TEXTURE_2D, null);
    gl.activeTexture(gl.TEXTURE0);
  }

  // --------------------------------------------------------------------------
  // Object management
  // --------------------------------------------------------------------------

  _newObject(id, kind, o) {
    if (id === undefined || id === null || id === '') throw new TypeError('Viewer3D: object id required');
    return {
      id: String(id), kind,
      name: o.name !== undefined ? String(o.name) : String(id),
      group: o.group !== undefined && o.group !== null ? String(o.group) : null,
      visible: o.visible !== false,
      pickable: o.pickable !== false,
      clip: o.clip !== false,
      opacity: clamp01(o.opacity === undefined ? 1 : +o.opacity),
      color: toRgb(o.color, DEFAULT_COLORS[kind]),
      colorBy: COLOR_BY.includes(o.colorBy) ? o.colorBy : 'auto',
      gpu: null, bvh: null,
      rangeP: null, rangeC: null,
      _sortKey: 0,
    };
  }

  _insert(obj) {
    const old = this._objects.get(obj.id);
    if (old) {
      this._freeGpu(old.gpu);
      const i = this._list.indexOf(old);
      this._list[i] = obj;
    } else {
      this._list.push(obj);
    }
    if (this.opts.autoFit && this._objects.size === 0) this._autoFitPending = true;
    this._objects.set(obj.id, obj);
    this._upload(obj);
    this._invalidate();
    if (obj.kind === 'mesh') this._scheduleBVH();
  }

  _upload(obj) {
    if (!this.gl || this._lost) return;
    if (obj.kind === 'mesh') this._uploadMesh(obj);
    else if (obj.kind === 'lines') this._uploadLines(obj);
    else if (obj.kind === 'points') this._uploadPoints(obj);
    else if (obj.kind === 'glyphs') this._uploadGlyphs(obj);
  }

  _invalidate() {
    this._rangeDirty = true;
    this._boundsDirty = true;
    this.requestRender();
  }

  _get(id) {
    const o = this._objects.get(String(id));
    if (!o) throw new Error(`Viewer3D: no object with id '${id}'`);
    return o;
  }

  /**
   * Add (or replace) a triangle mesh.
   * @param {string} id unique id (re-adding the same id replaces the object)
   * @param {object} o
   * @param {Float32Array} o.positions xyz per vertex
   * @param {Uint32Array|null} [o.indices] triangle list; null = non-indexed triangle soup
   * @param {Float32Array} [o.pointScalars] one value per vertex (smooth colouring)
   * @param {Float32Array} [o.cellScalars] one value per triangle (flat colouring)
   * @param {Uint32Array} [o.edges] vertex-index pairs of polygon edges for the edge overlay
   * @param {number[]|string} [o.color] solid colour
   * @param {number} [o.opacity=1]
   * @param {boolean} [o.visible=true]
   * @param {string} [o.name]
   * @param {boolean} [o.pickable=true]
   * @param {boolean} [o.clip=true] false = ignore the clip plane
   * @param {'surface'|'surfaceEdges'|'wireframe'|'points'} [o.representation='surface']
   * @param {'solid'|'point'|'cell'|'auto'} [o.colorBy='auto']
   * @param {string} [o.group]
   * @param {number[]|string} [o.edgeColor] per-object edge colour
   * @param {number} [o.pointSize=4] CSS px, for the 'points' representation
   * @returns {Viewer3D}
   */
  addMesh(id, o = {}) {
    const positions = toF32(o.positions, 'positions');
    if (!positions || positions.length < 3) throw new Error('Viewer3D.addMesh: positions required');
    const nV = (positions.length / 3) | 0;
    const indices = toU32(o.indices, 'indices');
    if (indices) {
      if (indices.length % 3) throw new Error('Viewer3D.addMesh: indices length must be a multiple of 3');
      checkIndexRange(indices, nV, 'indices');
    }
    const nT = indices ? indices.length / 3 : (nV / 3) | 0;
    const obj = this._newObject(id, 'mesh', o);
    const ps = toF32(o.pointScalars, 'pointScalars');
    const cs = toF32(o.cellScalars, 'cellScalars');
    if (ps && ps.length !== nV) throw new Error(`Viewer3D.addMesh: pointScalars has ${ps.length} values, expected ${nV}`);
    if (cs && cs.length !== nT) throw new Error(`Viewer3D.addMesh: cellScalars has ${cs.length} values, expected ${nT}`);
    const edges = toU32(o.edges, 'edges');
    if (edges) {
      if (edges.length % 2) throw new Error('Viewer3D.addMesh: edges length must be even');
      checkIndexRange(edges, nV, 'edges');
    }
    const sp = ps ? sanitizeScalars(ps) : null;
    const sc = cs ? sanitizeScalars(cs) : null;
    obj.src = {
      positions, indices, nV, nT, edges,
      pointScalars: sp ? sp.data : null,
      cellScalars: sc ? sc.data : null,
    };
    obj.rangeP = sp ? sp.range : null;
    obj.rangeC = sc ? sc.range : null;
    obj.representation = REPRESENTATIONS.includes(o.representation) ? o.representation : 'surface';
    obj.edgeColor = o.edgeColor ? toRgb(o.edgeColor) : null;
    obj.pointSize = +o.pointSize > 0 ? +o.pointSize : 4;
    obj.bounds = computeBounds(positions, nV);
    obj.center = boundsCenter(obj.bounds);
    this._insert(obj);
    return this;
  }

  /**
   * Add (or replace) a set of line segments / polylines (e.g. streamlines), drawn as
   * screen-space ribbons with tube shading.
   * @param {string} id
   * @param {object} o
   * @param {Float32Array} o.positions xyz per vertex
   * @param {Uint32Array|null} [o.indices] vertex-index pairs; null = consecutive pairs (0-1, 2-3, …)
   * @param {Uint32Array} [o.polylines] polyline offsets into the vertex list ([0, n0, n0+n1, …]; the
   *   final vertex count may be omitted). Takes precedence over indices.
   * @param {Float32Array} [o.scalars] per-vertex scalars
   * @param {number[]|string} [o.color]
   * @param {number} [o.width=1] CSS px
   * @param {boolean} [o.visible=true]
   * @param {string} [o.name]
   * @param {string} [o.group]
   * @param {number} [o.opacity=1]
   * @param {boolean} [o.clip=true]
   * @param {boolean} [o.pickable=true]
   * @param {'solid'|'point'|'auto'} [o.colorBy='auto']
   * @returns {Viewer3D}
   */
  addLines(id, o = {}) {
    const positions = toF32(o.positions, 'positions');
    if (!positions || positions.length < 6) throw new Error('Viewer3D.addLines: at least two vertices required');
    const nV = (positions.length / 3) | 0;
    const indices = o.polylines ? null : toU32(o.indices, 'indices');
    if (indices) {
      if (indices.length % 2) throw new Error('Viewer3D.addLines: indices length must be even');
      checkIndexRange(indices, nV, 'indices');
    }
    let polylines = toU32(o.polylines, 'polylines');
    if (polylines) {
      if (!polylines.length || polylines[polylines.length - 1] !== nV) {
        const p2 = new Uint32Array(polylines.length + 1);
        p2.set(polylines);
        p2[polylines.length] = nV;
        polylines = p2;
      }
      if (polylines[0] !== 0) { const p2 = new Uint32Array(polylines.length + 1); p2.set(polylines, 1); polylines = p2; }
      for (let i = 1; i < polylines.length; i++) {
        if (polylines[i] < polylines[i - 1] || polylines[i] > nV) throw new Error('Viewer3D.addLines: polylines offsets must be increasing and <= vertex count');
      }
    }
    const sc = toF32(o.scalars !== undefined ? o.scalars : o.pointScalars, 'scalars');
    if (sc && sc.length !== nV) throw new Error(`Viewer3D.addLines: scalars has ${sc.length} values, expected ${nV}`);
    const obj = this._newObject(id, 'lines', o);
    const s = sc ? sanitizeScalars(sc) : null;
    obj.src = { positions, indices, polylines, nV, pointScalars: s ? s.data : null, cellScalars: null };
    obj.rangeP = s ? s.range : null;
    obj.width = +o.width > 0 ? +o.width : 1;
    obj.bounds = computeBounds(positions, nV);
    obj.center = boundsCenter(obj.bounds);
    this._insert(obj);
    return this;
  }

  /**
   * Add (or replace) a point cloud (round, shaded sprites).
   * @param {string} id
   * @param {object} o
   * @param {Float32Array} o.positions
   * @param {Float32Array} [o.scalars]
   * @param {number[]|string} [o.color]
   * @param {number} [o.size=6] CSS px
   * @param {boolean} [o.visible=true]
   * @param {string} [o.name]
   * @param {string} [o.group]
   * @param {number} [o.opacity=1]
   * @param {boolean} [o.clip=true]
   * @param {boolean} [o.pickable=true]
   * @returns {Viewer3D}
   */
  addPoints(id, o = {}) {
    const positions = toF32(o.positions, 'positions');
    if (!positions || positions.length < 3) throw new Error('Viewer3D.addPoints: positions required');
    const nV = (positions.length / 3) | 0;
    const sc = toF32(o.scalars !== undefined ? o.scalars : o.pointScalars, 'scalars');
    if (sc && sc.length !== nV) throw new Error(`Viewer3D.addPoints: scalars has ${sc.length} values, expected ${nV}`);
    const obj = this._newObject(id, 'points', o);
    const s = sc ? sanitizeScalars(sc) : null;
    obj.src = { positions, nV, pointScalars: s ? s.data : null, cellScalars: null };
    obj.rangeP = s ? s.range : null;
    obj.size = +o.size > 0 ? +o.size : 6;
    obj.bounds = computeBounds(positions, nV);
    obj.center = boundsCenter(obj.bounds);
    this._insert(obj);
    return this;
  }

  /**
   * Add (or replace) instanced 3D arrow glyphs.
   * @param {string} id
   * @param {object} o
   * @param {Float32Array} o.positions arrow base points
   * @param {Float32Array} o.vectors one xyz vector per point
   * @param {Float32Array} [o.scalars] colouring scalars (default |vector|)
   * @param {number} [o.scale=1] world length of the arrow with the largest |vector|
   * @param {number[]|string} [o.color]
   * @param {boolean} [o.visible=true]
   * @param {string} [o.name]
   * @param {string} [o.group]
   * @param {number} [o.opacity=1]
   * @param {boolean} [o.clip=true] glyphs are clipped whole, by their base point
   * @param {boolean} [o.pickable=true]
   * @param {'solid'|'point'|'auto'} [o.colorBy='auto']
   * @returns {Viewer3D}
   */
  addGlyphs(id, o = {}) {
    const positions = toF32(o.positions, 'positions');
    const vectors = toF32(o.vectors, 'vectors');
    if (!positions || !vectors) throw new Error('Viewer3D.addGlyphs: positions and vectors required');
    const n = (positions.length / 3) | 0;
    if (vectors.length < n * 3) throw new Error('Viewer3D.addGlyphs: vectors must have 3 components per position');
    let sc = toF32(o.scalars !== undefined ? o.scalars : o.pointScalars, 'scalars');
    let maxMag = 0;
    const mags = new Float32Array(n);
    for (let i = 0; i < n; i++) {
      const m = Math.hypot(vectors[3 * i], vectors[3 * i + 1], vectors[3 * i + 2]);
      mags[i] = m;
      if (m > maxMag && m < Infinity) maxMag = m;
    }
    if (sc && sc.length !== n) throw new Error(`Viewer3D.addGlyphs: scalars has ${sc.length} values, expected ${n}`);
    if (!sc) sc = mags;
    const obj = this._newObject(id, 'glyphs', o);
    const s = sanitizeScalars(sc);
    obj.src = { positions, vectors, nV: n, pointScalars: s.data, cellScalars: null, maxMag };
    obj.rangeP = s.range;
    obj.scale = +o.scale > 0 ? +o.scale : 1;
    const b = computeBounds(positions, n);
    const sc2 = obj.scale;
    obj.bounds = { min: [b.min[0] - sc2, b.min[1] - sc2, b.min[2] - sc2], max: [b.max[0] + sc2, b.max[1] + sc2, b.max[2] + sc2] };
    obj.center = boundsCenter(b);
    this._insert(obj);
    return this;
  }

  _uploadMesh(obj) {
    const gl = this.gl, s = obj.src;
    const g = obj.gpu = {};
    g.pos = this._buf(gl.ARRAY_BUFFER, relativePositions(s.positions, obj.center, s.nV));
    g.scal = s.pointScalars ? this._buf(gl.ARRAY_BUFFER, s.pointScalars) : null;
    g.idx = s.indices ? this._buf(gl.ELEMENT_ARRAY_BUFFER, s.indices) : null;
    g.edges = s.edges ? this._buf(gl.ELEMENT_ARRAY_BUFFER, s.edges) : null;
    g.nEdges = s.edges ? s.edges.length : 0;
    this._meshVaos(obj);
  }

  _meshVaos(obj) {
    const g = obj.gpu;
    for (const k of ['vaoTri', 'vaoArr', 'vaoEdges', 'vaoDe']) { this._del(g[k]); g[k] = null; }
    const base = [{ buf: g.pos, loc: 0, size: 3 }, { buf: g.scal, loc: 1, size: 1, fill: 0 }];
    g.vaoArr = this._vao(base, null);
    if (g.idx) g.vaoTri = this._vao(base, g.idx);
    if (g.edges) g.vaoEdges = this._vao(base, g.edges);
    if (g.deidx) g.vaoDe = this._vao([{ buf: g.deidx, loc: 0, size: 3 }, { buf: null, loc: 1, size: 1, fill: 0 }], null);
  }

  /** Make sure the edge overlay buffers exist (given polygon edges, else unique triangle edges). */
  _ensureEdges(obj) {
    const g = obj.gpu, s = obj.src;
    if (g.vaoEdges) return true;
    if (!s.nT) return false;
    const e = s.indices ? triangleEdges(s.indices, s.nV, false) : soupEdges(s.nT);
    g.edges = this._buf(this.gl.ELEMENT_ARRAY_BUFFER, e);
    g.nEdges = e.length;
    g.vaoEdges = this._vao([{ buf: g.pos, loc: 0, size: 3 }, { buf: g.scal, loc: 1, size: 1, fill: 0 }], g.edges);
    return true;
  }

  /** Cell-scalar texture (+ de-indexed positions for indexed meshes). */
  _ensureCell(obj) {
    const gl = this.gl, s = obj.src, g = obj.gpu;
    if (!s.cellScalars || !s.nT) return false;
    if (!g.cellTex) {
      const W = Math.min(this._maxTex, 4096), H = Math.ceil(s.nT / W);
      if (H > this._maxTex) return false;
      g.cellTex = gl.createTexture();
      gl.activeTexture(gl.TEXTURE2); // scratch unit: never disturb the colormap on unit 0 mid-frame
      gl.bindTexture(gl.TEXTURE_2D, g.cellTex);
      gl.texStorage2D(gl.TEXTURE_2D, 1, gl.R32F, W, H);
      this._nearestParams();
      gl.activeTexture(gl.TEXTURE0);
      g.cellW = W;
      g.cellH = H;
      this._writeCellTex(obj);
    }
    if (s.indices && !g.deidx) {
      const idx = s.indices, p = s.positions, c = obj.center, n = s.nT * 3;
      const out = new Float32Array(n * 3);
      for (let i = 0; i < n; i++) {
        const v = idx[i] * 3, o = i * 3;
        out[o] = p[v] - c[0]; out[o + 1] = p[v + 1] - c[1]; out[o + 2] = p[v + 2] - c[2];
      }
      g.deidx = this._buf(gl.ARRAY_BUFFER, out);
      g.vaoDe = this._vao([{ buf: g.deidx, loc: 0, size: 3 }, { buf: null, loc: 1, size: 1, fill: 0 }], null);
    }
    return true;
  }

  _writeCellTex(obj) {
    const gl = this.gl, s = obj.src, g = obj.gpu, W = g.cellW, T = s.nT, data = s.cellScalars;
    gl.activeTexture(gl.TEXTURE2);
    gl.bindTexture(gl.TEXTURE_2D, g.cellTex);
    const full = Math.floor(T / W);
    if (full > 0) gl.texSubImage2D(gl.TEXTURE_2D, 0, 0, 0, W, full, gl.RED, gl.FLOAT, data.subarray(0, full * W));
    const rest = T - full * W;
    if (rest > 0) gl.texSubImage2D(gl.TEXTURE_2D, 0, 0, full, rest, 1, gl.RED, gl.FLOAT, data.subarray(full * W, T));
    gl.bindTexture(gl.TEXTURE_2D, null);
    gl.activeTexture(gl.TEXTURE0);
  }

  /** Boundary (open) edges of a mesh, used for the highlight outline. */
  _ensureOutline(obj) {
    const g = obj.gpu, s = obj.src;
    if (g.outlineDone) return g.vaoOutline ? g.nOutline : 0;
    g.outlineDone = true;
    if (!s.indices) return 0;
    const e = triangleEdges(s.indices, s.nV, true);
    const nSeg = e.length / 2;
    if (!nSeg) return 0;
    const p = s.positions, c = obj.center, out = new Float32Array(nSeg * 6);
    for (let i = 0; i < e.length; i++) {
      const v = e[i] * 3;
      out[3 * i] = p[v] - c[0]; out[3 * i + 1] = p[v + 1] - c[1]; out[3 * i + 2] = p[v + 2] - c[2];
    }
    g.outlinePos = this._buf(this.gl.ARRAY_BUFFER, out);
    g.vaoOutline = this._lineVao(g.outlinePos, 24, 12, null, 0, 0, null);
    g.nOutline = nSeg;
    return nSeg;
  }

  _lineVao(posBuf, stride, offB, scalBuf, sStride, sOffB, validBuf) {
    const gl = this.gl;
    const a = [
      { buf: this._cornerBuf, loc: 0, size: 2 },
      { buf: posBuf, loc: 1, size: 3, stride, offset: 0, divisor: 1 },
      { buf: posBuf, loc: 2, size: 3, stride, offset: offB, divisor: 1 },
    ];
    a.push({ buf: scalBuf, loc: 3, size: 1, stride: sStride, offset: 0, divisor: 1, fill: 0 });
    a.push({ buf: scalBuf, loc: 4, size: 1, stride: sStride, offset: sOffB, divisor: 1, fill: 0 });
    a.push({ buf: validBuf, loc: 5, size: 1, type: gl.UNSIGNED_BYTE, stride: 1, offset: 0, divisor: 1, fill: 1 });
    return this._vao(a, null);
  }

  _uploadLines(obj) {
    const gl = this.gl, s = obj.src;
    const g = obj.gpu = {};
    const c = obj.center, p = s.positions;
    if (s.polylines) {
      g.mode = 'strip';
      g.pos = this._buf(gl.ARRAY_BUFFER, relativePositions(p, c, s.nV));
      const valid = new Uint8Array(s.nV);
      const pl = s.polylines;
      for (let k = 0; k + 1 < pl.length; k++) for (let i = pl[k]; i + 1 < pl[k + 1]; i++) valid[i] = 1;
      g.valid = this._buf(gl.ARRAY_BUFFER, valid);
      g.count = s.nV - 1;
    } else if (s.indices) {
      g.mode = 'pairs';
      const idx = s.indices, out = new Float32Array(idx.length * 3);
      for (let i = 0; i < idx.length; i++) {
        const v = idx[i] * 3;
        out[3 * i] = p[v] - c[0]; out[3 * i + 1] = p[v + 1] - c[1]; out[3 * i + 2] = p[v + 2] - c[2];
      }
      g.pos = this._buf(gl.ARRAY_BUFFER, out);
      g.count = idx.length / 2;
    } else {
      g.mode = 'pairs';
      g.pos = this._buf(gl.ARRAY_BUFFER, relativePositions(p, c, s.nV));
      g.count = (s.nV / 2) | 0;
    }
    this._linesScalars(obj);
  }

  _linesScalars(obj) {
    const gl = this.gl, s = obj.src, g = obj.gpu;
    this._del(g.scal); g.scal = null;
    this._del(g.vao);
    if (s.pointScalars) {
      let data = s.pointScalars;
      if (g.mode === 'pairs' && s.indices) {
        const idx = s.indices;
        data = new Float32Array(idx.length);
        for (let i = 0; i < idx.length; i++) data[i] = s.pointScalars[idx[i]];
      }
      g.scal = this._buf(gl.ARRAY_BUFFER, data);
    }
    g.vao = g.mode === 'strip'
      ? this._lineVao(g.pos, 12, 12, g.scal, 4, 4, g.valid)
      : this._lineVao(g.pos, 24, 12, g.scal, 8, 4, null);
  }

  _uploadPoints(obj) {
    const gl = this.gl, s = obj.src;
    const g = obj.gpu = {};
    g.pos = this._buf(gl.ARRAY_BUFFER, relativePositions(s.positions, obj.center, s.nV));
    g.scal = s.pointScalars ? this._buf(gl.ARRAY_BUFFER, s.pointScalars) : null;
    g.vao = this._vao([{ buf: g.pos, loc: 0, size: 3 }, { buf: g.scal, loc: 1, size: 1, fill: 0 }], null);
  }

  _uploadGlyphs(obj) {
    const gl = this.gl, s = obj.src;
    const g = obj.gpu = {};
    g.off = this._buf(gl.ARRAY_BUFFER, relativePositions(s.positions, obj.center, s.nV));
    g.vec = this._buf(gl.ARRAY_BUFFER, s.vectors.length === s.nV * 3 ? s.vectors : s.vectors.subarray(0, s.nV * 3));
    g.scal = this._buf(gl.ARRAY_BUFFER, s.pointScalars);
    g.vao = this._glyphVao(g);
  }

  _glyphVao(g) {
    return this._vao([
      { buf: this._arrowBuf, loc: 0, size: 3 },
      { buf: g.scal, loc: 1, size: 1, divisor: 1 },
      { buf: g.off, loc: 2, size: 3, divisor: 1 },
      { buf: g.vec, loc: 3, size: 3, divisor: 1 },
    ], null);
  }

  /**
   * Remove an object.
   * @param {string} id
   * @returns {boolean} true if it existed
   */
  remove(id) {
    const obj = this._objects.get(String(id));
    if (!obj) return false;
    this._freeGpu(obj.gpu);
    obj.gpu = null;
    this._objects.delete(obj.id);
    this._list.splice(this._list.indexOf(obj), 1);
    if (this._highlight === obj.id) this._highlight = null;
    this._invalidate();
    return true;
  }

  /**
   * Remove all objects, or only those of one group. Markers are kept (see clearMarkers()).
   * @param {string} [group]
   */
  clear(group) {
    for (const obj of this._list.slice()) if (group === undefined || group === null || obj.group === group) this.remove(obj.id);
  }

  /** @param {string} id @returns {boolean} */
  has(id) {
    return this._objects.has(String(id));
  }

  /**
   * Information about an object (copies; mutating the result has no effect).
   * @param {string} id
   * @returns {object|null} { id, kind, name, group, visible, opacity, color, representation, colorBy,
   *   activeColorBy, bounds, vertexCount, triangleCount, scalarRange, pickable, clip }
   */
  get(id) {
    const obj = this._objects.get(String(id));
    if (!obj) return null;
    const mode = this._colorMode(obj);
    return {
      id: obj.id, kind: obj.kind, name: obj.name, group: obj.group,
      visible: obj.visible, opacity: obj.opacity, color: obj.color.slice(),
      representation: obj.representation || null,
      colorBy: obj.colorBy, activeColorBy: mode,
      bounds: { min: obj.bounds.min.slice(), max: obj.bounds.max.slice() },
      vertexCount: obj.src.nV, triangleCount: obj.src.nT || 0,
      scalarRange: mode === 'point' ? (obj.rangeP ? obj.rangeP.slice() : null) : mode === 'cell' ? (obj.rangeC ? obj.rangeC.slice() : null) : null,
      pickable: obj.pickable, clip: obj.clip,
    };
  }

  /**
   * Ids of all objects (optionally of one group), in insertion order.
   * @param {string} [group]
   * @returns {string[]}
   */
  ids(group) {
    return this._list.filter((o) => group === undefined || o.group === group).map((o) => o.id);
  }

  /** @param {string} id @param {boolean} visible */
  setVisible(id, visible) {
    const obj = this._get(id);
    if (obj.visible === !!visible) return;
    obj.visible = !!visible;
    this._invalidate();
  }

  /**
   * Show or hide every object of a group.
   * @param {string} group
   * @param {boolean} visible
   */
  setGroupVisible(group, visible) {
    for (const obj of this._list) if (obj.group === group) obj.visible = !!visible;
    this._invalidate();
  }

  /** @param {string} id @param {number} a 0..1 */
  setOpacity(id, a) {
    this._get(id).opacity = clamp01(+a);
    this.requestRender();
  }

  /** @param {string} id @param {number[]|string} rgb [r,g,b] 0..1 or any CSS colour */
  setColor(id, rgb) {
    const obj = this._get(id);
    obj.color = toRgb(rgb, obj.color);
    this.requestRender();
  }

  /**
   * Per-object edge colour (null = automatic / global).
   * @param {string} id
   * @param {number[]|string|null} rgb
   */
  setEdgeColor(id, rgb) {
    if (id === null || id === undefined) { this._edgeColor = rgb ? toRgb(rgb) : null; this.requestRender(); return; }
    this._get(id).edgeColor = rgb ? toRgb(rgb) : null;
    this.requestRender();
  }

  /** @param {string} id @param {'surface'|'surfaceEdges'|'wireframe'|'points'} rep */
  setRepresentation(id, rep) {
    const obj = this._get(id);
    if (!REPRESENTATIONS.includes(rep)) throw new Error(`Viewer3D: unknown representation '${rep}'`);
    if (obj.kind !== 'mesh') return;
    obj.representation = rep;
    this.requestRender();
  }

  /** @param {string} id @param {'solid'|'point'|'cell'|'auto'} mode */
  setColorBy(id, mode) {
    const obj = this._get(id);
    if (!COLOR_BY.includes(mode)) throw new Error(`Viewer3D: unknown colorBy '${mode}'`);
    obj.colorBy = mode;
    this._invalidate();
  }

  /** Line width in CSS px. @param {string} id @param {number} w */
  setLineWidth(id, w) {
    const obj = this._get(id);
    obj.width = Math.max(0.5, +w || 1);
    this.requestRender();
  }

  /** Point size in CSS px (points objects, or meshes in 'points' representation). */
  setPointSize(id, size) {
    const obj = this._get(id);
    if (obj.kind === 'points') obj.size = Math.max(1, +size || 1); else obj.pointSize = Math.max(1, +size || 1);
    this.requestRender();
  }

  /** World length of the largest glyph arrow. @param {string} id @param {number} scale */
  setGlyphScale(id, scale) {
    const obj = this._get(id);
    if (obj.kind !== 'glyphs' || !(+scale > 0)) return;
    const b = computeBounds(obj.src.positions, obj.src.nV), s = +scale;
    obj.scale = s;
    obj.bounds = { min: [b.min[0] - s, b.min[1] - s, b.min[2] - s], max: [b.max[0] + s, b.max[1] + s, b.max[2] + s] };
    this._invalidate();
  }

  /** Whether the object is affected by the clip plane. @param {string} id @param {boolean} on */
  setClipping(id, on) {
    this._get(id).clip = !!on;
    this.requestRender();
  }

  /**
   * Replace scalar data without re-uploading geometry.
   * Meshes: { pointScalars, cellScalars } (null removes, undefined keeps).
   * Lines/points/glyphs: { scalars } (alias pointScalars).
   * @param {string} id
   * @param {{pointScalars?:Float32Array|null, cellScalars?:Float32Array|null, scalars?:Float32Array|null}} d
   */
  updateScalars(id, d = {}) {
    const obj = this._get(id), s = obj.src, gl = this.gl;
    const live = gl && !this._lost && obj.gpu;
    let ps = d.pointScalars !== undefined ? d.pointScalars : d.scalars;
    if (ps !== undefined) {
      ps = toF32(ps, 'pointScalars');
      if (ps && ps.length !== s.nV) throw new Error(`Viewer3D.updateScalars: expected ${s.nV} point values, got ${ps.length}`);
      if (obj.kind === 'glyphs' && !ps) {
        const n = s.nV, v = s.vectors;
        ps = new Float32Array(n);
        for (let i = 0; i < n; i++) ps[i] = Math.hypot(v[3 * i], v[3 * i + 1], v[3 * i + 2]);
      }
      const san = ps ? sanitizeScalars(ps) : null;
      const had = !!s.pointScalars;
      s.pointScalars = san ? san.data : null;
      obj.rangeP = san ? san.range : null;
      if (live) {
        const g = obj.gpu;
        if (obj.kind === 'lines') this._linesScalars(obj);
        else if (san && had && g.scal) {
          gl.bindBuffer(gl.ARRAY_BUFFER, g.scal);
          gl.bufferSubData(gl.ARRAY_BUFFER, 0, s.pointScalars);
          gl.bindBuffer(gl.ARRAY_BUFFER, null);
        } else {
          this._del(g.scal);
          g.scal = s.pointScalars ? this._buf(gl.ARRAY_BUFFER, s.pointScalars) : null;
          if (obj.kind === 'mesh') this._meshVaos(obj); // VAOs reference the scalar buffer
          else if (obj.kind === 'points') { this._del(g.vao); g.vao = this._vao([{ buf: g.pos, loc: 0, size: 3 }, { buf: g.scal, loc: 1, size: 1, fill: 0 }], null); }
          else if (obj.kind === 'glyphs') { this._del(g.vao); g.vao = this._glyphVao(g); }
        }
      }
    }
    if (d.cellScalars !== undefined && obj.kind === 'mesh') {
      const cs = toF32(d.cellScalars, 'cellScalars');
      if (cs && cs.length !== s.nT) throw new Error(`Viewer3D.updateScalars: expected ${s.nT} cell values, got ${cs.length}`);
      const san = cs ? sanitizeScalars(cs) : null;
      s.cellScalars = san ? san.data : null;
      obj.rangeC = san ? san.range : null;
      if (live && obj.gpu.cellTex) {
        if (s.cellScalars) this._writeCellTex(obj);
        else { this._del(obj.gpu.cellTex); obj.gpu.cellTex = null; }
      }
    }
    this._invalidate();
  }

  /**
   * Tint the object and outline its open boundary (e.g. a selected boundary patch).
   * @param {string|null} id
   */
  highlight(id) {
    const v = id === null || id === undefined ? null : String(id);
    if (v === this._highlight) return;
    this._highlight = v;
    this.requestRender();
  }

  // --------------------------------------------------------------------------
  // Colouring
  // --------------------------------------------------------------------------

  /**
   * Select the colormap: viridis, turbo, jet, coolwarm, plasma, inferno, magma, grayscale, blueRed
   * (append '_r' for reversed).
   * @param {string} name
   */
  setColormap(name) {
    const lut = buildColormap(name);
    this._cmapName = String(name);
    this._lut = lut;
    const c = this._lutCanvas || (this._lutCanvas = document.createElement('canvas'));
    c.width = 1; c.height = 256;
    const ctx = c.getContext('2d');
    const img = ctx.createImageData(1, 256);
    for (let i = 0; i < 256; i++) {
      const s = (255 - i) * 4;
      img.data[i * 4] = lut[s]; img.data[i * 4 + 1] = lut[s + 1]; img.data[i * 4 + 2] = lut[s + 2]; img.data[i * 4 + 3] = 255;
    }
    ctx.putImageData(img, 0, 0);
    this._uploadColormap();
    this._legendKey = '';
    this.requestRender();
  }

  /** @returns {string} current colormap name */
  getColormap() {
    return this._cmapName;
  }

  /**
   * Global scalar range for all scalar-coloured objects. setScalarRange(null) = automatic.
   * @param {number|null} min
   * @param {number} [max]
   */
  setScalarRange(min, max) {
    if (min === null || min === undefined || !Number.isFinite(+min) || !Number.isFinite(+max)) this._manualRange = null;
    else this._manualRange = +min <= +max ? [+min, +max] : [+max, +min];
    this._legendKey = '';
    this.requestRender();
  }

  /**
   * Range of the active scalar data of visible objects.
   * @returns {number[]|null} [min, max], or null if no visible object is coloured by scalars
   */
  getAutoRange() {
    if (this._rangeDirty) {
      let lo = Infinity, hi = -Infinity;
      for (const obj of this._list) {
        if (!obj.visible) continue;
        const m = this._colorMode(obj);
        const r = m === 'point' ? obj.rangeP : m === 'cell' ? obj.rangeC : null;
        if (r) { if (r[0] < lo) lo = r[0]; if (r[1] > hi) hi = r[1]; }
      }
      this._autoRange = lo <= hi ? [lo, hi] : null;
      this._rangeDirty = false;
    }
    return this._autoRange ? this._autoRange.slice() : null;
  }

  /** @returns {number[]} the range in effect (manual, else automatic, else [0,1]) */
  getScalarRange() {
    if (this._manualRange) return this._manualRange.slice();
    return this.getAutoRange() || [0, 1];
  }

  /** @param {number} n 0 = continuous, n > 0 = n discrete colour bands */
  setBands(n) {
    this._bands = Math.max(0, Math.min(256, Math.round(+n) || 0));
    this._legendKey = '';
    this.requestRender();
  }

  /** @param {number[]|string} rgb colour for NaN / non-finite scalars */
  setNanColor(rgb) {
    this._nanColor = toRgb(rgb, this._nanColor);
    this.requestRender();
  }

  /**
   * Configure the colour legend (vertical bar, bottom-right).
   * @param {{title?:string, visible?:boolean, format?:(v:number)=>string}} o
   */
  setLegend(o = {}) {
    if (o.title !== undefined) this._legend.title = o.title === null ? '' : String(o.title);
    if (o.visible !== undefined) this._legend.visible = !!o.visible;
    if (o.format !== undefined) this._legend.format = typeof o.format === 'function' ? o.format : null;
    this._legendKey = '';
    this.requestRender();
  }

  _colorMode(obj) {
    const s = obj.src, hasP = !!s.pointScalars, hasC = !!s.cellScalars, req = obj.colorBy;
    if (req === 'solid') return 'solid';
    if (req === 'cell') return hasC ? 'cell' : hasP ? 'point' : 'solid';
    if (req === 'point') return hasP ? 'point' : hasC ? 'cell' : 'solid';
    return hasC ? 'cell' : hasP ? 'point' : 'solid';
  }

  _anyScalarVisible() {
    for (const obj of this._list) if (obj.visible && this._colorMode(obj) !== 'solid') return true;
    return false;
  }

  _updateRangeUniform() {
    const r = this.getScalarRange();
    let lo = r[0], hi = r[1];
    if (!(hi > lo)) { const d = Math.abs(lo) * 1e-6 || 1e-6; lo -= d; hi += d; }
    this._rangeU[0] = lo;
    this._rangeU[1] = 1 / (hi - lo);
  }

  // --------------------------------------------------------------------------
  // View / camera
  // --------------------------------------------------------------------------

  _worldUp() {
    return this._cam.up === 'z' ? [0, 0, 1] : [0, 1, 0];
  }

  _updateBasis() {
    const q = this._cam.q;
    qRot(q, 1, 0, 0, this._R);
    qRot(q, 0, 1, 0, this._U);
    qRot(q, 0, 0, 1, this._B);
  }

  _camChanged() {
    this._camVersion++;
    this.requestRender();
  }

  _lookAt(eye, target, upHint) {
    const cam = this._cam;
    let b = [eye[0] - target[0], eye[1] - target[1], eye[2] - target[2]];
    const bl = Math.hypot(b[0], b[1], b[2]);
    if (!(bl > 0)) return;
    b = [b[0] / bl, b[1] / bl, b[2] / bl];
    let r = cross(upHint, b);
    if (Math.hypot(r[0], r[1], r[2]) < 1e-9) r = cross(Math.abs(b[2]) < 0.9 ? [0, 0, 1] : [1, 0, 0], b);
    r = normalize3(r);
    const u = cross(b, r);
    qFromBasis(r, u, b, cam.q);
    cam.eye = eye.slice();
    cam.dist = bl;
    this._updateBasis();
    this._camChanged();
  }

  _lookFrom(dir, key) {
    const upAxis = this._cam.up;
    let up;
    if (upAxis === 'y') up = key === '-y' ? [0, 0, -1] : key === '+y' ? [0, 0, 1] : [0, 1, 0];
    else up = key === '-z' || key === '+z' ? [0, 1, 0] : [0, 0, 1];
    const b = this._visibleBounds() || { min: [-1, -1, -1], max: [1, 1, 1] };
    const c = boundsCenter(b);
    this._lookAt([c[0] - dir[0], c[1] - dir[1], c[2] - dir[2]], c, up);
    this.fitView();
  }

  /**
   * Frame the given objects (default: all visible) keeping the current view direction.
   * Also resets the rotation centre to their centre.
   * @param {string[]|string} [ids]
   */
  fitView(ids) {
    let b = null;
    if (ids !== undefined && ids !== null) {
      for (const id of Array.isArray(ids) ? ids : [ids]) { const o = this._objects.get(String(id)); if (o) b = unionBounds(b, o.bounds); }
    }
    if (!b) b = this._visibleBounds() || this._allBounds() || { min: [-1, -1, -1], max: [1, 1, 1] };
    this._autoFitPending = false;
    const cam = this._cam;
    this._updateBasis();
    const R = this._R, U = this._U, B = this._B, c = boundsCenter(b);
    const tanY = Math.tan(cam.fov / 2);
    const aspect = this._cssW > 0 && this._cssH > 0 ? this._cssW / this._cssH : 1;
    const tanX = tanY * aspect;
    let D = 0;
    for (let i = 0; i < 8; i++) {
      boxCorner(b, i, _corner);
      const dx = _corner[0] - c[0], dy = _corner[1] - c[1], dz = _corner[2] - c[2];
      const x = Math.abs(R[0] * dx + R[1] * dy + R[2] * dz);
      const y = Math.abs(U[0] * dx + U[1] * dy + U[2] * dz);
      const z = B[0] * dx + B[1] * dy + B[2] * dz;
      if (cam.persp) D = Math.max(D, x / tanX + z, y / tanY + z);
      else D = Math.max(D, Math.max(y, x / aspect) / tanY);
    }
    const diag = Math.hypot(b.max[0] - b.min[0], b.max[1] - b.min[1], b.max[2] - b.min[2]);
    D = D * 1.08;
    if (!(D > 0)) D = diag > 0 ? diag : Math.max(1e-3, Math.hypot(c[0], c[1], c[2]) * 1e-3);
    cam.eye = [c[0] + B[0] * D, c[1] + B[1] * D, c[2] + B[2] * D];
    cam.dist = D;
    cam.pivot = c.slice();
    this._camChanged();
  }

  /**
   * Standard views. Follows ParaView: '+x' looks along +X (camera on the -X side).
   * @param {'+x'|'-x'|'+y'|'-y'|'+z'|'-z'|'iso'} dir
   */
  setView(dir = 'iso') {
    const d = VIEW_DIRS[dir];
    if (!d) throw new Error(`Viewer3D: unknown view '${dir}'`);
    this._lookFrom(d, dir);
  }

  /** @param {'perspective'|'orthographic'} mode */
  setProjection(mode) {
    const p = mode !== 'orthographic';
    if (p === this._cam.persp) return;
    this._cam.persp = p;
    this._camChanged();
  }

  /** @returns {'perspective'|'orthographic'} */
  getProjection() {
    return this._cam.persp ? 'perspective' : 'orthographic';
  }

  /**
   * Turntable up axis. Keeps the view direction and re-levels the camera.
   * @param {'y'|'z'} axis
   */
  setUp(axis) {
    const a = axis === 'z' ? 'z' : 'y';
    this._cam.up = a;
    this._updateBasis();
    const cam = this._cam, B = this._B;
    const target = [cam.eye[0] - B[0] * cam.dist, cam.eye[1] - B[1] * cam.dist, cam.eye[2] - B[2] * cam.dist];
    this._lookAt(cam.eye.slice(), target, this._worldUp());
  }

  /**
   * Set the orbit centre (null = centre of the visible objects). The camera does not move.
   * @param {number[]|null} p
   */
  setRotationCenter(p) {
    const cam = this._cam;
    if (p) {
      cam.pivot = [+p[0], +p[1], +p[2]];
      this._updateBasis();
      if (cam.persp) {
        const B = this._B;
        const depth = -(B[0] * (p[0] - cam.eye[0]) + B[1] * (p[1] - cam.eye[1]) + B[2] * (p[2] - cam.eye[2]));
        if (depth > 0) cam.dist = depth;
      }
    } else {
      const b = this._visibleBounds();
      cam.pivot = b ? boundsCenter(b) : [cam.eye[0] - this._B[0] * cam.dist, cam.eye[1] - this._B[1] * cam.dist, cam.eye[2] - this._B[2] * cam.dist];
    }
    this._camChanged();
  }

  /**
   * Serialisable camera state.
   * @returns {{position:number[], target:number[], up:number[], quaternion:number[], distance:number,
   *   pivot:number[], projection:string, fov:number, upAxis:string}}
   */
  getCamera() {
    const cam = this._cam;
    this._updateBasis();
    const B = this._B;
    return {
      position: cam.eye.slice(),
      target: [cam.eye[0] - B[0] * cam.dist, cam.eye[1] - B[1] * cam.dist, cam.eye[2] - B[2] * cam.dist],
      up: this._U.slice(),
      quaternion: cam.q.slice(),
      distance: cam.dist,
      pivot: cam.pivot.slice(),
      projection: cam.persp ? 'perspective' : 'orthographic',
      fov: cam.fov / DEG,
      upAxis: cam.up,
    };
  }

  /**
   * Restore a camera state (from getCamera()). Also accepts { position, target, up }.
   * @param {object} s
   */
  setCamera(s) {
    if (!s) return;
    const cam = this._cam;
    if (s.upAxis === 'y' || s.upAxis === 'z') cam.up = s.upAxis;
    if (s.projection) cam.persp = s.projection !== 'orthographic';
    if (+s.fov > 0) cam.fov = Math.min(120, Math.max(5, +s.fov)) * DEG;
    if (s.quaternion && s.position) {
      cam.q = qNormalize(s.quaternion.map(Number));
      cam.eye = s.position.map(Number);
      if (+s.distance > 0) cam.dist = +s.distance;
      else if (s.target) cam.dist = Math.hypot(cam.eye[0] - s.target[0], cam.eye[1] - s.target[1], cam.eye[2] - s.target[2]) || cam.dist;
      this._updateBasis();
    } else if (s.position && s.target) {
      this._lookAt(s.position.map(Number), s.target.map(Number), s.up || this._worldUp());
    }
    cam.pivot = s.pivot ? s.pivot.map(Number) : s.target ? s.target.map(Number) : cam.pivot;
    this._autoFitPending = false;
    this._camChanged();
  }

  // --------------------------------------------------------------------------
  // Scene decorations
  // --------------------------------------------------------------------------

  /**
   * Viewport background gradient. null = CSS --viewport-top / --viewport-bottom (theme-aware).
   * @param {{top:number[]|string, bottom:number[]|string}|null} bg
   */
  setBackground(bg) {
    this._bgOverride = bg ? { top: toRgb(bg.top, this._theme.top), bottom: toRgb(bg.bottom || bg.top, this._theme.bottom) } : null;
    this.requestRender();
  }

  /** Orientation triad, bottom-left. @param {boolean} on */
  showAxes(on) {
    this._showAxes = !!on;
    this._axesKey = '';
    this.requestRender();
  }

  /** Bounding box of the visible objects. @param {boolean} on */
  showBoundingBox(on) {
    this._showBBox = !!on;
    this.requestRender();
  }

  /**
   * Clip all objects (except those with clip:false) by a plane. The half-space the normal
   * points into is removed. null disables clipping.
   * @param {{origin:number[], normal:number[], enabled?:boolean}|null} p
   */
  setClipPlane(p) {
    if (!p || p.enabled === false) this._clip = null;
    else {
      const n = normalize3([+p.normal[0], +p.normal[1], +p.normal[2]]);
      if (!(n[0] || n[1] || n[2])) throw new Error('Viewer3D.setClipPlane: normal must be non-zero');
      this._clip = { origin: [+p.origin[0], +p.origin[1], +p.origin[2]], normal: n };
    }
    this.requestRender();
  }

  /** @returns {{origin:number[], normal:number[], enabled:boolean}|null} */
  getClipPlane() {
    return this._clip ? { origin: this._clip.origin.slice(), normal: this._clip.normal.slice(), enabled: true } : null;
  }

  /**
   * HTML label pinned to a 3D point.
   * @param {string} id
   * @param {{position:number[], label?:string, color?:string, pulse?:boolean}} o
   */
  addMarker(id, o = {}) {
    if (!o.position) throw new Error('Viewer3D.addMarker: position required');
    this.removeMarker(id);
    const m = el('div', 'v3d-marker' + (o.pulse ? ' v3d-marker-pulse' : ''));
    if (o.color) m.style.color = o.color;
    const dot = el('span', 'v3d-marker-dot');
    m.appendChild(dot);
    const label = o.label !== undefined && o.label !== null ? String(o.label) : '';
    if (label) { const l = el('span', 'v3d-marker-label'); l.textContent = label; m.appendChild(l); }
    m.classList.add('v3d-hidden');
    this._markerLayer.appendChild(m);
    this._markers.set(String(id), {
      id: String(id), position: [+o.position[0], +o.position[1], +o.position[2]], label,
      color: o.color || null, pulse: !!o.pulse, el: m, x: NaN, y: NaN, hidden: true,
    });
    this.requestRender();
  }

  /** @param {string} id */
  removeMarker(id) {
    const m = this._markers.get(String(id));
    if (!m) return;
    m.el.remove();
    this._markers.delete(String(id));
  }

  /** Remove all markers. */
  clearMarkers() {
    for (const m of this._markers.values()) m.el.remove();
    this._markers.clear();
  }

  /** Re-read the CSS theme variables (called automatically when <html data-theme> changes). */
  refreshTheme() {
    if (this._disposed) return;
    this._readTheme();
    this._legendKey = '';
    this._axesKey = '';
    this.requestRender();
  }

  // --------------------------------------------------------------------------
  // Bounds
  // --------------------------------------------------------------------------

  _visibleBounds() {
    if (this._boundsDirty) {
      let b = null;
      for (const obj of this._list) if (obj.visible) b = unionBounds(b, obj.bounds);
      this._visBounds = b;
      this._boundsDirty = false;
    }
    return this._visBounds;
  }

  _allBounds() {
    let b = null;
    for (const obj of this._list) b = unionBounds(b, obj.bounds);
    return b;
  }

  /**
   * Bounds of the visible objects (all objects if none is visible).
   * @returns {{min:number[], max:number[]}|null} null when the scene is empty
   */
  getBounds() {
    const b = this._visibleBounds() || this._allBounds();
    return b ? { min: b.min.slice(), max: b.max.slice() } : null;
  }

  _sceneRadius() {
    const b = this._visibleBounds();
    if (!b) return Math.max(1e-6, this._cam.dist);
    const r = Math.hypot(b.max[0] - b.min[0], b.max[1] - b.min[1], b.max[2] - b.min[2]) / 2;
    return r > 0 ? r : Math.max(1e-6, this._cam.dist * 0.1);
  }

  // --------------------------------------------------------------------------
  // Rendering
  // --------------------------------------------------------------------------

  /** Schedule a redraw on the next animation frame (coalesced; rendering is on demand). */
  render() {
    this.requestRender();
  }

  /** Schedule a redraw on the next animation frame. */
  requestRender() {
    if (!this._raf && !this._disposed) this._raf = requestAnimationFrame(this._frame);
  }

  /** Draw immediately (synchronously). */
  renderNow() {
    if (this._raf) { cancelAnimationFrame(this._raf); this._raf = 0; }
    this._drawToScreen();
  }

  /** Re-measure the container (normally automatic via ResizeObserver). */
  resize() {
    const r = this.root.getBoundingClientRect();
    this._setSize(r.width, r.height);
  }

  _frame() {
    this._raf = 0;
    this._drawToScreen();
  }

  _drawToScreen() {
    const gl = this.gl;
    if (!gl || this._lost || this._disposed || !(this._cssW > 0) || !(this._cssH > 0)) return;
    if (this._autoFitPending && this._list.length) this.fitView();
    const t0 = performance.now();
    gl.bindFramebuffer(gl.FRAMEBUFFER, null);
    this._drawScene(this.canvas.width, this.canvas.height, this._dpr);
    this._stats.lastFrameMs = performance.now() - t0;
    this._updateOverlays();
    if (this._camEmitted !== this._camVersion) {
      this._camEmitted = this._camVersion;
      if (this._has('camera')) this._emit('camera', this.getCamera());
    }
  }

  _computeFrame(W, H, pixelScale) {
    const fr = this._fr, cam = this._cam;
    fr.W = W; fr.H = H; fr.pixelScale = pixelScale;
    fr.aspect = W / Math.max(1, H);
    this._updateBasis();
    const B = this._B, e = cam.eye;
    const tanY = Math.tan(cam.fov / 2);
    fr.tanY = tanY;
    fr.persp = cam.persp;
    const sb = this._visibleBounds();
    let zmin = Infinity, zmax = -Infinity;
    if (sb) {
      for (let i = 0; i < 8; i++) {
        boxCorner(sb, i, _corner);
        const z = -(B[0] * (_corner[0] - e[0]) + B[1] * (_corner[1] - e[1]) + B[2] * (_corner[2] - e[2]));
        if (z < zmin) zmin = z;
        if (z > zmax) zmax = z;
      }
    } else {
      zmin = cam.dist * 0.01; zmax = cam.dist * 100;
    }
    const ext = Math.max(zmax - zmin, cam.dist * 1e-3, 1e-30);
    const P = this._P;
    P.fill(0);
    if (cam.persp) {
      const far = zmax > 0 ? zmax * 1.02 + ext * 1e-3 : Math.max(cam.dist, ext) * 2;
      let near = zmin > 0 ? zmin * 0.98 : 0;
      near = Math.max(near, far * 1e-7);
      if (!(near < far)) near = far * 0.5;
      fr.near = near; fr.far = far; fr.invLog = 1 / Math.log2(far / near);
      const f = 1 / tanY;
      P[0] = f / fr.aspect; P[5] = f;
      P[10] = (far + near) / (near - far); P[11] = -1;
      P[14] = (2 * far * near) / (near - far);
    } else {
      const pad = ext * 0.02;
      let near = zmin - pad, far = zmax + pad;
      if (!(far > near)) far = near + 1;
      fr.near = near; fr.far = far; fr.invLog = 0;
      const halfH = cam.dist * tanY, halfW = halfH * fr.aspect;
      P[0] = 1 / halfW; P[5] = 1 / halfH;
      P[10] = -2 / (far - near);
      P[14] = -(far + near) / (far - near);
      P[15] = 1;
    }
  }

  _mvFor(c) {
    const R = this._R, U = this._U, B = this._B, e = this._cam.eye, M = this._MV;
    const ex = e[0] - c[0], ey = e[1] - c[1], ez = e[2] - c[2];
    M[0] = R[0]; M[4] = R[1]; M[8] = R[2]; M[12] = -(R[0] * ex + R[1] * ey + R[2] * ez);
    M[1] = U[0]; M[5] = U[1]; M[9] = U[2]; M[13] = -(U[0] * ex + U[1] * ey + U[2] * ez);
    M[2] = B[0]; M[6] = B[1]; M[10] = B[2]; M[14] = -(B[0] * ex + B[1] * ey + B[2] * ez);
    M[3] = 0; M[7] = 0; M[11] = 0; M[15] = 1;
    return M;
  }

  _useProg(pr) {
    const gl = this.gl;
    if (this._curProg !== pr) { gl.useProgram(pr.p); this._curProg = pr; }
    if (pr.frame !== this._frameId) {
      pr.frame = this._frameId;
      const u = pr.u, fr = this._fr, nc = this._nanColor;
      gl.uniformMatrix4fv(u.uP, false, this._P);
      gl.uniform1i(u.uCmap, 0);
      gl.uniform1i(u.uCellTex, 1);
      gl.uniform2f(u.uRange, this._rangeU[0], this._rangeU[1]);
      gl.uniform1f(u.uBands, this._bands);
      gl.uniform3f(u.uNanColor, nc[0], nc[1], nc[2]);
      gl.uniform1i(u.uOrtho, fr.persp ? 0 : 1);
      gl.uniform3f(u.uDepth, fr.near, fr.invLog, fr.persp ? 1 : 0);
      gl.uniform2f(u.uViewport, fr.W, fr.H);
      gl.uniform1f(u.uNear, fr.near);
    }
  }

  _objUniforms(pr, obj, tint = true) {
    const gl = this.gl, u = pr.u;
    gl.uniformMatrix4fv(u.uMV, false, this._mvFor(obj.center));
    const clip = this._clip && obj.clip ? this._clip : null;
    gl.uniform1i(u.uClipOn, clip ? 1 : 0);
    if (clip) {
      const n = clip.normal, o = clip.origin, c = obj.center;
      gl.uniform4f(u.uClip, n[0], n[1], n[2], n[0] * (c[0] - o[0]) + n[1] * (c[1] - o[1]) + n[2] * (c[2] - o[2]));
    }
    if (tint && this._highlight === obj.id) {
      const a = this._theme.accentRgb;
      gl.uniform4f(u.uTint, a[0], a[1], a[2], 0.3);
    } else gl.uniform4f(u.uTint, 0, 0, 0, 0);
  }

  _drawScene(W, H, pixelScale) {
    const gl = this.gl;
    this._frameId++;
    this._curProg = null;
    this._computeFrame(W, H, pixelScale);
    this._updateRangeUniform();
    gl.viewport(0, 0, W, H);
    gl.disable(gl.BLEND);
    gl.disable(gl.CULL_FACE);
    gl.depthMask(true);
    gl.clearColor(0, 0, 0, 1);
    gl.clearDepth(1);
    gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);

    // background gradient
    const bg = this._bgOverride || this._theme;
    gl.disable(gl.DEPTH_TEST);
    gl.depthMask(false);
    gl.useProgram(this._progBg.p);
    this._curProg = this._progBg;
    gl.uniform3f(this._progBg.u.uTop, bg.top[0], bg.top[1], bg.top[2]);
    gl.uniform3f(this._progBg.u.uBottom, bg.bottom[0], bg.bottom[1], bg.bottom[2]);
    gl.bindVertexArray(this._emptyVao);
    gl.drawArrays(gl.TRIANGLES, 0, 3);

    gl.enable(gl.DEPTH_TEST);
    gl.depthFunc(gl.LEQUAL);
    gl.depthMask(true);
    gl.blendFuncSeparate(gl.SRC_ALPHA, gl.ONE_MINUS_SRC_ALPHA, gl.ONE, gl.ONE_MINUS_SRC_ALPHA);
    gl.activeTexture(gl.TEXTURE1);
    gl.bindTexture(gl.TEXTURE_2D, this._dummyTex);
    gl.activeTexture(gl.TEXTURE0);
    gl.bindTexture(gl.TEXTURE_2D, this._cmapTex);

    const trans = this._transList;
    trans.length = 0;
    for (const obj of this._list) {
      if (!obj.visible || !obj.gpu || obj.opacity <= 0) continue;
      if (obj.opacity < 1) { trans.push(obj); continue; }
      this._drawObject(obj, false);
    }
    if (this._showBBox) this._drawBBox();
    if (this._highlight) this._drawOutline();
    if (trans.length) {
      const e = this._cam.eye, B = this._B;
      for (const obj of trans) {
        const c = obj.center;
        obj._sortKey = -(B[0] * (c[0] - e[0]) + B[1] * (c[1] - e[1]) + B[2] * (c[2] - e[2]));
      }
      trans.sort(byDepthDesc);
      gl.enable(gl.BLEND);
      gl.depthMask(false);
      for (const obj of trans) this._drawObject(obj, true);
      gl.depthMask(true);
      gl.disable(gl.BLEND);
    }
    gl.bindVertexArray(null);
  }

  _drawObject(obj, transparent) {
    switch (obj.kind) {
      case 'mesh': this._drawMesh(obj, transparent); break;
      case 'lines': this._drawLines(obj); break;
      case 'points': this._drawPoints(obj); break;
      case 'glyphs': this._drawGlyphs(obj); break;
      default: break;
    }
  }

  _drawMesh(obj, transparent) {
    const gl = this.gl, g = obj.gpu, s = obj.src, pr = this._progMesh, u = pr.u;
    if (!s.nT && obj.representation !== 'points') return;
    this._useProg(pr);
    this._objUniforms(pr, obj);
    const mode = this._colorMode(obj), rep = obj.representation, a = obj.opacity, c = obj.color;
    if (rep === 'surface' || rep === 'surfaceEdges') {
      gl.uniform1i(u.uPrim, 0);
      gl.uniform1f(u.uBias, SURF_BIAS);
      gl.uniform1f(u.uSlope, SURF_SLOPE);
      gl.uniform4f(u.uColor, c[0], c[1], c[2], a);
      if (mode === 'cell' && this._ensureCell(obj)) {
        gl.uniform1i(u.uMode, 2);
        gl.uniform1i(u.uCellW, g.cellW);
        gl.activeTexture(gl.TEXTURE1);
        gl.bindTexture(gl.TEXTURE_2D, g.cellTex);
        gl.bindVertexArray(s.indices ? g.vaoDe : g.vaoArr);
        gl.drawArrays(gl.TRIANGLES, 0, s.nT * 3);
        gl.bindTexture(gl.TEXTURE_2D, this._dummyTex);
        gl.activeTexture(gl.TEXTURE0);
      } else {
        gl.uniform1i(u.uMode, mode === 'point' ? 1 : 0);
        if (s.indices) { gl.bindVertexArray(g.vaoTri); gl.drawElements(gl.TRIANGLES, s.indices.length, gl.UNSIGNED_INT, 0); }
        else { gl.bindVertexArray(g.vaoArr); gl.drawArrays(gl.TRIANGLES, 0, s.nT * 3); }
      }
      if (rep === 'surfaceEdges' && this._ensureEdges(obj)) {
        const ec = this._edgeColorFor(obj, mode);
        gl.uniform1i(u.uPrim, 1);
        gl.uniform1i(u.uMode, 0);
        gl.uniform1f(u.uBias, 0);
        gl.uniform1f(u.uSlope, 0);
        gl.uniform4f(u.uColor, ec[0], ec[1], ec[2], EDGE_ALPHA * a);
        if (!transparent) { gl.enable(gl.BLEND); gl.depthMask(false); }
        gl.bindVertexArray(g.vaoEdges);
        gl.drawElements(gl.LINES, g.nEdges, gl.UNSIGNED_INT, 0);
        if (!transparent) { gl.disable(gl.BLEND); gl.depthMask(true); }
      }
    } else if (rep === 'wireframe') {
      if (!this._ensureEdges(obj)) return;
      gl.uniform1i(u.uPrim, 1);
      gl.uniform1i(u.uMode, mode !== 'solid' && s.pointScalars ? 1 : 0);
      gl.uniform1f(u.uBias, 0);
      gl.uniform1f(u.uSlope, 0);
      gl.uniform4f(u.uColor, c[0], c[1], c[2], a);
      gl.bindVertexArray(g.vaoEdges);
      gl.drawElements(gl.LINES, g.nEdges, gl.UNSIGNED_INT, 0);
    } else if (rep === 'points') {
      gl.uniform1i(u.uPrim, 2);
      gl.uniform1i(u.uMode, mode !== 'solid' && s.pointScalars ? 1 : 0);
      gl.uniform1f(u.uBias, POINT_BIAS);
      gl.uniform1f(u.uSlope, 0);
      gl.uniform1f(u.uPointSize, Math.min(this._pointRange[1], obj.pointSize * this._fr.pixelScale));
      gl.uniform4f(u.uColor, c[0], c[1], c[2], a);
      gl.bindVertexArray(g.vaoArr);
      gl.drawArrays(gl.POINTS, 0, s.nV);
    }
  }

  _edgeColorFor(obj, mode) {
    if (obj.edgeColor) return obj.edgeColor;
    if (this._edgeColor) return this._edgeColor;
    if (mode === 'solid' && luminance(obj.color) < 0.3) return [0.86, 0.88, 0.92];
    return [0.07, 0.08, 0.1];
  }

  _drawLines(obj) {
    const gl = this.gl, g = obj.gpu, pr = this._progLine, u = pr.u, c = obj.color;
    if (!g.count) return;
    this._useProg(pr);
    this._objUniforms(pr, obj);
    gl.uniform1i(u.uMode, this._colorMode(obj) === 'point' ? 1 : 0);
    gl.uniform1i(u.uPrim, 3);
    gl.uniform4f(u.uColor, c[0], c[1], c[2], obj.opacity);
    gl.uniform1f(u.uBias, LINE_BIAS);
    gl.uniform1f(u.uSlope, 0);
    gl.uniform1f(u.uWidth, Math.max(1, obj.width * this._fr.pixelScale));
    gl.bindVertexArray(g.vao);
    gl.drawArraysInstanced(gl.TRIANGLE_STRIP, 0, 4, g.count);
  }

  _drawPoints(obj) {
    const gl = this.gl, g = obj.gpu, pr = this._progMesh, u = pr.u, c = obj.color;
    this._useProg(pr);
    this._objUniforms(pr, obj);
    gl.uniform1i(u.uMode, this._colorMode(obj) === 'point' ? 1 : 0);
    gl.uniform1i(u.uPrim, 2);
    gl.uniform4f(u.uColor, c[0], c[1], c[2], obj.opacity);
    gl.uniform1f(u.uBias, POINT_BIAS);
    gl.uniform1f(u.uSlope, 0);
    gl.uniform1f(u.uPointSize, Math.min(this._pointRange[1], obj.size * this._fr.pixelScale));
    gl.bindVertexArray(g.vao);
    gl.drawArrays(gl.POINTS, 0, obj.src.nV);
  }

  _drawGlyphs(obj) {
    const gl = this.gl, g = obj.gpu, pr = this._progGlyph, u = pr.u, c = obj.color, s = obj.src;
    this._useProg(pr);
    this._objUniforms(pr, obj);
    gl.uniform1i(u.uMode, this._colorMode(obj) === 'point' ? 1 : 0);
    gl.uniform1i(u.uPrim, 0);
    gl.uniform4f(u.uColor, c[0], c[1], c[2], obj.opacity);
    gl.uniform1f(u.uBias, SURF_BIAS);
    gl.uniform1f(u.uSlope, SURF_SLOPE);
    gl.uniform1f(u.uGlyphScale, s.maxMag > 0 ? obj.scale / s.maxMag : 0);
    gl.bindVertexArray(g.vao);
    gl.drawArraysInstanced(gl.TRIANGLES, 0, this._arrowCount, s.nV);
  }

  _drawBBox() {
    const b = this._visibleBounds();
    if (!b) return;
    const gl = this.gl, pr = this._progMesh, u = pr.u, c = boundsCenter(b);
    const key = b.min.join(',') + ',' + b.max.join(',');
    if (key !== this._bboxKey) {
      this._bboxKey = key;
      const p = this._bboxPos;
      for (let i = 0; i < 8; i++) {
        boxCorner(b, i, _corner);
        p[3 * i] = _corner[0] - c[0]; p[3 * i + 1] = _corner[1] - c[1]; p[3 * i + 2] = _corner[2] - c[2];
      }
      gl.bindBuffer(gl.ARRAY_BUFFER, this._bboxBuf);
      gl.bufferSubData(gl.ARRAY_BUFFER, 0, p);
      gl.bindBuffer(gl.ARRAY_BUFFER, null);
    }
    this._useProg(pr);
    gl.uniformMatrix4fv(u.uMV, false, this._mvFor(c));
    gl.uniform1i(u.uClipOn, 0);
    gl.uniform4f(u.uTint, 0, 0, 0, 0);
    gl.uniform1i(u.uPrim, 1);
    gl.uniform1i(u.uMode, 0);
    gl.uniform1f(u.uBias, 0);
    gl.uniform1f(u.uSlope, 0);
    const col = this._theme.textDimRgb;
    gl.uniform4f(u.uColor, col[0], col[1], col[2], 0.9);
    gl.enable(gl.BLEND);
    gl.bindVertexArray(this._bboxVao);
    gl.drawElements(gl.LINES, 24, gl.UNSIGNED_INT, 0);
    gl.disable(gl.BLEND);
  }

  _drawOutline() {
    const obj = this._objects.get(this._highlight);
    if (!obj || !obj.visible || obj.kind !== 'mesh' || !obj.gpu) return;
    const n = this._ensureOutline(obj);
    if (!n) return;
    const gl = this.gl, pr = this._progLine, u = pr.u, a = this._theme.accentRgb;
    this._useProg(pr);
    this._objUniforms(pr, obj, false);
    gl.uniform1i(u.uMode, 0);
    gl.uniform1i(u.uPrim, 3);
    gl.uniform1f(u.uBias, LINE_BIAS);
    gl.uniform1f(u.uSlope, 0);
    gl.uniform1f(u.uWidth, Math.max(1, 2.5 * this._fr.pixelScale));
    gl.bindVertexArray(obj.gpu.vaoOutline);
    gl.enable(gl.BLEND);
    gl.depthMask(false);
    gl.disable(gl.DEPTH_TEST);
    gl.uniform4f(u.uColor, a[0], a[1], a[2], 0.3);
    gl.drawArraysInstanced(gl.TRIANGLE_STRIP, 0, 4, n);
    gl.enable(gl.DEPTH_TEST);
    gl.uniform4f(u.uColor, a[0], a[1], a[2], 1);
    gl.drawArraysInstanced(gl.TRIANGLE_STRIP, 0, 4, n);
    gl.depthMask(true);
    gl.disable(gl.BLEND);
  }

  // --------------------------------------------------------------------------
  // Overlays (axes triad, legend, markers)
  // --------------------------------------------------------------------------

  _updateOverlays() {
    this._updateMarkers();
    this._updateAxes();
    this._updateLegend();
    if (this._pivotVisible) this._placePivot();
  }

  /** World point -> CSS px of the viewport. Returns false if behind the camera. */
  _worldToCss(p, out) {
    const fr = this._fr, cam = this._cam, R = this._R, U = this._U, B = this._B, e = cam.eye;
    const dx = p[0] - e[0], dy = p[1] - e[1], dz = p[2] - e[2];
    const ex = R[0] * dx + R[1] * dy + R[2] * dz;
    const ey = U[0] * dx + U[1] * dy + U[2] * dz;
    const depth = -(B[0] * dx + B[1] * dy + B[2] * dz);
    let nx, ny;
    if (cam.persp) {
      if (depth <= fr.near) return false;
      nx = ex / (depth * fr.tanY * fr.aspect);
      ny = ey / (depth * fr.tanY);
    } else {
      const halfH = cam.dist * fr.tanY;
      nx = ex / (halfH * fr.aspect);
      ny = ey / halfH;
    }
    out[0] = (nx + 1) * 0.5 * this._cssW;
    out[1] = (1 - ny) * 0.5 * this._cssH;
    out[2] = cam.persp ? Math.hypot(dx, dy, dz) : depth;
    return true;
  }

  _updateMarkers() {
    if (!this._markers.size) return;
    const W = this._cssW, H = this._cssH;
    for (const m of this._markers.values()) {
      const ok = this._worldToCss(m.position, _t3) && _t3[0] > -20 && _t3[1] > -20 && _t3[0] < W + 20 && _t3[1] < H + 20;
      if (!ok) {
        if (!m.hidden) { m.el.classList.add('v3d-hidden'); m.hidden = true; }
        continue;
      }
      if (m.hidden) { m.el.classList.remove('v3d-hidden'); m.hidden = false; }
      const x = Math.round(_t3[0] * 2) / 2, y = Math.round(_t3[1] * 2) / 2;
      if (x !== m.x || y !== m.y) {
        m.x = x; m.y = y;
        m.el.style.transform = `translate(${x}px, ${y}px)`;
      }
    }
  }

  _updateAxes() {
    const cv = this._axesCanvas;
    if (!this._showAxes) {
      if (this._axesKey !== 'off') { cv.classList.add('v3d-hidden'); this._axesKey = 'off'; }
      return;
    }
    const q = this._cam.q;
    const key = `${q[0].toFixed(5)},${q[1].toFixed(5)},${q[2].toFixed(5)},${q[3].toFixed(5)},${this._dpr},${this._themeVer}`;
    if (key === this._axesKey) return;
    this._axesKey = key;
    cv.classList.remove('v3d-hidden');
    const size = 96, s = this._dpr, px = Math.round(size * s);
    if (cv.width !== px) { cv.width = px; cv.height = px; cv.style.width = size + 'px'; cv.style.height = size + 'px'; }
    const ctx = cv.getContext('2d');
    ctx.setTransform(1, 0, 0, 1, 0, 0);
    ctx.clearRect(0, 0, px, px);
    this._paintAxes(ctx, px / 2, px / 2, s);
  }

  _paintAxes(ctx, cx, cy, s) {
    this._updateBasis();
    const R = this._R, U = this._U, B = this._B, L = 30 * s;
    const order = [0, 1, 2].sort((a, b) => B[a] - B[b]);
    ctx.save();
    ctx.lineCap = 'round';
    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';
    ctx.font = `700 ${Math.round(10 * s)}px ${this._theme.font}`;
    ctx.globalAlpha = 0.9;
    ctx.fillStyle = this._theme.textDim;
    ctx.beginPath();
    ctx.arc(cx, cy, 2.2 * s, 0, Math.PI * 2);
    ctx.fill();
    for (const k of order) {
      const x = cx + R[k] * L, y = cy - U[k] * L;
      ctx.globalAlpha = 0.5 + 0.5 * (B[k] + 1) / 2;
      ctx.strokeStyle = AXIS_COLORS[k];
      ctx.lineWidth = 2.4 * s;
      ctx.beginPath();
      ctx.moveTo(cx, cy);
      ctx.lineTo(x, y);
      ctx.stroke();
      ctx.fillStyle = AXIS_COLORS[k];
      ctx.beginPath();
      ctx.arc(x, y, 8 * s, 0, Math.PI * 2);
      ctx.fill();
      ctx.fillStyle = '#ffffff';
      ctx.fillText('XYZ'[k], x, y + 0.5 * s);
    }
    ctx.restore();
  }

  _legendLayout(range) {
    const th = this._theme, fmt = this._legend.format || formatNumber;
    const ctx = cssCtx();
    const title = tt(this._legend.title || '');   // measured as drawn: the translated title can be much longer
    const titleFont = `600 ${th.fsSm}px ${th.font}`;
    const tickFont = `${th.fsXs}px ${th.mono}`;
    const pad = 10, barW = 12, gap = title ? 8 : 0, lh = th.fsXs;
    const barH = Math.round(Math.max(90, Math.min(260, this._cssH * 0.36)));
    const [lo, hi] = range;
    const labels = [{ v: hi, end: true }, { v: lo, end: true }];
    const minSep = (lh * 1.9) / barH * (hi - lo);
    const ticks = niceTicks(lo, hi, Math.max(2, Math.min(7, Math.floor(barH / (lh * 3)))));
    for (const t of ticks) {
      if (Math.abs(t - hi) < minSep || Math.abs(t - lo) < minSep) continue;
      labels.push({ v: t, end: false });
    }
    ctx.font = tickFont;
    let lw = 0;
    for (const l of labels) {
      l.text = String(fmt(l.v));
      lw = Math.max(lw, ctx.measureText(l.text).width);
    }
    ctx.font = titleFont;
    let titleText = title;
    let tw = title ? ctx.measureText(title).width : 0;
    const maxTitle = 320;   // English and German titles run longer than the Turkish ones
    if (tw > maxTitle) {
      while (titleText.length > 3 && ctx.measureText(titleText + '…').width > maxTitle) titleText = titleText.slice(0, -1);
      titleText += '…';
      tw = ctx.measureText(titleText).width;
    }
    const w = Math.ceil(Math.max(tw, lw + 10 + barW) + pad * 2);
    const titleH = title ? Math.ceil(th.fsSm * 1.25) : 0;
    const barY = pad + titleH + gap + Math.ceil(lh / 2);
    const h = Math.ceil(barY + barH + lh / 2 + pad);
    return { w, h, pad, barW, barH, barY, titleH, titleText, titleFont, tickFont, labels, lo, hi };
  }

  _paintLegend(ctx, ox, oy, s, L) {
    const th = this._theme;
    ctx.save();
    ctx.translate(ox, oy);
    ctx.scale(s, s);
    roundRect(ctx, 0.5, 0.5, L.w - 1, L.h - 1, 6);
    ctx.globalAlpha = 0.86;
    ctx.fillStyle = th.panel;
    ctx.fill();
    ctx.globalAlpha = 1;
    ctx.lineWidth = 1;
    ctx.strokeStyle = th.border;
    ctx.stroke();
    if (L.titleText) {
      ctx.font = L.titleFont;
      ctx.fillStyle = th.text;
      ctx.textBaseline = 'top';
      ctx.textAlign = 'left';
      ctx.fillText(L.titleText, L.pad, L.pad);
    }
    const bx = L.w - L.pad - L.barW, by = L.barY;
    if (this._bands > 0) {
      const n = this._bands;
      for (let k = 0; k < n; k++) {
        const c = lutAt(this._lut, (k + 0.5) / n);
        ctx.fillStyle = `rgb(${c[0] | 0},${c[1] | 0},${c[2] | 0})`;
        const y0 = by + L.barH * (1 - (k + 1) / n), y1 = by + L.barH * (1 - k / n);
        ctx.fillRect(bx, y0, L.barW, y1 - y0 + 0.5 / s);
      }
    } else {
      ctx.imageSmoothingEnabled = true;
      ctx.drawImage(this._lutCanvas, 0, 0.5, 1, 255, bx, by, L.barW, L.barH);
    }
    ctx.lineWidth = 1 / s;
    ctx.strokeStyle = th.border;
    ctx.strokeRect(bx, by, L.barW, L.barH);
    ctx.font = L.tickFont;
    ctx.textAlign = 'right';
    ctx.textBaseline = 'middle';
    const span = L.hi - L.lo || 1;
    for (const l of L.labels) {
      const y = by + L.barH * (1 - (l.v - L.lo) / span);
      ctx.strokeStyle = th.textDim;
      ctx.beginPath();
      ctx.moveTo(bx - 4, Math.round(y * s) / s + 0.5 / s);
      ctx.lineTo(bx, Math.round(y * s) / s + 0.5 / s);
      ctx.stroke();
      ctx.fillStyle = l.end ? th.text : th.textDim;
      ctx.fillText(l.text, bx - 7, y);
    }
    ctx.restore();
  }

  _updateLegend() {
    const cv = this._legendCanvas;
    const show = this._legend.visible && this._anyScalarVisible();
    if (!show) {
      if (this._legendKey !== 'off') { cv.classList.add('v3d-hidden'); this._legendKey = 'off'; }
      return;
    }
    const r = this.getScalarRange();
    const key = `${r[0]}|${r[1]}|${this._cmapName}|${this._bands}|${tt(this._legend.title || '')}|${this._themeVer}|${this._dpr}|${Math.round(this._cssH)}`;
    if (key === this._legendKey) return;
    this._legendKey = key;
    const L = this._legendLayout(r);
    this._legendLayoutCache = L;
    const s = this._dpr;
    const W = Math.ceil(L.w * s), H = Math.ceil(L.h * s);
    if (cv.width !== W || cv.height !== H) { cv.width = W; cv.height = H; }
    cv.style.width = L.w + 'px';
    cv.style.height = L.h + 'px';
    const ctx = cv.getContext('2d');
    ctx.setTransform(1, 0, 0, 1, 0, 0);
    ctx.clearRect(0, 0, W, H);
    this._paintLegend(ctx, 0, 0, s, L);
    cv.classList.remove('v3d-hidden');
  }

  _paintMarkers(ctx, s) {
    const th = this._theme;
    ctx.save();
    for (const m of this._markers.values()) {
      if (!this._worldToCss(m.position, _t3)) continue;
      const x = _t3[0] * s, y = _t3[1] * s;
      if (x < -20 * s || y < -20 * s || x > (this._cssW + 20) * s || y > (this._cssH + 20) * s) continue;
      ctx.beginPath();
      ctx.arc(x, y, 5 * s, 0, Math.PI * 2);
      ctx.fillStyle = getComputedStyle(m.el).color || th.accent; // resolves var(--x) colours too
      ctx.fill();
      ctx.lineWidth = 2 * s;
      ctx.strokeStyle = th.panel;
      ctx.stroke();
      if (m.label) {
        ctx.font = `${th.fsSm * s}px ${th.font}`;
        const tw = ctx.measureText(tt(m.label)).width, ph = (th.fsSm + 6) * s, px = x + 10 * s, py = y - ph / 2;
        roundRect(ctx, px, py, tw + 12 * s, ph, 4 * s);
        ctx.globalAlpha = 0.92;
        ctx.fillStyle = th.panel;
        ctx.fill();
        ctx.globalAlpha = 1;
        ctx.lineWidth = 1 * s;
        ctx.strokeStyle = th.border;
        ctx.stroke();
        ctx.fillStyle = th.text;
        ctx.textAlign = 'left';
        ctx.textBaseline = 'middle';
        ctx.fillText(tt(m.label), px + 6 * s, y);
      }
    }
    ctx.restore();
  }

  _placePivot() {
    if (this._worldToCss(this._cam.pivot, _t3)) {
      this._pivotEl.style.transform = `translate(${_t3[0]}px, ${_t3[1]}px)`;
      this._pivotEl.classList.remove('v3d-hidden');
    } else this._pivotEl.classList.add('v3d-hidden');
  }

  _showPivot(on, flashMs) {
    clearTimeout(this._pivotTimer);
    this._pivotVisible = on;
    if (on) {
      this._placePivot();
      if (flashMs) this._pivotTimer = setTimeout(() => this._showPivot(false), flashMs);
    } else this._pivotEl.classList.add('v3d-hidden');
  }

  // --------------------------------------------------------------------------
  // Screenshot / measurement
  // --------------------------------------------------------------------------

  /**
   * Render a PNG of the view including legend, axes triad and markers.
   * @param {{scale?:number, canvas?:boolean}} [o] scale relative to the on-screen resolution; canvas: return the
   *   rendered 2D canvas instead of a PNG Blob (animation export)
   * @returns {Promise<Blob|HTMLCanvasElement>}
   */
  async screenshot({ scale = 1, canvas: asCanvas = false } = {}) {
    const gl = this.gl;
    if (!gl || this._lost) throw new Error('Viewer3D.screenshot: no WebGL context');
    if (!(this._cssW > 0 && this._cssH > 0)) throw new Error('Viewer3D.screenshot: viewer has no size');
    let s = this._dpr * Math.max(0.1, +scale || 1);
    let W = Math.round(this._cssW * s), H = Math.round(this._cssH * s);
    const lim = Math.min(this._maxRb, this._maxViewport[0], this._maxViewport[1], 16384);
    if (W > lim || H > lim) {
      const k = lim / Math.max(W, H);
      s *= k; W = Math.floor(W * k); H = Math.floor(H * k);
    }
    const samples = Math.min(4, this._maxSamples);
    const rbs = [], fbs = [];
    const mkRb = (fmt, ms) => {
      const rb = gl.createRenderbuffer();
      gl.bindRenderbuffer(gl.RENDERBUFFER, rb);
      if (ms > 0) gl.renderbufferStorageMultisample(gl.RENDERBUFFER, ms, fmt, W, H);
      else gl.renderbufferStorage(gl.RENDERBUFFER, fmt, W, H);
      rbs.push(rb);
      return rb;
    };
    const drawFb = gl.createFramebuffer();
    fbs.push(drawFb);
    gl.bindFramebuffer(gl.FRAMEBUFFER, drawFb);
    gl.framebufferRenderbuffer(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.RENDERBUFFER, mkRb(gl.RGBA8, samples));
    gl.framebufferRenderbuffer(gl.FRAMEBUFFER, gl.DEPTH_ATTACHMENT, gl.RENDERBUFFER, mkRb(gl.DEPTH_COMPONENT24, samples));
    let pixels;
    try {
      if (gl.checkFramebufferStatus(gl.FRAMEBUFFER) !== gl.FRAMEBUFFER_COMPLETE) throw new Error('Viewer3D.screenshot: framebuffer incomplete');
      this._drawScene(W, H, s);
      let readFb = drawFb;
      if (samples > 0) {
        readFb = gl.createFramebuffer();
        fbs.push(readFb);
        gl.bindFramebuffer(gl.FRAMEBUFFER, readFb);
        gl.framebufferRenderbuffer(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.RENDERBUFFER, mkRb(gl.RGBA8, 0));
        gl.bindFramebuffer(gl.READ_FRAMEBUFFER, drawFb);
        gl.bindFramebuffer(gl.DRAW_FRAMEBUFFER, readFb);
        gl.blitFramebuffer(0, 0, W, H, 0, 0, W, H, gl.COLOR_BUFFER_BIT, gl.NEAREST);
      }
      gl.bindFramebuffer(gl.FRAMEBUFFER, readFb);
      pixels = new Uint8Array(W * H * 4);
      gl.readPixels(0, 0, W, H, gl.RGBA, gl.UNSIGNED_BYTE, pixels);
    } finally {
      gl.bindFramebuffer(gl.FRAMEBUFFER, null);
      gl.bindRenderbuffer(gl.RENDERBUFFER, null);
      for (const f of fbs) gl.deleteFramebuffer(f);
      for (const r of rbs) gl.deleteRenderbuffer(r);
      this.requestRender();
    }
    const out = document.createElement('canvas');
    out.width = W; out.height = H;
    const ctx = out.getContext('2d');
    const img = ctx.createImageData(W, H);
    const row = W * 4;
    for (let y = 0; y < H; y++) img.data.set(pixels.subarray((H - 1 - y) * row, (H - y) * row), y * row);
    ctx.putImageData(img, 0, 0);
    // overlays at the export resolution (positions in CSS px * s)
    this._computeFrame(W, H, s);
    this._paintMarkers(ctx, s);
    if (this._showAxes) this._paintAxes(ctx, (8 + 48) * s, H - (8 + 48) * s, s);
    if (this._legend.visible && this._anyScalarVisible()) {
      const L = this._legendLayout(this.getScalarRange());
      this._paintLegend(ctx, W - (L.w + 12) * s, H - (L.h + 12) * s, s, L);
    }
    if (asCanvas) return out;
    return new Promise((resolve, reject) => out.toBlob((b) => (b ? resolve(b) : reject(new Error('Viewer3D.screenshot: encoding failed'))), 'image/png'));
  }

  /**
   * Measure full GPU frame time by rendering `frames` frames synchronously (each followed by a
   * 1-pixel readback) while orbiting slightly. The camera is restored afterwards.
   * @param {number} [frames=30]
   * @returns {{avg:number, min:number, max:number, frames:number}|null} milliseconds
   */
  measureFrameTime(frames = 30) {
    const gl = this.gl;
    if (!gl || this._lost || !(this._cssW > 0)) return null;
    const saved = this.getCamera();
    const px = new Uint8Array(4);
    const sync = () => gl.readPixels(0, 0, 1, 1, gl.RGBA, gl.UNSIGNED_BYTE, px);
    gl.bindFramebuffer(gl.FRAMEBUFFER, null);
    this._drawScene(this.canvas.width, this.canvas.height, this._dpr);
    sync();
    let sum = 0, mn = Infinity, mx = 0;
    const n = Math.max(1, frames | 0);
    for (let i = 0; i < n; i++) {
      this._orbit(6, 0);
      const t0 = performance.now();
      this._drawScene(this.canvas.width, this.canvas.height, this._dpr);
      sync();
      const dt = performance.now() - t0;
      sum += dt; if (dt < mn) mn = dt; if (dt > mx) mx = dt;
    }
    this.setCamera(saved);
    this.renderNow();
    return { avg: sum / n, min: mn, max: mx, frames: n };
  }

  /**
   * Make sure a mesh's picking BVH exists, building it synchronously if the background
   * (Web Worker) build has not finished yet.
   * @param {string} id
   * @returns {{ms:number, background:boolean}|null} build time, and whether it was built off-thread
   */
  buildPickIndex(id) {
    const obj = this._get(id);
    if (obj.kind !== 'mesh' || !obj.src.nT) return null;
    const b = this._ensureBVH(obj);
    return { ms: b.ms, background: !!b.background };
  }

  /**
   * Whether a mesh's picking BVH is built (picks on it are then sub-millisecond).
   * @param {string} id
   * @returns {boolean}
   */
  isPickIndexReady(id) {
    const obj = this._objects.get(String(id));
    return !!obj && !!obj.bvh;
  }

  /** @returns {{objects:number, triangles:number, vertices:number, lastFrameMs:number}} */
  stats() {
    let tris = 0, verts = 0;
    for (const o of this._list) { tris += o.src.nT || 0; verts += o.src.nV || 0; }
    return { objects: this._list.length, triangles: tris, vertices: verts, lastFrameMs: this._stats.lastFrameMs };
  }

  // --------------------------------------------------------------------------
  // Picking
  // --------------------------------------------------------------------------

  /** Synchronous BVH build (used when a pick needs it before the background build finished). */
  _ensureBVH(obj) {
    if (!obj.bvh) obj.bvh = buildBVH(obj.src.positions, obj.src.indices, obj.src.nT, LEAF_SIZE);
    return obj.bvh;
  }

  _bvhWorkerGet() {
    if (this._bvhWorker === undefined) {
      this._bvhWorker = null;
      const url = typeof Worker !== 'undefined' ? bvhWorkerUrl() : '';
      if (url) {
        try {
          const w = new Worker(url);
          w.onmessage = (e) => this._onBVH(e.data);
          w.onerror = (e) => {
            e.preventDefault();
            w.terminate();
            this._bvhWorker = null; // fall back to idle-time main-thread builds
            this._bvhJob = null;
            this._scheduleBVH();
          };
          this._bvhWorker = w;
        } catch (_) {
          this._bvhWorker = null;
        }
      }
    }
    return this._bvhWorker;
  }

  _onBVH(d) {
    const job = this._bvhJob;
    this._bvhJob = null;
    if (this._disposed) return;
    if (job && job.id === d.id) {
      const obj = job.obj;
      if (this._objects.get(obj.id) === obj && !obj.bvh) obj.bvh = { bb: d.bb, meta: d.meta, order: d.order, nNodes: d.nNodes, ms: d.ms, background: true };
    }
    this._scheduleBVH();
  }

  /**
   * Build missing mesh BVHs in the background, one at a time: in a Web Worker when possible
   * (no main-thread stall even for multi-million-triangle meshes), else at idle time.
   */
  _scheduleBVH() {
    if (this._bvhTimer || this._bvhJob || this._disposed) return;
    this._bvhTimer = setTimeout(() => {
      this._bvhTimer = 0;
      if (this._disposed || this._bvhJob) return;
      const obj = this._list.find((o) => o.kind === 'mesh' && o.pickable && !o.bvh && o.src.nT > 0);
      if (!obj) return;
      const w = this._bvhWorkerGet();
      if (w) {
        const s = obj.src, pos = s.positions.slice(), idx = s.indices ? s.indices.slice() : null;
        const id = (this._bvhJobId = (this._bvhJobId || 0) + 1);
        this._bvhJob = { id, obj };
        w.postMessage({ id, pos, idx, nT: s.nT, leaf: LEAF_SIZE }, idx ? [pos.buffer, idx.buffer] : [pos.buffer]);
        return;
      }
      const run = () => {
        if (this._disposed) return;
        if (this._drag) { this._scheduleBVH(); return; }
        if (!obj.bvh && this._objects.get(obj.id) === obj) this._ensureBVH(obj);
        this._scheduleBVH();
      };
      if (window.requestIdleCallback) window.requestIdleCallback(run, { timeout: 3000 });
      else run();
    }, 300);
  }

  /** Build the pick ray for CSS coordinates into this._rayO/_rayD/_rayTMin (frame must be current). */
  _ray(x, y) {
    const fr = this._fr, cam = this._cam, R = this._R, U = this._U, B = this._B, o = this._rayO, d = this._rayD;
    const nx = (x / this._cssW) * 2 - 1, ny = 1 - (y / this._cssH) * 2;
    const tanY = fr.tanY, tanX = tanY * fr.aspect;
    if (cam.persp) {
      const dx = -B[0] + R[0] * nx * tanX + U[0] * ny * tanY;
      const dy = -B[1] + R[1] * nx * tanX + U[1] * ny * tanY;
      const dz = -B[2] + R[2] * nx * tanX + U[2] * ny * tanY;
      const l = Math.hypot(dx, dy, dz);
      d[0] = dx / l; d[1] = dy / l; d[2] = dz / l;
      o[0] = cam.eye[0]; o[1] = cam.eye[1]; o[2] = cam.eye[2];
      this._rayTMin = fr.near * l;
    } else {
      const halfH = cam.dist * tanY, halfW = halfH * fr.aspect;
      for (let k = 0; k < 3; k++) {
        o[k] = cam.eye[k] + R[k] * nx * halfW + U[k] * ny * halfH - B[k] * fr.near;
        d[k] = -B[k];
      }
      this._rayTMin = 0;
    }
  }

  _clipWorld(obj) {
    if (!this._clip || !obj.clip) return null;
    const n = this._clip.normal, o = this._clip.origin;
    return [n[0], n[1], n[2], -(n[0] * o[0] + n[1] * o[1] + n[2] * o[2])];
  }

  /** Nearest mesh hit along the current ray. allowBuild=false skips meshes without a BVH. */
  _pickMeshes(allowBuild) {
    const o = this._rayO, d = this._rayD, tMin = this._rayTMin;
    let best = null, bestT = Infinity;
    for (const obj of this._list) {
      if (obj.kind !== 'mesh' || !obj.visible || !obj.pickable || !obj.src.nT) continue;
      if (rayBox(o, d, obj.bounds, tMin, bestT) === Infinity) continue;
      if (!obj.bvh) { if (!allowBuild) continue; this._ensureBVH(obj); }
      const s = obj.src;
      if (raycastBVH(obj.bvh, s.positions, s.indices, o, d, tMin, bestT, this._clipWorld(obj), this._hitOut)) {
        bestT = this._hitOut[0];
        best = { obj, t: bestT, tri: this._hitOut[1], u: this._hitOut[2], v: this._hitOut[3] };
      }
    }
    if (!best) return null;
    best.point = [o[0] + d[0] * best.t, o[1] + d[1] * best.t, o[2] + d[2] * best.t];
    best.depth = this._cam.persp ? best.t : best.t + this._fr.near;
    return best;
  }

  /** Screen-space picking of lines, points and glyph bases. */
  _pickScreen(x, y, maxDepth) {
    const tol = this.opts.pickTolerance, tol2 = tol * tol;
    let best = null;
    for (const obj of this._list) {
      if (obj.kind === 'mesh' || !obj.visible || !obj.pickable) continue;
      // reject by projected bounds
      let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity, behind = false;
      for (let i = 0; i < 8; i++) {
        if (!this._worldToCss(boxCorner(obj.bounds, i, _corner), _t3)) { behind = true; break; }
        if (_t3[0] < x0) x0 = _t3[0]; if (_t3[0] > x1) x1 = _t3[0];
        if (_t3[1] < y0) y0 = _t3[1]; if (_t3[1] > y1) y1 = _t3[1];
      }
      if (!behind && (x < x0 - tol || x > x1 + tol || y < y0 - tol || y > y1 + tol)) continue;
      const s = obj.src, n = s.nV, P = s.positions;
      if (!this._projBuf || this._projBuf.length < n * 3) this._projBuf = new Float64Array(Math.max(n * 3, 1024));
      const pb = this._projBuf;
      for (let i = 0; i < n; i++) {
        _corner[0] = P[3 * i]; _corner[1] = P[3 * i + 1]; _corner[2] = P[3 * i + 2];
        if (this._worldToCss(_corner, _t3)) { pb[3 * i] = _t3[0]; pb[3 * i + 1] = _t3[1]; pb[3 * i + 2] = _t3[2]; }
        else pb[3 * i + 2] = -1;
      }
      const clip = this._clipWorld(obj);
      const clipped = (px, py, pz) => clip && clip[0] * px + clip[1] * py + clip[2] * pz + clip[3] > 0;
      const consider = (d2, depth, index, t, ia, ib) => {
        if (d2 > tol2 || depth > maxDepth * (1 + 1e-3) + 1e-12) return;
        if (best && (d2 > best.d2 + 1 || (Math.abs(d2 - best.d2) <= 1 && depth >= best.depth))) return;
        const px = P[3 * ia] + (P[3 * ib] - P[3 * ia]) * t, py = P[3 * ia + 1] + (P[3 * ib + 1] - P[3 * ia + 1]) * t, pz = P[3 * ia + 2] + (P[3 * ib + 2] - P[3 * ia + 2]) * t;
        if (clipped(px, py, pz)) return;
        let sc = null;
        if (s.pointScalars) {
          const a = s.pointScalars[ia], b = s.pointScalars[ib];
          sc = a < -1e37 || b < -1e37 ? NaN : a + (b - a) * t;
        }
        best = { obj, d2, depth, index, point: [px, py, pz], scalar: sc };
      };
      const seg = (ia, ib, index) => {
        if (pb[3 * ia + 2] < 0 || pb[3 * ib + 2] < 0) return;
        const ax = pb[3 * ia], ay = pb[3 * ia + 1], bx = pb[3 * ib], by = pb[3 * ib + 1];
        const vx = bx - ax, vy = by - ay, l2 = vx * vx + vy * vy;
        let t = l2 > 0 ? ((x - ax) * vx + (y - ay) * vy) / l2 : 0;
        t = t < 0 ? 0 : t > 1 ? 1 : t;
        const qx = ax + vx * t - x, qy = ay + vy * t - y;
        consider(qx * qx + qy * qy, pb[3 * ia + 2] + (pb[3 * ib + 2] - pb[3 * ia + 2]) * t, index, t, ia, ib);
      };
      if (obj.kind === 'lines') {
        if (s.polylines) {
          const pl = s.polylines;
          for (let k = 0; k + 1 < pl.length; k++) for (let i = pl[k]; i + 1 < pl[k + 1]; i++) seg(i, i + 1, i);
        } else if (s.indices) {
          for (let i = 0; i + 1 < s.indices.length; i += 2) seg(s.indices[i], s.indices[i + 1], i / 2);
        } else {
          for (let i = 0; i + 1 < n; i += 2) seg(i, i + 1, i / 2);
        }
      } else {
        for (let i = 0; i < n; i++) {
          if (pb[3 * i + 2] < 0) continue;
          const dx = pb[3 * i] - x, dy = pb[3 * i + 1] - y;
          consider(dx * dx + dy * dy, pb[3 * i + 2], i, 0, i, i);
        }
      }
    }
    return best;
  }

  /**
   * Pick the object under a viewport position (client coordinates).
   * Ignores hidden / non-pickable objects and fragments removed by the clip plane.
   * @param {number} clientX
   * @param {number} clientY
   * @returns {{id:string, name:string, kind:string, group:string|null, point:number[], triangle:number,
   *   index:number, scalar:number|null, distance:number}|null}
   *   triangle: original triangle index for meshes (-1 otherwise); index: segment/point index for
   *   lines/points/glyphs; scalar: value of the active colouring (interpolated for point data).
   */
  pick(clientX, clientY) {
    if (!(this._cssW > 0) || this._disposed) return null;
    const rect = this.canvas.getBoundingClientRect();
    const x = clientX - rect.left, y = clientY - rect.top;
    if (x < 0 || y < 0 || x > rect.width || y > rect.height) return null;
    this._computeFrame(this.canvas.width, this.canvas.height, this._dpr);
    this._ray(x, y);
    const mh = this._pickMeshes(true);
    const sh = this._pickScreen(x, y, mh ? mh.depth : Infinity);
    if (sh) {
      const o = sh.obj;
      return { id: o.id, name: o.name, kind: o.kind, group: o.group, point: sh.point, triangle: -1, index: sh.index, scalar: sh.scalar, distance: sh.depth };
    }
    if (!mh) return null;
    const o = mh.obj, s = o.src, mode = this._colorMode(o);
    let scalar = null;
    const cellVal = () => { const v = s.cellScalars[mh.tri]; return v < -1e37 ? NaN : v; };
    const pointVal = () => {
      const ia = s.indices ? s.indices[3 * mh.tri] : 3 * mh.tri, ib = s.indices ? s.indices[3 * mh.tri + 1] : 3 * mh.tri + 1, ic = s.indices ? s.indices[3 * mh.tri + 2] : 3 * mh.tri + 2;
      const a = s.pointScalars[ia], b = s.pointScalars[ib], c = s.pointScalars[ic];
      if (a < -1e37 || b < -1e37 || c < -1e37) return NaN;
      return a * (1 - mh.u - mh.v) + b * mh.u + c * mh.v;
    };
    if (mode === 'cell' || (mode === 'solid' && s.cellScalars)) scalar = cellVal();
    else if (s.pointScalars) scalar = pointVal();
    return {
      id: o.id, name: o.name, kind: 'mesh', group: o.group, point: mh.point, triangle: mh.tri, index: mh.tri,
      scalar, distance: mh.depth, barycentric: [1 - mh.u - mh.v, mh.u, mh.v],
    };
  }

  /** World point under the cursor for navigation (surface if a BVH exists, else focal plane). */
  _navPoint(x, y) {
    this._computeFrame(this.canvas.width, this.canvas.height, this._dpr);
    this._ray(x, y);
    const h = this._pickMeshes(false);
    if (h) return h.point;
    const cam = this._cam, B = this._B, o = this._rayO, d = this._rayD;
    const tx = cam.eye[0] - B[0] * cam.dist, ty = cam.eye[1] - B[1] * cam.dist, tz = cam.eye[2] - B[2] * cam.dist;
    const den = -(d[0] * B[0] + d[1] * B[1] + d[2] * B[2]);
    const t = den > 1e-12 ? -((tx - o[0]) * B[0] + (ty - o[1]) * B[1] + (tz - o[2]) * B[2]) / den : cam.dist;
    return [o[0] + d[0] * t, o[1] + d[1] * t, o[2] + d[2] * t];
  }

  // --------------------------------------------------------------------------
  // Camera operations
  // --------------------------------------------------------------------------

  _rotateAbout(P, q) {
    const cam = this._cam, e = cam.eye;
    qRot(q, e[0] - P[0], e[1] - P[1], e[2] - P[2], _t3);
    e[0] = P[0] + _t3[0]; e[1] = P[1] + _t3[1]; e[2] = P[2] + _t3[2];
    qMul(q, cam.q, cam.q);
    qNormalize(cam.q);
  }

  _orbit(dx, dy) {
    const cam = this._cam, k = Math.PI / Math.max(240, this._cssH || 600), up = this._worldUp();
    if (dx) { qAxisAngle(up[0], up[1], up[2], -dx * k, _qa); this._rotateAbout(cam.pivot, _qa); }
    if (dy) {
      this._updateBasis();
      const R = this._R;
      qAxisAngle(R[0], R[1], R[2], -dy * k, _qa);
      this._rotateAbout(cam.pivot, _qa);
    }
    this._updateBasis();
  }

  _pan(dx, dy, depth) {
    const cam = this._cam;
    this._updateBasis();
    const D = cam.persp && depth > 0 ? depth : cam.dist;
    const wpp = (2 * D * Math.tan(cam.fov / 2)) / Math.max(1, this._cssH);
    const mx = -dx * wpp, my = dy * wpp, R = this._R, U = this._U;
    for (let k = 0; k < 3; k++) {
      const dv = R[k] * mx + U[k] * my;
      cam.eye[k] += dv;
      cam.pivot[k] += dv;
    }
  }

  _zoomAbout(P, f) {
    const cam = this._cam, r = this._sceneRadius();
    const minD = r * 1e-7, maxD = r * 1e5;
    if (cam.dist * f < minD) f = minD / cam.dist;
    if (cam.dist * f > maxD) f = maxD / cam.dist;
    if (!(f > 0) || f === 1) return;
    for (let k = 0; k < 3; k++) cam.eye[k] = P[k] + (cam.eye[k] - P[k]) * f;
    cam.dist *= f;
  }

  _zoomAt(x, y, f) {
    this._zoomAbout(this._navPoint(x, y), f);
    this._camChanged();
  }

  _panDepthAt(x, y) {
    if (!this._cam.persp) return 0;
    const p = this._navPoint(x, y), cam = this._cam, B = this._B;
    return -(B[0] * (p[0] - cam.eye[0]) + B[1] * (p[1] - cam.eye[1]) + B[2] * (p[2] - cam.eye[2]));
  }

  // --------------------------------------------------------------------------
  // Input
  // --------------------------------------------------------------------------

  _local(e) {
    const r = this.canvas.getBoundingClientRect();
    return [e.clientX - r.left, e.clientY - r.top];
  }

  _onPointerDown(e) {
    if (!this.opts.interactive || this._lost) return;
    const c = this.canvas;
    if (e.pointerType === 'touch') {
      e.preventDefault();
      this._touches.set(e.pointerId, { x: e.clientX, y: e.clientY });
      try { c.setPointerCapture(e.pointerId); } catch (_) { /* ignore */ }
      if (this._touches.size === 1) this._startDrag(e, 'orbit');
      else if (this._touches.size === 2) {
        this._drag = null;
        this._showPivot(false);
        this._pinch = this._pinchState();
        const [lx, ly] = this._localXY(this._pinch.mx, this._pinch.my);
        this._pinch.depth = this._panDepthAt(lx, ly);
      }
      return;
    }
    if (this._drag) return;
    let mode = null;
    if (e.button === 0) mode = e.shiftKey ? 'pan' : e.ctrlKey || e.metaKey ? 'zoom' : 'orbit';
    else if (e.button === 1 || e.button === 2) mode = 'pan';
    if (!mode) return;
    if (e.button === 1) e.preventDefault();
    try { c.setPointerCapture(e.pointerId); } catch (_) { /* ignore */ }
    this._startDrag(e, mode);
  }

  _localXY(cx, cy) {
    const r = this.canvas.getBoundingClientRect();
    return [cx - r.left, cy - r.top];
  }

  _pinchState() {
    const pts = [...this._touches.values()];
    const a = pts[0], b = pts[1];
    return { mx: (a.x + b.x) / 2, my: (a.y + b.y) / 2, dist: Math.max(1, Math.hypot(a.x - b.x, a.y - b.y)), depth: 0 };
  }

  _startDrag(e, mode) {
    this._drag = { mode, id: e.pointerId, button: e.button, x0: e.clientX, y0: e.clientY, x: e.clientX, y: e.clientY, t0: performance.now(), moved: false, depth: 0, zoomPt: null, touch: e.pointerType === 'touch' };
  }

  _onPointerMove(e) {
    if (this._touches.has(e.pointerId)) {
      const t = this._touches.get(e.pointerId);
      t.x = e.clientX; t.y = e.clientY;
      if (this._pinch && this._touches.size >= 2) {
        const p = this._pinchState(), q = this._pinch;
        const [lx, ly] = this._localXY(p.mx, p.my);
        this._zoomAbout(this._navPoint(lx, ly), q.dist / p.dist);
        this._pan(p.mx - q.mx, p.my - q.my, q.depth);
        q.mx = p.mx; q.my = p.my; q.dist = p.dist;
        this._camChanged();
        return;
      }
    }
    const d = this._drag;
    if (d && e.pointerId === d.id) {
      if (!d.moved) {
        if (Math.hypot(e.clientX - d.x0, e.clientY - d.y0) < 4) return;
        d.moved = true;
        const [lx, ly] = this._localXY(d.x0, d.y0);
        if (d.mode === 'pan') d.depth = this._panDepthAt(lx, ly);
        if (d.mode === 'zoom') d.zoomPt = this._navPoint(lx, ly);
        if (d.mode === 'orbit') this._showPivot(true);
        this.canvas.dataset.drag = d.mode;
      }
      const dx = e.clientX - d.x, dy = e.clientY - d.y;
      d.x = e.clientX; d.y = e.clientY;
      if (d.mode === 'orbit') this._orbit(dx, dy);
      else if (d.mode === 'pan') this._pan(dx, dy, d.depth);
      else if (d.mode === 'zoom') this._zoomAbout(d.zoomPt, Math.exp(dy * 0.01));
      this._camChanged();
      return;
    }
    if (!d && e.pointerType !== 'touch' && e.buttons === 0 && this._has('hover')) {
      this._hoverEvt = e;
      if (!this._hoverTimer) this._hoverTimer = setTimeout(this._doHover, this.opts.hoverDelay);
    }
  }

  _doHover() {
    this._hoverTimer = 0;
    const e = this._hoverEvt;
    if (!e || this._drag || this._disposed) return;
    const hit = this.pick(e.clientX, e.clientY);
    if (!hit && !this._hoverWasHit) return;
    this._hoverWasHit = !!hit;
    this._emit('hover', hit, e);
  }

  _onPointerUp(e) {
    if (this._touches.has(e.pointerId)) {
      this._touches.delete(e.pointerId);
      if (this._pinch) {
        if (this._touches.size < 2) this._pinch = null;
        this._drag = null;
        return;
      }
    }
    const d = this._drag;
    if (!d || e.pointerId !== d.id) return;
    this._drag = null;
    try { this.canvas.releasePointerCapture(e.pointerId); } catch (_) { /* ignore */ }
    delete this.canvas.dataset.drag;
    if (d.mode === 'orbit') this._showPivot(false);
    if (!d.moved && e.type === 'pointerup' && (d.button === 0 || d.touch) && performance.now() - d.t0 < 800 && this._has('pick')) {
      this._emit('pick', this.pick(e.clientX, e.clientY), e);
    }
  }

  _onPointerLeave() {
    if (this._hoverTimer) { clearTimeout(this._hoverTimer); this._hoverTimer = 0; }
    if (this._hoverWasHit && !this._drag) {
      this._hoverWasHit = false;
      this._emit('hover', null, null);
    }
  }

  _onWheel(e) {
    if (!this.opts.interactive || this._lost) return;
    e.preventDefault();
    let dy = e.deltaY;
    if (e.deltaMode === 1) dy *= 16;
    else if (e.deltaMode === 2) dy *= this._cssH || 800;
    const k = e.ctrlKey ? 0.01 : 0.0012;
    const f = Math.exp(Math.max(-0.7, Math.min(0.7, dy * k)));
    const [x, y] = this._local(e);
    this._zoomAt(x, y, f);
  }

  _onDblClick(e) {
    if (!this.opts.interactive || this._lost) return;
    const hit = this.pick(e.clientX, e.clientY);
    this.setRotationCenter(hit ? hit.point : null);
    this._showPivot(true, 700);
  }

  // --------------------------------------------------------------------------
  // Events
  // --------------------------------------------------------------------------

  /**
   * Subscribe to an event ('pick', 'hover', 'camera').
   * @param {string} event
   * @param {Function} fn
   * @returns {Function} unsubscribe
   */
  on(event, fn) {
    if (typeof fn !== 'function') throw new TypeError('Viewer3D.on: handler must be a function');
    if (!this._listeners.has(event)) this._listeners.set(event, new Set());
    this._listeners.get(event).add(fn);
    return () => this.off(event, fn);
  }

  /** @param {string} event @param {Function} fn */
  off(event, fn) {
    const s = this._listeners.get(event);
    if (s) s.delete(fn);
  }

  _has(event) {
    const s = this._listeners.get(event);
    return !!s && s.size > 0;
  }

  _emit(event, ...args) {
    const s = this._listeners.get(event);
    if (!s) return;
    for (const fn of [...s]) {
      try { fn(...args); } catch (err) { console.error(err); }
    }
  }

  // --------------------------------------------------------------------------
  // Teardown
  // --------------------------------------------------------------------------

  /** Release all GPU resources, observers and DOM nodes. The instance is unusable afterwards. */
  dispose() {
    window.removeEventListener('myfoam:lang', this._onLang);
    if (this._disposed) return;
    if (this._raf) cancelAnimationFrame(this._raf);
    this._raf = 0;
    clearTimeout(this._hoverTimer);
    clearTimeout(this._bvhTimer);
    if (this._bvhWorker) this._bvhWorker.terminate();
    this._bvhWorker = null;
    this._bvhJob = null;
    clearTimeout(this._pivotTimer);
    if (this._ro) this._ro.disconnect();
    if (this._mo) this._mo.disconnect();
    if (this._dprMql) this._dprMql.removeEventListener('change', this._onDpr);
    const c = this.canvas;
    c.removeEventListener('pointerdown', this._onPointerDown);
    c.removeEventListener('pointermove', this._onPointerMove);
    c.removeEventListener('pointerup', this._onPointerUp);
    c.removeEventListener('pointercancel', this._onPointerUp);
    c.removeEventListener('pointerleave', this._onPointerLeave);
    c.removeEventListener('wheel', this._onWheel);
    c.removeEventListener('dblclick', this._onDblClick);
    c.removeEventListener('contextmenu', this._onContextMenu);
    c.removeEventListener('webglcontextlost', this._onLost);
    c.removeEventListener('webglcontextrestored', this._onRestored);
    const gl = this.gl;
    if (gl && !this._lost) {
      for (const obj of this._list) this._freeGpu(obj.gpu);
      for (const pr of [this._progMesh, this._progGlyph, this._progLine, this._progBg]) if (pr) gl.deleteProgram(pr.p);
      for (const r of [this._cmapTex, this._dummyTex, this._emptyVao, this._zeroBuf, this._oneBuf, this._cornerBuf, this._arrowBuf, this._bboxBuf, this._bboxIdx, this._bboxVao]) this._del(r);
      const ext = gl.getExtension('WEBGL_lose_context');
      if (ext) ext.loseContext();
    }
    this._disposed = true;
    this._objects.clear();
    this._list.length = 0;
    this._markers.clear();
    this._listeners.clear();
    this.root.remove();
    this.gl = null;
  }
}

export default Viewer3D;
