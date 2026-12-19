"""Meshing diagnostics beyond the generic log rules: snappyHexMesh log parsing (layer coverage, quality, phases),
wrong-region / leak detection against the user's intent, cell-count estimate, and a small run history.

Everything here reads the case's own logs (logs/log.snappyHexMesh, log.checkMesh, log.decomposePar) and
<case>/.myfoam/*.json, so it works for any job. `analyze()` returns issues in the diagnose.py dict format.
"""

from __future__ import annotations

import json
import math
import os
import re
import time

import numpy as np

# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------


def _issue(id_, severity, title, message, where=None, evidence=None, suggestions=None, fixes=None):
    return {"id": id_, "severity": severity, "title": title, "message": message, "where": where or {},
            "evidence": evidence, "suggestions": suggestions or [], "fixes": fixes or []}


def _read(case, name):
    p = os.path.join(case, "logs", "log." + name)
    try:
        with open(p, errors="replace") as f:
            return f.read()
    except OSError:
        return ""


def _jload(case, name):
    try:
        with open(os.path.join(case, ".myfoam", name), encoding="utf-8") as f:
            d = json.load(f)
        return d
    except (OSError, ValueError):
        return None


def _jsave(case, name, obj):
    os.makedirs(os.path.join(case, ".myfoam"), exist_ok=True)
    with open(os.path.join(case, ".myfoam", name), "w", encoding="utf-8") as f:
        json.dump(obj, f)


# ---------------------------------------------------------------------------
# snappyHexMesh log
# ---------------------------------------------------------------------------

_NUM = r"([-+0-9.eE]+)"


def parse_snappy(text):
    """Structured summary of a snappyHexMesh log (works on partial logs)."""
    r = {"layers": [], "nearWall": {}, "extruded": None, "added": None, "quality": [], "illegal": None,
         "phases": {}, "total": None, "surfIter0": None, "surfStopped0": False, "finished": False,
         "initialCells": None, "afterSubset": None, "finalCells": None, "keeping": None, "addLayers": None}
    m = re.search(r"^addLayers\s+(\w+);", text, re.M)
    lines = text.splitlines()
    sec = None
    for i, ln in enumerate(lines):
        mm = re.match(r"Initial mesh : cells:(\d+)", ln)
        if mm:
            r["initialCells"] = int(mm.group(1))
        mm = re.match(r"After subsetting : cells:(\d+)", ln)
        if mm:
            r["afterSubset"] = int(mm.group(1))
        mm = re.match(r"(?:Layer mesh|Refined mesh|Snapped mesh|Mesh with layers|After subsetting) : cells:(\d+)", ln)
        if mm:
            r["finalCells"] = int(mm.group(1))
        mm = re.match(r"Selected for keeping : (\d+) cells", ln)
        if mm:
            r["keeping"] = int(mm.group(1))
        mm = re.match(r"Surface refinement iteration (\d+)", ln)
        if mm:
            sec = "surf" + mm.group(1)
        mm = re.match(r"(Feature|Shell|Dangling|Snapping|Morph|Layer)\w* .*iteration", ln)
        if mm and not ln.startswith("Surface"):
            sec = None
        if sec == "surf0":
            mm = re.match(r"Selected for refinement : (\d+) cells \(out of (\d+)\)", ln)
            if mm:
                r["surfIter0"] = (int(mm.group(1)), int(mm.group(2)))
                sec = None
        mm = re.match(r"Extruding (\d+) out of (\d+) faces \(([-+0-9.eE]+)%\)", ln)
        if mm:
            r["extruded"] = {"n": int(mm.group(1)), "of": int(mm.group(2)), "pct": float(mm.group(3))}
        mm = re.match(r"Added (\d+) out of (\d+) cells \(([-+0-9.eE]+)%\)", ln)
        if mm:
            r["added"] = {"n": int(mm.group(1)), "of": int(mm.group(2)), "pct": float(mm.group(3))}
        mm = re.match(r"(Mesh refined|Mesh snapped|Layers added|Finished meshing) in = " + _NUM + r" s", ln)
        if mm:
            r["phases"][{"Mesh refined": "refine", "Mesh snapped": "snap", "Layers added": "layers", "Finished meshing": "total"}[mm.group(1)]] = float(mm.group(2))
        mm = re.match(r"Finished meshing with (\d+) illegal faces", ln)
        if mm:
            r["illegal"] = int(mm.group(1))
        if ln.startswith("Finished meshing"):
            r["finished"] = True
        # near-wall table (before layer addition)
        if re.match(r"patch\s+faces\s+layers\s+avg thickness", ln):
            j = i + 3
            tmp = {}
            while j < len(lines) and lines[j].strip():
                c = lines[j].split()
                if len(c) >= 5:
                    try:
                        tmp[c[0]] = {"faces": int(c[1]), "target": int(c[2]), "nearWall": float(c[3]), "overall": float(c[4])}
                    except ValueError:
                        pass
                j += 1
            r["nearWall"] = tmp
        # final coverage table
        if re.match(r"patch\s+faces\s+layers\s+overall thickness", ln):
            j = i + 3
            rows = []
            while j < len(lines) and lines[j].strip():
                c = lines[j].split()
                if len(c) >= 6:
                    try:
                        rows.append({"patch": c[0], "faces": int(c[1]), "target": int(c[2]), "mesh": float(c[3]),
                                     "thickness": float(c[4]), "percent": float(c[5])})
                    except ValueError:
                        pass
                j += 1
            r["layers"] = rows
        # final quality block ("Checking faces in error" ... lines "... : N")
        if ln.startswith("Checking faces in error"):
            q = []
            j = i + 1
            while j < len(lines) and re.match(r"\s+\S.*:\s+\d+\s*$", lines[j]):
                mq = re.match(r"\s+(.*?)\s*:\s+(\d+)\s*$", lines[j])
                if int(mq.group(2)) > 0:
                    q.append({"check": mq.group(1).strip(), "n": int(mq.group(2))})
                j += 1
            r["quality"] = q
    if m:
        r["addLayers"] = m.group(1) == "true"
    return r


