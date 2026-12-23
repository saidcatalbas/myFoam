"""2D case from a CAD slice: a flow domain one slice thick in z (z0 … z1, back / front caps) is meshed by
snappyHexMesh, then extrudeMesh rebuilds the mesh one cell thick from the 'back' patch and the front / back patches
become 'empty'.

snappyHexMesh is given a copy of the surface without the caps, stretched in z (<name>_2d.stl): the slice's side walls
are vertical, so stretching leaves the plane geometry as it is. Its background box sits on top of the slice, z1 …
z1 + 2·h0, two cubic cells deep: with the caps the points on the box's back / front edges snapped onto them and left
the plane; a box one cell deep leaves every point on the boundary and snappyHexMesh walls off every cell as a
"problem cell"; flat cells (a box inside a thin slice) make layer addition fail. extrudeMesh pulls the back patch
(at z1) down by the slice thickness, so the 2D mesh fills the slice exactly.

The record {file, z0, z1} (SI) is written by the CAD export of a 2D model and lives in .myfoam/meshintent.json under
the key 'twoD' (the flow type 'mode' of meshdiag shares the file).
"""
from __future__ import annotations

import json
import math
import os
import re

import numpy as np

import cases as CS
import foamdict as fd
import polymesh as pm
import surfaces as SF
import templates as T

INTENT = "meshintent.json"
MAX_CELLS = 5_000_000


class Mesh2DError(Exception):
    pass


