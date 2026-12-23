"""Parametric studies, mesh independence (Grid Convergence Index) and case comparison.

A study belongs to a base case and lives in a folder next to it (<case>_study, <case>_gci, <case>_study_2 …):

  <cases>/cavity/                          the user's case (only read, never written)
  <cases>/cavity_study/study.json          definition, variant list, status and collected results
  <cases>/cavity_study/cavity__U_1.5/      one complete case per variant (copy without results)

Every variant is an ordinary case: its pipeline (mesh when needed, solver) runs as a normal job of the job manager,
so it shows up in the job list and can be opened, run and post-processed like any other case.

Mesh independence follows Celik et al. (2008), "Procedure for Estimation and Reporting of Uncertainty Due to
Discretization in CFD Applications", ASME J. Fluids Eng. 130(7), 078001: representative cell size h, refinement
ratios r21/r32, apparent order p by fixed-point iteration, extrapolated value, approximate/extrapolated relative
errors and GCI_fine = 1.25 e_a / (r^p - 1).

Pure functions (gci3, blockMesh scaling, parameter editing, result collection, comparison) are kept free of the
HTTP layer; ext_study.py exposes them and wires the Runner to the job manager.
"""
from __future__ import annotations

import itertools
import json
import math
import os
import re
import shutil
import threading
import time

import numpy as np

import cadzones as CZ
import cases as CS
import cht as CH
import foamdict as fd
import geomvariant as GV
import mesh2d as M2
import polymesh as pm

STUDY_FILE = "study.json"
VARIANT_META = ".myfoam/study_variant.json"
MAX_VARIANTS = 200
MAX_GEOMETRIES = 50              # CAD parameter value combinations (each one is evaluated and uploaded by the browser)
GEOM_ID = re.compile(r"g\d{2,3}")          # geometry ids are path components (<study>/geom/<id>): nothing else
CAD_MODEL = re.compile(r"[\w.\-]{1,64}")    # CAD model names (cad/<name>.json)
SENT_DIR = ("cad", ".exported")           # POST /api/cad/export keeps here the model it sent (the base geometry)
STUDY_MODEL = "model.json"                # <study>/geom/model.json: that copy, frozen when the study is created
FS = 1.25                       # safety factor of the GCI for three-grid studies (Celik et al. 2008)
NUM = r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?"
NUM_RE = re.compile(NUM)
VEC_RE = re.compile(r"\(\s*(" + NUM + r")\s+(" + NUM + r")\s+(" + NUM + r")\s*\)")


class StudyError(ValueError):
    pass


def fmtnum(v):
    """Compact number text for dictionaries and folder names (1.5, 1e-05, 20)."""
    v = float(v)
    if v == int(v) and abs(v) < 1e12:
        return str(int(v))
    return f"{v:.10g}"


# =====================================================================================================================
# Grid Convergence Index (Celik et al. 2008)
# =====================================================================================================================

def apparent_order(r21, r32, e21, e32, tol=1e-12, maxit=500):
    """Apparent order p of a three-grid study (Celik eqs. 4-5):
        p = |ln|e32/e21| + q(p)| / ln r21,  q(p) = ln((r21^p - s) / (r32^p - s)),  s = sgn(e32/e21)
    solved by fixed-point iteration from q = 0. When the iteration does not settle (very different r21 / r32) the
    equation is solved by bracketing/bisection. Returns (p, iterations, method) or (None, n, reason)."""
    ratio = e32 / e21
    s = 1.0 if ratio > 0 else -1.0
    L = math.log(abs(ratio))
    lr = math.log(r21)

    def q(p):
        a, b = r21 ** p - s, r32 ** p - s
        if a <= 0 or b <= 0:
            raise ValueError("q(p) tanımsız")
        return math.log(a / b)

    def g(p):
        return p * lr - abs(L + q(p))

    p = abs(L) / lr
    it = 0
    if p > 1e-9:
        for it in range(1, maxit + 1):
            try:
                pn = abs(L + q(p)) / lr
            except (ValueError, OverflowError, ZeroDivisionError):
                break
            if not math.isfinite(pn):
                break
            if abs(pn - p) <= tol * max(1.0, abs(pn)):
                return pn, it, "fixed-point"
            p = pn
    # bracketing fallback on a log grid of p
    grid = [10 ** (k / 40.0) for k in range(-160, 69)]          # 1e-4 … ~50
    prev = None
    for x in grid:
        try:
            gx = g(x)
        except (ValueError, OverflowError, ZeroDivisionError):
            prev = None
            continue
        if prev is not None and (gx == 0 or (gx > 0) != (prev[1] > 0)):
            a, ga, b = prev[0], prev[1], x
            for _ in range(200):
                m = 0.5 * (a + b)
                gm = g(m)
                if (gm > 0) == (ga > 0):
                    a, ga = m, gm
                else:
                    b = m
                if b - a <= tol * max(1.0, m):
                    break
            return 0.5 * (a + b), it, "bisection"
        prev = (x, gx)
    return None, it, "no-root"


def convergence_type(e21, e32):
    """Convergence condition from the ratio R = e21/e32 (Stern et al. 2001; Celik et al. 2008)."""
    if e32 == 0:
        return "monotone-divergence" if e21 != 0 else "exact"
    R = e21 / e32
    if 0 <= R < 1:
        return "monotone"
    if -1 < R < 0:
        return "oscillatory"
    if R >= 1:
        return "monotone-divergence"
    return "oscillatory-divergence"


def gci3(h, phi, fs=FS):
    """Three-grid GCI. h, phi: three values each in any order (sorted so that index 1 = finest grid).

    Returns a dict with r21, r32, eps21, eps32, s, R, type, p, phi_ext21, phi_ext32, ea21, ea32, eext21, gci21 (fine),
    gci32, asymptotic = GCI32 / (r21^p GCI21) (≈ 1 in the asymptotic range; equals phi1/phi2 for phi = phi0 + C h^p)."""
    if len(h) != 3 or len(phi) != 3:
        raise StudyError("GCI için tam olarak üç mesh gerekir")
    order = sorted(range(3), key=lambda i: float(h[i]))
    h1, h2, h3 = (float(h[i]) for i in order)
    f1, f2, f3 = (float(phi[i]) for i in order)
    if not all(math.isfinite(x) for x in (h1, h2, h3, f1, f2, f3)):
        raise StudyError("GCI: değerlerden biri sayı değil (NaN/sonsuz)")
    if h1 <= 0 or h2 <= h1 * (1 + 1e-9) or h3 <= h2 * (1 + 1e-9):
        raise StudyError("GCI: mesh'ler farklı boyutlarda olmalı (r > 1)")
    r21, r32 = h2 / h1, h3 / h2
    e21, e32 = f2 - f1, f3 - f2
    out = {"order": order, "h": [h1, h2, h3], "phi": [f1, f2, f3], "r21": r21, "r32": r32, "eps21": e21, "eps32": e32,
           "fs": fs, "warnings": []}
    if min(r21, r32) < 1.3:
        out["warnings"].append(f"İnceltme oranı {min(r21, r32):.3f} < 1.3: Celik ve ark. (2008) r > 1.3 önerir.")
    scale = max(abs(f1), abs(f2), abs(f3), 1e-300)
    tiny = 1e-12 * scale
    if abs(e21) <= tiny and abs(e32) <= tiny:
        out.update(type="exact", s=None, R=None, p=None, phi_ext21=f1, phi_ext32=f2, ea21=0.0, ea32=0.0, eext21=0.0,
                   gci21=0.0, gci32=0.0, asymptotic=None)
        return out
    if abs(e21) <= tiny:
        # the two finest grids agree: the change between them is negligible, p cannot be estimated
        out.update(type="fine-equal", s=None, R=0.0, p=None, phi_ext21=f1, phi_ext32=None, ea21=0.0,
                   ea32=abs(e32 / f2) if f2 else None, eext21=0.0, gci21=0.0, gci32=None, asymptotic=None)
        out["warnings"].append("İki ince mesh aynı sonucu veriyor; görünür mertebe hesaplanamaz.")
        return out
    out["s"] = 1 if e32 / e21 > 0 else -1 if e32 != 0 else None
    out["R"] = e21 / e32 if e32 != 0 else None
    out["type"] = convergence_type(e21, e32)
    ea21 = abs((f1 - f2) / f1) if f1 else None
    ea32 = abs((f2 - f3) / f2) if f2 else None
    out["ea21"], out["ea32"] = ea21, ea32
    if f1 == 0 or f2 == 0:
        out["warnings"].append("Değer sıfır: bağıl hata tanımsız (mutlak fark kullanılmalı).")
    if e32 == 0:
        out.update(p=None, phi_ext21=None, phi_ext32=None, eext21=None, gci21=None, gci32=None, asymptotic=None)
        return out
    p, nit, how = apparent_order(r21, r32, e21, e32)
    out["p"], out["pIterations"], out["pMethod"] = p, nit, how
    if p is None or p <= 1e-9:
        out.update(phi_ext21=None, phi_ext32=None, eext21=None, gci21=None, gci32=None, asymptotic=None)
        out["warnings"].append("Görünür mertebe hesaplanamadı (değişim mesh'le azalmıyor).")
        return out
    a21, a32 = r21 ** p, r32 ** p
    pe21 = (a21 * f1 - f2) / (a21 - 1)
    pe32 = (a32 * f2 - f3) / (a32 - 1)
    out["phi_ext21"], out["phi_ext32"] = pe21, pe32
    out["eext21"] = abs((pe21 - f1) / pe21) if pe21 else None
    g21 = fs * ea21 / (a21 - 1) if ea21 is not None else None
    g32 = fs * ea32 / (a32 - 1) if ea32 is not None else None
    out["gci21"], out["gci32"] = g21, g32
    out["asymptotic"] = g32 / (a21 * g21) if (g21 and g32 is not None) else None
    return out


def gci_verdict(res, name="φ"):
    """Plain-language (Turkish) verdict of gci3() for the finest grid. Returns (level, text)."""
    t = res.get("type")
    g = res.get("gci21")
    f1 = res["phi"][0]
    if t == "exact":
        return "ok", f"Üç mesh de aynı sonucu veriyor: {name} mesh'ten bağımsız (GCI ≈ 0)."
    if t == "fine-equal":
        return "ok", f"İki ince mesh aynı {name} değerini veriyor: ince mesh yeterli (GCI ≈ 0); görünür mertebe hesaplanamadı."
    if t == "monotone-divergence":
        return "error", (f"Iraksama: mesh inceldikçe {name} değişimi büyüyor (R = {res['R']:.3g} ≥ 1). Mesh bağımsızlığı yok — "
                         "mesh'ler asimptotik bölgenin dışında ya da çözümler yakınsamamış olabilir.")
    if t == "oscillatory-divergence":
        return "error", (f"Salınımlı ıraksama (R = {res['R']:.3g} ≤ −1): {name} mesh'le salınarak uzaklaşıyor. "
                         "Mesh bağımsızlığı yok; çözümlerin yakınsadığını denetleyin.")
    if g is None:
        return "warn", f"GCI hesaplanamadı: {'; '.join(res.get('warnings') or ['veri yetersiz'])}"
    gp = g * 100
    unc = abs(f1) * g
    if t == "oscillatory":
        return "warn", (f"Salınımlı yakınsama (ε32/ε21 < 0): GCI %{gp:.3g} yaklaşık bir değerdir, güvenilirliği düşüktür "
                        "(Celik ve ark. 2008). Daha ince bir mesh ekleyin.")
    if gp <= 1:
        level, text = "ok", f"İnce mesh yeterli: GCI %{gp:.3g} — {name} için sayısal belirsizlik yaklaşık ±{unc:.3g}."
    elif gp <= 5:
        level, text = "ok", f"İnce mesh kabul edilebilir: GCI %{gp:.3g} (±{unc:.3g}). Daha hassas sonuç için mesh'i inceltin."
    else:
        level, text = "warn", f"Mesh bağımsızlığı sağlanmadı: GCI %{gp:.3g} (> %5, ±{unc:.3g}). Mesh'i inceltin."
    a = res.get("asymptotic")
    if a is not None:
        if abs(a - 1) <= 0.1:
            text += f" Çözüm asimptotik bölgede (GCI32 / (r21^p·GCI21) = {a:.3f} ≈ 1)."
        else:
            text += f" Asimptotik bölgede olmayabilir (oran {a:.3f}; 1'e yakın olmalı) — daha ince mesh'ler önerilir."
            if level == "ok":
                level = "warn"
    p = res.get("p")
    if p is not None and p > 4:
        text += f" Görünür mertebe p = {p:.2f} beklenenden yüksek; sonucu dikkatle yorumlayın."
    elif p is not None and p < 0.5:
        text += f" Görünür mertebe p = {p:.2f} çok düşük."
    return level, text