def layer_rows(case):
    """Per-patch layer rows for the Mesh panel: coverage table + near-wall thickness + extruded/added percentages."""
    s = parse_snappy(_read(case, "snappyHexMesh"))
    rows = []
    for row in s["layers"]:
        nw = s["nearWall"].get(row["patch"], {})
        rows.append(dict(row, nearWall=nw.get("nearWall")))
    return {"rows": rows, "extruded": s["extruded"], "added": s["added"], "phases": s["phases"], "finished": s["finished"],
            "quality": s["quality"], "illegal": s["illegal"]}


# ---------------------------------------------------------------------------
# diagnose.py hook
# ---------------------------------------------------------------------------

LAYER_WARN = 80.0   # % (thickness / extruded faces / added cells)


def analyze(case, app, mon=None):
    """Extra issues for a finished/failed mesh job step. `app` is the application name of the step."""
    out = []
    try:
        if app == "decomposePar":
            txt = _read(case, "decomposePar")
            m = re.search(r"Cannot find patchField entry for (\S+)", txt)
            if m and os.path.exists(os.path.join(case, "system", "snappyHexMeshDict")):
                out.append(_issue(
                    "mesh-decompose-fields", "error", "Paralel mesh: 0/ alanları yeni yamalarla uyuşmuyor",
                    f"decomposePar mesh'ten önce 0/ alanlarını da ayrıştırmaya çalıştı ve '{m.group(1)}' yaması için sınır koşulu bulamadı. "
                    "Mesh üretirken alanlar gerekmez: decomposePar '-copyZero' ile yalnızca 0 klasörünü kopyalamalıdır.",
                    {"stage": "mesh", "panel": "mesh"}, None,
                    suggestions=["Mesh sekmesinde 'Paralel' seçiliyse güncel sürüm bunu otomatik yapar", "Küçük meshlerde seri çalıştırmak daha hızlıdır"],
                    fixes=[{"label": "decomposePar -force -copyZero çalıştır", "kind": "run",
                            "steps": [{"app": "decomposePar", "args": ["-force", "-copyZero"]}]}]))
        if app == "snappyHexMesh":
            out.extend(analyze_snappy(case))
    except Exception:  # noqa  (diagnostics must never break the job)
        pass
    return out