def _load(case):
    try:
        with open(os.path.join(case, ".myfoam", INTENT), encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _save(case, d):
    os.makedirs(os.path.join(case, ".myfoam"), exist_ok=True)
    with open(os.path.join(case, ".myfoam", INTENT), "w", encoding="utf-8") as f:
        json.dump(d, f)


NAME = re.compile(r"[\w.\-]+\.stl", re.I)     # a file directly in constant/triSurface


def get_record(case):
    """The validated record {file, z0, z1[, zr, xy[, h0]]} or None (zr: z range of the cap-free copy, xy: the surface's
    xy extent [xmin, ymin, xmax, ymax], both once setup() ran; h0: the background cell size setup() used). The file
    comes from a case file (possibly edited or downloaded): a name with a path in it is ignored."""
    r = _load(case).get("twoD")
    if not isinstance(r, dict):
        return None
    try:
        rec = {"file": str(r["file"]), "z0": float(r["z0"]), "z1": float(r["z1"])}
    except (KeyError, TypeError, ValueError):
        return None
    if not NAME.fullmatch(rec["file"]) or not (math.isfinite(rec["z0"]) and math.isfinite(rec["z1"])) or rec["z0"] >= rec["z1"]:
        return None
    def nums(v, n):
        try:
            v = [float(x) for x in v] if isinstance(v, list) and len(v) == n else None
        except (TypeError, ValueError):
            return None
        return v if v and all(math.isfinite(x) for x in v) else None
    zr, xy = nums(r.get("zr"), 2), nums(r.get("xy"), 4)
    if zr and xy and zr[0] < zr[1]:
        rec["zr"], rec["xy"] = zr, xy
        try:
            h0 = float(r.get("h0"))
        except (TypeError, ValueError):
            h0 = None
        if h0 is not None and math.isfinite(h0) and h0 > 0:
            rec["h0"] = h0
    return rec


def _same_xy(src, xy):
    """The surface's xy extent is the one setup() sized the background box for."""
    mn, mx = src.bounds()
    size = max(mx[0] - mn[0], mx[1] - mn[1], 1e-300)
    return all(abs(a - b) <= 1e-6 * size for a, b in zip([mn[0], mn[1], mx[0], mx[1]], xy))


def set_record(case, file, z0, z1):
    """Record a 2D export (after its surface was written). The same file with the same slice and xy extent keeps the set-up: the
    cap-free copy is rebuilt from the new surface with the same stretch, so the box, extrudeMeshDict and a tuned
    snappyHexMeshDict stay valid (as in 3D, where re-sending only replaces the surface). Anything else makes the copy
    stale and setup() has to run again."""
    if not isinstance(file, str) or not NAME.fullmatch(file):
        raise ValueError("2B kaydı: geçersiz yüzey dosyası adı")
    try:
        z0, z1 = float(z0), float(z1)
    except (TypeError, ValueError):
        raise ValueError("2B kaydı: z0 / z1 sayı olmalı")
    if not (math.isfinite(z0) and math.isfinite(z1)) or z0 >= z1:
        raise ValueError("2B kaydı: z0 < z1 olmalı")
    old = get_record(case)
    rec = {"file": file, "z0": z0, "z1": z1}
    tol = max(1e-6 * (z1 - z0), 1e-9 * max(abs(z0), abs(z1), 1.0))
    same = bool(old and old["file"] == file and old.get("zr") and abs(old["z0"] - z0) <= tol and abs(old["z1"] - z1) <= tol
                and os.path.isfile(os.path.join(case, "constant", "triSurface", side_name(file))))
    kept = False
    if same:
        try:
            src = SF.read_any(CS.safe_join(case, "constant/triSurface/" + file))
            if _same_xy(src, old["xy"]):        # else the background box no longer fits the surface
                _write_side(case, src, rec, old["zr"])
                rec["zr"], rec["xy"] = old["zr"], old["xy"]
                if "h0" in old:
                    rec["h0"] = old["h0"]
                kept = True
        except Exception:  # noqa: BLE001 — unreadable / empty new surface: fall back to a fresh set-up
            kept = False
    if not kept:
        _drop_side(case, old)               # the copy belongs to the previous export: stale now
    d = _load(case)
    d["twoD"] = rec
    _save(case, d)


def clear_record(case):
    d = _load(case)
    if "twoD" in d:
        _drop_side(case, get_record(case))
        del d["twoD"]
        _save(case, d)


def side_name(file):
    """Name of the cap-free copy that snappyHexMesh meshes: model.stl → model_2d.stl."""
    return re.sub(r"\.stl$", "", file, flags=re.I) + "_2d.stl"


def _drop_side(case, rec):
    """rec: a record from get_record (validated file name) or None."""
    if not rec:
        return
    rel = "constant/triSurface/" + side_name(rec["file"])
    p = CS.safe_join(case, rel)
    if os.path.isfile(p):
        CS.backup(case, rel)
        os.remove(p)


def _text(case, rel):
    try:
        return fd.read_text(os.path.join(case, rel))[0]
    except OSError:
        return ""


def status(case):
    """record: the twoD record or None; active: the record's surface is in constant/triSurface; slab: blockMeshDict is a
    2D background box (back / front / background patches), possibly left over from an earlier 2D set-up; side: name of
    the cap-free copy; dicts: setup() ran for this export (slab, the copy and system/extrudeMeshDict exist)."""
    rec = get_record(case)
    tri = os.path.join(case, "constant", "triSurface")
    active = bool(rec) and os.path.isfile(os.path.join(tri, rec["file"]))
    bm = _text(case, "system/blockMeshDict")
    slab = bool(re.search(r"\bback\s*\{", bm) and re.search(r"\bfront\s*\{", bm) and re.search(r"\bbackground\s*\{", bm))
    side = side_name(rec["file"]) if rec else None
    sn_path = os.path.join(case, "system", "snappyHexMeshDict")
    snappy2d = None
    if os.path.isfile(sn_path):
        sn_clean = re.sub(r"//[^\n]*|/\*.*?\*/", "", _text(case, "system/snappyHexMeshDict"), flags=re.S)
        snappy2d = bool(side) and (side in sn_clean)
    dicts = bool(active and slab and os.path.isfile(os.path.join(tri, side))
                 and os.path.isfile(os.path.join(case, "system", "extrudeMeshDict")))
    return {"record": rec, "active": active, "slab": slab, "side": side, "dicts": dicts, "snappy2d": snappy2d}


def _write_side(case, src, rec, zr):
    """The surface without its triangles in the planes z0 / z1, z mapped linearly from z0 … z1 to zr (multi-solid
    ASCII STL, regions kept) → region names."""
    z0, z1 = rec["z0"], rec["z1"]
    zs = lambda z: zr[0] + (z - z0) * (zr[1] - zr[0]) / (z1 - z0)  # noqa: E731
    tol = max(1e-6 * (z1 - z0), 1e-9 * max(abs(z0), abs(z1), 1.0))
    P, Tr = src.points, src.tris
    Z = P[Tr][:, :, 2]
    cap = (abs(Z - z0) <= tol).all(1) | (abs(Z - z1) <= tol).all(1)
    side_tris = Tr[~cap]
    if len(side_tris):
        va, vb, vc = P[side_tris[:, 0]], P[side_tris[:, 1]], P[side_tris[:, 2]]
        cr = np.cross(vb - va, vc - va)
        areas = np.linalg.norm(cr, axis=1)
        tot = float(areas.sum())
        if tot > 0:
            nz = np.abs(cr[:, 2]) / np.where(areas > 0, areas, 1.0)
            if float(areas[nz > 0.1].sum()) > 1e-4 * tot:
                raise Mesh2DError("2B yüzeyi z yönünde düz bir prizma değil (eğik yan yüzler var): 2B dilim yalnız z eksenine dik duvarlardan oluşmalı")
    out, regions = [], []
    for i, name in enumerate(src.regions):
        sel = Tr[(src.region_ids == i) & ~cap]
        if not len(sel):
            continue
        regions.append(name)
        out.append(f"solid {name}")
        for t in sel:
            a, b, c = ([v[0], v[1], zs(v[2])] for v in (P[t[0]], P[t[1]], P[t[2]]))
            n = [(b[1] - a[1]) * (c[2] - a[2]) - (b[2] - a[2]) * (c[1] - a[1]),
                 (b[2] - a[2]) * (c[0] - a[0]) - (b[0] - a[0]) * (c[2] - a[2]),
                 (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])]
            ln = math.sqrt(sum(x * x for x in n)) or 1.0
            out.append("  facet normal %.6g %.6g %.6g\n    outer loop" % (n[0] / ln, n[1] / ln, n[2] / ln))
            for v in (a, b, c):
                out.append("      vertex %.10g %.10g %.10g" % (v[0], v[1], v[2]))
            out.append("    endloop\n  endfacet")
        out.append(f"endsolid {name}")
    if not regions:
        raise Mesh2DError("2B yüzeyinde dilimin içinden geçen yüz yok")
    rel = "constant/triSurface/" + side_name(rec["file"])
    p = CS.safe_join(case, rel)
    if os.path.exists(p):
        CS.backup(case, rel)
    with open(p, "w", encoding="ascii", newline="\n") as f:
        f.write("\n".join(out) + "\n")
    return regions


