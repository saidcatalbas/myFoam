"""Line charts for reports without third-party packages.

svg_chart() draws a light-themed chart (title, axes, ticks, log axis, legend) as SVG text: used inline in HTML reports
and rasterised by the browser for DOCX reports. png_chart() draws the same layout with numpy into a PNG (own encoder)
for reports made without a browser (API / tests); it has numeric tick labels only (tiny built-in digit font), so the
legend and the axis titles go into the document text next to it.
"""

from __future__ import annotations

import math
import struct
import zlib
from xml.sax.saxutils import escape

import numpy as np

PALETTE = ["#1f6fd1", "#e8710a", "#1e9e4a", "#d93838", "#8a5cd1", "#a57f1d", "#d1489b", "#6b7280", "#7ea000", "#0f9fb0"]


def color(i):
    return PALETTE[i % len(PALETTE)]


# ---------------------------------------------------------------------------------------------
# scales and ticks

def _nice(raw):
    if not raw > 0 or not math.isfinite(raw):
        return 1.0
    p = 10 ** math.floor(math.log10(raw))
    f = raw / p
    return (1 if f <= 1 else 2 if f <= 2 else 2.5 if f <= 2.5 else 5 if f <= 5 else 10) * p


def lin_ticks(lo, hi, n=6):
    step = _nice((hi - lo) / max(1, n))
    k0, k1 = math.ceil(lo / step - 1e-9), math.floor(hi / step + 1e-9)
    return [0.0 if abs(k * step) < step * 1e-9 else k * step for k in range(k0, k1 + 1)][:60]


def fmt_tick(v, step=None):
    if v == 0:
        return "0"
    a = abs(v)
    if a >= 1e5 or a < 1e-3:
        m, e = f"{v:.1e}".split("e")
        m = m.rstrip("0").rstrip(".")
        return f"{m}e{int(e)}"
    if step is not None and step > 0:
        d = max(0, -int(math.floor(math.log10(step) + 1e-9)))
        return f"{v:.{min(d + 1, 6)}f}".rstrip("0").rstrip(".") if d > 0 else f"{v:.0f}"
    return f"{v:.4g}"


def _layout(series, logy, xlim=None, ylim=None, extra_y=()):
    xs, ys = [], []
    for s in series:
        x = np.asarray(s["x"], float)
        y = np.asarray(s["y"], float)
        ok = np.isfinite(x) & np.isfinite(y)
        if logy:
            ok &= y > 0
        xs.append(x[ok])
        ys.append(y[ok])
    allx = np.concatenate(xs) if xs else np.zeros(0)
    ally = np.concatenate(ys) if ys else np.zeros(0)
    ex = np.array([v for v in extra_y if v is not None and math.isfinite(v) and (v > 0 or not logy)], float)
    if len(ally) and len(ex):
        ally = np.concatenate([ally, ex])
    x0, x1 = (float(allx.min()), float(allx.max())) if len(allx) else (0.0, 1.0)
    if xlim:
        x0, x1 = xlim
    if x1 <= x0:
        x0, x1 = x0 - 0.5, x0 + 0.5
    if logy:
        y0, y1 = (float(ally.min()), float(ally.max())) if len(ally) else (1e-6, 1.0)
        ly0, ly1 = math.floor(math.log10(y0)), math.ceil(math.log10(y1))
        if ly1 <= ly0:
            ly1 = ly0 + 1
        y0, y1 = 10.0 ** ly0, 10.0 ** ly1
    else:
        y0, y1 = (float(ally.min()), float(ally.max())) if len(ally) else (0.0, 1.0)
        if ylim:
            y0, y1 = ylim
        if y1 <= y0:
            y0, y1 = y0 - 0.5, y0 + 0.5
        pad = 0.05 * (y1 - y0)
        y0, y1 = y0 - pad, y1 + pad
    xt = lin_ticks(x0, x1, 7)
    if logy:
        ly0, ly1 = int(round(math.log10(y0))), int(round(math.log10(y1)))
        stepd = max(1, math.ceil((ly1 - ly0) / 8))
        yt = [10.0 ** e for e in range(ly0, ly1 + 1, stepd)]
    else:
        yt = lin_ticks(y0, y1, 6)
    xstep = (xt[1] - xt[0]) if len(xt) > 1 else None
    ystep = (yt[1] - yt[0]) if len(yt) > 1 and not logy else None
    return {"x0": x0, "x1": x1, "y0": y0, "y1": y1, "xt": xt, "yt": yt, "xs": xs, "ys": ys,
            "xl": [fmt_tick(v, xstep) for v in xt],
            "yl": [(f"1e{int(round(math.log10(v)))}" if logy else fmt_tick(v, ystep)) for v in yt]}


