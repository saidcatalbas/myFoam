"""Wall distributions along a cut: intersect the faces of one boundary patch with a plane and return the cut as
ordered polylines with the patch face values (p -> Cp, wallShearStress -> Cf, wallHeatFlux, yPlus, T …).

Each patch face crossed by the plane gives one segment; its two end points lie on face edges. Neighbouring faces share
the edge, so the segments are chained through edge keys into open polylines or closed loops (e.g. around an airfoil
or a sphere). A vertex lying exactly on the plane counts as being on the positive side, so both faces of an edge
always agree on whether the edge is crossed. A sample point is the middle of a segment; it carries the value of the
face it cuts and its arc length along the chain.
"""

from __future__ import annotations

import math

import numpy as np


class CutError(ValueError):
    pass


def _unit(v):
    v = np.asarray(v, float)
    n = float(np.linalg.norm(v))
    if not n > 0:
        raise CutError("normal must not be zero")
    return v / n


def in_plane_axes(normal):
    """Two unit vectors spanning the plane: the first is the global axis most perpendicular to the normal."""
    n = _unit(normal)
    ax = np.eye(3)[int(np.argmin(np.abs(n)))]
    a1 = ax - n * float(ax @ n)
    a1 /= np.linalg.norm(a1)
    a2 = np.cross(n, a1)
    return a1, a2


def segments(mesh, patch, origin, normal):
    """Raw intersection segments of a patch with the plane.
    Returns dict: p0, p1 (m,3), k0, k1 (int64 edge keys), face (m,) index into the patch faces."""
    b = mesh.patch(patch)
    if not b:
        raise CutError(f"patch not found: {patch}")
    n = _unit(normal)
    o = np.asarray(origin, float)
    f0, nf = b["startFace"], b["nFaces"]
    if nf == 0:
        return {"p0": np.zeros((0, 3)), "p1": np.zeros((0, 3)), "k0": np.zeros(0, np.int64), "k1": np.zeros(0, np.int64),
                "face": np.zeros(0, np.int64)}
    starts = mesh.offs[f0:f0 + nf + 1]
    sizes = np.diff(starts)
    P = mesh.points
    npts = len(P) + 1
    out_p0, out_p1, out_k0, out_k1, out_f = [], [], [], [], []
    for k in np.unique(sizes):
        if k < 3:
            continue
        sel = np.nonzero(sizes == k)[0]
        V = mesh.verts[starts[sel][:, None] + np.arange(k)[None, :]]            # (m,k) point ids
        D = (P[V] - o) @ n                                                       # (m,k) signed distances
        pos = D >= 0
        Vn = np.roll(V, -1, axis=1)
        Dn = np.roll(D, -1, axis=1)
        cross = pos != np.roll(pos, -1, axis=1)                                  # edge j: vertex j -> j+1
        cnt = cross.sum(1)
        for want in np.unique(cnt):
            if want < 2:
                continue
            rows = np.nonzero(cnt == want)[0]
            # edge indices of the crossings of each face, in polygon order
            ej = np.nonzero(cross[rows])[1].reshape(len(rows), want)
            r = rows[:, None]
            a, bb = V[r, ej], Vn[r, ej]
            da, db = D[r, ej], Dn[r, ej]
            s = da / (da - db)
            pts = P[a] + (P[bb] - P[a]) * s[..., None]                         # (m,want,3)
            keys = np.minimum(a, bb) * npts + np.maximum(a, bb)
            for q in range(0, want - 1, 2):                                      # pair crossings 0-1, 2-3 …
                out_p0.append(pts[:, q])
                out_p1.append(pts[:, q + 1])
                out_k0.append(keys[:, q])
                out_k1.append(keys[:, q + 1])
                out_f.append(sel[rows])
    if not out_p0:
        return {"p0": np.zeros((0, 3)), "p1": np.zeros((0, 3)), "k0": np.zeros(0, np.int64), "k1": np.zeros(0, np.int64),
                "face": np.zeros(0, np.int64)}
    return {"p0": np.concatenate(out_p0), "p1": np.concatenate(out_p1), "k0": np.concatenate(out_k0).astype(np.int64),
            "k1": np.concatenate(out_k1).astype(np.int64), "face": np.concatenate(out_f).astype(np.int64)}


def chain(seg, a1=None, a2=None):
    """Order segments into polylines. Returns a list of chains: {"segs": [(i, flipped)], "closed": bool}.
    Open chains start at their end with the smallest a1 coordinate; closed loops start at the segment with the
    smallest a1 coordinate and run towards larger a2 first (e.g. leading edge -> upper side of an airfoil)."""
    m = len(seg["face"])
    if m == 0:
        return []
    k0, k1 = seg["k0"].tolist(), seg["k1"].tolist()
    at = {}
    for i in range(m):
        at.setdefault(k0[i], []).append(i)
        at.setdefault(k1[i], []).append(i)
    mid = 0.5 * (seg["p0"] + seg["p1"])
    c1 = mid @ a1 if a1 is not None else np.zeros(m)
    c2 = mid @ a2 if a2 is not None else np.zeros(m)
    used = np.zeros(m, bool)

    def walk(i, key_in):
        """Follow the chain from segment i entered through edge key key_in."""
        out = []
        while True:
            used[i] = True
            flipped = k1[i] == key_in and k0[i] != key_in
            out.append((i, flipped))
            key_out = k0[i] if flipped else k1[i]
            nxt = [j for j in at.get(key_out, []) if j != i and not used[j]]
            if not nxt:
                return out, key_out
            i, key_in = nxt[0], key_out

    chains = []
    # open chains first: start at a free end (an edge key used by one segment only)
    ends = [key for key, lst in at.items() if len(lst) == 1]
    ends.sort(key=lambda key: float(c1[at[key][0]]))
    for key in ends:
        i = at[key][0]
        if used[i]:
            continue
        segs, _ = walk(i, key)
        chains.append({"segs": segs, "closed": False})
    # closed loops
    while not used.all():
        free = np.nonzero(~used)[0]
        i = int(free[np.argmin(c1[free])])
        # direction: towards the neighbour with the larger a2 coordinate
        nb0 = [j for j in at.get(k0[i], []) if j != i]
        nb1 = [j for j in at.get(k1[i], []) if j != i]
        go_k1 = True
        if nb0 and nb1:
            go_k1 = c2[nb1[0]] >= c2[nb0[0]]
        segs, last = walk(i, k0[i] if go_k1 else k1[i])
        chains.append({"segs": segs, "closed": last in (k0[i], k1[i]) and len(segs) > 2})
    # open chains: if the far end has the smaller a1 coordinate, reverse
    return chains