def _write(case, rel, obj, content):
    p = os.path.join(case, rel)
    if os.path.exists(p):
        CS.backup(case, rel)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    fd.write_text(p, fd.new_file_text(obj, content, location=os.path.dirname(rel)))


def setup(case, h0=None):
    """Background box for snappyHexMesh (xy: the surface + 2 % of its larger xy size; z: z1 … z1 + 2·h0, two cubic
    cells), the cap-free copy stretched to min(z0, z1 − h0) … z1 + 3·h0 around it, and the extrudeMeshDict that rebuilds
    the mesh one cell thick from the box's 'back' patch down to z0."""
    rec = get_record(case)
    if not rec:
        raise Mesh2DError("Vakada 2B kaydı yok: 2B modeli CAD panelinden Mesh'e gönderin.")
    p = CS.safe_join(case, "constant/triSurface/" + rec["file"])
    if not os.path.isfile(p):
        raise Mesh2DError(f"2B yüzeyi yok: constant/triSurface/{rec['file']}. Modeli CAD panelinden yeniden gönderin.")
    src = SF.read_any(p)
    mn, mx = src.bounds()
    z0, z1 = rec["z0"], rec["z1"]
    th = z1 - z0
    size = max(mx[0] - mn[0], mx[1] - mn[1], mx[2] - mn[2], 1e-300)
    tol = max(1e-3 * th, 1e-9 * size)
    if abs(mn[2] - z0) > tol or abs(mx[2] - z1) > tol:
        raise Mesh2DError(f"{rec['file']} yüzeyinin z aralığı ({mn[2]:g} … {mx[2]:g}) 2B kaydını ({z0:g} … {z1:g}) tutmuyor: "
                          "modeli CAD panelinden yeniden gönderin.")
    pad = 0.02 * max(mx[0] - mn[0], mx[1] - mn[1])
    lo, hi = [mn[0] - pad, mn[1] - pad], [mx[0] + pad, mx[1] + pad]
    sx, sy = hi[0] - lo[0], hi[1] - lo[1]
    if h0 is None:   # ~20 000 background cells in the plane, at least 10 across the short side (2D cells are cheap)
        h0 = float("%.2g" % min(math.sqrt(sx * sy / 20000), min(sx, sy) / 10))
    else:
        try:
            h0 = float(h0)
        except (TypeError, ValueError):
            raise Mesh2DError("Hücre boyu sayı olmalı")
        if not math.isfinite(h0) or h0 <= 0:
            raise Mesh2DError("Hücre boyu pozitif olmalı")
    nx, ny = math.ceil(sx / h0 - 1e-9), math.ceil(sy / h0 - 1e-9)
    nz = 2           # one cell would leave every point on the boundary; more only grows snappy's intermediate mesh
    if nx * ny * nz > MAX_CELLS:
        raise Mesh2DError(f"Arka plan kutusu {nx}×{ny}×{nz} hücre olurdu: hücre boyunu büyütün.")
    lo, hi = lo + [z1], hi + [z1 + 2 * h0]
    zr = [min(z0, z1 - h0), z1 + 3 * h0]
    regions = _write_side(case, src, rec, zr)
    d = _load(case)                 # the stretch is kept: a re-export of the same slice rebuilds the copy with it
    d["twoD"] = {"file": rec["file"], "z0": z0, "z1": z1, "zr": zr, "xy": [mn[0], mn[1], mx[0], mx[1]], "h0": h0}
    _save(case, d)
    import cadzones as CZ   # lazy: cadzones imports this module
    zone_sides = CZ.side_copies(case)    # zone bodies (cut to the slice) stretched the same way, caps kept
    patches = {"xmin": ("background", "wall"), "xmax": ("background", "wall"), "ymin": ("background", "wall"),
               "ymax": ("background", "wall"), "zmin": ("back", "patch"), "zmax": ("front", "patch")}
    _write(case, "system/blockMeshDict", "blockMeshDict", T.block_mesh_box(lo, hi, (nx, ny, nz), patches))
    ext = {"constructFrom": "patch", "sourceCase": '"$FOAM_CASE"', "sourcePatches": "(back)", "exposedPatchName": "front",
           "flipNormals": "false", "extrudeModel": "linearDirection", "nLayers": "1", "expansionRatio": "1.0",
           "linearDirectionCoeffs": {"direction": "(0 0 -1)", "thickness": T.fmt(th)},
           "mergeFaces": "false", "mergeTol": "0"}
    _write(case, "system/extrudeMeshDict", "extrudeMeshDict", ext)
    return {"mn": lo, "mx": hi, "cells": [nx, ny, nz], "thickness": th, "h0": h0,
            "surface": side_name(rec["file"]), "regions": regions, "zones": zone_sides}