def _mapper(L, logy, left, top, w, h):
    x0, x1, y0, y1 = L["x0"], L["x1"], L["y0"], L["y1"]
    if logy:
        ly0, ly1 = math.log10(y0), math.log10(y1)

        def fy(y):
            return top + h - (np.log10(np.maximum(y, 1e-300)) - ly0) / (ly1 - ly0) * h
    else:
        def fy(y):
            return top + h - (np.asarray(y, float) - y0) / (y1 - y0) * h

    def fx(x):
        return left + (np.asarray(x, float) - x0) / (x1 - x0) * w
    return fx, fy


def _decimate(x, y, maxn=3000):
    n = len(x)
    if n <= maxn:
        return x, y
    idx = np.unique(np.linspace(0, n - 1, maxn).astype(int))
    return x[idx], y[idx]


# ---------------------------------------------------------------------------------------------
# SVG

def svg_chart(series, title="", xlabel="", ylabel="", logy=False, width=860, height=400, hlines=None, xlim=None, ylim=None):
    """series: [{name, x, y, color?, dash?}]; hlines: [{y, label, color}]"""
    L = _layout(series, logy, xlim, ylim, [hl.get("y") for hl in hlines or []])
    left, right, top, bottom = 74, 18, 40 if title else 16, 52
    legend_rows = (len(series) + 5) // 6 if len(series) > 1 else 0
    H = height + legend_rows * 20 + (8 if legend_rows else 0)
    w, h = width - left - right, height - top - bottom
    fx, fy = _mapper(L, logy, left, top, w, h)
    o = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{H}" viewBox="0 0 {width} {H}" '
         f'font-family="Segoe UI, Arial, Helvetica, sans-serif" font-size="12">',
         f'<rect x="0" y="0" width="{width}" height="{H}" fill="#ffffff"/>']
    if title:
        o.append(f'<text x="{width / 2:.1f}" y="22" text-anchor="middle" font-size="14" font-weight="600" fill="#1f2937">{escape(title)}</text>')
    o.append(f'<rect x="{left}" y="{top}" width="{w}" height="{h}" fill="#ffffff" stroke="#9ca3af"/>')
    for v, lab in zip(L["xt"], L["xl"]):
        X = float(fx(v))
        o.append(f'<line x1="{X:.1f}" y1="{top}" x2="{X:.1f}" y2="{top + h}" stroke="#e5e7eb"/>')
        o.append(f'<text x="{X:.1f}" y="{top + h + 16}" text-anchor="middle" fill="#4b5563">{escape(lab)}</text>')
    for v, lab in zip(L["yt"], L["yl"]):
        Y = float(fy(v))
        o.append(f'<line x1="{left}" y1="{Y:.1f}" x2="{left + w}" y2="{Y:.1f}" stroke="#e5e7eb"/>')
        o.append(f'<text x="{left - 6}" y="{Y + 4:.1f}" text-anchor="end" fill="#4b5563">{escape(lab)}</text>')
    if xlabel:
        o.append(f'<text x="{left + w / 2:.1f}" y="{top + h + 36}" text-anchor="middle" fill="#374151">{escape(xlabel)}</text>')
    if ylabel:
        o.append(f'<text transform="translate(16 {top + h / 2:.1f}) rotate(-90)" text-anchor="middle" fill="#374151">{escape(ylabel)}</text>')
    o.append(f'<clipPath id="pc"><rect x="{left}" y="{top}" width="{w}" height="{h}"/></clipPath><g clip-path="url(#pc)">')
    for i, s in enumerate(series):
        x, y = _decimate(L["xs"][i], L["ys"][i])
        if not len(x):
            continue
        X, Y = fx(x), fy(y)
        pts = " ".join(f"{a:.1f},{b:.1f}" for a, b in zip(X, Y))
        dash = ' stroke-dasharray="6 4"' if s.get("dash") else ""
        o.append(f'<polyline points="{pts}" fill="none" stroke="{s.get("color") or color(i)}" stroke-width="1.6"{dash}/>')
    for hl in hlines or []:
        yv = hl.get("y")
        if yv is None or (logy and yv <= 0) or not (L["y0"] <= yv <= L["y1"]):
            continue
        Y = float(fy(yv))
        c = hl.get("color") or "#b45309"
        o.append(f'<line x1="{left}" y1="{Y:.1f}" x2="{left + w}" y2="{Y:.1f}" stroke="{c}" stroke-dasharray="5 4"/>')
        if hl.get("label"):
            o.append(f'<text x="{left + w - 4}" y="{Y - 4:.1f}" text-anchor="end" font-size="11" fill="{c}">{escape(hl["label"])}</text>')
    o.append("</g>")
    if legend_rows:
        y = height + 12
        for i, s in enumerate(series):
            col, row = i % 6, i // 6
            X = left + col * (w / 6)
            Y = y + row * 20
            o.append(f'<line x1="{X:.1f}" y1="{Y - 4}" x2="{X + 18:.1f}" y2="{Y - 4}" stroke="{s.get("color") or color(i)}" stroke-width="2.5"/>')
            o.append(f'<text x="{X + 24:.1f}" y="{Y}" fill="#374151">{escape(str(s["name"]))}</text>')
    o.append("</svg>")
    return "".join(o)