def analyze_snappy(case):
    s = parse_snappy(_read(case, "snappyHexMesh"))
    out = []
    where = {"stage": "mesh", "panel": "mesh", "file": "system/snappyHexMeshDict"}
    # surface refinement selected nothing in its first iteration → level 0 or surface outside the background mesh
    if s["surfIter0"] is not None and s["surfIter0"][0] == 0:
        out.append(_issue("snappy-no-surface-cells", "warning", "Yüzey inceltmesi hiç hücre seçmedi",
                          "İlk yüzey inceltme turunda hiçbir hücre seçilmedi: yüzey seviyesi (0 0) olabilir ya da geometri arka plan "
                          "kutusunun dışında/çok küçük kalmıştır (arka plan hücresi yüzeyi görmüyor).",
                          dict(where, focus="snappy:surfaces"),
                          suggestions=["Yüzey seviyesini (2 3) gibi bir değere yükseltin", "Geometri ile blockMesh kutusunun aynı birimde olduğunu doğrulayın",
                                       "Arka plan hücresini geometrinin en küçük ayrıntısından büyük olmayacak şekilde küçültün"]))
    elif s["surfIter0"] is not None and 0 < s["surfIter0"][0] < 10:
        out.append(_issue("snappy-few-cells", "info", f"Yüzey inceltmesi yalnızca {s['surfIter0'][0]} hücre seçti",
                          "minRefinementCells (10) altında kalan seçim inceltmeyi durdurur; geometri arka plan hücresine göre çok küçük olabilir.",
                          where, suggestions=["Arka plan hücre sayısını artırın ya da yüzey seviyesini yükseltin"]))
    # layers
    if s["addLayers"] and s["finished"] and not s["layers"] and "Layer mesh" not in _read(case, "snappyHexMesh"):
        out.append(_issue("snappy-no-layers", "warning", "Sınır tabakası eklenmedi",
                          "addLayers açık ama log'da katman tablosu yok: layers bölümü boş ya da yama adları eşleşmiyor.",
                          dict(where, focus="snappy:layers"),
                          suggestions=["Sınır tabakaları bölümünde yama adlarını (ör. \"model.*\" ya da yama adı) kontrol edin"]))
    if s["layers"]:
        zero = [r for r in s["layers"] if r["faces"] > 0 and r["mesh"] < 0.05]
        low = []
        for r in s["layers"]:
            if r["faces"] <= 0 or r in zero:
                continue
            why = []
            if r["percent"] < LAYER_WARN:
                why.append(f"kalınlık %{r['percent']:.0f}")
            if r["mesh"] < r["target"] * 0.9:
                why.append(f"ortalama {r['mesh']:.2g}/{r['target']} katman")
            if why:
                low.append(f"{r['patch']} ({', '.join(why)})")
        if zero:
            out.append(_issue("snappy-zero-layers", "warning", "Katman çöktü: hiç katman eklenmedi",
                              "Şu yamalarda katman oluşmadı: " + ", ".join(r["patch"] for r in zero) + ". Kalınlık yerel hücre boyutundan büyük kalıyor "
                              "ya da kalite kontrolleri tüm katmanları geri aldı.",
                              dict(where, focus="snappy:layers"),
                              suggestions=["finalLayerThickness'ı 0.3'e, katman sayısını 2'ye düşürün", "expansionRatio'yu 1.1-1.2 yapın",
                                           "Yüzey seviyesini artırarak duvar hücrelerini küçültün", "minThickness'ı azaltın (0.05)"]))
        ex = s["extruded"] or {}
        ad = s["added"] or {}
        if low or (ex.get("pct", 100) < LAYER_WARN) or (ad.get("pct", 100) < LAYER_WARN):
            metrics = []
            if ex:
                metrics.append(f"yüzlerin %{ex['pct']:.0f}'i katmanlandı")
            if ad:
                metrics.append(f"istenen hücrelerin %{ad['pct']:.0f}'i eklendi")
            if low or ex.get("pct", 100) < LAYER_WARN or ad.get("pct", 100) < LAYER_WARN:
                out.append(_issue("snappy-layer-coverage", "warning", "Sınır tabakası kapsaması düşük",
                                  ("; ".join(metrics) + ". " if metrics else "") + ("Düşük yamalar: " + ", ".join(low) + "." if low else ""),
                                  dict(where, focus="snappy:layers"),
                                  suggestions=["90° köşelerde katman kaybı normaldir: featureAngle'ı 150-180, nBufferCellsNoExtrude'u 1 yapın",
                                               "relativeSizes true ile finalLayerThickness 0.3-0.5 deneyin", "minThickness'ı azaltın",
                                               "maxThicknessToMedialRatio'yu 0.5'e çıkarın, nRelaxIter / nLayerIter'ı artırın",
                                               "Yüzey inceltme seviyesini artırın (katman, hücreye göre ölçeklenir)"]))
    if s["quality"] or (s["illegal"] or 0) > 0:
        q = "; ".join(f"{x['check']}: {x['n']}" for x in s["quality"]) or f"{s['illegal']} geçersiz yüz"
        out.append(_issue("snappy-quality", "warning", "snappyHexMesh son kalite kontrolünde hatalı yüzler var",
                          f"Son mesh kalite ayarlarını sağlamıyor ({q}). Çözücü bu hücrelerde sorun çıkarabilir.",
                          dict(where, focus="snappy:quality"),
                          suggestions=["Kalite sekmesinde hatalı hücreleri 3B'de inceleyin", "snapControls'ta nSolveIter / nRelaxIter'ı artırın",
                                       "Katman eklemeyi kapatıp yalnızca snap kalitesini deneyin", "meshQualityControls 'relaxed' bloğunu kullanın"]))
    return out