# =====================================================================================================================
# blockMesh refinement
# =====================================================================================================================

_HEX_RE = re.compile(r"\bhex\s*\([^()]*\)\s*(?:\"[^\"]*\"\s*|[A-Za-z_][\w.:-]*\s*)?\(([^()]*)\)\s*(?:simpleGrading|edgeGrading|grading)\b", re.S)
_VAR_RE = re.compile(r"^\$\{?([:/]?[A-Za-z_][\w.:/]*)\}?$")


def _var_path(name):
    """Key path of a macro reference: name, a.b / :a.b (dot scoping) or /a/b (slash scoping), all from the top."""
    name = name.lstrip(":/")
    return [x for x in re.split(r"[/.]", name) if x] if ("/" in name or "." in name) else [name]


def _count_var(doc, name, depth=0):
    """(integer value, key path) of a cell-count macro; aliases (ny $nx;) are followed to the variable they name,
    which is the one that gets scaled."""
    path = _var_path(name)
    txt = doc.get_text(path)
    if txt is not None and depth < 8:
        vm = _VAR_RE.match(txt.strip())
        if vm:
            return _count_var(doc, vm.group(1), depth + 1)
    if txt is None or not re.fullmatch(r"\s*\d+\s*", txt):
        raise StudyError(f"${name} bir tam sayı olarak tanımlı değil ({txt or 'yok'}); #calc/#eval ifadeleri ölçeklenemez. "
                         "Hücre boyutunu belirleyen girdiyi (ör. cellWidth) 'Herhangi bir sözlük girdisi' parametresiyle "
                         "değiştiren tek parametreli bir çalışma kurun; GCI o çalışmada da hesaplanabilir.")
    return int(txt), path


def blockmesh_rel(case):
    for rel in ("system/blockMeshDict", "constant/polyMesh/blockMeshDict"):
        if os.path.isfile(os.path.join(case, rel)):
            return rel
    return None


def mesh_kind(case):
    """'snappy' (blockMesh background + snappyHexMesh), 'blockMesh', or 'imported' (no generator dictionary)."""
    bm = blockmesh_rel(case)
    if bm and os.path.isfile(os.path.join(case, "system", "snappyHexMeshDict")):
        return "snappy"
    if bm:
        return "blockMesh"
    return "imported"


def _strip_comments(s):
    s = re.sub(r"/\*.*?\*/", lambda m: " " * len(m.group(0)), s, flags=re.S)
    return re.sub(r"//[^\n]*", lambda m: " " * len(m.group(0)), s)


def _blocks(doc):
    node, _, entry = doc.resolve(["blocks"])
    if node is None or entry is None:
        raise StudyError("blockMeshDict içinde 'blocks' bulunamadı")
    a, b = entry.value.start, entry.value.end
    seg = _strip_comments(doc.text[a:b])        # same length: positions stay valid
    return a, b, seg


def blockmesh_info(case):
    """Blocks of the blockMeshDict and their cell counts. Counts may be literal integers or $variables defined as
    integers at the top level. Raises StudyError when the dictionary cannot be scaled automatically."""
    rel = blockmesh_rel(case)
    if not rel:
        raise StudyError("blockMeshDict yok: mesh içe aktarılmış ya da başka bir araçla üretilmiş")
    doc = fd.load(os.path.join(case, rel))
    a, b, seg = _blocks(doc)
    matches = list(_HEX_RE.finditer(seg))
    nhex = len(re.findall(r"\bhex\b", seg))
    if nhex == 0:
        raise StudyError("blockMeshDict'te hex blok yok")
    if len(matches) != nhex:
        raise StudyError(f"blockMeshDict bloklarının {nhex - len(matches)} tanesi çözümlenemedi (hücre sayısı/grading biçimi)")
    vars_ = {}
    blocks = []
    for m in matches:
        cnt = []
        toks = m.group(1).split()
        if len(toks) != 3:
            raise StudyError(f"Blok hücre sayısı üç değer olmalı: ({m.group(1).strip()})")
        for tk in toks:
            if re.fullmatch(r"\d+", tk):
                cnt.append(int(tk))
                continue
            vm = _VAR_RE.match(tk)
            if not vm:
                raise StudyError(f"Hücre sayısı '{tk}' ölçeklenemiyor (yalnızca tam sayı veya $değişken)")
            n, path = _count_var(doc, vm.group(1))
            vars_["/".join(path)] = n
            cnt.append(n)
        blocks.append(cnt)
    two_d = bool(re.search(r"\btype\s+(empty|wedge)\s*;", _strip_comments(doc.text)))
    return {"file": rel, "blocks": blocks, "vars": vars_, "twoD": two_d, "cells": sum(int(np.prod(c)) for c in blocks)}


def _scaled(n, f, keep_one):
    if n <= 1 and keep_one:
        return n
    return max(1, int(round(n * f)))


def blockmesh_estimate(info, f):
    keep = info["twoD"]
    return sum(int(np.prod([_scaled(n, f, keep) for n in c])) for c in info["blocks"])


def scale_blockmesh(case, f):
    """Multiply every block's cell counts by f (directions with one cell stay one cell in 2D cases), keeping the
    grading. Lossless: only the numbers change. Returns {"cellsBefore", "cellsAfter", "minCells"}."""
    info = blockmesh_info(case)
    if not (f > 0):
        raise StudyError("Mesh çarpanı pozitif olmalı")
    keep = info["twoD"]
    p = os.path.join(case, info["file"])
    doc = fd.load(p)
    a, b, seg = _blocks(doc)
    raw = doc.text[a:b]
    pieces, last = [], 0
    mins = []
    for m in _HEX_RE.finditer(seg):
        s0, s1 = m.span(1)
        new = []
        for tk in raw[s0:s1].split():
            if re.fullmatch(r"\d+", tk):
                n = _scaled(int(tk), f, keep)
                new.append(str(n))
                if int(tk) > 1:
                    mins.append(n)
            else:
                new.append(tk)
        pieces.append(raw[last:s0])
        pieces.append(" ".join(new))
        last = s1
    pieces.append(raw[last:])
    doc.replace_span(a, b, "".join(pieces))
    for name, n in info["vars"].items():
        nn = _scaled(n, f, keep)
        if n > 1:
            mins.append(nn)
        doc.set(name.split("/"), str(nn))
    fd.save(doc)
    return {"cellsBefore": info["cells"], "cellsAfter": blockmesh_estimate(info, f), "minCells": min(mins) if mins else None}


# =====================================================================================================================
# mesh size / dimension
# =====================================================================================================================

def mesh_size(mesh):
    """Representative cell size h (Celik eq. 3): (V/N)^(1/3) in 3D, (A/N)^(1/2) for 2D meshes (empty / wedge
    patches: A = half the area of those patches = the cross-section)."""
    N = int(mesh.nCells)
    V = float(np.abs(mesh.cell_volumes()).sum())
    sf = mesh.face_areas()
    flat = 0.0
    for b in mesh.boundary:
        if b["type"] in ("empty", "wedge") and b["nFaces"]:
            flat += float(np.linalg.norm(sf[b["startFace"]:b["startFace"] + b["nFaces"]], axis=1).sum())
    if flat > 0:
        A = flat / 2.0
        return {"N": N, "V": V, "A": A, "dim": 2, "h": (A / N) ** 0.5}
    return {"N": N, "V": V, "dim": 3, "h": (V / N) ** (1.0 / 3.0)}


# =====================================================================================================================
# parameters
# =====================================================================================================================

KINDS = ("bc", "nu", "chtPower", "mesh", "dict", "cad")


def _zero_dirs(case):
    return [d for d in ("0", "0.orig") if os.path.isdir(os.path.join(case, d))]


def viscosity_entry(case, region=""):
    """Where the (laminar) viscosity of a case is: [(file, keypath, current text)]."""
    sub = f"{region}/" if region else ""
    cands = [(f"constant/{sub}transportProperties", ["nu"]), (f"constant/{sub}physicalProperties", ["nu"]),
             (f"constant/{sub}thermophysicalProperties", ["mixture", "transport", "mu"])]
    for rel, path in cands:
        p = os.path.join(case, rel)
        if not os.path.isfile(p):
            continue
        try:
            txt = fd.load(p).get_text(path)
        except Exception:  # noqa
            txt = None
        if txt is not None and NUM_RE.search(txt.split("]")[-1]):
            return rel, path, txt
    return None


def split_keypath(s):
    if isinstance(s, (list, tuple)):
        return [str(x) for x in s]
    return [x for x in re.split(r"\s*/\s*", str(s or "").strip()) if x]


def _num_value(v):
    if isinstance(v, (int, float)):
        return float(v)
    try:
        return float(str(v).strip())
    except (TypeError, ValueError):
        return None


def new_value_text(cur, value, mode="number"):
    """New text of an entry value. mode: number (replace the last number outside [dimensions]), magnitude (scale a
    vector, keep its direction), x/y/z (one vector component), raw (the whole value)."""
    if mode == "raw":
        return str(value)
    if cur is None:
        raise StudyError("Mevcut değer okunamadı")
    if mode in ("magnitude", "x", "y", "z"):
        vs = list(VEC_RE.finditer(cur))
        if not vs:
            raise StudyError(f"Mevcut değerde vektör yok: {cur}")
        m = vs[-1]
        v = [float(m.group(i)) for i in (1, 2, 3)]
        x = _num_value(value)
        if x is None:
            raise StudyError(f"Sayı bekleniyordu: {value}")
        if mode == "magnitude":
            n = math.sqrt(sum(c * c for c in v))
            if n == 0:
                raise StudyError("Mevcut vektör sıfır: büyüklük değiştirilemez — bileşen (x/y/z) biçimini kullanın")
            v = [c / n * x for c in v]
        else:
            v["xyz".index(mode)] = x
        return cur[:m.start()] + "(" + " ".join(fmtnum(c) for c in v) + ")" + cur[m.end():]
    x = _num_value(value)
    if x is None:
        return str(value)
    # the last number that is not inside a [dimension set]
    best = None
    depth = 0
    i = 0
    for m in NUM_RE.finditer(cur):
        depth += cur.count("[", i, m.start()) - cur.count("]", i, m.start())
        i = m.start()
        if depth <= 0:
            best = m
    if best is None:
        raise StudyError(f"Mevcut değerde sayı yok: '{cur}' — 'ham metin' biçimini kullanın")
    return cur[:best.start()] + fmtnum(x) + cur[best.end():]


def _edit_entry(case, rel, keypath, value, mode):
    p = CS.safe_join(case, rel)
    if not os.path.isfile(p):
        raise StudyError(f"{rel} yok")
    doc = fd.load(p)
    cur = doc.get_text(keypath)
    if cur is None and mode != "raw":
        if doc.get(keypath) is not None:
            raise StudyError(f"{rel}: {'/'.join(keypath)} bir sözlük; bir değer girdisi seçin")
        raise StudyError(f"{rel}: {'/'.join(keypath)} bulunamadı")
    doc.set(keypath, new_value_text(cur, value, mode))
    fd.save(doc)
    return cur


