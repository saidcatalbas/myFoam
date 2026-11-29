"""Mesh manipulation helpers: zones/sets, interactive cell/face selection (numpy preview of topoSet
sources), topoSetDict generation, wall first-cell / y+ analysis and boundary-layer sizing support."""

from __future__ import annotations

import math
import os
import re

import numpy as np

import foamdict as fd
import polymesh as pm
import surfaces as SF
import templates as T

ZONE_KINDS = ("cellZones", "faceZones", "pointZones")


# ---------------------------------------------------------------------------
# zones & sets
# ---------------------------------------------------------------------------

def list_zones_sets(mesh):
    out = {"cellZones": [], "faceZones": [], "pointZones": [], "sets": []}
    for kind in ZONE_KINDS:
        p = os.path.join(mesh.dir, kind)
        if pm.exists(p):
            try:
                for z in pm.read_zones(p):
                    out[kind].append({"name": z["name"], "n": int(len(z["labels"]))})
            except Exception as e:  # noqa
                out[kind].append({"name": f"(okunamadı: {e})", "n": 0, "error": True})
    sd = os.path.join(mesh.dir, "sets")
    if os.path.isdir(sd):
        for n in sorted(os.listdir(sd)):
            if n.endswith(".vtk") or n.startswith("."):
                continue
            try:
                cls, labels = read_set(os.path.join(sd, n))
            except Exception:  # noqa
                cls, labels = "?", np.zeros(0)
            out["sets"].append({"name": n[:-3] if n.endswith(".gz") else n, "class": cls, "n": int(len(labels))})
    return out


def zone_labels(mesh, kind, name):
    p = os.path.join(mesh.dir, kind)
    for z in pm.read_zones(p):
        if z["name"] == name:
            return z
    raise KeyError(f"{kind}/{name} yok")


def read_set(path):
    """pm.read_set, tolerant of checkMesh sets whose header says `format binary` but whose label list is written as text
    (seen with the native Windows OpenFOAM v2606 runtime: the binary parse then returns garbage labels)."""
    cls, labels = pm.read_set(path)
    try:
        hdr, body = pm.split_header(pm._open_bytes(path))
        if hdr.get("format") == "binary":
            n, p = pm._find_count_list(body)
            # a genuine binary list is exactly n*4 or n*8 bytes followed by ')'; anything else is a text body
            genuine = any(body[p + 1 + n * sz:p + 2 + n * sz] == b")" for sz in (4, 8))
            if n > 0 and not genuine:
                arr, _ = pm._read_list_ascii(pm._strip_comments(body), pm._find_count_list(pm._strip_comments(body))[1], n, 1, np.int64)
                return cls, arr.astype(np.int64)
    except Exception:  # noqa
        pass
    return cls, labels


def set_labels(mesh, name):
    p = os.path.join(mesh.dir, "sets", name)
    if not pm.exists(p):
        raise KeyError(f"küme yok: {name}")
    return read_set(p)


def cell_mask_from(mesh, kind, name):
    m = np.zeros(mesh.nCells, bool)
    if kind == "cellZones":
        lab = zone_labels(mesh, kind, name)["labels"]
    else:
        cls, lab = set_labels(mesh, name)
        if cls != "cellSet":
            raise ValueError(f"{name} bir cellSet değil ({cls})")
    lab = lab[(lab >= 0) & (lab < mesh.nCells)]
    m[lab] = True
    return m


# ---------------------------------------------------------------------------
# fast inside test for closed triangulated surfaces
# ---------------------------------------------------------------------------

_ROT = None


def _skew_rotation():
    global _ROT
    if _ROT is None:
        a, b, c = 0.0123456, 0.0234567, 0.0345678
        Rx = np.array([[1, 0, 0], [0, math.cos(a), -math.sin(a)], [0, math.sin(a), math.cos(a)]])
        Ry = np.array([[math.cos(b), 0, math.sin(b)], [0, 1, 0], [-math.sin(b), 0, math.cos(b)]])
        Rz = np.array([[math.cos(c), -math.sin(c), 0], [math.sin(c), math.cos(c), 0], [0, 0, 1]])
        _ROT = Rz @ Ry @ Rx
    return _ROT