# ---------------------------------------------------------------------------
# intent (external / internal) and region checks
# ---------------------------------------------------------------------------

def get_intent(case):
    d = _jload(case, "meshintent.json")
    return d.get("mode") if isinstance(d, dict) and d.get("mode") in ("external", "internal") else None


def set_intent(case, mode):
    if mode not in ("external", "internal"):
        raise ValueError("mode external|internal olmalı")
    d = _jload(case, "meshintent.json")     # other keys (the 2D record of mesh2d.py) are kept
    d = d if isinstance(d, dict) else {}
    d.update({"mode": mode, "ts": time.time()})
    _jsave(case, "meshintent.json", d)
    return mode


def region_check(case, mesh_mn, mesh_mx, surf_mn, surf_mx, bg_mn=None, bg_mx=None, intent=None, mesh_volume=None, surf_volume=None):
    """Compare the finished mesh's bounding box with the geometry and background box.
    external: the mesh must reach the background box (far field); internal: it must stay within the geometry."""
    intent = intent or get_intent(case)
    if intent is None or surf_mn is None:
        return None
    mn, mx = np.array(mesh_mn, float), np.array(mesh_mx, float)
    smn, smx = np.array(surf_mn, float), np.array(surf_mx, float)
    L = float((smx - smn).max()) or 1.0
    vol = lambda a, b: float(np.prod(np.maximum(b - a, 1e-12)))  # noqa: E731
    where = {"stage": "mesh", "panel": "mesh", "file": "system/snappyHexMeshDict", "path": ["castellatedMeshControls", "locationInMesh"],
             "focus": "snappy:locationInMesh"}
    if intent == "external" and bg_mn is not None:
        bmn, bmx = np.array(bg_mn, float), np.array(bg_mx, float)
        reach = vol(mn, mx) / vol(bmn, bmx)
        if reach < 0.2 and vol(bmn, bmx) > 3 * vol(smn, smx):
            return _issue("snappy-region", "error", "Mesh yalnızca geometrinin içini kapsıyor (dış akış seçili)",
                          "Dış akış seçilmişti ama mesh arka plan kutusunun yalnızca "
                          f"%{reach * 100:.0f}'ini dolduruyor: locationInMesh gövdenin İÇİNDE kalmış, arka plan yamaları (giriş/çıkış/yanlar) silinmiş. "
                          "locationInMesh gövdenin DIŞINDA, kutunun içinde olmalı.", where,
                          fixes=[{"label": "Konumu otomatik bul (dış akış)", "kind": "action", "action": "autoLocation", "mode": "external"}])
    if intent == "internal":
        tol = 0.02 * L
        over = float(max((smn - mn).max(), (mx - smx).max()))
        by_bbox = over > tol and vol(mn, mx) > 1.15 * vol(smn, smx)
        by_vol = bool(mesh_volume and surf_volume and mesh_volume > 1.05 * surf_volume)   # bg pad is only ~2 % per axis: compare volumes
        if by_bbox or by_vol:
            return _issue("snappy-leak", "error", "Sızıntı: mesh geometrinin dışına taşıyor (iç akış seçili)",
                          "İç akış için mesh geometrinin sınır kutusunda kalmalıydı; mesh arka plan kutusunun tamamına yayılmış. "
                          "Yüzey kapalı değil (delik/boşluk) ya da locationInMesh geometrinin dışında olabilir.", dict(where, panel="mesh"),
                          suggestions=["Geometri panelinde yüzeyin kapalı olup olmadığını (surfaceCheck) kontrol edin",
                                       "Giriş/çıkış gibi açık uçları kapak yüzeyleriyle kapatın", "Yüzey seviyesini artırarak ince boşlukları yakalayın"],
                          fixes=[{"label": "Konumu otomatik bul (iç akış)", "kind": "action", "action": "autoLocation", "mode": "internal"}])
    return None