# ---------------------------------------------------------------------------------------------
# PNG (numpy raster)

_FONT = {   # 5x7 digits and the characters of tick labels
    "0": ["01110", "10001", "10011", "10101", "11001", "10001", "01110"],
    "1": ["00100", "01100", "00100", "00100", "00100", "00100", "01110"],
    "2": ["01110", "10001", "00001", "00010", "00100", "01000", "11111"],
    "3": ["11110", "00001", "00001", "01110", "00001", "00001", "11110"],
    "4": ["00010", "00110", "01010", "10010", "11111", "00010", "00010"],
    "5": ["11111", "10000", "11110", "00001", "00001", "10001", "01110"],
    "6": ["00110", "01000", "10000", "11110", "10001", "10001", "01110"],
    "7": ["11111", "00001", "00010", "00100", "01000", "01000", "01000"],
    "8": ["01110", "10001", "10001", "01110", "10001", "10001", "01110"],
    "9": ["01110", "10001", "10001", "01111", "00001", "00010", "01100"],
    ".": ["00000", "00000", "00000", "00000", "00000", "01100", "01100"],
    "-": ["00000", "00000", "00000", "11111", "00000", "00000", "00000"],
    "+": ["00000", "00100", "00100", "11111", "00100", "00100", "00000"],
    "e": ["00000", "00000", "01110", "10001", "11111", "10000", "01110"],
    " ": ["00000"] * 7,
}


def _rgb(hexc):
    hexc = hexc.lstrip("#")
    return np.array([int(hexc[i:i + 2], 16) for i in (0, 2, 4)], np.uint8)


def _text(img, s, x, y, scale=2, col=(75, 85, 99), anchor="left"):
    w = len(s) * 6 * scale - scale
    if anchor == "middle":
        x -= w // 2
    elif anchor == "end":
        x -= w
    H, W = img.shape[:2]
    for k, ch in enumerate(s):
        g = _FONT.get(ch)
        if not g:
            continue
        for r, bits in enumerate(g):
            for c, b in enumerate(bits):
                if b == "1":
                    y0, x0 = y + r * scale, x + (k * 6 + c) * scale
                    if 0 <= y0 and y0 + scale <= H and 0 <= x0 and x0 + scale <= W:
                        img[y0:y0 + scale, x0:x0 + scale] = col