def inside_surface(surf, pts):
    """Ray-parity (+x ray in a slightly rotated frame), vectorised over points per triangle."""
    pts = np.asarray(pts, float)
    if len(pts) == 0 or len(surf.tris) == 0:
        return np.zeros(len(pts), bool)
    R = _skew_rotation()
    P = pts @ R.T
    V = surf.points @ R.T
    Tr = V[surf.tris]
    y, z = P[:, 1], P[:, 2]
    order = np.argsort(y, kind="stable")
    ys = y[order]
    tymin, tymax = Tr[:, :, 1].min(1), Tr[:, :, 1].max(1)
    tzmin, tzmax = Tr[:, :, 2].min(1), Tr[:, :, 2].max(1)
    txmax = Tr[:, :, 0].max(1)
    lo = np.searchsorted(ys, tymin, "left")
    hi = np.searchsorted(ys, tymax, "right")
    cnt = np.zeros(len(pts), np.int32)
    for t in np.nonzero(hi > lo)[0]:
        idx = order[lo[t]:hi[t]]
        zz = z[idx]
        m = (zz >= tzmin[t]) & (zz <= tzmax[t]) & (P[idx, 0] < txmax[t])
        idx = idx[m]
        if not len(idx):
            continue
        a, b, c = Tr[t]
        v0, v1 = c[1:] - a[1:], b[1:] - a[1:]
        v2 = P[idx][:, 1:] - a[1:]
        d00, d01, d11 = v0 @ v0, v0 @ v1, v1 @ v1
        den = d00 * d11 - d01 * d01
        if abs(den) < 1e-300:
            continue
        d20, d21 = v2 @ v0, v2 @ v1
        u = (d11 * d20 - d01 * d21) / den
        v = (d00 * d21 - d01 * d20) / den
        ins = (u >= 0) & (v >= 0) & (u + v <= 1)
        xi = a[0] + u * (c[0] - a[0]) + v * (b[0] - a[0])
        hit = ins & (xi > P[idx, 0])
        cnt[idx[hit]] += 1
    return (cnt % 2) == 1


_SURF_CACHE = {}


def load_surface(case, name):
    p = os.path.join(case, "constant", "triSurface", fd.unquote(name))
    if not os.path.exists(p):
        p = os.path.join(case, "constant", "geometry", fd.unquote(name))
    if not os.path.exists(p):
        raise FileNotFoundError(f"yüzey dosyası yok: {name}")
    key = (p, os.path.getmtime(p))
    if key not in _SURF_CACHE:
        _SURF_CACHE.clear()
        _SURF_CACHE[key] = SF.read_any(p)
    return _SURF_CACHE[key]


# ---------------------------------------------------------------------------
# cell / face selection (preview of topoSet sources)
# ---------------------------------------------------------------------------

CELL_SOURCES = {
    "boxToCell": ["min", "max"],
    "rotatedBoxToCell": ["origin", "i", "j", "k"],
    "sphereToCell": ["origin", "radius", "innerRadius"],
    "cylinderToCell": ["point1", "point2", "radius", "innerRadius"],
    "clipPlaneToCell": ["point", "normal"],
    "searchableSurfaceToCell": ["surfaceName"],
    "patchToCell": ["patch"],
    "zoneToCell": ["zone"],
    "cellToCell": ["set"],
    "fieldToCell": ["field", "min", "max"],
    "nbrToCell": ["neighbours"],
    "haloToCell": ["steps"],
    "shapeToCell": ["shape"],
}
FACE_SOURCES = {
    "patchToFace": ["patch"],
    "boxToFace": ["min", "max"],
    "sphereToFace": ["origin", "radius", "innerRadius"],
    "cylinderToFace": ["point1", "point2", "radius", "innerRadius"],
    "normalToFace": ["normal", "cos"],
    "searchableSurfaceToFace": ["surfaceName"],
    "zoneToFace": ["zone"],
    "faceToFace": ["set"],
    "boundaryToFace": [],
}


def _vec(s, default=(0, 0, 0)):
    if isinstance(s, (list, tuple)):
        return np.array([float(x) for x in s[:3]])
    v = T.parse_vec(str(s or ""))
    return np.array(v if v and len(v) == 3 else default, float)


def _num(s, default=0.0):
    try:
        return float(str(s).split()[-1])
    except (TypeError, ValueError, IndexError):
        return default


def _in_box(P, mn, mx):
    return np.all((P >= np.minimum(mn, mx)) & (P <= np.maximum(mn, mx)), axis=1)


def _in_sphere(P, c, r, ri=0.0):
    d2 = ((P - c) ** 2).sum(1)
    return (d2 <= r * r) & (d2 >= ri * ri)