# ---------------------------------------------------------------------------
# cell-count estimate
# ---------------------------------------------------------------------------

# same rule as the Mesh wizard (mesh.js FAR_RE / IO_RE): in a CAD flow domain (tunnel − body) the far-field faces
# and inlet/outlet stay at background resolution (level (0 0)), so they must not count as refined surface
FAR_RE = re.compile(r"^(sides?|top|bottom|farfield|freestream|symmetry)$", re.I)
IO_RE = re.compile(r"inlet|outlet|inflow|outflow|giris|cikis|farfield|atmosphere", re.I)


def coarse_regions(s):
    """Region names of surface `s` the wizard leaves unrefined (only for flow-domain STLs with far-field faces)."""
    names = list(s.regions or [])
    if not any(FAR_RE.match(n) for n in names):
        return set()
    return {n for n in names if FAR_RE.match(n) or IO_RE.search(n)}


def refined_area(s, coarse=None):
    """Surface area without the given (unrefined) regions."""
    if not coarse or not len(s.tris):
        return s.area()
    p, t = s.points, s.tris
    a = 0.5 * np.linalg.norm(np.cross(p[t[:, 1]] - p[t[:, 0]], p[t[:, 2]] - p[t[:, 0]]), axis=1)
    keep = np.ones(len(a), bool)
    for i, n in enumerate(s.regions):
        if n in coarse:
            keep &= s.region_ids != i
    return float(a[keep].sum())


def surface_data(surfs, coarse_of=coarse_regions):
    """[{area, volume, edgeLength}] for estimate(); coarse_of(s) → region names that are not refined."""
    return [{"area": refined_area(s, coarse_of(s)), "volume": s.volume() if s.edges_count()["open"] == 0 else 0.0,
             "edgeLength": s.feature_length(150)} for s in surfs]

def estimate(surfaces, level_min, level_max, feature_level, n_between, n_layers, bg, mode, wake=None, regions=None):
    """Rough final cell count.

    surfaces: [{"area", "volume", "edgeLength"}]; bg: {"mn","mx","cells":[nx,ny,nz]}; wake: {"mn","mx","level"}.
    Calibrated against snappyHexMesh runs: the band of surface-refined cells holds about 1.4 * nCellsBetweenLevels *
    A / h^2 cells, layers add ~0.9 * A / h^2 per layer.
    """
    mn, mx = np.array(bg["mn"], float), np.array(bg["mx"], float)
    nx = bg["cells"]
    h0 = float(np.mean((mx - mn) / np.array(nx, float)))
    hl = lambda lv: h0 / (2.0 ** lv)  # noqa: E731
    n_between = max(1.0, float(n_between))
    A = sum(s.get("area", 0.0) for s in surfaces)
    V = sum(s.get("volume") or 0.0 for s in surfaces)
    Lf = sum(s.get("edgeLength", 0.0) for s in surfaces)
    hmin = hl(level_min)
    surf = 1.4 * n_between * A / hmin ** 2 if level_min > 0 else 0.0
    if level_max > level_min:
        surf += 0.15 * A / hl(level_max) ** 2          # curvature / sharp-region share
    edges = n_between * n_between * Lf / hl(feature_level) if feature_level and feature_level > level_min else 0.0
    wk = 0.0
    wake_vol = 0.0
    for rg in list(regions or []) + ([wake] if wake else []):
        wmn, wmx = np.maximum(np.array(rg["mn"], float), mn), np.minimum(np.array(rg["mx"], float), mx)
        vol = float(np.prod(np.maximum(wmx - wmn, 0)))
        wake_vol += vol
        wk += vol / hl(rg["level"]) ** 3
    bgvol = float(np.prod(mx - mn))
    keep = bgvol if mode == "external" else (V or bgvol)
    if mode == "external":
        keep = max(keep - V, 0)
    base = max(keep - wake_vol, 0.0) / h0 ** 3
    layers = 0.9 * A / hmin ** 2 * n_layers if n_layers and level_min > 0 else 0.0
    total = base + surf + edges + wk + layers
    return {"cells": int(total), "low": int(total / 1.6), "high": int(total * 1.6), "h0": h0,
            "levels": [{"level": L, "size": hl(L)} for L in range(0, 9)],
            "parts": {"background": int(base), "surface": int(surf + edges), "regions": int(wk), "layers": int(layers)}}