def param_files(case, p):
    """Files (case-relative) a dictionary-type parameter edits: a field file in 0/ is also edited in 0.orig so a
    later 0.orig → 0 copy keeps the change."""
    if p["kind"] == "bc":
        sub = f"{p['region']}/" if p.get("region") else ""
        return [f"{z}/{sub}{p['field']}" for z in _zero_dirs(case) if os.path.isfile(os.path.join(case, z, sub + p["field"]))]
    if p["kind"] in ("nu", "dict"):
        rel = p["file"]
        parts = rel.split("/")
        if parts[0] in ("0", "0.orig"):
            rest = "/".join(parts[1:])
            return [f"{z}/{rest}" for z in _zero_dirs(case) if os.path.isfile(os.path.join(case, z, rest))]
        return [rel]
    return []


def param_keypath(p):
    if p["kind"] == "bc":
        return ["boundaryField", p["patch"], p.get("key") or "value"]
    return split_keypath(p["path"])


def current_value(case, p):
    """Current value of a parameter in a case (text or number), None when unknown."""
    try:
        if p["kind"] == "mesh":
            return 1.0
        if p["kind"] == "chtPower":
            m = CH.load_meta(case)
            return float(((m.get("regions") or {}).get(p["region"]) or {}).get("power") or 0)
        files = param_files(case, p)
        if not files:
            return None
        return fd.load(os.path.join(case, files[0])).get_text(param_keypath(p))
    except Exception:  # noqa
        return None


def numeric_of(text, mode="number"):
    """Number shown for a current value text (last number / vector magnitude / component)."""
    if text is None:
        return None
    if isinstance(text, (int, float)):
        return float(text)
    if mode in ("magnitude", "x", "y", "z"):
        vs = list(VEC_RE.finditer(text))
        if not vs:
            return None
        v = [float(vs[-1].group(i)) for i in (1, 2, 3)]
        return math.sqrt(sum(c * c for c in v)) if mode == "magnitude" else v["xyz".index(mode)]
    if mode == "raw":
        return _num_value(text)
    nums = NUM_RE.findall(text.split("]")[-1])
    return float(nums[-1]) if nums else None


def apply_param(case, p, value):
    """Apply one parameter value to a (variant) case. Mesh parameters are applied by make_variant."""
    k = p["kind"]
    if k in ("mesh", "cad"):        # the geometry of a CAD parameter is put in by make_variant (geomvariant)
        return
    if k == "chtPower":
        x = _num_value(value)
        if x is None:
            raise StudyError(f"Isı gücü sayı olmalı: {value}")
        CH.set_heat_source(case, p["region"], x)
        meta = CH.load_meta(case)
        meta.setdefault("regions", {}).setdefault(p["region"], {})["power"] = x
        CH.save_meta(case, meta)
        return
    files = param_files(case, p)
    if not files:
        raise StudyError(f"{p.get('label') or k}: düzenlenecek dosya yok")
    for rel in files:
        _edit_entry(case, rel, param_keypath(p), value, p.get("mode") or "number")


def _short(p):
    k = p["kind"]
    if p.get("short"):
        s = p["short"]
    elif k == "bc":
        s = p["field"]
    elif k == "nu":
        s = "mu" if p.get("path", [""])[-1] == "mu" else "nu"
    elif k == "chtPower":
        s = "Q" + p["region"]
    elif k == "mesh":
        s = "mesh"
    elif k == "cad":
        s = p["name"]
    else:
        s = split_keypath(p["path"])[-1]
    return re.sub(r"[^A-Za-z0-9]+", "", s)[:12] or "p"


def _values(spec):
    """Value list from [..] / "1, 2, 3" / {"start", "end", "count", "log"}."""
    if isinstance(spec, dict):
        a, b, n = float(spec["start"]), float(spec["end"]), int(spec.get("count") or 2)
        if n < 1 or n > 100:
            raise StudyError("Değer sayısı 1–100 olmalı")
        if n == 1:
            return [a]
        if spec.get("log"):
            if a <= 0 or b <= 0:
                raise StudyError("Logaritmik aralıkta değerler pozitif olmalı")
            return [float(f"{x:.6g}") for x in np.geomspace(a, b, n)]
        return [float(f"{x:.6g}") for x in np.linspace(a, b, n)]
    if isinstance(spec, str):
        spec = [x for x in re.split(r"[;,\s]+(?![^(]*\))", spec.strip()) if x]
    out = []
    for v in spec or []:
        x = _num_value(v)
        out.append(x if x is not None else str(v).strip())
    if not out:
        raise StudyError("Değer listesi boş")
    return out


def normalise_param(case, p, idx):
    """Validate a parameter of a request and resolve its target (file / key path / default mode)."""
    k = p.get("kind")
    if k not in KINDS:
        raise StudyError(f"Bilinmeyen parametre türü: {k}")
    out = {"id": p.get("id") or f"p{idx + 1}", "kind": k, "values": _values(p.get("values")), "short": p.get("short") or ""}
    region = str(p.get("region") or "")
    if region:
        try:
            CH.check_region(case, region)
        except CH.ChtError as e:
            raise StudyError(str(e))
        out["region"] = region
    if k == "bc":
        for key in ("field", "patch"):
            if not p.get(key):
                raise StudyError(f"Sınır koşulu parametresi için '{key}' gerekli")
        out.update(field=str(p["field"]), patch=str(p["patch"]), key=str(p.get("key") or "value"))
        out["label"] = p.get("label") or f"{out['field']} @ {out['patch']}" + (f" [{region}]" if region else "")
    elif k == "nu":
        ent = viscosity_entry(case, region)
        if not ent:
            raise StudyError("Viskozite girdisi bulunamadı (transportProperties nu / thermophysicalProperties mu)")
        out.update(file=ent[0], path=ent[1])
        out["label"] = p.get("label") or ("μ [Pa·s]" if ent[1][-1] == "mu" else "ν [m²/s]") + (f" [{region}]" if region else "")
    elif k == "dict":
        if not p.get("file") or not p.get("path"):
            raise StudyError("Sözlük parametresi için dosya ve anahtar yolu gerekli")
        rel = str(p["file"]).replace("\\", "/").strip("/")
        if region:
            rel = CH.region_path(rel, region, CH.region_names(case))
        CS.safe_join(case, rel)
        out.update(file=rel, path=split_keypath(p["path"]))
        out["label"] = p.get("label") or f"{rel}: {'/'.join(out['path'])}"
    elif k == "chtPower":
        if not region:
            raise StudyError("Isı kaynağı parametresi için katı bölge seçin")
        if CH.kind_of(case, region) != "solid":
            raise StudyError(f"{region} katı bir bölge değil")
        out["label"] = p.get("label") or f"Isı kaynağı {region} [W]"
    elif k == "cad":
        out.update(_cad_target(case, p, out["values"]))
        out["label"] = p.get("label") or f"CAD {out['model']}: {out['name']}"
    elif k == "mesh":
        info = blockmesh_info(case)
        bad = [v for v in out["values"] if not isinstance(v, float) or v <= 0]
        if bad:
            raise StudyError(f"Mesh çarpanları pozitif sayı olmalı: {bad}")
        out["label"] = p.get("label") or "Mesh hücre çarpanı (her yönde)"
        out["cells"] = {fmtnum(v): blockmesh_estimate(info, v) for v in out["values"]}
    if k in ("bc", "nu", "dict"):
        files = param_files(case, out)
        if not files:
            raise StudyError(f"{out['label']}: dosya bulunamadı")
        doc = fd.load(os.path.join(case, files[0]))
        cur = doc.get_text(param_keypath(out))
        if cur is None:
            raise StudyError(f"{out['label']}: {files[0]} içinde {'/'.join(param_keypath(out))} değeri yok")
        mode = p.get("mode") or ("magnitude" if VEC_RE.search(cur) and k == "bc" else "number")
        if mode not in ("number", "magnitude", "x", "y", "z", "raw"):
            raise StudyError(f"Bilinmeyen değer biçimi: {mode}")
        if mode != "raw":
            new_value_text(cur, out["values"][0], mode)        # fails early on unusable values
        out["mode"] = mode
        out["baseText"] = cur
        out["baseValue"] = numeric_of(cur, mode)
    elif k == "chtPower":
        out["baseValue"] = current_value(case, out)
    elif k == "mesh":
        out["baseValue"] = 1.0
    out["short"] = _short(out)
    return out


_CAD_FN = {"sqrt": math.sqrt, "abs": abs, "sin": math.sin, "cos": math.cos, "tan": math.tan}
_CAD_CONST = {"pi": math.pi}
_CAD_NUM = re.compile(r"(?:\d+(?:[.,]\d*)?|[.,]\d+)(?:[eE][+-]?\d+)?")
_CAD_ID = re.compile(r"[A-Za-z_]\w*")


def resolve_cad_params(params):
    """Evaluate CAD model parameters (same grammar as web/js/cad/params.js) without eval; returns {name: float}."""
    def tokenize(text):
        toks, i, src = [], 0, str(text or "")
        while i < len(src):
            if src[i].isspace():
                i += 1
                continue
            m = _CAD_NUM.match(src, i)
            if m:
                toks.append(("n", float(m.group(0).replace(",", "."))))
                i = m.end()
                continue
            m = _CAD_ID.match(src, i)
            if m:
                toks.append(("id", m.group(0)))
                i = m.end()
                continue
            if src[i] in "+-*/^()":
                toks.append(("op", src[i]))
                i += 1
                continue
            raise ValueError("bad char")
        return toks

    def eval_toks(T, scope):
        if not T:
            raise ValueError("empty")
        k = [0]
        is_op = lambda v: k[0] < len(T) and T[k[0]] == ("op", v)  # noqa: E731

        def primary():
            if k[0] >= len(T):
                raise ValueError("eof")
            t, v = T[k[0]]
            if t == "n":
                k[0] += 1
                return v
            if t == "id":
                k[0] += 1
                if is_op("("):
                    if v not in _CAD_FN:
                        raise ValueError("fn")
                    k[0] += 1
                    a = expr_sum()
                    if not is_op(")"):
                        raise ValueError("paren")
                    k[0] += 1
                    return _CAD_FN[v](a)
                if v in _CAD_CONST:
                    return _CAD_CONST[v]
                if v in scope:
                    return scope[v]
                raise ValueError("var")
            if is_op("("):
                k[0] += 1
                a = expr_sum()
                if not is_op(")"):
                    raise ValueError("paren")
                k[0] += 1
                return a
            raise ValueError("tok")

        def power():
            a = primary()
            if is_op("^"):
                k[0] += 1
                return a ** unary()
            return a

        def unary():
            if is_op("-"):
                k[0] += 1
                return -unary()
            if is_op("+"):
                k[0] += 1
                return unary()
            return power()

        def product():
            a = unary()
            while is_op("*") or is_op("/"):
                op = T[k[0]][1]
                k[0] += 1
                b = unary()
                a = a * b if op == "*" else a / b
            return a

        def expr_sum():
            a = product()
            while is_op("+") or is_op("-"):
                op = T[k[0]][1]
                k[0] += 1
                b = product()
                a = a + b if op == "+" else a - b
            return a

        val = float(expr_sum())
        if k[0] < len(T) or not math.isfinite(val):
            raise ValueError("invalid")
        return val

    defs = {}
    for q in params or []:
        if not isinstance(q, dict) or not q.get("name"):
            continue
        try:
            defs[q["name"]] = tokenize(q.get("expr"))
        except Exception:  # noqa: BLE001
            defs[q["name"]] = None
    vals, state = {}, {}

    def visit(nm):
        if state.get(nm) in (1, 2):
            return
        state[nm] = 1
        T = defs.get(nm)
        if T:
            for t, v in T:
                if t == "id" and v in defs and v not in _CAD_FN and v not in _CAD_CONST:
                    visit(v)
            try:
                vals[nm] = eval_toks(T, vals)
            except Exception:  # noqa: BLE001
                pass
        state[nm] = 2

    for nm in defs:
        visit(nm)
    return vals


