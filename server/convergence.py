"""Convergence summary of a solver run: residual drop vs residualControl targets, divergence, and whether monitored
quantities (Cd, Cl, patch flow...) have settled. Pure functions over a LogMonitor + the case files."""

from __future__ import annotations

import math
import os
import re

import foamdict as fd

SETTLE_REL = 0.01          # relative drift of a monitored quantity between the last two windows


def residual_targets(case):
    """{field: tolerance} from fvSolution residualControl (SIMPLE / PIMPLE outerCorrectorResidualControl / PISO)."""
    out = {}
    p = os.path.join(case, "system", "fvSolution")
    try:
        doc = fd.load(p)
    except Exception:  # noqa
        return out
    for algo, key in (("SIMPLE", "residualControl"), ("PIMPLE", "outerCorrectorResidualControl"), ("PIMPLE", "residualControl"),
                      ("PISO", "residualControl"), ("potentialFlow", "residualControl")):
        d = doc.get([algo, key])
        if isinstance(d, dict):
            for k, v in d.items():
                if k.startswith("__"):
                    continue
                tol = None
                if isinstance(v, dict):
                    v = v.get("tolerance")
                try:
                    tol = float(str(v).strip().rstrip(";"))
                except (TypeError, ValueError):
                    continue
                out[k] = tol
            if out:
                break
    return out


def target_for(targets, field):
    base = field.split("@")[0]
    for name in (base, "U" if re.fullmatch(r"U[xyz]", base) else None):
        if name:
            v = fd.lookup(targets, name)
            if v is not None:
                return v
    return None


def _decades(first, last):
    if first and last and first > 0 and last > 0:
        return math.log10(first / last)
    return None