def _in_cyl(P, p1, p2, r, ri=0.0):
    ax = p2 - p1
    L2 = max(ax @ ax, 1e-300)
    t = (P - p1) @ ax / L2
    rad2 = ((P - p1) ** 2).sum(1) - (t ** 2) * L2
    return (t >= 0) & (t <= 1) & (rad2 <= r * r) & (rad2 >= ri * ri)


def _in_rotbox(P, o, i, j, k):
    M = np.stack([i, j, k], 1)
    try:
        uvw = np.linalg.solve(M, (P - o).T).T
    except np.linalg.LinAlgError:
        return np.zeros(len(P), bool)
    return np.all((uvw >= 0) & (uvw <= 1), axis=1)


def _cell_neighbours_grow(mesh, mask, steps):
    m = mask.copy()
    nI = mesh.nInternal
    o, n = mesh.owner[:nI], mesh.neighbour
    for _ in range(max(1, int(steps))):
        add = np.zeros_like(m)
        add[n[m[o]]] = True
        add[o[m[n]]] = True
        m |= add
    return m & ~mask


def eval_cell_source(case, mesh, src, prm, time=None, cur=None):
    P = mesh.cell_centres()
    if src == "boxToCell":
        if prm.get("boxes"):
            nums = [float(x) for x in re.findall(r"-?\d*\.?\d+(?:[eE][-+]?\d+)?", str(prm["boxes"]))]
            res = np.zeros(len(P), bool)
            for i in range(0, len(nums) - 5, 6):
                res |= _in_box(P, np.array(nums[i:i + 3]), np.array(nums[i + 3:i + 6]))
            return res
        if prm.get("box"):
            nums = [float(x) for x in re.findall(r"-?\d*\.?\d+(?:[eE][-+]?\d+)?", str(prm["box"]))]
            return _in_box(P, np.array(nums[:3]), np.array(nums[3:6]))
        return _in_box(P, _vec(prm.get("min")), _vec(prm.get("max")))
    if src == "rotatedBoxToCell":
        return _in_rotbox(P, _vec(prm.get("origin")), _vec(prm.get("i")), _vec(prm.get("j")), _vec(prm.get("k")))
    if src == "sphereToCell":
        return _in_sphere(P, _vec(prm.get("origin", prm.get("centre"))), _num(prm.get("radius"), 0), _num(prm.get("innerRadius", 0)))
    if src == "cylinderToCell":
        return _in_cyl(P, _vec(prm.get("point1", prm.get("p1"))), _vec(prm.get("point2", prm.get("p2"))), _num(prm.get("radius"), 0),
                       _num(prm.get("innerRadius", 0)))
    if src == "clipPlaneToCell":
        return ((P - _vec(prm.get("point"))) @ _vec(prm.get("normal"), (1, 0, 0))) > 0
    if src == "searchableSurfaceToCell":
        surf = load_surface(case, prm.get("surfaceName") or prm.get("file"))
        return inside_surface(surf, P)
    if src == "patchToCell":
        res = np.zeros(len(P), bool)
        for b in mesh.boundary:
            if fd.key_matches(prm.get("patch", ""), b["name"]) or b["name"] == prm.get("patch"):
                res[mesh.owner[mesh.patch_faces(b["name"])]] = True
        return res
    if src == "zoneToCell":
        return cell_mask_from(mesh, "cellZones", fd.unquote(prm.get("zone", "")))
    if src == "cellToCell":
        return cell_mask_from(mesh, "sets", fd.unquote(prm.get("set", "")))
    if src == "fieldToCell":
        t = time or (pm.time_dirs(case) or ["0"])[-1]
        fld = pm.Field(os.path.join(case, t, prm.get("field", "U")), mesh)
        v = fld.internal
        if v is None:
            raise ValueError("alan okunamadı")
        if v.ndim > 1:
            v = np.linalg.norm(v, axis=1)
        return (v >= _num(prm.get("min"), -1e300)) & (v <= _num(prm.get("max"), 1e300))
    if src == "nbrToCell":
        cnt = np.bincount(mesh.owner[:mesh.nInternal], minlength=mesh.nCells) + np.bincount(mesh.neighbour, minlength=mesh.nCells)
        return cnt <= int(_num(prm.get("neighbours"), 4))
    if src == "haloToCell":
        base = cur if cur is not None else np.zeros(mesh.nCells, bool)
        return _cell_neighbours_grow(mesh, base, _num(prm.get("steps"), 1))
    raise ValueError(f"önizleme desteklenmiyor: {src}")