def estimate_2d(surfaces, level_min, level_max, n_between, n_layers, bg, thickness, regions=None):
    """estimate() for a 2D slice: the same calibration in the xy plane (surface area / slice thickness = perimeter).

    cells: the 2D mesh extrudeMesh builds (one cell per back-patch face); twoD.cells3d: snappyHexMesh's intermediate
    mesh, where a cell at level L is nz · 2^L cells deep because refinement splits z as well.
    """
    mn, mx = np.array(bg["mn"], float), np.array(bg["mx"], float)
    n = [float(x) for x in bg["cells"]]
    nz = max(1, int(n[2]))
    h0 = float(np.mean((mx[:2] - mn[:2]) / np.array(n[:2])))
    hl = lambda lv: h0 / (2.0 ** lv)  # noqa: E731
    deep = lambda lv: nz * 2.0 ** lv  # noqa: E731
    nb = max(1.0, float(n_between))
    th = max(float(thickness), 1e-300)
    P = sum(s.get("area", 0.0) for s in surfaces) / th
    V = sum(s.get("volume") or 0.0 for s in surfaces)
    area = V / th if V > 0 else float(np.prod(mx[:2] - mn[:2]))
    band = 1.4 * nb * P / hl(level_min) if level_min > 0 else 0.0
    sharp = 0.15 * P / hl(level_max) if level_max > level_min else 0.0
    wk = wk3 = r_area = 0.0
    for rg in regions or []:
        a = float(np.prod(np.maximum(np.minimum(np.array(rg["mx"], float)[:2], mx[:2]) - np.maximum(np.array(rg["mn"], float)[:2], mn[:2]), 0)))
        r_area += a
        wk += a / hl(rg["level"]) ** 2
        wk3 += a / hl(rg["level"]) ** 2 * deep(rg["level"])
    base = max(area - r_area, 0.0) / h0 ** 2
    layers = 0.9 * P / hl(level_min) * n_layers if n_layers and level_min > 0 else 0.0
    total = base + band + sharp + wk + layers
    c3 = base * nz + (band + layers) * deep(level_min) + sharp * deep(level_max) + wk3
    return {"cells": round(total), "low": round(total / 1.6), "high": round(total * 1.6), "h0": h0,
            "levels": [{"level": L, "size": hl(L)} for L in range(0, 9)],
            "parts": {"background": round(base), "surface": round(band + sharp), "regions": round(wk), "layers": round(layers)},
            "twoD": {"cells3d": round(c3), "nz": nz}}


