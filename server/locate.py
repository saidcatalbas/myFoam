"""locationInMesh: the closed surfaces snappyHexMesh uses, the background box, and a suggested seed point (moved out of
app.py so that the Parametric Study can place the point for a geometry variant without the HTTP layer).

Zone-body STLs (cadzones) and their 2D copies are never candidates: a refinement / MRF / porous zone lies inside the
flow, and 'outside every surface' would otherwise exclude it from the search.
"""
from __future__ import annotations

import json
import os
import re

import numpy as np

import cadzones as CZ
import foamdict as fd
import mesh2d as M2
import polymesh as pm
import surfaces as SF
import templates as T


class LocateError(Exception):
    def __init__(self, code, msg):
        super().__init__(msg)
        self.code = code


def _zone_names(c):
    rec = CZ.load(c)
    out = set()
    for z in (rec or {}).get("zones", []):
        out.add(z["file"])
        out.add(M2.side_name(z["file"]))
    return out


def snappy_surfaces(c, files=None):
    """Closed-surface candidates for locationInMesh: the triSurface files snappyHexMeshDict uses (else all), without
    zone bodies."""
    tri = os.path.join(c, "constant", "triSurface")
    zones = _zone_names(c)
    if files is None:
        files = []
        try:
            geo = (fd.load(os.path.join(c, "system", "snappyHexMeshDict")).to_json().get("geometry") or {})
            for k, v in geo.items():
                if isinstance(v, dict) and (v.get("type", "triSurfaceMesh") in ("triSurfaceMesh", "distributedTriSurfaceMesh")):
                    files.append(fd.unquote(v.get("file", k)))
        except Exception:  # noqa
            files = []
        files = [f for f in files if os.path.exists(os.path.join(tri, f)) and f not in zones]
        if not files and os.path.isdir(tri):
            files = [f for f in sorted(os.listdir(tri)) if f.lower().endswith(SF.SURFACE_EXT) and not f.endswith(".eMesh") and f not in zones]
    else:
        files = [f for f in files if f not in zones]
    surfs = []
    for f in files or []:
        try:
            s = SF.read_any(os.path.join(tri, f))
            s.name = f
            surfs.append(s)
        except Exception:  # noqa
            pass
    return surfs


def background_box(c, mesh_bounds=None):
    """(min, max, source, uniform-cells) of the background mesh: blockMeshDict, else the current mesh (mesh_bounds():
    (min, max) from a cache; else read here), else None."""
    bm = os.path.join(c, "system", "blockMeshDict")
    if os.path.exists(bm):
        try:
            j = fd.load(bm).to_json()
            verts = [T.parse_vec(x) for x in re.findall(r"\(([^()]*)\)", j.get("vertices", ""))]
            sc = T.fnum(j.get("scale", j.get("convertToMeters", "1")), 1)
            if verts:
                v = np.array(verts, float) * sc
                mn, mx = v.min(0).tolist(), v.max(0).tolist()
                cells = None
                blocks = j.get("blocks", "")
                blocks = blocks if isinstance(blocks, str) else json.dumps(blocks)
                bl = re.findall(r"hex\s*\(([^)]*)\)\s*(?:\w+\s*)?\(\s*(\d+)\s+(\d+)\s+(\d+)\s*\)\s*simpleGrading\s*\(\s*([^)]*)\)", blocks)
                if len(bl) == 1 and len(verts) == 8 and all(abs(T.fnum(g, 0) - 1) < 1e-12 for g in bl[0][4].split()):
                    cells = (mn, mx, [int(bl[0][1]), int(bl[0][2]), int(bl[0][3])])
                return mn, mx, "blockMeshDict", cells
        except Exception:  # noqa
            pass
    try:
        mn, mx = mesh_bounds() if mesh_bounds else pm.Mesh(os.path.join(c, "constant", "polyMesh")).bounds()
        return list(mn), list(mx), "mesh", None
    except Exception:  # noqa
        return None


def slice2d(c):
    """(z0, z1) of a 2D slice whose background box is set up (mesh2d), else None."""
    st = M2.status(c)
    return (st["record"]["z0"], st["record"]["z1"]) if st["record"] and st["dicts"] else None


def suggest(c, mode="external", files=None, pick=None, mesh_bounds=None):
    """Suggested locationInMesh → {location, bounds, check, surfaces}. With pick={point, dir} the point is placed from a
    click on a surface (into the wall for internal flow, away from it for external flow). LocateError(code, msg)."""
    surfs = snappy_surfaces(c, files)
    bg = background_box(c, mesh_bounds)
    if bg:
        mn, mx = bg[0], bg[1]
    else:
        if not surfs:
            raise LocateError(400, "Arka plan mesh'i veya geometri yok")
        b = np.array([s.bounds() for s in surfs])
        mn, mx = b[:, 0].min(0), b[:, 1].max(0)
        span = mx - mn
        mn, mx = (mn - span).tolist(), (mx + span).tolist()
    skip = slice2d(c)
    # 2D slice: the point is sought in the slice under the background box (same xy), then lifted into the box
    smn, smx = ([mn[0], mn[1], skip[0]], [mx[0], mx[1], skip[1]]) if skip else (mn, mx)
    if pick:
        p, gap = SF.location_from_pick(surfs, pick["point"], pick["dir"], mode, (smn, smx) if bg else None)
        if p is None:
            raise LocateError(404, "Tıklanan yüzeyin " + ("içinde" if mode == "internal" else "dışında")
                              + " uygun nokta bulunamadı (yüzey kapalı mı? arka plan kutusu geometriyi içeriyor mu?)")
    else:
        p = SF.suggest_location(smn, smx, surfs, mode)
        if p is None:
            raise LocateError(404, "Uygun nokta bulunamadı")
    loc = [float(x) for x in p]
    if skip:   # not halfway: the box's refinement splits it in halves, quarters…
        loc[2] = float(mn[2]) + 0.37 * (float(mx[2]) - float(mn[2]))
    return {"location": loc, "bounds": [list(mn), list(mx)], "surfaces": [s.name for s in surfs],
            "check": SF.location_check(surfs, loc, (mn, mx) if bg else None, bg[3] if bg else None, skip_z=skip)}