def eval_face_source(case, mesh, src, prm):
    nB = mesh.nFaces - mesh.nInternal
    fc = mesh.face_centres()
    res = np.zeros(mesh.nFaces, bool)
    if src == "patchToFace":
        for b in mesh.boundary:
            if fd.key_matches(prm.get("patch", ""), b["name"]) or b["name"] == prm.get("patch"):
                res[mesh.patch_faces(b["name"])] = True
        return res
    if src == "boundaryToFace":
        res[mesh.nInternal:] = True
        return res
    if src == "boxToFace":
        return _in_box(fc, _vec(prm.get("min")), _vec(prm.get("max")))
    if src == "sphereToFace":
        return _in_sphere(fc, _vec(prm.get("origin")), _num(prm.get("radius")), _num(prm.get("innerRadius", 0)))
    if src == "cylinderToFace":
        return _in_cyl(fc, _vec(prm.get("point1")), _vec(prm.get("point2")), _num(prm.get("radius")), _num(prm.get("innerRadius", 0)))
    if src == "normalToFace":
        sf = mesh.face_areas()
        n = _vec(prm.get("normal"), (0, 0, 1))
        n = n / max(np.linalg.norm(n), 1e-300)
        mag = np.linalg.norm(sf, axis=1)
        cosang = (sf @ n) / np.maximum(mag, 1e-300)
        return np.abs(1 - cosang) < _num(prm.get("cos"), 0.01)
    if src == "searchableSurfaceToFace":
        surf = load_surface(case, prm.get("surfaceName"))
        return inside_surface(surf, fc)
    if src == "zoneToFace":
        z = zone_labels(mesh, "faceZones", fd.unquote(prm.get("zone", "")))
        res[z["labels"][z["labels"] < mesh.nFaces]] = True
        return res
    if src == "faceToFace":
        cls, lab = set_labels(mesh, fd.unquote(prm.get("set", "")))
        res[lab[lab < mesh.nFaces]] = True
        return res
    del nB
    raise ValueError(f"önizleme desteklenmiyor: {src}")


def apply_ops(case, mesh, ops, kind="cell", time=None):
    """Sequentially apply [{action, source, ...params}] like topoSet; returns boolean mask."""
    n = mesh.nCells if kind == "cell" else mesh.nFaces
    cur = np.zeros(n, bool)
    for op in ops:
        act = op.get("action", "add")
        if act == "invert":
            cur = ~cur
            continue
        if act == "clear":
            cur[:] = False
            continue
        src = op.get("source")
        prm = op.get("params") or {}
        sel = eval_cell_source(case, mesh, src, prm, time, cur) if kind == "cell" else eval_face_source(case, mesh, src, prm)
        if act == "new":
            cur = sel.copy()
        elif act == "add":
            cur |= sel
        elif act == "subtract":
            cur &= ~sel
        elif act == "subset":
            cur &= sel
    if kind == "face" and any(op.get("boundaryOnly") for op in ops):
        cur[:mesh.nInternal] = False
    return cur


def toposet_actions(name, ops, kind="cell"):
    """Translate UI ops to topoSetDict action dicts operating on set `name`."""
    typ = "cellSet" if kind == "cell" else "faceSet"
    out = []
    for i, op in enumerate(ops):
        act = op.get("action", "add")
        if i == 0 and act in ("add", "subset"):
            act = "new"
        a = {"name": name, "type": typ, "action": act}
        if act not in ("invert", "clear", "remove"):
            a["source"] = op["source"]
            for k, v in (op.get("params") or {}).items():
                if v is None or v == "":
                    continue
                if k in ("innerRadius",) and _num(v) == 0:
                    continue
                if k == "surfaceName":
                    a["surfaceType"] = "triSurfaceMesh"
                    a[k] = fd.unquote(str(v))
                    continue
                a[k] = v if isinstance(v, str) else (f"({' '.join(str(x) for x in v)})" if isinstance(v, (list, tuple)) else str(v))
        out.append(a)
    return out


def write_toposet(case, actions, rel="system/topoSetDict.myfoam"):
    p = os.path.join(case, rel)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    fd.write_text(p, fd.new_file_text("topoSetDict", {"actions": actions}, location="system"))
    return rel


# ---------------------------------------------------------------------------
# wall analysis: first-cell height, estimated / measured y+
# ---------------------------------------------------------------------------