def estimate_from_case(case, surfs, bg, mode=None, two_d=None):
    """Estimate from the case's own snappyHexMeshDict + blockMesh box. surfs: surfaces.Surface list; bg: {"mn","mx","cells"}.
    two_d: slice thickness when the dict is a 2D set-up (mesh2d) → estimate_2d()."""
    import foamdict as fd
    import templates as T
    d = fd.load(os.path.join(case, "system", "snappyHexMeshDict")).to_json()
    cm = d.get("castellatedMeshControls") or {}
    rs = cm.get("refinementSurfaces") or {}
    lv = []
    for v in rs.values():
        if isinstance(v, dict) and v.get("level"):
            nums = re.findall(r"\d+", str(v["level"]))
            if len(nums) >= 2:
                lv.append([int(nums[0]), int(nums[1])])
    lmin = int(min(x[0] for x in lv)) if lv else 0
    lmax = int(max(x[1] for x in lv)) if lv else lmin
    feats = cm.get("features") or []
    fl = max([int(float(str(f.get("level", 0)))) for f in feats if isinstance(f, dict)] or [0])
    nl = max([int(x) for x in re.findall(r"nSurfaceLayers\s+(\d+)", json.dumps(d.get("addLayersControls", {}).get("layers", {})).replace('"', " ").replace(":", " "))] or [0])         if str(d.get("addLayers", "false")).lower() == "true" else 0
    geo = d.get("geometry") or {}
    regions = []
    for name, rr in (cm.get("refinementRegions") or {}).items():
        g = geo.get(name) or {}
        if not isinstance(g, dict) or str(g.get("type")) not in ("box", "searchableBox"):
            continue
        lvs = re.findall(r"\(\s*[-+0-9.eE]+\s+(\d+)\s*\)", str(rr.get("levels", "")))
        if lvs:
            regions.append({"mn": T.parse_vec(str(g["min"])), "mx": T.parse_vec(str(g["max"])), "level": int(lvs[-1])})
    # regions the dict keeps at level (0 0) are not refined (e.g. the far field of a CAD flow domain)
    key_of = {fd.unquote(str(v.get("file", k))) if isinstance(v, dict) else k: (v.get("name", k) if isinstance(v, dict) else k)
              for k, v in geo.items()}

    def coarse_of(s):
        ent = rs.get(key_of.get(s.name, s.name)) or rs.get(s.name) or {}
        regs = ent.get("regions") if isinstance(ent, dict) else None
        out = set()
        for rn, rv in (regs or {}).items():
            if isinstance(rv, dict) and [int(x) for x in re.findall(r"\d+", str(rv.get("level", "")))][:2] == [0, 0]:
                out.add(rn)
        return out
    sd = surface_data(surfs, coarse_of)
    nb = float(str(cm.get("nCellsBetweenLevels", 3)))
    mode = mode or get_intent(case) or "external"
    if two_d:
        return estimate_2d(sd, lmin, lmax, nb, nl, bg, two_d, regions=regions), {
            "levelMin": lmin, "levelMax": lmax, "feature": 0, "layers": nl,
            "maxGlobalCells": int(float(str(cm.get("maxGlobalCells", 0)) or 0))}
    return estimate(sd, lmin, lmax, fl, nb, nl, bg, mode, regions=regions), {
        "levelMin": lmin, "levelMax": lmax, "feature": fl, "layers": nl, "maxGlobalCells": int(float(str(cm.get("maxGlobalCells", 0)) or 0))}


# ---------------------------------------------------------------------------
# run history
# ---------------------------------------------------------------------------

def _dict_summary(case):
    try:
        with open(os.path.join(case, "system", "snappyHexMeshDict"), errors="replace") as f:
            t = f.read()
    except OSError:
        return {}
    lv = re.search(r"refinementSurfaces\s*\{.*?level\s+(\([^)]*\))", t, re.S)
    nl = [int(x) for x in re.findall(r"nSurfaceLayers\s+(\d+)", t)]
    ft = re.search(r"features\s*\(.*?level\s+(\d+)", t, re.S)
    return {"level": lv.group(1) if lv else None, "layers": max(nl) if nl else 0, "feature": ft.group(1) if ft else None}


def record_run(case, mesh, title=None):
    """Append a mesh attempt (cells, quality, layers, time) to <case>/.myfoam/meshruns.json (called after meshing jobs)."""
    import logparse
    runs = _jload(case, "meshruns.json")
    runs = runs if isinstance(runs, list) else []
    stats = {}
    chk = _read(case, "checkMesh")
    cp = os.path.join(case, "logs", "log.checkMesh")
    if chk and os.path.exists(cp) and time.time() - os.path.getmtime(cp) < 3600:
        try:
            stats = logparse.parse_checkmesh(chk).get("stats", {})
        except Exception:  # noqa
            stats = {}
    sn = parse_snappy(_read(case, "snappyHexMesh")) if _read(case, "snappyHexMesh") else None
    sp = os.path.join(case, "logs", "log.snappyHexMesh")
    if sn and (not os.path.exists(sp) or time.time() - os.path.getmtime(sp) > 3600):
        sn = None
    rec = {"ts": time.time(), "cells": int(mesh.nCells), "patches": len(mesh.boundary),
           "maxNonOrtho": stats.get("maxNonOrtho"), "maxSkewness": stats.get("maxSkewness"), "maxAspectRatio": stats.get("maxAspectRatio"),
           "seconds": (sn or {}).get("phases", {}).get("total"), "layers": None, "settings": _dict_summary(case) if sn else {}}
    if sn and sn["layers"]:
        pc = [r["percent"] for r in sn["layers"] if r["faces"] > 0]
        rec["layers"] = {"minPercent": min(pc) if pc else None, "extruded": (sn["extruded"] or {}).get("pct"),
                         "added": (sn["added"] or {}).get("pct")}
    if title:
        rec["title"] = title
    runs.append(rec)
    _jsave(case, "meshruns.json", runs[-20:])
    return rec


def history(case):
    runs = _jload(case, "meshruns.json")
    return runs if isinstance(runs, list) else []