def field_stats(mon, targets):
    out = []
    for f, pts in mon.res.items():
        if not pts:
            continue
        vals = [p[1] for p in pts]
        first, last = vals[0], vals[-1]
        tgt = target_for(targets, f)
        entry = {"field": f, "first": first, "last": last, "decades": _decades(max(vals[:3]), last),
                 "target": tgt, "met": (last <= tgt) if (tgt is not None and last == last) else None}
        # stagnation: residual not dropping over the last 20% of a long run
        n = len(vals)
        if n >= 100:
            a = sorted(vals[int(n * 0.6):int(n * 0.8)])
            b = sorted(vals[int(n * 0.8):])
            if a and b:
                ma, mb = a[len(a) // 2], b[len(b) // 2]
                entry["stalled"] = bool(ma > 0 and mb / ma > 0.9)
        out.append(entry)
    return out


_TABLE_CACHE = {}


def _table(path):
    import cases as CS
    st = os.stat(path)
    key = (path, st.st_size, st.st_mtime)
    hit = _TABLE_CACHE.get(path)
    if hit and hit[0] == key:
        return hit[1]
    t = CS.read_table(path)
    _TABLE_CACHE[path] = (key, t)
    if len(_TABLE_CACHE) > 24:
        _TABLE_CACHE.pop(next(iter(_TABLE_CACHE)))
    return t


def monitored_quantities(case, max_files=6):
    """Last-window statistics of force coefficients / patch values written by function objects."""
    import cases as CS
    items = [i for i in CS.list_postprocessing(case) if i["kind"] == "data"
             and re.search(r"(forceCoeffs|forces|surfaceFieldValue|volFieldValue|flowRate|patchAverage)", i["fo"], re.I)]
    best = {}
    for i in items:         # newest file per (function object, file name)
        k = (i["fo"].split("/")[0], re.sub(r"_\d+(?=\.\w+$)", "", i["file"]))
        if k not in best or i["mtime"] > best[k]["mtime"]:
            best[k] = i
    out = []
    for (fo, _), it in list(best.items())[:max_files]:
        try:
            t = _table(os.path.join(case, it["path"]))
        except Exception:  # noqa
            continue
        cols = t.get("columns") or []
        if len(cols) < 2:
            continue
        for c in cols[1:]:
            nm = c["name"]
            if not re.match(r"^(Cd|Cl|Cs|Cm|CmPitch|CdRear|CdFront|sum|areaAverage|areaIntegrate|volAverage|volIntegrate|weightedAverage|average|total)", nm, re.I):
                continue
            if re.search(r"(_x|_y|_z)$", nm) and not re.match(r"^(sum|areaAverage|areaIntegrate)", nm):
                continue
            v = [x for x in c["values"] if isinstance(x, (int, float)) and x == x]
            n = len(v)
            if n < 12:
                continue
            w = max(6, n // 10)
            m1 = sum(v[-w:]) / w
            m0 = sum(v[-2 * w:-w]) / w
            span = max(abs(x) for x in v) or 1.0
            drift = abs(m1 - m0) / max(abs(m1), 0.02 * span, 1e-30)
            out.append({"name": nm, "fo": fo, "last": v[-1], "mean": m1, "drift": drift, "n": n, "settled": drift < SETTLE_REL})
            if len(out) >= 8:
                return out
    return out


def summary(case, mon, app=None, running=False, rc=None):
    """Verdict for one solver step (mon: LogMonitor)."""
    import diagnose as DG
    import catalog as C
    steady = bool(C.SOLVERS.get(app or "", {}).get("steady"))
    targets = residual_targets(case) if steady or app else {}
    fields = field_stats(mon, targets)
    info = DG.residual_analysis(mon) if mon.res else {}
    n = len(mon.times)
    out = {"steady": steady, "targets": targets, "fields": fields, "nIterations": n, "monitored": [],
           "converged": bool(mon.converged), "iterations": (mon.converged or {}).get("iterations")}
    try:
        out["monitored"] = monitored_quantities(case)
    except Exception:  # noqa
        pass
    worst = max(fields, key=lambda x: x["last"] if x["last"] == x["last"] else 1e300) if fields else None
    dec = [f["decades"] for f in fields if f["decades"] is not None]
    mdec = max(dec) if dec else None
    allset = [m for m in out["monitored"]]
    mon_ok = bool(allset) and all(m["settled"] for m in allset)
    mon_bad = [m for m in allset if not m["settled"]]

    crashed = rc is not None and rc != 0 and not running
    if mon.fatal or mon.signals or info.get("diverging") or crashed:
        v, level = "diverged", "error"
        text = "Çözücü ıraksadı veya çöktü" + (f" (çıkış kodu {rc})" if crashed else "") + " — Teşhis panelindeki nedenlere bakın."
    elif mon.converged:
        v, level = "converged", "ok"
        it = mon.converged.get("iterations")
        text = f"Yakınsadı: residualControl ölçütleri {it if it else n} iterasyonda sağlandı."
        if allset:
            text += " İzlenen büyüklükler " + ("oturdu." if mon_ok else "henüz oturmadı: " + ", ".join(m["name"] for m in mon_bad[:3]) + ".")
            if not mon_ok:
                level = "warn"
    elif running:
        v, level = "running", "info"
        # whole sentences (not concatenated pieces) so the interface dictionaries can translate them
        if worst and mdec is not None:
            text = f"Çalışıyor — {n} adım, en yüksek residual {worst['field']} = {worst['last']:.2g} ({mdec:.1f} dekad düştü)."
        elif worst:
            text = f"Çalışıyor — {n} adım, en yüksek residual {worst['field']} = {worst['last']:.2g}."
        else:
            text = f"Çalışıyor — {n} adım."
    elif not steady:
        v, level = "transient", "info"
        text = "Geçici (transient) çözüm: residual yakınsama ölçütü değildir."
        if allset:
            text += " İzlenen büyüklükler " + ("oturdu." if mon_ok else "hâlâ değişiyor: " + ", ".join(m["name"] for m in mon_bad[:3]) + ".")
            level = "ok" if mon_ok else "warn"
    elif fields and all(f["met"] for f in fields if f["met"] is not None) and any(f["met"] is not None for f in fields):
        v, level = "targets-met", "ok"
        text = "Residual hedefleri sağlandı (son değerler hedefin altında)."
    else:
        v, level = "not-converged", "warn"
        bad = [f for f in fields if f["met"] is False]
        if bad:
            b = max(bad, key=lambda x: x["last"] / (x["target"] or 1))
            text = f"Yakınsamadı: {b['field']} residual'ı {b['last']:.2g}, hedef {b['target']:g}."
        elif mdec is not None:
            text = f"residualControl tanımlı değil; residual en çok {mdec:.1f} dekad düştü" + (" (≥3 dekad iyi bir işarettir)." if mdec >= 3 else " — yeterli görünmüyor.")
            level = "info" if mdec >= 3 else "warn"
        else:
            text = "Residual verisi yok."
            level = "info"
        if any(f.get("stalled") for f in fields):
            text += " Residual'lar son aşamada düşmüyor (durağan)."
        if allset and mon_ok and level == "warn":
            text += " İzlenen büyüklükler oturmuş görünüyor."
    out.update({"verdict": v, "level": level, "text": text})
    return out