def wall_stats(mesh, patches=None):
    """Per wall patch: wall distance of the first cell centre and first-cell height (≈2·d)."""
    sf = mesh.face_areas()
    fc = mesh.face_centres()
    cc = mesh.cell_centres()
    out = []
    for b in mesh.boundary:
        if patches is not None:
            if b["name"] not in patches:
                continue
        elif b["type"] != "wall":
            continue
        f = mesh.patch_faces(b["name"])
        if not len(f):
            continue
        n = sf[f]
        a = np.linalg.norm(n, axis=1)
        nh = n / np.maximum(a, 1e-300)[:, None]
        d = np.abs(((cc[mesh.owner[f]] - fc[f]) * nh).sum(1))
        A = a.sum()
        out.append({"patch": b["name"], "type": b["type"], "nFaces": int(len(f)), "area": float(A),
                    "dMin": float(d.min()), "dMax": float(d.max()), "dMean": float((d * a).sum() / max(A, 1e-300)),
                    "hMean": float(2 * (d * a).sum() / max(A, 1e-300)), "hMin": float(2 * d.min()), "hMax": float(2 * d.max()),
                    "_d": d, "_a": a})
    return out


def patch_geometry(mesh, name):
    f = mesh.patch_faces(name)
    if not len(f):
        return None
    sf = mesh.face_areas()[f]
    a = np.linalg.norm(sf, axis=1)
    A = a.sum()
    nmean = sf.sum(0)
    nmag = np.linalg.norm(nmean)
    nh = sf / np.maximum(a, 1e-300)[:, None]
    unit = nmean / max(nmag, 1e-300)
    dev = np.degrees(np.arccos(np.clip(nh @ unit, -1, 1))) if nmag > 0 else np.full(len(f), 180.0)
    pts = mesh.face_centres()[f]
    return {"area": float(A), "Sf": nmean.tolist(), "normal": unit.tolist(), "planarity": float(nmag / max(A, 1e-300)),
            "maxDev": float(dev.max()) if len(dev) else 0.0, "centre": (pts * a[:, None]).sum(0).__truediv__(max(A, 1e-300)).tolist(),
            "bbox": [pts.min(0).tolist(), pts.max(0).tolist()]}


def skin_friction(U, L, nu, flow="external", corr="white"):
    Re = max(abs(U) * L / max(nu, 1e-30), 1.0)
    if flow == "internal":
        f = 0.316 * Re ** -0.25 if Re > 2300 else 64.0 / Re      # Darcy (Blasius / laminar)
        Cf = f / 4.0
    elif corr == "laminar" or Re < 5e5 and corr == "auto-laminar":
        Cf = 0.664 / math.sqrt(Re)
    elif corr == "schlichting":
        Cf = (2 * math.log10(Re) - 0.65) ** -2.3
    else:
        Cf = 0.026 / Re ** (1.0 / 7.0)
    return Re, Cf


def estimate_yplus(mesh, U, nu, L=None, patches=None, flow="external"):
    """flow='auto': a wall spanning the domain in ≥2 directions is a channel/pipe wall (internal, L = smallest
    domain size), any other wall is a body in external flow (flat plate, L = its largest extent)."""
    out = []
    mn, mx = mesh.bounds()
    dom = np.array(mx) - np.array(mn)
    for w in wall_stats(mesh, patches):
        f = mesh.patch_faces(w["patch"])
        # extent of the patch *points* (face centres of a one-cell-thick 2-D mesh do not span the empty direction)
        if len(f) and np.all(np.diff(f) == 1):
            pidx = mesh.verts[mesh.offs[f[0]]:mesh.offs[f[-1] + 1]]
        else:
            pidx = np.concatenate([mesh.verts[mesh.offs[i]:mesh.offs[i + 1]] for i in f])
        ext = np.ptp(mesh.points[pidx], axis=0)
        fl = flow
        spans = ext >= 0.9 * dom - 1e-12
        if flow == "auto":
            fl = "internal" if int(spans.sum()) >= 2 else "external"
        Lr = L
        if not Lr:
            if fl == "internal" and flow == "auto":
                # channel height = domain size in a direction the wall does not span (2-D: not the empty direction)
                free = dom[(~spans) & (dom > 0)]
                pos = free if len(free) else dom[dom > 0]
                Lr = float(pos.min()) if len(pos) else 1.0
            else:
                Lr = float(max(ext.max(), 1e-6))
        Re, Cf = skin_friction(U, Lr, nu, fl)
        ut = abs(U) * math.sqrt(Cf / 2)
        yp = w["_d"] * ut / nu
        a = w["_a"]
        out.append({"patch": w["patch"], "L": Lr, "Re": Re, "uTau": ut, "flow": fl, "yPlusMean": float((yp * a).sum() / max(a.sum(), 1e-300)),
                    "yPlusMin": float(yp.min()), "yPlusMax": float(yp.max()), "hMean": w["hMean"], "hMin": w["hMin"], "hMax": w["hMax"]})
    return out