def _cad_target(case, p, values):
    """Model, parameter name, sent surface and base value of a CAD parameter (validated against the case)."""
    if CH.is_multi_region(case):
        raise StudyError("Çok bölgeli (CHT) vakada CAD parametresi henüz desteklenmiyor")
    model, name = str(p.get("model") or ""), str(p.get("name") or "")
    if not CAD_MODEL.fullmatch(model):
        raise StudyError("CAD parametresi için bir CAD modeli seçin")
    # the model as it was sent: the base case's surface was built from it (later edits do not count until sent)
    sp = sent_model_path(case, model)
    if not os.path.isfile(sp):
        if not os.path.isfile(os.path.join(case, "cad", model + ".json")):
            raise StudyError(f"CAD modeli bulunamadı: cad/{model}.json")
        raise StudyError(f"{model} modeli bu vakaya henüz gönderilmedi: önce CAD panelinde Mesh'e gönder'e basın")
    m = _read_model(sp, model)
    pars = {q.get("name"): q for q in (m.get("params") or []) if isinstance(q, dict)}
    if name not in pars:
        raise StudyError(f"{model} modelinde '{name}' adlı parametre yok")
    ex = (m.get("exported") or {}).get("file") if isinstance(m.get("exported"), dict) else None
    if not ex:
        raise StudyError(f"{model} modeli bu vakaya henüz gönderilmedi: önce CAD panelinde Mesh'e gönder'e basın")
    file = ex if str(ex).lower().endswith(".stl") else f"{ex}.stl"
    if not M2.NAME.fullmatch(file) or not os.path.isfile(os.path.join(case, "constant", "triSurface", file)):
        raise StudyError(f"Gönderilen yüzey yok: constant/triSurface/{file} (modeli CAD panelinden yeniden gönderin)")
    if mesh_kind(case) != "snappy":
        raise StudyError("CAD parametresi snappyHexMesh ile meshlenen vakada kullanılabilir (blockMeshDict + snappyHexMeshDict)")
    if not M2.get_record(case):
        try:
            GV.check_background(case)
        except GV.GeomError as e:
            raise StudyError(str(e))
    bad = [v for v in values if not isinstance(v, float)]
    if bad:
        raise StudyError(f"CAD parametresi değerleri sayı olmalı: {bad}")
    resolved = resolve_cad_params(m.get("params") or [])
    base_val = resolved.get(name) if name in resolved else _num_value(pars[name].get("expr"))
    return {"model": model, "name": name, "file": file, "baseValue": base_val}


def sent_model_path(case, model):
    """cad/.exported/<model>.json: the copy of the model POST /api/cad/export sent (written by app.py)."""
    return os.path.join(case, *SENT_DIR, model + ".json")


def _read_model(p, model):
    try:
        with open(p, encoding="utf-8") as f:
            m = json.load(f)
    except (OSError, ValueError) as e:
        raise StudyError(f"CAD modeli okunamadı ({model}): {e}")
    if not isinstance(m, dict):
        raise StudyError(f"CAD modeli okunamadı ({model}): sözlük değil")
    return m


def cad_model(sdir):
    """The CAD model a study's geometries are generated from: the sent copy frozen into the study at create (or the
    case's sent copy for a study made without one)."""
    st = load(sdir)
    cad = next((p for p in st.get("params") or [] if p.get("kind") == "cad"), None)
    if not cad:
        raise StudyError("Bu çalışmada CAD parametresi yok")
    model = str(cad.get("model") or "")
    if not CAD_MODEL.fullmatch(model):
        raise StudyError(f"Geçersiz CAD modeli adı: {model!r}")
    p = os.path.join(sdir, "geom", STUDY_MODEL)
    if not os.path.isfile(p):
        p = sent_model_path(st["base"], model)
    if not os.path.isfile(p):
        raise StudyError(f"{model} modelinin gönderilen kopyası yok: modeli CAD panelinden yeniden gönderin")
    return _read_model(p, model)


def _cad_geometries(params, variants):
    """One geometry per distinct combination of CAD parameter values (first-seen order); each variant gets its id.
    A variant that leaves every CAD parameter at its base value keeps the base case's geometry."""
    cad = [p for p in params if p["kind"] == "cad"]
    if not cad:
        return None
    if len({p["model"] for p in cad}) > 1:
        raise StudyError("CAD parametreleri aynı modelden olmalı")
    geoms, ids = [], {}
    for v in variants:
        vals = {p["id"]: v["values"][p["id"]] for p in cad if p["id"] in v["values"]}
        if not vals:
            continue
        key = json.dumps(sorted(vals.items()))
        if key not in ids:
            ids[key] = f"g{len(geoms) + 1:02d}"
            geoms.append({"id": ids[key], "values": vals, "ready": False})
        v["geom"] = ids[key]
    if len(geoms) > MAX_GEOMETRIES:
        raise StudyError(f"{len(geoms)} farklı geometri çok fazla (CAD parametrelerinin değer birleşimleri en çok {MAX_GEOMETRIES})")
    return geoms


def missing_geometries(st, only=None):
    """Geometries the (selected) variants still wait for: not uploaded yet."""
    need = {v.get("geom") for v in st.get("variants") or [] if v.get("geom") and (not only or v["id"] in only)}
    return [g["id"] for g in st.get("geometries") or [] if g["id"] in need and not g.get("ready")]


def put_geometry(sdir, gid, pkg):
    """Store the CAD package of geometry gid (built in the browser like a CAD panel export) under
    <study>/geom/<gid>/. The main file must be the base case's sent surface and give the same face (patch) names."""
    if not isinstance(gid, str) or not GEOM_ID.fullmatch(gid):
        raise StudyError(f"Geçersiz geometri kimliği: {gid!r}")
    st = load(sdir)
    g = next((x for x in st.get("geometries") or [] if x["id"] == gid), None)
    if g is None:
        raise StudyError(f"Bu çalışmada {gid} geometrisi yok")
    cadp = next(p for p in st["params"] if p["kind"] == "cad")
    if not isinstance(pkg, dict):
        raise StudyError("Geometri paketi bir sözlük olmalı")
    pkg = dict(pkg)
    f = str(pkg.get("file") or "")
    pkg["file"] = f if f.lower().endswith(".stl") else f + ".stl"
    try:
        pkg = CZ.check_package(pkg)
    except ValueError as e:
        raise StudyError(str(e))
    if pkg["file"] != cadp["file"]:
        raise StudyError(f"Geometri dosyası {pkg['file']}: taban vakanın gönderilen yüzeyi {cadp['file']} olmalı")
    gdir = os.path.join(sdir, "geom", gid)
    GV.store(gdir, pkg)
    try:
        new = GV.region_names(os.path.join(gdir, pkg["file"]))
        old = GV.region_names(os.path.join(st["base"], "constant", "triSurface", cadp["file"]))
    except Exception as e:  # noqa: BLE001
        shutil.rmtree(gdir, ignore_errors=True)
        raise StudyError(f"Geometri okunamadı: {e}")
    if new != old:
        shutil.rmtree(gdir, ignore_errors=True)
        raise StudyError(f"Geometri yüz adları taban vakadan farklı: {', '.join(new)} (taban: {', '.join(old)})")

    def upd(s):
        for x in s.get("geometries") or []:
            if x["id"] == gid:
                x.update(ready=True, uploaded=time.time())
    update(sdir, upd)
    return next(x for x in load(sdir)["geometries"] if x["id"] == gid)


def _uniq_shorts(params):
    seen = {}
    for p in params:
        s = p["short"]
        if s in seen:
            seen[s] += 1
            p["short"] = f"{s}{seen[s]}"
        else:
            seen[s] = 1


def gci_factors(ratio, n, base):
    """Mesh factors (cell count multiplier per direction), finest first."""
    r = float(ratio)
    if r < 1.1 or r > 4:
        raise StudyError("İnceltme oranı 1.1–4 arasında olmalı (önerilen ≥ 1.3)")
    n = int(n)
    if n < 3 or n > 5:
        raise StudyError("Mesh sayısı 3–5 olmalı")
    k = {"fine": 0, "medium": (n - 1) // 2, "coarse": n - 1}.get(base)
    if k is None:
        raise StudyError("Temel mesh konumu: fine / medium / coarse")
    return [r ** (k - i) for i in range(n)]


def plan(case, defn):
    """Normalise a study definition and list its variants."""
    kind = defn.get("kind") or "param"
    out = {"kind": kind, "name": str(defn.get("name") or "").strip(), "parallel": max(1, min(8, int(defn.get("parallel") or 1))),
           "np": max(1, min(64, int(defn.get("np") or 1))), "forces": bool(defn.get("forces", True)),
           "refs": defn.get("refs") or {}, "points": normalise_points(defn.get("points") or [])}
    base = os.path.basename(os.path.normpath(case))
    variants = []
    if kind == "gci":
        g = defn.get("gci") or {}
        mk = mesh_kind(case)
        if mk == "imported":
            raise StudyError("Bu vakanın mesh'i içe aktarılmış (blockMeshDict yok): sistematik olarak inceltilmiş mesh'ler "
                             "otomatik üretilemez. Mesh'leri dış programda r ≥ 1.3 oranıyla üretip ayrı vakalar olarak "
                             "çözün ve Karşılaştır panelini kullanın.")
        info = blockmesh_info(case)
        fac = gci_factors(g.get("ratio", 1.5), g.get("n", 3), g.get("base", "fine"))
        out["gci"] = {"ratio": float(g.get("ratio", 1.5)), "n": len(fac), "base": g.get("base", "fine"), "meshKind": mk}
        out["params"] = []
        for i, f in enumerate(fac):
            est = blockmesh_estimate(info, f)
            variants.append({"id": f"m{i + 1}", "dir": f"{base}__m{i + 1}", "values": {}, "factor": f, "cellsEstimate": est,
                             "label": f"m{i + 1} (×{f:.3g})"})
        out["baseCells"] = info["cells"]
    else:
        params = [normalise_param(case, p, i) for i, p in enumerate(defn.get("params") or [])]
        if not params:
            raise StudyError("En az bir parametre tanımlayın")
        _uniq_shorts(params)
        out["params"] = params
        mode = defn.get("mode") or "factorial"
        if mode not in ("factorial", "oat"):
            raise StudyError("Mod: factorial veya oat")
        out["mode"] = mode
        combos = []
        if mode == "factorial":
            n = 1
            for p in params:
                n *= len(p["values"])
            if n > MAX_VARIANTS:
                raise StudyError(f"{n} varyant çok fazla (en çok {MAX_VARIANTS})")
            for vals in itertools.product(*[p["values"] for p in params]):
                combos.append({p["id"]: v for p, v in zip(params, vals)})
        else:
            if defn.get("baseline", True):
                combos.append({})
            for p in params:
                for v in p["values"]:
                    c = {p["id"]: v}
                    if c not in combos:
                        combos.append(c)
            if len(combos) > MAX_VARIANTS:
                raise StudyError(f"{len(combos)} varyant çok fazla (en çok {MAX_VARIANTS})")
        used = set()
        for i, c in enumerate(combos):
            parts = [f"{p['short']}_{_fmt_name(c[p['id']])}" for p in params if p["id"] in c]
            slug = "__".join(parts) if parts else "temel"
            name = f"{base}__{slug}"
            name = re.sub(r"[^\w.\-]+", "_", name)
            if len(name) > 80 or name in used:
                name = f"{base}__v{i + 1:02d}"
            used.add(name)
            v = {"id": f"v{i + 1:02d}", "dir": name, "values": c,
                 "label": ", ".join(f"{p['short']}={_fmt_name(c[p['id']])}" for p in params if p["id"] in c) or "temel"}
            mp = next((p for p in params if p["kind"] == "mesh" and p["id"] in c), None)
            if mp:
                v["factor"] = float(c[mp["id"]])
                v["cellsEstimate"] = mp["cells"].get(fmtnum(c[mp["id"]]))
            variants.append(v)
        geoms = _cad_geometries(params, variants)
        if geoms is not None:
            out["geometries"] = geoms
    for v in variants:
        v.update(status="pending", job=None, started=None, ended=None, error=None, results=None, notes=[])
    out["variants"] = variants
    return out


def _fmt_name(v):
    return fmtnum(v) if isinstance(v, (int, float)) else re.sub(r"[^\w.\-]+", "", str(v))[:16]


def normalise_points(points):
    out = []
    for i, pt in enumerate(points[:20]):
        try:
            xyz = [float(x) for x in (pt["point"] if isinstance(pt["point"], (list, tuple)) else NUM_RE.findall(str(pt["point"])))][:3]
        except (KeyError, TypeError, ValueError):
            raise StudyError("Nokta ölçümü: koordinat okunamadı")
        if len(xyz) != 3:
            raise StudyError("Nokta ölçümü: üç koordinat gerekli")
        field = str(pt.get("field") or "p")
        comp = str(pt.get("comp") or ("mag" if field == "U" else ""))
        lab = pt.get("label") or f"{field}{'_' + comp if comp else ''} @ ({' '.join(fmtnum(x) for x in xyz)})"
        out.append({"id": f"pt{i + 1}", "field": field, "comp": comp, "point": xyz, "label": lab, "region": str(pt.get("region") or "")})
    return out


# =====================================================================================================================
# study storage
# =====================================================================================================================

_LOCKS = {}
_LOCKS_LOCK = threading.Lock()


def lock(sdir):
    k = os.path.normcase(os.path.abspath(sdir))
    with _LOCKS_LOCK:
        if k not in _LOCKS:
            _LOCKS[k] = threading.RLock()
        return _LOCKS[k]


def load(sdir):
    p = os.path.join(sdir, STUDY_FILE)
    try:
        with open(p, encoding="utf-8") as f:
            st = json.load(f)
    except FileNotFoundError:
        raise StudyError(f"Çalışma bulunamadı: {sdir}")
    except ValueError as e:
        raise StudyError(f"study.json okunamadı: {e}")
    st["dir"] = os.path.normpath(sdir)
    return st


def save(sdir, st):
    st["updated"] = time.time()
    data = {k: v for k, v in st.items() if k not in ("dir", "live")}
    p = os.path.join(sdir, STUDY_FILE)
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=1, ensure_ascii=False, default=_json_default, allow_nan=False)
    os.replace(tmp, p)