def fn_empty(case, spec, out, info_fields=()):
    """Job step after extrudeMesh: front / back become 'empty' in constant/polyMesh/boundary and in the fields of 0
    (or 0.orig). What snappyHexMesh left in 0 for the mesh before the extrusion goes: 0/polyMesh (with layers it
    writes its points there even with -overwrite; they would replace the extruded mesh's points) and its info fields
    (cellLevel, nSurfaceLayers… sized for that mesh)."""
    rel = "constant/polyMesh/boundary"
    bp = os.path.join(case, rel)
    if not os.path.isfile(bp):
        raise RuntimeError("2B: constant/polyMesh/boundary yok (extrudeMesh çalıştı mı?)")
    doc = fd.load(bp)
    missing = [n for n in ("front", "back") if doc.get(["__list__", "@" + n]) is None]
    if missing:
        raise RuntimeError("2B: mesh'te " + ", ".join(missing) + " yaması yok; extrudeMesh back yamasından çekmedi.")
    CS.backup(case, rel)
    for n in ("front", "back"):
        doc.set(["__list__", "@" + n, "type"], "empty")
        if doc.get(["__list__", "@" + n, "inGroups"]) is not None:
            doc.delete(["__list__", "@" + n, "inGroups"])
    fd.save(doc)
    out("[myFoam] 2B: front ve back yamaları empty yapıldı")
    if CS.drop_time0_mesh(case):
        out("[myFoam] 2B: 0/polyMesh kaldırıldı (snappyHexMesh'in extrude öncesi noktaları)")
    gone = []
    for zd in ("0", "0.orig"):
        d = os.path.join(case, zd)
        for fn in (os.listdir(d) if os.path.isdir(d) else []):
            if fn.split(".gz")[0] in info_fields and os.path.isfile(os.path.join(d, fn)):
                os.remove(os.path.join(d, fn))
                gone.append(f"{zd}/{fn}")
    if gone:
        out("[myFoam] 2B: extrude öncesi mesh'in bilgi alanları kaldırıldı: " + ", ".join(gone))
    for zdir in ("0", "0.orig"):
        if not os.path.isdir(os.path.join(case, zdir)):
            continue
        done = []
        for f in pm.field_names(case, zdir):
            name = f["name"]
            fp = os.path.join(case, zdir, name)
            try:
                fdoc = fd.load(fp)
                if fdoc.get(["boundaryField"]) is None:
                    continue
                if all(str(fdoc.get(["boundaryField", n, "type"]) or "") == "empty" for n in ("front", "back")):
                    continue
                CS.backup(case, f"{zdir}/{name}")
                for n in ("front", "back"):
                    fdoc.set(["boundaryField", n], {"type": "empty"})
                fd.save(fdoc)
                done.append(name)
            except Exception:  # noqa
                out(f"[myFoam] 2B: {zdir}/{name} güncellenemedi (front / back sınır koşulunu elle empty yapın)")
        if done:
            out(f"[myFoam] 2B: {zdir} alanlarında front / back empty: " + ", ".join(done))