WF_LOGLAW = {"nutkWallFunction", "nutUWallFunction", "nutkRoughWallFunction", "nutURoughWallFunction"}
WF_LOWRE = {"nutLowReWallFunction", "fixedValue", "calculated", "zeroGradient"}


def yplus_verdict(yp, nut_type=None):
    """(Turkish judgement, tone) of a mean y+ value, optionally against the nut wall treatment; tone: ok|warn|error."""
    if nut_type in WF_LOGLAW:
        if yp < 11:
            return ("log-law duvar fonksiyonu için düşük (≥30 olmalı) → nutUSpaldingWallFunction kullanın ya da ilk hücreyi büyütün", "error")
        if yp < 30:
            return ("tampon bölge (duvar fonksiyonu için sınırda)", "warn")
        if yp <= 300:
            return ("duvar fonksiyonu için uygun (30–300)", "ok")
        return ("çok yüksek (>300) → duvar yakınını inceltin", "error")
    if nut_type == "nutLowReWallFunction":
        if yp <= 1.5:
            return ("düşük-Re (duvara kadar) çözüm için uygun (y+≈1)", "ok")
        if yp <= 5:
            return ("düşük-Re için sınırda (≤1 hedeflenmeli)", "warn")
        return ("düşük-Re için yüksek (y+≈1 gerekir) → ilk hücreyi küçültün ya da duvar fonksiyonu kullanın", "error")
    if yp <= 1.5:
        return ("y+≈1: viskoz alt tabaka çözülüyor (düşük-Re / SST için ideal)", "ok")
    if yp <= 5:
        return ("viskoz alt tabaka (y+<5)", "ok")
    if yp < 30:
        return ("tampon bölge (5–30): nutUSpaldingWallFunction önerilir", "warn")
    if yp <= 300:
        return ("log bölgesi (30–300): duvar fonksiyonu için uygun", "ok")
    return ("çok yüksek (>300): duvar yakınını inceltin", "error")


def _wall_nut_types(case, patches):
    """nut boundary type per wall patch (exact name or regex key) from 0/ (or 0.orig/)."""
    t0 = "0" if os.path.isdir(os.path.join(case, "0")) else ("0.orig" if os.path.isdir(os.path.join(case, "0.orig")) else None)
    out = {}
    if not t0 or not os.path.exists(os.path.join(case, t0, "nut")):
        return out
    try:
        bf = (fd.load(os.path.join(case, t0, "nut")).to_json().get("boundaryField") or {})
    except Exception:  # noqa
        return out
    for p in patches:
        bc = bf.get(p)
        if not isinstance(bc, dict):
            for k, v in bf.items():
                key = fd.unquote(k)
                try:
                    if isinstance(v, dict) and key != p and re.fullmatch(key, p):
                        bc = v
                        break
                except re.error:
                    continue
        if isinstance(bc, dict) and bc.get("type"):
            out[p] = fd.unquote(str(bc["type"]))
    return out


def _turbulence(case):
    for fn in ("turbulenceProperties", "momentumTransport"):
        p = os.path.join(case, "constant", fn)
        if os.path.exists(p):
            try:
                tp = fd.load(p).to_json()
            except Exception:  # noqa
                continue
            sim = fd.unquote(str(tp.get("simulationType", "laminar")))
            sub = tp.get("RAS") or tp.get("LES") or {}
            model = sub.get("RASModel") or sub.get("LESModel") or sub.get("model") if isinstance(sub, dict) else None
            return sim, (fd.unquote(str(model)) if model else None)
    return None, None