def _json_default(o):
    if isinstance(o, (np.floating,)):
        return float(o)
    if isinstance(o, (np.integer,)):
        return int(o)
    if isinstance(o, np.ndarray):
        return o.tolist()
    return str(o)


def _clean_nan(o):
    if isinstance(o, float):
        return o if math.isfinite(o) else None
    if isinstance(o, dict):
        return {k: _clean_nan(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_clean_nan(v) for v in o]
    if isinstance(o, (np.floating,)):
        return _clean_nan(float(o))
    if isinstance(o, (np.integer,)):
        return int(o)
    return o


def update(sdir, fn):
    """Locked read-modify-write of study.json: fn(st) mutates the study."""
    with lock(sdir):
        st = load(sdir)
        r = fn(st)
        save(sdir, _clean_nan(st))
        return r


def is_study_dir(sdir):
    return os.path.isfile(os.path.join(sdir, STUDY_FILE))


def variant_dir(st, v):
    return os.path.normpath(os.path.join(st["dir"], v["dir"]))


def variant_of(case):
    """Study meta of a variant case ({"study", "id"}) or None."""
    try:
        with open(os.path.join(case, VARIANT_META), encoding="utf-8") as f:
            m = json.load(f)
        sdir = os.path.normpath(os.path.join(case, m.get("rel") or ".."))
        return {"study": sdir, "id": m.get("id")} if is_study_dir(sdir) else None
    except (OSError, ValueError):
        return None


def studies_for(case):
    """Study folders of a case (next to it, <case>_study*, <case>_gci*), plus the study a variant belongs to."""
    case = os.path.normpath(case)
    parent, base = os.path.dirname(case), os.path.basename(case)
    out = []
    try:
        names = sorted(os.listdir(parent))
    except OSError:
        names = []
    pat = re.compile(re.escape(base) + r"_(study|gci)(_\d+)?$")
    for n in names:
        d = os.path.join(parent, n)
        if pat.match(n) and is_study_dir(d):
            out.append(d)
    vo = variant_of(case)
    if vo and vo["study"] not in out:
        out.append(vo["study"])
    return out


def create(case, defn):
    """Create the study folder and study.json (the variant cases are created when they run)."""
    case = os.path.normpath(case)
    if not CS.is_case(case):
        raise StudyError("Temel vaka geçerli bir OpenFOAM vakası değil")
    if variant_of(case):
        raise StudyError("Bu vaka zaten bir çalışmanın varyantı; çalışmayı ana vaka üzerinde tanımlayın")
    st = plan(case, defn)
    suffix = "gci" if st["kind"] == "gci" else "study"
    sdir = CS.unique_path(os.path.dirname(case), f"{os.path.basename(case)}_{suffix}")
    os.makedirs(sdir)
    st.update(version=1, base=case, baseName=os.path.basename(case), created=time.time(), status="idle",
              name=st["name"] or os.path.basename(sdir))
    st["dir"] = sdir
    cad = next((p for p in st["params"] if p["kind"] == "cad"), None)
    if cad:     # freeze the sent model: a later edit or send of it does not reach this study's geometries
        try:
            os.makedirs(os.path.join(sdir, "geom"), exist_ok=True)
            shutil.copyfile(sent_model_path(case, cad["model"]), os.path.join(sdir, "geom", STUDY_MODEL))
        except OSError as e:
            shutil.rmtree(sdir, ignore_errors=True)
            raise StudyError(f"CAD modeli kopyalanamadı: {e}")
    save(sdir, _clean_nan(st))
    return load(sdir)


# =====================================================================================================================
# variant cases
# =====================================================================================================================

_META_SKIP = {"history", "study_variant.json"}


def _copy_meta(src, dst):
    """copy_tree leaves .myfoam out (backups); the myFoam settings in it (CHT regions, flow refs …) are needed."""
    s = os.path.join(src, ".myfoam")
    if not os.path.isdir(s):
        return
    d = os.path.join(dst, ".myfoam")
    os.makedirs(d, exist_ok=True)
    for n in os.listdir(s):
        if n in _META_SKIP:
            continue
        p = os.path.join(s, n)
        if os.path.isfile(p):
            shutil.copy2(p, os.path.join(d, n))


def _has_mesh(case):
    return pm.exists(os.path.join(case, "constant", "polyMesh", "owner"))


def has_results(case):
    """A solved time directory (> 0) next to the initial one, or a decomposed run."""
    try:
        for n in os.listdir(case):
            try:
                if float(n) > 0 and os.path.isdir(os.path.join(case, n)):
                    return True
            except ValueError:
                pass
        return os.path.isdir(os.path.join(case, "processor0"))
    except OSError:
        return False


MESH_LEVEL_FIELDS = ("cellLevel", "pointLevel")     # snappyHexMesh's refinement levels: data of the old mesh


def remove_mesh(case):
    """Drop the copied mesh of a variant that is re-meshed (keeps a blockMeshDict stored in constant/polyMesh), with
    snappy's refinement level fields in 0/ (binary lists of the old mesh; snappy writes them again)."""
    for z in _zero_dirs(case):
        for fn in os.listdir(os.path.join(case, z)):
            if fn.split(".gz")[0] in MESH_LEVEL_FIELDS:
                try:
                    os.remove(os.path.join(case, z, fn))
                except OSError:
                    pass
    dirs = [os.path.join(case, "constant", "polyMesh")]
    dirs += [os.path.join(case, "constant", r, "polyMesh") for r in CH.region_names(case)]
    for d in dirs:
        if not os.path.isdir(d):
            continue
        for n in os.listdir(d):
            if n == "blockMeshDict":
                continue
            p = os.path.join(d, n)
            if os.path.isdir(p):
                shutil.rmtree(p, ignore_errors=True)
            else:
                try:
                    os.remove(p)
                except OSError:
                    pass


def _uniform_text(vals, ncomp):
    if ncomp == 1:
        return "uniform " + fmtnum(float(np.mean(vals)))
    m = np.mean(np.asarray(vals, float).reshape(-1, ncomp), axis=0)
    return "uniform (" + " ".join(fmtnum(x) for x in m) + ")"


def uniformize_fields(case):
    """A variant that gets a new mesh cannot keep fields written for the old one: nonuniform lists in 0/ (and
    0.orig/, region folders) are replaced by their mean value, surface fields (phi from potentialFoam) are removed.
    Only used on study variants (copies). Returns notes."""
    notes = []
    for z in _zero_dirs(case):
        for dirpath, _dirs, files in os.walk(os.path.join(case, z)):
            for fn in files:
                p = os.path.join(dirpath, fn)
                rel = os.path.relpath(p, case)
                try:
                    with open(p, "rb") as f:
                        head = f.read(4000)
                except OSError:
                    continue
                m = re.search(rb"class\s+(\w+)\s*;", head)
                if not m:
                    continue
                cls = m.group(1).decode()
                if cls.startswith("surface"):
                    os.remove(p)
                    notes.append(f"{rel} silindi (yüzey alanı, yeni mesh'le uyumsuz)")
                    continue
                with open(p, "rb") as f:
                    if b"nonuniform" not in f.read():
                        continue
                try:
                    doc = fd.load(p)
                    if doc.codec != "utf-8":
                        notes.append(f"{rel}: ikili (binary) alan düzeltilemedi")
                        continue
                    ncomp = pm.field_ncomp(cls)
                    changed = 0
                    for path in _nonuniform_paths(doc):
                        node, _, _ = doc.resolve(path)
                        if node is None:
                            continue
                        nums = [float(x) for x in NUM_RE.findall(_list_body(doc.text[node.start:node.end]))]
                        if not nums:
                            continue        # an empty list (zero-size patch) stays valid
                        doc.set(path, _uniform_text(nums, ncomp if len(nums) % ncomp == 0 else 1))
                        changed += 1
                    if changed:
                        fd.save(doc)
                        notes.append(f"{rel}: {changed} nonuniform değer ortalamayla değiştirildi (yeni mesh)")
                except Exception as e:  # noqa
                    notes.append(f"{rel}: düzeltilemedi ({e})")
    return notes


def _list_body(txt):
    """Numbers of a 'nonuniform List<T> n ( … )' text (without the leading size)."""
    i = txt.find("(")
    return txt[i:] if i >= 0 else ""


def _nonuniform_paths(doc):
    out = []
    t = doc.value_head(["internalField"], 40) or ""
    if t.lstrip().startswith("nonuniform"):
        out.append(["internalField"])
    for key in doc.entry_keys(["boundaryField"]):
        for sub in doc.entry_keys(["boundaryField", key]):
            tt = doc.value_head(["boundaryField", key, sub], 40) or ""
            if tt.lstrip().startswith("nonuniform"):
                out.append(["boundaryField", key, sub])
    return out


def _fix_start(case):
    """A variant only has 0/: a base case that starts from a later time (startFrom startTime; startTime 100) would
    not find it."""
    p = os.path.join(case, "system", "controlDict")
    try:
        doc = fd.load(p)
    except Exception:  # noqa
        return None
    sf = doc.get_text(["startFrom"], "startTime")
    st = doc.get_text(["startTime"], "0")
    times = pm.time_dirs(case)
    if sf == "startTime" and st not in times and not (os.path.isdir(os.path.join(case, "0.orig")) and st in ("0", "0.0")):
        doc.set(["startFrom"], "latestTime")
        fd.save(doc)
        return f"controlDict: startTime {st} bu kopyada yok → startFrom latestTime"
    return None


# dictionaries read by the meshing steps of pipeline(): a parameter in one of them means the variant is re-meshed
MESH_DICTS = ("system/blockMeshDict", "constant/polyMesh/blockMeshDict", "system/snappyHexMeshDict",
              "system/surfaceFeatureExtractDict", "system/surfaceFeaturesDict", "system/topoSetDict",
              "system/topoSetDict.cht", "system/topoSetDict.cadZones")


def changes_mesh(p):
    return p.get("kind") in ("mesh", "cad") or (p.get("kind") == "dict" and str(p.get("file") or "").replace("\\", "/").strip("/") in MESH_DICTS)


def make_variant(st, v):
    """Create the variant case (copy of the base without results) and apply its parameter values.
    Returns {"path", "remesh", "notes"}."""
    base = st["base"]
    dst = variant_dir(st, v)
    if not os.path.isdir(base):
        raise StudyError(f"Temel vaka bulunamadı: {base}")
    if os.path.exists(dst):
        raise StudyError(f"Varyant klasörü zaten var: {dst}")
    CS.copy_tree(base, dst)
    try:
        _copy_meta(base, dst)
        notes = []
        params = {p["id"]: p for p in st.get("params") or []}
        for pid, val in (v.get("values") or {}).items():
            if pid in params:
                apply_param(dst, params[pid], val)
        if v.get("geom"):       # CAD parameters: the variant's own geometry (surfaces, zones, background box, location)
            if not isinstance(v["geom"], str) or not GEOM_ID.fullmatch(v["geom"]):
                raise StudyError(f"Geçersiz geometri kimliği: {v['geom']!r}")
            try:
                notes += GV.apply(dst, base, os.path.join(st["dir"], "geom", v["geom"]))
            except GV.GeomError as e:
                raise StudyError(str(e))
        factor = v.get("factor")
        remesh = not _has_mesh(dst) or any(changes_mesh(params[pid]) for pid in (v.get("values") or {}) if pid in params)
        if factor is not None and abs(float(factor) - 1.0) > 1e-12:
            r = scale_blockmesh(dst, float(factor))
            notes.append(f"blockMesh hücre sayısı {r['cellsBefore']} → {r['cellsAfter']} (×{float(factor):.4g} her yönde)")
            if r["minCells"] is not None and r["minCells"] < 3:
                notes.append(f"Uyarı: bir yönde yalnızca {r['minCells']} hücre kaldı")
            remesh = True
        if remesh:
            remove_mesh(dst)
            notes += uniformize_fields(dst)
            extra = _mesh_ops_in_logs(base)
            if extra:
                notes.append("Temel vakada ek mesh işlemleri var (" + ", ".join(extra) + "): varyantta yeniden uygulanmaz")
        n = _fix_start(dst)
        if n:
            notes.append(n)
        os.makedirs(os.path.join(dst, ".myfoam"), exist_ok=True)
        with open(os.path.join(dst, VARIANT_META), "w", encoding="utf-8") as f:
            json.dump({"rel": "..", "id": v["id"], "base": base, "values": v.get("values"), "factor": factor}, f, ensure_ascii=False)
        return {"path": dst, "remesh": remesh, "notes": notes}
    except Exception:
        shutil.rmtree(dst, ignore_errors=True)
        raise


_MESH_OPS = ("createPatch", "extrudeMesh", "refineMesh", "transformPoints", "mirrorMesh", "createBaffles", "subsetMesh",
             "mergeMeshes", "stitchMesh", "renumberMesh", "refineHexMesh", "autoPatch", "polyDualMesh")


def _mesh_ops_in_logs(case):
    found = []
    for d in (os.path.join(case, "logs"), case):
        if not os.path.isdir(d):
            continue
        for n in os.listdir(d):
            m = re.fullmatch(r"log\.(\w+)", n)
            if m and m.group(1) in _MESH_OPS and m.group(1) not in found:
                found.append(m.group(1))
    return found


def pipeline(case, remesh, np_=1, forces=True, has_apps=None):
    """Run steps of a variant: mesh when needed, then the solver (optionally MPI-parallel), then an OpenFOAM
    forces evaluation when the base case has one set up (system/myFoamEng_forces)."""
    has = lambda rel: os.path.exists(os.path.join(case, rel))  # noqa: E731
    ok = (lambda a: True) if has_apps is None else (lambda a: a in has_apps)
    steps = []
    cht = CH.is_multi_region(case)
    app = None
    try:
        app = fd.load(os.path.join(case, "system", "controlDict")).get_text(["application"])
    except Exception:  # noqa
        pass
    if not app:
        raise StudyError("controlDict'te application tanımlı değil")
    scripts = [f for f in os.listdir(case) if f == "Allrun.pre"]
    if (not has("0") or remesh) and has("0.orig"):
        steps.append({"fn": "restore0", "name": "0.orig → 0"})
    if remesh:
        if scripts and not has("system/blockMeshDict"):
            steps.append({"script": "Allrun.pre"})
        else:
            m2 = M2.status(case) if not cht else None
            two = bool(m2 and m2["record"] and m2["dicts"])        # 2D slice from CAD: features are not used
            if has("system/snappyHexMeshDict") and has("system/surfaceFeatureExtractDict") and ok("surfaceFeatureExtract") and not two:
                steps.append({"app": "surfaceFeatureExtract"})
            if blockmesh_rel(case):
                steps.append({"app": "blockMesh"})
            if has("system/snappyHexMeshDict"):
                steps.append({"app": "snappyHexMesh", "args": ["-overwrite"]})
                if two:     # one cell thick from the back patch, front / back → empty (as the Mesh panel does)
                    steps.append({"app": "extrudeMesh", "name": "extrudeMesh (2B: tek hücre kalınlık)"})
                    steps.append({"fn": "mesh2DEmpty", "name": "2B: front / back → empty"})
            rec = CZ.load(case) if not cht else None
            if rec and any(z.get("kind") in ("mrf", "porous") for z in rec.get("zones") or []) and has("system/topoSetDict.cadZones"):
                steps.append({"app": "topoSet", "args": ["-dict", "system/topoSetDict.cadZones"], "name": "topoSet (CAD bölgeleri)"})
                steps.append({"fn": "cadZonesCheck", "name": "CAD bölgeleri denetimi"})
            if cht:
                if has("system/topoSetDict"):
                    steps.append({"app": "topoSet"})
                if has("system/topoSetDict.cht"):
                    steps.append({"app": "topoSet", "args": ["-dict", "system/topoSetDict.cht"],
                                  "name": "topoSet (zone'suz hücreler → akışkan bölge)"})
                steps.append({"app": "splitMeshRegions", "args": ["-cellZonesOnly", "-overwrite"]})
                steps.append({"fn": "chtFields", "name": "bölge alanları ve arayüz koşulları"})
            elif has("system/topoSetDict"):
                steps.append({"app": "topoSet", "allowFail": True})
    if has("system/setFieldsDict") and not cht:
        steps.append({"app": "setFields"})
    allr = ["-allRegions"] if cht else []
    if np_ > 1:
        steps.append({"app": "decomposePar", "args": ["-force"] + allr, "np": np_})
        steps.append({"app": app, "parallel": True, "np": np_})
        steps.append({"app": "reconstructPar", "args": allr + ["-latestTime"]})
    else:
        steps.append({"app": app})
    if forces and has("system/myFoamEng_forces") and not cht:
        steps.append({"app": app, "args": ["-postProcess", "-dict", "system/myFoamEng_forces", "-latestTime"],
                      "name": f"{app} -postProcess (kuvvetler)", "allowFail": True})
    return steps, app


# =====================================================================================================================
# results
# =====================================================================================================================

_PRIV_CACHE = None


def cache():
    """Private mesh/field cache: collecting many variants must not evict the meshes the UI is showing."""
    global _PRIV_CACHE
    if _PRIV_CACHE is None:
        _PRIV_CACHE = pm.MeshCache(max_meshes=2, max_fields=8)
    return _PRIV_CACHE


def solver_log(case, app):
    for rel in (f"logs/log.{app}", f"log.{app}"):
        p = os.path.join(case, rel)
        if os.path.isfile(p):
            return p
    return None


def _M(meta, key, label, group, unit=""):
    meta[key] = {"label": label, "group": group, "unit": unit}


def eng_metrics(case, t, cache_, refs=None):
    """Flat engineering metrics of a single-region case at time t (results_eng.summary)."""
    import results_eng as RE
    m, meta = {}, {}
    es = RE.summary(case, t, cache_, refs or {})
    fl = es.get("flow") or {}
    G = "Mühendislik"
    if fl.get("Qin") is not None and fl.get("inlets"):
        m["eng:Qin"], m["eng:Qout"], m["eng:imbalance"] = fl["Qin"], fl.get("Qout"), fl.get("imbalance")
        _M(meta, "eng:Qin", "Giren debi", G, "m³/s")
        _M(meta, "eng:Qout", "Çıkan debi", G, "m³/s")
        _M(meta, "eng:imbalance", "Debi dengesizliği", G, "-")
    if fl.get("mdotIn") is not None:
        m["eng:mdotIn"] = fl["mdotIn"]
        _M(meta, "eng:mdotIn", "Giren kütlesel debi", G, "kg/s")
    dp = es.get("dp") or {}
    pu = (dp.get("unit") or es.get("pUnit") or "").split(" ")[0]
    for k, lab in (("static", "Δp statik (giriş→çıkış)"), ("total", "Δp toplam (giriş→çıkış)"), ("totalFlux", "Δp toplam, debi ağırlıklı")):
        if dp.get(k) is not None:
            m["eng:dp_" + k] = dp[k]
            _M(meta, "eng:dp_" + k, lab, G, pu)
    fp = es.get("forcesPreview") or {}
    for k, lab, u in (("drag", "Sürükleme (basınç)", fp.get("unit", "N")), ("lift", "Kaldırma (basınç)", fp.get("unit", "N")),
                      ("Cd", "Cd (yalnız basınç)", "-"), ("Cl", "Cl (yalnız basınç)", "-")):
        if fp.get(k) is not None:
            m["eng:" + k + "_p"] = fp[k]
            _M(meta, "eng:" + k + "_p", lab, G, u)
    sp = es.get("openfoamSplit")
    if sp:
        for k in ("Cd", "Cl"):
            m["eng:" + k] = sp[k]["total"]
            _M(meta, "eng:" + k, f"{k} (OpenFOAM, basınç+viskoz)", G, "-")
        m["eng:drag"], m["eng:lift"] = sp["drag"]["total"], sp["lift"]["total"]
        _M(meta, "eng:drag", "Sürükleme kuvveti (OpenFOAM)", G, "N")
        _M(meta, "eng:lift", "Kaldırma kuvveti (OpenFOAM)", G, "N")
    for r in es.get("patches") or []:
        nm = r["patch"]
        if r.get("Q") is not None and abs(r["Q"]) > 0:
            m[f"eng:Q@{nm}"] = r["Q"]
            _M(meta, f"eng:Q@{nm}", f"Debi {nm}", "Yamalar", "m³/s")
        if r.get("p") is not None:
            m[f"eng:p@{nm}"] = r["p"]
            _M(meta, f"eng:p@{nm}", f"p ort. {nm}", "Yamalar", pu)
        if r.get("T") is not None:
            m[f"eng:T@{nm}"] = r["T"]
            _M(meta, f"eng:T@{nm}", f"T ort. {nm}", "Yamalar", "K")
        yp = r.get("yPlus")
        if yp and yp.get("avg") is not None:
            m[f"eng:yplus@{nm}"] = yp["avg"]
            _M(meta, f"eng:yplus@{nm}", f"y+ ort. {nm}", "Yamalar", "-")
    return m, meta, es


def fo_metrics(case, max_cols=40):
    """Last values of function-object tables (postProcessing/<fo>/<time>/<file>): newest time folder per file."""
    m, meta = {}, {}
    best = {}
    for it in CS.list_postprocessing(case):
        if it["kind"] != "data" or it["size"] > 50_000_000:
            continue
        stem = re.sub(r"_\d+(?=\.\w+$)", "", os.path.splitext(it["file"])[0])
        k = (it["fo"], stem)
        if k not in best or _tf(it["time"]) > _tf(best[k]["time"]) or (_tf(it["time"]) == _tf(best[k]["time"]) and it["mtime"] > best[k]["mtime"]):
            best[k] = it
    for (fo, stem), it in sorted(best.items())[:40]:
        try:
            t = CS.read_table(os.path.join(case, it["path"]))
        except Exception:  # noqa
            continue
        cols = t.get("columns") or []
        if len(cols) < 2:
            continue
        only_time = len([c for c in cols if not re.fullmatch(r"c\d+", c["name"])]) <= 1
        for c in cols[1:1 + max_cols]:
            vals = [x for x in c["values"] if isinstance(x, (int, float)) and math.isfinite(x)]
            if not vals:
                continue
            nm = c["name"]
            if only_time and re.fullmatch(r"c\d+", nm):
                nm = "#" + str(int(nm[1:]) - 1)
            key = f"fo:{fo}/{stem}:{nm}"
            m[key] = c["values"][-1] if isinstance(c["values"][-1], (int, float)) else vals[-1]
            _M(meta, key, f"{fo}/{stem}: {nm}", "Fonksiyon nesneleri")
    return m, meta


def _tf(t):
    try:
        return float(t)
    except (TypeError, ValueError):
        return -1e300


def field_metrics(case, t, cache_):
    """min/max of the main fields (|U|, p, T) at time t; per region in a multi-region case."""
    m, meta = {}, {}
    regs = [""]
    if CH.is_multi_region(case):
        regs = [r for r in CH.region_names(case) if pm.exists(os.path.join(case, "constant", r, "polyMesh", "owner"))] or [""]
    G = "Alanlar"
    tmax = None
    for r in regs:
        try:
            mesh = cache_.mesh(case, t, r)
        except FileNotFoundError:
            continue
        sfx = f"@{r}" if r else ""
        for f, lab, unit in (("U", "|U|", "m/s"), ("p", "p", ""), ("p_rgh", "p_rgh", ""), ("T", "T", "K")):
            try:
                fld = cache_.field(case, t, f, mesh, r)
            except (FileNotFoundError, OSError, ValueError):
                continue
            v = pm.Field.component(fld.internal, "mag")
            if v is None or len(v) != mesh.nCells or not len(v):
                continue
            m[f"field:{f}:max{sfx}"] = float(np.nanmax(v))
            _M(meta, f"field:{f}:max{sfx}", f"{lab} maks.{(' ' + r) if r else ''}", G, unit)
            if f != "U":
                m[f"field:{f}:min{sfx}"] = float(np.nanmin(v))
                _M(meta, f"field:{f}:min{sfx}", f"{lab} min.{(' ' + r) if r else ''}", G, unit)
            if f == "T":
                vm = float(np.nanmax(v))
                tmax = vm if tmax is None else max(tmax, vm)
    if len(regs) > 1 and tmax is not None:
        m["field:T:max"] = tmax
        _M(meta, "field:T:max", "T maks. (tüm bölgeler)", G, "K")
    return m, meta


def point_value(mesh, values, point, k=12):
    """Field value at a point: linear least-squares fit over the k nearest cell centres (second-order accurate,
    unlike the nearest cell value). values: per-cell scalars."""
    cc = mesh.cell_centres()
    p = np.asarray(point, float)
    d = np.linalg.norm(cc - p, axis=1)
    k = min(k, len(d))
    idx = np.argpartition(d, k - 1)[:k] if k < len(d) else np.arange(len(d))
    h = (float(np.abs(mesh.cell_volumes()).sum()) / max(mesh.nCells, 1)) ** (1 / 3)
    if d[idx].min() > 3 * h:
        raise StudyError(f"Nokta ({' '.join(fmtnum(x) for x in p)}) mesh'in dışında")
    X = np.c_[np.ones(len(idx)), cc[idx] - p]
    coef, *_ = np.linalg.lstsq(X, np.asarray(values, float)[idx], rcond=None)
    return float(coef[0])


def point_metrics(case, t, cache_, points):
    m, meta = {}, {}
    for pt in points or []:
        try:
            mesh = cache_.mesh(case, t, pt.get("region") or "")
            fld = cache_.field(case, t, pt["field"], mesh, pt.get("region") or "")
            v = pm.Field.component(fld.internal, pt.get("comp") or "mag")
            m["pt:" + pt["id"]] = point_value(mesh, v, pt["point"])
        except Exception:  # noqa
            m["pt:" + pt["id"]] = None
        _M(meta, "pt:" + pt["id"], pt["label"], "Nokta ölçümleri")
    return m, meta


def collect(case, mon=None, app=None, rc=None, refs=None, points=None, wall=None):
    """Results of a finished variant: convergence verdict and final residuals, engineering metrics, last values of
    function-object outputs (forces, probes, surfaceFieldValue …), field extremes (T max per region) and point values."""
    import convergence as CV
    import logparse
    out = {"metrics": {}, "meta": {}, "collected": time.time()}
    M, META = out["metrics"], out["meta"]
    times = pm.time_dirs(case)
    t = times[-1] if times else None
    out["time"] = t
    if app is None:
        try:
            app = fd.load(os.path.join(case, "system", "controlDict")).get_text(["application"])
        except Exception:  # noqa
            app = None
    info = CS.mesh_header_info(case) or {}
    ncells = info.get("nCells")
    if ncells is None and CH.is_multi_region(case):
        ncells = 0
        for r in CH.region_names(case):
            try:
                ncells += int(cache().mesh(case, None, r).nCells)
            except Exception:  # noqa
                pass
        ncells = ncells or None
    if ncells:
        M["mesh:nCells"] = ncells
        _M(META, "mesh:nCells", "Hücre sayısı", "Mesh")
    if wall is not None:
        M["run:wall"] = wall
        _M(META, "run:wall", "Çalışma süresi", "Çalışma", "s")
    if mon is None and app:
        lp = solver_log(case, app)
        if lp:
            try:
                mon = logparse.parse_log_file(lp, app)
            except Exception:  # noqa
                mon = None
    if mon is not None:
        try:
            cv = CV.summary(case, mon, app, running=False, rc=rc)
            out["convergence"] = {k: cv.get(k) for k in ("verdict", "level", "text", "nIterations", "converged", "iterations")}
            M["run:iterations"] = cv.get("nIterations")
            _M(META, "run:iterations", "Zaman adımı / iterasyon", "Çalışma")
            for f in cv.get("fields") or []:
                key = "res:" + f["field"]
                M[key] = f["last"]
                _M(META, key, f"Son residual {f['field']}", "Residual")
            if mon.exec:
                M["run:clock"] = mon.exec[-1][2] if len(mon.exec[-1]) > 2 else mon.exec[-1][1]
                _M(META, "run:clock", "Çözücü süresi (ClockTime)", "Çalışma", "s")
        except Exception as e:  # noqa
            out["convergence"] = {"verdict": "unknown", "level": "info", "text": f"Yakınsama özeti çıkarılamadı: {e}"}
    if t is None or (len(times) <= 1 and float(t) == 0):
        out["warning"] = "Sonuç zamanı yok (yalnızca 0/)"
        return _clean_nan(out)
    c = cache()
    if not CH.is_multi_region(case):
        try:
            em, emeta, _ = eng_metrics(case, t, c, refs)
            M.update(em)
            META.update(emeta)
        except Exception as e:  # noqa
            out["engError"] = str(e)
    for fn in (lambda: fo_metrics(case), lambda: field_metrics(case, t, c), lambda: point_metrics(case, t, c, points)):
        try:
            a, b = fn()
            M.update(a)
            META.update(b)
        except Exception as e:  # noqa
            out.setdefault("errors", []).append(str(e))
    return _clean_nan(out)


# =====================================================================================================================
# runner (one per study; jobs are submitted through hooks so the module stays testable)
# =====================================================================================================================

class Hooks:
    """Bridge to the job manager. submit(case, steps, title) -> job id; job(jid) -> Job object or None;
    running_for(case) -> Job or None; stop(jid, mode)."""

    def __init__(self, submit, job, running_for, stop, apps=None):
        self.submit, self.job, self.running_for, self.stop = submit, job, running_for, stop
        self.apps = apps


RUNNERS = {}
_RUNNERS_LOCK = threading.Lock()


def runner_for(sdir):
    with _RUNNERS_LOCK:
        r = RUNNERS.get(os.path.normcase(os.path.abspath(sdir)))
    return r if r and r.is_alive() else None


class Runner(threading.Thread):
    def __init__(self, sdir, hooks, parallel=None, only=None, rerun=False):
        super().__init__(daemon=True)
        self.sdir = os.path.normpath(sdir)
        self.hooks = hooks
        self.parallel = parallel
        self.only = set(only or [])
        self.rerun = rerun
        self.stop_mode = None
        self.active = {}            # variant id -> job id

    @classmethod
    def start_for(cls, sdir, hooks, **kw):
        key = os.path.normcase(os.path.abspath(sdir))
        with _RUNNERS_LOCK:
            r = RUNNERS.get(key)
            if r and r.is_alive():
                raise StudyError("Bu çalışma zaten çalışıyor")
            miss = missing_geometries(load(sdir), kw.get("only"))
            if miss:
                raise StudyError("Geometri bekleniyor: " + ", ".join(miss) + " (Parametrik Çalışma panelinde Geometriyi yeniden üret)")
            r = cls(sdir, hooks, **kw)
            RUNNERS[key] = r
        r.start()
        return r

    def request_stop(self, mode="write"):
        self.stop_mode = mode or "write"
        for vid, jid in list(self.active.items()):
            try:
                self.hooks.stop(jid, self.stop_mode)
            except Exception:  # noqa
                pass

    # --------------------------------------------------------------------------------------------------------------
    def _queue(self, st):
        # 'running' in study.json while no runner is alive = left over from an earlier server: _launch re-attaches to a
        # solver that is still alive, otherwise the variant starts again
        runnable = ("pending", "interrupted", "running") + (("failed", "stopped", "done") if self.rerun else ())
        q = []
        for v in st["variants"]:
            if self.only and v["id"] not in self.only:
                continue
            if v["status"] in runnable or (self.only and v["status"] in ("failed", "stopped", "interrupted", "done")):
                q.append(v["id"])
        return q

    def run(self):
        try:
            self._run()
        except Exception as e:  # noqa
            try:
                update(self.sdir, lambda st: st.update(status="failed", error=f"{type(e).__name__}: {e}"))
            except Exception:  # noqa
                pass

    def _run(self):
        st = load(self.sdir)
        par = max(1, int(self.parallel or st.get("parallel") or 1))
        queue = self._queue(st)

        def mark_start(s):
            s["status"], s["error"] = "running", None
            s["runStarted"] = time.time()
            if self.parallel:
                s["parallel"] = par
        update(self.sdir, mark_start)
        while (queue or self.active) and not (self.stop_mode and not self.active):
            while queue and len(self.active) < par and not self.stop_mode:
                vid = queue.pop(0)
                self._launch(vid)
            time.sleep(0.5)
            for vid, jid in list(self.active.items()):
                job = self.hooks.job(jid)
                if job is None or job.status not in ("running", "queued"):
                    self._finish(vid, job)
                    del self.active[vid]

        def mark_end(s):
            left = [v for v in s["variants"] if v["status"] in ("pending", "interrupted")]
            bad = [v for v in s["variants"] if v["status"] == "failed"]
            s["status"] = "stopped" if self.stop_mode else ("done" if not left else "idle")
            s["runEnded"] = time.time()
            s["summary"] = {"failed": len(bad), "left": len(left)}
        update(self.sdir, mark_end)

    def _launch(self, vid):
        st = load(self.sdir)
        v = next(x for x in st["variants"] if x["id"] == vid)
        path = variant_dir(st, v)
        notes = list(v.get("notes") or [])
        try:
            remesh = None
            if not os.path.isdir(path):
                r = make_variant(st, v)
                remesh = r["remesh"]
                notes = r["notes"]
            else:
                # re-run: keep the variant (the user may have edited it), drop old results
                j = self.hooks.running_for(path)
                if j is not None:
                    self.active[vid] = j.id
                    update(self.sdir, lambda s: _set_v(s, vid, status="running", job=j.id, started=time.time()))
                    return
                CS.clean(path, ["times", "processors", "postProcessing"])
                remesh = not _has_mesh(path)
            steps, app = pipeline(path, remesh, int(st.get("np") or 1), st.get("forces", True), self.hooks.apps)
            title = f"Çalışma {os.path.basename(self.sdir)}: {v.get('label') or v['dir']}"
            jid = self.hooks.submit(path, steps, title)
            self.active[vid] = jid
            update(self.sdir, lambda s: _set_v(s, vid, status="running", job=jid, started=time.time(), ended=None,
                                               error=None, notes=notes, app=app, remesh=remesh, results=None))
        except Exception as e:  # noqa
            msg = str(e.msg) if hasattr(e, "msg") else str(e)
            update(self.sdir, lambda s: _set_v(s, vid, status="failed", error=msg, ended=time.time(), notes=notes))

    def _finish(self, vid, job):
        st = load(self.sdir)
        v = next(x for x in st["variants"] if x["id"] == vid)
        path = variant_dir(st, v)
        status = "interrupted"
        mon, rc, app, err, wall = None, None, v.get("app"), None, None
        if job is not None:
            status = {"done": "done", "failed": "failed", "stopped": "stopped"}.get(job.status, "interrupted")
            err = job.error
            if job.started and job.ended:
                wall = job.ended - job.started
            solv = [s for s in job.steps if s.app and s.app.endswith("Foam") and "-postProcess" not in s.args
                    and s.status != "pending"]
            if solv:
                mon, rc, app = solv[-1].monitor, solv[-1].rc, solv[-1].app
                if solv[-1].status == "failed" and not err:
                    err = f"{app} çıkış kodu {rc}"
            elif status == "failed":
                bad = [s for s in job.steps if s.status == "failed"]
                if bad:
                    err = err or f"{bad[0].name} başarısız (çıkış kodu {bad[0].rc})"
        res = None
        try:
            res = collect(path, mon, app, rc, st.get("refs"), st.get("points"), wall)
        except Exception as e:  # noqa
            res = {"metrics": {}, "meta": {}, "error": str(e)}
        update(self.sdir, lambda s: _set_v(s, vid, status=status, ended=time.time(), error=err, results=res))


def _set_v(st, vid, **kw):
    for v in st["variants"]:
        if v["id"] == vid:
            v.update(kw)
            return v
    return None


def live_view(st, hooks=None):
    """study.json plus runtime state: whether a runner is alive, running jobs of the variants; a study left
    'running' by an earlier server process becomes 'interrupted' (variants whose solver is still alive stay
    'running' and are picked up again by the next run)."""
    r = runner_for(st["dir"])
    if not r and st.get("status") == "running":
        # the runner may have finished between reading study.json and now: trust the file once more
        try:
            fresh = load(st["dir"])
        except Exception:  # noqa
            fresh = st
        if fresh.get("status") != "running":
            st.clear()
            st.update(fresh)
        else:
            st["status"] = "interrupted"
    st["live"] = {"running": bool(r), "active": dict(r.active) if r else {}}
    for v in st["variants"]:
        path = variant_dir(st, v)
        v["path"] = path
        v["exists"] = os.path.isdir(path)
        if not r and v["status"] == "running":
            j = hooks.running_for(path) if (hooks and v["exists"]) else None
            if j is None:
                v["status"] = "interrupted"
            else:
                v["job"] = j.id
                v["orphan"] = True
        if v.get("job") and hooks:
            j = hooks.job(v["job"])
            # job ids restart with every server run: an id saved by an earlier run may name another case's job
            if j is not None and os.path.normcase(os.path.abspath(j.case)) != os.path.normcase(os.path.abspath(path)):
                j = None
            if j is not None:
                v["jobInfo"] = {"status": j.status, "lastTime": (j.cur_step().monitor.times[-1] if j.cur_step() and j.cur_step().monitor.times else None),
                                "endTime": j.end_time, "startTime": j.start_time, "current": j.current,
                                "step": j.cur_step().name if j.cur_step() else None, "nSteps": len(j.steps)}
    meta = {}
    for v in st["variants"]:
        meta.update(((v.get("results") or {}).get("meta")) or {})
    st["metricsMeta"] = meta
    return st


# =====================================================================================================================
# mesh independence evaluation
# =====================================================================================================================

def gci_meshes(st, metric=None, probe=None):
    """[(variant, h-info, phi)] of the finished GCI meshes, finest first."""
    c = cache()
    rows = []
    for v in st["variants"]:
        path = variant_dir(st, v)
        if v.get("status") != "done" or not os.path.isdir(path):
            continue
        try:
            mesh = c.mesh(path, None)
        except FileNotFoundError:
            regs = CH.region_names(path)
            mesh = None
            for r in regs:
                try:
                    mesh = c.mesh(path, None, r)
                    break
                except FileNotFoundError:
                    pass
            if mesh is None:
                continue
        hi = mesh_size(mesh)
        phi = None
        if probe:
            times = pm.time_dirs(path)
            t = times[-1] if times else None
            try:
                m2 = c.mesh(path, t, probe.get("region") or "")
                fld = c.field(path, t, probe["field"], m2, probe.get("region") or "")
                vals = pm.Field.component(fld.internal, probe.get("comp") or "mag")
                phi = point_value(m2, vals, probe["point"])
            except StudyError:
                raise
            except Exception as e:  # noqa
                raise StudyError(f"{v['dir']}: nokta değeri okunamadı ({e})")
        else:
            phi = ((v.get("results") or {}).get("metrics") or {}).get(metric)
        rows.append({"id": v["id"], "dir": v["dir"], "label": v.get("label"), "factor": v.get("factor"), "N": hi["N"],
                     "h": hi["h"], "dim": hi["dim"], "phi": phi})
    rows.sort(key=lambda r: r["h"])
    return rows


def gci_report(st, metric=None, probe=None, name=None):
    rows = gci_meshes(st, metric, probe)
    use = [r for r in rows if isinstance(r["phi"], (int, float)) and math.isfinite(r["phi"])]
    out = {"meshes": rows, "metric": metric, "probe": probe}
    if len(use) < 3:
        out["error"] = "GCI için değeri olan en az üç tamamlanmış mesh gerekir"
        return out
    res = gci3([r["h"] for r in use[:3]], [r["phi"] for r in use[:3]])
    level, text = gci_verdict(res, name or "değer")
    res["level"], res["text"] = level, text
    res["meshes"] = [r["id"] for r in use[:3]]
    out["gci"] = res
    if len(use) >= 4:
        r2 = gci3([r["h"] for r in use[1:4]], [r["phi"] for r in use[1:4]])
        r2["level"], r2["text"] = gci_verdict(r2, name or "değer")
        r2["meshes"] = [r["id"] for r in use[1:4]]
        out["gciCoarse"] = r2
    return _clean_nan(out)


# =====================================================================================================================
# comparison of cases (read-only)
# =====================================================================================================================

def residual_history(case, maxpts=1500):
    """Initial-residual history of a case's solver log: {app, fields: {f: {"x": time, "y": residual}}}."""
    import logparse
    try:
        app = fd.load(os.path.join(case, "system", "controlDict")).get_text(["application"])
    except Exception:  # noqa
        app = None
    p = solver_log(case, app) if app else None
    if not p:
        return {"app": app, "fields": {}, "error": "Çözücü logu yok"}
    snap = logparse.cached_snapshot(p, app)
    tv = snap.get("timeValues") or []
    out = {}
    for f, pts in (snap.get("res") or {}).items():
        if not pts:
            continue
        step = max(1, len(pts) // maxpts)
        sel = pts[::step]
        if sel[-1] is not pts[-1]:
            sel.append(pts[-1])
        xs = [tv[i] if 0 <= i < len(tv) else i for i, _ in sel]
        out[f] = {"x": xs, "y": [y for _, y in sel]}
    return {"app": app, "fields": out, "log": os.path.relpath(p, case), "nTimes": snap.get("nTimes")}


def same_mesh(a, b, cache_=None, ta=None, tb=None, region=""):
    c = cache_ or cache()
    ma, mb = c.mesh(a, ta, region), c.mesh(b, tb, region)
    if ma.nCells != mb.nCells or len(ma.points) != len(mb.points) or ma.nFaces != mb.nFaces:
        return False, ma, mb, f"Mesh'ler farklı: {ma.nCells} / {mb.nCells} hücre"
    if not np.array_equal(ma.owner, mb.owner) or not np.array_equal(ma.neighbour, mb.neighbour):
        return False, ma, mb, "Hücre bağlantıları farklı"
    span = float(np.abs(ma.points).max()) or 1.0
    if not np.allclose(ma.points, mb.points, rtol=0, atol=1e-9 * span):
        return False, ma, mb, "Nokta koordinatları farklı"
    return True, ma, mb, ""


def diff_stats(a, b, field, time_a=None, time_b=None, region=""):
    """Statistics of B − A for a field on two cases that share the same mesh (cell by cell)."""
    c = cache()
    ta = time_a or (pm.time_dirs(a) or [None])[-1]
    tb = time_b or (pm.time_dirs(b) or [None])[-1]
    ok, ma, mb, why = same_mesh(a, b, c, ta, tb, region)
    if not ok:
        return {"sameMesh": False, "reason": why}
    fa = c.field(a, ta, field, ma, region)
    fb = c.field(b, tb, field, mb, region)
    A, B = np.asarray(fa.internal, float), np.asarray(fb.internal, float)
    if A.shape != B.shape:
        return {"sameMesh": True, "error": "Alan boyutları farklı"}
    vol = np.abs(ma.cell_volumes())
    D = B - A
    out = {"sameMesh": True, "field": field, "timeA": ta, "timeB": tb, "nCells": int(ma.nCells)}

    def st(x, ref):
        x = np.asarray(x, float)
        rms = float(np.sqrt(np.mean(x * x)))
        vrms = float(np.sqrt((x * x * vol).sum() / vol.sum()))
        rr = float(np.sqrt(np.mean(np.asarray(ref, float) ** 2)))
        i = int(np.nanargmax(np.abs(x)))
        return {"min": float(np.nanmin(x)), "max": float(np.nanmax(x)), "mean": float(np.nanmean(x)), "rms": rms,
                "rmsVol": vrms, "maxAbs": float(abs(x[i])), "maxAt": ma.cell_centres()[i].tolist(),
                "relRms": (rms / rr) if rr > 0 else None}
    if D.ndim == 1:
        out["stats"] = {"": st(D, A)}
    else:
        out["stats"] = {"mag": st(np.linalg.norm(D, axis=1), np.linalg.norm(A, axis=1))}
        for k, ax in enumerate("xyz"[:D.shape[1]]):
            out["stats"][ax] = st(D[:, k], A[:, k])
    return _clean_nan(out)


def common_fields(cases):
    sets = []
    for c in cases:
        ts = pm.time_dirs(c)
        sets.append({f["name"] for f in pm.field_names(c, ts[-1])} if ts else set())
    return sorted(set.intersection(*sets)) if sets else []