def _hline(img, y, x0, x1, col):
    y = int(round(y))
    if 0 <= y < img.shape[0]:
        img[y, max(0, int(x0)):min(img.shape[1], int(x1) + 1)] = col


def _vline(img, x, y0, y1, col):
    x = int(round(x))
    if 0 <= x < img.shape[1]:
        img[max(0, int(y0)):min(img.shape[0], int(y1) + 1), x] = col


def _polyline(img, X, Y, col, clip, thick=2):
    if len(X) < 2:
        return
    x0, y0, x1, y1 = clip
    dx, dy = np.diff(X), np.diff(Y)
    steps = np.maximum(np.ceil(np.maximum(np.abs(dx), np.abs(dy))).astype(int), 1)
    seg = np.repeat(np.arange(len(dx)), steps)
    frac = (np.arange(steps.sum()) - np.repeat(np.cumsum(steps) - steps, steps)) / np.repeat(steps, steps)
    px = X[seg] + dx[seg] * frac
    py = Y[seg] + dy[seg] * frac
    px = np.append(px, X[-1])
    py = np.append(py, Y[-1])
    for ox in range(thick):
        for oy in range(thick):
            xi = np.round(px).astype(int) + ox - thick // 2
            yi = np.round(py).astype(int) + oy - thick // 2
            ok = (xi >= x0) & (xi <= x1) & (yi >= y0) & (yi <= y1)
            img[yi[ok], xi[ok]] = col


def png_encode(img):
    """RGB uint8 (H,W,3) -> PNG bytes."""
    H, W = img.shape[:2]
    raw = np.zeros((H, W * 3 + 1), np.uint8)
    raw[:, 1:] = img.reshape(H, W * 3)

    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", W, H, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw.tobytes(), 6)) + chunk(b"IEND", b""))


def png_size(data):
    """(width, height) of PNG bytes (IHDR), or None."""
    if len(data) >= 24 and data[:8] == b"\x89PNG\r\n\x1a\n" and data[12:16] == b"IHDR":
        return struct.unpack(">II", data[16:24])
    return None


def png_chart(series, logy=False, width=1200, height=520, hlines=None, xlim=None, ylim=None):
    L = _layout(series, logy, xlim, ylim, [hl.get("y") for hl in hlines or []])
    left, right, top, bottom = 110, 24, 20, 50
    w, h = width - left - right, height - top - bottom
    fx, fy = _mapper(L, logy, left, top, w, h)
    img = np.full((height, width, 3), 255, np.uint8)
    grid, frame = np.array([229, 231, 235], np.uint8), np.array([156, 163, 175], np.uint8)
    for v, lab in zip(L["xt"], L["xl"]):
        X = float(fx(v))
        _vline(img, X, top, top + h, grid)
        _text(img, lab, int(X), top + h + 10, anchor="middle")
    for v, lab in zip(L["yt"], L["yl"]):
        Y = float(fy(v))
        _hline(img, Y, left, left + w, grid)
        _text(img, lab, left - 10, int(Y) - 7, anchor="end")
    for hl in hlines or []:
        yv = hl.get("y")
        if yv is None or (logy and yv <= 0) or not (L["y0"] <= yv <= L["y1"]):
            continue
        Y = float(fy(yv))
        c = _rgb(hl.get("color") or "#b45309")
        for xx in range(left, left + w, 10):
            _hline(img, Y, xx, xx + 5, c)
    _hline(img, top, left, left + w, frame)
    _hline(img, top + h, left, left + w, frame)
    _vline(img, left, top, top + h, frame)
    _vline(img, left + w, top, top + h, frame)
    clip = (left + 1, top + 1, left + w - 1, top + h - 1)
    for i, s in enumerate(series):
        x, y = _decimate(L["xs"][i], L["ys"][i], 6000)
        if len(x):
            _polyline(img, np.asarray(fx(x), float), np.asarray(fy(y), float), _rgb(s.get("color") or color(i)), clip)
    return png_encode(img)