def mesh_report(case, mesh, U=None):
    """Mesh summary + per wall patch first-cell height and estimated y+; `lines` is printed to the job log."""
    ref = flow_reference(case, mesh)
    U = float(U) if U else ref.get("U")
    nu = ref.get("nu") or 1.5e-5
    flow = ref.get("flow") or "external"
    stats = wall_stats(mesh)
    for s in stats:
        s.pop("_d", None)
        s.pop("_a", None)
    est = {e["patch"]: e for e in estimate_yplus(mesh, U, nu, None, None, "auto")} if U else {}
    nut = _wall_nut_types(case, [s["patch"] for s in stats])
    sim, model = _turbulence(case)
    walls = []
    for s in stats:
        e = est.get(s["patch"])
        w = dict(s)
        w["nut"] = nut.get(s["patch"])
        if e:
            w.update(yPlusMean=e["yPlusMean"], yPlusMin=e["yPlusMin"], yPlusMax=e["yPlusMax"], uTau=e["uTau"], Re=e["Re"], flow=e["flow"], L=e["L"],
                     h1=2 * 1.0 * nu / max(e["uTau"], 1e-300), h30=2 * 30.0 * nu / max(e["uTau"], 1e-300),
                     verdict=None)
            w["verdict"], w["tone"] = yplus_verdict(e["yPlusMean"], w["nut"] if sim == "RAS" else None)
        walls.append(w)
    n = lambda x: f"{x:,}".replace(",", ".")  # noqa: E731
    g = lambda v: f"{v:.3g}" if abs(v) < 1000 else f"{v:.0f}"  # noqa: E731
    lines = [f"[myFoam] Mesh hazır: {n(mesh.nCells)} hücre, {n(mesh.nFaces)} yüz, {len(mesh.boundary)} yama"]
    if not walls:
        lines.append("[myFoam] y+: mesh'te 'wall' tipli yama yok (y+ yalnızca duvarlarda tanımlıdır).")
    else:
        if U:
            src = f" ({ref['Usource']})" if ref.get("Usource") else ""
            lines.append(f"[myFoam] y+ tahmini — U = {U:.4g} m/s{src}, ν = {nu:.3g} m²/s, "
                         "duvar başına düz levha (gövde) / kanal (alanı boydan boya geçen duvar) korelasyonu"
                         + (f", model: {model}" if sim == "RAS" and model else (", laminer" if sim == "laminar" else "")) + ":")
        else:
            lines.append("[myFoam] y+ tahmin edilemedi: 0/U içinde giriş hızı (uniform değer) yok. Duvar ilk hücre kalınlıkları:")
        wn = max(len(w["patch"]) for w in walls)
        for w in walls:
            row = f"    {w['patch']:<{wn}}  Δy₁ ort {w['hMean']:.3g} m (min {w['hMin']:.3g} – maks {w['hMax']:.3g})"
            if w.get("yPlusMean") is not None:
                row += (f"  →  y+ ort {g(w['yPlusMean'])} (min {g(w['yPlusMin'])} – maks {g(w['yPlusMax'])})"
                        + (" (kanal)" if w.get("flow") == "internal" else " (gövde)")
                        + (f"  [{w['nut']}]" if w.get("nut") and sim == "RAS" else "") + f"  : {w['verdict']}"
                        + f"  · hedef Δy₁: y+≈1 → {w['h1']:.2g} m, y+≈30 → {w['h30']:.2g} m")
            lines.append(row)
        lines.append("[myFoam] Not: tahmin, çözüm öncesi düz levha korelasyonudur; gerçek y+ çözümden sonra "
                     "Mesh → Kalite → 'y+ ölç' ile hesaplanır.")
    return {"nCells": int(mesh.nCells), "nFaces": int(mesh.nFaces), "nPatches": len(mesh.boundary), "U": U, "nu": nu,
            "flow": flow, "Usource": ref.get("Usource"), "simulationType": sim, "model": model, "walls": walls, "lines": lines}


def read_yplus_results(case):
    """Latest y+ statistics from postProcessing/yPlus*/<t>/yPlus.dat -> {patch: {min,max,avg,time}}."""
    base = os.path.join(case, "postProcessing")
    best = {}
    if not os.path.isdir(base):
        return best, None
    files = []
    for root, _, fs in os.walk(base):
        for fn in fs:
            if fn.startswith("yPlus") and fn.endswith(".dat"):
                files.append(os.path.join(root, fn))
    if not files:
        return best, None
    files.sort(key=os.path.getmtime)
    path = files[-1]
    with open(path, errors="replace") as f:
        for line in f:
            if line.startswith("#") or not line.strip():
                continue
            parts = line.split()
            if len(parts) < 5:
                continue
            try:
                t, patch, mn, mx, avg = float(parts[0]), parts[1], float(parts[2]), float(parts[3]), float(parts[4])
            except ValueError:
                continue
            best[patch] = {"min": mn, "max": mx, "avg": avg, "time": t}
    return best, os.path.relpath(path, case)


