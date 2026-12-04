"""Signal processing for postProcessing time series (probes, forces, forceCoeffs …).

spectrum(): the transient is dropped (t >= t_start), the samples are resampled onto a uniform grid (solvers with
adjustTimeStep write unevenly spaced samples), detrended (mean or least-squares line), multiplied by a periodic Hann
window and transformed with numpy's rfft. The result is the single-sided AMPLITUDE spectrum: a pure sine of amplitude
A shows a peak of height ~A. The dominant frequency is refined between bins (Gaussian interpolation of the peak);
the Strouhal number is St = f * L / U.

(Named sigproc, not signal: a module called signal.py would shadow the standard library.)
"""

from __future__ import annotations

import math

import numpy as np


class SignalError(ValueError):
    pass


MAX_N = 1 << 21            # resampled points (enough for any postProcessing table myFoam reads)


def clean(t, y):
    """Finite samples sorted by time; a repeated time (restart overlap) keeps its last value."""
    t = np.asarray(t, dtype=float).ravel()
    y = np.asarray(y, dtype=float).ravel()
    n = min(len(t), len(y))
    t, y = t[:n], y[:n]
    ok = np.isfinite(t) & np.isfinite(y)
    t, y = t[ok], y[ok]
    order = np.argsort(t, kind="stable")
    t, y = t[order], y[order]
    if len(t) > 1:
        keep = np.ones(len(t), bool)
        keep[:-1] = t[1:] > t[:-1]
        t, y = t[keep], y[keep]
    return t, y


def uniform(t, y, n=None):
    """Linear resampling onto n equally spaced times (default: span / median step + 1).
    Returns (tu, yu, info) with info = {dtMedian, dtMin, dtMax, wasUniform}."""
    t, y = clean(t, y)
    if len(t) < 8:
        raise SignalError("too few samples")
    span = float(t[-1] - t[0])
    if not span > 0:
        raise SignalError("zero time span")
    d = np.diff(t)
    dt = float(np.median(d))
    if not dt > 0:
        dt = span / (len(t) - 1)
    if n is None:
        n = int(round(span / dt)) + 1
    n = int(min(max(n, 8), MAX_N))
    tu = np.linspace(t[0], t[-1], n)
    yu = np.interp(tu, t, y)
    info = {"dtMedian": dt, "dtMin": float(d.min()), "dtMax": float(d.max()),
            "wasUniform": bool(d.max() <= d.min() * 1.01 + 1e-15)}
    return tu, yu, info


def hann(n):
    """Periodic Hann window (the spectral-analysis form: w[0] = 0, symmetric about n/2)."""
    k = np.arange(n)
    return 0.5 - 0.5 * np.cos(2.0 * np.pi * k / n)


def detrend(t, y, mode="linear"):
    if mode in ("linear", "line"):
        x = t - t[0]
        c = np.polyfit(x, y, 1)
        return y - np.polyval(c, x)
    if mode in ("mean", "constant"):
        return y - y.mean()
    return y.copy()


def _peak_refine(amp, k):
    """Gaussian (log-parabolic) interpolation of a spectral peak at bin k -> (fractional bin, amplitude)."""
    if k <= 0 or k >= len(amp) - 1:
        return float(k), float(amp[k])
    a, b, c = amp[k - 1], amp[k], amp[k + 1]
    if a <= 0 or b <= 0 or c <= 0:
        return float(k), float(b)
    la, lb, lc = math.log(a), math.log(b), math.log(c)
    den = la - 2 * lb + lc
    if den >= 0:
        return float(k), float(b)
    delta = 0.5 * (la - lc) / den
    delta = max(-0.5, min(0.5, delta))
    return k + delta, float(math.exp(lb - 0.25 * (la - lc) * delta))


def _decimate_peaks(f, a, max_points):
    """Peak-preserving reduction of a long spectrum for plotting (max of each group of bins)."""
    n = len(f)
    if n <= max_points:
        return f, a
    g = int(math.ceil(n / max_points))
    m = n // g * g
    A = a[:m].reshape(-1, g)
    idx = A.argmax(1) + np.arange(0, m, g)
    f2, a2 = f[idx], a[idx]
    if m < n:
        j = m + int(a[m:].argmax())
        f2, a2 = np.append(f2, f[j]), np.append(a2, a[j])
    return f2, a2