def cut(mesh, patch, origin, normal, values=None, axis=None):
    """Cut a patch with a plane. values: {name: (nFaces,) or (nFaces,3) array of patch face values}.
    Returns {"points": {x,y,z,s,chain, <value names>}, "chains": [{closed, n, length}], "lines": [[p0, p1], …] (3D
    polyline vertices per chain for display), "axes": {a1, a2}}."""
    n = _unit(normal)
    if axis is not None:
        a1 = np.asarray(axis, float)
        a1 = a1 - n * float(a1 @ n)
        if np.linalg.norm(a1) < 1e-12:
            a1, a2 = in_plane_axes(n)
        else:
            a1 /= np.linalg.norm(a1)
            a2 = np.cross(n, a1)
    else:
        a1, a2 = in_plane_axes(n)
    seg = segments(mesh, patch, origin, n)
    chains = chain(seg, a1, a2)
    xs, ss, cid, fids, polys, info = [], [], [], [], [], []
    for ci, ch in enumerate(chains):
        s0 = 0.0
        verts = []
        for (i, flipped) in ch["segs"]:
            pa, pb = (seg["p1"][i], seg["p0"][i]) if flipped else (seg["p0"][i], seg["p1"][i])
            L = float(np.linalg.norm(pb - pa))
            xs.append(0.5 * (pa + pb))
            ss.append(s0 + 0.5 * L)
            s0 += L
            cid.append(ci)
            fids.append(int(seg["face"][i]))
            if not verts:
                verts.append(pa.tolist())
            verts.append(pb.tolist())
        polys.append(verts)
        info.append({"closed": bool(ch["closed"]), "n": len(ch["segs"]), "length": s0})
    X = np.array(xs) if xs else np.zeros((0, 3))
    fids = np.array(fids, np.int64)
    pts = {"x": X[:, 0].tolist(), "y": X[:, 1].tolist(), "z": X[:, 2].tolist(), "s": ss, "chain": cid,
           "u": (X @ a1).tolist() if len(X) else [], "v": (X @ a2).tolist() if len(X) else []}
    for name, arr in (values or {}).items():
        if arr is None:
            continue
        arr = np.asarray(arr, float)
        if len(arr) != (mesh.patch(patch) or {}).get("nFaces", -1) or not len(fids):
            continue
        v = arr[fids]
        if v.ndim == 2:
            pts[name + "_mag"] = np.linalg.norm(v, axis=1).tolist()
            for k, c in enumerate("xyz"[:v.shape[1]]):
                pts[f"{name}_{c}"] = v[:, k].tolist()
        else:
            pts[name] = v.tolist()
    return {"points": pts, "n": int(len(fids)), "chains": info, "lines": polys,
            "axes": {"a1": a1.tolist(), "a2": a2.tolist(), "normal": n.tolist()}}


def add_coefficients(res, p_inf, U_inf, rho_inf):
    """Cp = (p - p_inf) / (0.5 rho U²) from points["p"]; Cf = |tau_w| / (0.5 rho U²) from wallShearStress_mag.
    For kinematic (incompressible) solvers p and tau_w are already divided by rho: use rho_inf = 1."""
    q = 0.5 * float(rho_inf) * float(U_inf) ** 2
    pts = res["points"]
    if not q > 0 or not math.isfinite(q):
        raise CutError("dynamic pressure 0.5*rho*U^2 must be > 0")
    if "p" in pts:
        pts["Cp"] = [(v - float(p_inf)) / q for v in pts["p"]]
    if "wallShearStress_mag" in pts:
        pts["Cf"] = [v / q for v in pts["wallShearStress_mag"]]
    res["q"] = q
    res["ref"] = {"pInf": float(p_inf), "UInf": float(U_inf), "rhoInf": float(rho_inf)}
    return res


def csv_text(res, sep=","):
    pts = res["points"]
    cols = [c for c in ("chain", "s", "x", "y", "z", "u", "v", "p", "Cp", "wallShearStress_mag", "Cf", "wallShearStress_x",
                        "wallShearStress_y", "wallShearStress_z", "wallHeatFlux", "yPlus", "T") if c in pts]
    lines = [sep.join(cols)]
    for i in range(len(pts.get("x", []))):
        lines.append(sep.join(repr(pts[c][i]) if not isinstance(pts[c][i], int) else str(pts[c][i]) for c in cols))
    return "\n".join(lines) + "\n"