def user_flowref(case):
    """Reference values typed by the user (e.g. U for the post-meshing y+ estimate): <case>/.myfoam/flowref.json"""
    p = os.path.join(case, ".myfoam", "flowref.json")
    try:
        with open(p, encoding="utf-8") as f:
            d = __import__("json").load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def save_user_flowref(case, **kw):
    d = user_flowref(case)
    d.update({k: v for k, v in kw.items() if v is not None})
    os.makedirs(os.path.join(case, ".myfoam"), exist_ok=True)
    with open(os.path.join(case, ".myfoam", "flowref.json"), "w", encoding="utf-8") as f:
        __import__("json").dump(d, f)
    return d


def flow_reference(case, mesh=None):
    """Reference speed / viscosity / length guessed from the case set-up."""
    out = {"U": None, "nu": None, "rho": 1.0, "L": None, "Usource": None, "nuSource": None, "Lsource": None}
    try:
        tr = fd.load(os.path.join(case, "constant", "transportProperties")).to_json()
        v = tr.get("nu")
        if isinstance(v, str):
            out["nu"] = T.fnum(re.sub(r"\[.*?\]", "", v).split()[-1], None)
            out["nuSource"] = "transportProperties"
    except Exception:  # noqa
        pass
    if out["nu"] is None:
        try:
            th = fd.load(os.path.join(case, "constant", "thermophysicalProperties")).to_json()
            mu = (((th.get("mixture") or {}).get("transport") or {}).get("mu"))
            if mu:
                out["nu"] = T.fnum(mu, 1.8e-5) / 1.2
                out["rho"] = 1.2
                out["nuSource"] = "thermophysicalProperties (μ/1.2)"
        except Exception:  # noqa
            pass
    t0 = "0" if os.path.isdir(os.path.join(case, "0")) else ("0.orig" if os.path.isdir(os.path.join(case, "0.orig")) else None)
    if t0:
        try:
            u = fd.load(os.path.join(case, t0, "U")).to_json()
            best = 0.0
            for k, bc in (u.get("boundaryField") or {}).items():
                if not isinstance(bc, dict):
                    continue
                for key in ("value", "freestreamValue", "inletValue"):
                    val = bc.get(key)
                    if isinstance(val, str) and val.strip().startswith("uniform") and bc.get("type") not in ("noSlip", "slip", "zeroGradient"):
                        vv = T.parse_vec(val)
                        if vv and len(vv) == 3:
                            sp = math.sqrt(sum(x * x for x in vv))
                            if sp > best:
                                best, out["Usource"] = sp, f"{t0}/U → {k}"
            if best > 0:
                out["U"] = best
            if out["U"] is None:
                saved = user_flowref(case).get("U")
                if saved:
                    out["U"], out["Usource"] = float(saved), "kullanıcı girişi"
            if out["U"] is None:
                vv = T.parse_vec(str(u.get("internalField", "")))
                sp = math.sqrt(sum(x * x for x in vv)) if vv and len(vv) == 3 else 0.0
                if sp > 0:
                    out["U"], out["Usource"] = sp, f"{t0}/U internalField"
        except Exception:  # noqa
            pass
    if out["U"] is None and user_flowref(case).get("U"):
        out["U"], out["Usource"] = float(user_flowref(case)["U"]), "kullanıcı girişi"
    try:
        if mesh is not None:
            walls = [b for b in mesh.boundary if b["type"] == "wall"]
            if walls:
                pts = np.concatenate([mesh.face_centres()[mesh.patch_faces(b["name"])] for b in walls])
                ext = np.ptp(pts, axis=0)
                mn, mx = mesh.bounds()
                dom = np.array(mx) - np.array(mn)
                # walls spanning the whole domain → internal flow: use smallest non-trivial domain extent
                if np.all(ext > 0.9 * dom - 1e-12):
                    out["L"] = float(np.sort(dom[dom > 0])[0]) if (dom > 0).any() else None
                    out["Lsource"] = "kanal/boru yüksekliği (en küçük alan boyutu)"
                    out["flow"] = "internal"
                else:
                    out["L"] = float(ext.max())
                    out["Lsource"] = "duvar yamalarının boyu"
                    out["flow"] = "external"
    except Exception:  # noqa
        pass
    if out["L"] is None:
        tri = os.path.join(case, "constant", "triSurface")
        if os.path.isdir(tri):
            for fn in sorted(os.listdir(tri)):
                if fn.lower().endswith((".stl", ".obj", ".vtp", ".vtk", ".stl.gz")):
                    try:
                        s = load_surface(case, fn)
                        mn, mx = s.bounds()
                        out["L"] = float(max(np.array(mx) - np.array(mn)))
                        out["Lsource"] = f"geometri {fn}"
                        out["flow"] = "external"
                        break
                    except Exception:  # noqa
                        continue
    return out