def spectrum(t, y, t_start=None, t_end=None, detrend_mode="linear", window="hann", max_points=4000, n_peaks=5):
    """Amplitude spectrum of y(t). Returns a JSON-able dict:
    f, amp (plot data, possibly peak-decimated), fDominant, ampDominant, df, fs, fNyquist, n, tStart, tEnd, mean,
    rms (of the detrended signal), peaks [{f, amp}], resample info."""
    t, y = clean(t, y)
    if t_start is not None:
        sel = t >= float(t_start)
        t, y = t[sel], y[sel]
    if t_end is not None:
        sel = t <= float(t_end)
        t, y = t[sel], y[sel]
    if len(t) < 8:
        raise SignalError("too few samples after the start time")
    tu, yu, info = uniform(t, y)
    n = len(tu)
    dt = float(tu[1] - tu[0])
    mean = float(yu.mean())
    x = detrend(tu, yu, detrend_mode)
    if window in ("hann", "hanning"):
        w = hann(n)
    else:
        w = np.ones(n)
    cg = float(w.mean()) or 1.0
    X = np.fft.rfft(x * w)
    amp = np.abs(X) / (n * cg)
    if n % 2 == 0:
        amp[1:-1] *= 2.0
    else:
        amp[1:] *= 2.0
    f = np.fft.rfftfreq(n, d=dt)
    df = float(f[1] - f[0]) if len(f) > 1 else 0.0
    out = {"n": int(n), "nRaw": int(len(t)), "dt": dt, "fs": 1.0 / dt, "fNyquist": 0.5 / dt, "df": df,
           "tStart": float(tu[0]), "tEnd": float(tu[-1]), "mean": mean, "rms": float(np.sqrt(np.mean(x * x))),
           "detrend": detrend_mode, "window": window, "resample": info, "fDominant": None, "ampDominant": None, "peaks": []}
    if len(amp) > 2:
        k = int(np.argmax(amp[1:])) + 1          # DC excluded
        kf, ka = _peak_refine(amp, k)
        out["fDominant"] = kf * df
        out["ampDominant"] = ka
        out["period"] = 1.0 / out["fDominant"] if out["fDominant"] > 0 else None
        out["cycles"] = (tu[-1] - tu[0]) * out["fDominant"]
        # local maxima, largest first
        a = amp
        loc = np.nonzero((a[1:-1] > a[:-2]) & (a[1:-1] >= a[2:]))[0] + 1
        loc = loc[a[loc] >= 0.01 * a[k]]            # ignore numerical noise far below the dominant peak
        loc = loc[np.argsort(-a[loc])][:n_peaks]
        for j in loc:
            jf, ja = _peak_refine(a, int(j))
            out["peaks"].append({"f": jf * df, "amp": ja})
    fp, ap = _decimate_peaks(f, amp, max_points)
    out["f"] = fp.tolist()
    out["amp"] = ap.tolist()
    return out


def strouhal(f, L, U):
    try:
        f, L, U = float(f), float(L), float(U)
    except (TypeError, ValueError):
        return None
    if not (U != 0 and math.isfinite(f) and math.isfinite(L)):
        return None
    return f * L / U


def table_signal(table, column, time_column=None):
    """(t, y) of a column of a cases.read_table() result; the first column is time unless named."""
    cols = table.get("columns") or []
    if len(cols) < 2:
        raise SignalError("table has no data columns")
    tc = cols[0]
    if time_column:
        tc = next((c for c in cols if c["name"] == time_column), tc)
    yc = next((c for c in cols if c["name"] == column), None)
    if yc is None:
        raise SignalError(f"column not found: {column}")
    nan = float("nan")
    t = [v if isinstance(v, (int, float)) else nan for v in tc["values"]]
    y = [v if isinstance(v, (int, float)) else nan for v in yc["values"]]
    return np.array(t, float), np.array(y, float)
